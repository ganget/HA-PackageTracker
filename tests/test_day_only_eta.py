"""ETAs where the carrier only knows the day (no delivery time yet)."""
from datetime import date, datetime, timedelta

import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.package_tracker.const import DOMAIN
from custom_components.package_tracker.providers.base import parse_eta
from custom_components.package_tracker.providers.dhl import DHLProvider
from custom_components.package_tracker.providers.postnl import PostNLProvider

from .conftest import BARCODE, DHL_URL, POSTNL_URL, make_entry, parcel

# Test time zone is US/Pacific (UTC-8 in winter).
EVENING = "2026-12-22 07:05:00+00:00"  # 23:05 on Dec 21 local, 55 min before midnight
DELIVERY_DAY = "2026-12-22 18:00:00+00:00"  # 10:00 on Dec 22 local
MIDNIGHT = "2026-12-22T00:00:00-08:00"  # local midnight = "no time yet"


def payload(eta_start=None, eta_end=None, message="Pakket is gesorteerd"):
    item = {"statusPhase": {"message": message}}
    if eta_start:
        item["eta"] = {"start": eta_start, **({"end": eta_end} if eta_end else {})}
    return {"colli": {BARCODE: item}}


async def setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def tick(hass, freezer, minutes):
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


# ---------- parse_eta ----------
def test_parse_eta(hass):
    assert parse_eta(None) == (None, True)
    assert parse_eta("garbage") == (None, True)

    eta, has_time = parse_eta("2026-12-22")  # bare date
    assert not has_time and dt_util.as_local(eta).date() == date(2026, 12, 22)

    eta, has_time = parse_eta("2026-12-22T00:00:00")  # naive midnight
    assert not has_time and eta.tzinfo is not None

    eta, has_time = parse_eta("2026-12-22T00:00:00-08:00")  # local midnight
    assert not has_time

    eta, has_time = parse_eta("2026-12-22T09:00:00+00:00")  # 01:00 local: a real time
    assert has_time

    eta, has_time = parse_eta("2026-12-22T14:30:00")  # naive but real time
    assert has_time and eta.tzinfo is not None


# ---------- the reported bug ----------
async def test_midnight_eta_is_shown_as_a_day_not_in_55_minutes(hass, aioclient_mock, freezer):
    freezer.move_to(EVENING)
    aioclient_mock.get(POSTNL_URL, json=payload(MIDNIGHT))
    await setup(hass, make_entry([parcel()]))

    nxt = hass.states.get("sensor.package_tracker_next_delivery")
    assert nxt.state == "2026-12-22"  # a date, not a timestamp
    assert nxt.attributes["device_class"] == "date"
    assert nxt.attributes["time_known"] is False

    eta = hass.states.get("sensor.shoes_estimated_delivery")
    assert eta.state == "2026-12-22" and eta.attributes["device_class"] == "date"
    assert hass.states.get("binary_sensor.package_tracker_arriving_today").state == "off"


async def test_day_only_eta_stays_valid_on_delivery_day(hass, aioclient_mock, freezer):
    freezer.move_to(EVENING)
    aioclient_mock.get(POSTNL_URL, json=payload(MIDNIGHT))
    await setup(hass, make_entry([parcel()]))

    freezer.move_to(DELIVERY_DAY)  # midnight is now 10 h in the past
    await tick(hass, freezer, 20)
    nxt = hass.states.get("sensor.package_tracker_next_delivery")
    assert nxt.state == "2026-12-22"
    assert hass.states.get("binary_sensor.package_tracker_arriving_today").state == "on"

    await tick(hass, freezer, 24 * 60)  # next day: no longer relevant
    assert hass.states.get("sensor.package_tracker_next_delivery").state == "unknown"


