"""Calendar of expected deliveries (all-day events when no time is known)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import PackageCoordinator
from .entity import PackageGlobalEntity

PARALLEL_UPDATES = 0
DEFAULT_LENGTH = timedelta(hours=1)


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([DeliveryCalendar(entry.runtime_data)])


def _as_dt(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return dt_util.start_of_local_day(value)


class DeliveryCalendar(PackageGlobalEntity, CalendarEntity):
    _attr_translation_key = "deliveries"

    def __init__(self, coordinator: PackageCoordinator) -> None:
        super().__init__(coordinator, "deliveries")

    def _events(self) -> list[CalendarEvent]:
        events = []
        for p in self.coordinator.active_parcels():
            eta = dt_util.parse_datetime(p["eta"]) if p["eta"] else None
            if not eta:
                continue
            if p.get("eta_has_time", True):
                end = dt_util.parse_datetime(p["eta_end"]) if p.get("eta_end") else None
                start: date | datetime = eta
                end_v: date | datetime = end if end and end > eta else eta + DEFAULT_LENGTH
            else:  # only the day is known: all-day event
                start = dt_util.as_local(eta).date()
                end_v = start + timedelta(days=1)
            events.append(
                CalendarEvent(
                    start=start,
                    end=end_v,
                    summary=f"📦 {p['name']}",
                    description=f"{str(p['carrier']).upper()} {p['tracking_number']}"
                    + (f": {p['description']}" if p["description"] else ""),
                )
            )
        return sorted(events, key=lambda e: _as_dt(e.start))

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.utcnow()
        return next((e for e in self._events() if _as_dt(e.end) >= now), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [
            e for e in self._events() if _as_dt(e.end) > start_date and _as_dt(e.start) < end_date
        ]
