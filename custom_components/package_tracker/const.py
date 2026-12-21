"""Constants for Package Tracker."""
from datetime import timedelta

DOMAIN = "package_tracker"

CONF_DHL_API_KEY = "dhl_api_key"
CONF_UPS_CLIENT_ID = "ups_client_id"
CONF_UPS_CLIENT_SECRET = "ups_client_secret"

CARRIERS = ["dhl", "ups", "postnl", "gls", "dpd"]

EVENT_STATUS_CHANGED = f"{DOMAIN}_status_changed"

UPDATE_INTERVAL = timedelta(minutes=30)  # DHL free tier: 250 calls/day
KEEP_DELIVERED_DAYS = 3

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1
