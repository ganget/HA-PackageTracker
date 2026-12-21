"""Coordinator: stores packages, polls carriers, fires status-change events."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    EVENT_STATUS_CHANGED,
    KEEP_DELIVERED_DAYS,
    UPDATE_INTERVAL,
)
from .providers.base import NotFound, Provider, ProviderError, Status

_LOGGER = logging.getLogger(__name__)


def _key(carrier: str, number: str) -> str:
    return f"{carrier}:{number.strip().upper()}"


class PackageCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        providers: dict[str, Provider],
        store: Store,
    ) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN, config_entry=entry, update_interval=UPDATE_INTERVAL
        )
        self.providers = providers
        self._store = store
        self.packages: dict[str, dict] = {}

    async def async_load(self) -> None:
        self.packages = await self._store.async_load() or {}

    async def async_add_package(
        self, carrier: str, number: str, postal_code: str | None, name: str | None
    ) -> None:
        self.packages[_key(carrier, number)] = {
            "carrier": carrier,
            "tracking_number": number.strip().upper(),
            "postal_code": postal_code,
            "name": name or number,
            "status": Status.UNKNOWN,
            "description": None,
            "location": None,
            "updated": None,
            "eta": None,
            "delivered_at": None,
        }
        await self._store.async_save(self.packages)
        await self.async_request_refresh()

    async def async_remove_package(self, number: str) -> None:
        number = number.strip().upper()
        for k in [k for k, p in self.packages.items() if p["tracking_number"] == number]:
            del self.packages[k]
        await self._store.async_save(self.packages)
        self.async_set_updated_data(self.packages)

    async def _async_update_data(self) -> dict[str, dict]:
        now = dt_util.utcnow()
        for key, pkg in list(self.packages.items()):
            if pkg["status"] == Status.DELIVERED:
                done = dt_util.parse_datetime(pkg["delivered_at"] or "")
                if done and now - done > timedelta(days=KEEP_DELIVERED_DAYS):
                    del self.packages[key]
                continue

            provider = self.providers.get(pkg["carrier"])
            if provider is None:
                continue
            try:
                res = await provider.track(pkg["tracking_number"], pkg["postal_code"])
            except NotFound:
                _LOGGER.debug("%s not known by carrier yet", key)
                continue
            except ProviderError as err:
                _LOGGER.warning("%s: %s", key, err)
                continue

            old = pkg["status"]
            pkg.update(
                status=res.status.value,
                description=res.description,
                location=res.location,
                updated=res.updated.isoformat() if res.updated else None,
                eta=res.eta.isoformat() if res.eta else None,
            )
            if res.status == Status.DELIVERED and not pkg["delivered_at"]:
                pkg["delivered_at"] = now.isoformat()
            if old != res.status.value:
                self.hass.bus.async_fire(
                    EVENT_STATUS_CHANGED,
                    {
                        "carrier": pkg["carrier"],
                        "tracking_number": pkg["tracking_number"],
                        "name": pkg["name"],
                        "old_status": old,
                        "new_status": res.status.value,
                        "description": res.description,
                        "location": res.location,
                        "eta": pkg["eta"],
                    },
                )
        await self._store.async_save(self.packages)
        return self.packages
