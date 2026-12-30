"""Tests for the event of the new service alerts."""

from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
    async_mock_service,
)

from custom_components.emt_madrid.const import INCIDENTS_UPDATE_INTERVAL
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    EVENT_STATE_CHANGED,
    STATE_UNKNOWN,
)
from homeassistant.core import CoreState, Event, HomeAssistant
from homeassistant.setup import async_setup_component

from .conftest import AddAccount, next_update, set_up, station_subentry, stop_subentry
from .fake_emt import FakeEMT, incident

EVENT = "event.cibeles_new_service_alert"


@pytest.fixture(autouse=True)
def alerts(emt: FakeEMT, freezer: FrozenDateTimeFactory):
    """Publish an alert for a known date and do not wait between events."""
    freezer.move_to(datetime(2026, 12, 30, 12, tzinfo=ZoneInfo("Europe/Madrid")))
    emt.incidents = [alert("old", "27")]
    with patch("custom_components.emt_madrid.event.SECONDS_BETWEEN_EVENTS", 0):
        yield


def alert(guid: str, *lines: str) -> dict[str, Any]:
    """Return an active alert."""
    return incident(
        *lines, start="01/12/2026 7:30:00", end="31/03/2027 22:00:00", guid=guid
    )


def announced(changes: list[Event]) -> list[str]:
    """Return the alerts announced by the entity, in order."""
    return [
        state.attributes["incident_id"]
        for change in changes
        if change.data["entity_id"] == EVENT
        and (state := change.data["new_state"])
        and state.attributes.get("incident_id")
    ]


async def settle(hass: HomeAssistant) -> None:
    """Wait for the events, which are sent in the background."""
    await hass.async_block_till_done(wait_background_tasks=True)


async def reload(hass: HomeAssistant, entry_id: str) -> None:
    """Set up the account again, as a restart does."""
    await hass.config_entries.async_reload(entry_id)
    await settle(hass)


async def test_the_first_alerts_are_not_new(
    hass: HomeAssistant, add_account: AddAccount
) -> None:
    """Installing the integration must not send a notification for each one."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    await settle(hass)
    assert hass.states.get(EVENT).state == STATE_UNKNOWN


async def test_new_alert(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """It is announced even if another one ends and the number does not change."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    emt.incidents = [alert("new", "27", "150")]
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)

    assert hass.states.get("sensor.cibeles_service_alerts").state == "1"
    attributes = hass.states.get(EVENT).attributes
    assert attributes["event_type"] == "new_incident"
    assert attributes["title"] == "Parada trasladada"
    assert attributes["lines"] == ["27", "150"]
    assert attributes["end"] == "2027-03-31T22:00:00+02:00"

    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert announced(changes) == ["new"]


