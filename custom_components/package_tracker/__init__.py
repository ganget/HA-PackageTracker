"""Package Tracker: track parcels from several carriers in Home Assistant."""
from __future__ import annotations

from types import MappingProxyType

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .config_flow import clean_number, clean_postal
from .const import (
    CARRIERS,
    CONF_CARRIER,
    CONF_NAME,
    CONF_POSTAL_CODE,
    CONF_TRACKING_NUMBER,
    DOMAIN,
    STORAGE_VERSION,
    SUBENTRY_PARCEL,
)
from .coordinator import PackageCoordinator
from .providers import build_providers

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CALENDAR,
    Platform.SENSOR,
]

type PackageConfigEntry = ConfigEntry[PackageCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

ADD_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CARRIER): vol.In(CARRIERS),
        vol.Required(CONF_TRACKING_NUMBER): cv.string,
        vol.Optional(CONF_POSTAL_CODE): cv.string,
        vol.Optional(CONF_NAME): cv.string,
    }
)
REMOVE_SCHEMA = vol.Schema({vol.Required(CONF_TRACKING_NUMBER): cv.string})


def _loaded_entry(hass: HomeAssistant) -> PackageConfigEntry:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_configured")
    return entries[0]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def add_package(call: ServiceCall) -> None:
        entry = _loaded_entry(hass)
        carrier = call.data[CONF_CARRIER]
        if carrier not in entry.runtime_data.providers:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="carrier_not_configured",
                translation_placeholders={"carrier": carrier},
            )
        number = clean_number(call.data[CONF_TRACKING_NUMBER])
        postal = clean_postal(call.data.get(CONF_POSTAL_CODE))
        if carrier == "postnl" and not postal:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="postal_code_required"
            )
        uid = f"{carrier}:{number}"
        if any(s.unique_id == uid for s in entry.subentries.values()):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="parcel_exists"
            )
        hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(
                    {
                        CONF_CARRIER: carrier,
                        CONF_TRACKING_NUMBER: number,
                        CONF_POSTAL_CODE: postal,
                    }
                ),
                subentry_type=SUBENTRY_PARCEL,
                title=(call.data.get(CONF_NAME) or "").strip() or number,
                unique_id=uid,
            ),
        )

    async def remove_package(call: ServiceCall) -> None:
        entry = _loaded_entry(hass)
        number = clean_number(call.data[CONF_TRACKING_NUMBER])
        matches = [
            sid
            for sid, s in entry.subentries.items()
            if s.data.get(CONF_TRACKING_NUMBER) == number
        ]
        if not matches:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="parcel_not_found"
            )
        for sid in matches:
            hass.config_entries.async_remove_subentry(entry, sid)

    async def refresh(call: ServiceCall) -> None:
        await _loaded_entry(hass).runtime_data.async_force_refresh()

    hass.services.async_register(DOMAIN, "add_package", add_package, ADD_SCHEMA)
    hass.services.async_register(DOMAIN, "remove_package", remove_package, REMOVE_SCHEMA)
    hass.services.async_register(DOMAIN, "refresh", refresh)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PackageConfigEntry) -> bool:
    providers = build_providers(async_get_clientsession(hass), entry.data)
    coordinator = PackageCoordinator(
        hass, entry, providers, Store(hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}")
    )
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    # Reload when credentials, options or parcels (subentries) change.
    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_entry_updated(hass: HomeAssistant, entry: PackageConfigEntry) -> None:
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: PackageConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: PackageConfigEntry) -> None:
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}").async_remove()
