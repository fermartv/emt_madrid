"""Test that the history survives the migration of the YAML configuration."""

from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from homeassistant.components.recorder import Recorder, get_instance, history
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .fake_emt import FakeEMT
from .test_yaml_import import block, start_with_yaml


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """Start the recorder before Home Assistant, as its fixture requires."""


async def test_history_of_unregistered_entities_continues(
    hass: HomeAssistant, emt: FakeEMT
) -> None:
    """The recorder links the states by entity ID."""
    entity_id = "sensor.bus_27_cibeles"
    start = dt_util.utcnow() - timedelta(seconds=1)
    hass.states.async_set(entity_id, "9")
    await async_wait_recording_done(hass)
    hass.states.async_remove(entity_id)
    await async_wait_recording_done(hass)

    await start_with_yaml(hass, block(72, lines=["27"]))
    await async_wait_recording_done(hass)

    states = await get_instance(hass).async_add_executor_job(
        history.get_significant_states, hass, start, None, [entity_id]
    )
    values = [state.state for state in states[entity_id]]
    assert values[0] == "9"
    assert values[-1] == "2"
