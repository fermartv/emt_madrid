"""Tests for the configuration from the UI."""

from typing import Any

import pytest

from custom_components.emt_madrid.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import AddAccount, line_sensors, set_up, stop_subentry
from .fake_emt import EMAIL, PASSWORD, FakeEMT, FakeStop, line

ACCOUNT = {"email": EMAIL, "password": PASSWORD}


async def start_adding_stop(hass: HomeAssistant, entry_id: str) -> str:
    """Press "Add stop", choose to type its number and return the flow."""
    result = await hass.config_entries.subentries.async_init(
        (entry_id, "stop"), context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["number", "map", "my_location", "zone"]
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"next_step_id": "number"}
    )
    assert result["step_id"] == "number"
    return result["flow_id"]


def suggested_values(result: dict[str, Any]) -> dict[str, Any]:
    """Return the values that a form shows when it is opened."""
    return {
        str(field): field.description["suggested_value"]
        for field in result["data_schema"].schema
    }


async def test_add_account(hass: HomeAssistant, emt: FakeEMT) -> None:
    """The account is identified by its email, ignoring the case."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    emt.passwords["Someone@Example.com"] = PASSWORD
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": " Someone@Example.com ", "password": PASSWORD}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Someone@Example.com"
    assert result["data"] == {"email": "Someone@Example.com", "password": PASSWORD}
    assert result["result"].unique_id == EMAIL
    assert result["result"].state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    ("problem", "error"),
    [
        ({"passwords": {}}, "invalid_auth"),
        ({"is_down": True}, "cannot_connect"),
        ({"limit_reached": True}, "rate_limited"),
        ({"is_broken": True}, "unknown"),
    ],
)
async def test_add_account_can_be_retried(
    hass: HomeAssistant, emt: FakeEMT, problem: dict, error: str
) -> None:
    """The form explains the problem and works once it is solved."""
    working = {name: getattr(emt, name) for name in problem}
    vars(emt).update(problem)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=ACCOUNT
    )
    assert result["errors"] == {"base": error}

    vars(emt).update(working)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], ACCOUNT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_account_cannot_be_added_twice(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Stops are added to the existing account."""
    add_account()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data=ACCOUNT
    )
    assert result["reason"] == "already_configured"


