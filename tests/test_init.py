"""Tests for the life cycle of an account."""

from custom_components.emt_madrid.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant

from .conftest import AddAccount, set_up, stop_subentry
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
