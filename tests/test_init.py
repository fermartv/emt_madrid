"""Tests for the life cycle of an account."""

import asyncio

from pytest_homeassistant.common import MockConfigEntry

from custom_components.emt_madrid.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant

from .conftest import AddAccount, line_sensors, set_up, stop_subentry
from .fake_emt import EMAIL, FakeEMT


async def test_unload(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """An account can be disabled without restarting."""
    entry = add_account(stop_subentry(72))
    await set_up(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_setup_is_retried_without_connection(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The network can take longer to start than Home Assistant."""
    emt.is_down = True
    entry = add_account(stop_subentry(72))
    await set_up(hass, entry)

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_rejected_password_at_startup_asks_for_a_new_one(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Home Assistant shows a notification to sign in again."""
    emt.passwords[EMAIL] = "changed"
    entry = add_account(stop_subentry(72))
    await set_up(hass, entry)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    (flow,) = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flow["context"]["source"] == SOURCE_REAUTH


async def test_stops_of_an_account_share_the_login(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Each login counts for the daily quota."""
    await set_up(hass, add_account(stop_subentry(72), stop_subentry(4490)))

    assert emt.requests["mobilitylabs/user/login"] == 1


async def start_reload(
    hass: HomeAssistant, emt: FakeEMT, entry: MockConfigEntry
) -> None:
    """Change the first stop and leave its reload waiting for EMT."""
    emt.requests.clear()
    emt.stops_allowed.clear()
    first = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(
        entry, first, data={"stop": 72, "lines": ["5"]}
    )
    async with asyncio.timeout(5):
        while not emt.requests["transport/busemtmad/stops/72/detail"]:
            await asyncio.sleep(0)


async def finish_reload(hass: HomeAssistant, emt: FakeEMT) -> None:
    """Let EMT answer and wait for the entities."""
    emt.stops_allowed.set()
    await hass.async_block_till_done()


async def test_change_during_a_reload_is_applied(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Two changes in a row do not need a restart."""
    entry = add_account(stop_subentry(72), stop_subentry(4490))
    await set_up(hass, entry)
    second = list(entry.subentries.values())[1]

    await start_reload(hass, emt, entry)
    hass.config_entries.async_update_subentry(
        entry, second, data={"stop": 4490, "lines": [], "show_on_map": True}
    )
    await finish_reload(hass, emt)

    assert entry.state is ConfigEntryState.LOADED
    assert "sensor.cibeles_line_27" not in line_sensors(hass)
    assert hass.states.get("sensor.alcala").attributes["latitude"] == 40.4203


async def test_stop_deleted_during_a_reload_disappears(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The rest of the account keeps working."""
    entry = add_account(stop_subentry(72), stop_subentry(4490))
    await set_up(hass, entry)
    second = list(entry.subentries)[1]

    await start_reload(hass, emt, entry)
    hass.config_entries.async_remove_subentry(entry, second)
    await finish_reload(hass, emt)

    assert entry.state is ConfigEntryState.LOADED
    assert line_sensors(hass) == ["sensor.cibeles_line_5"]


async def test_naming_the_imported_stops_does_not_reload(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """A reload would repeat all the requests of the account."""
    entry = add_account(stop_subentry(72, title="72"))
    await set_up(hass, entry)

    assert emt.requests["mobilitylabs/user/login"] == 1
