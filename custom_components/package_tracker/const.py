"""Constants for Package Tracker."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "package_tracker"

# Credentials (config entry data)
CONF_DHL_API_KEY = "dhl_api_key"
CONF_UPS_CLIENT_ID = "ups_client_id"
CONF_UPS_CLIENT_SECRET = "ups_client_secret"
CONF_TRACK17_API_KEY = "track17_api_key"

# Options
CONF_KEEP_DELIVERED_DAYS = "keep_delivered_days"
CONF_QUIET_HOURS = "quiet_hours"
DEFAULT_KEEP_DELIVERED_DAYS = 3
DEFAULT_QUIET_HOURS = True

# Parcel subentry data
SUBENTRY_PARCEL = "parcel"
CONF_CARRIER = "carrier"
CONF_TRACKING_NUMBER = "tracking_number"
CONF_POSTAL_CODE = "postal_code"
CONF_NAME = "name"

CARRIERS = ["postnl", "dhl", "ups", "gls", "dpd"]

# Events
EVENT_STATUS_CHANGED = f"{DOMAIN}_status_changed"
EVENT_DELIVERED = f"{DOMAIN}_delivered"
EVENT_OUT_FOR_DELIVERY = f"{DOMAIN}_out_for_delivery"
EVENT_ETA_CHANGED = f"{DOMAIN}_eta_changed"

# Polling policy: the coordinator ticks often, but each parcel is only polled
# when it is due, so API budgets (DHL: 250 calls/day) are respected.
TICK_INTERVAL = timedelta(minutes=15)
MAX_BACKOFF = timedelta(hours=6)
RATE_LIMIT_COOLDOWN = timedelta(hours=1)
QUIET_START_HOUR = 0  # local time, inclusive
QUIET_END_HOUR = 6  # local time, exclusive

STORAGE_VERSION = 1
