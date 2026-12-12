# Ported Arbox core: legacy DTOs, comments and fixture codes are not verified Fizikal contracts.
"""Constants for the Fizikal integration (thin client of fizikal-server)."""

DOMAIN = "fizikal_companion"

CONF_BASE_URL = "base_url"
CONF_API_KEY = "api_key"

DEFAULT_BASE_URL = "http://fizikal-server:8000"
DEFAULT_SCAN_INTERVAL = 5  # minutes — reads the server's local DB, not Fizikal

# Services
SERVICE_BOOK_CLASS = "book_class"
SERVICE_CANCEL_BOOKING = "cancel_booking"
SERVICE_JOIN_STANDBY = "join_standby"
