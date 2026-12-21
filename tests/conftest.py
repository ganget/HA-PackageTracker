"""Shared fixtures."""
import re

import pytest
from homeassistant.config_entries import ConfigSubentryData
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.package_tracker.const import DOMAIN, SUBENTRY_PARCEL

BARCODE = "3SABCD123456789"
POSTNL_URL = re.compile(r"https://jouw\.postnl\.nl/track-and-trace/api/trackAndTrace/.*")
DHL_URL = re.compile(r"https://api-eu\.dhl\.com/track/shipments.*")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def postnl_payload(message=None, **flags):
    return {"colli": {BARCODE: {"statusPhase": {"message": message}, **flags}}}


def parcel(carrier="postnl", number=BARCODE, postal="1234AB", title="Shoes", sid=None):
    kw = {"subentry_id": sid} if sid else {}
    return ConfigSubentryData(
        data={"carrier": carrier, "tracking_number": number, "postal_code": postal},
        subentry_type=SUBENTRY_PARCEL,
        title=title,
        unique_id=f"{carrier}:{number}",
        **kw,
    )


def make_entry(parcels=(), data=None, options=None):
    return MockConfigEntry(
        domain=DOMAIN,
        title="Package Tracker",
        data=data or {},
        options=options or {},
        subentries_data=list(parcels),
    )
