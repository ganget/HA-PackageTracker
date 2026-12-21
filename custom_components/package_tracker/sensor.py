"""Sensors: status counts, next delivery, and per-parcel status / ETA."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import SUBENTRY_PARCEL
from .coordinator import PackageCoordinator
from .entity import PackageGlobalEntity, PackageParcelEntity
from .providers.base import Status

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: PackageCoordinator = entry.runtime_data
    async_add_entities(
        [StatusCountSensor(coordinator, s) for s in Status if s != Status.UNKNOWN]
        + [NextDeliverySensor(coordinator)]
    )
    for sid, sub in entry.subentries.items():
        if sub.subentry_type != SUBENTRY_PARCEL:
            continue
        async_add_entities(
            [ParcelStatusSensor(coordinator, sid), ParcelEtaSensor(coordinator, sid)],
            config_subentry_id=sid,
        )


class StatusCountSensor(PackageGlobalEntity, SensorEntity):
    _attr_native_unit_of_measurement = "parcels"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: PackageCoordinator, status: Status) -> None:
        super().__init__(coordinator, status.value)
        self._status = status
        self._attr_translation_key = status.value

    def _matching(self) -> list[dict[str, Any]]:
        return [
            p for p in (self.coordinator.data or {}).values() if p["status"] == self._status.value
        ]

    @property
    def native_value(self) -> int:
        return len(self._matching())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "parcels": [
                {
                    "name": p["name"],
                    "carrier": p["carrier"],
                    "tracking_number": p["tracking_number"],
                    "description": p["description"],
                    "location": p["location"],
                    "eta": p["eta"],
                }
                for p in self._matching()
            ]
        }


class NextDeliverySensor(PackageGlobalEntity, SensorEntity):
    _attr_translation_key = "next_delivery"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: PackageCoordinator) -> None:
        super().__init__(coordinator, "next_delivery")

    def _next(self) -> tuple[datetime | None, dict[str, Any] | None]:
        horizon = dt_util.utcnow() - timedelta(hours=1)
        best: tuple[datetime | None, dict[str, Any] | None] = (None, None)
        for p in self.coordinator.active_parcels():
            eta = dt_util.parse_datetime(p["eta"]) if p["eta"] else None
            if eta and eta >= horizon and (best[0] is None or eta < best[0]):
                best = (eta, p)
        return best

    @property
    def native_value(self) -> datetime | None:
        return self._next()[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        _, p = self._next()
        if not p:
            return {}
        return {"name": p["name"], "carrier": p["carrier"], "tracking_number": p["tracking_number"]}


class ParcelStatusSensor(PackageParcelEntity, SensorEntity):
    _attr_translation_key = "parcel_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [s.value for s in Status]

    def __init__(self, coordinator: PackageCoordinator, subentry_id: str) -> None:
        super().__init__(coordinator, subentry_id, "status")

    @property
    def native_value(self) -> str | None:
        return self.parcel["status"] if self.parcel else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        p = self.parcel or {}
        return {
            "carrier": p.get("carrier"),
            "tracking_number": p.get("tracking_number"),
            "description": p.get("description"),
            "location": p.get("location"),
            "last_event": p.get("updated"),
        }


class ParcelEtaSensor(PackageParcelEntity, SensorEntity):
    _attr_translation_key = "parcel_eta"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: PackageCoordinator, subentry_id: str) -> None:
        super().__init__(coordinator, subentry_id, "eta")

    @property
    def native_value(self) -> datetime | None:
        p = self.parcel
        if not p or p["status"] == Status.DELIVERED or not p["eta"]:
            return None
        return dt_util.parse_datetime(p["eta"])
