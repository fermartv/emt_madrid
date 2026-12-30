"""Tests for the service alerts of the stops."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.emt_madrid.const import INCIDENTS_UPDATE_INTERVAL
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant

from .conftest import AddAccount, next_update, set_up, station_subentry, stop_subentry
from .fake_emt import FakeEMT, incident

MADRID = ZoneInfo("Europe/Madrid")
ALERTS = "sensor.cibeles_service_alerts"
REQUEST = "transport/busemtmad/lines/incidents/all"


@pytest.fixture(autouse=True)
def alerts(emt: FakeEMT, freezer: FrozenDateTimeFactory) -> None:
    """Publish alerts for a known date."""
    freezer.move_to(datetime(2026, 12, 30, 12, tzinfo=MADRID))
    emt.incidents = [
        incident("27", "150", start="30/12/2026 7:30:00", end="30/12/2026 12:45:00"),
        incident("5", start="01/12/2026 7:30:00", end="31/01/2027 22:00:00"),
        incident("27", start="31/12/2026 7:30:00", end="31/12/2026 22:00:00"),
        incident("027", start="01/12/2026 7:30:00", end="31/01/2027 22:00:00"),
    ]


async def test_active_alerts_of_the_followed_lines(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Neither the upcoming ones nor the ones of other lines count."""
    await set_up(hass, add_account(stop_subentry(72, "27")))

    state = hass.states.get(ALERTS)
    assert state.state == "1"
    assert state.attributes["incidents"] == [
        {
            "title": "Parada trasladada",
            "lines": ["27", "150"],
            "cause": "Obras",
            "effect": "Parada trasladada",
            "start": datetime(2026, 12, 30, 7, 30, tzinfo=MADRID),
            "end": datetime(2026, 12, 30, 12, 45, tzinfo=MADRID),
            "url": "http://feeds.emtmadrid.es/aviso.pdf",
        }
    ]


async def test_without_selected_lines_all_the_stop_counts(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """It follows the same lines as the rest of the sensors."""
    await set_up(hass, add_account(stop_subentry(72)))
    assert hass.states.get(ALERTS).state == "2"


async def test_no_alerts_is_zero(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Automations can compare it with a number."""
    emt.incidents = []
    await set_up(hass, add_account(stop_subentry(72)))

    state = hass.states.get(ALERTS)
    assert state.state == "0"
    assert state.attributes["incidents"] == []


async def test_finished_alerts_stop_counting(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """EMT keeps publishing them for weeks."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    assert hass.states.get(ALERTS).state == "1"

    await next_update(hass, freezer, after=timedelta(hours=1))
    assert hass.states.get(ALERTS).state == "0"


async def test_stops_share_the_request(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Each request brings the alerts of the whole network."""
    await set_up(hass, add_account(stop_subentry(72), stop_subentry(4490)))
    assert emt.requests[REQUEST] == 1

    await next_update(hass, freezer)
    assert emt.requests[REQUEST] == 1
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert emt.requests[REQUEST] == 2


async def test_a_failure_does_not_affect_the_arrivals(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The alerts are a complement."""
    emt.failing.add("incidents")
    await set_up(hass, add_account(stop_subentry(72, "27")))
    assert hass.states.get(ALERTS).state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.cibeles_line_27").state == "2"

    emt.failing.clear()
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert hass.states.get(ALERTS).state == "1"


async def test_no_stops_no_requests(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """An account can be only for BiciMAD."""
    await set_up(hass, add_account(station_subentry(1409, "5 - Fuencarral")))
    assert not emt.requests[REQUEST]


async def test_each_line_has_its_own_alerts(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """An alert of line 5 says nothing about line 27."""
    await set_up(hass, add_account(stop_subentry(72)))

    alerts = {
        line: [
            alert["lines"]
            for alert in hass.states.get(f"sensor.cibeles_line_{line}").attributes[
                "incidents"
            ]
        ]
        for line in ("27", "5")
    }
    assert alerts == {"27": [["27", "150"]], "5": [["5"]]}


async def test_unknown_alerts_are_not_an_empty_list(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The arrivals keep working, and the alerts come back within a minute."""
    emt.failing.add("incidents")
    await set_up(hass, add_account(stop_subentry(72, "27")))
    state = hass.states.get("sensor.cibeles_line_27")
    assert state.state == "2"
    assert state.attributes["incidents"] is None

    emt.failing.clear()
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    await next_update(hass, freezer)
    assert len(hass.states.get("sensor.cibeles_line_27").attributes["incidents"]) == 1
