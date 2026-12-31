"""Config flow for the EMT Madrid integration."""

from abc import ABC, abstractmethod
from collections.abc import Mapping
import logging
import string
from types import MappingProxyType
from typing import Any

from emt_madrid import (
    APILimitExceededError,
    BikeStation,
    EMTAccountClient,
    EMTConnectionError,
    EMTError,
    InvalidCredentialsError,
    Stop,
    StopNotFoundError,
)
import voluptuous as vol

from homeassistant.components.http import KEY_HASS_USER
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryData,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import (
    ATTR_LATITUDE,
    ATTR_LONGITUDE,
    CONF_EMAIL,
    CONF_LOCATION,
    CONF_PASSWORD,
    CONF_RADIUS,
    CONF_ZONE,
    UnitOfLength,
)
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.http import current_request
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    LocationSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    ACCOUNT_TITLE,
    CONF_BUS_LINES,
    CONF_IMPORTED,
    CONF_SHOW_BUSES_ON_MAP,
    CONF_SHOW_ON_MAP,
    CONF_STATION_ID,
    CONF_STOP_ID,
    CONF_STOPS,
    DEFAULT_SEARCH_RADIUS,
    DOMAIN,
    MAX_SEARCH_RADIUS,
    MIN_SEARCH_RADIUS,
    SUBENTRY_TYPE_BIKE_STATION,
    SUBENTRY_TYPE_STOP,
)
from .coordinator import EMTConfigEntry
from .helpers import (
    configured_station_ids,
    configured_stop_ids,
    line_labels,
    nearby_station_label,
    nearby_stop_label,
    placeholder_title,
    station_distance,
    station_title,
    stop_title,
)

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
)
ACCOUNT_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
    }
)
REAUTH_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR})
STOP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_STOP_ID): NumberSelector(
            NumberSelectorConfig(min=1, step=1, mode=NumberSelectorMode.BOX)
        )
    }
)

RADIUS_FIELD = {
    vol.Required(CONF_RADIUS): NumberSelector(
        NumberSelectorConfig(
            min=MIN_SEARCH_RADIUS,
            max=MAX_SEARCH_RADIUS,
            step=50,
            mode=NumberSelectorMode.SLIDER,
            unit_of_measurement=UnitOfLength.METERS,
        )
    )
}
MAP_SCHEMA = vol.Schema(
    {vol.Required(CONF_LOCATION): LocationSelector(), **RADIUS_FIELD}
)
MY_LOCATION_SCHEMA = vol.Schema(RADIUS_FIELD)
ZONE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ZONE): EntitySelector(EntitySelectorConfig(domain="zone")),
        **RADIUS_FIELD,
    }
)

STATION_OPTIONS_SCHEMA = vol.Schema(
    {vol.Required(CONF_SHOW_ON_MAP, default=False): BooleanSelector()}
)


def _error_key(err: EMTError) -> str:
    """Return the translation key that explains an error to the user."""
    match err:
        case InvalidCredentialsError():
            return "invalid_auth"
        case StopNotFoundError():
            return "stop_not_found"
        case APILimitExceededError():
            return "rate_limited"
        case EMTConnectionError():
            return "cannot_connect"
        case _:
            _LOGGER.error("Unexpected answer from the EMT API: %s", err)
            return "unknown"


async def _async_validate_account(
    hass: HomeAssistant, email: str, password: str
) -> dict[str, str]:
    """Check the credentials and return the errors of the form."""
    try:
        await EMTAccountClient(
            email, password, async_get_clientsession(hass)
        ).validate_credentials()
    except EMTError as err:
        return {"base": _error_key(err)}
    return {}


class EMTConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add an EMT MobilityLabs account."""

    VERSION = 1

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return the elements that can be added to an account."""
        return {
            SUBENTRY_TYPE_STOP: StopSubentryFlow,
            SUBENTRY_TYPE_BIKE_STATION: BikeStationSubentryFlow,
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the credentials of the account."""
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            await self.async_set_unique_id(email.lower(), raise_on_progress=False)
            self._abort_if_unique_id_configured()
            errors = await _async_validate_account(
                self.hass, email, user_input[CONF_PASSWORD]
            )
            if not errors:
                return self.async_create_entry(
                    title=ACCOUNT_TITLE,
                    data={CONF_EMAIL: email, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                ACCOUNT_SCHEMA, {CONF_EMAIL: (user_input or {}).get(CONF_EMAIL)}
            ),
            errors=errors,
            description_placeholders={"url": "https://mobilitylabs.emtmadrid.es/"},
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start when the API rejects the stored password."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new password of the account."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await _async_validate_account(
                self.hass, entry.data[CONF_EMAIL], user_input[CONF_PASSWORD]
            )
            if not errors:
                # The reload listener only exists while the account is loaded and
                # only runs if the password changes, so ask for the reload here.
                updated = self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, **user_input}
                )
                if not (updated and entry.update_listeners):
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            errors=errors,
            description_placeholders={CONF_EMAIL: entry.data[CONF_EMAIL]},
        )

    async def async_step_import(self, import_data: dict[str, Any]) -> ConfigFlowResult:
        """Import an account and its stops from YAML.

        Nothing is checked here: without network at startup the import would be
        lost, and the entry already deals with wrong passwords and missing stops.
        """
        configured = configured_stop_ids(self.hass)
        stops = [
            ConfigSubentryData(
                data=stop | {CONF_IMPORTED: True},
                subentry_type=SUBENTRY_TYPE_STOP,
                title=placeholder_title(stop[CONF_STOP_ID]),
                unique_id=str(stop[CONF_STOP_ID]),
            )
            for stop in import_data[CONF_STOPS]
            if stop[CONF_STOP_ID] not in configured
        ]
        # A form left open with the same email must not block the import.
        entry = await self.async_set_unique_id(
            import_data[CONF_EMAIL].lower(), raise_on_progress=False
        )
        if entry is None:
            return self.async_create_entry(
                title=ACCOUNT_TITLE,
                data={
                    CONF_EMAIL: import_data[CONF_EMAIL],
                    CONF_PASSWORD: import_data[CONF_PASSWORD],
                },
                subentries=stops,
            )

        for stop in stops:
            self.hass.config_entries.async_add_subentry(
                entry,
                ConfigSubentry(
                    data=MappingProxyType(dict(stop["data"])),
                    subentry_type=stop["subentry_type"],
                    title=stop["title"],
                    unique_id=stop["unique_id"],
                ),
            )
        # In these states the account already reloads itself when it changes.
        if stops and entry.state not in (
            ConfigEntryState.LOADED,
            ConfigEntryState.SETUP_IN_PROGRESS,
        ):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason="already_configured")


class EMTSubentryFlow(ConfigSubentryFlow, ABC):
    """Common parts of the elements that can be added to an account."""

    _nearby: dict[str, str]

    def __init__(self) -> None:
        """Start with the search that the forms suggest."""
        self._last_search: dict[str, Any] = {
            CONF_ZONE: "zone.home",
            CONF_RADIUS: DEFAULT_SEARCH_RADIUS,
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask how to look for the element."""
        return self.async_show_menu(
            step_id="user", menu_options=["number", "map", "my_location", "zone"]
        )

    @abstractmethod
    async def async_step_number(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for the element directly, without searching around a place."""

    async def async_step_map(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for a point of the map."""
        self._last_search.setdefault(
            CONF_LOCATION,
            {
                ATTR_LATITUDE: self.hass.config.latitude,
                ATTR_LONGITUDE: self.hass.config.longitude,
            },
        )
        location = user_input[CONF_LOCATION] if user_input else None
        return await self._async_search("map", MAP_SCHEMA, user_input, location)

    async def async_step_my_location(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Search around the person linked to the user who opened the form."""
        location = _location(_current_person(self.hass))
        if location is None:
            return await self.async_step_no_location()
        return await self._async_search(
            "my_location", MY_LOCATION_SCHEMA, user_input, location
        )

    async def async_step_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for a place saved in Home Assistant."""
        zone = self.hass.states.get(user_input[CONF_ZONE]) if user_input else None
        return await self._async_search(
            "zone", ZONE_SCHEMA, user_input, _location(zone)
        )

    async def async_step_no_location(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Offer the searches that do not need the location of the user."""
        return self.async_show_menu(
            step_id="no_location", menu_options=["number", "map", "zone"]
        )

    async def async_step_nothing_nearby(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Offer to change a search without results."""
        return self.async_show_menu(
            step_id="nothing_nearby",
            menu_options=["number", "map", "my_location", "zone"],
            description_placeholders={
                "radius": str(int(self._last_search[CONF_RADIUS]))
            },
        )

    @abstractmethod
    async def async_step_nearby(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for one of the elements found, the closest first."""

    @abstractmethod
    async def _async_find_nearby(
        self, latitude: float, longitude: float, radius: int
    ) -> dict[str, str]:
        """Return the label of each element that can be added, the closest first."""

    async def _async_search(
        self,
        step_id: str,
        schema: vol.Schema,
        user_input: dict[str, Any] | None,
        location: dict[str, float] | None,
    ) -> SubentryFlowResult:
        """Show a form that asks where to search and continue with the results."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._last_search |= user_input
            errors = await self._async_load_nearby(location)
            if not errors and self._nearby:
                return await self.async_step_nearby()
            if not errors:
                return await self.async_step_nothing_nearby()

        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, self._last_search),
            errors=errors,
        )

    async def _async_load_nearby(
        self, location: dict[str, float] | None
    ) -> dict[str, str]:
        """Look for elements around a point and return the errors of the form."""
        if location is None:
            return {"base": "zone_not_found"}
        try:
            self._nearby = await self._async_find_nearby(
                location[ATTR_LATITUDE],
                location[ATTR_LONGITUDE],
                int(self._last_search[CONF_RADIUS]),
            )
        except EMTError as err:
            return {"base": _error_key(err)}
        return {}

    def _nearby_schema(self, key: str) -> vol.Schema:
        """Return the form that offers the elements found."""
        return vol.Schema(
            {
                vol.Required(key): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=value, label=label)
                            for value, label in self._nearby.items()
                        ],
                        mode=SelectSelectorMode.LIST,
                    )
                )
            }
        )

    def _get_account(self) -> EMTAccountClient:
        """Return the client of the account, even if it is not loaded."""
        entry: EMTConfigEntry = self._get_entry()
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data.account
        return EMTAccountClient(
            entry.data[CONF_EMAIL],
            entry.data[CONF_PASSWORD],
            async_get_clientsession(self.hass),
        )


