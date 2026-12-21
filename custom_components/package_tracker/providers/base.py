"""Provider abstraction: one class per carrier."""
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
    """Temporary or configuration problem; keep the package, retry later."""


class NotFound(ProviderError):
    """Carrier does not know this tracking number (yet)."""


class Provider(ABC):
    name: str

    def __init__(self, session: ClientSession) -> None:
        self._session = session

    @abstractmethod
    async def track(
        self, tracking_number: str, postal_code: str | None = None
    ) -> TrackingResult:
        """Return the current state of one shipment."""
