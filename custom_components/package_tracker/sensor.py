"""Sensors: status counts, next delivery, and per-parcel status / ETA."""
from __future__ import annotations

from datetime import date, datetime, timedelta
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
    """Earliest expected delivery.

    A timestamp when the carrier gave a time, otherwise just the day (date).
    On the same day, a parcel with a known time sorts before a day-only one.
    """

    _attr_translation_key = "next_delivery"

    def __init__(self, coordinator: PackageCoordinator) -> None:
        super().__init__(coordinator, "next_delivery")

    def _next(self) -> tuple[dict[str, Any], datetime, bool] | None:
        now = dt_util.utcnow()
        today = dt_util.as_local(now).date()
        best = None
        best_key = None
        for p in self.coordinator.active_parcels():
            eta = dt_util.parse_datetime(p["eta"]) if p["eta"] else None
            if not eta:
                continue
            has_time = p.get("eta_has_time", True)
            local_day = dt_util.as_local(eta).date()
            if has_time:
                if eta < now - timedelta(hours=1):
                    continue
            elif local_day < today:  # a day-only ETA stays valid all day long
                continue
            key = (local_day, 0 if has_time else 1, eta)
            if best_key is None or key < best_key:
                best, best_key = (p, eta, has_time), key
        return best

    @property
    def device_class(self) -> SensorDeviceClass:
        nxt = self._next()
        return SensorDeviceClass.DATE if nxt and not nxt[2] else SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | date | None:
        nxt = self._next()
        if not nxt:
            return None
        _, eta, has_time = nxt
        return eta if has_time else dt_util.as_local(eta).date()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        nxt = self._next()
        if not nxt:
            return {}
        p, _, has_time = nxt
        return {
            "name": p["name"],
            "carrier": p["carrier"],
            "tracking_number": p["tracking_number"],
            "time_known": has_time,
        }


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
    """Expected delivery: a timestamp, or only the day when no time is known."""

    _attr_translation_key = "parcel_eta"

    def __init__(self, coordinator: PackageCoordinator, subentry_id: str) -> None:
        super().__init__(coordinator, subentry_id, "eta")

    def _day_only(self) -> bool:
        p = self.parcel
        return bool(p and p["eta"] and not p.get("eta_has_time", True))

    @property
    def device_class(self) -> SensorDeviceClass:
        return SensorDeviceClass.DATE if self._day_only() else SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | date | None:
        p = self.parcel
        if not p or p["status"] == Status.DELIVERED or not p["eta"]:
            return None
        eta = dt_util.parse_datetime(p["eta"])
        if eta is None:
            return None
        return dt_util.as_local(eta).date() if self._day_only() else eta

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        p = self.parcel or {}
        return {"time_known": p.get("eta_has_time", True), "window_end": p.get("eta_end")}
