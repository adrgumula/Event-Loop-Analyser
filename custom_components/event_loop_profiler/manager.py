"""Run sessions and keep their reports."""

import asyncio
import importlib.metadata
import ipaddress
import logging
import re
import threading
import time
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from types import CodeType
from typing import Any
from urllib.parse import urlsplit

from homeassistant.config_entries import current_entry
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration

from .advice import suggest
from .aggregate import Summary
from .attribution import (
    CORE,
    SYSTEM,
    UNATTRIBUTED,
    Frame,
    find_culprit,
    short_path,
)
from .const import (
    DEEP_LIMIT_SECONDS,
    DEFAULT_CRITICAL_MS,
    DEFAULT_MEDIUM_MS,
    DEFAULT_THRESHOLD_MS,
    DOMAIN,
    MAX_REPORTS,
    MAX_THRESHOLD_MS,
    MIN_THRESHOLD_MS,
    MODE_DEEP,
    MODE_LIGHT,
    STATE_IDLE,
    STATE_PAUSED,
    STATE_RUNNING,
    TOP_CAUSES,
)
from .deep import (
    CallbackTimer,
    DeepModeUnavailable,
    EventKey,
    EventLog,
    leading_groups,
)
from .startup import StartupHistory, async_startup_report
from .watcher import Freeze, Watcher

_LOGGER = logging.getLogger(__name__)

_DEFAULT_SETTINGS: dict[str, Any] = {
    "mode": MODE_LIGHT,
    "threshold_ms": DEFAULT_THRESHOLD_MS,
    "medium_ms": DEFAULT_MEDIUM_MS,
    "critical_ms": DEFAULT_CRITICAL_MS,
    "resume_after_restart": True,
    "verbose": False,
    "startup_times": False,
}

_SECONDS = ("total", "longest")
_SPECIAL_NAMES = {
    CORE: "Home Assistant itself",
    UNATTRIBUTED: "Unattributed",
    SYSTEM: "Whole computer",
}


