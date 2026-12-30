"""EMT API double: it answers at HTTP level, so the real library is exercised."""

import asyncio
from collections import Counter
from dataclasses import dataclass, field
import re
from typing import Any

from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

EMAIL = "someone@example.com"
PASSWORD = "secret-password"

BEYOND_HORIZON = 999999


def line(
    number: str,
    header_a: str = "EMBAJADORES",
    header_b: str = "PLAZA CASTILLA",
    direction: str = "B",
) -> dict[str, Any]:
    """Return a line as the stop detail sends it."""
    return {
        "line": number.zfill(3),
        "label": number,
        "direction": direction,
        "maxFreq": "11",
        "minFreq": "3",
        "headerA": header_a,
        "headerB": header_b,
        "startTime": "05:35",
        "stopTime": "00:01",
        "dayType": "LA",
    }


def bus(number: str, seconds: int, **changes: Any) -> dict[str, Any]:
    """Return a bus as the arrivals endpoint sends it."""
    return {
        "line": number,
        "destination": "PLAZA CASTILLA",
        "deviation": 0,
        "bus": 532,
        "geometry": {"type": "Point", "coordinates": [-3.6929, 40.4186]},
        "estimateArrive": seconds,
        "DistanceBus": 250,
        "positionTypeBus": "0",
    } | changes


def incident(*lines: str, start: str, end: str, **changes: Any) -> dict[str, Any]:
    """Return a service alert as the incidents endpoint sends it."""
    return {
        "guid": f"{lines}-{start}",
        "title": "Parada trasladada",
        "category": list(lines),
        "description": "<p>Texto largo</p>",
        "rssAfectaDesde": start,
        "rssAfectaHasta": end,
        "GoogleTransitCause": "08 - Obras",
        "GoogleTransitEffect": "09 - Parada trasladada",
        "link": "http://feeds.emtmadrid.es/aviso.pdf",
    } | changes


def station(station_id: int, number: str, name: str, **changes: Any) -> dict[str, Any]:
    """Return a station as the BiciMAD endpoint sends it."""
    return {
        "id": station_id,
        "number": number,
        "name": name,
        "address": "Calle Fuencarral nº 106",
        "geometry": {"type": "Point", "coordinates": [-3.7020, 40.4285]},
        "activate": 1,
        "no_available": 0,
        "total_bases": 27,
        "dock_bikes": 12,
        "free_bases": 14,
    } | changes


@dataclass
class FakeStop:
    """Contents of a stop. Tests change them between updates."""

    name: str
    lines: list[dict[str, Any]]
    buses: list[dict[str, Any]] = field(default_factory=list)
    fails: bool = False
    address: str = "Pº de Recoletos, 2"
    position: list[float] = field(default_factory=lambda: [-3.6921, 40.4203])


class FakeEMT:
    """State of the API and requests received."""

    def __init__(self, mocker: AiohttpClientMocker) -> None:
        """Answer to every request made to EMT."""
        self.stops: dict[int, FakeStop] = {}
        self.incidents: list[dict[str, Any]] = []
        self.stations: list[dict[str, Any]] = []
        self.distances: dict[int, int] = {}
        self.failing: set[str] = set()
        self.passwords = {EMAIL: PASSWORD}
        self.token = "token"
        self.is_down = False
        self.is_broken = False
        self.limit_reached = False
        self.stops_allowed = asyncio.Event()
        self.stops_allowed.set()
        self.requests: Counter[str] = Counter()
        self._mocker = mocker
        for method in ("get", "post"):
            mocker.request(
                method, re.compile("emtmadrid.es/"), side_effect=self._answer
            )

    async def _answer(
        self, method: str, url: Any, data: Any
    ) -> AiohttpClientMockResponse:
        path = url.path.strip("/")
        self.requests[path.split("/", 1)[1]] += 1
        if "/stops/" in path:
            await self.stops_allowed.wait()
        status, body = self._reply(path)
        return AiohttpClientMockResponse(method, url, status=status, json=body)

    def _reply(self, path: str) -> tuple[int, dict[str, Any]]:
        if self.is_down:
            return 503, {}
        if self.limit_reached:
            return 200, {"code": "98", "description": "Limit use API reached"}
        if self.is_broken:
            return 200, {"code": "77", "description": "Undocumented"}
        _, _, _, headers = self._mocker.mock_calls[-1]
        if path.endswith("user/login"):
            return 200, self._login(**headers)
        if headers["accessToken"] != self.token:
            return 401, {"code": "80", "description": "token expired"}

        if any(name in path for name in self.failing):
            return 503, {}
        if "incidents" in path:
            return 200, _ok({"item": self.incidents})
        if "bicimad" in path:
            return 200, _ok(*self.stations)

        if "arroundxy" in path:
            return 200, self._stops_around(radius=int(path.rsplit("/", 1)[1]))

        stop_id = int(re.search(r"/stops/(?:arroundstop/)?(\d+)", path)[1])
        stop = self.stops.get(stop_id)
        if path.endswith("detail"):
            if stop is None:
                return 200, {"code": "90", "description": "Error", "data": []}
            if stop.fails:
                return 503, {}
            return 200, _ok(
                {
                    "stops": [
                        {
                            "stop": str(stop_id),
                            "name": stop.name,
                            "postalAddress": stop.address,
                            "geometry": {"coordinates": stop.position},
                            "dataLine": stop.lines,
                        }
                    ]
                }
            )
        if path.endswith("arrives") and stop:
            if stop.fails:
                return 503, {}
            return 200, _ok({"Arrive": stop.buses})
        return 200, {"code": "01", "description": "Not found", "data": []}

    def _stops_around(self, radius: int) -> dict[str, Any]:
        found = [
            {
                "stopId": stop_id,
                "stopName": self.stops[stop_id].name,
                "address": self.stops[stop_id].address,
                "geometry": {"coordinates": self.stops[stop_id].position},
                "metersToPoint": distance,
                "lines": [
                    {
                        "line": line["line"],
                        "label": line["label"],
                        "nameA": line["headerA"],
                        "nameB": line["headerB"],
                        "to": line["direction"],
                    }
                    for line in self.stops[stop_id].lines
                ],
            }
            for stop_id, distance in self.distances.items()
            if distance <= radius
        ]
        return _ok(*found) if found else {"code": "01", "description": "NO data found"}

    def _login(self, email: str, password: str) -> dict[str, Any]:
        if password != self.passwords.get(email):
            return {"code": "89", "description": "Error: Invalid user or Password"}
        return _ok({"accessToken": self.token, "tokenSecExpiration": 86399})


def _ok(*data: dict[str, Any]) -> dict[str, Any]:
    return {"code": "00", "description": "Data recovered OK", "data": list(data)}