async def test_one_event_for_each_alert_of_the_followed_lines(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Several alerts can be published at the same time."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    emt.incidents += [alert("a", "27"), alert("other line", "5"), alert("b", "27")]
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert announced(changes) == ["a", "b"]


async def test_upcoming_alert_is_announced_when_it_starts(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The event and the sensor talk about the same alerts."""
    emt.incidents = [
        incident("27", start="30/12/2026 13:00:00", end="30/12/2026 20:00:00")
    ]
    await set_up(hass, add_account(stop_subentry(72, "27")))
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert hass.states.get(EVENT).state == STATE_UNKNOWN

    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert hass.states.get(EVENT).state != STATE_UNKNOWN


async def test_a_failure_is_not_an_event(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Neither the failure nor the recovery repeat the last alert."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    emt.incidents.append(alert("new", "27"))
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    state = hass.states.get(EVENT)

    emt.failing.add("incidents")
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert hass.states.get(EVENT) == state
    emt.failing.clear()
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert hass.states.get(EVENT) == state


async def test_alerts_that_come_back_are_not_new(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """An empty answer must not cause a notification for each alert later."""
    await set_up(hass, add_account(stop_subentry(72, "27")))
    published, emt.incidents = emt.incidents, []
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    emt.incidents = published
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    assert hass.states.get(EVENT).state == STATE_UNKNOWN


async def test_old_alerts_are_forgotten(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The file does not grow forever."""
    entry = add_account(stop_subentry(72, "27"))
    await set_up(hass, entry)
    known = hass_storage[f"emt_madrid.{entry.entry_id}.incidents"]
    assert list(known["data"]) == ["old"]

    emt.incidents = [alert("new", "27")]
    await next_update(hass, freezer, after=timedelta(days=31))
    known = hass_storage[f"emt_madrid.{entry.entry_id}.incidents"]
    assert list(known["data"]) == ["new"]


async def test_alerts_published_while_stopped(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Only the unknown ones are announced after a restart."""
    entry = add_account(stop_subentry(72, "27"))
    await set_up(hass, entry)
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)
    await reload(hass, entry.entry_id)
    assert announced(changes) == []

    emt.incidents.append(alert("new", "27"))
    await reload(hass, entry.entry_id)
    assert announced(changes) == ["new"]


async def test_events_wait_until_the_automations_are_ready(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """They do not listen until Home Assistant has started."""
    entry = add_account(stop_subentry(72, "27"))
    await set_up(hass, entry)
    emt.incidents.append(alert("new", "27"))

    hass.set_state(CoreState.not_running)
    await reload(hass, entry.entry_id)
    assert hass.states.get(EVENT).state == STATE_UNKNOWN

    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await settle(hass)
    assert hass.states.get(EVENT).attributes["incident_id"] == "new"


async def test_following_another_line_does_not_announce_its_old_alerts(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """They were already there, although the stop did not show them."""
    emt.incidents = [alert("line 5", "5")]
    entry = add_account(stop_subentry(72, "27"))
    await set_up(hass, entry)

    [subentry] = entry.subentries.values()
    hass.config_entries.async_update_subentry(
        entry, subentry, data={"stop": 72, "lines": ["27", "5"]}
    )
    await settle(hass)
    assert hass.states.get("sensor.cibeles_service_alerts").state == "1"
    assert hass.states.get(EVENT).state == STATE_UNKNOWN


@pytest.mark.parametrize("remaining", [[], [station_subentry(1409, "5 - Fuencarral")]])
async def test_the_file_is_deleted(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    hass_storage: dict[str, Any],
    remaining: list[Any],
) -> None:
    """Without stops, or without the account, it is useless."""
    entry = add_account(stop_subentry(72), *remaining)
    await set_up(hass, entry)
    key = f"emt_madrid.{entry.entry_id}.incidents"
    assert key in hass_storage

    if remaining:
        stop = next(s for s in entry.subentries.values() if s.subentry_type == "stop")
        hass.config_entries.async_remove_subentry(entry, stop.subentry_id)
    else:
        await hass.config_entries.async_remove(entry.entry_id)
    await settle(hass)
    assert key not in hass_storage


async def test_automation_of_the_readme(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    freezer: FrozenDateTimeFactory,
) -> None:
    """It sends one message for each new alert, and none when the account reloads."""
    messages = async_mock_service(hass, "notify", "notify")
    entry = add_account(stop_subentry(72, "27"))
    await set_up(hass, entry)
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "New alert at my stop",
                "mode": "queued",
                "triggers": {
                    "trigger": "state",
                    "entity_id": EVENT,
                    "not_from": "unavailable",
                    "not_to": ["unavailable", "unknown"],
                },
                "actions": {
                    "action": "notify.notify",
                    "data": {
                        "message": "{{ trigger.to_state.attributes.incident_id }}"
                    },
                },
            }
        },
    )
    await settle(hass)

    emt.incidents.append(alert("a", "27"))
    await next_update(hass, freezer, after=INCIDENTS_UPDATE_INTERVAL)
    await reload(hass, entry.entry_id)
    assert [message.data["message"] for message in messages] == ["a"]

    emt.incidents.append(alert("b", "27"))
    freezer.tick(1)
    await reload(hass, entry.entry_id)
    assert [message.data["message"] for message in messages] == ["a", "b"]
