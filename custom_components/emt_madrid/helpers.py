"""Helpers for the EMT Madrid integration."""

from typing import Any

from emt_madrid import BikeStation, BusArrival, Incident, Line, NearbyStop, Stop

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.util.location import distance

from .const import (
    CONF_STATION_ID,
    CONF_STOP_ID,
    DOMAIN,
    MAX_LINES_IN_SEARCH,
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


def upcoming_buses(stop: Stop, line_number: str) -> list[BusArrival]:
    """Return the buses of a line, the closest first. The API does not sort them."""
    return sorted(
        (
            bus
            for bus in stop.bus_arrivals
            if bus.line == line_number and bus.estimate_arrive_sec is not None
        ),
        key=lambda bus: bus.estimate_arrive_sec,
    )


def next_bus(stop: Stop, line_number: str) -> BusArrival | None:
    """Return the next bus of a line."""
    return next(iter(upcoming_buses(stop, line_number)), None)


def incident_summary(incident: Incident) -> dict[str, Any]:
    """Return the details of an alert, without its long text.

    The dates are texts because the events are saved as JSON, and they must look the
    same after a restart.
    """
    return {
        "incident_id": incident.incident_id,
        "title": incident.title,
        "lines": incident.lines,
        "cause": incident.cause,
        "effect": incident.effect,
        "start": incident.start.isoformat() if incident.start else None,
        "end": incident.end.isoformat() if incident.end else None,
        "url": incident.url,
    }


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


def station_unique_id(station_id: int, name: str) -> str:
    """Return the identifier of an entity of a BiciMAD station."""
    return f"bicimad_{station_id}_{name}"


def station_device(station_id: int, title: str) -> DeviceInfo:
    """Return the device that groups the entities of a BiciMAD station."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"bicimad_{station_id}")},
        name=title,
        manufacturer="BiciMAD",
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


def nearby_stop_label(nearby: NearbyStop) -> str:
    """Return the text that tells a stop from the others with the same name.

    It is a single text because the options of a form cannot have a description.
    """
    stop = nearby.stop
    lines = list(line_labels(stop).values())
    summary = ", ".join(lines[:MAX_LINES_IN_SEARCH])
    if hidden := len(lines[MAX_LINES_IN_SEARCH:]):
        summary += f" (+{hidden})"
    # The library returns "Unknown" when EMT does not send the address.
    address = "" if stop.stop_address == "Unknown" else stop.stop_address
    parts = [stop_title(stop), f"{nearby.distance} m", summary, address]
    return " · ".join(part for part in parts if part)


def station_distance(
    station: BikeStation, latitude: float, longitude: float
) -> int | None:
    """Return the metres to a station, if EMT publishes its position."""
    if not station.coordinates:
        return None
    station_longitude, station_latitude = station.coordinates
    metres = distance(latitude, longitude, station_latitude, station_longitude)
    return None if metres is None else round(metres)


def nearby_station_label(station: BikeStation, metres: int) -> str:
    """Return the text that describes a station found around a point."""
    parts = [station_title(station), f"{metres} m", station.address]
    return " · ".join(part for part in parts if part)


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
