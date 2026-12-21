"""Binary sensor: is a parcel arriving today?"""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import PackageCoordinator
from .entity import PackageGlobalEntity
from .providers.base import Status

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([ArrivingTodayBinarySensor(entry.runtime_data)])


class ArrivingTodayBinarySensor(PackageGlobalEntity, BinarySensorEntity):
    _attr_translation_key = "arriving_today"

    def __init__(self, coordinator: PackageCoordinator) -> None:
        super().__init__(coordinator, "arriving_today")

    def _today(self) -> list[dict[str, Any]]:
        today = dt_util.as_local(dt_util.utcnow()).date()
        result = []
        for p in self.coordinator.active_parcels():
            if p["status"] == Status.OUT_FOR_DELIVERY:
                result.append(p)
                continue
            eta = dt_util.parse_datetime(p["eta"]) if p["eta"] else None
            if eta and dt_util.as_local(eta).date() == today:
                result.append(p)
        return result

    @property
    def is_on(self) -> bool:
        return bool(self._today())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"parcels": [p["name"] for p in self._today()]}
