"""DHL Unified Shipment Tracking API (official, free key)."""
from __future__ import annotations

from aiohttp import ClientError, ClientSession
from homeassistant.util import dt as dt_util

from .base import (
    AuthError,
    NotFound,
    Provider,
    ProviderError,
    RateLimited,
    Status,
    TrackingResult,
    parse_eta,
)

URL = "https://api-eu.dhl.com/track/shipments"
SAMPLE_NUMBER = "00340434292135100186"  # from DHL's docs; only used to test the key

STATUS_MAP = {
    "pre-transit": Status.PRE_TRANSIT,
    "transit": Status.IN_TRANSIT,
    "delivered": Status.DELIVERED,
    "failure": Status.EXCEPTION,
    "unknown": Status.UNKNOWN,
}


class DHLProvider(Provider):
    name = "dhl"
    daily_budget = 240  # free tier allows 250 calls/day; keep some headroom

    def __init__(self, session: ClientSession, api_key: str) -> None:
        super().__init__(session)
        self._api_key = api_key

    async def validate(self) -> None:
        try:
            await self.track(SAMPLE_NUMBER)
        except NotFound:
            return  # key accepted, number just unknown

    async def track(self, tracking_number, postal_code=None) -> TrackingResult:
        params = {"trackingNumber": tracking_number, "language": "en"}
        if postal_code:
            params["recipientPostalCode"] = postal_code
        try:
            async with self._session.get(
                URL, params=params, headers={"DHL-API-Key": self._api_key}
            ) as resp:
                if resp.status == 404:
                    raise NotFound(tracking_number)
                if resp.status in (401, 403):
                    raise AuthError("DHL: invalid API key")
                if resp.status == 429:
                    raise RateLimited("DHL: rate limit reached")
                resp.raise_for_status()
                data = await resp.json()
        except ClientError as err:
            raise ProviderError(f"DHL request failed: {err}") from err

        shipments = data.get("shipments") or []
        if not shipments:
            raise NotFound(tracking_number)
        s = shipments[0]
        eta, eta_has_time = parse_eta(s.get("estimatedTimeOfDelivery"))
        st = s.get("status") or {}
        address = (st.get("location") or {}).get("address") or {}
        return TrackingResult(
            status=STATUS_MAP.get(st.get("statusCode"), Status.UNKNOWN),
            description=st.get("description") or st.get("status"),
            location=address.get("addressLocality"),
            updated=dt_util.parse_datetime(st["timestamp"]) if st.get("timestamp") else None,
            eta=eta,
            eta_has_time=eta_has_time,
        )