class StopSubentryFlow(EMTSubentryFlow):
    """Add a stop to an account, or change its options."""

    _stop: Stop

    async def async_step_number(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for the number of the stop."""
        return await self._async_choose_stop("number", STOP_SCHEMA, user_input)

    async def async_step_nearby(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for one of the stops found, the closest first."""
        return await self._async_choose_stop(
            "nearby", self._nearby_schema(CONF_STOP_ID), user_input
        )

    async def _async_find_nearby(
        self, latitude: float, longitude: float, radius: int
    ) -> dict[str, str]:
        """Request the stops around a point."""
        nearby = await self._get_account().get_stops_near(
            latitude=latitude, longitude=longitude, radius=radius
        )
        configured = configured_stop_ids(self.hass)
        return {
            str(item.stop.stop_id): nearby_stop_label(item)
            for item in sorted(nearby, key=lambda item: item.distance)
            if item.stop.stop_id not in configured
        }

    async def _async_choose_stop(
        self, step_id: str, schema: vol.Schema, user_input: dict[str, Any] | None
    ) -> SubentryFlowResult:
        """Show a form that asks for a stop and continue with its lines."""
        errors: dict[str, str] = {}
        if user_input is not None:
            stop_id = int(user_input[CONF_STOP_ID])
            if stop_id in configured_stop_ids(self.hass):
                return self.async_abort(reason="already_configured")
            errors = await self._async_load_stop(stop_id)
            if not errors:
                return await self.async_step_lines()

        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_lines(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for the lines of a new stop and what to show on the map."""
        if user_input is None:
            return self._show_options_form("lines", {})
        if self._stop.stop_id in configured_stop_ids(self.hass):
            return self.async_abort(reason="already_configured")
        return self.async_create_entry(
            title=stop_title(self._stop),
            data={
                CONF_STOP_ID: self._stop.stop_id,
                **_stop_options(user_input),
            },
            unique_id=str(self._stop.stop_id),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for the options of an existing stop."""
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            # The listener of the entry takes care of the reload.
            return self.async_update_and_abort(
                self._get_entry(),
                subentry,
                title=stop_title(self._stop),
                data_updates=_stop_options(user_input),
            )

        if errors := await self._async_load_stop(subentry.data[CONF_STOP_ID]):
            return self.async_abort(reason=errors["base"])
        return self._show_options_form("reconfigure", subentry.data)

    async def _async_load_stop(self, stop_id: int) -> dict[str, str]:
        """Request the stop and return the errors of the form."""
        try:
            self._stop = await self._get_account().get_stop(stop_id)
        except EMTError as err:
            return {"base": _error_key(err)}
        return {}

    def _show_options_form(
        self, step_id: str, current: Mapping[str, Any]
    ) -> SubentryFlowResult:
        lines = line_labels(self._stop)
        schema = vol.Schema(
            {
                vol.Optional(CONF_BUS_LINES): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=number, label=label)
                            for number, label in lines.items()
                        ],
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(CONF_SHOW_ON_MAP, default=False): BooleanSelector(),
                vol.Required(CONF_SHOW_BUSES_ON_MAP, default=False): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {
                    CONF_BUS_LINES: [
                        number
                        for number in current.get(CONF_BUS_LINES, [])
                        if number in lines
                    ],
                    CONF_SHOW_ON_MAP: current.get(CONF_SHOW_ON_MAP, False),
                    CONF_SHOW_BUSES_ON_MAP: current.get(CONF_SHOW_BUSES_ON_MAP, False),
                },
            ),
            description_placeholders={"stop": stop_title(self._stop)},
        )


