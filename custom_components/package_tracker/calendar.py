"""Calendar of expected deliveries."""
from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import PackageCoordinator
from .entity import PackageGlobalEntity

PARALLEL_UPDATES = 0
EVENT_LENGTH = timedelta(hours=1)


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([DeliveryCalendar(entry.runtime_data)])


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
            events.append(
                CalendarEvent(
                    start=eta,
                    end=eta + EVENT_LENGTH,
                    summary=f"📦 {p['name']}",
                    description=f"{str(p['carrier']).upper()} {p['tracking_number']}"
                    + (f": {p['description']}" if p["description"] else ""),
                )
            )
        return sorted(events, key=lambda e: e.start)

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.utcnow()
        return next((e for e in self._events() if e.end >= now), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [e for e in self._events() if e.end > start_date and e.start < end_date]
