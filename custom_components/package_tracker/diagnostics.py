"""Diagnostics with personal data redacted."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import (
    CONF_DHL_API_KEY,
    CONF_POSTAL_CODE,
    CONF_TRACK17_API_KEY,
    CONF_TRACKING_NUMBER,
    CONF_UPS_CLIENT_ID,
    CONF_UPS_CLIENT_SECRET,
)

TO_REDACT = {
    CONF_DHL_API_KEY,
    CONF_UPS_CLIENT_ID,
    CONF_UPS_CLIENT_SECRET,
    CONF_TRACK17_API_KEY,
    CONF_TRACKING_NUMBER,
    CONF_POSTAL_CODE,
    "name",
    "title",
    "unique_id",
    "description",
    "location",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "providers": sorted(coordinator.providers),
        "parcels": {
            f"parcel_{i}": async_redact_data(p, TO_REDACT)
            for i, p in enumerate((coordinator.data or {}).values())
        },
    }
