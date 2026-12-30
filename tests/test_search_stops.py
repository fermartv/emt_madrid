"""Tests for adding a stop without knowing its number."""

from typing import Any

from aiohttp.test_utils import TestClient
import pytest
from pytest_homeassistant_custom_component.common import MockUser
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.setup import async_setup_component

from .conftest import AddAccount, set_up, stop_subentry
from .fake_emt import FakeEMT, line

SOL = {"latitude": 40.41678, "longitude": -3.70379}
FLOW_URL = "/api/config/config_entries/subentries/flow"


def around_sol(radius: int) -> str:
    """Return the request that searches around Sol, with the longitude first."""
    return f"transport/busemtmad/stops/arroundxy/-3.703790/40.416780/{radius}"


def stop_options(result: dict[str, Any]) -> list[dict[str, str]]:
    """Return the stops offered by the form."""
    return result["data_schema"].schema["stop"].config["options"]


def suggested(result: dict[str, Any], name: str) -> Any:
    """Return the value that a field shows when the form is opened."""
    return next(
        field.description["suggested_value"]
        for field in result["data_schema"].schema
        if field == name
    )


async def answer(
    hass: HomeAssistant, result: dict[str, Any], user_input: dict[str, Any]
) -> dict[str, Any]:
    """Send an answer to the flow that returned the result."""
    return await hass.config_entries.subentries.async_configure(
        result["flow_id"], user_input
    )


async def open_search(hass: HomeAssistant, entry_id: str, method: str) -> dict:
    """Press "Add stop" and choose how to search."""
    result = await hass.config_entries.subentries.async_init(
        (entry_id, "stop"), context={"source": SOURCE_USER}
    )
    return await answer(hass, result, {"next_step_id": method})


@pytest.fixture
def nearby(emt: FakeEMT) -> FakeEMT:
    """Return an EMT API where the searches find its two stops."""
    emt.distances = {4490: 280, 72: 120}
    return emt


