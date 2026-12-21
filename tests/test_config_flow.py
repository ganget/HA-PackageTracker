"""Config flow, reauth, options and parcel subentry flow."""
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType

from custom_components.package_tracker.const import DOMAIN

from .conftest import BARCODE, DHL_URL, POSTNL_URL, make_entry, parcel, postnl_payload


async def test_user_flow_valid(hass, aioclient_mock):
    aioclient_mock.get(DHL_URL, status=404)  # key accepted, sample number unknown
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"dhl_api_key": " abc ", "ups_client_id": ""}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"dhl_api_key": "abc"}  # trimmed, empties dropped


async def test_user_flow_without_credentials(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY  # PostNL needs none


async def test_user_flow_invalid_auth(hass, aioclient_mock):
    aioclient_mock.get(DHL_URL, status=401)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"dhl_api_key": "bad"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"dhl_api_key": "invalid_auth"}


async def test_user_flow_cannot_connect_and_ups_incomplete(hass, aioclient_mock):
    aioclient_mock.get(DHL_URL, status=500)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"dhl_api_key": "k", "ups_client_id": "id"}
    )
    assert result["errors"] == {"dhl_api_key": "cannot_connect", "ups_client_secret": "ups_incomplete"}


async def test_reauth_flow(hass, aioclient_mock):
    aioclient_mock.get(DHL_URL, status=401)
    entry = make_entry([parcel("dhl", "JVGL1")], data={"dhl_api_key": "old"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = [f for f in hass.config_entries.flow.async_progress() if f["context"]["source"] == "reauth"]
    assert flows

    aioclient_mock.clear_requests()
    aioclient_mock.get(DHL_URL, status=404)
    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {"dhl_api_key": "new"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert entry.data == {"dhl_api_key": "new"}


async def test_reconfigure_can_remove_a_carrier(hass, aioclient_mock):
    aioclient_mock.get(DHL_URL, status=404)
    entry = make_entry(data={"dhl_api_key": "k"})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {}


async def test_options_flow(hass):
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"keep_delivered_days": 7, "quiet_hours": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"keep_delivered_days": 7, "quiet_hours": False}


async def test_parcel_subentry_flow(hass, aioclient_mock):
    aioclient_mock.get(POSTNL_URL, json=postnl_payload("Pakket is gesorteerd"))
    entry = make_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)

    result = await hass.config_entries.subentries.async_init((entry.entry_id, "parcel"), context={"source": "user"})
    assert result["type"] is FlowResultType.FORM

    # PostNL needs a postcode
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"carrier": "postnl", "tracking_number": "3s abcd-123456789"}
    )
    assert result["errors"] == {"postal_code": "postal_code_required"}

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"carrier": "postnl", "tracking_number": "3s abcd-123456789", "postal_code": "1234 ab", "name": "Shoes"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    sub = next(iter(entry.subentries.values()))
    assert dict(sub.data) == {"carrier": "postnl", "tracking_number": BARCODE, "postal_code": "1234AB"}
    assert sub.title == "Shoes"
    assert hass.states.get("sensor.shoes_status").state == "in_transit"  # reloaded + polled

    # the same parcel again is refused
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "parcel"), context={"source": "user"})
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {"carrier": "postnl", "tracking_number": BARCODE, "postal_code": "1234AB"},
    )
    assert result["errors"] == {"base": "already_configured"}
