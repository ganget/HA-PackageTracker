"""Provider abstraction: one class per carrier (or aggregator)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from aiohttp import ClientSession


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
