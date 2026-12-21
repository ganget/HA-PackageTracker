"""Provider abstraction: one class per carrier (or aggregator)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from aiohttp import ClientSession
from homeassistant.util import dt as dt_util


class Status(StrEnum):
    PRE_TRANSIT = "pre_transit"
    IN_TRANSIT = "in_transit"
    OUT_FOR_DELIVERY = "out_for_delivery"
    READY_FOR_PICKUP = "ready_for_pickup"
    DELIVERED = "delivered"
    EXCEPTION = "exception"
    UNKNOWN = "unknown"


@dataclass
class TrackingResult:
    status: Status
    description: str | None = None
    location: str | None = None
    updated: datetime | None = None
    eta: datetime | None = None
    eta_has_time: bool = True  # False: carrier only knows the day
    eta_end: datetime | None = None  # end of the delivery window, if any


def parse_eta(raw: object) -> tuple[datetime | None, bool]:
    """Parse a carrier ETA. Returns (aware datetime, has_time).

    Carriers often know only the *day*. That arrives as a bare date, a naive
    datetime, or exactly 00:00 local time. A midnight "time" is not a real
    delivery time, so it is flagged as day-only instead of being shown as
    "in 55 minutes" the evening before.
    """
    if not isinstance(raw, str) or not raw:
        return None, True
    if len(raw) == 10 and (day := dt_util.parse_date(raw)):
        return dt_util.start_of_local_day(day), False
    parsed = dt_util.parse_datetime(raw)
    if parsed is None:
        return None, True
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
    local = dt_util.as_local(parsed)
    has_time = not (local.hour == 0 and local.minute == 0 and local.second == 0)
    return parsed, has_time


class ProviderError(Exception):
    """Temporary problem; keep the parcel and retry later with backoff."""


class AuthError(ProviderError):
    """Credentials rejected; the user must re-authenticate."""


class RateLimited(ProviderError):
    """The carrier asked us to slow down; pause this provider for a while."""


class NotFound(ProviderError):
    """Carrier does not know this tracking number (yet)."""


class Provider(ABC):
    name: str
    daily_budget: int | None = None  # max calls per UTC day, None = unlimited

    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def validate(self) -> None:
        """Raise AuthError / ProviderError if the credentials do not work."""

    @abstractmethod
    async def track(
        self, tracking_number: str, postal_code: str | None = None
    ) -> TrackingResult:
        """Return the current state of one shipment."""
