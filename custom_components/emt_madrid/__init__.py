"""EMT Madrid integration."""

import asyncio

from emt_madrid import EMTAccountClient, EMTError, InvalidCredentialsError

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import (
    ATTR_INCIDENTS,
    CONF_SHOW_ON_MAP,
    CONF_STATION_ID,
    DOMAIN,
    LOCATION,
    SUBENTRY_TYPE_BIKE_STATION,
    SUBENTRY_TYPE_STOP,
)
from .coordinator import (
    BikesCoordinator,
    EMTConfigEntry,
    EMTRuntimeData,
    IncidentsCoordinator,
    StopCoordinator,
    incidents_store,
)
from .helpers import (
    placeholder_title,
    station_unique_id,
    stop_title,
    stop_unique_id,
)
from .services import async_setup_services
from .yaml_import import async_import_yaml

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [Platform.DEVICE_TRACKER, Platform.EVENT, Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions and import the sensors configured in YAML."""
    async_setup_services(hass)
    async_import_yaml(hass, config)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EMTConfigEntry) -> bool:
    """Set up an account and its stops."""
    configured_at = entry.modified_at
    account = EMTAccountClient(
        entry.data[CONF_EMAIL],
        entry.data[CONF_PASSWORD],
        async_get_clientsession(hass),
    )
    try:
        await account.validate_credentials()
    except InvalidCredentialsError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except EMTError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        ) from err

    stops = {
        subentry.subentry_id: StopCoordinator(hass, entry, account, subentry)
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_TYPE_STOP
    }
    has_bikes = any(
        subentry.subentry_type == SUBENTRY_TYPE_BIKE_STATION
        for subentry in entry.subentries.values()
    )
    incidents = IncidentsCoordinator(hass, entry, account) if stops else None
    bikes = BikesCoordinator(hass, entry, account) if has_bikes else None

    if incidents is None:
        # What was known would be out of date when a stop is added again.
        await incidents_store(hass, entry.entry_id).async_remove()

    # Whatever fails must not hold back the rest, so its coordinator just keeps
    # trying instead of making the whole account wait.
    await asyncio.gather(
        *(
            coordinator.async_refresh()
            for coordinator in (*stops.values(), incidents, bikes)
            if coordinator
        )
    )

    # A stop can be deleted while EMT answers.
    stops = {key: stop for key, stop in stops.items() if key in entry.subentries}
    entry.runtime_data = EMTRuntimeData(account, stops, incidents, bikes)
    _remove_unwanted_entities(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Naming the stops also modifies the account, but it does not need a reload.
    changed_during_setup = entry.modified_at != configured_at
    _name_imported_stops(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    if changed_during_setup:
        hass.config_entries.async_schedule_reload(entry.entry_id)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: EMTConfigEntry) -> bool:
    """Unload an account."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: EMTConfigEntry) -> None:
    """Delete the file of an account."""
    await incidents_store(hass, entry.entry_id).async_remove()


async def _async_reload(hass: HomeAssistant, entry: EMTConfigEntry) -> None:
    """Apply the changes made to the account or its stops."""
    await hass.config_entries.async_reload(entry.entry_id)


@callback
def _name_imported_stops(hass: HomeAssistant, entry: EMTConfigEntry) -> None:
    """Name the stops imported from YAML, whose name was not known until now."""
    for subentry_id, coordinator in entry.runtime_data.stops.items():
        subentry = entry.subentries.get(subentry_id)
        if subentry is None:
            continue
        if coordinator.last_update_success and subentry.title == placeholder_title(
            coordinator.stop_id
        ):
            hass.config_entries.async_update_subentry(
                entry, subentry, title=stop_title(coordinator.data)
            )


@callback
def _remove_unwanted_entities(hass: HomeAssistant, entry: EMTConfigEntry) -> None:
    """Remove the entities of the options that the user has turned off."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        coordinator = entry.runtime_data.stops.get(entity.config_subentry_id)
        if coordinator and not _is_wanted(entity, coordinator):
            registry.async_remove(entity.entity_id)

    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_BIKE_STATION:
            continue
        unique_id = station_unique_id(subentry.data[CONF_STATION_ID], LOCATION)
        entity_id = registry.async_get_entity_id(Platform.SENSOR, DOMAIN, unique_id)
        if entity_id and not subentry.data.get(CONF_SHOW_ON_MAP, False):
            registry.async_remove(entity_id)


def _is_wanted(entity: er.RegistryEntry, coordinator: StopCoordinator) -> bool:
    """Return whether the options of a stop include an entity."""
    is_bus = entity.domain == Platform.DEVICE_TRACKER
    if is_bus and not coordinator.show_buses_on_map:
        return False
    if entity.unique_id == stop_unique_id(coordinator.stop_id, LOCATION):
        return coordinator.show_on_map
    if entity.unique_id == stop_unique_id(coordinator.stop_id, ATTR_INCIDENTS):
        return True
    return not coordinator.selected_lines or entity.unique_id in {
        stop_unique_id(coordinator.stop_id, line) for line in coordinator.selected_lines
    }
