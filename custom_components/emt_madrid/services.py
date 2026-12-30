"""Actions of the EMT Madrid integration."""

from typing import Any, Final

from emt_madrid import (
    BusArrival,
    EMTAccountClient,
    EMTError,
    Incident,
    IncidentStatus,
    LinesNotFoundError,
    StopNotFoundError,
)
import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import EMTConfigEntry
from .helpers import incident_summary

SERVICE_GET_ARRIVALS: Final = "get_arrivals"
SERVICE_GET_INCIDENTS: Final = "get_incidents"

ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_LINES: Final = "lines"
ATTR_STATUS: Final = "status"
ATTR_STOP_ID: Final = "stop_id"

STATUS_ALL: Final = "all"

GET_ARRIVALS_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_STOP_ID): cv.positive_int,
        vol.Optional(ATTR_LINES, default=[]): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
    }
)

GET_INCIDENTS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_LINES, default=[]): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional(ATTR_STATUS, default=IncidentStatus.ACTIVE.value): vol.In(
            [STATUS_ALL, *(status.value for status in IncidentStatus)]
        ),
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_ARRIVALS,
        _async_get_arrivals,
        schema=GET_ARRIVALS_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_INCIDENTS,
        _async_get_incidents,
        schema=GET_INCIDENTS_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )


async def _async_get_arrivals(call: ServiceCall) -> ServiceResponse:
    """Return the upcoming buses of any stop, without creating entities."""
    account = _get_account(call.hass, call.data.get(ATTR_CONFIG_ENTRY_ID))
    stop_id = call.data[ATTR_STOP_ID]
    lines = call.data[ATTR_LINES]
    try:
        stop = await account.get_arrivals(stop_id, lines)
    except StopNotFoundError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="stop_not_found",
            translation_placeholders={"stop_id": str(stop_id)},
        ) from err
    except LinesNotFoundError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="lines_not_found",
            translation_placeholders={
                "stop_id": str(stop_id),
                "lines": ", ".join(err.lines),
            },
        ) from err
    except EMTError as err:
        raise _cannot_connect(err) from err

    return {
        "stop_id": stop_id,
        "stop_name": stop.stop_name,
        "arrivals": [
            {
                "line": bus.line,
                "destination": bus.destination,
                "minutes": bus.estimate_arrive_min,
                "distance": bus.distance_bus,
            }
            for bus in sorted(stop.bus_arrivals, key=_seconds)
            if not lines or bus.line in lines
        ],
    }


async def _async_get_incidents(call: ServiceCall) -> ServiceResponse:
    """Return the service alerts of the network, with their complete text."""
    account = _get_account(call.hass, call.data.get(ATTR_CONFIG_ENTRY_ID))
    status = call.data[ATTR_STATUS]
    try:
        incidents = await account.get_incidents(
            call.data[ATTR_LINES] or None,
            None if status == STATUS_ALL else IncidentStatus(status),
        )
    except EMTError as err:
        raise _cannot_connect(err) from err
    return {"incidents": [_incident_details(incident) for incident in incidents]}


def _incident_details(incident: Incident) -> dict[str, Any]:
    return {
        **incident_summary(incident),
        "status": incident.status_at(dt_util.utcnow()).value,
        "description": incident.description,
    }


def _cannot_connect(err: EMTError) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="cannot_connect",
        translation_placeholders={"error": str(err)},
    )


def _seconds(bus: BusArrival) -> float:
    return float("inf") if bus.estimate_arrive_sec is None else bus.estimate_arrive_sec


def _get_account(hass: HomeAssistant, entry_id: str | None) -> EMTAccountClient:
    """Return the account to use, which is only needed if there are several."""
    entries: list[EMTConfigEntry] = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED and entry_id in (None, entry.entry_id)
    ]
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="account_not_loaded"
        )
    if len(entries) > 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="several_accounts"
        )
    return entries[0].runtime_data.account
