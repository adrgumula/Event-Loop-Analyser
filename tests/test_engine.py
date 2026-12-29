"""Tests for the parts that do not need Home Assistant."""

import asyncio
import importlib.util
import json
import threading
import time
from asyncio import events
from pathlib import Path

import pytest

from custom_components.event_loop_profiler.aggregate import Summary
from custom_components.event_loop_profiler.attribution import (
    CORE,
    SYSTEM,
    UNATTRIBUTED,
    find_culprit,
    is_idle,
)
from custom_components.event_loop_profiler.deep import (
    EVENTS_KEPT,
    MAX_EVENT_GROUPS,
    CallbackTimer,
    DeepModeUnavailable,
    EventLog,
    leading_groups,
)
from custom_components.event_loop_profiler.watcher import Freeze, Watcher

SLOW = """
import json
import time

def wait(seconds):
    time.sleep(seconds)

def calculate(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        sum(range(50))

def compiled(numbers):
    return sorted(numbers)

def through_library(library, seconds):
    library.fetch(seconds)
"""
CC = "/config/custom_components"
HA = "/usr/src/homeassistant/homeassistant"
SP = "/usr/local/lib/python3.14/site-packages"


def load(path: Path, source: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def slow(tmp_path):
    return load(tmp_path / "custom_components/slow_demo/sensor.py", SLOW)


async def watch(work, threshold=0.1, summary=None):
    summary = summary or Summary(0.5, 2.0)
    watcher = Watcher(
        asyncio.get_running_loop(), threading.get_ident(), threshold, summary.add
    )
    watcher.start()
    await asyncio.sleep(0.1)
    await work()
    await asyncio.sleep(0.2)
    watcher.request_stop()
    await asyncio.to_thread(watcher.join, 5)
    assert not watcher.is_alive()
    return summary.snapshot()


async def test_finds_line_of_waiting_code(slow):
    async def work():
        slow.wait(0.4)

    result = await watch(work)
    assert result["freezes"] == 1
    assert 350 <= result["frozen_ms"] <= 450
    cause = result["causes"][0]
    assert cause["domain"] == "slow_demo"
    assert cause["cpu_share"] < 0.3
    spot = cause["spots"][0]
    assert (spot["file"], spot["function"], spot["line"]) == (
        "slow_demo/sensor.py",
        "wait",
        6,
    )
    assert spot["code"] == "time.sleep(seconds)"
    assert "sleep" in spot["explanation"]


async def test_finds_calculating_code(slow):
    async def work():
        slow.calculate(0.4)

    cause = (await watch(work))["causes"][0]
    assert cause["domain"] == "slow_demo"
    assert cause["cpu_share"] > 0.6
    assert cause["spots"][0]["function"] == "calculate"


async def test_finds_compiled_code_that_stops_the_watcher(slow):
    import random  # noqa: PLC0415

    numbers = [random.random() for _ in range(1_200_000)]

    async def work():
        slow.compiled(numbers)

    result = await watch(work)
    assert result["freezes"] == 1
    spot = result["causes"][0]["spots"][0]
    assert (spot["function"], spot["line"]) == ("compiled", 14)


async def test_short_blocks_and_idle_time_are_ignored(slow):
    async def work():
        for _ in range(10):
            slow.wait(0.03)
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.5)

    assert (await watch(work))["freezes"] == 0


async def test_delay_level_is_respected(slow):
    async def work():
        slow.wait(0.3)

    assert (await watch(work, threshold=0.5))["freezes"] == 0
    assert (await watch(work, threshold=0.05))["freezes"] == 1


async def test_deep_mode_names_code_and_restores_asyncio(slow):
    original = events.Handle._run
    timer = CallbackTimer(asyncio.get_running_loop(), 0.1, lambda context: "owner")
    timer.start()
    assert events.Handle._run is not original
    begin = time.monotonic()

    async def job():
        time.sleep(0.2)

    await asyncio.create_task(job())
    await asyncio.sleep(0)
    owner, frame = timer.longest_between(begin, time.monotonic())
    assert (owner, frame[1]) == ("owner", "job")
    timer.stop()
    assert events.Handle._run is original


async def test_deep_mode_refuses_when_asyncio_changed(monkeypatch):
    class Other:
        def __init__(self, *args):
            pass

        def _run(self):
            pass

    monkeypatch.setattr(events, "Handle", Other)
    timer = CallbackTimer(asyncio.get_running_loop(), 0.1, lambda context: None)
    with pytest.raises(DeepModeUnavailable):
        timer.start()
    monkeypatch.undo()
    await asyncio.sleep(0)


