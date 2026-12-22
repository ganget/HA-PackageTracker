[![hacs_badge](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration)
[![GH-release](https://img.shields.io/github/v/release/ganget/parcel-ha)](https://github.com/ganget/HA-PackageTracker/releases)
[![GH-downloads](https://img.shields.io/github/downloads/ganget/HA-PackageTracker/total)](https://github.com/ganget/HA-PackageTracker/releases)
![GH-stars](https://img.shields.io/github/stars/ganget/HA-PackageTracker?style=flat-square)
\
[![Python package](https://github.com/ganget/HA-PackageTracker/actions/workflows/pythonpackage.yaml/badge.svg?branch=main)](https://github.com/ganget/HA-PackageTracker/actions/workflows/pythonpackage.yaml)
[![Validate with hassfest](https://github.com/ganget/HA-PackageTracker/actions/workflows/hassfest.yaml/badge.svg?branch=main)](https://github.com/ganget/HA-PackageTracker/actions/workflows/hassfest.yaml)
[![HACS Action](https://github.com/ganget/HA-PackageTracker/actions/workflows/validate.yaml/badge.svg?branch=main)](https://github.com/ganget/HA-PackageTracker/actions/workflows/validate.yaml)
[![Latest Commit](https://badgen.net/github/last-commit/ganget/HA-PackageTracker/main)](https://github.com/ganget/HA-PackageTracker/commit/HEAD)

<p align="center"><img src="custom_components/package_tracker/brand/icon@2x.png" width="160" alt="Package Tracker"></p>

# Package Tracker for Home Assistant
====================================

Track your parcels from **PostNL, DHL and UPS** (and GLS/DPD through an optional aggregator) straight in Home Assistant, with a sensor per parcel, a delivery calendar and push notifications.

> **Status:** v0.2.1. Tested against Home Assistant 2026.2 with a mocked carrier backend (48 tests).
> It has **not** yet been run against live carrier APIs, so check the debug log on your first real parcels.

## Install

1. HACS → ⋮ → **Custom repositories** → add this repository, category **Integration**.
2. Download **Package Tracker**, restart Home Assistant.
3. **Settings → Devices & services → Add integration → Package Tracker**.

Requires Home Assistant 2026.2 or newer (uses config subentries). The icon is shown by Home Assistant 2026.3+; the HACS store itself does not display custom-integration icons yet.

## Set up carriers

| Carrier | How it works | What you need |
|---|---|---|
| **DHL** | Official *Shipment Tracking - Unified* API | Free API key from developer.dhl.com |
| **UPS** | Official Tracking API (OAuth2) | Client ID + secret from developer.ups.com |
| **PostNL** | Public track & trace endpoint (**unofficial**) | Nothing, but every parcel needs the **recipient's postal code** |
| **GLS / DPD** | Both only offer tracking APIs to shippers, and their public pages are bot-protected. Optional **17TRACK** fallback (**experimental**) | 17TRACK API key |

Credentials are tested when you save them. If a key stops working later, Home Assistant asks you to re-authenticate. You can change credentials anytime via **Reconfigure**.

## Add parcels

**In the UI:** Package Tracker → **Add parcel** (carrier, tracking number, postal code for PostNL, optional name).
Each parcel becomes its own device, so you can remove it like any other device.

**By action** (for automations / scripts): `package_tracker.add_package`, `package_tracker.remove_package`, `package_tracker.refresh`.

```yaml
action: package_tracker.add_package
data:
  carrier: postnl
  tracking_number: 3SABCD123456789
  postal_code: 1234 AB
  name: New shoes
```

## Entities

Per parcel: **Status** (enum sensor with attributes: carrier, tracking number, description, location, last event) and **Estimated delivery**.

**Delivery times vs. days:** carriers often know the day before they know the time. When no time is known, *Estimated delivery* and *Next delivery* show just the **date** (device class `date`, e.g. `2026-12-22`) and the calendar shows an all-day event. As soon as the carrier publishes a time or window, they switch to a timestamp. A day-only estimate stays valid for the whole day (it does not expire at midnight), and on the same day a parcel with a known time ranks before one with only a day. The attribute `time_known` tells automations which case applies.

Overall: a count sensor per status, **Next delivery**, **Arriving today** (binary sensor), a **Deliveries** calendar and a **Refresh now** button.

## Notifications

The integration fires events you can use in any automation:

| Event | When |
|---|---|
| `package_tracker_status_changed` | any status change (`old_status`, `new_status`) |
| `package_tracker_out_for_delivery` | a parcel goes out for delivery |
| `package_tracker_delivered` | a parcel is delivered |
| `package_tracker_eta_changed` | the expected time changes (`old_eta`, `new_eta`) |

All events carry `name`, `carrier`, `tracking_number`, `description`, `location`, `eta`.
The first successful check of a new parcel is silent, so adding a parcel does not trigger a notification.

**Blueprint:** import `blueprints/automation/package_tracker/notify.yaml` (Settings → Automations → Blueprints → Import) and pick your phone.

Or by hand:

```yaml
alias: Package delivered
triggers:
  - trigger: event
    event_type: package_tracker_delivered
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: "📦 {{ trigger.event.data.name }}"
      message: Delivered
```

## Smart polling

Carriers have limits, so each parcel is only polled when it is due:

| Parcel status | Checked every |
|---|---|
| Out for delivery | 15 min |
| In transit | 45 min |
| Ready for pickup / exception | 60 min |
| Pre-transit / unknown | 90 min |
| Delivered | never (removed after 3 days by default) |

- **DHL budget:** at most 240 calls per day (the free tier allows 250). Polling pauses until the next day when it is used up.
- **Quiet hours** (default on): no polling from 00:00 to 06:00 local time, except one first check for a newly added parcel.
- **Back-off:** failing carriers are retried after 30 min, then 1 h, 2 h … up to 6 h. A failure is logged once, not every cycle.
- **Rate limits:** a carrier that answers *429* is paused for an hour.
- **Options:** change how long delivered parcels are kept and turn quiet hours off (Configure on the integration).

## Troubleshooting

- Enable debug logging: `logger: logs: custom_components.package_tracker: debug`. PostNL raw responses and unmapped status texts are logged.
- **Download diagnostics** from the integration page; tracking numbers, postal codes, names and keys are redacted.
- PostNL status texts are matched in Dutch. If a parcel shows the wrong status, open an issue with the debug line.
- PostNL, GLS/DPD (via 17TRACK) rely on endpoints that are not officially supported and can change without notice.

## Development

```bash
pip install -r requirements_test.txt
pytest
```

The icon source is `design/icon.svg`; PNGs live in `custom_components/package_tracker/brand/`.

## Changelog

**0.2.1** – day-only delivery estimates are shown as a date instead of midnight ("in 55 minutes"); naive carrier timestamps are made timezone-aware; all-day calendar events; delivery window end exposed.
**0.2.0** – parcels as config subentries (UI add/remove), credential validation, re-authentication and reconfigure, smart polling with budget/back-off/quiet hours, per-parcel sensors, next delivery, arriving today, calendar, refresh button, specific events, notification blueprint, diagnostics, translations (EN/NL), icon, CI, tests, optional 17TRACK fallback for GLS/DPD.
**0.1.0** – first scaffold (DHL, UPS, PostNL).
