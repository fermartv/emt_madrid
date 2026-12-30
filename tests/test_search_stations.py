"""Tests for adding a BiciMAD station without knowing its number."""

from typing import Any

import pytest

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import (
    AddAccount,
    answer,
    open_search,
    set_up,
    station_subentry,
    suggested,
)
from .fake_emt import FakeEMT, station

SOL = {"latitude": 40.41678, "longitude": -3.70379}
REQUEST = "transport/bicimad/stations"


def position(north: float = 0, east: float = 0) -> dict[str, Any]:
    """Return a point near Sol, moved some degrees, with the longitude first."""
    return {
        "type": "Point",
        "coordinates": [SOL["longitude"] + east, SOL["latitude"] + north],
    }


def options(result: dict[str, Any]) -> list[dict[str, str]]:
    """Return the stations offered by the form."""
    return result["data_schema"].schema["station"].config["options"]


@pytest.fixture(autouse=True)
def stations(emt: FakeEMT) -> None:
    """Open two stations near Sol, one far away and one without position."""
    emt.stations = [
        station(10, "1", "1 - Lejana", geometry=position(north=0.1)),
        station(20, "2", "2 - Segunda", geometry=position(north=0.002)),
        station(30, "3A", "Primera", geometry=position(east=0.001), address=""),
        station(40, "4", "4 - Sin posición", geometry=None),
    ]


async def test_choose_how_to_search(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The stations are not requested until they are needed."""
    entry = add_account()
    await set_up(hass, entry)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "bike_station"), context={"source": SOURCE_USER}
    )

    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["number", "map", "my_location", "zone"]
    assert not emt.requests[REQUEST]


async def test_search_on_the_map(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The station is chosen from a list sorted by distance."""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map", "bike_station")
    assert suggested(result, "radius") == 300

    result = await answer(hass, result, {"location": SOL, "radius": 300})
    assert result["step_id"] == "nearby"
    assert options(result) == [
        {"value": "30", "label": "3A - Primera · 85 m"},
        {"value": "20", "label": "2 - Segunda · 222 m · Calle Fuencarral nº 106"},
    ]

    result = await answer(hass, result, {"station": "30"})
    assert result["step_id"] == "options"
    result = await answer(hass, result, {"show_on_map": True})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "3A - Primera"
    assert result["data"] == {"station": 30, "show_on_map": True}
    assert result["unique_id"] == "bicimad_30"
    assert emt.requests[REQUEST] == 1
    await hass.async_block_till_done()


async def test_search_near_a_zone(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The search uses the position of the chosen zone."""
    hass.states.async_set("zone.work", "0", SOL)
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "zone", "bike_station")

    result = await answer(hass, result, {"zone": "zone.work", "radius": 100})
    assert [option["value"] for option in options(result)] == ["30"]


async def test_configured_stations_are_not_offered(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Not even the ones of another account."""
    add_account(station_subentry(30, "3A - Primera"), email="other@example.com")
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map", "bike_station")

    result = await answer(hass, result, {"location": SOL, "radius": 300})
    assert [option["value"] for option in options(result)] == ["20"]


@pytest.mark.parametrize("step", ["nearby", "options"])
async def test_station_added_while_the_form_was_open(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, step: str
) -> None:
    """The same station cannot be added twice."""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map", "bike_station")
    result = await answer(hass, result, {"location": SOL, "radius": 300})
    if step == "options":
        result = await answer(hass, result, {"station": "30"})
    assert result["step_id"] == step
    add_account(station_subentry(30, "3A - Primera"), email="other@example.com")

    user_input = {"nearby": {"station": "30"}, "options": {"show_on_map": False}}
    result = await answer(hass, result, user_input[step])
    assert result["reason"] == "already_configured"


async def test_no_stations_nearby(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The search can be changed without requesting the stations again."""
    far_away = {"latitude": 41.0, "longitude": -3.0}
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map", "bike_station")

    result = await answer(hass, result, {"location": far_away, "radius": 1000})
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "nothing_nearby"
    assert result["description_placeholders"] == {"radius": "1000"}

    result = await answer(hass, result, {"next_step_id": "map"})
    assert suggested(result, "location") == far_away
    assert suggested(result, "radius") == 1000
    result = await answer(hass, result, {"location": SOL, "radius": 1000})
    assert result["step_id"] == "nearby"
    assert emt.requests[REQUEST] == 1


async def test_search_can_be_retried(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """A failure of EMT is not presented as an area without stations."""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map", "bike_station")
    search = {"location": SOL, "radius": 300}

    emt.is_down = True
    result = await answer(hass, result, search)
    assert result["step_id"] == "map"
    assert result["errors"] == {"base": "cannot_connect"}

    emt.is_down = False
    result = await answer(hass, result, search)
    assert result["step_id"] == "nearby"
