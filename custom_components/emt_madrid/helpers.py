"""Helpers for the EMT Madrid integration."""

from emt_madrid import BikeStation, BusArrival, Line, Stop

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import (
    CONF_STATION_ID,
    CONF_STOP_ID,
    DOMAIN,
    SUBENTRY_TYPE_BIKE_STATION,
    SUBENTRY_TYPE_STOP,
)


def placeholder_title(stop_id: int) -> str:
    """Return the title of a stop whose name is not known yet."""
    return str(stop_id)


def stop_title(stop: Stop) -> str:
    """Return the title of a stop."""
    return f"{stop.stop_name} ({stop.stop_id})"


def station_title(station: BikeStation) -> str:
    """Return the title of a BiciMAD station, which usually has the number."""
    if station.name.startswith(station.number):
        return station.name
    return f"{station.number} - {station.name}"


def lines_by_number(stop: Stop) -> dict[str, Line]:
    """Return the lines of a stop by number, keeping the first of each one.

    The API repeats the lines that pass by the stop in both directions, but it does
    not tell the direction of the arrivals, so they can only share a sensor.
    """
    lines: dict[str, Line] = {}
    for line in stop.stop_lines:
        lines.setdefault(line.line_number, line)
    return lines


def next_bus(stop: Stop, line_number: str) -> BusArrival | None:
    """Return the next bus of a line. The API does not sort them."""
    return min(
        (
            bus
            for bus in stop.bus_arrivals
            if bus.line == line_number and bus.estimate_arrive_sec is not None
        ),
        key=lambda bus: bus.estimate_arrive_sec,
        default=None,
    )


def stop_unique_id(stop_id: int, name: str) -> str:
    """Return the identifier that keeps the history and the settings of an entity."""
    return f"{stop_id}_{name}"


def stop_device(stop: Stop) -> DeviceInfo:
    """Return the device that groups the entities of a stop."""
    return DeviceInfo(
        identifiers={(DOMAIN, str(stop.stop_id))},
        name=stop.stop_name,
        manufacturer="EMT Madrid",
        model=stop.stop_address,
        entry_type=DeviceEntryType.SERVICE,
    )


def line_labels(stop: Stop) -> dict[str, str]:
    """Return the text that describes each line, with every destination it has."""
    destinations: dict[str, list[str]] = {}
    for line in stop.stop_lines:
        # Circular lines only have one terminus.
        destination = line.destination or line.origin
        if destination not in destinations.setdefault(line.line_number, []):
            destinations[line.line_number].append(destination)
    return {number: f"{number} → {' / '.join(d)}" for number, d in destinations.items()}


@callback
def configured_stop_ids(hass: HomeAssistant) -> set[int]:
    """Return the stops configured in any account."""
    return _configured(hass, SUBENTRY_TYPE_STOP, CONF_STOP_ID)


@callback
def configured_station_ids(hass: HomeAssistant) -> set[int]:
    """Return the BiciMAD stations configured in any account."""
    return _configured(hass, SUBENTRY_TYPE_BIKE_STATION, CONF_STATION_ID)


def _configured(hass: HomeAssistant, subentry_type: str, key: str) -> set[int]:
    return {
        subentry.data[key]
        for entry in hass.config_entries.async_entries(DOMAIN)
        for subentry in entry.subentries.values()
        if subentry.subentry_type == subentry_type
    }
