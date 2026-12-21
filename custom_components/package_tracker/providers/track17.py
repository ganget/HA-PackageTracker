"""17TRACK API fallback (EXPERIMENTAL) for carriers without a usable public API.

GLS and DPD only offer tracking APIs to shippers; their public track & trace
pages sit behind bot protection. 17TRACK aggregates them, so GLS/DPD parcels
use this provider when a 17TRACK API key is configured.
Endpoint shapes follow the 17TRACK API v2.2 docs; not verified against the
live service, so expect to adjust after the first real parcel.
"""
from __future__ import annotations

import logging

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

_LOGGER = logging.getLogger(__name__)

BASE = "https://api.17track.net/track/v2.2"
NOT_REGISTERED = -18019902

STATUS_MAP = {
    "NotFound": Status.UNKNOWN,
    "InfoReceived": Status.PRE_TRANSIT,
    "InTransit": Status.IN_TRANSIT,
    "Expired": Status.UNKNOWN,
    "AvailableForPickup": Status.READY_FOR_PICKUP,
    "OutForDelivery": Status.OUT_FOR_DELIVERY,
    "DeliveryFailure": Status.EXCEPTION,
    "Delivered": Status.DELIVERED,
    "Exception": Status.EXCEPTION,
}


class Track17Provider(Provider):
    name = "17track"

    def __init__(self, session: ClientSession, api_key: str) -> None:
        super().__init__(session)
        self._key = api_key

    async def _post(self, path: str, body) -> dict:
        try:
            async with self._session.post(
                f"{BASE}/{path}", json=body, headers={"17token": self._key}
            ) as resp:
                if resp.status in (401, 403):
                    raise AuthError("17TRACK: invalid API key")
                if resp.status == 429:
                    raise RateLimited("17TRACK: rate limit reached")
                resp.raise_for_status()
                return await resp.json(content_type=None)
        except ClientError as err:
            raise ProviderError(f"17TRACK request failed: {err}") from err

    async def validate(self) -> None:
        data = await self._post("getquota", {})
        if data.get("code") != 0:
            raise AuthError("17TRACK: key rejected")

    async def track(self, tracking_number, postal_code=None) -> TrackingResult:
        data = await self._post("gettrackinfo", [{"number": tracking_number}])
        body = data.get("data") or {}

        accepted = body.get("accepted") or []
        if accepted:
            info = accepted[0].get("track_info") or {}
            latest = info.get("latest_status") or {}
            event = info.get("latest_event") or {}
            eta_from = ((info.get("time_metrics") or {}).get("estimated_delivery_date") or {}).get("from")
            time_iso = event.get("time_iso")
            eta, eta_has_time = parse_eta(eta_from)
            return TrackingResult(
                status=STATUS_MAP.get(latest.get("status"), Status.UNKNOWN),
                description=event.get("description"),
                location=event.get("location"),
                updated=dt_util.parse_datetime(time_iso) if time_iso else None,
                eta=eta,
                eta_has_time=eta_has_time,
            )

        rejected = body.get("rejected") or []
        if rejected:
            code = (rejected[0].get("error") or {}).get("code")
            if code == NOT_REGISTERED:
                await self._post("register", [{"number": tracking_number}])
                raise NotFound(tracking_number)  # data arrives on a later poll
            raise ProviderError(f"17TRACK rejected the number (code {code})")
        raise NotFound(tracking_number)
