"""Import of the sensors configured in YAML up to version 2."""

from typing import Any

import voluptuous as vol

from homeassistant.components.sensor import (
    DOMAIN as SENSOR_DOMAIN,
    PLATFORM_SCHEMA as SENSOR_PLATFORM_SCHEMA,
)
from homeassistant.config import config_per_platform
from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.const import CONF_EMAIL, CONF_ICON, CONF_PASSWORD
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .const import CONF_BUS_LINES, CONF_STOP_ID, CONF_STOPS, DEFAULT_ICON, DOMAIN

PLATFORM_SCHEMA = SENSOR_PLATFORM_SCHEMA.extend(
    {
        vol.Required(CONF_EMAIL): cv.string,
        vol.Required(CONF_PASSWORD): cv.string,
        vol.Required(CONF_STOP_ID): cv.positive_int,
        vol.Optional(CONF_ICON, default=DEFAULT_ICON): cv.string,
        vol.Optional(CONF_BUS_LINES, default=[]): vol.All(cv.ensure_list, [cv.string]),
    }
)


@callback
def async_import_yaml(hass: HomeAssistant, config: ConfigType) -> None:
    """Create an entry for each account found in the YAML configuration."""
    accounts = _accounts_from_yaml(config)
    if not accounts:
        return
    for account in accounts:
        # Waiting for the flow would block the setup that the flow itself needs.
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_IMPORT}, data=account
            )
        )
    ir.async_create_issue(
        hass,
        DOMAIN,
        "deprecated_yaml",
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="deprecated_yaml",
    )


def _accounts_from_yaml(config: ConfigType) -> list[dict[str, Any]]:
    """Group the YAML blocks, one per stop, by account."""
    accounts: dict[str, dict[str, Any]] = {}
    for platform, block in config_per_platform(config, SENSOR_DOMAIN):
        if platform != DOMAIN:
            continue
        try:
            block = PLATFORM_SCHEMA(block)
        except vol.Invalid:
            # The sensor component already reports the invalid blocks.
            continue
        account = accounts.setdefault(
            block[CONF_EMAIL].lower(),
            {
                CONF_EMAIL: block[CONF_EMAIL],
                CONF_PASSWORD: block[CONF_PASSWORD],
                CONF_STOPS: {},
            },
        )
        _add_stop(account[CONF_STOPS], block)
    return [
        account | {CONF_STOPS: list(account[CONF_STOPS].values())}
        for account in accounts.values()
    ]


def _add_stop(stops: dict[int, dict[str, Any]], block: ConfigType) -> None:
    """Add a stop, joining the lines if it is repeated. No lines means all."""
    stop_id = block[CONF_STOP_ID]
    lines = block[CONF_BUS_LINES]
    if (known := stops.get(stop_id)) is None:
        stop = {CONF_STOP_ID: stop_id, CONF_BUS_LINES: list(dict.fromkeys(lines))}
        if block[CONF_ICON] != DEFAULT_ICON:
            stop[CONF_ICON] = block[CONF_ICON]
        stops[stop_id] = stop
    elif not lines or not known[CONF_BUS_LINES]:
        known[CONF_BUS_LINES] = []
    else:
        known[CONF_BUS_LINES] = list(dict.fromkeys(known[CONF_BUS_LINES] + lines))
