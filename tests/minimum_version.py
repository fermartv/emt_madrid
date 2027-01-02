"""Pytest plugin to run the tests with the minimum version of Home Assistant.

pytest-homeassistant does not exist for that version. Its predecessor has the same
helpers under another name, and needs a fixture to load custom integrations.
"""

from importlib import import_module
import sys

import pytest

PREDECESSOR = "pytest_homeassistant_custom_component"
MODULES = (
    "",
    ".common",
    ".components",
    ".components.recorder",
    ".components.recorder.common",
    ".test_util",
    ".test_util.aiohttp",
    ".typing",
)


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests() -> None:
    """Give the modules of the predecessor the names that the tests import."""
    for module in MODULES:
        sys.modules[f"pytest_homeassistant{module}"] = import_module(
            f"{PREDECESSOR}{module}"
        )


@pytest.fixture(autouse=True)
def load_custom_integrations(request: pytest.FixtureRequest) -> None:
    """Enable the custom integrations, after the fixtures that go before hass."""
    request.getfixturevalue("verify_cleanup")
    if "recorder_mock" in request.fixturenames:
        request.getfixturevalue("recorder_mock")
    request.getfixturevalue("enable_custom_integrations")
