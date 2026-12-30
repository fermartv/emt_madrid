"""Tests for the stops on the map."""

from freezegun.api import FrozenDateTimeFactory
import pytest

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .conftest import AddAccount, line_sensors, next_update, set_up, stop_subentry
from .fake_emt import FakeEMT

LOCATION = "sensor.cibeles"
LINE_27 = "sensor.cibeles_line_27"
ALERTS = "sensor.cibeles_service_alerts"


async def test_stop_is_in_its_position(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The map shows any entity that has a latitude and a longitude."""
    await set_up(hass, add_account(stop_subentry(72, "27", show_on_map=True)))

    state = hass.states.get(LOCATION)
    assert state.state == "Pº de Recoletos, 2"
    assert state.attributes == {
        "stop_id": 72,
        "latitude": 40.4203,
        "longitude": -3.6921,
        "attribution": "Data provided by EMT Madrid MobilityLabs",
        "friendly_name": "Cibeles",
    }


async def test_location_belongs_to_the_device_of_the_stop(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The stop is still a single device."""
    await set_up(hass, add_account(stop_subentry(72, "27", show_on_map=True)))

    registry = er.async_get(hass)
    assert (
        registry.async_get(LOCATION).device_id == registry.async_get(LINE_27).device_id
    )
    assert len(dr.async_get(hass).devices) == 1


@pytest.mark.parametrize("option", [{}, {"show_on_map": False}])
async def test_stop_is_not_on_the_map_by_default(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, option: dict[str, bool]
) -> None:
    """The stops configured before the option existed do not change."""
    await set_up(hass, add_account(stop_subentry(72, "27", **option)))

    assert set(hass.states.async_entity_ids("sensor")) == {LINE_27, ALERTS}


async def test_stop_without_position_works(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The API sends the coordinates 0, 0 when it does not know them."""
    emt.stops[72].position = [0, 0]
    await set_up(hass, add_account(stop_subentry(72, "27", show_on_map=True)))
    await next_update(hass, freezer)

    assert hass.states.get(LOCATION) is None
    assert hass.states.get(LINE_27).state == "2"
    assert "Traceback" not in caplog.text


async def test_stop_appears_when_emt_answers(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The position is unknown if EMT is not answering at startup."""
    emt.stops[72].fails = True
    await set_up(hass, add_account(stop_subentry(72, "27", show_on_map=True)))
    assert hass.states.get(LOCATION) is None

    emt.stops[72].fails = False
    await next_update(hass, freezer)
    assert hass.states.get(LOCATION).attributes["latitude"] == 40.4203


async def test_stop_stays_on_the_map_if_emt_does_not_answer(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The times expire, but the position does not."""
    await set_up(hass, add_account(stop_subentry(72, "27", show_on_map=True)))
    emt.is_down = True
    await next_update(hass, freezer)

    assert hass.states.get(LINE_27).state == "unavailable"
    assert hass.states.get(LOCATION).attributes["latitude"] == 40.4203


async def test_choose_the_map_when_adding_a_stop(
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
        flow_id, {"lines": ["27"], "show_on_map": True}
    )
    await hass.async_block_till_done()

    assert result["data"] == {
        "stop": 72,
        "lines": ["27"],
        "show_on_map": True,
        "show_buses_on_map": False,
    }
    assert hass.states.get(LOCATION) is not None


@pytest.mark.parametrize("lines", [[], ["27"]])
async def test_change_the_map_of_an_existing_stop(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, lines: list[str]
) -> None:
    """Turning the option on and off does not affect the other sensors."""
    entry = add_account(stop_subentry(72, *lines))
    await set_up(hass, entry)
    (subentry_id,) = entry.subentries
    sensors = line_sensors(hass)
    registry = er.async_get(hass)

    for show_on_map in (True, False):
        result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
        await hass.config_entries.subentries.async_configure(
            result["flow_id"], {"lines": lines, "show_on_map": show_on_map}
        )
        await hass.async_block_till_done()

        assert (hass.states.get(LOCATION) is not None) is show_on_map
        assert (registry.async_get(LOCATION) is not None) is show_on_map
        assert line_sensors(hass) == sensors
        assert hass.states.get(ALERTS) is not None


async def test_form_remembers_that_the_stop_is_on_the_map(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Changing only the lines must not remove the stop from the map."""
    entry = add_account(stop_subentry(72, "27", show_on_map=True))
    await set_up(hass, entry)
    (subentry_id,) = entry.subentries

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)

    suggested = {
        str(field): field.description["suggested_value"]
        for field in result["data_schema"].schema
    }
    assert suggested == {
        "lines": ["27"],
        "show_on_map": True,
        "show_buses_on_map": False,
    }