def _location(state: State | None) -> dict[str, float] | None:
    """Return the coordinates of a person or a zone, if it has them."""
    if state is None or state.attributes.get(ATTR_LATITUDE) is None:
        return None
    return {key: state.attributes[key] for key in (ATTR_LATITUDE, ATTR_LONGITUDE)}


def _current_person(hass: HomeAssistant) -> State | None:
    """Return the person linked to the user who is filling in the form.

    The flow does not know its user, only the request that brings each answer does.
    """
    request = current_request.get()
    user = request.get(KEY_HASS_USER) if request is not None else None
    if user is None:
        return None
    return next(
        (
            person
            for person in hass.states.async_all("person")
            if person.attributes.get("user_id") == user.id
        ),
        None,
    )


def _stop_options(user_input: dict[str, Any]) -> dict[str, Any]:
    """Return the options of a stop as they are stored. No lines means all."""
    return {
        CONF_BUS_LINES: user_input.get(CONF_BUS_LINES, []),
        CONF_SHOW_ON_MAP: user_input[CONF_SHOW_ON_MAP],
        CONF_SHOW_BUSES_ON_MAP: user_input[CONF_SHOW_BUSES_ON_MAP],
    }


class BikeStationSubentryFlow(EMTSubentryFlow):
    """Add a BiciMAD station to an account, or change its options."""

    _station: BikeStation
    _stations: list[BikeStation] | None = None
    _station_ids: dict[str, int]

    async def async_step_number(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for the station, which can be searched by number or name."""
        if user_input is None:
            try:
                stations = await self._async_get_stations()
            except EMTError as err:
                return self.async_abort(reason=_error_key(err))
            configured = configured_station_ids(self.hass)
            self._station_ids = {
                station_title(station): station.station_id
                for station in sorted(stations, key=_station_order)
                if station.station_id not in configured
            }
            return self._show_station_form()

        station_id = self._station_ids.get(user_input[CONF_STATION_ID])
        if station_id is None:
            return self._show_station_form({CONF_STATION_ID: "station_not_found"})
        return await self._async_choose_station(station_id)

    async def async_step_nearby(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for one of the stations found, the closest first."""
        if user_input is None:
            return self.async_show_form(
                step_id="nearby", data_schema=self._nearby_schema(CONF_STATION_ID)
            )
        return await self._async_choose_station(int(user_input[CONF_STATION_ID]))

    async def _async_find_nearby(
        self, latitude: float, longitude: float, radius: int
    ) -> dict[str, str]:
        """Choose the stations around a point from the complete list."""
        configured = configured_station_ids(self.hass)
        found = [
            (distance, station)
            for station in await self._async_get_stations()
            if station.station_id not in configured
            and (distance := station_distance(station, latitude, longitude)) is not None
            and distance <= radius
        ]
        return {
            str(station.station_id): nearby_station_label(station, distance)
            for distance, station in sorted(found, key=lambda item: item[0])
        }

    async def _async_get_stations(self) -> list[BikeStation]:
        """Return every station, with a single request for the whole form."""
        if self._stations is None:
            self._stations = await self._get_account().get_bike_stations()
        return self._stations

    async def _async_choose_station(self, station_id: int) -> SubentryFlowResult:
        """Continue with the options of the chosen station."""
        if station_id in configured_station_ids(self.hass):
            return self.async_abort(reason="already_configured")
        self._station = next(
            station
            for station in await self._async_get_stations()
            if station.station_id == station_id
        )
        return await self.async_step_options()

    async def async_step_options(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask whether to show a new station on the map."""
        title = station_title(self._station)
        if user_input is None:
            return self._show_options_form("options", title, {})
        station_id = self._station.station_id
        if station_id in configured_station_ids(self.hass):
            return self.async_abort(reason="already_configured")
        return self.async_create_entry(
            title=title,
            data={CONF_STATION_ID: station_id, **user_input},
            unique_id=f"bicimad_{station_id}",
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Ask for the options of an existing station."""
        subentry = self._get_reconfigure_subentry()
        if user_input is None:
            return self._show_options_form("reconfigure", subentry.title, subentry.data)
        # The listener of the entry takes care of the reload.
        return self.async_update_and_abort(
            self._get_entry(), subentry, data_updates=user_input
        )

    def _show_options_form(
        self, step_id: str, title: str, current: Mapping[str, Any]
    ) -> SubentryFlowResult:
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                STATION_OPTIONS_SCHEMA,
                {CONF_SHOW_ON_MAP: current.get(CONF_SHOW_ON_MAP, False)},
            ),
            description_placeholders={"station": title},
        )

    def _show_station_form(
        self, errors: dict[str, str] | None = None
    ) -> SubentryFlowResult:
        # The frontend only offers a search box if custom values are allowed. The
        # options are titles because a typed number could match the ID of another
        # station.
        return self.async_show_form(
            step_id="number",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_STATION_ID): SelectSelector(
                        SelectSelectorConfig(
                            options=list(self._station_ids),
                            custom_value=True,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
            errors=errors,
        )


def _station_order(station: BikeStation) -> tuple[int, str]:
    """Sort the stations by number, which can end with a letter ("25A")."""
    digits = station.number.rstrip(string.ascii_letters)
    return (int(digits) if digits.isdecimal() else 0, station.number)
