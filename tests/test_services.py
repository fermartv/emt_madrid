"""Tests for the action that asks for the arrivals of any stop."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.emt_madrid.const import DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component

from .conftest import AddAccount, set_up
from .fake_emt import BEYOND_HORIZON, PASSWORD, FakeEMT, bus, incident


async def get_arrivals(hass: HomeAssistant, **data: Any) -> dict[str, Any]:
    """Call the action."""
    return await hass.services.async_call(
        DOMAIN, "get_arrivals", data, blocking=True, return_response=True
    )


async def get_incidents(hass: HomeAssistant, **data: Any) -> list[dict[str, Any]]:
    """Call the action."""
    response = await hass.services.async_call(
        DOMAIN, "get_incidents", data, blocking=True, return_response=True
    )
    return response["incidents"]


async def test_buses_are_sorted_by_arrival(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The stop does not need to be configured."""
    emt.stops[72].buses = [
        bus("27", BEYOND_HORIZON, DistanceBus=9000),
        bus("5", 300, destination="CHAMARTIN"),
        bus("27", 125),
    ]
    await set_up(hass, add_account())

    assert await get_arrivals(hass, stop_id=72) == {
        "stop_id": 72,
        "stop_name": "Cibeles",
        "arrivals": [
            {
                "line": "27",
                "destination": "PLAZA CASTILLA",
                "minutes": 2,
                "distance": 250,
            },
            {
                "line": "5",
                "destination": "CHAMARTIN",
                "minutes": 5,
                "distance": 250,
            },
            {
                "line": "27",
                "destination": "PLAZA CASTILLA",
                "minutes": None,
                "distance": 9000,
            },
        ],
    }
    assert not hass.states.async_entity_ids("sensor")


async def test_only_some_lines(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The lines can be limited."""
    await set_up(hass, add_account())
    response = await get_arrivals(hass, stop_id=72, lines="5")
    assert [arrival["line"] for arrival in response["arrivals"]] == ["5"]


async def test_no_buses(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """No buses is a valid answer, not an error."""
    emt.stops[72].buses = []
    await set_up(hass, add_account())
    assert (await get_arrivals(hass, stop_id=72))["arrivals"] == []


@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"stop_id": 1}, "stop_not_found"),
        ({"stop_id": 72, "lines": ["999"]}, "lines_not_found"),
        ({"stop_id": 72, "config_entry_id": "missing"}, "account_not_loaded"),
    ],
)
async def test_wrong_data(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    data: dict[str, Any],
    error: str,
) -> None:
    """The error tells the user what to correct."""
    await set_up(hass, add_account())
    with pytest.raises(ServiceValidationError) as raised:
        await get_arrivals(hass, **data)
    assert raised.value.translation_key == error


@pytest.mark.parametrize("problem", ["is_down", "limit_reached", "is_broken"])
async def test_api_failure(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, problem: str
) -> None:
    """Automations can tell a failure from a stop without buses."""
    await set_up(hass, add_account())
    setattr(emt, problem, True)
    with pytest.raises(HomeAssistantError) as raised:
        await get_arrivals(hass, stop_id=72)
    assert raised.value.translation_key == "cannot_connect"


async def test_without_accounts(hass: HomeAssistant) -> None:
    """The action exists even if the account is not available."""
    assert await async_setup_component(hass, DOMAIN, {})
    with pytest.raises(ServiceValidationError) as raised:
        await get_arrivals(hass, stop_id=72)
    assert raised.value.translation_key == "account_not_loaded"


async def test_the_account_is_only_needed_if_there_are_several(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The quota belongs to the account, so the user has to choose it."""
    emt.passwords["other@example.com"] = PASSWORD
    add_account(email="other@example.com")
    entry = add_account()
    await set_up(hass, entry)

    with pytest.raises(ServiceValidationError) as raised:
        await get_arrivals(hass, stop_id=72)
    assert raised.value.translation_key == "several_accounts"
    response = await get_arrivals(hass, stop_id=72, config_entry_id=entry.entry_id)
    assert response["stop_name"] == "Cibeles"


@pytest.fixture
def alerts(emt: FakeEMT, freezer: FrozenDateTimeFactory) -> None:
    """Publish an alert of each status."""
    freezer.move_to(datetime(2026, 12, 30, 12, tzinfo=ZoneInfo("Europe/Madrid")))
    emt.incidents = [
        incident("27", start="30/12/2026 7:30:00", end="30/12/2026 22:00:00"),
        incident("5", start="31/12/2026 7:30:00", end="31/12/2026 22:00:00"),
        incident("27", start="01/12/2026 7:30:00", end="02/12/2026 22:00:00"),
        incident("5", start="20/12/2026 7:30:00", end="10/12/2026 22:00:00"),
    ]


async def test_incident_details(
    hass: HomeAssistant, alerts: None, add_account: AddAccount
) -> None:
    """The complete text is only here. No stop is needed."""
    await set_up(hass, add_account())
    assert await get_incidents(hass) == [
        {
            "incident_id": "('27',)-30/12/2026 7:30:00",
            "title": "Parada trasladada",
            "lines": ["27"],
            "cause": "Obras",
            "effect": "Parada trasladada",
            "start": "2026-12-30T07:30:00+01:00",
            "end": "2026-12-30T22:00:00+01:00",
            "url": "http://feeds.emtmadrid.es/aviso.pdf",
            "status": "active",
            "description": "Texto largo",
        }
    ]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"status": "upcoming"}, ["upcoming"]),
        ({"status": "finished"}, ["finished"]),
        ({"status": "unknown"}, ["unknown"]),
        ({"status": "all"}, ["active", "upcoming", "finished", "unknown"]),
        ({"status": "all", "lines": "27"}, ["active", "finished"]),
        ({"lines": ["5"]}, []),
    ],
)
async def test_incident_filters(
    hass: HomeAssistant,
    alerts: None,
    add_account: AddAccount,
    data: dict[str, Any],
    expected: list[str],
) -> None:
    """The alerts can be limited by line and status."""
    await set_up(hass, add_account())
    assert [i["status"] for i in await get_incidents(hass, **data)] == expected


async def test_incidents_api_failure(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Automations can tell a failure from a network without alerts."""
    await set_up(hass, add_account())
    emt.failing.add("incidents")
    with pytest.raises(HomeAssistantError) as raised:
        await get_incidents(hass)
    assert raised.value.translation_key == "cannot_connect"