class ProfilerManager:
    """Own the one session that can run at a time."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start idle."""
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, DOMAIN)
        self._lock = asyncio.Lock()
        self.settings = dict(_DEFAULT_SETTINGS)
        self.startups = StartupHistory(hass)
        self.reports: list[dict[str, Any]] = []
        self.state = STATE_IDLE
        self.resume_wanted = False
        self._mode = MODE_LIGHT
        self._used_deep = False
        self._session_settings: dict[str, Any] = {}
        self._summary: Summary | None = None
        self._watcher: Watcher | None = None
        self._timer: CallbackTimer | None = None
        self._events: EventLog | None = None
        self._slow_waiting: list[tuple[float, float, Frame | None]] = []
        self._cancel_check: CALLBACK_TYPE | None = None
        self._cancel_limit: CALLBACK_TYPE | None = None
        self._deep_until: float | None = None
        self._deep_left = 0.0
        self._started_at = ""
        self._watched = 0.0
        self._resumed_at = 0.0
        self._notes: list[str] = []

    async def async_load(self) -> None:
        """Read settings and old reports."""
        data = await self._store.async_load() or {}
        for key in _DEFAULT_SETTINGS:
            if key in data.get("settings", {}):
                self.settings[key] = data["settings"][key]
        self.reports = data.get("reports", [])
        self.resume_wanted = bool(data.get("running"))
        await self.startups.async_load()

    async def async_startup(self) -> dict[str, Any] | None:
        """Report the last startup, and save it. Does nothing if this is off."""
        if not self.settings["startup_times"]:
            return None
        report = await async_startup_report(self.hass)
        await self.startups.async_add(report)
        return report

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "settings": self.settings,
                "reports": self.reports,
                "running": self.state != STATE_IDLE or self.resume_wanted,
            }
        )

    async def async_update_settings(self, changes: Mapping[str, Any]) -> None:
        """Change the settings for the next session."""
        merged = self.settings | {
            key: value for key, value in changes.items() if key in _DEFAULT_SETTINGS
        }
        if not (
            MIN_THRESHOLD_MS
            <= merged["threshold_ms"]
            < merged["medium_ms"]
            < merged["critical_ms"]
            <= MAX_THRESHOLD_MS
        ):
            raise HomeAssistantError(
                f"The limits must rise from the delay level (at least "
                f"{MIN_THRESHOLD_MS} ms) to medium to critical"
            )
        self.settings = merged
        await self._async_save()

    async def async_start(self) -> None:
        """Begin a new session."""
        async with self._lock:
            if self.state != STATE_IDLE:
                raise HomeAssistantError("A session is already running")
            settings = dict(self.settings)
            owners = await self.hass.async_add_executor_job(
                _library_owners, self._requirements()
            )
            self._session_settings = settings
            self._mode = settings["mode"]
            self._used_deep = False
            self._notes = []
            self._watched = 0.0
            self._started_at = datetime.now(UTC).isoformat()
            self._deep_left = DEEP_LIMIT_SECONDS
            self._summary = Summary(
                settings["medium_ms"] / 1000,
                settings["critical_ms"] / 1000,
                owners,
                self._deep_lookup,
            )
            self._events = EventLog() if settings["verbose"] else None
            self._begin_watching()
            self.state = STATE_RUNNING
            self.resume_wanted = False
            await self._async_save()

    async def async_pause(self) -> None:
        """Stop watching but keep the session."""
        async with self._lock:
            if self.state != STATE_RUNNING:
                raise HomeAssistantError("No session is running")
            # Say so first, so that nothing else acts on a running session.
            self.state = STATE_PAUSED
            await self._async_end_watching()

    async def async_resume(self) -> None:
        """Continue a paused session."""
        async with self._lock:
            if self.state != STATE_PAUSED:
                raise HomeAssistantError("No session is paused")
            self._begin_watching()
            self.state = STATE_RUNNING

    async def async_stop(self, restarting: bool = False) -> dict[str, Any]:
        """End the session and keep its report."""
        async with self._lock:
            if self.state == STATE_IDLE:
                raise HomeAssistantError("No session is running")
            was_running = self.state == STATE_RUNNING
            if was_running:
                await self._async_end_watching()
            if restarting:
                self._notes.append("Home Assistant stopped during this session.")
            report = self.build_report()
            report["id"] = uuid.uuid4().hex
            report["ended"] = datetime.now(UTC).isoformat()
            # A scan without any result is shown, but not worth keeping.
            report["saved"] = bool(report["freezes"] or report["verbose"])
            if report["saved"]:
                self.reports = [report, *self.reports][:MAX_REPORTS]
            self.state = STATE_IDLE
            self._summary = None
            self._events = None
            self.resume_wanted = (
                restarting and was_running and self.settings["resume_after_restart"]
            )
            await self._async_save()
            return report

    async def async_delete_report(self, report_id: str) -> None:
        """Forget one report."""
        self.reports = [item for item in self.reports if item["id"] != report_id]
        await self._async_save()

    async def async_remove_data(self) -> None:
        """Delete everything that was saved."""
        await self._store.async_remove()
        await self.startups.async_remove_data()

    async def async_shutdown(self) -> None:
        """Save a running session before Home Assistant stops."""
        if self.state != STATE_IDLE:
            await self.async_stop(restarting=True)

    @callback
    def _begin_watching(self) -> None:
        summary = self._summary
        assert summary is not None
        threshold = self._session_settings["threshold_ms"] / 1000
        deep = self._mode == MODE_DEEP
        if deep or self._events is not None:
            timer = CallbackTimer(
                self.hass.loop, threshold, _entry_domain, self._events, self._slow_event
            )
            try:
                timer.start()
            except DeepModeUnavailable as err:
                _LOGGER.warning("Deep mode is not available: %s", err)
                self._notes.append(
                    "Deep mode and Verbose do not work with this version of Python, "
                    "so light mode was used."
                )
                self._mode = MODE_LIGHT
                self._events = None
            else:
                self._timer = timer
            if self._timer and deep:
                self._used_deep = True
                self._deep_until = time.monotonic() + self._deep_left
                self._cancel_limit = async_call_later(
                    self.hass, self._deep_left, self._deep_limit_reached
                )
        self._watcher = Watcher(
            self.hass.loop, threading.get_ident(), threshold, summary.add
        )
        self._watcher.start()
        self._resumed_at = time.monotonic()

    async def _async_end_watching(self) -> None:
        self._watched += time.monotonic() - self._resumed_at
        if self._deep_until is not None:
            self._deep_left = max(1.0, self._deep_until - time.monotonic())
        if watcher := self._watcher:
            self._watcher = None
            watcher.request_stop()
            await self.hass.async_add_executor_job(watcher.join, 5)
        self._stop_deep()
        if self._cancel_check:
            self._cancel_check()
            self._cancel_check = None
        await self._async_add_missed()

    @callback
    def _slow_event(self, begin: float, end: float, frame: Frame | None) -> None:
        """Check soon if the watcher saw this event too.

        The watcher can miss freezes that are only just long enough.
        """
        self._slow_waiting.append((begin, end, frame))
        if self._cancel_check is None:
            self._cancel_check = async_call_later(self.hass, 1, self._check_missed)

    async def _check_missed(self, _now: datetime) -> None:
        self._cancel_check = None
        # The watcher needs a moment to report the newest ones.
        before = time.monotonic() - 0.5
        if self._watcher and (open_since := self._watcher.open_since) is not None:
            before = min(before, open_since)
        await self._async_add_missed(before)
        if self._slow_waiting and self._cancel_check is None and self._timer:
            self._cancel_check = async_call_later(self.hass, 1, self._check_missed)

    async def _async_add_missed(self, before: float = float("inf")) -> None:
        waiting = [item for item in self._slow_waiting if item[1] <= before]
        self._slow_waiting = [item for item in self._slow_waiting if item[1] > before]
        if (summary := self._summary) is None:
            return
        for begin, end, frame in waiting:
            if summary.covers(begin, end):
                continue
            freeze = Freeze(start=begin, duration=end - begin)
            freeze.stacks[(frame,) if frame else ()] = freeze.duration
            freeze.loop_cpu = freeze.duration / 2
            # Finding the line of code reads a file.
            await self.hass.async_add_executor_job(summary.add, freeze)

    @callback
    def _stop_deep(self, keep_timer: bool = False) -> None:
        if self._cancel_limit:
            self._cancel_limit()
            self._cancel_limit = None
        self._deep_until = None
        if self._timer and not keep_timer:
            self._timer.stop()
            self._timer = None

    @callback
    def _deep_limit_reached(self, _now: datetime) -> None:
        """Go back to light mode. The session continues."""
        self._cancel_limit = None
        # Verbose needs the timer for the whole session.
        self._stop_deep(keep_timer=self._events is not None)
        self._mode = MODE_LIGHT
        self._notes.append(
            f"Deep mode ended after {DEEP_LIMIT_SECONDS // 60} minutes. "
            "The session went on in light mode."
        )

    def _deep_lookup(self, start: float, end: float) -> Any:
        timer = self._timer
        return timer.longest_between(start, end) if timer else None

    def _requirements(self) -> dict[str, list[str]]:
        """List the libraries of every integration in use."""
        result = {}
        for domain in {name.split(".")[-1] for name in self.hass.config.components}:
            try:
                integration = async_get_loaded_integration(self.hass, domain)
            except IntegrationNotLoaded:
                continue
            result[domain] = list(integration.requirements)
        return result

    @property
    def watched_seconds(self) -> float:
        """Return how long the session watched, without pauses."""
        if self.state == STATE_RUNNING and self._watcher is not None:
            return self._watched + time.monotonic() - self._resumed_at
        return self._watched

    def status(self) -> dict[str, Any]:
        """Describe the current state for the page."""
        running = self.state != STATE_IDLE
        return {
            "state": self.state,
            "mode": self._mode if running else self.settings["mode"],
            "settings": self.settings,
            "deep_seconds_left": (
                max(0, round(self._deep_until - time.monotonic()))
                if self._deep_until is not None
                else None
            ),
            "current": self.build_report(live=True) if running else None,
            "history": [
                {
                    "id": item["id"],
                    "started": item["started"],
                    "watched_s": item["watched_s"],
                    "freezes": item["freezes"],
                    "frozen_ms": item["frozen_ms"],
                    "top": item["causes"][0]["name"] if item["causes"] else None,
                    "verbose": item.get("verbose", False),
                }
                for item in self.reports
            ],
        }

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        """Return one saved report."""
        return next((item for item in self.reports if item["id"] == report_id), None)

    def build_report(self, live: bool = False) -> dict[str, Any]:
        """Describe the session so far."""
        assert self._summary is not None
        report = self._summary.snapshot()
        report["causes"] = [self._name(cause) for cause in report["causes"][:50]]
        report |= {
            "id": None,
            "started": self._started_at,
            "ended": None,
            "watched_s": round(self.watched_seconds),
            "watched_ms": round(self.watched_seconds * 1000),
            "mode": MODE_DEEP if self._used_deep else MODE_LIGHT,
            "threshold_ms": self._session_settings["threshold_ms"],
            "medium_ms": self._session_settings["medium_ms"],
            "critical_ms": self._session_settings["critical_ms"],
            "ha_version": HA_VERSION,
            "top": TOP_CAUSES,
            "notes": list(self._notes),
            "verbose": self._events is not None,
            "short": self._short_events(live) if self._events is not None else None,
        }
        for item in report["recent"]:
            item["name"] = self._display_name(item["domain"])
        return report

    def _short_events(self, live: bool) -> dict[str, Any]:
        """Describe the events below the delay level."""
        log = self._events
        assert log is not None and self._summary is not None
        owners = self._summary.library_owner

        def source(key: EventKey) -> dict[str, Any]:
            owner, code = key
            file, function, line, domain = "", str(code), 0, None
            if isinstance(code, CodeType):
                file, function = short_path(code.co_filename), code.co_qualname
                line = code.co_firstlineno
                culprit = find_culprit((((code.co_filename, function, line)),), owners)
                domain = culprit.domain if culprit else None
            if domain is None or domain == CORE:
                domain = owner or domain or UNATTRIBUTED
            return {
                "domain": domain,
                "name": (
                    "Other code"
                    if domain == UNATTRIBUTED
                    else self._display_name(domain)
                ),
                "file": file,
                "function": function,
                "line": line,
            }

        merged: dict[tuple[str, str, str, int], dict[str, Any]] = {}
        for key, (count, total, longest) in log.groups.items():
            item = source(key)
            place = (item["domain"], item["file"], item["function"], item["line"])
            group = merged.setdefault(
                place, item | {"count": 0, "total": 0.0, "longest": 0.0}
            )
            group["count"] += int(count)
            group["total"] += total
            group["longest"] = max(group["longest"], longest)
        groups = leading_groups(list(merged.values()), 50 if live else 200)
        now, clock = time.time(), time.monotonic()
        recent = list(log.recent)
        return {
            "count": log.count,
            "listed": log.listed,
            "sources": len(merged),
            "groups": [
                {key: value for key, value in item.items() if key not in _SECONDS}
                | {
                    "total_ms": round(item["total"] * 1000, 1),
                    "longest_ms": round(item["longest"] * 1000, 2),
                }
                for item in groups
            ],
            "events": [
                source(key)
                | {"at": now - (clock - begin), "ms": round(duration * 1000, 1)}
                for begin, duration, key in recent[-(100 if live else len(recent)) :]
            ],
        }

    def _display_name(self, domain: str) -> str:
        if domain in _SPECIAL_NAMES:
            return _SPECIAL_NAMES[domain]
        try:
            return async_get_loaded_integration(self.hass, domain).name
        except IntegrationNotLoaded:
            return domain

    def _name(self, cause: dict[str, Any]) -> dict[str, Any]:
        """Add the name and the type of an integration."""
        domain = cause["domain"]
        if domain == CORE:
            return cause | {
                "name": "Home Assistant itself",
                "type": "core",
                "waits_on": None,
                "version": None,
                "issue_tracker": None,
                "suggestion": suggest("core"),
            }
        name, kind, version, tracker = domain, "custom", None, None
        try:
            integration = async_get_loaded_integration(self.hass, domain)
        except IntegrationNotLoaded:
            pass
        else:
            name = integration.name
            kind = "builtin" if integration.is_built_in else "custom"
            version = str(integration.version) if integration.version else None
            tracker = integration.issue_tracker
        waits_on = None
        if cause["cpu_share"] <= 0.3:
            waits_on = _neighbour(
                [
                    (entry.source, entry.data)
                    for entry in self.hass.config_entries.async_entries(domain)
                ]
            )
        return cause | {
            "name": name,
            "type": kind,
            "waits_on": waits_on,
            "version": version,
            "issue_tracker": tracker,
            "suggestion": suggest(kind),
        }


