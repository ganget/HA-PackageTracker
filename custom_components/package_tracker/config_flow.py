"""UI setup: enter the API credentials of the carriers you want to use."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import (
    CONF_DHL_API_KEY,
    CONF_UPS_CLIENT_ID,
    CONF_UPS_CLIENT_SECRET,
    DOMAIN,
)


class PackageTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        if user_input is not None:
            return self.async_create_entry(title="Package Tracker", data=user_input)

        schema = vol.Schema(
            {
                vol.Optional(CONF_DHL_API_KEY): str,
                vol.Optional(CONF_UPS_CLIENT_ID): str,
                vol.Optional(CONF_UPS_CLIENT_SECRET): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)
