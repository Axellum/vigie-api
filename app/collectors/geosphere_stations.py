"""GeoSphere Austria (TAWES): the latest 10-minute wind of the automatic weather stations of Austria (ADR 0065).

The dataset ``tawes-v1-10min`` of GeoSphere Austria's Data Hub is under **CC BY 4.0** (its page,
https://data.hub.geosphere.at/dataset/tawes-v1-10min, and the API's licence page, "all data that requires no authentication is
licensed under the Creative Commons Attribution 4.0", https://dataset.api.hub.geosphere.at/v1/docs/user-guide/license.html, both
read 2026-11-30). The API allows "5 requests per second and 240 requests per hour"
(https://dataset.api.hub.geosphere.at/v1/docs/user-guide/request-limit.html, read 2026-11-30). Two requests are read:

- ``/v1/station/current/tawes-v1-10min/metadata``, once a day: the id, name, position and altitude of every station, and whether it
  is active;
- ``/v1/station/current/tawes-v1-10min?parameters=FF,FFX,DD&station_ids=<every active station>``, once every 10 minutes: the
  latest values of every station in one answer (each station's values at its own latest time, a list of ``timestamps`` for all).

The parameters, as the metadata describes them: ``FF`` "Windgeschwindigkeit über 10 Minuten", m/s -> ``wind_speed_kmh`` (a
station without it is left out); ``FFX`` "Windspitze der letzten 10 Minuten", m/s -> ``wind_gust_kmh``; ``DD`` "Windrichtung der
letzten 10 Minuten", degrees -> ``wind_from_deg``. ``null`` is a value the station did not send. The names are written in capitals by
the service and kept so.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, NamedTuple, Optional

import httpx

from app.collectors.base import optional_float
from app.collectors.meteofrance_obs import LatestStations, Readings, StationReading
from app.collectors.station_networks import (
    STATION_LIST_TTL_S,
    TEN_MINUTES_S,
    StationNetwork,
    StationNetworkCollector,
    direction,
    kmh,
    position,
    station_id,
)

BASE_URL = "https://dataset.api.hub.geosphere.at/v1/station/current/tawes-v1-10min"
METADATA_URL = BASE_URL + "/metadata"
NETWORK = StationNetwork(source="geosphere_tawes", provider="GeoSphere Austria (TAWES)", country="AT", licence="CC BY 4.0")
PARAMETERS = ("FF", "FFX", "DD")


class Place(NamedTuple):
    name: Optional[str]
    lat: float
    lon: float
    alt_m: Optional[int]


def parse_metadata(payload: Any) -> dict[str, Place]:
    """The active stations: ``{id: Place}``. Raises when the answer holds none, or lacks a parameter read."""
    if not isinstance(payload, dict) or not isinstance(payload.get("stations"), list):
        raise ValueError("GeoSphere TAWES metadata has no list of stations")
    known = {p.get("name") for p in payload.get("parameters") or [] if isinstance(p, dict)}
    missing = [p for p in PARAMETERS if p not in known]
    if missing:
        raise ValueError(f"GeoSphere TAWES metadata lacks the parameters {missing}")
    places: dict[str, Place] = {}
    for station in payload["stations"]:
        if not isinstance(station, dict) or station.get("is_active") is not True:
            continue
        code = str(station.get("id") or "").strip()
        lat, lon = position(optional_float(station.get("lat")), optional_float(station.get("lon")))
        if not code or lat is None or lon is None:
            continue
        altitude = optional_float(station.get("altitude"))
        name = str(station.get("name") or "").strip() or None
        places[code] = Place(name, lat, lon, None if altitude is None else int(round(altitude)))
    if not places:
        raise ValueError("GeoSphere TAWES metadata holds no active station")
    return places


def _utc(text: Any) -> Optional[int]:
    try:
        return int(datetime.fromisoformat(str(text)).astimezone(timezone.utc).timestamp())
    except ValueError:
        return None


def _series(parameters: dict[str, Any], name: str, length: int) -> list[Any]:
    """The values of one parameter at each time of the answer (``None`` for each when the station did not send it)."""
    data = (parameters.get(name) or {}).get("data")
    return data if isinstance(data, list) and len(data) == length else [None] * length


def parse_current(payload: Any, places: dict[str, Place]) -> Readings:
    """The latest values of each station of ``places`` that measured a 10-minute wind, keyed ``AT-<id>``."""
    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list) or not isinstance(payload.get("timestamps"), list):
        raise ValueError("GeoSphere TAWES answer is not a FeatureCollection with timestamps")
    times = [_utc(t) for t in payload["timestamps"]]
    readings: Readings = {}
    for feature in payload["features"]:
        props = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(props, dict) or not isinstance(props.get("parameters"), dict):
            continue
        code = str(props.get("station") or "").strip()
        place = places.get(code)
        if place is None:
            continue
        speeds, gusts, degrees = (_series(props["parameters"], name, len(times)) for name in PARAMETERS)
        # the latest time at which the station measured a mean wind; the gust and the direction of that same time
        latest = next((i for i in range(len(times) - 1, -1, -1) if optional_float(speeds[i]) is not None and times[i] is not None), None)
        if latest is None:
            continue
        speed = kmh(optional_float(speeds[latest]), 3.6)
        measured = times[latest]
        if speed is None or measured is None:
            continue
        sid = station_id(NETWORK.country, code)
        readings[sid] = StationReading(
            station_id=sid,
            measured_utc=measured,
            wind_speed_kmh=speed,
            wind_gust_kmh=kmh(optional_float(gusts[latest]), 3.6),
            wind_from_deg=direction(optional_float(degrees[latest]), speed),
            air_temp_c=None,
            humidity_pct=None,
            pressure_hpa=None,
            precip_6m_mm=None,
            lat=place.lat,
            lon=place.lon,
            name=place.name,
            alt_m=place.alt_m,
        )
    return readings


class GeoSphereTawesCollector(StationNetworkCollector):
    """The latest 10-minute wind of TAWES: one request for every active station every 10 minutes, the metadata once a day."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="GeoSphere Austria TAWES 10-minute observations (Dataset API)",
            domain="weather",
            ttl_seconds=TEN_MINUTES_S,
            timeout_seconds=20.0,
            http_client=http_client,
        )

    async def fetch_latest(self) -> LatestStations:
        places = await self.fetch_ex(cache_key="stations", ttl_seconds=STATION_LIST_TTL_S, part="stations")
        current = await self.fetch_ex(cache_key="current", part="current", places=places.value)
        return LatestStations(readings=current.value, stale=places.stale or current.stale)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Any:
        if kwargs.get("part") == "stations":
            resp = await self._get(client, METADATA_URL)
            resp.raise_for_status()
            return parse_metadata(resp.json())
        places: dict[str, Place] = kwargs["places"]
        params = {"parameters": ",".join(PARAMETERS), "station_ids": ",".join(sorted(places))}
        resp = await self._get(client, BASE_URL, params=params)
        resp.raise_for_status()
        return parse_current(resp.json(), places)
