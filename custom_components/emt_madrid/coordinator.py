"""Data update coordinators for the EMT Madrid integration."""

from abc import abstractmethod
from dataclasses import dataclass
from datetime import timedelta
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
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    BIKES_UPDATE_INTERVAL,
    CONF_BUS_LINES,
    CONF_SHOW_BUSES_ON_MAP,
    CONF_SHOW_ON_MAP,
    CONF_STOP_ID,
    DOMAIN,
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

    async def _async_request(self) -> Stop:
        return await self._account.get_arrivals(self.stop_id)


class IncidentsCoordinator(EMTCoordinator[list[Incident]]):
    """Request the active service alerts once for all the stops."""

    def __init__(
        self, hass: HomeAssistant, entry: EMTConfigEntry, account: EMTAccountClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass, entry, account, "EMT incidents", INCIDENTS_UPDATE_INTERVAL
        )

    async def _async_request(self) -> list[Incident]:
        return await self._account.get_incidents()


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
