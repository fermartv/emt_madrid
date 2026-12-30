"""Tests for the sensors: what the user sees in Home Assistant."""

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
)

from custom_components.emt_madrid.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .conftest import AddAccount, line_sensors, next_update, set_up, stop_subentry
from .fake_emt import BEYOND_HORIZON, EMAIL, FakeEMT, bus, line

LINE_27 = "sensor.cibeles_line_27"
LINE_5 = "sensor.cibeles_line_5"


async def test_sensor_has_data_from_the_first_moment(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The state and the attributes describe the next buses of the line."""
    await set_up(hass, add_account(stop_subentry(72, "27")))

    state = hass.states.get(LINE_27)
    assert state.state == "2"
    assert state.name == "Cibeles Line 27"
    assert state.attributes == {
        "next_bus": 10,
        "stop_id": 72,
        "stop_name": "Cibeles",
        "stop_address": "Pº de Recoletos, 2",
        "line": "27",
        "destination": "PLAZA CASTILLA",
        "origin": "EMBAJADORES",
        "start_time": "05:35:00",
        "end_time": "00:01:00",
        "max_frequency": 11,
        "min_frequency": 3,
        "bus_latitude": 40.4186,
        "bus_longitude": -3.6929,
        "bus_id": 532,
        "bus_distance": 250,
        "bus_estimate_seconds": 125,
        "attribution": "Data provided by EMT Madrid MobilityLabs",
        "device_class": "duration",
        "friendly_name": "Cibeles Line 27",
        "unit_of_measurement": "min",
    }


async def test_attributes_describe_the_same_bus_as_the_state(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The API does not sort the buses."""
    emt.stops[72].buses = [bus("27", 600, bus=1), bus("27", 120, bus=2)]
    await set_up(hass, add_account(stop_subentry(72, "27")))

    state = hass.states.get(LINE_27)
    assert state.state == "2"
    assert state.attributes["next_bus"] == 10
    assert state.attributes["bus_id"] == 2


async def test_bus_without_position_keeps_its_other_details(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The API sends the coordinates 0, 0 when it does not know them."""
    emt.stops[72].buses = [bus("27", 120, geometry={"coordinates": [0, 0]})]
    await set_up(hass, add_account(stop_subentry(72, "27")))

    attributes = hass.states.get(LINE_27).attributes
    assert attributes["bus_latitude"] is None
    assert attributes["bus_longitude"] is None
    assert attributes["bus_distance"] == 250
    assert attributes["bus_estimate_seconds"] == 120


async def test_far_bus_is_shown_as_45_minutes(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The API only says that the bus is far, so there are no seconds to show."""
    emt.stops[72].buses = [bus("27", BEYOND_HORIZON), bus("27", BEYOND_HORIZON)]
    await set_up(hass, add_account(stop_subentry(72, "27")))

    state = hass.states.get(LINE_27)
    assert state.state == "45"
    assert state.attributes["next_bus"] == 45
    assert state.attributes["bus_estimate_seconds"] is None


async def test_far_second_bus_is_shown_as_45_minutes(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """It is not the same as having no second bus."""
    emt.stops[72].buses = [bus("27", BEYOND_HORIZON), bus("27", 300)]
    await set_up(hass, add_account(stop_subentry(72, "27")))

    state = hass.states.get(LINE_27)
    assert state.state == "5"
    assert state.attributes["next_bus"] == 45


async def test_no_buses_is_unknown_but_available(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """At night there is no service, which is not a failure."""
    emt.stops[72].buses = []
    await set_up(hass, add_account(stop_subentry(72, "27")))

    state = hass.states.get(LINE_27)
    assert state.state == STATE_UNKNOWN
    assert state.attributes["next_bus"] is None
    assert state.attributes["destination"] == "PLAZA CASTILLA"


async def test_no_selected_lines_means_all(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """A stop without selected lines has a sensor for each one."""
    await set_up(hass, add_account(stop_subentry(72)))

    assert hass.states.get(LINE_27).state == "2"
    assert hass.states.get(LINE_5).state == "5"


async def test_line_in_both_directions_has_one_sensor(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Stops like 4514 list a line twice, once in each direction."""
    emt.stops[72].lines = [line("27"), line("27", direction="A")]
    await set_up(hass, add_account(stop_subentry(72)))

    assert line_sensors(hass) == [LINE_27]


async def test_a_stop_makes_one_request_per_minute(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The sensors of a stop share the request: the daily quota is limited."""
    await set_up(hass, add_account(stop_subentry(72)))
    emt.requests.clear()
    emt.stops[72].buses = [bus("27", 60), bus("5", 240)]

    await next_update(hass, freezer)

    assert hass.states.get(LINE_27).state == "1"
    assert hass.states.get(LINE_5).state == "4"
    assert emt.requests == {"transport/busemtmad/stops/72/arrives": 1}


async def test_sensors_are_unavailable_until_the_api_recovers(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An old waiting time is worse than none. The log reports it only once."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    caplog.clear()

    emt.is_down = True
    await next_update(hass, freezer)
    assert hass.states.get(LINE_27).state == STATE_UNAVAILABLE
    await next_update(hass, freezer)
    assert caplog.text.count("Error fetching EMT stop 72 data") == 1

    emt.is_down = False
    await next_update(hass, freezer)
    assert hass.states.get(LINE_27).state == "2"


async def test_expired_token_is_renewed(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The user does not notice it."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    emt.token = "new-token"
    emt.stops[72].buses = [bus("27", 60)]

    await next_update(hass, freezer)
    assert hass.states.get(LINE_27).state == "1"


async def test_password_changed_while_running_asks_for_the_new_one(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The old password is rejected when the token expires."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    emt.token = "new-token"
    emt.passwords[EMAIL] = "changed"

    await next_update(hass, freezer)

    assert hass.states.get(LINE_27).state == STATE_UNAVAILABLE
    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flow["context"]["source"] == SOURCE_REAUTH


async def test_requests_pause_when_the_daily_limit_is_reached(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Insisting every minute would not bring the data back."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    emt.limit_reached = True
    await next_update(hass, freezer)
    emt.requests.clear()

    await next_update(hass, freezer)
    assert hass.states.get(LINE_27).state == STATE_UNAVAILABLE
    assert not emt.requests

    emt.limit_reached = False
    await next_update(hass, freezer, after=timedelta(minutes=15))
    assert hass.states.get(LINE_27).state == "2"


async def test_a_failing_stop_does_not_affect_the_others(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Its sensors appear as soon as the stop answers, without a restart."""
    emt.stops[72].fails = True
    await set_up(hass, add_account(stop_subentry(72), stop_subentry(4490)))
    assert line_sensors(hass) == ["sensor.alcala_line_n5"]

    emt.stops[72].fails = False
    await next_update(hass, freezer)
    assert hass.states.get(LINE_27).state == "2"


async def test_lines_that_do_not_serve_the_stop_are_reported_once(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A wrong line does not prevent the right ones from working."""
    await set_up(hass, add_account(stop_subentry(72, "27", "999")))
    await next_update(hass, freezer)

    assert line_sensors(hass) == [LINE_27]
    assert caplog.text.count("Lines 999 do not serve stop 72 (Cibeles)") == 1


async def test_line_removed_by_emt_becomes_unavailable(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """EMT can change the lines of a stop, which are requested once a day."""
    await set_up(hass, add_account(stop_subentry(72)))
    emt.stops[72].lines = [line("5"), line("14")]
    emt.stops[72].buses = [bus("14", 180)]

    await next_update(hass, freezer, after=timedelta(days=1))

    assert hass.states.get(LINE_27).state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.cibeles_line_14").state == "3"


async def test_deselected_lines_are_removed(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    entity_registry: er.EntityRegistry,
) -> None:
    """Only the sensors of the stop that changes are affected."""
    entry = add_account(stop_subentry(72), stop_subentry(4490))
    await set_up(hass, entry)
    changes = async_capture_events(hass, er.EVENT_ENTITY_REGISTRY_UPDATED)
    stop = next(s for s in entry.subentries.values() if s.unique_id == "72")

    hass.config_entries.async_update_subentry(
        entry, stop, data={"stop": 72, "lines": ["5"]}
    )
    await hass.async_block_till_done()

    assert entity_registry.async_get(LINE_27) is None
    assert hass.states.get(LINE_5).state == "5"
    assert hass.states.get("sensor.alcala_line_n5").state == "1"
    assert [
        change.data["entity_id"]
        for change in changes
        if change.data["action"] == "remove"
    ] == [LINE_27]


async def test_each_stop_is_a_device(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Deleting a stop also deletes its device and its sensors."""

    def device_names() -> set[str]:
        return {
            device.name
            for device in dr.async_entries_for_config_entry(
                device_registry, entry.entry_id
            )
        }

    entry = add_account(stop_subentry(72), stop_subentry(4490))
    await set_up(hass, entry)
    assert device_names() == {"Cibeles", "Alcalá"}
    stop = next(s for s in entry.subentries.values() if s.unique_id == "72")

    hass.config_entries.async_remove_subentry(entry, stop.subentry_id)
    await hass.async_block_till_done()

    assert device_names() == {"Alcalá"}
    assert line_sensors(hass) == ["sensor.alcala_line_n5"]
