"""Diagnostics of the EMT Madrid integration."""

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import CONF_STATION_ID, SUBENTRY_TYPE_BIKE_STATION
from .coordinator import EMTConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EMTConfigEntry
) -> dict[str, Any]:
    """Return the data of an account. The credentials are left out."""
    data = entry.runtime_data
    station_ids = [
        subentry.data[CONF_STATION_ID]
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_BIKE_STATION
    ]
    return {
        "stops": [
            {
                "stop_id": coordinator.stop_id,
                "selected_lines": coordinator.selected_lines,
                **_status(coordinator),
                "data": asdict(coordinator.data) if coordinator.data else None,
            }
            for coordinator in data.stops.values()
        ],
        "incidents": data.incidents
        and {
            **_status(data.incidents),
            "data": [asdict(incident) for incident in data.incidents.data or []],
        },
        "bike_stations": data.bikes
        and {
            **_status(data.bikes),
            "data": {
                station_id: asdict(station)
                if (station := (data.bikes.data or {}).get(station_id))
                else None
                for station_id in station_ids
            },
        },
    }


def _status(coordinator: DataUpdateCoordinator[Any]) -> dict[str, Any]:
    return {
        "last_update_success": coordinator.last_update_success,
        "last_exception": repr(coordinator.last_exception),
    }
