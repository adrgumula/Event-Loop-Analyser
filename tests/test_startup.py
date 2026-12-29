"""Tests for the startup times."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from homeassistant import setup
from homeassistant.core import CoreState

from custom_components.event_loop_profiler import startup


class FakeIntegration:
    """Stand in for an integration."""

    def __init__(self, name: str, built_in: bool) -> None:
        """Remember what the report shows."""
        self.name = name
        self.is_built_in = built_in


@pytest.fixture
def report(monkeypatch):
    """Build a report from the given times and progress."""

    async def integrations(hass, domains):
        return {
            domain: ValueError()
            if domain == "gone"
            else FakeIntegration(domain.title(), domain != "tuya")
            for domain in domains
        }

    def build(
        times,
        progress,
        state=CoreState.running,
        installed="Home Assistant Container",
    ):
        def subscribe(hass, listener):
            if progress:
                listener(progress)
            return lambda: None

        async def system_info(hass):
            return {"installation_type": installed}

        async def started(hass):
            return "2026-12-29T08:00:00+00:00"

        monkeypatch.setattr(startup, "_async_started", started)
        monkeypatch.setattr(startup, "async_get_system_info", system_info)
        monkeypatch.setattr(startup, "Integration", FakeIntegration)
        monkeypatch.setattr(startup, "async_get_integrations", integrations)
        monkeypatch.setattr(setup, "async_get_setup_timings", lambda hass: times)
        monkeypatch.setattr(
            setup, "async_subscribe_bootstrap_progress", subscribe, raising=False
        )
        return asyncio.run(
            startup.async_startup_report(SimpleNamespace(state=state, data={}))
        )

    return build


def _progress(phase, active=None, failed=()):
    return {
        "phase": phase,
        "elapsed": 14.04,
        "integrations": {"total": 5, "done": 4, "failed": list(failed)},
        "active": active or {},
    }


def test_finished_startup_lists_the_slowest_first(report):
    result = report(
        {"cast": 1.5, "tuya": 3.216, "sun": -0.01},
        _progress("running", failed=["gone"]),
    )
    assert result["finished"]
    assert (result["elapsed"], result["done"], result["total"]) == (14.0, 4, 5)
    assert [
        (item["name"], item["type"], item["seconds"]) for item in result["integrations"]
    ] == [("Tuya", "custom", 3.22), ("Cast", "builtin", 1.5), ("Sun", "builtin", 0.0)]
    assert result["failed"] == ["gone"]


def test_running_startup_separates_what_is_still_busy(report):
    result = report(
        {"cast": 1.5, "tuya": 0.2},
        _progress("setup", active={"tuya": 4.0}),
        CoreState.not_running,
    )
    assert not result["finished"]
    assert [item["domain"] for item in result["active"]] == ["tuya"]
    assert [item["domain"] for item in result["integrations"]] == ["cast"]


@pytest.mark.parametrize(
    ("installed", "expected"),
    [
        ("Home Assistant OS", "os"),
        ("Home Assistant Supervised", "supervised"),
        ("Home Assistant Container", "container"),
        ("Unsupported Third Party Container", "container"),
        ("Home Assistant Core", "other"),
    ],
)
def test_names_the_installation(report, installed, expected):
    result = report({"cast": 1.5}, _progress("running"), installed=installed)
    assert result["installation"] == expected


def test_works_without_the_progress_of_newer_versions(report, monkeypatch):
    result = report({"cast": 1.5}, None)
    assert result["finished"]
    assert result["elapsed"] is None
    assert result["total"] is None
    assert len(result["integrations"]) == 1


class FakeStore:
    """Keep the data in memory."""

    def __init__(self, hass, version, key) -> None:
        """Start without data."""
        self.data = None

    async def async_load(self):
        """Return the data."""
        return self.data

    async def async_save(self, data):
        """Keep the data."""
        self.data = data


def _saved(day, finished=True):
    return {
        "started": f"2026-12-{day:02}T08:00:00+00:00",
        "finished": finished,
        "ha_version": "2026.12.1",
        "elapsed": 14.0,
        "active": [],
        "integrations": [{"domain": "cast", "name": "Cast", "seconds": 1.5}],
    }


async def test_history_saves_each_finished_startup_once(monkeypatch):
    monkeypatch.setattr(startup, "Store", FakeStore)
    history = startup.StartupHistory(None)
    await history.async_load()
    await history.async_add(_saved(1, finished=False))
    assert history.items == []
    await asyncio.gather(*(history.async_add(_saved(1)) for _ in range(3)))
    await history.async_add(_saved(2))
    assert [item["started"][8:10] for item in history.overview()] == ["02", "01"]
    assert history.overview()[0]["slowest"] == "Cast"
    # A deleted startup must not come back while Home Assistant keeps running.
    await history.async_delete(_saved(2)["started"])
    await history.async_add(_saved(2))
    assert [item["started"][8:10] for item in history.items] == ["01"]


async def test_history_is_bounded(monkeypatch):
    monkeypatch.setattr(startup, "Store", FakeStore)
    history = startup.StartupHistory(None)
    for day in range(1, 26):
        await history.async_add(_saved(day))
    assert len(history.items) == startup.MAX_STARTUPS
    assert history.items[0]["started"].startswith("2026-12-25")


def test_start_time_is_when_the_process_began():
    began = datetime.fromisoformat(startup._process_started())
    age = (datetime.now(UTC) - began).total_seconds()
    assert 0 <= age < 600
