"""Package Tracker: track parcels from several carriers in Home Assistant."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .const import CARRIERS, DOMAIN, STORAGE_KEY, STORAGE_VERSION
from .coordinator import PackageCoordinator
from .providers import build_providers

PLATFORMS = [Platform.SENSOR]

type PackageConfigEntry = ConfigEntry[PackageCoordinator]

ADD_SCHEMA = vol.Schema(
    {
        vol.Required("carrier"): vol.In(CARRIERS),
        vol.Required("tracking_number"): cv.string,
        vol.Optional("postal_code"): cv.string,
        vol.Optional("name"): cv.string,
    }
)
REMOVE_SCHEMA = vol.Schema({vol.Required("tracking_number"): cv.string})


def _coordinator(hass: HomeAssistant) -> PackageCoordinator:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Package Tracker is not set up")
    return entries[0].runtime_data


async def async_setup_entry(hass: HomeAssistant, entry: PackageConfigEntry) -> bool:
    providers = build_providers(async_get_clientsession(hass), dict(entry.data))
    coordinator = PackageCoordinator(
        hass, entry, providers, Store(hass, STORAGE_VERSION, STORAGE_KEY)
    )
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    async def add_package(call: ServiceCall) -> None:
        coord = _coordinator(hass)
        carrier = call.data["carrier"]
        if carrier not in coord.providers:
            raise ServiceValidationError(
                f"No credentials configured for {carrier}"
            )
        if carrier == "postnl" and not call.data.get("postal_code"):
            raise ServiceValidationError("PostNL needs the recipient's postal code")
        await coord.async_add_package(
            carrier,
            call.data["tracking_number"],
            call.data.get("postal_code"),
            call.data.get("name"),
        )

    async def remove_package(call: ServiceCall) -> None:
        await _coordinator(hass).async_remove_package(call.data["tracking_number"])

    if not hass.services.has_service(DOMAIN, "add_package"):
        hass.services.async_register(DOMAIN, "add_package", add_package, ADD_SCHEMA)
        hass.services.async_register(DOMAIN, "remove_package", remove_package, REMOVE_SCHEMA)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PackageConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.services.async_remove(DOMAIN, "add_package")
        hass.services.async_remove(DOMAIN, "remove_package")
    return ok
