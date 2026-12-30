"""Events of the bus stops."""

import asyncio

from emt_madrid import Incident

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTR_INCIDENTS, ATTRIBUTION
from .coordinator import EMTConfigEntry, IncidentsCoordinator, StopCoordinator
from .helpers import incident_summary, stop_device, stop_unique_id

PARALLEL_UPDATES = 0

EVENT_NEW_INCIDENT = "new_incident"

# Home Assistant does not tell apart two events of the same millisecond, and the
# automations need a moment to start listening after a restart.
SECONDS_BETWEEN_EVENTS = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EMTConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the events of every stop of an account."""
    if incidents := entry.runtime_data.incidents:
        for subentry_id, stop in entry.runtime_data.stops.items():
            _follow_incidents(
                entry,
                entry.subentries[subentry_id],
                incidents,
                stop,
                async_add_entities,
            )


@callback
def _follow_incidents(
    entry: EMTConfigEntry,
    subentry: ConfigSubentry,
    incidents: IncidentsCoordinator,
    stop: StopCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the entity of a stop as soon as its lines are known."""
    added = False

    @callback
    def add_entity() -> None:
        nonlocal added
        if added or stop.data is None:
            return
        added = True
        async_add_entities(
            [NewIncidentEvent(incidents, stop)],
            config_subentry_id=subentry.subentry_id,
        )

    add_entity()
    entry.async_on_unload(stop.async_add_listener(add_entity))


class NewIncidentEvent(CoordinatorEntity[IncidentsCoordinator], EventEntity):
    """Event for each new service alert of the lines followed at a stop."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    _attr_translation_key = "incidents"

    def __init__(
        self, coordinator: IncidentsCoordinator, stop: StopCoordinator
    ) -> None:
        """Initialize the event."""
        super().__init__(coordinator)
        self._stop = stop
        self._attr_event_types = [EVENT_NEW_INCIDENT]
        self._attr_unique_id = stop_unique_id(stop.stop_id, ATTR_INCIDENTS)
        self._attr_device_info = stop_device(stop.data)

    @property
    def available(self) -> bool:
        """Return that the last event is always known.

        If it became unavailable when EMT fails, coming back would look like an event.
        """
        return True

    async def async_added_to_hass(self) -> None:
        """Announce the alerts published while Home Assistant was stopped."""
        await super().async_added_to_hass()

        @callback
        def announce(_: HomeAssistant) -> None:
            self._announce_new_incidents()

        self.async_on_remove(async_at_started(self.hass, announce))

    @callback
    def _handle_coordinator_update(self) -> None:
        self._announce_new_incidents()

    @callback
    def _announce_new_incidents(self) -> None:
        new = [
            incident
            for incident in self.coordinator.new_incidents
            if self._stop.is_affected_by(incident)
        ]
        if new:
            self.coordinator.config_entry.async_create_background_task(
                self.hass, self._async_announce(new), f"{self.entity_id} new alerts"
            )

    async def _async_announce(self, incidents: list[Incident]) -> None:
        for incident in incidents:
            await asyncio.sleep(SECONDS_BETWEEN_EVENTS)
            self._trigger_event(EVENT_NEW_INCIDENT, incident_summary(incident))
            self.async_write_ha_state()
