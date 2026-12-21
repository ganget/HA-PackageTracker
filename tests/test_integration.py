"""Setup, entities, polling policy, events, services, diagnostics."""
import logging
from datetime import timedelta

import pytest
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_capture_events, async_fire_time_changed

from custom_components.package_tracker.const import (
    DOMAIN,
    EVENT_DELIVERED,
    EVENT_ETA_CHANGED,
    EVENT_OUT_FOR_DELIVERY,
    EVENT_STATUS_CHANGED,
)
from custom_components.package_tracker.diagnostics import async_get_config_entry_diagnostics
from custom_components.package_tracker.providers.dhl import DHLProvider

from .conftest import BARCODE, DHL_URL, POSTNL_URL, make_entry, parcel, postnl_payload

NOON_UTC = "2026-12-21 20:00:00+00:00"  # 12:00 in the test time zone (US/Pacific)
NIGHT_UTC = "2026-12-21 10:00:00+00:00"  # 02:00 local = quiet hours


async def setup(hass, entry):
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def tick(hass, freezer, minutes):
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_entities(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_UTC)
    aioclient_mock.get(
        POSTNL_URL,
        json={
            "colli": {
                BARCODE: {
                    "statusPhase": {"message": "De bezorger is onderweg"},
                    "eta": {"start": "2026-12-21T22:00:00+00:00"},
                }
            }
        },
    )
    await setup(hass, make_entry([parcel()]))

    assert hass.states.get("sensor.shoes_status").state == "out_for_delivery"
    assert hass.states.get("sensor.shoes_status").attributes["carrier"] == "postnl"
    assert hass.states.get("sensor.shoes_estimated_delivery").state == "2026-12-21T22:00:00+00:00"
    assert hass.states.get("sensor.package_tracker_out_for_delivery").state == "1"
    assert hass.states.get("sensor.package_tracker_in_transit").state == "0"
    assert hass.states.get("sensor.package_tracker_next_delivery").state == "2026-12-21T22:00:00+00:00"
    assert hass.states.get("binary_sensor.package_tracker_arriving_today").state == "on"

    events = await hass.services.async_call(
        "calendar", "get_events",
        {"entity_id": "calendar.package_tracker_deliveries", "start_date_time": "2026-12-21T00:00:00+00:00", "end_date_time": "2026-12-23T00:00:00+00:00"},
        blocking=True, return_response=True,
    )
    assert events["calendar.package_tracker_deliveries"]["events"][0]["summary"] == "📦 Shoes"


async def test_events_and_no_event_on_first_poll(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_UTC)
    status = async_capture_events(hass, EVENT_STATUS_CHANGED)
    ofd = async_capture_events(hass, EVENT_OUT_FOR_DELIVERY)
    delivered = async_capture_events(hass, EVENT_DELIVERED)
    eta = async_capture_events(hass, EVENT_ETA_CHANGED)

    aioclient_mock.get(POSTNL_URL, json={"colli": {BARCODE: {"statusPhase": {"message": "Pakket is gesorteerd"}, "eta": {"start": "2026-12-22T10:00:00+00:00"}}}})
    await setup(hass, make_entry([parcel()]))
    assert not status  # first successful poll is silent

    aioclient_mock.clear_requests()
    aioclient_mock.get(POSTNL_URL, json={"colli": {BARCODE: {"statusPhase": {"message": "De bezorger is onderweg"}, "eta": {"start": "2026-12-22T11:00:00+00:00"}}}})
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    await hass.async_block_till_done()
    assert [(e.data["old_status"], e.data["new_status"]) for e in status] == [("in_transit", "out_for_delivery")]
    assert len(ofd) == 1 and not delivered
    assert eta[0].data["old_eta"] != eta[0].data["new_eta"]

    aioclient_mock.clear_requests()
    aioclient_mock.get(POSTNL_URL, json={"colli": {BARCODE: {"isDelivered": True, "statusPhase": {"message": "Bezorgd"}}}})
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    await hass.async_block_till_done()
    assert len(delivered) == 1 and delivered[0].data["name"] == "Shoes"
    assert hass.states.get("sensor.shoes_estimated_delivery").state == "unknown"


async def test_poll_schedule_per_status(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_UTC)
    aioclient_mock.get(POSTNL_URL, json=postnl_payload("Pakket is gesorteerd"))
    await setup(hass, make_entry([parcel()]))
    assert aioclient_mock.call_count == 1

    await tick(hass, freezer, 16)  # coordinator ticks, but in transit is only due after 45 min
    assert aioclient_mock.call_count == 1
    await tick(hass, freezer, 30)
    assert aioclient_mock.call_count == 2

    aioclient_mock.clear_requests()
    aioclient_mock.get(POSTNL_URL, json=postnl_payload("De bezorger is onderweg"))
    await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    count = aioclient_mock.call_count
    await tick(hass, freezer, 16)  # out for delivery is polled every 15 min
    assert aioclient_mock.call_count == count + 1


async def test_delivered_parcels_are_not_polled(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_UTC)
    aioclient_mock.get(POSTNL_URL, json=postnl_payload("Bezorgd", isDelivered=True))
    await setup(hass, make_entry([parcel()]))
    await tick(hass, freezer, 120)
    assert aioclient_mock.call_count == 1


async def test_quiet_hours(hass, aioclient_mock, freezer):
    freezer.move_to(NIGHT_UTC)
    aioclient_mock.get(POSTNL_URL, json=postnl_payload("Pakket is gesorteerd"))
    await setup(hass, make_entry([parcel()]))
    assert aioclient_mock.call_count == 1  # never-polled parcels are checked once

    await tick(hass, freezer, 60)  # still 03:00 local: quiet
    assert aioclient_mock.call_count == 1
    await tick(hass, freezer, 240)  # 07:00 local: due again
    assert aioclient_mock.call_count == 2


