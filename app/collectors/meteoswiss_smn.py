"""MeteoSwiss SwissMetNet: the latest 10-minute observation of the automatic weather stations of Switzerland (ADR 0065).

MeteoSwiss publishes its open data under **CC BY 4.0** ("Source: MeteoSwiss", commercial use included, without suggesting that
MeteoSwiss supports the user; https://opendatadocs.meteoswiss.ch/general/terms-of-use, read 2026-11-30). Two files are read:

- ``VQHA80.csv`` (``https://data.geo.admin.ch/ch.meteoschweiz.messwerte-aktuell/VQHA80.csv``): "the main parameters of all
  stations (in one file), every 10 minutes, most recent values", as the documentation of the automatic weather stations names
  it (https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations). One request for the whole network,
  never one per station: the terms forbid "excessive use in terms of access frequency". The documentation recommends asking
  from minute ``xx:x9``: the cache keeps an answer until the next ``xx:x9`` and 30 seconds, so a new file is asked once.
- ``ogd-smn_meta_stations.csv`` (same host, collection ``ch.meteoschweiz.ogd-smn`` of the STAC API): the name, altitude and
  WGS 84 position of every station, read once a day. A station of ``VQHA80.csv`` that the list does not hold is not placed.

The columns, as the documentation defines them (times in UTC):

- ``fu3010z0`` wind speed, ten minutes mean, km/h -> ``wind_speed_kmh`` (a station without it is left out);
- ``fu3010z1`` gust peak (one second), maximum of the ten minutes, km/h -> ``wind_gust_kmh``;
- ``dkl010z0`` wind direction, ten minutes mean, degrees -> ``wind_from_deg`` (``None`` when the wind is calm);
- ``tre200s0`` air temperature 2 m above ground -> ``air_temp_c``; ``ure200s0`` relative humidity -> ``humidity_pct``;
- ``pp0qffs0`` pressure reduced to sea level (QFF), hPa -> ``pressure_hpa``.

``-`` is a value the station did not send: ``None``. The tower stations' winds (``fu3towz0``...) are measured high above the
ground, not at 10 m: they are not read.
"""

from __future__ import annotations

import csv
import io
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

CURRENT_URL = "https://data.geo.admin.ch/ch.meteoschweiz.messwerte-aktuell/VQHA80.csv"
STATIONS_URL = "https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_stations.csv"
NETWORK = StationNetwork(source="meteoswiss_smn", provider="MeteoSwiss (SwissMetNet)", country="CH", licence="CC BY 4.0")
# MeteoSwiss's documentation: "we recommend scheduling the query to run starting at minute xx:x9".
PUBLISHED_AT_S = 9 * 60 + 30


class Place(NamedTuple):
    name: Optional[str]
    lat: float
    lon: float
    alt_m: Optional[int]


def _text(body: bytes) -> str:
    """The files are in ISO-8859-1 today (``ogd-smn_meta_stations.csv``); UTF-8 is read as such if MeteoSwiss moves to it."""
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("latin-1")


def _rows(text: str) -> list[dict[str, str]]:
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(io.StringIO(text), delimiter=";")]


def _number(raw: Optional[str]) -> Optional[float]:
    return None if raw in (None, "", "-") else optional_float(raw)


def parse_stations(text: str) -> dict[str, Place]:
    """``ogd-smn_meta_stations.csv`` keyed by the station's three-letter code; a row without a WGS 84 position is left out."""
    places: dict[str, Place] = {}
    for row in _rows(text):
        code = row.get("station_abbr", "")
        lat, lon = position(_number(row.get("station_coordinates_wgs84_lat")), _number(row.get("station_coordinates_wgs84_lon")))
        if not code or lat is None or lon is None:
            continue
        alt = _number(row.get("station_height_masl"))
        places[code] = Place(row.get("station_name") or None, lat, lon, None if alt is None else int(round(alt)))
    if not places:
        raise ValueError("MeteoSwiss ogd-smn_meta_stations.csv holds no station with a position")
    return places


def _measured_utc(raw: str) -> Optional[int]:
    try:
        return int(datetime.strptime(raw, "%Y%m%d%H%M").replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def parse_current(text: str, places: dict[str, Place]) -> Readings:
    """``VQHA80.csv``: the stations of ``places`` that measured a 10-minute mean wind, keyed ``CH-<code>``."""
    rows = _rows(text)
    if not rows or "fu3010z0" not in rows[0]:
        raise ValueError("MeteoSwiss VQHA80.csv has no column fu3010z0 (wind speed, ten minutes mean)")
    readings: Readings = {}
    for row in rows:
        code = row.get("Station/Location", "")
        place = places.get(code)
        measured = _measured_utc(row.get("Date", ""))
        speed = kmh(_number(row.get("fu3010z0")))
        if place is None or measured is None or speed is None:
            continue
        humidity = _number(row.get("ure200s0"))
        temp = _number(row.get("tre200s0"))
        pressure = _number(row.get("pp0qffs0"))
        sid = station_id(NETWORK.country, code)
        readings[sid] = StationReading(
            station_id=sid,
            measured_utc=measured,
            wind_speed_kmh=speed,
            wind_gust_kmh=kmh(_number(row.get("fu3010z1"))),
            wind_from_deg=direction(_number(row.get("dkl010z0")), speed),
            air_temp_c=None if temp is None else round(temp, 1),
            humidity_pct=int(round(humidity)) if humidity is not None and 0 <= humidity <= 100 else None,
            pressure_hpa=round(pressure, 1) if pressure is not None and pressure > 800 else None,
            precip_6m_mm=None,  # the file has a 10-minute total, not a 6-minute one
            lat=place.lat,
            lon=place.lon,
            name=place.name,
            alt_m=place.alt_m,
        )
    return readings


def seconds_to_next_file(now_unix: float) -> float:
    """Seconds until the next ``xx:x9:30``, when the next 10-minute file is published (at least a minute)."""
    into = now_unix % TEN_MINUTES_S
    wait = (PUBLISHED_AT_S - into) % TEN_MINUTES_S
    return max(60.0, wait)


class MeteoSwissSmnCollector(StationNetworkCollector):
    """The latest 10-minute observations of SwissMetNet: one file for every station, and the list of the stations once a day."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="MeteoSwiss SwissMetNet 10-minute observations",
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
            resp = await self._get(client, STATIONS_URL)
            resp.raise_for_status()
            return parse_stations(_text(resp.content))
        resp = await self._get(client, CURRENT_URL)
        resp.raise_for_status()
        readings = parse_current(_text(resp.content), kwargs["places"])
        return Collected(readings, fresh_for_s=seconds_to_next_file(clock.wall()))
