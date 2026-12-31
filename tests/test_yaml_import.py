"""Tests for the migration of the YAML configuration of version 2."""

import asyncio
from typing import Any

import pytest

from custom_components.emt_madrid.const import CONF_IMPORTED, DOMAIN
from homeassistant.config_entries import (
    SOURCE_IMPORT,
    SOURCE_USER,
    ConfigEntry,
    ConfigEntryState,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component

from .conftest import AddAccount, line_sensors, set_up, stop_subentry
from .fake_emt import EMAIL, PASSWORD, FakeEMT


def block(stop: int, **changes: Any) -> dict[str, Any]:
    """Return a sensor of configuration.yaml."""
    return {
        "platform": DOMAIN,
        "email": EMAIL,
        "password": PASSWORD,
        "stop": stop,
    } | changes


async def start_with_yaml(
    hass: HomeAssistant, *blocks: dict[str, Any]
) -> list[ConfigEntry]:
    """Start Home Assistant with sensors in configuration.yaml."""
    assert await async_setup_component(hass, "sensor", {"sensor": list(blocks)})
    await hass.async_block_till_done()
    return hass.config_entries.async_entries(DOMAIN)


def stops_of(entry: ConfigEntry) -> list[dict[str, Any]]:
    """Return the configuration of the stops of an account, without their origin."""
    return [
        {key: value for key, value in subentry.data.items() if key != CONF_IMPORTED}
        for subentry in entry.subentries.values()
    ]


async def test_blocks_become_stops_of_an_account(
    hass: HomeAssistant, emt: FakeEMT, issue_registry: ir.IssueRegistry
) -> None:
    """YAML needed a block for each stop, repeating the credentials."""
    (entry,) = await start_with_yaml(
        hass, block(72, lines=["27"], icon="mdi:fountain"), block(4490)
    )

    assert entry.title == "EMT Madrid"
    assert entry.data == {"email": EMAIL, "password": PASSWORD}
    assert stops_of(entry) == [
        {"stop": 72, "lines": ["27"], "icon": "mdi:fountain"},
        {"stop": 4490, "lines": []},
    ]
    assert [stop.title for stop in entry.subentries.values()] == [
        "Cibeles (72)",
        "Alcalá (4490)",
    ]
    state = hass.states.get("sensor.bus_27_cibeles")
    assert state.state == "2"
    assert state.attributes["icon"] == "mdi:fountain"
    assert issue_registry.async_get_issue(DOMAIN, "deprecated_yaml")


async def test_existing_entities_are_kept(
    hass: HomeAssistant, emt: FakeEMT, entity_registry: er.EntityRegistry
) -> None:
    """The entity ID is what links the history, dashboards and automations."""
    old = entity_registry.async_get_or_create(
        "sensor", DOMAIN, "72_27", suggested_object_id="bus_27_cibeles"
    )
    entity_registry.async_update_entity(old.entity_id, name="My bus")

    (entry,) = await start_with_yaml(hass, block(72, lines=["27"]))

    assert line_sensors(hass) == ["sensor.bus_27_cibeles"]
    assert hass.states.get("sensor.bus_27_cibeles").state == "2"
    migrated = entity_registry.async_get("sensor.bus_27_cibeles")
    assert migrated.id == old.id
    assert migrated.config_entry_id == entry.entry_id
    assert migrated.name == "My bus"


async def test_unregistered_entities_keep_their_entity_id(
    hass: HomeAssistant, emt: FakeEMT
) -> None:
    """Up to 2.0.x the sensors had no unique ID, so they were not registered."""
    emt.stops[72].name = "Cibeles - Casa de América"
    await start_with_yaml(hass, block(72, lines=["27"]))
    assert line_sensors(hass) == ["sensor.bus_27_cibeles_casa_de_america"]


async def test_stops_added_from_the_ui_use_the_new_entity_id(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """Importing other stops does not change how these ones are named."""
    add_account(stop_subentry(72, "27"))
    await start_with_yaml(hass, block(4490))
    assert sorted(line_sensors(hass)) == [
        "sensor.bus_n5_alcala",
        "sensor.cibeles_line_27",
    ]


async def test_importing_again_changes_nothing(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The blocks stay in the YAML until the user deletes them."""
    existing = add_account(stop_subentry(72, "5"))
    (entry,) = await start_with_yaml(hass, block(72, lines=["27"]))

    assert entry is existing
    assert stops_of(entry) == [{"stop": 72, "lines": ["5"]}]


async def test_new_blocks_are_added_to_the_account(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The stops of an account that was already added are completed."""
    add_account(stop_subentry(72, "5"))
    (entry,) = await start_with_yaml(hass, block(72), block(4490))

    assert stops_of(entry) == [
        {"stop": 72, "lines": ["5"]},
        {"stop": 4490, "lines": []},
    ]
    assert hass.states.get("sensor.bus_n5_alcala").state == "1"


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (["27"], ["5", "27"], ["27", "5"]),
        (["27"], [], []),
        ([], ["27"], []),
    ],
)
async def test_repeated_stops_are_joined(
    hass: HomeAssistant,
    emt: FakeEMT,
    first: list[str],
    second: list[str],
    expected: list[str],
) -> None:
    """A stop could be in several blocks, for example to use different icons."""
    (entry,) = await start_with_yaml(
        hass, block(72, lines=first), block(72, lines=second)
    )
    assert stops_of(entry) == [{"stop": 72, "lines": expected}]


async def test_each_email_is_an_account(hass: HomeAssistant, emt: FakeEMT) -> None:
    """The case of the email does not matter."""
    emt.passwords["other@example.com"] = PASSWORD
    entries = await start_with_yaml(
        hass,
        block(72),
        block(4490, email=EMAIL.upper()),
        block(5, email="other@example.com"),
    )
    assert [[stop["stop"] for stop in stops_of(entry)] for entry in entries] == [
        [72, 4490],
        [5],
    ]


async def test_nothing_is_lost_without_connection(
    hass: HomeAssistant, emt: FakeEMT
) -> None:
    """The network can take longer to start than Home Assistant."""
    emt.is_down = True
    (entry,) = await start_with_yaml(hass, block(72))
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert stops_of(entry) == [{"stop": 72, "lines": []}]

    emt.is_down = False
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.bus_27_cibeles").state == "2"


@pytest.mark.parametrize("first_component", ["sensor", DOMAIN])
async def test_invalid_blocks_are_ignored(
    hass: HomeAssistant, emt: FakeEMT, first_component: str
) -> None:
    """The rest of the blocks are imported.

    Home Assistant only validates the blocks before the import if the sensors start
    before the account, which stops being true once the account exists.
    """
    config = {"sensor": [{"platform": "other"}, block(-1), block(72)]}
    assert await async_setup_component(hass, first_component, config)
    await hass.async_block_till_done()

    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert stops_of(entry) == [{"stop": 72, "lines": []}]


async def test_stop_imported_while_the_account_starts(
    hass: HomeAssistant, emt: FakeEMT, add_account: AddAccount
) -> None:
    """The account has already read its stops when the import adds a new one."""
    entry = add_account(stop_subentry(72))
    emt.stops_allowed.clear()
    start = hass.async_create_task(hass.config_entries.async_setup(entry.entry_id))
    async with asyncio.timeout(5):
        while not emt.requests["transport/busemtmad/stops/72/detail"]:
            await asyncio.sleep(0)

    await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_IMPORT},
        data={
            "email": EMAIL,
            "password": PASSWORD,
            "stops": [stop_subentry(4490)["data"]],
        },
    )
    emt.stops_allowed.set()
    await start
    await hass.async_block_till_done()
    assert hass.states.get("sensor.bus_n5_alcala").state == "1"
    assert emt.requests["mobilitylabs/user/login"] == 2


