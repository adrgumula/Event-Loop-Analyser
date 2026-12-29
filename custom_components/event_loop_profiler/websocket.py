"""The commands that the sidebar page uses. All are for administrators only."""

from collections.abc import Awaitable, Callable
from typing import Any

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import (
    DOMAIN,
    MAX_THRESHOLD_MS,
    MIN_THRESHOLD_MS,
    MODE_DEEP,
    MODE_LIGHT,
)
from .manager import ProfilerManager

_MS = probatio.All(int, probatio.Range(min=MIN_THRESHOLD_MS, max=MAX_THRESHOLD_MS))


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    """Register all commands."""
    for command in (
        ws_status,
        ws_control,
        ws_settings,
        ws_report,
        ws_delete,
        ws_startup,
        ws_startup_get,
        ws_startup_delete,
    ):
        websocket_api.async_register_command(hass, command)


def _manager(hass: HomeAssistant) -> ProfilerManager:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise HomeAssistantError("Event Loop Profiler is not set up")
    return entries[0].runtime_data


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/status"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_status(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the state, the live result and the list of reports."""
    connection.send_result(msg["id"], _manager(hass).status())


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/control",
        probatio.Required("action"): probatio.In(["start", "pause", "resume", "stop"]),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_control(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Start, pause, resume or stop."""
    manager = _manager(hass)
    actions: dict[str, Callable[[], Awaitable[Any]]] = {
        "start": manager.async_start,
        "pause": manager.async_pause,
        "resume": manager.async_resume,
        "stop": manager.async_stop,
    }
    report = await actions[msg["action"]]()
    connection.send_result(
        msg["id"], {"status": manager.status(), "report": report or None}
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/settings",
        probatio.Optional("mode"): probatio.In([MODE_LIGHT, MODE_DEEP]),
        probatio.Optional("threshold_ms"): _MS,
        probatio.Optional("medium_ms"): _MS,
        probatio.Optional("critical_ms"): _MS,
        probatio.Optional("resume_after_restart"): bool,
        probatio.Optional("verbose"): bool,
        probatio.Optional("startup_times"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_settings(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change the settings."""
    manager = _manager(hass)
    await manager.async_update_settings(msg)
    connection.send_result(msg["id"], manager.status())


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/report",
        probatio.Required("report_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_report(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send one saved report."""
    if (report := _manager(hass).get_report(msg["report_id"])) is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This report no longer exists"
        )
        return
    connection.send_result(msg["id"], report)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete",
        probatio.Required("report_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete one saved report."""
    manager = _manager(hass)
    await manager.async_delete_report(msg["report_id"])
    connection.send_result(msg["id"], manager.status())


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/startup"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_startup(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send how long each integration took to start, and the list of startups."""
    manager = _manager(hass)
    report = await manager.async_startup()
    connection.send_result(
        msg["id"],
        {
            "enabled": manager.settings["startup_times"],
            "report": report,
            "history": manager.startups.overview(),
        },
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/startup_get",
        probatio.Required("started"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_startup_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send one saved startup."""
    if (item := _manager(hass).startups.get(msg["started"])) is None:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "This startup no longer exists"
        )
        return
    connection.send_result(msg["id"], item)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/startup_delete",
        probatio.Required("started"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_startup_delete(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete one saved startup."""
    await _manager(hass).startups.async_delete(msg["started"])
    connection.send_result(msg["id"])
