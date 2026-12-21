"""Provider parsing."""
import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.package_tracker.providers.base import (
    AuthError,
    NotFound,
    ProviderError,
    RateLimited,
    Status,
)
from custom_components.package_tracker.providers.dhl import DHLProvider
from custom_components.package_tracker.providers.postnl import PostNLProvider
from custom_components.package_tracker.providers.track17 import Track17Provider
from custom_components.package_tracker.providers.ups import UPSProvider

from .conftest import BARCODE, DHL_URL, POSTNL_URL, postnl_payload


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (postnl_payload("Bezorgd", isDelivered=True), Status.DELIVERED),
        (postnl_payload(isAtRetailLocation=True), Status.READY_FOR_PICKUP),
        (postnl_payload("Pakket ligt klaar bij PostNL Punt"), Status.READY_FOR_PICKUP),
        (postnl_payload("De bezorger is onderweg"), Status.OUT_FOR_DELIVERY),
        (postnl_payload("Zending aangemeld"), Status.PRE_TRANSIT),
        (postnl_payload("Pakket wordt retour gestuurd"), Status.EXCEPTION),
        (postnl_payload("Pakket is gesorteerd"), Status.IN_TRANSIT),
        (postnl_payload(None), Status.UNKNOWN),
    ],
)
async def test_postnl_status(hass, aioclient_mock, payload, expected):
    aioclient_mock.get(POSTNL_URL, json=payload)
    p = PostNLProvider(async_get_clientsession(hass))
    res = await p.track(BARCODE.lower(), "1234 ab")
    assert res.status == expected
    # barcode upper-cased, postcode compacted
    assert f"{BARCODE}-NL-1234AB" in str(aioclient_mock.mock_calls[0][1])


async def test_postnl_errors(hass, aioclient_mock):
    p = PostNLProvider(async_get_clientsession(hass))
    with pytest.raises(ProviderError):
        await p.track(BARCODE, None)  # postal code required
    aioclient_mock.get(POSTNL_URL, status=404)
    with pytest.raises(NotFound):
        await p.track(BARCODE, "1234AB")
    aioclient_mock.clear_requests()
    aioclient_mock.get(POSTNL_URL, status=429)
    with pytest.raises(RateLimited):
        await p.track(BARCODE, "1234AB")


async def test_postnl_eta_and_observations(hass, aioclient_mock):
    aioclient_mock.get(
        POSTNL_URL,
        json={
            "colli": {
                BARCODE: {
                    "statusPhase": {"message": "Pakket is gesorteerd"},
                    "eta": {"start": "2026-12-22T14:00:00+01:00", "end": "2026-12-22T16:00:00+01:00"},
                    "observations": [
                        {"description": "old", "localTimeStamp": "2026-12-20T10:00:00+01:00"},
                        {"description": "new", "localTimeStamp": "2026-12-21T10:00:00+01:00"},
                    ],
                }
            }
        },
    )
    res = await PostNLProvider(async_get_clientsession(hass)).track(BARCODE, "1234AB")
    assert res.eta.isoformat() == "2026-12-22T14:00:00+01:00"
    assert res.updated.isoformat() == "2026-12-21T10:00:00+01:00"


async def test_dhl(hass, aioclient_mock):
    p = DHLProvider(async_get_clientsession(hass), "key")
    aioclient_mock.get(
        DHL_URL,
        json={
            "shipments": [
                {
                    "status": {
                        "statusCode": "transit",
                        "description": "Arrived at hub",
                        "timestamp": "2026-12-21T08:00:00",
                        "location": {"address": {"addressLocality": "Venlo"}},
                    },
                    "estimatedTimeOfDelivery": "2026-12-22T12:00:00",
                }
            ]
        },
    )
    res = await p.track("123")
    assert (res.status, res.location, res.description) == (Status.IN_TRANSIT, "Venlo", "Arrived at hub")
    assert res.eta is not None

    aioclient_mock.clear_requests()
    aioclient_mock.get(DHL_URL, status=401)
    with pytest.raises(AuthError):
        await p.track("123")
    aioclient_mock.clear_requests()
    aioclient_mock.get(DHL_URL, status=404)
    await p.validate()  # unknown number == valid key


async def test_ups(hass, aioclient_mock):
    p = UPSProvider(async_get_clientsession(hass), "id", "secret")
    aioclient_mock.post(
        "https://onlinetools.ups.com/security/v1/oauth/token",
        json={"access_token": "tok", "expires_in": 3600},
    )
    aioclient_mock.get(
        "https://onlinetools.ups.com/api/track/v1/details/1Z999",
        json={
            "trackResponse": {
                "shipment": [
                    {
                        "package": [
                            {
                                "currentStatus": {"description": "Delivered"},
                                "activity": [
                                    {
                                        "status": {"type": "D"},
                                        "location": {"address": {"city": "Breda"}},
                                        "date": "20261221",
                                        "time": "101500",
                                    }
                                ],
                            }
                        ]
                    }
                ]
            }
        },
    )
    res = await p.track("1Z999")
    assert (res.status, res.location) == (Status.DELIVERED, "Breda")
    assert res.updated is not None


async def test_ups_bad_credentials(hass, aioclient_mock):
    aioclient_mock.post("https://onlinetools.ups.com/security/v1/oauth/token", status=401)
    with pytest.raises(AuthError):
        await UPSProvider(async_get_clientsession(hass), "id", "bad").validate()


async def test_track17(hass, aioclient_mock):
    p = Track17Provider(async_get_clientsession(hass), "key")
    base = "https://api.17track.net/track/v2.2"
    aioclient_mock.post(
        f"{base}/gettrackinfo",
        json={
            "code": 0,
            "data": {
                "accepted": [
                    {
                        "track_info": {
                            "latest_status": {"status": "OutForDelivery"},
                            "latest_event": {
                                "description": "Out for delivery",
                                "location": "Tilburg",
                                "time_iso": "2026-12-21T07:00:00+01:00",
                            },
                        }
                    }
                ]
            },
        },
    )
    res = await p.track("0123456789")
    assert (res.status, res.location) == (Status.OUT_FOR_DELIVERY, "Tilburg")

    aioclient_mock.clear_requests()
    aioclient_mock.post(
        f"{base}/gettrackinfo",
        json={"code": 0, "data": {"rejected": [{"error": {"code": -18019902}}]}},
    )
    aioclient_mock.post(f"{base}/register", json={"code": 0, "data": {}})
    with pytest.raises(NotFound):
        await p.track("0123456789")
    assert aioclient_mock.call_count == 2  # lookup + register
