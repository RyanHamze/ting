"""Constants for the Ting (Whisker Labs) integration.

These identifiers are the Ting phone app's own public values (not secrets) and
the undocumented cloud endpoints it uses. See PROTOCOL.md and CREDITS.md.
"""

from __future__ import annotations

DOMAIN = "ting"

# --- AWS Cognito (auth) ---
COGNITO_URL = "https://cognito-idp.us-east-1.amazonaws.com/"
COGNITO_REGION = "us-east-1"
COGNITO_USER_POOL_ID = "us-east-1_trW4gH661"
COGNITO_CLIENT_ID = "4akjeqt9gtl8rgg1cksunipk9u"

# --- REST API ---
API_BASE_URL = "https://api.wskr.io"
API_USER = "/api/v1/Users/{user_id}"
API_CONDITIONS = "/api/v1/Users/{user_id}/conditions"
API_NOTIFICATIONS = "/api/v1/Notifications/history/{user_id}"
REQUEST_TIMEOUT = 30  # seconds

# --- Live data (SignalR hub) ---
SIGNALR_URL = "wss://signalr.api.wskr.io/dataHub"

# --- Polling / publishing ---
DEFAULT_SCAN_INTERVAL = 60  # REST hazard/conditions poll, seconds
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 3600
# Live stream is ~4 Hz; throttle state writes so the recorder is not flooded.
DEFAULT_VOLTAGE_PUBLISH_INTERVAL = 5  # seconds
MIN_VOLTAGE_PUBLISH_INTERVAL = 1
MAX_VOLTAGE_PUBLISH_INTERVAL = 60

# --- Config entry keys ---
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_USER_ID = "user_id"
CONF_API_KEY = "api_key"
CONF_ACCESS_TOKEN = "access_token"
CONF_REFRESH_TOKEN = "refresh_token"

# --- Hazard states (derived from efhStatus / ufhStatus) ---
HAZARD_STATES = (
    "no_hazards",
    "learning",
    "reviewed_not_fire",
    "elevated_suspicious",
    "power_quality_hazard",
    "fire_hazard",
    "unknown",
)

# --- Notification event types seen from Ting (eventType field) ---
# Open-ended: anything not listed is reported by the event entity as "unknown",
# with the real type kept in the event attributes.
NOTIFICATION_EVENT_TYPES = (
    "PowerOutage",
    "PowerOutageAndRestored",
    "PowerRestored",
    "CommunityPowerOutage",
    "CommunityPowerBrownout",
    "CommunityPowerRestored",
    "Brownout",
    "Sag",
    "Swell",
    "WeatherAlert",
    "LowTemperature",
    "FireHazard",
    "PowerQualityHazard",
    "FrozenPipe",
    "RssiNotification",
    "unknown",
)

# --- Notification event categories (eventCategory field) ---
NOTIFICATION_CATEGORIES = ("PowerQuality", "FireHazard", "Weather", "Device", "unknown")
