"""DMI (Danish Meteorological Institute): the latest 10-minute wind of the stations of Denmark, Greenland and the Faroe Islands
(ADR 0065).

DMI's open data is under **CC BY 4.0**, commercial use included (https://www.dmi.dk/friedata/dokumentation/terms-of-use, read
2026-11-30); since 2 December 2025 its API needs no key (https://www.dmi.dk/friedata/dokumentation/authentication). Its fair use
asks to "use filtering and query parameters to request only the data you actually need" and to avoid "unnecessary polling":

- the observations, ``/v2/metObs/collections/observation/items?period=latest-10-minutes&parameterId=<p>``, one request for each
  of the three parameters read, for every station at once, once after each 10 minutes (about 20 KB each);
- the stations, ``/v2/metObs/collections/station/items?status=Active&datetime=<now>``, once a day: the name, the position, the
  height of the station above sea level and of the anemometer above the ground, of the version of each station valid now.

The parameters, as DMI's documentation defines them (https://www.dmi.dk/friedata/dokumentation/meteorological-observations-data,
read 2026-11-30):

- ``wind_speed``: "Latest 10 minutes' mean wind speed measured 10 m over terrain", m/s -> ``wind_speed_kmh`` (a station without
  it is left out);
- ``wind_max``: "Latest 10 minutes' highest 3 seconds mean wind speed", m/s -> ``wind_gust_kmh``;
- ``wind_dir``: "Latest 10 minutes' mean wind direction", degrees, north 360, "0 means calm" -> ``wind_from_deg`` (``None`` when
  calm).

A value is read only with the time of the wind speed it goes with. A station the list does not hold is placed where its observation
says (the observation carries the position) and has no name.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, NamedTuple, Optional

import httpx

from app import clock
from app.collectors.base import Collected, optional_float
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

OBSERVATIONS_URL = "https://opendataapi.dmi.dk/v2/metObs/collections/observation/items"
STATIONS_URL = "https://opendataapi.dmi.dk/v2/metObs/collections/station/items"
NETWORK = StationNetwork(source="dmi_stations", provider="DMI (Danish Meteorological Institute)", country="DK", licence="CC BY 4.0")
PARAMETERS = ("wind_speed", "wind_max", "wind_dir")
# The observations of xx:x0 are in the API about 20 seconds later (2026-11-30): asked again from xx:x1.
PUBLISHED_AT_S = 60
LIMIT = 1000  # about 80 stations answer each parameter


class Place(NamedTuple):
    name: Optional[str]
    lat: Optional[float]
    lon: Optional[float]
    alt_m: Optional[int]
    anemometer_m: Optional[float]


def _features(payload: Any, what: str) -> list[dict[str, Any]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise ValueError(f"DMI {what} answer is not a GeoJSON FeatureCollection")
    return [f for f in payload["features"] if isinstance(f, dict) and isinstance(f.get("properties"), dict)]


def _point(feature: dict[str, Any]) -> tuple[Optional[float], Optional[float]]:
    geometry = feature.get("geometry")
    coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
    if not isinstance(coords, list) or len(coords) < 2:
        return None, None
    return position(optional_float(coords[1]), optional_float(coords[0]))


def _utc(text: Any) -> Optional[int]:
    try:
        return int(datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp())
    except ValueError:
        return None


def parse_stations(payload: Any) -> dict[str, Place]:
    """The stations valid now: ``{stationId: Place}`` (the newest version of a station that the answer holds twice)."""
    places: dict[str, tuple[str, Place]] = {}
    for feature in _features(payload, "station"):
        props = feature["properties"]
        code = str(props.get("stationId") or "").strip()
        if not code:
            continue
        lat, lon = _point(feature)
        height = optional_float(props.get("stationHeight"))
        name = str(props.get("name") or "").strip() or None
        since = str(props.get("validFrom") or "")
        place = Place(name, lat, lon, None if height is None else int(round(height)), optional_float(props.get("anemometerHeight")))
        if code not in places or since >= places[code][0]:
            places[code] = (since, place)
    if not places:
        raise ValueError("DMI station list holds no station")
    return {code: place for code, (_, place) in places.items()}


def _values(payload: Any, parameter: str) -> dict[str, tuple[int, float, dict[str, Any]]]:
    """``{stationId: (observed, value, feature)}``, the newest observation of each station for one parameter."""
    values: dict[str, tuple[int, float, dict[str, Any]]] = {}
    for feature in _features(payload, parameter):
        props = feature["properties"]
        if props.get("parameterId") != parameter:
            continue
        code = str(props.get("stationId") or "").strip()
        observed = _utc(props.get("observed"))
        value = optional_float(props.get("value"))
        if not code or observed is None or value is None:
            continue
        if code not in values or observed > values[code][0]:
            values[code] = (observed, value, feature)
    return values


def parse_observations(answers: dict[str, Any], places: dict[str, Place]) -> Readings:
    """The three answers (by parameter) as one reading per station that measured a 10-minute mean wind, keyed ``DK-<id>``."""
    speeds = _values(answers["wind_speed"], "wind_speed")
    gusts = _values(answers["wind_max"], "wind_max")
    directions = _values(answers["wind_dir"], "wind_dir")
    readings: Readings = {}
    for code, (observed, mean_ms, feature) in speeds.items():
        speed = kmh(mean_ms, 3.6)
        place = places.get(code)
        lat, lon = (place.lat, place.lon) if place is not None and place.lat is not None else _point(feature)
        if speed is None or lat is None or lon is None:
            continue
        gust = gusts.get(code)
        heading = directions.get(code)
        degrees = heading[1] if heading is not None and heading[0] == observed and heading[1] != 0 else None  # 0 is "calm"
        sid = station_id(NETWORK.country, code)
        readings[sid] = StationReading(
            station_id=sid,
            measured_utc=observed,
            wind_speed_kmh=speed,
            wind_gust_kmh=kmh(gust[1], 3.6) if gust is not None and gust[0] == observed else None,
            wind_from_deg=direction(degrees, speed),
            air_temp_c=None,
            humidity_pct=None,
            pressure_hpa=None,
            precip_6m_mm=None,
            lat=lat,
            lon=lon,
            name=place.name if place is not None else None,
            alt_m=place.alt_m if place is not None else None,
            anemometer_m=place.anemometer_m if place is not None else None,
        )
    return readings


def seconds_to_next_observation(now_unix: float) -> float:
    """Seconds until the next ``xx:x1``, when the observations of ``xx:x0`` are in the API (at least a minute)."""
    return max(60.0, (PUBLISHED_AT_S - now_unix % TEN_MINUTES_S) % TEN_MINUTES_S)


def _iso(now_unix: float) -> str:
    return datetime.fromtimestamp(now_unix, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DmiStationsCollector(StationNetworkCollector):
    """The latest 10-minute wind of DMI's stations: three filtered requests every 10 minutes, the list of the stations once a day."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="DMI 10-minute station observations (metObs API)",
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
            params = {"status": "Active", "datetime": _iso(clock.wall()), "limit": "10000"}
            resp = await self._get(client, STATIONS_URL, params=params)
            resp.raise_for_status()
            return parse_stations(resp.json())
        answers: dict[str, Any] = {}
        for parameter in PARAMETERS:
            params = {"period": "latest-10-minutes", "parameterId": parameter, "limit": str(LIMIT)}
            resp = await self._get(client, OBSERVATIONS_URL, params=params)
            resp.raise_for_status()
            answers[parameter] = resp.json()
        readings = parse_observations(answers, kwargs["places"])
        return Collected(readings, fresh_for_s=seconds_to_next_observation(clock.wall()))