async def test_add_stop(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The lines are chosen from the ones that serve the stop."""
    entry = add_account()
    await set_up(hass, entry)
    flow_id = await start_adding_stop(hass, entry.entry_id)

    result = await hass.config_entries.subentries.async_configure(flow_id, {"stop": 72})
    assert result["step_id"] == "lines"
    assert result["description_placeholders"] == {"stop": "Cibeles (72)"}
    selector = result["data_schema"].schema["lines"]
    assert selector.config["options"] == [
        {"value": "27", "label": "27 → PLAZA CASTILLA"},
        {"value": "5", "label": "5 → CHAMARTIN"},
    ]

    result = await hass.config_entries.subentries.async_configure(
        flow_id, {"lines": ["27"]}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Cibeles (72)"
    assert result["data"] == {
        "stop": 72,
        "lines": ["27"],
        "show_on_map": False,
        "show_buses_on_map": False,
    }
    assert line_sensors(hass) == ["sensor.cibeles_line_27"]


async def test_lines_show_all_their_destinations(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Some lines stop in both directions and circular ones have one terminus."""
    emt.stops[72].lines = [
        line("1", "PROSPERIDAD", "CRISTO REY"),
        line("1", "PROSPERIDAD", "CRISTO REY", direction="A"),
        line("C1", "EMBAJADORES", ""),
    ]
    entry = add_account()
    await set_up(hass, entry)
    flow_id = await start_adding_stop(hass, entry.entry_id)

    result = await hass.config_entries.subentries.async_configure(flow_id, {"stop": 72})

    options = result["data_schema"].schema["lines"].config["options"]
    assert [option["label"] for option in options] == [
        "1 → CRISTO REY / PROSPERIDAD",
        "C1 → EMBAJADORES",
    ]


async def test_add_stop_with_every_line(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Leaving the lines empty follows all of them."""
    entry = add_account()
    await set_up(hass, entry)
    flow_id = await start_adding_stop(hass, entry.entry_id)
    await hass.config_entries.subentries.async_configure(flow_id, {"stop": 72})
    result = await hass.config_entries.subentries.async_configure(flow_id, {})
    await hass.async_block_till_done()

    assert result["data"] == {
        "stop": 72,
        "lines": [],
        "show_on_map": False,
        "show_buses_on_map": False,
    }
    assert len(line_sensors(hass)) == 2


async def test_add_stop_can_be_retried(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """A wrong number can be corrected in the same form."""
    entry = add_account()
    await set_up(hass, entry)
    flow_id = await start_adding_stop(hass, entry.entry_id)

    result = await hass.config_entries.subentries.async_configure(flow_id, {"stop": 1})
    assert result["errors"] == {"base": "stop_not_found"}

    emt.is_down = True
    result = await hass.config_entries.subentries.async_configure(flow_id, {"stop": 72})
    assert result["errors"] == {"base": "cannot_connect"}

    emt.is_down = False
    result = await hass.config_entries.subentries.async_configure(flow_id, {"stop": 72})
    assert result["step_id"] == "lines"


async def test_stop_cannot_be_added_twice(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Not even in another account: its sensors would have the same identifier."""
    add_account(stop_subentry(72), email="other@example.com")
    entry = add_account()
    await set_up(hass, entry)
    flow_id = await start_adding_stop(hass, entry.entry_id)

    result = await hass.config_entries.subentries.async_configure(flow_id, {"stop": 72})
    assert result["reason"] == "already_configured"


async def test_change_lines_of_a_stop(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The current lines appear selected, except the ones that no longer exist."""
    entry = add_account(stop_subentry(72, "27", "999", icon="mdi:fountain"))
    await set_up(hass, entry)
    (subentry_id,) = entry.subentries

    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["step_id"] == "reconfigure"
    assert suggested_values(result) == {
        "lines": ["27"],
        "show_on_map": False,
        "show_buses_on_map": False,
    }

    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"lines": ["5"]}
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data == {
        "stop": 72,
        "lines": ["5"],
        "show_on_map": False,
        "show_buses_on_map": False,
        "icon": "mdi:fountain",
    }
    assert line_sensors(hass) == ["sensor.cibeles_line_5"]


async def test_change_lines_explains_why_it_is_not_possible(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Without the stop there are no lines to offer."""
    entry = add_account(stop_subentry(4491))
    emt.stops[4491] = FakeStop("Closed soon", [line("1")])
    await set_up(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)
    del emt.stops[4491]

    (subentry_id,) = entry.subentries
    result = await entry.start_subentry_reconfigure_flow(hass, subentry_id)
    assert result["reason"] == "stop_not_found"


@pytest.mark.parametrize("fails_at_startup", [True, False])
async def test_new_password(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount, fails_at_startup: bool
) -> None:
    """The account works again right after typing the new password."""
    entry = add_account(stop_subentry(72, "27"))
    if fails_at_startup:
        emt.passwords[EMAIL] = "new"
    await set_up(hass, entry)
    emt.passwords[EMAIL] = "new"

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"password": "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"password": "new"}
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reauth_successful"
    assert entry.data == {"email": EMAIL, "password": "new"}
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.cibeles_line_27").state == "2"


async def test_same_password_reactivates_the_account(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """EMT can reject a right password for a while, so it may not change."""
    del emt.passwords[EMAIL]
    entry = add_account(stop_subentry(72))
    await set_up(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    emt.passwords[EMAIL] = PASSWORD

    result = await entry.start_reauth_flow(hass)
    await hass.config_entries.flow.async_configure(
        result["flow_id"], {"password": PASSWORD}
    )
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
