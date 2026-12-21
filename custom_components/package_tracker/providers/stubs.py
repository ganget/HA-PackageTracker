"""Carriers without a usable public API. Fill these in yourself.

GLS: public track&trace page (unofficial JSON endpoint), no consumer API.
DPD: public track&trace page (unofficial JSON endpoint), no consumer API.

Unofficial endpoints can change or block bots, so isolate each in its own
class and keep the parsing defensive (see postnl.py for an example).
"""
from __future__ import annotations

from .base import Provider, ProviderError, TrackingResult


class _NotImplementedProvider(Provider):
    async def track(self, tracking_number, postal_code=None) -> TrackingResult:
        raise ProviderError(f"{self.name}: provider not implemented yet")


class GLSProvider(_NotImplementedProvider):
    name = "gls"


class DPDProvider(_NotImplementedProvider):
    name = "dpd"
