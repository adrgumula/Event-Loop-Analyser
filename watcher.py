"""The watcher: a thread that notices when the event loop stops answering.

The watcher looks at the loop's call stack a few times per delay level. While the
loop is idle this costs next to nothing. When the loop is busy, the watcher asks it
to answer, and keeps noting what it runs until it does.

Compiled code can hold Python's global lock, which stops the watcher as well. The
watcher then wakes late. The first stack it sees after that is the one that held the
lock, because Python hands the lock over as soon as the compiled call returns.
"""

import asyncio
import contextlib
import logging
import queue
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from types import FrameType

from .attribution import Stack, is_idle

_LOGGER = logging.getLogger(__name__)

_MAX_DEPTH = 80
_MAX_STACKS = 200


@dataclass(slots=True)
class Freeze:
    """One period in which the event loop did not answer."""

    start: float
    duration: float
    # How long each stack was seen, in seconds.
    stacks: dict[Stack, float] = field(default_factory=dict)
    # Processor time used by the loop's thread, and by the whole process.
    loop_cpu: float = 0.0
    process_cpu: float = 0.0
    # Time in which the watcher itself could not run.
    starved: float = 0.0
    # The freeze came from another thread that held the global lock.
    other_thread: bool = False


def read_stack(frame: FrameType | None) -> Stack:
    """Copy a frame into plain data, innermost call first."""
    result = []
    while frame is not None and len(result) < _MAX_DEPTH:
        code = frame.f_code
        result.append((code.co_filename, code.co_name, frame.f_lineno or 0))
        frame = frame.f_back
    return tuple(result)


class Watcher(threading.Thread):
    """Watch one event loop from outside."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        loop_thread_id: int,
        threshold: float,
        on_freeze: Callable[[Freeze], None],
    ) -> None:
        """Prepare the watcher. Times are in seconds."""
        super().__init__(name="event_loop_profiler", daemon=True)
        self._loop = loop
        self._loop_thread_id = loop_thread_id
        self._threshold = threshold
        self._on_freeze = on_freeze
        self._interval = min(0.1, max(0.01, threshold / 5))
        self._stop_event = threading.Event()
        # When the last look at the loop ended. Time lost anywhere since then counts,
        # because the global lock can be taken away between any two steps.
        self._mark: tuple[float, float, float] | None = None
        # Set while a freeze is going on that was not reported yet.
        self.open_since: float | None = None
        self._reporter_id: int | None = None
        # Reports are made in a second thread, so that they never delay the watcher.
        self._found: queue.SimpleQueue[Freeze | None] = queue.SimpleQueue()
        self._cpu_clock: int | None = None
        with contextlib.suppress(AttributeError, OSError):
            self._cpu_clock = time.pthread_getcpuclockid(loop_thread_id)

    def request_stop(self) -> None:
        """Ask the watcher to finish. Does not wait."""
        self._stop_event.set()

    def _loop_cpu(self) -> float:
        if self._cpu_clock is None:
            return 0.0
        with contextlib.suppress(OSError):
            return time.clock_gettime(self._cpu_clock)
        return 0.0

    def _clocks(self, now: float | None = None) -> tuple[float, float, float]:
        """Return the time, and the processor time of the loop and the process."""
        return now or time.monotonic(), self._loop_cpu(), time.process_time()

    def run(self) -> None:
        """Watch until asked to stop, then finish all reports."""
        reporter = threading.Thread(
            target=self._report, name="event_loop_profiler_report", daemon=True
        )
        reporter.start()
        self._reporter_id = reporter.ident
        try:
            self._watch()
        finally:
            self._found.put(None)
            reporter.join()

    def _report(self) -> None:
        while (freeze := self._found.get()) is not None:
            try:
                self._on_freeze(freeze)
            except Exception:
                _LOGGER.exception("A freeze could not be added to the report")

    def _watch(self) -> None:
        while not self._stop_event.is_set():
            try:
                if not self._watch_once():
                    return
            except Exception:
                _LOGGER.exception("The event loop watcher skipped one check")
                self._mark = self.open_since = None
                self._stop_event.wait(1)

    def _watch_once(self) -> bool:
        """Do one check. Return False when the loop is gone."""
        before, loop_cpu, process_cpu = self._mark or self._clocks()
        if self._stop_event.wait(self._interval):
            return False
        looked = time.monotonic()
        frames = sys._current_frames()  # noqa: SLF001
        now = time.monotonic()
        if now - looked >= self._threshold / 2:
            # The lock was lost while looking, so what was seen may be outdated.
            frames = sys._current_frames()  # noqa: SLF001
        self._mark = self._clocks(now)
        late = max(0.0, now - before - self._interval)
        starved = late if late >= self._threshold / 2 else 0.0

        stack = read_stack(frames.get(self._loop_thread_id))
        other: Stack | None = None
        idle = is_idle(stack)
        if idle and starved:
            other = self._busiest_other(frames)
        del frames
        if not stack:
            return True
        if idle and not starved:
            return True

        freeze = Freeze(start=now - starved, duration=0.0, starved=starved)
        self.open_since = freeze.start
        end = now
        if idle:
            if other is not None:
                freeze.other_thread = True
                freeze.stacks[other] = starved
        else:
            freeze.stacks[stack] = starved or self._interval / 2
            answered = self._wait_for_answer(freeze, stack)
            if answered is None:
                return False
            end = answered[0]
            # The next freeze can begin the moment this one ends.
            self._mark = answered

        freeze.duration = end - freeze.start
        if freeze.duration >= self._threshold:
            _, loop_after, process_after = self._mark
            freeze.loop_cpu = max(0.0, loop_after - loop_cpu)
            freeze.process_cpu = max(0.0, process_after - process_cpu)
            self._found.put(freeze)
        self.open_since = None
        return True

    def _busiest_other(self, frames: dict[int, FrameType]) -> Stack | None:
        """Find the one other thread that was working, if there is only one."""
        own = threading.get_ident()
        active = []
        for ident, frame in frames.items():
            if ident in (own, self._reporter_id, self._loop_thread_id):
                continue
            stack = read_stack(frame)
            if stack and not _is_waiting(stack):
                active.append(stack)
        return active[0] if len(active) == 1 else None

    def _wait_for_answer(
        self, freeze: Freeze, stack: Stack
    ) -> tuple[float, float, float] | None:
        """Wait until the loop answers. Return the clocks of that moment."""
        answered = threading.Event()
        moment: list[tuple[float, float, float]] = []

        def answer() -> None:
            moment.append(self._clocks())
            answered.set()

        try:
            self._loop.call_soon_threadsafe(answer)
        except RuntimeError:
            return None

        last = time.monotonic()
        while not answered.wait(self._interval):
            now = time.monotonic()
            waited = now - last
            last = now
            late = waited - self._interval
            if late >= self._threshold / 2:
                freeze.starved += late
            stack = read_stack(
                sys._current_frames().get(self._loop_thread_id)  # noqa: SLF001
            )
            if stack in freeze.stacks or len(freeze.stacks) < _MAX_STACKS:
                freeze.stacks[stack] = freeze.stacks.get(stack, 0.0) + waited
            if self._stop_event.is_set():
                return self._clocks()
        return moment[0]


def _is_waiting(stack: Stack) -> bool:
    """Tell if a worker thread is only waiting for work."""
    path, function, _ = stack[0]
    return path.endswith(
        (
            "/threading.py",
            "/queue.py",
            "/selectors.py",
            "/socket.py",
            "/ssl.py",
            "/subprocess.py",
            "concurrent/futures/thread.py",
        )
    ) or function in ("wait", "select", "poll", "sleep", "_worker")
