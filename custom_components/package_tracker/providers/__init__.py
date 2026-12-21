"""Provider registry."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from aiohttp import ClientSession

from ..const import (
    CONF_DHL_API_KEY,
    CONF_TRACK17_API_KEY,
    CONF_UPS_CLIENT_ID,
    CONF_UPS_CLIENT_SECRET,
)
from .base import Provider
from .dhl import DHLProvider
from .postnl import PostNLProvider
from .track17 import Track17Provider
from .ups import UPSProvider


def available_carriers(data: Mapping[str, Any]) -> list[str]:
    """Carriers usable with the configured credentials."""
    carriers = ["postnl"]  # public endpoint, no credentials
    if data.get(CONF_DHL_API_KEY):
        carriers.append("dhl")
    if data.get(CONF_UPS_CLIENT_ID) and data.get(CONF_UPS_CLIENT_SECRET):
        carriers.append("ups")
    if data.get(CONF_TRACK17_API_KEY):
        carriers += ["gls", "dpd"]
    return carriers


def build_providers(session: ClientSession, data: Mapping[str, Any]) -> dict[str, Provider]:
    providers: dict[str, Provider] = {"postnl": PostNLProvider(session)}
    if key := data.get(CONF_DHL_API_KEY):
        providers["dhl"] = DHLProvider(session, key)
    if (cid := data.get(CONF_UPS_CLIENT_ID)) and (sec := data.get(CONF_UPS_CLIENT_SECRET)):
        providers["ups"] = UPSProvider(session, cid, sec)
    if key := data.get(CONF_TRACK17_API_KEY):
        shared = Track17Provider(session, key)
        providers["gls"] = shared
        providers["dpd"] = shared
    return providers
