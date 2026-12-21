"""UPS Tracking API (official, OAuth2 client credentials, free)."""
from __future__ import annotations

import time
import uuid
from datetime import datetime

from aiohttp import BasicAuth, ClientError, ClientSession
from homeassistant.util import dt as dt_util

from .base import (
    AuthError,
    NotFound,
    Provider,
    ProviderError,
    RateLimited,
    Status,
    TrackingResult,
)

BASE = "https://onlinetools.ups.com"

# UPS activity status.type codes (verify against the current UPS docs)
TYPE_MAP = {
    "D": Status.DELIVERED,
    "I": Status.IN_TRANSIT,
    "M": Status.PRE_TRANSIT,
    "MV": Status.PRE_TRANSIT,
    "P": Status.IN_TRANSIT,
    "X": Status.EXCEPTION,
    "RS": Status.EXCEPTION,
}


class UPSProvider(Provider):
    name = "ups"

    def __init__(self, session: ClientSession, client_id: str, client_secret: str):
        super().__init__(session)
        self._auth = BasicAuth(client_id, client_secret)
        self._token: str | None = None
        self._expires = 0.0

    async def validate(self) -> None:
        await self._get_token()

    async def _get_token(self) -> str:
        if self._token and time.time() < self._expires - 60:
            return self._token
        try:
            async with self._session.post(
                f"{BASE}/security/v1/oauth/token",
                data={"grant_type": "client_credentials"},
                auth=self._auth,
            ) as resp:
                if resp.status in (400, 401, 403):
                    raise AuthError("UPS: invalid client credentials")
                resp.raise_for_status()
                data = await resp.json()
        except ClientError as err:
            raise ProviderError(f"UPS auth failed: {err}") from err
        self._token = data["access_token"]
        self._expires = time.time() + int(data.get("expires_in", 3600))
        return self._token

    async def track(self, tracking_number, postal_code=None) -> TrackingResult:
        token = await self._get_token()
        try:
            async with self._session.get(
                f"{BASE}/api/track/v1/details/{tracking_number}",
                params={"locale": "en_US"},
                headers={
                    "Authorization": f"Bearer {token}",
                    "transId": str(uuid.uuid4()),
                    "transactionSrc": "ha-package-tracker",
                },
            ) as resp:
                if resp.status == 404:
                    raise NotFound(tracking_number)
                if resp.status == 401:
                    self._token = None  # expired token: refresh on the next try
                    raise ProviderError("UPS: token rejected, will retry")
                if resp.status == 429:
                    raise RateLimited("UPS: rate limit reached")
                resp.raise_for_status()
                data = await resp.json()
        except ClientError as err:
            raise ProviderError(f"UPS request failed: {err}") from err

        try:
            pkg = data["trackResponse"]["shipment"][0]["package"][0]
        except (KeyError, IndexError, TypeError) as err:
            raise NotFound(tracking_number) from err

        activity = (pkg.get("activity") or [{}])[0]
        stype = (activity.get("status") or {}).get("type")
        addr = (activity.get("location") or {}).get("address") or {}
        updated = None
        if activity.get("date") and activity.get("time"):
            try:
                updated = dt_util.as_utc(
                    datetime.strptime(activity["date"] + activity["time"], "%Y%m%d%H%M%S")
                    .replace(tzinfo=dt_util.get_default_time_zone())
                )
            except ValueError:
                pass
        return TrackingResult(
            status=TYPE_MAP.get(stype, Status.UNKNOWN),
            description=(pkg.get("currentStatus") or {}).get("description")
            or (activity.get("status") or {}).get("description"),
            location=addr.get("city"),
            updated=updated,
        )