async def test_search_on_the_map(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """The stop is chosen from a list sorted by distance, and then its lines."""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map")
    assert suggested(result, "location") == {
        "latitude": hass.config.latitude,
        "longitude": hass.config.longitude,
    }
    assert suggested(result, "radius") == 300

    result = await answer(hass, result, {"location": SOL, "radius": 500})
    assert nearby.requests[around_sol(500)] == 1
    assert result["step_id"] == "nearby"
    assert stop_options(result) == [
        {
            "value": "72",
            "label": "Cibeles (72) · 120 m · 27 → PLAZA CASTILLA, 5 → CHAMARTIN"
            " · Pº de Recoletos, 2",
        },
        {
            "value": "4490",
            "label": "Alcalá (4490) · 280 m · N5 → PLAZA CASTILLA · Pº de Recoletos, 2",
        },
    ]

    result = await answer(hass, result, {"stop": "72"})
    assert result["step_id"] == "lines"
    result = await answer(hass, result, {"lines": ["27"]})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Cibeles (72)"
    assert result["data"]["stop"] == 72


async def test_label_of_a_stop_with_many_lines_and_no_address(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """The text stays readable and does not show missing data."""
    nearby.distances = {72: 120}
    nearby.stops[72].lines = [line(str(number), "A", "B") for number in range(1, 8)]
    nearby.stops[72].address = ""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map")

    result = await answer(hass, result, {"location": SOL, "radius": 300})
    assert [option["label"] for option in stop_options(result)] == [
        "Cibeles (72) · 120 m · 1 → B, 2 → B, 3 → B, 4 → B, 5 → B (+2)"
    ]


async def test_search_near_a_zone(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """The search uses the position of the chosen zone."""
    hass.states.async_set("zone.work", "0", SOL)
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "zone")
    assert suggested(result, "zone") == "zone.home"

    result = await answer(hass, result, {"zone": "zone.work", "radius": 300})
    assert nearby.requests[around_sol(300)] == 1
    assert result["step_id"] == "nearby"


async def test_zone_without_location(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """A zone can be deleted while the form is open."""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "zone")

    result = await answer(hass, result, {"zone": "zone.deleted", "radius": 300})
    assert result["step_id"] == "zone"
    assert result["errors"] == {"base": "zone_not_found"}


async def test_configured_stops_are_not_offered(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """Not even the ones of another account."""
    add_account(stop_subentry(72), email="other@example.com")
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map")

    result = await answer(hass, result, {"location": SOL, "radius": 300})
    assert [option["value"] for option in stop_options(result)] == ["4490"]


async def test_no_stops_nearby(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """The search can be changed, starting from the previous one."""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map")

    result = await answer(hass, result, {"location": SOL, "radius": 100})
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "no_stops_nearby"
    assert result["description_placeholders"] == {"radius": "100"}

    result = await answer(hass, result, {"next_step_id": "map"})
    assert suggested(result, "location") == SOL
    assert suggested(result, "radius") == 100
    result = await answer(hass, result, {"location": SOL, "radius": 150})
    assert [option["value"] for option in stop_options(result)] == ["72"]


async def test_every_stop_nearby_is_configured(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """An empty list could not be answered."""
    entry = add_account(stop_subentry(72), stop_subentry(4490))
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map")

    result = await answer(hass, result, {"location": SOL, "radius": 300})
    assert result["step_id"] == "no_stops_nearby"


async def test_search_can_be_retried(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """A failure of EMT is not presented as an area without stops."""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map")
    search = {"location": SOL, "radius": 300}

    nearby.is_down = True
    result = await answer(hass, result, search)
    assert result["step_id"] == "map"
    assert result["errors"] == {"base": "cannot_connect"}

    nearby.is_down = False
    result = await answer(hass, result, search)
    assert result["step_id"] == "nearby"

    nearby.stops[72].fails = True
    result = await answer(hass, result, {"stop": "72"})
    assert result["step_id"] == "nearby"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_radius_is_limited(
    hass: HomeAssistant, nearby: FakeEMT, add_account: AddAccount
) -> None:
    """5 km around the center are almost 2,000 stops."""
    entry = add_account()
    await set_up(hass, entry)
    result = await open_search(hass, entry.entry_id, "map")

    with pytest.raises(InvalidData):
        await answer(hass, result, {"location": SOL, "radius": 5000})


@pytest.fixture
async def browser(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> TestClient:
    """Return a browser with the session of the administrator."""
    assert await async_setup_component(hass, "config", {})
    return await hass_client()


async def choose_my_location(browser: TestClient, entry_id: str) -> dict[str, Any]:
    """Press "Add stop" and choose to search near the user."""
    response = await browser.post(FLOW_URL, json={"handler": [entry_id, "stop"]})
    flow = await response.json()
    response = await browser.post(
        f"{FLOW_URL}/{flow['flow_id']}", json={"next_step_id": "my_location"}
    )
    return await response.json()


async def test_search_near_the_user_who_opened_the_form(
    hass: HomeAssistant,
    nearby: FakeEMT,
    add_account: AddAccount,
    hass_admin_user: MockUser,
    browser: TestClient,
) -> None:
    """The other people of the house do not count."""
    hass.states.async_set(
        "person.another", "home", {"user_id": "x", "latitude": 1, "longitude": 1}
    )
    hass.states.async_set(
        "person.me", "not_home", {"user_id": hass_admin_user.id, **SOL}
    )
    entry = add_account()
    await set_up(hass, entry)

    result = await choose_my_location(browser, entry.entry_id)
    assert result["step_id"] == "my_location"
    response = await browser.post(
        f"{FLOW_URL}/{result['flow_id']}", json={"radius": 300}
    )
    result = await response.json()

    assert result["step_id"] == "nearby"
    assert nearby.requests[around_sol(300)] == 1


@pytest.mark.parametrize("has_person", [True, False])
async def test_user_without_location(
    hass: HomeAssistant,
    nearby: FakeEMT,
    add_account: AddAccount,
    hass_admin_user: MockUser,
    browser: TestClient,
    has_person: bool,
) -> None:
    """The form explains it and offers the other ways to search."""
    if has_person:
        hass.states.async_set("person.me", "unknown", {"user_id": hass_admin_user.id})
    entry = add_account()
    await set_up(hass, entry)

    result = await choose_my_location(browser, entry.entry_id)

    assert result["type"] == "menu"
    assert result["step_id"] == "no_location"
    assert result["menu_options"] == ["number", "map", "zone"]