def test_innermost_integration_wins():
    stack = (
        (f"{SP}/requests/api.py", "get", 73),
        (f"{CC}/cloud/api.py", "fetch", 88),
        (f"{HA}/components/other/sensor.py", "update", 5),
        (f"{HA}/helpers/entity.py", "async_update", 9),
    )
    culprit = find_culprit(stack)
    assert (culprit.domain, culprit.line) == ("cloud", 88)
    assert culprit.library == "requests/api.py, line 73, in get"


def test_carrier_integrations_step_aside():
    base = (f"{HA}/components/sensor/__init__.py", "state", 600)
    custom = (f"{CC}/cloud/sensor.py", "state", 12)
    assert find_culprit((base, custom)).domain == "cloud"
    assert find_culprit((base,)).domain == "sensor"


def test_library_core_and_unknown():
    paho = (f"{SP}/paho/mqtt/client.py", "loop_read", 1)
    assert find_culprit((paho,), {"paho": "mqtt"}).domain == "mqtt"
    core = (f"{HA}/helpers/template.py", "render", 1)
    assert find_culprit((core,)).domain == CORE
    runner = (f"{HA}/runner.py", "run", 1)
    assert find_culprit((("/x/app.py", "f", 1), runner)) is None


def test_idle():
    base = ("/usr/lib/python3.14/asyncio/base_events.py", "_run_once", 1)
    select = ("/usr/lib/python3.14/selectors.py", "select", 1)
    assert is_idle((select, base))
    assert not is_idle((select, (f"{CC}/cloud/api.py", "communicate", 1), base))


def frame(domain, line=1):
    return ((f"{CC}/{domain}/a.py", "f", line),)


def test_shared_freeze_is_split():
    summary = Summary(0.5, 2)
    summary.add(
        Freeze(0, 1.0, {frame("one"): 0.6, frame("two"): 0.35, frame("x"): 0.05})
    )
    result = summary.snapshot()
    assert result["freezes"] == 1
    assert [c["domain"] for c in result["causes"]] == ["one", "two"]
    assert sum(c["total_ms"] for c in result["causes"]) == 1000


def test_severity_and_ranking():
    summary = Summary(0.5, 2)
    for name, seconds in (("a", 0.2), ("b", 0.6), ("c", 2.0)):
        summary.add(Freeze(0, seconds, {frame(name): seconds}))
    result = summary.snapshot()
    assert [c["severity"] for c in result["causes"]] == ["critical", "medium", "low"]
    assert result["severity"] == {"low": 1, "medium": 1, "critical": 1}


def test_system_pause_blames_nobody():
    summary = Summary(0.5, 2)
    summary.add(Freeze(0, 3, {frame("a"): 3}, process_cpu=0.01, starved=2.9))
    result = summary.snapshot()
    assert result["causes"] == []
    assert result["system"]["domain"] == SYSTEM


def test_unknown_is_unattributed_until_deep_mode_names_it():
    stacks = {(("/x/app.py", "f", 1),): 1.0}
    summary = Summary(0.5, 2)
    summary.add(Freeze(0, 1, stacks))
    assert summary.snapshot()["unattributed"]["domain"] == UNATTRIBUTED
    summary = Summary(0.5, 2, deep_lookup=lambda start, end: ("cloud", None))
    summary.add(Freeze(0, 1, stacks))
    assert summary.snapshot()["causes"][0]["domain"] == "cloud"


def test_result_is_bounded_and_plain_data():
    summary = Summary(0.5, 2)
    for index in range(2000):
        summary.add(Freeze(0, 0.2, {frame(f"d{index}", index + 1): 0.2}))
    result = summary.snapshot()
    assert len(result["causes"]) <= 300
    assert len(result["recent"]) == 200
    json.dumps(result)


