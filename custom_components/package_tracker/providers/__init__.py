"""Provider registry."""
from __future__ import annotations

from aiohttp import ClientSession

from ..const import CONF_DHL_API_KEY, CONF_UPS_CLIENT_ID, CONF_UPS_CLIENT_SECRET
from .base import Provider
from .dhl import DHLProvider
from .postnl import PostNLProvider
from .stubs import DPDProvider, GLSProvider
from .ups import UPSProvider


def build_providers(session: ClientSession, data: dict) -> dict[str, Provider]:
    providers: dict[str, Provider] = {
        "postnl": PostNLProvider(session),
        "gls": GLSProvider(session),
        "dpd": DPDProvider(session),
    }
    if key := data.get(CONF_DHL_API_KEY):
        providers["dhl"] = DHLProvider(session, key)
    if (cid := data.get(CONF_UPS_CLIENT_ID)) and (sec := data.get(CONF_UPS_CLIENT_SECRET)):
        providers["ups"] = UPSProvider(session, cid, sec)
    return providers