async def test_wrong_password_does_not_log_the_email(
    hass: HomeAssistant, emt: FakeEMT, caplog: pytest.LogCaptureFixture
) -> None:
    """Home Assistant writes the title of the account in its own messages."""
    emt.passwords[EMAIL] = "changed"
    (entry,) = await start_with_yaml(hass, block(72))

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert "could not authenticate" in caplog.text
    assert EMAIL not in caplog.text.lower()


async def test_cancelled_setup_does_not_log_the_email(
    hass: HomeAssistant, emt: FakeEMT, caplog: pytest.LogCaptureFixture
) -> None:
    """Home Assistant can be restarted while the account is being reloaded."""
    (entry,) = await start_with_yaml(hass, block(72))
    await hass.config_entries.async_unload(entry.entry_id)
    emt.requests.clear()
    emt.stops_allowed.clear()
    setup = hass.async_create_task(hass.config_entries.async_setup(entry.entry_id))
    async with asyncio.timeout(5):
        while not emt.requests["transport/busemtmad/stops/72/detail"]:
            await asyncio.sleep(0)

    setup.cancel()
    with pytest.raises(asyncio.CancelledError):
        await setup

    assert "integration cancelled" in caplog.text
    assert EMAIL not in caplog.text.lower()


async def test_an_open_form_does_not_block_the_import(
    hass: HomeAssistant, emt: FakeEMT
) -> None:
    """The user can leave the form open after mistyping the password."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
        data={"email": EMAIL, "password": "wrong"},
    )
    assert result["errors"] == {"base": "invalid_auth"}

    (entry,) = await start_with_yaml(hass, block(72))
    assert stops_of(entry) == [{"stop": 72, "lines": []}]


async def test_without_yaml_there_is_nothing_to_fix(
    hass: HomeAssistant,
    emt: FakeEMT,
    add_account: AddAccount,
    issue_registry: ir.IssueRegistry,
) -> None:
    """New users never see the warning."""
    await set_up(hass, add_account(stop_subentry(72)))
    assert not issue_registry.issues
