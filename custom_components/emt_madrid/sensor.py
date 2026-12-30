"""Sensors of the bus stops and the BiciMAD stations."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
import logging
from typing import Any

from emt_madrid import BikeStation, Incident, Line

from homeassistant.components.sensor import (
    DOMAIN as SENSOR_DOMAIN,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import ATTR_LATITUDE, ATTR_LONGITUDE, CONF_ICON, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import (
    AddConfigEntryEntitiesCallback,
    AddEntitiesCallback,
)
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import (
    ATTR_INCIDENTS,
    ATTRIBUTION,
    CONF_IMPORTED,
    CONF_SHOW_ON_MAP,
    CONF_STATION_ID,
    LOCATION,
    MAX_MINUTES,
    SUBENTRY_TYPE_BIKE_STATION,
)
from .coordinator import (
    BikesCoordinator,
    EMTConfigEntry,
    EMTCoordinator,
    IncidentsCoordinator,
    StopCoordinator,
)
from .helpers import (
    lines_by_number,
    next_bus,
    station_device,
    station_unique_id,
    stop_device,
    stop_unique_id,
)
from .yaml_import import PLATFORM_SCHEMA  # noqa: F401

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

ATTR_NEXT_UP = "next_bus"
ATTR_STATION_NUMBER = "station_number"
ATTR_STOP_ID = "stop_id"
ATTR_STOP_NAME = "stop_name"
ATTR_STOP_ADDRESS = "stop_address"
ATTR_LINE = "line"
ATTR_LINE_DESTINATION = "destination"
ATTR_LINE_ORIGIN = "origin"
ATTR_LINE_START_TIME = "start_time"
ATTR_LINE_END_TIME = "end_time"
ATTR_LINE_MAX_FREQ = "max_frequency"
ATTR_LINE_MIN_FREQ = "min_frequency"
ATTR_BUS_LATITUDE = "bus_latitude"
ATTR_BUS_LONGITUDE = "bus_longitude"
ATTR_BUS_ID = "bus_id"
ATTR_BUS_DISTANCE = "bus_distance"
ATTR_BUS_ESTIMATE_SECONDS = "bus_estimate_seconds"


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Accept the YAML configuration, which async_setup imports as entries."""


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EMTConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors of every stop and station of an account."""
    if bikes := entry.runtime_data.bikes:
        for subentry in entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_TYPE_BIKE_STATION:
                async_add_entities(
                    [
                        BikeStationSensor(bikes, subentry, description)
                        for description in BIKE_STATION_SENSORS
                    ],
                    config_subentry_id=subentry.subentry_id,
                )
                if subentry.data.get(CONF_SHOW_ON_MAP, False):
                    _follow_location(
                        entry,
                        subentry,
                        bikes,
                        partial(_station_location, bikes, subentry),
                        async_add_entities,
                    )

    for subentry_id, coordinator in entry.runtime_data.stops.items():
        subentry = entry.subentries[subentry_id]
        _follow_lines(entry, subentry, coordinator, async_add_entities)
        if coordinator.show_on_map:
            _follow_location(
                entry,
                subentry,
                coordinator,
                partial(_stop_location, coordinator),
                async_add_entities,
            )


@callback
def _follow_lines(
    entry: EMTConfigEntry,
    subentry: ConfigSubentry,
    coordinator: StopCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a sensor for each line of the stop as soon as it is known.

    The lines can be unknown at startup if the API fails, and EMT can change them.
    """
    added: set[str] = set()
    reported: set[str] = set()

    @callback
    def add_new_lines() -> None:
        if coordinator.data is None:
            return
        served = lines_by_number(coordinator.data).keys()
        wanted = coordinator.selected_lines or served

        if missing := set(wanted) - served - added - reported:
            reported.update(missing)
            _LOGGER.warning(
                "Lines %s do not serve stop %s (%s)",
                ", ".join(sorted(missing)),
                coordinator.stop_id,
                coordinator.data.stop_name,
            )

        new = [line for line in coordinator.followed_lines if line not in added]
        if not new:
            return
        entities: list[SensorEntity] = [
            BusLineSensor(
                coordinator,
                entry.runtime_data.incidents,
                number,
                subentry.data.get(CONF_ICON),
                keep_yaml_entity_id=subentry.data.get(CONF_IMPORTED, False),
            )
            for number in new
        ]
        if not added and (incidents := entry.runtime_data.incidents):
            entities.append(IncidentsSensor(incidents, coordinator))
        added.update(new)
        async_add_entities(entities, config_subentry_id=subentry.subentry_id)

    add_new_lines()
    entry.async_on_unload(coordinator.async_add_listener(add_new_lines))


