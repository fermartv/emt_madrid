"""Tests for the BiciMAD stations on the map."""

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.emt_madrid.const import BIKES_UPDATE_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .conftest import (
    AddAccount,
    answer,
    next_update,
    set_up,
    station_subentry,
    suggested,
)
from .fake_emt import FakeEMT, station

LOCATION = "sensor.5_fuencarral"
BIKES = "sensor.5_fuencarral_bikes"
DOCKS = "sensor.5_fuencarral_free_docks"
REQUEST = "transport/bicimad/stations"
ON_THE_MAP = station_subentry(1409, "5 - Fuencarral", show_on_map=True)


@pytest.fixture(autouse=True)
def stations(emt: FakeEMT) -> None:
    """Open a station."""
    emt.stations = [station(1409, "5", "5 - Fuencarral")]


async def test_station_is_in_its_position(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """It belongs to the device of the station and makes no more requests."""
    await set_up(hass, add_account(ON_THE_MAP))

    state = hass.states.get(LOCATION)
    assert state.state == "Calle Fuencarral nº 106"
    assert state.attributes == {
        "station_number": "5",
        "latitude": 40.4285,
        "longitude": -3.7020,
        "attribution": "Data provided by EMT Madrid MobilityLabs",
        "friendly_name": "5 - Fuencarral",
    }
    assert er.async_get(hass).async_get(LOCATION).unique_id == "bicimad_1409_location"
    assert len(dr.async_get(hass).devices) == 1
    assert emt.requests[REQUEST] == 1


@pytest.mark.parametrize("option", [{}, {"show_on_map": False}])
async def test_station_is_not_on_the_map_by_default(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, option: dict[str, bool]
) -> None:
    """The stations configured before the option existed do not change."""
    await set_up(hass, add_account(station_subentry(1409, "5 - Fuencarral", **option)))

    assert set(hass.states.async_entity_ids("sensor")) == {BIKES, DOCKS}


@pytest.mark.parametrize("geometry", [None, {"coordinates": [0, 0]}])
async def test_station_without_position_works(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    caplog: pytest.LogCaptureFixture,
    geometry: dict | None,
) -> None:
    """The other sensors do not need it."""
    emt.stations[0]["geometry"] = geometry
    await set_up(hass, add_account(ON_THE_MAP))

    assert hass.states.get(LOCATION) is None
    assert hass.states.get(BIKES).state == "12"
    assert "Traceback" not in caplog.text


async def test_station_appears_when_emt_answers(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The position is unknown if BiciMAD is not answering at startup."""
    emt.failing.add("bicimad")
    await set_up(hass, add_account(ON_THE_MAP))
    assert hass.states.get(LOCATION) is None

    emt.failing.clear()
    await next_update(hass, freezer, after=BIKES_UPDATE_INTERVAL)
    assert hass.states.get(LOCATION).attributes["latitude"] == 40.4285


@pytest.mark.parametrize("problem", ["no_answer", "out_of_service"])
async def test_station_stays_on_the_map(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
    problem: str,
) -> None:
    """The number of bikes expires, but the position does not."""
    await set_up(hass, add_account(ON_THE_MAP))
    if problem == "no_answer":
        emt.is_down = True
    else:
        emt.stations[0]["no_available"] = 1
    await next_update(hass, freezer, after=BIKES_UPDATE_INTERVAL)

    assert hass.states.get(BIKES).state == "unavailable"
    assert hass.states.get(LOCATION).attributes["latitude"] == 40.4285


async def test_change_the_map_of_an_existing_station(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The form remembers the option, and the other sensors do not change."""
    entry = add_account(station_subentry(1409, "5 - Fuencarral"))
    await set_up(hass, entry)
    (subentry_id,) = entry.subentries
    registry = er.async_get(hass)

    for show_on_map in (True, False):
        result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
        assert suggested(result, "show_on_map") is not show_on_map
        result = await answer(hass, result, {"show_on_map": show_on_map})
        await hass.async_block_till_done()

        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == "reconfigure_successful"
        assert (hass.states.get(LOCATION) is not None) is show_on_map
        assert (registry.async_get(LOCATION) is not None) is show_on_map
        assert hass.states.get(BIKES).state == "12"
        assert hass.states.get(DOCKS).state == "14"
