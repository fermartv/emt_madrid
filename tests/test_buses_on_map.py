"""Tests for the buses on the map."""

from base64 import b64decode
from xml.etree import ElementTree

from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import AddAccount, line_sensors, next_update, set_up, stop_subentry
from .fake_emt import FakeEMT, bus

BUS_27 = "device_tracker.cibeles_bus_27"
BUS_5 = "device_tracker.cibeles_bus_5"
LINE_27 = "sensor.cibeles_line_27"


def at(longitude: float, latitude: float) -> dict:
    """Return the position of a bus as the API sends it."""
    return {"geometry": {"type": "Point", "coordinates": [longitude, latitude]}}


def position(hass: HomeAssistant, entity_id: str) -> tuple[float, float] | None:
    """Return where the map shows an entity, or None if it does not show it."""
    attributes = hass.states.get(entity_id).attributes
    if "latitude" not in attributes and "longitude" not in attributes:
        return None
    return attributes["longitude"], attributes["latitude"]


async def test_next_bus_of_each_line_is_on_the_map(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The API does not sort the buses."""
    emt.stops[72].buses = [
        bus("27", 600, bus=1, **at(-3.1, 40.1)),
        bus("27", 120, bus=2, **at(-3.2, 40.2)),
        bus("5", 300, bus=3, **at(-3.3, 40.3)),
    ]
    await set_up(hass, add_account(stop_subentry(72, show_buses_on_map=True)))

    assert set(hass.states.async_entity_ids("device_tracker")) == {BUS_27, BUS_5}
    assert position(hass, BUS_27) == (-3.2, 40.2)
    assert position(hass, BUS_5) == (-3.3, 40.3)
    state = hass.states.get(BUS_27)
    assert state.name == "Cibeles Bus 27"
    assert state.attributes["line"] == "27"
    assert state.attributes["destination"] == "PLAZA CASTILLA"
    assert state.attributes["bus_id"] == 2


async def test_marker_shows_the_number_of_the_line(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The initials of the name are the same for all the buses of a stop."""
    await set_up(hass, add_account(stop_subentry(72, show_buses_on_map=True)))

    for entity_id, number in ((BUS_27, "27"), (BUS_5, "5")):
        picture = hass.states.get(entity_id).attributes["entity_picture"]
        header, content = picture.split(",")
        assert header == "data:image/svg+xml;base64"
        assert "".join(ElementTree.fromstring(b64decode(content)).itertext()) == number


async def test_only_the_selected_lines_are_on_the_map(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The buses belong to the device of the stop, like the sensors."""
    await set_up(hass, add_account(stop_subentry(72, "27", show_buses_on_map=True)))

    assert hass.states.async_entity_ids("device_tracker") == [BUS_27]
    registry = er.async_get(hass)
    assert registry.async_get(BUS_27).device_id == registry.async_get(LINE_27).device_id


async def test_buses_move_without_additional_requests(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The position comes with the arrivals."""
    await set_up(hass, add_account(stop_subentry(72, "27", show_buses_on_map=True)))
    before = emt.requests.copy()

    emt.stops[72].buses = [bus("27", 60, **at(-3.5, 40.5))]
    await next_update(hass, freezer)

    assert position(hass, BUS_27) == (-3.5, 40.5)
    assert sum((emt.requests - before).values()) == 1


async def test_tracker_moves_on_when_the_bus_passes(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """It follows the next bus, and nothing when there are no more."""
    following = bus("27", 600, bus=2, **at(-3.2, 40.2))
    emt.stops[72].buses = [bus("27", 30, bus=1, **at(-3.1, 40.1)), following]
    await set_up(hass, add_account(stop_subentry(72, "27", show_buses_on_map=True)))
    assert hass.states.get(BUS_27).attributes["bus_id"] == 1

    emt.stops[72].buses = [following]
    await next_update(hass, freezer)
    assert hass.states.get(BUS_27).attributes["bus_id"] == 2
    assert position(hass, BUS_27) == (-3.2, 40.2)

    emt.stops[72].buses = []
    await next_update(hass, freezer)
    assert hass.states.get(BUS_27).state == STATE_UNKNOWN
    assert hass.states.get(BUS_27).attributes["bus_id"] is None
    assert position(hass, BUS_27) is None


async def test_bus_without_position_is_not_on_the_map(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The API sends the coordinates 0, 0 when it does not know them."""
    emt.stops[72].buses = [bus("27", 120, **at(0, 0))]
    await set_up(hass, add_account(stop_subentry(72, "27", show_buses_on_map=True)))
    assert position(hass, BUS_27) is None
    assert hass.states.get(LINE_27).state == "2"

    emt.stops[72].buses = [bus("27", 60, **at(-3.5, 40.5))]
    await next_update(hass, freezer)
    assert position(hass, BUS_27) == (-3.5, 40.5)


async def test_buses_leave_the_map_if_emt_does_not_answer(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Unlike the stop, a bus is not where it was."""
    await set_up(hass, add_account(stop_subentry(72, "27", show_buses_on_map=True)))
    emt.is_down = True
    await next_update(hass, freezer)

    assert hass.states.get(BUS_27).state == STATE_UNAVAILABLE
    assert position(hass, BUS_27) is None


async def test_buses_appear_when_emt_answers(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The lines are unknown if EMT is not answering at startup."""
    emt.stops[72].fails = True
    await set_up(hass, add_account(stop_subentry(72, "27", show_buses_on_map=True)))
    assert hass.states.get(BUS_27) is None

    emt.stops[72].fails = False
    await next_update(hass, freezer)
    assert position(hass, BUS_27) == (-3.6929, 40.4186)


@pytest.mark.parametrize("option", [{}, {"show_buses_on_map": False}])
async def test_buses_are_not_on_the_map_by_default(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, option: dict[str, bool]
) -> None:
    """Showing the stop does not show its buses."""
    await set_up(hass, add_account(stop_subentry(72, show_on_map=True, **option)))

    assert hass.states.async_entity_ids("device_tracker") == []


async def test_choose_the_buses_when_adding_a_stop(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The option is in the same form as the lines."""
    entry = add_account()
    await set_up(hass, entry)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "stop"), context={"source": SOURCE_USER}
    )
    flow_id = result["flow_id"]
    await hass.config_entries.subentries.async_configure(
        flow_id, {"next_step_id": "number"}
    )
    await hass.config_entries.subentries.async_configure(flow_id, {"stop": 72})
    result = await hass.config_entries.subentries.async_configure(
        flow_id, {"lines": ["27"], "show_buses_on_map": True}
    )
    await hass.async_block_till_done()

    assert result["data"]["show_buses_on_map"] is True
    assert position(hass, BUS_27) == (-3.6929, 40.4186)


@pytest.mark.parametrize("lines", [[], ["27"]])
async def test_change_the_buses_of_an_existing_stop(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, lines: list[str]
) -> None:
    """Turning the option on and off does not affect the sensors."""
    entry = add_account(stop_subentry(72, *lines))
    await set_up(hass, entry)
    (subentry_id,) = entry.subentries
    sensors = line_sensors(hass)
    registry = er.async_get(hass)

    for show_buses in (True, False):
        result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
        await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"lines": lines, "show_buses_on_map": show_buses}
        )
        await hass.async_block_till_done()

        assert (hass.states.get(BUS_27) is not None) is show_buses
        assert (registry.async_get(BUS_27) is not None) is show_buses
        assert line_sensors(hass) == sensors


async def test_bus_of_an_unchecked_line_is_removed(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The buses follow the same lines as the sensors."""
    entry = add_account(stop_subentry(72, "27", "5", show_buses_on_map=True))
    await set_up(hass, entry)
    (subentry_id,) = entry.subentries

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"lines": ["5"], "show_buses_on_map": True}
    )
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert registry.async_get(BUS_27) is None
    assert registry.async_get(BUS_5) is not None
