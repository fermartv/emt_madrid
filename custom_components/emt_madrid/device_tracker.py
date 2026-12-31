"""Position of the buses that are coming to the stops."""

from base64 import b64encode
from html import escape
from typing import Any

from emt_madrid import BusArrival

from homeassistant.components.device_tracker import TrackerEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import ATTR_ENTITY_PICTURE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import ATTRIBUTION
from .coordinator import EMTConfigEntry, StopCoordinator
from .helpers import next_bus, stop_device, stop_unique_id

PARALLEL_UPDATES = 0

BADGE_COLOR = "#0055a4"
BADGE_SIZE = 100
BADGE_MAX_FONT_SIZE = 56
BADGE_TEXT_WIDTH = 135


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EMTConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the buses of the stops that show them on the map."""
    for subentry_id, coordinator in entry.runtime_data.stops.items():
        if coordinator.show_buses_on_map:
            _follow_buses(
                entry, entry.subentries[subentry_id], coordinator, async_add_entities
            )


@callback
def _follow_buses(
    entry: EMTConfigEntry,
    subentry: ConfigSubentry,
    coordinator: StopCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a tracker for each line of the stop as soon as it is known."""
    added: set[str] = set()

    @callback
    def add_new_lines() -> None:
        new = [line for line in coordinator.followed_lines if line not in added]
        if not new:
            return
        added.update(new)
        async_add_entities(
            [NextBusTracker(coordinator, line) for line in new],
            config_subentry_id=subentry.subentry_id,
        )

    add_new_lines()
    entry.async_on_unload(coordinator.async_add_listener(add_new_lines))


class NextBusTracker(CoordinatorEntity[StopCoordinator], TrackerEntity):
    """Position of the next bus of a line, whichever vehicle it is.

    When a bus passes by the stop, the tracker moves on to the following one. Without
    a known position it has no coordinates, so the map does not show it.
    """

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True
    _attr_translation_key = "next_bus"
    _unrecorded_attributes = frozenset({ATTR_ENTITY_PICTURE})

    def __init__(self, coordinator: StopCoordinator, line_number: str) -> None:
        """Initialize the tracker."""
        super().__init__(coordinator)
        self._line_number = line_number
        self._attr_unique_id = stop_unique_id(coordinator.stop_id, line_number)
        self._attr_translation_placeholders = {"line": line_number}
        self._attr_device_info = stop_device(coordinator.data)
        self._attr_entity_picture = _line_badge(line_number)
        self._update_position()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_position()
        super()._handle_coordinator_update()

    @callback
    def _update_position(self) -> None:
        bus = next_bus(self.coordinator.data, self._line_number)
        self._attr_longitude, self._attr_latitude = (
            bus.coordinates if bus and bus.coordinates else (None, None)
        )
        self._attr_extra_state_attributes = _bus_attributes(self._line_number, bus)


def _bus_attributes(line_number: str, bus: BusArrival | None) -> dict[str, Any]:
    return {
        "line": line_number,
        "destination": bus.destination if bus else None,
        "bus_id": bus.bus_id if bus else None,
    }


def _line_badge(line_number: str) -> str:
    """Return an image with the number of a line, to use it as its marker.

    Without an image, the map shows the initials of the name, which are the same for
    all the buses of a stop. The frontend does not quote the URL in its CSS, so the
    image is encoded in Base64, which has no characters that could break it.
    """
    font_size = min(BADGE_MAX_FONT_SIZE, BADGE_TEXT_WIDTH // max(len(line_number), 1))
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{BADGE_SIZE}"'
        f' height="{BADGE_SIZE}" viewBox="0 0 {BADGE_SIZE} {BADGE_SIZE}">'
        f'<rect width="100%" height="100%" fill="{BADGE_COLOR}"/>'
        f'<text x="50%" y="50%" dy=".35em" fill="#fff" text-anchor="middle"'
        f' font-family="sans-serif" font-weight="bold" font-size="{font_size}">'
        f"{escape(line_number)}</text></svg>"
    )
    return f"data:image/svg+xml;base64,{b64encode(svg.encode()).decode()}"