async def test_becomes_a_timestamp_once_the_time_is_known(hass, aioclient_mock, freezer):
    freezer.move_to(EVENING)
    aioclient_mock.get(POSTNL_URL, json=payload(MIDNIGHT))
    await setup(hass, make_entry([parcel()]))
    assert hass.states.get("sensor.package_tracker_next_delivery").attributes["device_class"] == "date"

    aioclient_mock.clear_requests()
    aioclient_mock.get(POSTNL_URL, json=payload("2026-12-22T14:00:00+00:00", "2026-12-22T16:00:00+00:00"))
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    await hass.async_block_till_done()

    nxt = hass.states.get("sensor.package_tracker_next_delivery")
    assert nxt.state == "2026-12-22T14:00:00+00:00"
    assert nxt.attributes["device_class"] == "timestamp"
    assert hass.states.get("sensor.shoes_estimated_delivery").attributes["window_end"] == "2026-12-22T16:00:00+00:00"


# ---------- ordering ----------
async def test_earlier_day_beats_later_time_and_known_time_beats_day_only(hass, aioclient_mock, freezer):
    freezer.move_to(EVENING)
    a, b, c = "AAA111", "BBB222", "CCC333"
    etas = {
        a: "2026-12-23T10:00:00+00:00",  # timed, but a day later
        b: "2026-12-22T00:00:00-08:00",  # day-only, Dec 22
        c: "2026-12-22T20:00:00+00:00",  # timed, Dec 22 12:00 local
    }

    for code, eta in etas.items():
        aioclient_mock.get(
            f"https://jouw.postnl.nl/track-and-trace/api/trackAndTrace/{code}-NL-1234AB",
            json={"colli": {code: {"statusPhase": {"message": "Pakket is gesorteerd"}, "eta": {"start": eta}}}},
        )
    entry = make_entry([parcel("postnl", c, "1234AB", c) for c in etas])
    await setup(hass, entry)

    nxt = hass.states.get("sensor.package_tracker_next_delivery")
    # Dec 22 wins over Dec 23; on Dec 22 the parcel with a known time (c) wins over day-only (b)
    assert nxt.attributes["tracking_number"] == c
    assert nxt.attributes["device_class"] == "timestamp"


# ---------- calendar ----------
async def test_calendar_all_day_event(hass, aioclient_mock, freezer):
    freezer.move_to(EVENING)
    aioclient_mock.get(POSTNL_URL, json=payload(MIDNIGHT))
    await setup(hass, make_entry([parcel()]))
    res = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": "calendar.package_tracker_deliveries",
         "start_date_time": "2026-12-21T00:00:00-08:00", "end_date_time": "2026-12-24T00:00:00-08:00"},
        blocking=True, return_response=True,
    )
    ev = res["calendar.package_tracker_deliveries"]["events"][0]
    assert ev["summary"] == "📦 Shoes"
    assert ev["start"] == "2026-12-22" and ev["end"] == "2026-12-23"  # all-day


# ---------- providers ----------
async def test_postnl_wide_window_counts_as_day_only(hass, aioclient_mock):
    aioclient_mock.get(
        POSTNL_URL,
        json=payload("2026-12-22T08:00:00+01:00", "2026-12-22T23:59:00+01:00"),
    )
    res = await PostNLProvider(async_get_clientsession(hass)).track(BARCODE, "1234AB")
    assert res.eta_has_time is False and res.eta_end is None


async def test_postnl_normal_window_keeps_time(hass, aioclient_mock):
    aioclient_mock.get(POSTNL_URL, json=payload("2026-12-22T14:00:00+01:00", "2026-12-22T16:00:00+01:00"))
    res = await PostNLProvider(async_get_clientsession(hass)).track(BARCODE, "1234AB")
    assert res.eta_has_time is True and res.eta_end is not None


async def test_dhl_naive_eta_is_made_timezone_aware(hass, aioclient_mock):
    aioclient_mock.get(
        DHL_URL,
        json={"shipments": [{"status": {"statusCode": "transit"}, "estimatedTimeOfDelivery": "2026-12-22T14:00:00"}]},
    )
    res = await DHLProvider(async_get_clientsession(hass), "k").track("123")
    assert res.eta.tzinfo is not None and res.eta_has_time is True
