"""NOAA CO-OPS (Center for Operational Oceanographic Products and Services): the latest sea level measured by the active tide
gauges of the United States (ADR 0072).

"The information on government servers are in the public domain, unless specifically annotated otherwise, and may be used freely
by the public"; "NOS requests that attribution be given whenever NOS material is reproduced and re-disseminated"; and the raw data
"are released for limited public use as preliminary data to be used only with appropriate caution"
(https://tidesandcurrents.noaa.gov/disclaimers.html, read 2026-11-30). No quota is published. Every 6 minutes, the rhythm of the
water level of CO-OPS, one request answers the latest level of every active gauge, with its position, through the IOOS Sensor
Observation Service of CO-OPS (CSV, in metres, against mean sea level; 239 gauges on 2026-11-30):

``https://opendap.co-ops.nos.noaa.gov/ioos-dif-sos/SOS?service=SOS&request=GetObservation&version=1.0.0``
``&observedProperty=water_surface_height_above_reference_datum&offering=urn:ioos:network:NOAA.NOS.CO-OPS:WaterLevelActive``
``&responseFormat=text/csv&result=VerticalDatum==urn:ioos:def:datum:noaa::MSL&unit=Meters``

(without ``eventTime``: the service answers the latest value of each gauge; ``eventTime=latest`` is refused). The names come from
CO-OPS' metadata API, once a day (``https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=waterlevels``, 303
stations on 2026-11-30). A gauge the list does not hold has no name.

No predicted tide: CO-OPS gives its predictions one gauge at a time (the same service asked for every gauge at once answered
"504 Gateway Time-out" on 2026-11-30), and a request per gauge every 6 minutes is not sober.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.collectors.base import optional_float
from app.collectors.sea_level_networks import (
    GAUGE_LIST_TTL_S,
    GaugeReading,
    LatestGauges,
    SeaLevelNetwork,
    SeaLevelNetworkCollector,
    gauge_id,
    metres,
    position,
)

SOS_URL = "https://opendap.co-ops.nos.noaa.gov/ioos-dif-sos/SOS"
STATIONS_URL = "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json"
NETWORK = SeaLevelNetwork(
    source="coops_sea_level",
    provider="NOAA CO-OPS (National Ocean Service)",
    country="US",
    licence="Public domain (U.S. Government)",
    datum="mean sea level (NOAA CO-OPS)",
)
SIX_MINUTES_S = 360  # CO-OPS' water level is a value every 6 minutes
DATUM = "urn:ioos:def:datum:noaa::MSL"
LEVEL = "water_surface_height_above_reference_datum (m)"
COLUMNS = ("station_id", "latitude (degree)", "longitude (degree)", "date_time", LEVEL, "datum_id")
SOS_PARAMS = {
    "service": "SOS",
    "request": "GetObservation",
    "version": "1.0.0",
    "observedProperty": "water_surface_height_above_reference_datum",
    "offering": "urn:ioos:network:NOAA.NOS.CO-OPS:WaterLevelActive",
    "responseFormat": "text/csv",
    "result": f"VerticalDatum=={DATUM}",
    "unit": "Meters",
}
MAX_BYTES = 2_000_000

Readings = dict[str, GaugeReading]


def parse_stations(payload: Any) -> dict[str, str]:
    """``{station id: name}`` of the metadata list."""
    stations = payload.get("stations") if isinstance(payload, dict) else None
    if not isinstance(stations, list):
        raise ValueError("CO-OPS station list holds no stations")
    names: dict[str, str] = {}
    for station in stations:
        if not isinstance(station, dict):
            continue
        code = str(station.get("id") or "").strip()
        name = str(station.get("name") or "").strip()
        if code and name:
            names[code] = name
    if not names:
        raise ValueError("CO-OPS station list holds no named station")
    return names


def _utc(text: str) -> Optional[int]:
    try:
        when = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return int(when.astimezone(timezone.utc).timestamp())


def parse_latest(content: bytes, names: dict[str, str]) -> Readings:
    """The latest level of each gauge of the CSV answer, keyed ``US-<station id>``."""
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    if reader.fieldnames is None or any(column not in reader.fieldnames for column in COLUMNS):
        raise ValueError(f"CO-OPS answer has the columns {reader.fieldnames}, not {list(COLUMNS)}")
    readings: Readings = {}
    for row in reader:
        if (row.get("datum_id") or "").strip() != DATUM:
            continue
        code = (row.get("station_id") or "").rsplit(":", 1)[-1].strip()
        lat, lon = position(optional_float(row.get("latitude (degree)")), optional_float(row.get("longitude (degree)")))
        measured = _utc(row.get("date_time") or "")
        level = metres(optional_float(row.get(LEVEL)), 1.0)
        if not code or lat is None or lon is None or measured is None or level is None:
            continue
        gid = gauge_id(NETWORK.country, code)
        previous = readings.get(gid)
        if previous is not None and previous.measured_utc >= measured:
            continue
        readings[gid] = GaugeReading(gauge_id=gid, measured_utc=measured, level_m=level, lat=lat, lon=lon, name=names.get(code))
    return readings


class CoopsSeaLevelCollector(SeaLevelNetworkCollector):
    """The latest sea level of the active tide gauges of CO-OPS: one request every 6 minutes, the names once a day."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="NOAA CO-OPS sea level of the active tide gauges (IOOS SOS)",
            domain="tides",
            ttl_seconds=SIX_MINUTES_S,
            timeout_seconds=30.0,
            http_client=http_client,
        )

    async def fetch_latest(self) -> LatestGauges:
        names = await self.fetch_ex(cache_key="stations", ttl_seconds=GAUGE_LIST_TTL_S, part="stations")
        current = await self.fetch_ex(cache_key="current", part="current", names=names.value)
        return LatestGauges(readings=current.value, stale=names.stale or current.stale)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Any:
        if kwargs.get("part") == "stations":
            resp = await self._get(client, STATIONS_URL, params={"type": "waterlevels"})
            resp.raise_for_status()
            return parse_stations(resp.json())
        resp = await self._get(client, SOS_URL, params=SOS_PARAMS)
        resp.raise_for_status()
        if len(resp.content) > MAX_BYTES:
            raise ValueError(f"CO-OPS answer is larger than {MAX_BYTES} bytes")
        return parse_latest(resp.content, kwargs["names"])
