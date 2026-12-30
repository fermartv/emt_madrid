"""Data update coordinators for the EMT Madrid integration."""

from abc import abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging

from emt_madrid import (
    APILimitExceededError,
    BikeStation,
    EMTAccountClient,
    EMTError,
    Incident,
    InvalidCredentialsError,
    Stop,
)

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    BIKES_UPDATE_INTERVAL,
    CONF_BUS_LINES,
    CONF_SHOW_BUSES_ON_MAP,
    CONF_SHOW_ON_MAP,
    CONF_STOP_ID,
    DOMAIN,
    INCIDENTS_MEMORY,
    INCIDENTS_UPDATE_INTERVAL,
    RATE_LIMIT_PAUSE,
    UPDATE_INTERVAL,
)
from .helpers import lines_by_number

_LOGGER = logging.getLogger(__name__)


@dataclass
class EMTRuntimeData:
    """Objects shared by the platforms of an account.

    The coordinators of what the user has not configured are None, so that they do
    not spend the daily quota.
    """

    account: EMTAccountClient
    stops: dict[str, "StopCoordinator"]
    incidents: "IncidentsCoordinator | None"
    bikes: "BikesCoordinator | None"


type EMTConfigEntry = ConfigEntry[EMTRuntimeData]


class EMTCoordinator[T](DataUpdateCoordinator[T]):
    """Request data with an account, translating the errors of the library."""

    config_entry: EMTConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EMTConfigEntry,
        account: EMTAccountClient,
        name: str,
        update_interval: timedelta,
    ) -> None:
        """Initialize the coordinator."""
        self._account = account
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=name,
            update_interval=update_interval,
        )

    @abstractmethod
    async def _async_request(self) -> T:
        """Request the data to the library."""

    async def _async_update_data(self) -> T:
        """Request the data and tell Home Assistant how to react if it fails."""
        try:
            return await self._async_request()
        except InvalidCredentialsError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except APILimitExceededError as err:
            raise UpdateFailed(
                str(err), retry_after=RATE_LIMIT_PAUSE.total_seconds()
            ) from err
        except EMTError as err:
            raise UpdateFailed(str(err)) from err


class StopCoordinator(EMTCoordinator[Stop]):
    """Request the arrivals of a stop once for all its sensors."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: EMTConfigEntry,
        account: EMTAccountClient,
        subentry: ConfigSubentry,
    ) -> None:
        """Initialize the coordinator."""
        self.stop_id: int = subentry.data[CONF_STOP_ID]
        self.selected_lines: list[str] = subentry.data[CONF_BUS_LINES]
        # The stops added before these options existed do not have them.
        self.show_on_map: bool = subentry.data.get(CONF_SHOW_ON_MAP, False)
        self.show_buses_on_map: bool = subentry.data.get(CONF_SHOW_BUSES_ON_MAP, False)
        super().__init__(
            hass, entry, account, f"EMT stop {self.stop_id}", UPDATE_INTERVAL
        )

    @property
    def followed_lines(self) -> list[str]:
        """Return the lines to follow that serve the stop, if they are known yet."""
        if self.data is None:
            return []
        served = lines_by_number(self.data)
        return [line for line in self.selected_lines or served if line in served]

    def is_affected_by(self, incident: Incident) -> bool:
        """Return whether an alert is about any of the lines to follow."""
        if self.data is None:
            return False
        lines = self.selected_lines or lines_by_number(self.data)
        return any(incident.affects(line) for line in lines)

    async def _async_request(self) -> Stop:
        return await self._account.get_arrivals(self.stop_id)


def incidents_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, str]]:
    """Return the file with the known alerts and the last time each one was active."""
    return Store(hass, 1, f"{DOMAIN}.{entry_id}.incidents")


class IncidentsCoordinator(EMTCoordinator[list[Incident]]):
    """Request the active service alerts once for all the stops.

    It remembers the alerts of the whole network, not only the ones of the stops, so
    that following another stop or line does not make its old alerts look new.
    """

    def __init__(
        self, hass: HomeAssistant, entry: EMTConfigEntry, account: EMTAccountClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass, entry, account, "EMT incidents", INCIDENTS_UPDATE_INTERVAL
        )
        self.new_incidents: list[Incident] = []
        self._store = incidents_store(hass, entry.entry_id)

    async def _async_request(self) -> list[Incident]:
        self.new_incidents = []
        incidents = await self._account.get_incidents()
        known = await self._store.async_load()
        if known is not None:
            self.new_incidents = [
                incident for incident in incidents if incident.incident_id not in known
            ]
        await self._store.async_save(
            _remember(known or {}, incidents, dt_util.utcnow())
        )
        return incidents


def _remember(
    known: dict[str, str], active: list[Incident], now: datetime
) -> dict[str, str]:
    """Add the active alerts and forget the ones that ended long ago.

    They are not forgotten at once because EMT could stop sending one for a while.
    """
    oldest = (now - INCIDENTS_MEMORY).isoformat()
    recent = {key: last_seen for key, last_seen in known.items() if last_seen > oldest}
    return recent | {incident.incident_id: now.isoformat() for incident in active}


class BikesCoordinator(EMTCoordinator[dict[int, BikeStation]]):
    """Request the BiciMAD stations, by identifier, once for all of them."""

    def __init__(
        self, hass: HomeAssistant, entry: EMTConfigEntry, account: EMTAccountClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(hass, entry, account, "BiciMAD", BIKES_UPDATE_INTERVAL)

    async def _async_request(self) -> dict[int, BikeStation]:
        return {
            station.station_id: station
            for station in await self._account.get_bike_stations()
        }
