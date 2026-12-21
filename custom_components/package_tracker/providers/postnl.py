"""PostNL via the public track & trace endpoint (UNOFFICIAL).

This is the JSON endpoint behind the postnl.nl / jouw.postnl.nl track & trace
page. It needs the barcode *and* the recipient's postal code. It is not a
documented API: PostNL can change or block it at any time, so everything here
is parsed defensively. Keep polling gentle.
"""
from __future__ import annotations

import logging
import re
from datetime import timedelta

from aiohttp import ClientError, ClientSession
from homeassistant.util import dt as dt_util

from .base import (
    NotFound,
    Provider,
    ProviderError,
    RateLimited,
    Status,
    TrackingResult,
    parse_eta,
)

_LOGGER = logging.getLogger(__name__)

URL = "https://jouw.postnl.nl/track-and-trace/api/trackAndTrace/{barcode}-{country}-{postcode}"
HEADERS = {"User-Agent": "HomeAssistant-PackageTracker/0.2", "Accept": "application/json"}

# Dutch status-message fragments (language=nl). Checked in this order.
PICKUP_HINTS = ("ligt klaar bij", "klaar om op te halen")
EXCEPTION_HINTS = ("niet bezorgd", "niet thuis", "kon niet", "not delivered", "retour", "teruggestuurd")
PRE_TRANSIT_HINTS = ("aangemeld", "nog niet ontvangen", "not yet received", "pre-alert")
OUT_FOR_DELIVERY_HINTS = (
    "bezorger",
    "vandaag bezorgd",
    "wordt vandaag",
    "onderweg naar het bezorgadres",
    "out for delivery",
)


def _status(item: dict) -> Status:
    if item.get("isDelivered") or item.get("isPickedUpAtRetailLocation"):
        return Status.DELIVERED
    if item.get("isAtRetailLocation"):
        return Status.READY_FOR_PICKUP

    msg = ((item.get("statusPhase") or {}).get("message") or "").lower()
    if not msg:
        return Status.UNKNOWN
    if any(h in msg for h in PICKUP_HINTS):
        return Status.READY_FOR_PICKUP
    if any(h in msg for h in EXCEPTION_HINTS):
        return Status.EXCEPTION
    if any(h in msg for h in PRE_TRANSIT_HINTS):
        return Status.PRE_TRANSIT
    if any(h in msg for h in OUT_FOR_DELIVERY_HINTS):
        return Status.OUT_FOR_DELIVERY
    return Status.IN_TRANSIT


def _latest_observation(item: dict):
    """Newest (description, datetime) from the event list, if present."""
    best_desc, best_ts = None, None
    for obs in item.get("observations") or []:
        raw = obs.get("localTimeStamp") or obs.get("timeStamp")
        ts = dt_util.parse_datetime(raw) if isinstance(raw, str) else None
        if ts and (best_ts is None or ts > best_ts):
            best_desc, best_ts = obs.get("description"), ts
    return best_desc, best_ts


class PostNLProvider(Provider):
    name = "postnl"

    def __init__(self, session: ClientSession, country: str = "NL") -> None:
        super().__init__(session)
        self._country = country

    async def track(self, tracking_number, postal_code=None) -> TrackingResult:
        if not postal_code:
            raise ProviderError("PostNL needs the recipient's postal code")
        barcode = tracking_number.strip().upper()
        postcode = re.sub(r"\s+", "", postal_code).upper()
        url = URL.format(barcode=barcode, country=self._country, postcode=postcode)

        try:
            async with self._session.get(
                url, params={"language": "nl", "D": self._country}, headers=HEADERS
            ) as resp:
                if resp.status in (400, 404):
                    raise NotFound(barcode)
                if resp.status in (403, 429):
                    raise RateLimited(f"PostNL: blocked or rate limited ({resp.status})")
                resp.raise_for_status()
                data = await resp.json(content_type=None)
        except ClientError as err:
            raise ProviderError(f"PostNL request failed: {err}") from err

        colli = (data or {}).get("colli") or {}
        item = colli.get(barcode) or next(iter(colli.values()), None)
        if not item:
            raise NotFound(barcode)

        _LOGGER.debug("PostNL raw item for %s: %s", barcode, item)

        status = _status(item)
        message = (item.get("statusPhase") or {}).get("message")
        if status == Status.UNKNOWN or (status == Status.IN_TRANSIT and message):
            _LOGGER.debug("PostNL status message %r mapped to %s", message, status)
        obs_desc, obs_ts = _latest_observation(item)
        window = item.get("eta") or {}
        eta, eta_has_time = parse_eta(window.get("start"))
        eta_end, _ = parse_eta(window.get("end"))
        if eta and eta_end and eta_end - eta >= timedelta(hours=12):
            eta_has_time = False  # a half-day "window" only tells us the day
        delivered_raw = item.get("deliveryDate")
        return TrackingResult(
            status=status,
            description=message or obs_desc,
            location=None,
            updated=obs_ts
            or (dt_util.parse_datetime(delivered_raw) if isinstance(delivered_raw, str) else None),
            eta=eta,
            eta_has_time=eta_has_time,
            eta_end=eta_end if eta_has_time else None,
        )
