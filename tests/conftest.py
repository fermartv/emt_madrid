"""Shared fixtures."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.emt_madrid.const import DOMAIN, UPDATE_INTERVAL
from homeassistant.config_entries import SOURCE_USER, ConfigSubentryData
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback

from .fake_emt import EMAIL, PASSWORD, FakeEMT, FakeStop, bus, line


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration of this repository."""


@pytest.fixture
def emt(aioclient_mock: AiohttpClientMocker) -> FakeEMT:
    """Return an EMT API with two stops."""
    api = FakeEMT(aioclient_mock)
    api.stops[72] = FakeStop(
        "Cibeles",
        [line("27"), line("5", "SOL/SEVILLA", "CHAMARTIN")],
        [bus("27", 125), bus("27", 600), bus("5", 300)],
    )
    api.stops[4490] = FakeStop("Alcalá", [line("N5")], [bus("N5", 60)])
    return api


def stop_subentry(
    stop_id: int, *lines: str, title: str | None = None, **data: Any
) -> ConfigSubentryData:
    """Return a stop as the config flow stores it."""
    return ConfigSubentryData(
        data={"stop": stop_id, "lines": list(lines), **data},
        subentry_type="stop",
        title=title or f"Stop ({stop_id})",
        unique_id=str(stop_id),
    )


def station_subentry(station_id: int, title: str, **data: Any) -> ConfigSubentryData:
    """Return a BiciMAD station as the config flow stores it."""
    return ConfigSubentryData(
        data={"station": station_id, **data},
        subentry_type="bike_station",
        title=title,
        unique_id=f"bicimad_{station_id}",
    )


@callback
def line_sensors(hass: HomeAssistant) -> list[str]:
    """Return the sensors of the bus lines."""
    return [
        state.entity_id
        for state in hass.states.async_all("sensor")
        if "line" in state.attributes or "_line_" in state.entity_id
    ]


type AddAccount = Callable[..., MockConfigEntry]


@pytest.fixture
def add_account(hass: HomeAssistant) -> AddAccount:
    """Return a function that adds an account without setting it up."""

    def add(*stops: ConfigSubentryData, email: str = EMAIL) -> MockConfigEntry:
        entry = MockConfigEntry(
            domain=DOMAIN,
            title="EMT Madrid",
            unique_id=email,
            data={CONF_EMAIL: email, CONF_PASSWORD: PASSWORD},
            subentries_data=stops,
        )
        entry.add_to_hass(hass)
        return entry

    return add


async def set_up(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up an account and wait for its entities."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def next_update(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    after: timedelta = UPDATE_INTERVAL,
) -> None:
    """Move the clock forward until the next request to the API."""
    freezer.tick(after + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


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


async def open_search(
    hass: HomeAssistant, entry_id: str, method: str, element: str = "stop"
) -> dict[str, Any]:
    """Press the button that adds an element and choose how to search."""
    result = await hass.config_entries.subentries.async_init(
        (entry_id, element), context={"source": SOURCE_USER}
    )
    return await answer(hass, result, {"next_step_id": method})
