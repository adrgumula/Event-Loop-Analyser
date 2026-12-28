"""Time every callback on the event loop, for deep mode and for verbose.

This names the integration behind a freeze even if no integration code was seen on
the stack. It wraps a private method of asyncio, so it tests itself when it starts
and refuses to run if Python no longer works the way it expects. Everything here runs
in the event loop's own thread, except for `longest_between`.
"""

import asyncio
import threading
import time
from asyncio import events
from collections import deque
from collections.abc import Callable
from types import CodeType
from typing import Any

from .attribution import Frame

EVENTS_KEPT = 500
MAX_EVENT_GROUPS = 2000
MIN_LISTED_SECONDS = 0.001


class DeepModeUnavailable(Exception):
    """Deep mode does not work with this version of Python."""


type EventKey = tuple[str | None, CodeType | str]


def leading_groups(groups: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """Return the groups that lead in total time, longest event or count.

    Each order keeps its own first ones, so a table that is sorted by any of them
    starts with the right rows. The most total time comes first.
    """
    kept: set[int] = set()
    for order in ("total", "longest", "count"):
        ranked = sorted(
            range(len(groups)), key=lambda index: groups[index][order], reverse=True
        )
        kept.update(ranked[:limit])
    return sorted(
        (groups[index] for index in kept), key=lambda item: item["total"], reverse=True
    )


class EventLog:
    """The events that were shorter than the delay level.

    All of them are counted and grouped. Those of at least 1 ms are also kept one by
    one, up to a limit.
    """

    def __init__(self) -> None:
        """Start empty."""
        self.count = 0
        self.listed = 0
        # Number of events, total and longest time per source.
        self.groups: dict[EventKey, list[float]] = {}
        self.recent: deque[tuple[float, float, EventKey]] = deque(maxlen=EVENTS_KEPT)

    def add(self, key: EventKey, begin: float, duration: float) -> None:
        """Add one event. This runs very often, so it does little."""
        self.count += 1
        group = self.groups.get(key)
        if group is None:
            if len(self.groups) >= MAX_EVENT_GROUPS:
                key = (None, "other")
            group = self.groups.setdefault(key, [0, 0.0, 0.0])
        group[0] += 1
        group[1] += duration
        if duration > group[2]:
            group[2] = duration
        if duration >= MIN_LISTED_SECONDS:
            self.listed += 1
            self.recent.append((begin, duration, key))


class CallbackTimer:
    """Remember the slow callbacks of one event loop."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        threshold: float,
        owner_of: Callable[[Any], str | None],
        events_log: EventLog | None = None,
        on_slow: Callable[[float, float, Frame | None], None] | None = None,
    ) -> None:
        """Prepare. `owner_of` maps a callback's context to an integration.

        `events_log` gets every callback shorter than the threshold, and `on_slow`
        is told about each longer one.
        """
        self._log = events_log
        self._on_slow = on_slow
        self._loop = loop
        self._threshold = threshold
        self._owner_of = owner_of
        self._thread_id = threading.get_ident()
        self._original: Callable[[Any], None] | None = None
        self._wrapper: Callable[[Any], None] | None = None
        self._active = False
        self._seen = 0
        # (start, end, integration, frame)
        self._slow: deque[tuple[float, float, str | None, Frame | None]] = deque(
            maxlen=500
        )

    def start(self) -> None:
        """Start timing. Must run in the event loop's thread."""
        original = getattr(events.Handle, "_run", None)
        if original is None:
            raise DeepModeUnavailable("asyncio has no Handle._run")
        monotonic = time.monotonic
        get_ident = threading.get_ident

        def timed_run(handle: Any) -> None:
            if not self._active or get_ident() != self._thread_id:
                original(handle)
                return
            self._seen += 1
            callback, args = handle._callback, handle._args  # noqa: SLF001
            begin = monotonic()
            try:
                original(handle)
            finally:
                end = monotonic()
                if end - begin >= self._threshold:
                    self._remember(begin, end, handle, callback, args)
                elif self._log is not None:
                    self._note(begin, end, handle, callback, args)

        self._original = original
        self._wrapper = timed_run
        self._active = True
        events.Handle._run = timed_run  # type: ignore[method-assign] # noqa: SLF001
        # The test event below is not one of Home Assistant's.
        events_log, self._log = self._log, None
        try:
            before = self._seen
            probe = events.Handle(lambda: None, (), self._loop)
            probe._run()  # noqa: SLF001
            if self._seen != before + 1 or not hasattr(probe, "_context"):
                raise DeepModeUnavailable("asyncio does not use Handle._run")
        except DeepModeUnavailable:
            self.stop()
            raise
        except Exception as err:
            self.stop()
            raise DeepModeUnavailable(str(err)) from err
        self._log = events_log

    def stop(self) -> None:
        """Stop timing and put asyncio back as it was."""
        self._active = False
        # If something else wrapped the method after us, leave its chain intact.
        if self._wrapper is not None and events.Handle._run is self._wrapper:  # noqa: SLF001
            events.Handle._run = self._original  # type: ignore[method-assign] # noqa: SLF001
        self._wrapper = None

    def _remember(
        self, begin: float, end: float, handle: Any, callback: Any, args: Any
    ) -> None:
        owner: str | None = None
        frame: Frame | None = None
        try:
            owner = self._owner_of(handle._context)  # noqa: SLF001
            code = _code_of(callback, args)
            if isinstance(code, CodeType):
                frame = (code.co_filename, code.co_name, code.co_firstlineno)
            else:
                frame = ("", code, 0)
        except Exception:  # noqa: BLE001
            pass
        self._slow.append((begin, end, owner, frame))
        if self._on_slow is not None:
            self._on_slow(begin, end, frame)

    def _note(
        self, begin: float, end: float, handle: Any, callback: Any, args: Any
    ) -> None:
        assert self._log is not None
        try:
            key = (
                self._owner_of(handle._context),  # noqa: SLF001
                _code_of(callback, args),
            )
        except Exception:  # noqa: BLE001
            key = (None, "unknown")
        self._log.add(key, begin, end - begin)

    def longest_between(
        self, start: float, end: float
    ) -> tuple[str | None, Frame | None] | None:
        """Return the callback that filled most of a period."""
        best: tuple[str | None, Frame | None] | None = None
        best_overlap = (end - start) / 2
        for begin, finish, owner, frame in list(self._slow):
            overlap = min(finish, end) - max(begin, start)
            if overlap >= best_overlap:
                best_overlap = overlap
                best = (owner, frame)
        return best


def _code_of(callback: Any, args: Any) -> CodeType | str:
    """Find the code behind a callback, or its name if it is not Python code."""
    owner = getattr(callback, "__self__", None)
    if isinstance(owner, asyncio.Task):
        coro = owner.get_coro()
        code = getattr(coro, "cr_code", None) or getattr(coro, "gi_code", None)
        return code or type(coro).__name__
    # Home Assistant's timers keep the integration's function in these places.
    if action := getattr(owner, "action", None):
        callback = getattr(action, "target", action)
    elif args and (target := getattr(args[0], "target", None)):
        callback = target
    while hasattr(callback, "func"):
        callback = callback.func
    if code := getattr(callback, "__code__", None):
        return code
    return getattr(callback, "__qualname__", None) or type(callback).__name__