async def test_quiet_hours_can_be_disabled(hass, aioclient_mock, freezer):
    freezer.move_to(NIGHT_UTC)
    aioclient_mock.get(POSTNL_URL, json=postnl_payload("Pakket is gesorteerd"))
    await setup(hass, make_entry([parcel()], options={"quiet_hours": False}))
    await tick(hass, freezer, 50)
    assert aioclient_mock.call_count == 2


async def test_daily_budget(hass, aioclient_mock, freezer, monkeypatch, caplog):
    freezer.move_to(NOON_UTC)
    monkeypatch.setattr(DHLProvider, "daily_budget", 1)
    aioclient_mock.get(DHL_URL, json={"shipments": [{"status": {"statusCode": "transit"}}]})
    entry = make_entry([parcel("dhl", "AAA111", None, "A"), parcel("dhl", "BBB222", None, "B")], data={"dhl_api_key": "k"})
    await setup(hass, entry)
    assert aioclient_mock.call_count == 1
    assert caplog.text.count("daily call budget") == 1


async def test_backoff_logs_once(hass, aioclient_mock, freezer, caplog):
    freezer.move_to(NOON_UTC)
    caplog.set_level(logging.DEBUG, logger="custom_components.package_tracker")
    aioclient_mock.get(POSTNL_URL, status=500)
    await setup(hass, make_entry([parcel()]))
    for _ in range(2):
        await hass.services.async_call(DOMAIN, "refresh", blocking=True)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "retrying in" in r.message]
    assert len(warnings) == 1

    coord = hass.config_entries.async_entries(DOMAIN)[0].runtime_data
    st = next(iter(coord.data.values()))
    assert st["fail_count"] == 3
    assert dt_util.parse_datetime(st["next_poll"]) > dt_util.utcnow() + timedelta(hours=1)


async def test_rate_limit_pauses_provider(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_UTC)
    aioclient_mock.get(POSTNL_URL, status=429)
    await setup(hass, make_entry([parcel()]))
    assert aioclient_mock.call_count == 1
    await tick(hass, freezer, 30)
    assert aioclient_mock.call_count == 1  # paused for an hour
    await tick(hass, freezer, 40)
    assert aioclient_mock.call_count == 2


async def test_delivered_parcels_are_pruned(hass, aioclient_mock, freezer, hass_storage):
    freezer.move_to(NOON_UTC)
    entry = make_entry([parcel(sid="sub1")], options={"keep_delivered_days": 3})
    old = (dt_util.utcnow() - timedelta(days=5)).isoformat()
    hass_storage[f"{DOMAIN}_{entry.entry_id}"] = {
        "version": 1, "minor_version": 1, "key": f"{DOMAIN}_{entry.entry_id}",
        "data": {"parcels": {"sub1": {
            "carrier": "postnl", "tracking_number": BARCODE, "postal_code": "1234AB", "name": "Shoes",
            "status": "delivered", "description": None, "location": None, "updated": None, "eta": None,
            "delivered_at": old, "initialized": True, "next_poll": None, "fail_count": 0}}},
    }
    await setup(hass, entry)
    await hass.async_block_till_done()
    assert not entry.subentries
    assert hass.states.get("sensor.shoes_status") is None


async def test_services(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_UTC)
    aioclient_mock.get(POSTNL_URL, json=postnl_payload("Pakket is gesorteerd"))
    entry = make_entry()
    await setup(hass, entry)

    with pytest.raises(ServiceValidationError):  # PostNL needs a postcode
        await hass.services.async_call(DOMAIN, "add_package", {"carrier": "postnl", "tracking_number": BARCODE}, blocking=True)
    with pytest.raises(ServiceValidationError):  # DHL has no credentials
        await hass.services.async_call(DOMAIN, "add_package", {"carrier": "dhl", "tracking_number": "X"}, blocking=True)

    data = {"carrier": "postnl", "tracking_number": BARCODE, "postal_code": "1234 ab", "name": "Shoes"}
    await hass.services.async_call(DOMAIN, "add_package", data, blocking=True)
    await hass.async_block_till_done()
    assert len(entry.subentries) == 1
    assert hass.states.get("sensor.shoes_status").state == "in_transit"

    with pytest.raises(ServiceValidationError):  # duplicate
        await hass.services.async_call(DOMAIN, "add_package", data, blocking=True)

    await hass.services.async_call(DOMAIN, "remove_package", {"tracking_number": BARCODE.lower()}, blocking=True)
    await hass.async_block_till_done()
    assert not entry.subentries
    assert hass.states.get("sensor.shoes_status") is None
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "remove_package", {"tracking_number": BARCODE}, blocking=True)


async def test_diagnostics_redacts(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_UTC)
    aioclient_mock.get(DHL_URL, json={"shipments": [{"status": {"statusCode": "transit", "description": "Hidden event"}}]})
    entry = make_entry([parcel("dhl", "AAA111", "1234AB", "Private name")], data={"dhl_api_key": "topsecretkey"})
    await setup(hass, entry)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = str(diag)
    for secret in ("topsecretkey", "AAA111", "1234AB", "Private name", "Hidden event"):
        assert secret not in text
    assert diag["providers"] == ["dhl", "postnl"]
    assert list(diag["parcels"].values())[0]["status"] == "in_transit"


async def test_unload_and_remove(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_UTC)
    aioclient_mock.get(POSTNL_URL, json=postnl_payload("Pakket is gesorteerd"))
    entry = make_entry([parcel()])
    await setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_remove(entry.entry_id)
