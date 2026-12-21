"""Config flow: credentials (validated), reauth/reconfigure, options, parcel subentries."""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
)

from .const import (
    CONF_CARRIER,
    CONF_DHL_API_KEY,
    CONF_KEEP_DELIVERED_DAYS,
    CONF_NAME,
    CONF_POSTAL_CODE,
    CONF_QUIET_HOURS,
    CONF_TRACK17_API_KEY,
    CONF_TRACKING_NUMBER,
    CONF_UPS_CLIENT_ID,
    CONF_UPS_CLIENT_SECRET,
    DEFAULT_KEEP_DELIVERED_DAYS,
    DEFAULT_QUIET_HOURS,
    DOMAIN,
    SUBENTRY_PARCEL,
)
from .providers import available_carriers
from .providers.base import AuthError, ProviderError
from .providers.dhl import DHLProvider
from .providers.track17 import Track17Provider
from .providers.ups import UPSProvider

CRED_KEYS = (
    CONF_DHL_API_KEY,
    CONF_UPS_CLIENT_ID,
    CONF_UPS_CLIENT_SECRET,
    CONF_TRACK17_API_KEY,
)

CRED_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_DHL_API_KEY): TextSelector(),
        vol.Optional(CONF_UPS_CLIENT_ID): TextSelector(),
        vol.Optional(CONF_UPS_CLIENT_SECRET): TextSelector(),
        vol.Optional(CONF_TRACK17_API_KEY): TextSelector(),
    }
)


def clean_number(value: str) -> str:
    return re.sub(r"[\s\-]", "", value).upper()


def clean_postal(value: str | None) -> str | None:
    if not value:
        return None
    return re.sub(r"\s+", "", value).upper() or None


def _clean_credentials(user_input: Mapping[str, Any]) -> dict[str, str]:
    return {k: v.strip() for k in CRED_KEYS if (v := user_input.get(k)) and v.strip()}


async def _validate_credentials(hass, data: Mapping[str, str]) -> dict[str, str]:
    """Test each supplied credential; return {field: error_key}."""
    session = async_get_clientsession(hass)
    errors: dict[str, str] = {}

    async def check(field: str, provider) -> None:
        try:
            await provider.validate()
        except AuthError:
            errors[field] = "invalid_auth"
        except ProviderError:
            errors[field] = "cannot_connect"

    if key := data.get(CONF_DHL_API_KEY):
        await check(CONF_DHL_API_KEY, DHLProvider(session, key))

    cid, secret = data.get(CONF_UPS_CLIENT_ID), data.get(CONF_UPS_CLIENT_SECRET)
    if bool(cid) != bool(secret):
        errors[CONF_UPS_CLIENT_SECRET if cid else CONF_UPS_CLIENT_ID] = "ups_incomplete"
    elif cid and secret:
        await check(CONF_UPS_CLIENT_ID, UPSProvider(session, cid, secret))

    if key := data.get(CONF_TRACK17_API_KEY):
        await check(CONF_TRACK17_API_KEY, Track17Provider(session, key))
    return errors


class PackageTrackerConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_PARCEL: ParcelSubentryFlow}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return PackageOptionsFlow()

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean_credentials(user_input)
            errors = await _validate_credentials(self.hass, data)
            if not errors:
                return self.async_create_entry(title="Package Tracker", data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(CRED_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None) -> ConfigFlowResult:
        return await self._credentials_step("reauth_confirm", user_input, "reauth_successful")

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        return await self._credentials_step("reconfigure", user_input, "reconfigure_successful")

    async def _credentials_step(
        self, step_id: str, user_input, reason: str
    ) -> ConfigFlowResult:
        entry = (
            self._get_reauth_entry() if step_id == "reauth_confirm" else self._get_reconfigure_entry()
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean_credentials(user_input)
            errors = await _validate_credentials(self.hass, data)
            if not errors:
                # Replace (not merge) so a cleared field really removes that carrier.
                return self.async_update_reload_and_abort(entry, data=data, reason=reason)
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                CRED_SCHEMA, user_input if user_input is not None else entry.data
            ),
            errors=errors,
        )


class PackageOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_KEEP_DELIVERED_DAYS: int(user_input[CONF_KEEP_DELIVERED_DAYS]),
                    CONF_QUIET_HOURS: user_input[CONF_QUIET_HOURS],
                }
            )
        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_KEEP_DELIVERED_DAYS,
                    default=opts.get(CONF_KEEP_DELIVERED_DAYS, DEFAULT_KEEP_DELIVERED_DAYS),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=30, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="d"
                    )
                ),
                vol.Required(
                    CONF_QUIET_HOURS, default=opts.get(CONF_QUIET_HOURS, DEFAULT_QUIET_HOURS)
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


class ParcelSubentryFlow(ConfigSubentryFlow):
    """Add a parcel to track (Devices & services -> Package Tracker -> Add parcel)."""

    async def async_step_user(self, user_input=None) -> SubentryFlowResult:
        entry = self._get_entry()
        carriers = available_carriers(entry.data)
        errors: dict[str, str] = {}

        if user_input is not None:
            carrier = user_input[CONF_CARRIER]
            number = clean_number(user_input[CONF_TRACKING_NUMBER])
            postal = clean_postal(user_input.get(CONF_POSTAL_CODE))
            uid = f"{carrier}:{number}"
            if not number:
                errors[CONF_TRACKING_NUMBER] = "invalid_number"
            elif carrier == "postnl" and not postal:
                errors[CONF_POSTAL_CODE] = "postal_code_required"
            elif any(s.unique_id == uid for s in entry.subentries.values()):
                errors["base"] = "already_configured"
            else:
                name = (user_input.get(CONF_NAME) or "").strip() or number
                return self.async_create_entry(
                    title=name,
                    unique_id=uid,
                    data={
                        CONF_CARRIER: carrier,
                        CONF_TRACKING_NUMBER: number,
                        CONF_POSTAL_CODE: postal,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_CARRIER): SelectSelector(
                    SelectSelectorConfig(options=carriers, translation_key="carrier")
                ),
                vol.Required(CONF_TRACKING_NUMBER): TextSelector(),
                vol.Optional(CONF_POSTAL_CODE): TextSelector(),
                vol.Optional(CONF_NAME): TextSelector(),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )
