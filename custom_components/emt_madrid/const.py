"""Constants for the EMT Madrid integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "emt_madrid"
ATTRIBUTION: Final = "Data provided by EMT Madrid MobilityLabs"

# Home Assistant writes this title in its log, so it must not be the email.
ACCOUNT_TITLE: Final = "EMT Madrid"

SUBENTRY_TYPE_STOP: Final = "stop"
SUBENTRY_TYPE_BIKE_STATION: Final = "bike_station"

CONF_STOP_ID: Final = "stop"
CONF_BUS_LINES: Final = "lines"
CONF_SHOW_ON_MAP: Final = "show_on_map"
CONF_SHOW_BUSES_ON_MAP: Final = "show_buses_on_map"
CONF_STOPS: Final = "stops"
CONF_IMPORTED: Final = "imported"
CONF_STATION_ID: Final = "station"

ATTR_INCIDENTS: Final = "incidents"
LOCATION: Final = "location"

DEFAULT_ICON: Final = "mdi:bus"

MIN_SEARCH_RADIUS: Final = 100
DEFAULT_SEARCH_RADIUS: Final = 300
MAX_SEARCH_RADIUS: Final = 1000
MAX_LINES_IN_SEARCH: Final = 5

UPDATE_INTERVAL: Final = timedelta(seconds=60)
BIKES_UPDATE_INTERVAL: Final = timedelta(minutes=2)
INCIDENTS_UPDATE_INTERVAL: Final = timedelta(minutes=30)
INCIDENTS_MEMORY: Final = timedelta(days=30)
RATE_LIMIT_PAUSE: Final = timedelta(minutes=15)

MAX_MINUTES: Final = 45