@callback
def _follow_location(
    entry: EMTConfigEntry,
    subentry: ConfigSubentry,
    coordinator: EMTCoordinator[Any],
    create_sensor: Callable[[], "LocationSensor | None"],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Show a stop or a station on the map as soon as its position is known."""
    added = False

    @callback
    def add_location() -> None:
        nonlocal added
        if added or (sensor := create_sensor()) is None:
            return
        added = True
        async_add_entities([sensor], config_subentry_id=subentry.subentry_id)

    add_location()
    entry.async_on_unload(coordinator.async_add_listener(add_location))


def _stop_location(coordinator: StopCoordinator) -> "LocationSensor | None":
    """Return the sensor that places a stop on the map, if its position is known."""
    stop = coordinator.data
    if stop is None or not stop.stop_coordinates:
        return None
    return LocationSensor(
        unique_id=stop_unique_id(coordinator.stop_id, LOCATION),
        device=stop_device(stop),
        translation_key="location",
        address=stop.stop_address,
        coordinates=stop.stop_coordinates,
        attributes={ATTR_STOP_ID: coordinator.stop_id},
    )


def _station_location(
    coordinator: BikesCoordinator, subentry: ConfigSubentry
) -> "LocationSensor | None":
    """Return the sensor that places a station on the map, if its position is known."""
    station_id = subentry.data[CONF_STATION_ID]
    station = (coordinator.data or {}).get(station_id)
    if station is None or not station.coordinates:
        return None
    return LocationSensor(
        unique_id=station_unique_id(station_id, LOCATION),
        device=station_device(station_id, subentry.title),
        translation_key="station_location",
        address=station.address or None,
        coordinates=station.coordinates,
        attributes={ATTR_STATION_NUMBER: station.number},
    )


def _yaml_entity_id(line_number: str, stop_name: str) -> str:
    """Return the entity ID that version 2 gave to a sensor.

    Before 2.1.0 the sensors had no unique ID, so Home Assistant cannot link them to
    the new ones. It ignores this suggestion if the sensor is already registered.
    """
    return f"{SENSOR_DOMAIN}.{slugify(f'Bus {line_number} - {stop_name}')}"


class BusLineSensor(CoordinatorEntity[StopCoordinator], SensorEntity):
    """Minutes until the next bus of a line arrives at a stop."""

    _attr_attribution = ATTRIBUTION
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_has_entity_name = True
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_translation_key = "next_bus"
    _unrecorded_attributes = frozenset({ATTR_INCIDENTS})

    def __init__(
        self,
        coordinator: StopCoordinator,
        incidents: IncidentsCoordinator | None,
        line_number: str,
        icon: str | None,
        *,
        keep_yaml_entity_id: bool = False,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._incidents_coordinator = incidents
        self._line_number = line_number
        self._attr_unique_id = stop_unique_id(coordinator.stop_id, line_number)
        self._attr_translation_placeholders = {"line": line_number}
        if icon:
            self._attr_icon = icon
        if keep_yaml_entity_id:
            self.entity_id = _yaml_entity_id(line_number, coordinator.data.stop_name)
        self._attr_device_info = stop_device(coordinator.data)

    @property
    def _line(self) -> Line | None:
        return lines_by_number(self.coordinator.data).get(self._line_number)

    @property
    def _incidents(self) -> list[dict[str, Any]] | None:
        """Return the alerts of the line, or None if they are unknown."""
        incidents = self._incidents_coordinator
        if incidents is None or not incidents.last_update_success:
            return None
        return [
            _incident_attributes(incident)
            for incident in incidents.data
            if incident.affects(self._line_number)
        ]

    @property
    def available(self) -> bool:
        """Return whether there is fresh information about the line."""
        return super().available and self._line is not None

    @property
    def native_value(self) -> int | None:
        """Return the minutes until the next bus, or None if there is none."""
        return _limit(self._line.arrival) if self._line else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the details of the line, the stop and the next bus."""
        if (line := self._line) is None:
            return None
        stop = self.coordinator.data
        attributes = {
            ATTR_NEXT_UP: _limit(line.next_arrival),
            ATTR_LINE: line.line_number,
            ATTR_LINE_DESTINATION: line.destination,
            ATTR_LINE_ORIGIN: line.origin,
            ATTR_LINE_START_TIME: str(line.start_time) if line.start_time else None,
            ATTR_LINE_END_TIME: str(line.end_time) if line.end_time else None,
            ATTR_LINE_MAX_FREQ: line.max_frequency,
            ATTR_LINE_MIN_FREQ: line.min_frequency,
            ATTR_STOP_ID: self.coordinator.stop_id,
            ATTR_STOP_NAME: stop.stop_name,
            ATTR_STOP_ADDRESS: stop.stop_address,
            ATTR_BUS_LATITUDE: None,
            ATTR_BUS_LONGITUDE: None,
            ATTR_BUS_ID: None,
            ATTR_BUS_DISTANCE: None,
            ATTR_BUS_ESTIMATE_SECONDS: None,
            ATTR_INCIDENTS: self._incidents,
        }
        if bus := next_bus(stop, self._line_number):
            attributes[ATTR_BUS_ID] = bus.bus_id
            attributes[ATTR_BUS_DISTANCE] = bus.distance_bus
            if not bus.is_beyond_horizon:
                attributes[ATTR_BUS_ESTIMATE_SECONDS] = bus.estimate_arrive_sec
            if bus.coordinates:
                attributes[ATTR_BUS_LONGITUDE], attributes[ATTR_BUS_LATITUDE] = (
                    bus.coordinates
                )
        return attributes


def _limit(minutes: int | None) -> int | None:
    """Limit the minutes: beyond that, the API only says that the bus is far."""
    return None if minutes is None else min(minutes, MAX_MINUTES)


def _incident_attributes(incident: Incident) -> dict[str, Any]:
    """Return the summary of an alert. The link has the complete text."""
    return {
        "title": incident.title,
        "lines": incident.lines,
        "cause": incident.cause,
        "effect": incident.effect,
        "start": incident.start,
        "end": incident.end,
        "url": incident.url,
    }


class IncidentsSensor(CoordinatorEntity[IncidentsCoordinator], SensorEntity):
    """Number of active service alerts of the lines followed at a stop."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "incidents"
    # The texts are long and stay the same for weeks.
    _unrecorded_attributes = frozenset({ATTR_INCIDENTS})

    def __init__(
        self, coordinator: IncidentsCoordinator, stop: StopCoordinator
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._stop = stop
        self._attr_unique_id = stop_unique_id(stop.stop_id, ATTR_INCIDENTS)
        self._attr_device_info = stop_device(stop.data)

    @property
    def _incidents(self) -> list[Incident]:
        lines = self._stop.selected_lines or lines_by_number(self._stop.data)
        return [
            incident
            for incident in self.coordinator.data
            if any(incident.affects(line) for line in lines)
        ]

    @property
    def native_value(self) -> int:
        """Return the number of alerts."""
        return len(self._incidents)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return a summary of each alert. The link has the complete text."""
        return {
            ATTR_INCIDENTS: [
                _incident_attributes(incident) for incident in self._incidents
            ]
        }


class LocationSensor(SensorEntity):
    """Address of a stop or a station, with the attributes that place it on the map.

    They do not move, so they stay on the map while EMT is not answering. The sensor
    has the name of the device because that is the text of its marker.
    """

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(
        self,
        *,
        unique_id: str,
        device: DeviceInfo,
        translation_key: str,
        address: str | None,
        coordinates: list[float],
        attributes: dict[str, Any],
    ) -> None:
        """Initialize the sensor."""
        longitude, latitude = coordinates
        self._attr_unique_id = unique_id
        self._attr_device_info = device
        self._attr_translation_key = translation_key
        self._attr_native_value = address
        self._attr_extra_state_attributes = {
            **attributes,
            ATTR_LATITUDE: latitude,
            ATTR_LONGITUDE: longitude,
        }


@dataclass(frozen=True, kw_only=True)
class BikeStationSensorDescription(SensorEntityDescription):
    """Describe a sensor of a BiciMAD station."""

    value_fn: Callable[[BikeStation], int]


BIKE_STATION_SENSORS = (
    BikeStationSensorDescription(
        key="bikes",
        translation_key="bikes",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda station: station.bikes,
    ),
    BikeStationSensorDescription(
        key="free_docks",
        translation_key="free_docks",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda station: station.free_bases,
    ),
)


class BikeStationSensor(CoordinatorEntity[BikesCoordinator], SensorEntity):
    """Bikes or free docks of a BiciMAD station."""

    entity_description: BikeStationSensorDescription
    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BikesCoordinator,
        subentry: ConfigSubentry,
        description: BikeStationSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._station_id: int = subentry.data[CONF_STATION_ID]
        self._attr_unique_id = station_unique_id(self._station_id, description.key)
        self._attr_device_info = station_device(self._station_id, subentry.title)

    @property
    def _station(self) -> BikeStation | None:
        return self.coordinator.data.get(self._station_id)

    @property
    def available(self) -> bool:
        """Return whether the station is in service.

        Otherwise the API reports 0 bikes, which looks like an empty station.
        """
        return (
            super().available
            and self._station is not None
            and self._station.is_available
        )

    @property
    def native_value(self) -> int | None:
        """Return the number of bikes or docks."""
        return (
            self.entity_description.value_fn(self._station) if self._station else None
        )
