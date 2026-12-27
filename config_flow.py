"""Add the profiler from the user interface."""

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class EventLoopProfilerConfigFlow(ConfigFlow, domain=DOMAIN):
    """There is nothing to fill in."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a confirmation."""
        if user_input is not None:
            return self.async_create_entry(title="Event Loop Profiler", data={})
        return self.async_show_form(step_id="user")
