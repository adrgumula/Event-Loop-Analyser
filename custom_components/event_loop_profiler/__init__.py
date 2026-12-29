"""Find out which integration freezes Home Assistant's event loop."""

from datetime import datetime
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PANEL_URL_PATH, STATE_IDLE, STATIC_URL, VERSION
from .manager import ProfilerManager
from .websocket import async_register_commands

type ProfilerConfigEntry = ConfigEntry[ProfilerManager]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register what stays for as long as Home Assistant runs."""
    async_register_commands(hass)
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                STATIC_URL, str(Path(__file__).parent / "frontend"), cache_headers=False
            )
        ]
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ProfilerConfigEntry) -> bool:
    """Set up the sidebar page."""
    manager = ProfilerManager(hass)
    await manager.async_load()
    entry.runtime_data = manager

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name="event-loop-profiler-panel",
        sidebar_title="Loop Profiler",
        sidebar_icon="mdi:timer-alert-outline",
        module_url=f"{STATIC_URL}/panel.js?v={VERSION}",
        require_admin=True,
    )

    async def resume(_hass: HomeAssistant) -> None:
        if manager.resume_wanted and manager.state == STATE_IDLE:
            # Deep mode is for short investigations, so never resume into it.
            manager.settings["mode"] = "light"
            await manager.async_start()

    async def save(_event: Event) -> None:
        await manager.async_shutdown()

    async def save_startup(_now: datetime) -> None:
        await manager.async_startup()

    @callback
    def started(_hass: HomeAssistant) -> None:
        # Home Assistant closes its own summary at the same moment, so wait a little.
        entry.async_on_unload(async_call_later(hass, 5, save_startup))

    entry.async_on_unload(async_at_started(hass, resume))
    entry.async_on_unload(async_at_started(hass, started))
    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, save))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ProfilerConfigEntry) -> bool:
    """Stop watching and remove the page."""
    await entry.runtime_data.async_shutdown()
    frontend.async_remove_panel(hass, PANEL_URL_PATH)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ProfilerConfigEntry) -> None:
    """Delete the saved reports."""
    await ProfilerManager(hass).async_remove_data()
