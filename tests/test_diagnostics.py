"""Tests for the diagnostics that users attach to their issues."""

import json

from custom_components.emt_madrid.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import HomeAssistant
from homeassistant.helpers.json import json_dumps

from .conftest import AddAccount, set_up, station_subentry, stop_subentry
from .fake_emt import EMAIL, PASSWORD, FakeEMT, station


async def test_diagnostics_explain_the_stops_without_credentials(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """They are published in GitHub, so nothing personal can be there."""
    entry = add_account(
        stop_subentry(72, "27"),
        stop_subentry(1),
        station_subentry(1409, "5 - Fuencarral"),
    )
    emt.stations = [station(1409, "5", "5 - Fuencarral")]
    await set_up(hass, entry)

    text = json_dumps(await async_get_config_entry_diagnostics(hass, entry))

    assert EMAIL not in text
    assert PASSWORD not in text
    diagnostics = json.loads(text)
    assert diagnostics["bike_stations"]["data"]["1409"]["bikes"] == 12
    assert diagnostics["incidents"]["data"] == []
    working, missing = diagnostics["stops"]
    assert working["data"]["stop_name"] == "Cibeles"
    assert working["last_update_success"]
    assert missing["data"] is None
    assert "UpdateFailed" in missing["last_exception"]
