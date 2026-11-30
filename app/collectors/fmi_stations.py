"""FMI (Finnish Meteorological Institute): the latest 10-minute wind of the stations of Finland (ADR 0065).

FMI's open data is under **CC BY 4.0** (https://en.ilmatieteenlaitos.fi/open-data-licence, read 2026-11-30). Its download service
allows each user "20000 requests per day" and "600 requests per 5 minutes" with the view service
(https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services, read 2026-11-30). One request every 10 minutes answers every
station of a box around Finland and the Åland Islands, with its name and position:

``https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature&storedquery_id=fmi::observations::weather::multipointcoverage``
``&bbox=19,59,32,71&parameters=ws_10min,wg_10min,wd_10min&timestep=10&starttime=<20 minutes ago>``

The parameters, as FMI's own description of them says (``https://opendata.fmi.fi/meta?observableProperty=observation&param=...``,
read 2026-11-30): ``ws_10min`` "Wind speed", average of 10 minutes, m/s -> ``wind_speed_kmh``; ``wg_10min`` "Gust speed", maximum of
10 minutes, m/s -> ``wind_gust_kmh``; ``wd_10min`` "Wind direction", average of 10 minutes, degrees -> ``wind_from_deg``. ``NaN`` is
a value the station did not send. The answer is a coverage: a list of positions with a time (``gmlcov:positions``), the values of
each in the same order (``gml:doubleOrNilReasonTupleList``), and the stations with their FMI id, name and point. The latest time
with a wind of each station is kept. The altitude of the station is not in the answer: ``None``.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, NamedTuple, Optional

import httpx

from app import clock
from app.collectors.base import optional_float
from app.collectors.meteofrance_obs import LatestStations, Readings, StationReading
from app.collectors.station_networks import (
    TEN_MINUTES_S,
    StationNetwork,
    StationNetworkCollector,
    direction,
    kmh,
    position,
    station_id,
)

WFS_URL = "https://opendata.fmi.fi/wfs"
NETWORK = StationNetwork(source="fmi_stations", provider="FMI (Finnish Meteorological Institute)", country="FI", licence="CC BY 4.0")
PARAMETERS = ("ws_10min", "wg_10min", "wd_10min")
BBOX = "19,59,32,71"  # Finland and the Åland Islands
LOOK_BACK_S = 20 * 60  # the two latest 10-minute times: a station a little late still answers
MAX_BYTES = 4_000_000

NS = {
    "gml": "http://www.opengis.net/gml/3.2",
    "gmlcov": "http://www.opengis.net/gmlcov/1.0",
    "swe": "http://www.opengis.net/swe/2.0",
    "target": "http://xml.fmi.fi/namespace/om/atmosphericfeatures/1.1",
    "xlink": "http://www.w3.org/1999/xlink",
}
FMISID = "http://xml.fmi.fi/namespace/stationcode/fmisid"
NAME = "http://xml.fmi.fi/namespace/locationcode/name"


class Station(NamedTuple):
    fmisid: str
    name: Optional[str]
    lat: float
    lon: float


def _pos(text: Optional[str]) -> Optional[tuple[float, float]]:
    parts = (text or "").split()
    if len(parts) < 2:
        return None
    lat, lon = position(optional_float(parts[0]), optional_float(parts[1]))
    return None if lat is None or lon is None else (lat, lon)


def _stations(root: ET.Element) -> dict[tuple[float, float], Station]:
    """The stations of the answer, keyed by their position as the coverage writes it."""
    names: dict[str, tuple[str, Optional[str]]] = {}  # point id -> (fmisid, name)
    for location in root.iter(f"{{{NS['target']}}}Location"):
        fmisid = next(((e.text or "").strip() for e in location.findall("gml:identifier", NS) if e.get("codeSpace") == FMISID), "")
        name = next(((e.text or "").strip() or None for e in location.findall("gml:name", NS) if e.get("codeSpace") == NAME), None)
        point = location.find("target:representativePoint", NS)
        ref = (point.get(f"{{{NS['xlink']}}}href") or "").lstrip("#") if point is not None else ""
        if fmisid and ref:
            names[ref] = (fmisid, name)
    stations: dict[tuple[float, float], Station] = {}
    for point in root.iter(f"{{{NS['gml']}}}Point"):
        known = names.get(point.get(f"{{{NS['gml']}}}id") or "")
        where = _pos(point.findtext("gml:pos", None, NS))
        if known is not None and where is not None:
            stations[where] = Station(known[0], known[1], where[0], where[1])
    return stations


def _number(text: str) -> Optional[float]:
    value = optional_float(text)
    return None if value is None or math.isnan(value) else value


def parse_coverage(content: bytes) -> Readings:
    """The latest 10-minute wind of each station of the answer, keyed ``FI-<fmisid>``."""
    root = ET.fromstring(content)
    fields = [f.get("name") for f in root.iter(f"{{{NS['swe']}}}field")]
    if fields[: len(PARAMETERS)] != list(PARAMETERS):
        raise ValueError(f"FMI answer has the fields {fields}, not {list(PARAMETERS)}")
    positions = (root.findtext(".//gmlcov:positions", None, NS) or "").split()
    values = (root.findtext(".//gml:doubleOrNilReasonTupleList", None, NS) or "").split()
    if not positions or len(positions) % 3 or len(values) != len(positions) // 3 * len(PARAMETERS):
        raise ValueError("FMI answer has no coverage, or its positions and values do not match")
    stations = _stations(root)
    readings: Readings = {}
    for index in range(len(positions) // 3):
        where = _pos(f"{positions[3 * index]} {positions[3 * index + 1]}")
        measured = optional_float(positions[3 * index + 2])
        station = stations.get(where) if where is not None else None
        speed_ms, gust_ms, degrees = (_number(v) for v in values[3 * index : 3 * index + 3])
        speed = kmh(speed_ms, 3.6)
        if station is None or measured is None or speed is None:
            continue
        sid = station_id(NETWORK.country, station.fmisid)
        previous = readings.get(sid)
        if previous is not None and previous.measured_utc >= int(measured):
            continue
        readings[sid] = StationReading(
            station_id=sid,
            measured_utc=int(measured),
            wind_speed_kmh=speed,
            wind_gust_kmh=kmh(gust_ms, 3.6),
            wind_from_deg=direction(degrees, speed),
            air_temp_c=None,
            humidity_pct=None,
            pressure_hpa=None,
            precip_6m_mm=None,
            lat=station.lat,
            lon=station.lon,
            name=station.name,
            alt_m=None,  # not in the answer
        )
    return readings


def _iso(now_unix: float) -> str:
    return datetime.fromtimestamp(now_unix, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")


class FmiStationsCollector(StationNetworkCollector):
    """The latest 10-minute wind of FMI's stations: one request for every station every 10 minutes."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="FMI 10-minute station observations (open data WFS)",
            domain="weather",
            ttl_seconds=TEN_MINUTES_S,
            timeout_seconds=30.0,
            http_client=http_client,
        )

    async def fetch_latest(self) -> LatestStations:
        res = await self.fetch_ex(cache_key="latest")
        return LatestStations(readings=res.value, stale=res.stale)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Readings:
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "getFeature",
            "storedquery_id": "fmi::observations::weather::multipointcoverage",
            "bbox": BBOX,
            "parameters": ",".join(PARAMETERS),
            "timestep": "10",
            "starttime": _iso(clock.wall() - LOOK_BACK_S),
        }
        resp = await self._get(client, WFS_URL, params=params)
        resp.raise_for_status()
        if len(resp.content) > MAX_BYTES:
            raise ValueError(f"FMI answer is larger than {MAX_BYTES} bytes")
        return parse_coverage(resp.content)
