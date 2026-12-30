"""Tests for the BiciMAD stations."""

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.emt_madrid.const import BIKES_UPDATE_INTERVAL
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from .conftest import AddAccount, next_update, set_up, station_subentry, stop_subentry
from .fake_emt import FakeEMT, station

BIKES = "sensor.5_fuencarral_bikes"
DOCKS = "sensor.5_fuencarral_free_docks"
REQUEST = "transport/bicimad/stations"
FUENCARRAL = station_subentry(1409, "5 - Fuencarral")
CELENQUE = station_subentry(2, "25A - Plaza de Celenque A")


@pytest.fixture(autouse=True)
def stations(emt: FakeEMT) -> None:
    """Open some stations."""
    emt.stations = [
        station(7, "100", "Sin número en el nombre"),
        station(1409, "5", "5 - Fuencarral"),
        station(2, "25A", "25A - Plaza de Celenque A"),
    ]


async def test_station_sensors(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    entity_registry: er.EntityRegistry,
) -> None:
    """The identifier is the internal one, since the number could change."""
    await set_up(hass, add_account(FUENCARRAL))

    assert hass.states.get(BIKES).state == "12"
    assert hass.states.get(DOCKS).state == "14"
    assert entity_registry.async_get(BIKES).unique_id == "bicimad_1409_bikes"
    assert entity_registry.async_get(DOCKS).unique_id == "bicimad_1409_free_docks"


async def test_stations_share_the_request(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Each request brings all the stations."""
    await set_up(hass, add_account(FUENCARRAL, CELENQUE))
    assert emt.requests[REQUEST] == 1

    emt.stations[1]["dock_bikes"] = 3
    await next_update(hass, freezer, after=BIKES_UPDATE_INTERVAL)
    assert emt.requests[REQUEST] == 2
    assert hass.states.get(BIKES).state == "3"


async def test_without_stations_there_are_no_requests(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The quota is for what the user follows."""
    await set_up(hass, add_account(stop_subentry(72)))
    assert not emt.requests[REQUEST]


@pytest.mark.parametrize("change", ["out_of_service", "removed"])
async def test_station_out_of_service_is_not_an_empty_station(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
    change: str,
) -> None:
    """The API reports 0 bikes and 0 docks for them."""
    await set_up(hass, add_account(FUENCARRAL))
    if change == "removed":
        del emt.stations[1]
    else:
        emt.stations[1] |= {"no_available": 1, "dock_bikes": 0, "free_bases": 0}

    await next_update(hass, freezer, after=BIKES_UPDATE_INTERVAL)
    assert hass.states.get(BIKES).state == STATE_UNAVAILABLE
    assert hass.states.get(DOCKS).state == STATE_UNAVAILABLE


async def test_a_failure_does_not_affect_the_buses(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The sensors exist from the first moment and recover on their own."""
    emt.failing.add("bicimad")
    await set_up(hass, add_account(FUENCARRAL, stop_subentry(72)))
    assert hass.states.get(BIKES).state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.cibeles_line_27").state == "2"

    emt.failing.clear()
    await next_update(hass, freezer, after=BIKES_UPDATE_INTERVAL)
    assert hass.states.get(BIKES).state == "12"


async def test_add_station(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The list is sorted by number and leaves out the configured stations."""
    entry = add_account(CELENQUE)
    await set_up(hass, entry)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "bike_station"), context={"source": SOURCE_USER}
    )
    selector = result["data_schema"].schema["station"]
    assert selector.config["options"] == [
        "5 - Fuencarral",
        "100 - Sin número en el nombre",
    ]
    assert selector.config["custom_value"], "The frontend would hide the search box"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"station": "5 - Fuencarral"}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "5 - Fuencarral"
    assert result["data"] == {"station": 1409}
    assert hass.states.get(BIKES).state == "12"


@pytest.mark.parametrize("text", ["Sol", "7"])
async def test_station_must_be_in_the_list(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, text: str
) -> None:
    """Free text is rejected, even if it is the internal ID of a station."""
    entry = add_account()
    await set_up(hass, entry)
    form = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "bike_station"), context={"source": SOURCE_USER}
    )

    result = await hass.config_entries.subentries.async_configure(
        form["flow_id"], {"station": text}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"station": "station_not_found"}

    result = await hass.config_entries.subentries.async_configure(
        form["flow_id"], {"station": "5 - Fuencarral"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"station": 1409}


async def test_station_cannot_be_added_twice(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Not even in another account, if it was added with this form already open."""
    entry = add_account()
    await set_up(hass, entry)
    form = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "bike_station"), context={"source": SOURCE_USER}
    )
    add_account(FUENCARRAL, email="other@example.com")

    result = await hass.config_entries.subentries.async_configure(
        form["flow_id"], {"station": "5 - Fuencarral"}
    )
    assert result["reason"] == "already_configured"


async def test_add_station_explains_why_it_is_not_possible(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Without connection there is no list to choose from."""
    entry = add_account()
    await set_up(hass, entry)
    emt.is_down = True

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "bike_station"), context={"source": SOURCE_USER}
    )
    assert result["reason"] == "cannot_connect"
