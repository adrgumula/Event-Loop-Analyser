"""How long each integration took to set up when Home Assistant started.

Home Assistant measures this itself, during startup only. It begins before
any integration does, so this integration does not have to load first. Finished
startups can be saved here, to compare them later.
"""

import asyncio
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from homeassistant import setup
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.system_info import async_get_system_info
from homeassistant.loader import Integration, async_get_integrations
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, MAX_STARTUPS

_STARTED: HassKey[str] = HassKey(f"{DOMAIN}_process_started")


def _process_started() -> str:
    """Return when this process started. A restart always starts a new one."""
    try:
        # The name in the second field can hold spaces, so begin after it.
        fields = Path("/proc/self/stat").read_text().rpartition(")")[2].split()
        uptime = float(Path("/proc/uptime").read_text().split()[0])
        age = uptime - int(fields[19]) / os.sysconf("SC_CLK_TCK")
    except OSError, ValueError, IndexError:
        age = 0.0
    started = datetime.fromtimestamp(time.time(), UTC) - timedelta(seconds=age)
    return started.isoformat(timespec="seconds")


async def _async_started(hass: HomeAssistant) -> str:
    """Return when this startup began. It also tells the startups apart."""
    if (started := hass.data.get(_STARTED)) is None:
        started = await hass.async_add_executor_job(_process_started)
        # Another call can have been faster, and all must use the same value.
        started = hass.data.setdefault(_STARTED, started)
    return started


@callback
def _progress(hass: HomeAssistant) -> dict[str, Any] | None:
    """Return the progress of the startup, or its summary once it is over.

    Home Assistant 2026.11 does not have this yet.
    """
    subscribe: Callable[..., Callable[[], None]] | None = getattr(
        setup, "async_subscribe_bootstrap_progress", None
    )
    if subscribe is None:
        return None
    received: list[dict[str, Any]] = []
    # The listener is called right away, so there is no need to stay subscribed.
    subscribe(hass, received.append)()
    return received[-1] if received else None


async def _installation(hass: HomeAssistant) -> str:
    """Return how Home Assistant is installed: os, supervised, container or other."""
    info = await async_get_system_info(hass)
    kinds = {
        "Home Assistant OS": "os",
        "Home Assistant Supervised": "supervised",
        "Home Assistant Container": "container",
        "Unsupported Third Party Container": "container",
    }
    return kinds.get(info["installation_type"], "other")


async def async_startup_report(hass: HomeAssistant) -> dict[str, Any]:
    """List the integrations of the last startup, slowest first."""
    seconds = {
        domain: max(0.0, value)
        for domain, value in setup.async_get_setup_timings(hass).items()
    }
    progress = _progress(hass) or {}
    counts = progress.get("integrations", {})
    active: dict[str, float] = progress.get("active", {})
    failed: list[str] = counts.get("failed", [])
    found = await async_get_integrations(hass, {*seconds, *active, *failed})

    def describe(domain: str) -> dict[str, Any]:
        integration = found.get(domain)
        if not isinstance(integration, Integration):
            return {"domain": domain, "name": domain, "type": None}
        return {
            "domain": domain,
            "name": integration.name,
            "type": "builtin" if integration.is_built_in else "custom",
        }

    def ranked(times: dict[str, float]) -> list[dict[str, Any]]:
        return [
            describe(domain) | {"seconds": round(value, 2)}
            for domain, value in sorted(times.items(), key=lambda item: -item[1])
        ]

    finished = (
        hass.state is CoreState.running
        and progress.get("phase", "running") == "running"
    )
    return {
        # The Supervisor may not have answered yet during startup.
        "installation": await _installation(hass) if finished else None,
        "finished": finished,
        "started": await _async_started(hass),
        "ha_version": HA_VERSION,
        "elapsed": round(progress["elapsed"], 1) if progress else None,
        "total": counts.get("total"),
        "done": counts.get("done"),
        "active": ranked(active),
        "failed": [describe(domain)["name"] for domain in failed],
        "integrations": ranked(
            {domain: value for domain, value in seconds.items() if domain not in active}
        ),
    }


class StartupHistory:
    """The startups that were saved, newest first."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start empty."""
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.startups")
        self._lock = asyncio.Lock()
        self._deleted: set[str] = set()
        self.items: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        """Read the saved startups."""
        self.items = (await self._store.async_load() or {}).get("startups", [])

    async def async_add(self, report: dict[str, Any]) -> None:
        """Save a finished startup, once."""
        async with self._lock:
            started = report["started"]
            if (
                not report["finished"]
                or started in self._deleted
                or self.get(started) is not None
            ):
                return
            kept = {key: value for key, value in report.items() if key != "active"}
            self.items = [kept, *self.items][:MAX_STARTUPS]
            await self._async_save()

    async def async_delete(self, started: str) -> None:
        """Forget one startup."""
        async with self._lock:
            # The current one would otherwise be saved again.
            self._deleted.add(started)
            self.items = [item for item in self.items if item["started"] != started]
            await self._async_save()

    async def async_remove_data(self) -> None:
        """Delete everything that was saved."""
        await self._store.async_remove()

    def get(self, started: str) -> dict[str, Any] | None:
        """Find one startup."""
        return next((item for item in self.items if item["started"] == started), None)

    def overview(self) -> list[dict[str, Any]]:
        """List the startups without their integrations."""
        return [
            {
                "started": item["started"],
                "ha_version": item["ha_version"],
                "elapsed": item["elapsed"],
                "count": len(item["integrations"]),
                "slowest": item["integrations"][0]["name"]
                if item["integrations"]
                else None,
            }
            for item in self.items
        ]

    async def _async_save(self) -> None:
        await self._store.async_save({"startups": self.items})