def _entry_domain(context: Any) -> str | None:
    """Return the integration that a callback was started for."""
    entry = context.get(current_entry)
    return entry.domain if entry is not None else None


def _library_owners(requirements: dict[str, list[str]]) -> dict[str, str]:
    """Map importable packages to the only integration that needs them."""
    wanted: dict[str, set[str]] = {}
    for domain, items in requirements.items():
        for item in items:
            project = re.split(r"[<>=!~;\[ @]", item, maxsplit=1)[0]
            wanted.setdefault(_normal(project), set()).add(domain)
    owners: dict[str, str] = {}
    for package, projects in importlib.metadata.packages_distributions().items():
        users: set[str] = set()
        for project in projects:
            users |= wanted.get(_normal(project), set())
        if len(users) == 1:
            owners[package] = users.pop()
    return owners


def _normal(project: str) -> str:
    return re.sub(r"[-_.]+", "-", project).lower()


def _neighbour(entries: list[tuple[str, Mapping[str, Any]]]) -> str | None:
    """Tell if an integration talks to an add-on or container beside it.

    Only the kind is kept. Addresses never end up in a report.
    """
    if any(source == "hassio" for source, _ in entries):
        return "addon"
    for _, data in entries:
        for key in ("host", "url", "broker", "base_url"):
            value = data.get(key)
            if not isinstance(value, str) or not value:
                continue
            host = urlsplit(value).hostname if "://" in value else value.split(":")[0]
            if host and _is_beside(host):
                return "container"
    return None


def _is_beside(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # Containers reach each other by plain names, without a dot.
        return "." not in host
    return address.is_loopback or address in ipaddress.ip_network("172.16.0.0/12")