async def test_verbose_logs_events_below_the_delay_level(slow):
    log = EventLog()
    long = []
    timer = CallbackTimer(
        asyncio.get_running_loop(),
        0.1,
        lambda context: None,
        log,
        lambda begin, end, frame: long.append((end - begin, frame[1])),
    )
    timer.start()
    assert log.count == 0
    loop = asyncio.get_running_loop()
    for seconds in (0.02, 0.03, 0.15):
        loop.call_soon(slow.wait, seconds)
        await asyncio.sleep(0.01)
    loop.call_soon(slow.calculate, 0)
    await asyncio.sleep(0.01)
    timer.stop()
    groups = {getattr(code, "co_name", code): g for (_, code), g in log.groups.items()}
    count, total, longest = groups["wait"]
    assert count == 2
    assert 0.05 <= total < 0.08
    assert 0.03 <= longest < 0.05
    assert "calculate" in groups
    names = [getattr(key[1], "co_name", key[1]) for _, _, key in log.recent]
    assert names.count("wait") == 2
    assert [name for _, name in long] == ["wait"]
    # The event that called stop() still counts, and nothing after it.
    await asyncio.sleep(0.01)
    count = log.count
    await asyncio.sleep(0.02)
    assert log.count == count


def test_event_log_is_bounded():
    log = EventLog()
    for index in range(MAX_EVENT_GROUPS + 1000):
        log.add((None, f"f{index}"), 0.0, 0.002)
    assert log.count == log.listed == MAX_EVENT_GROUPS + 1000
    assert len(log.recent) == EVENTS_KEPT
    assert len(log.groups) == MAX_EVENT_GROUPS + 1
    assert log.groups[(None, "other")][0] == 1000


def test_leading_groups_keep_the_first_of_every_order():
    groups = [
        {"name": "rare", "total": 0.1, "longest": 0.1, "count": 1},
        {"name": "small", "total": 0.2, "longest": 0.01, "count": 2},
        {"name": "often", "total": 0.3, "longest": 0.001, "count": 900},
        {"name": "most", "total": 0.9, "longest": 0.05, "count": 30},
    ]
    assert [item["name"] for item in leading_groups(groups, 1)] == [
        "most",
        "often",
        "rare",
    ]
    assert len(leading_groups(groups, 10)) == 4
    assert leading_groups([], 10) == []


def test_knows_which_events_were_counted_as_freezes():
    summary = Summary(0.5, 2)
    summary.add(Freeze(10, 0.2, {frame("a"): 0.2}))
    assert summary.covers(9.95, 10.15)
    assert not summary.covers(10.19, 10.32)


def test_unattributed_keeps_what_was_seen():
    summary = Summary(0.5, 2)
    summary.add(Freeze(0, 1, {(("/x/app.py", "f", 7),): 1.0}))
    spot = summary.snapshot()["unattributed"]["spots"][0]
    assert (spot["file"], spot["function"], spot["line"]) == ("app.py", "f", 7)


async def test_repeated_compiled_freezes_are_all_found(slow):
    """The lock can be lost at any step of the watcher, not only while it waits."""
    numbers = [((index * 7919) % 600_011) / 7 for index in range(600_000)]
    # One run can be slow by chance, which would put the level above later runs.
    runs = []
    for _ in range(4):
        begin = time.monotonic()
        slow.compiled(numbers)
        runs.append(time.monotonic() - begin)
    level = min(runs) / 2

    async def work():
        for index in range(25):
            slow.compiled(numbers)
            await asyncio.sleep(0.05 + index * 0.003)

    result = await watch(work, threshold=level)
    assert result["freezes"] == 25
    cause = result["causes"][0]
    assert cause["domain"] == "slow_demo"
    assert cause["freezes"] >= 24


async def test_compiled_freezes_right_after_each_other_are_all_found(slow):
    numbers = [((index * 7919) % 1_200_007) / 7 for index in range(1_200_000)]
    begin = time.monotonic()
    slow.compiled(numbers)
    once = time.monotonic() - begin

    spent = []

    async def work():
        for _ in range(15):
            begin = time.monotonic()
            slow.compiled(numbers)
            spent.append(time.monotonic() - begin)
            await asyncio.sleep(0)

    result = await watch(work, threshold=once / 2)
    # Freezes without a break may be counted as one, but no time may get lost.
    assert result["frozen_ms"] >= sum(spent) * 1000 * 0.8
    assert result["system"] is None


def test_compiled_code_is_only_likely_unless_the_timer_confirms_it():
    freeze = Freeze(0, 1, {frame("a"): 1}, process_cpu=1, starved=1)

    def causes(timer_saw):
        summary = Summary(0.5, 2, deep_lookup=lambda start, end: timer_saw)
        summary.add(freeze)
        return [(c["domain"], c["likely"]) for c in summary.snapshot()["causes"]]

    assert causes(None) == [("a", True)]
    assert causes((None, frame("a")[0])) == [("a", False)]
    assert causes((None, frame("b")[0])) == [("b", False)]
