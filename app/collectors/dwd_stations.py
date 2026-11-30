"""DWD (Deutscher Wetterdienst): the latest 10-minute wind of the German ground stations, from the DWD's own reports (ADR 0065).

The DWD's open data server (``opendata.dwd.de``, no registration; https://opendata.dwd.de/README.txt) publishes the observations
of its stations as they arrive, in BUFR and as GeoJSON, in ``weather/weather_reports/synoptic/germany/geojson/``: a file every few
minutes (``Z__C_EDZW_<YYYYMMDDHHMMSS>_bda01,synop_bufr_GER_999999_999999__MW_<n>.geojson.gz``), each holding the reports received
since the last one, about 1,000 stations, of which about 270 measure the wind. The DWD's legal notice puts its freely accessible
geodata under **CC BY 4.0** with a source note (https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise_node.html,
read 2026-11-30).

Why these reports and not the 10-minute files of the Climate Data Center (``climate_environment/CDC/.../10_minutes/wind/now/``):
the CDC holds one ZIP file per station (about 275), republished every 25 to 30 minutes with the data of 25 to 55 minutes ago,
so a map would cost about 13,000 requests a day; the reports cost one listing of the folder every 10 minutes and each new file
once (201 files and 51 MB on 2026-11-29, so about 345 requests a day), and arrive 10 to 35 minutes after the measure (the file
named 09:05:00 on 2026-11-30, published at 09:10, held measures of 08:50 and 09:00; the one named 09:27:01, published at 09:33,
measures of 09:00).

How a report is read. Each feature is one station's report: its position (``geometry``, longitude and latitude as given), its
name (``stationOrSiteName``, cut to 20 characters by BUFR), its WIGOS local identifier, the time of the report (``year`` ...
``minute``, UTC), and numbered elements (``data_000``, ``data_001``...) in the order of the BUFR sequence. The wind is the
element ``windSpeed`` (m/s) read under a ``timePeriod`` of ``-10`` minutes (the 10-minute mean), its ``windDirection`` in the
same group, and the first ``maximumWindGustSpeed`` under a ``timePeriod`` of ``-10`` after it (the gust of the 10 minutes; the
gusts of the last hour or three hours, under other periods, are not read). ``heightOfSensorAboveLocalGroundOrDeckOfMarinePlatform``
before the wind is the height of the anemometer (10 m mostly; 36 m at Berlin-Dahlem). A station that sent no wind is left out;
of two reports of one station, the newest is kept (a correction of the same time replaces the first).
"""

from __future__ import annotations

import gzip
import json
import re
from datetime import datetime, timezone
from typing import Any, Optional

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

FOLDER_URL = "https://opendata.dwd.de/weather/weather_reports/synoptic/germany/geojson/"
NETWORK = StationNetwork(source="dwd_stations", provider="DWD (Deutscher Wetterdienst)", country="DE", licence="CC BY 4.0")
_FILE = re.compile(r'href="(Z__C_EDZW_(\d{14})_bda01(?:%2C|,)synop_bufr_GER_999999_999999__MW_\d+\.geojson\.gz)"')
# The files of the last 75 minutes are read at the first look: a station reports at least every hour.
WINDOW_S = 75 * 60
# A report older than this is forgotten (the map shows an hour at most).
KEEP_S = 2 * 3600
MAX_FILE_BYTES = 8_000_000
HEIGHT = "heightOfSensorAboveLocalGroundOrDeckOfMarinePlatform"


def files_in_listing(html: str) -> list[tuple[int, str]]:
    """The report files of the folder's listing: ``(time of the file, UTC epoch seconds; name)``, oldest first."""
    found: dict[str, int] = {}
    for name, stamp in _FILE.findall(html):
        found[name] = int(datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).timestamp())
    return sorted(((at, name) for name, at in found.items()), key=lambda item: (item[0], item[1]))


def _elements(properties: dict[str, Any]) -> list[dict[str, Any]]:
    numbered = []
    for key, value in properties.items():
        if key.startswith("data_") and key[5:].isdigit() and isinstance(value, dict):
            numbered.append((int(key[5:]), value))
    return [value for _, value in sorted(numbered, key=lambda item: item[0])]


def _first(elements: list[dict[str, Any]], shortname: str) -> Any:
    return next((e.get("value") for e in elements if e.get("shortname") == shortname), None)


def _measured_utc(elements: list[dict[str, Any]]) -> Optional[int]:
    parts = [_first(elements, name) for name in ("year", "month", "day", "hour", "minute")]
    if not all(isinstance(p, int) for p in parts):
        return None
    try:
        return int(datetime(*parts, tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def wind_of(elements: list[dict[str, Any]]) -> Optional[tuple[float, Optional[float], Optional[float], Optional[float]]]:
    """``(mean m/s, direction degrees, gust m/s, anemometer height m)`` of the 10-minute group of a report, or ``None``."""
    period: Any = None
    height: Optional[float] = None
    group_start = 0
    for index, element in enumerate(elements):
        name = element.get("shortname")
        if name == "timePeriod":
            period, group_start = element.get("value"), index
        elif name == HEIGHT:
            height = optional_float(element.get("value"))
        elif name == "windSpeed" and period == -10:
            mean = optional_float(element.get("value"))
            if mean is None:
                return None
            break
    else:
        return None
    group_end = next((i for i in range(index + 1, len(elements)) if elements[i].get("shortname") == "timePeriod"), len(elements))
    degrees = next(
        (optional_float(e.get("value")) for e in elements[group_start:group_end] if e.get("shortname") == "windDirection"), None
    )
    # The gust of the same 10 minutes: in the mean's group (10-minute reports) or in the next group of period -10 (SYNOP).
    gust: Optional[float] = None
    current: Any = -10
    for element in elements[index + 1 :]:
        name = element.get("shortname")
        if name == "timePeriod":
            current = element.get("value")
            if current != -10:
                break
        elif name == "maximumWindGustSpeed":
            gust = optional_float(element.get("value"))
            break
    return mean, degrees, gust, height


def parse_reports(payload: Any) -> Readings:
    """The stations of one report file that sent a 10-minute wind, keyed ``DE-<WIGOS local identifier>``."""
    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise ValueError("DWD report file is not a GeoJSON FeatureCollection")
    readings: Readings = {}
    for feature in payload["features"]:
        if not isinstance(feature, dict) or not isinstance(feature.get("properties"), dict):
            continue
        elements = _elements(feature["properties"])
        code = str(_first(elements, "wigosLocalIdentifierCharacter") or "").strip()
        if not code:
            block, number = _first(elements, "blockNumber"), _first(elements, "stationNumber")
            code = f"{block:02d}{number:03d}" if isinstance(block, int) and isinstance(number, int) else ""
        coords = (feature.get("geometry") or {}).get("coordinates") if isinstance(feature.get("geometry"), dict) else None
        lat, lon = (None, None)
        if isinstance(coords, list) and len(coords) >= 2:
            lat, lon = position(optional_float(coords[1]), optional_float(coords[0]))
        measured = _measured_utc(elements)
        wind = wind_of(elements)
        if not code or lat is None or lon is None or measured is None or wind is None:
            continue
        mean_ms, degrees, gust_ms, height = wind
        speed = kmh(mean_ms, 3.6)
        if speed is None:
            continue
        sid = station_id(NETWORK.country, code)
        previous = readings.get(sid)
        if previous is not None and previous.measured_utc > measured:
            continue
        name = str(_first(elements, "stationOrSiteName") or "").strip() or None
        readings[sid] = StationReading(
            station_id=sid,
            measured_utc=measured,
            wind_speed_kmh=speed,
            wind_gust_kmh=kmh(gust_ms, 3.6),
            wind_from_deg=direction(degrees, speed),
            air_temp_c=None,
            humidity_pct=None,
            pressure_hpa=None,
            precip_6m_mm=None,
            lat=lat,
            lon=lon,
            name=name,
            alt_m=None,  # the position's third number is not documented: not read
            anemometer_m=height,
        )
    return readings


def _json(body: bytes) -> Any:
    raw = gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
    return json.loads(raw)


class DwdStationsCollector(StationNetworkCollector):
    """The latest 10-minute wind of the DWD's stations: the listing of the report folder, then each new file once."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="DWD 10-minute station reports (opendata.dwd.de)",
            domain="weather",
            ttl_seconds=TEN_MINUTES_S,
            timeout_seconds=30.0,
            http_client=http_client,
        )
        self._read: set[str] = set()  # the files already read
        self._stations: Readings = {}  # the newest report of each station, over the files read

    async def fetch_latest(self) -> LatestStations:
        res = await self.fetch_ex(cache_key="latest")
        return LatestStations(readings=res.value, stale=res.stale)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Readings:
        listing = await self._get(client, FOLDER_URL)
        listing.raise_for_status()
        files = files_in_listing(listing.text)
        if not files:
            raise ValueError("the DWD report folder lists no report file")
        now = clock.wall()
        for at, name in files:
            if at < now - WINDOW_S or name in self._read:
                continue
            resp = await self._get(client, FOLDER_URL + name)
            resp.raise_for_status()
            if len(resp.content) > MAX_FILE_BYTES:
                raise ValueError(f"DWD report file {name} is larger than {MAX_FILE_BYTES} bytes")
            for sid, reading in parse_reports(_json(resp.content)).items():
                previous = self._stations.get(sid)
                if previous is None or reading.measured_utc >= previous.measured_utc:
                    self._stations[sid] = reading
            self._read.add(name)
        listed = {name for _, name in files}
        self._read &= listed  # forget the files the folder no longer lists
        self._stations = {sid: r for sid, r in self._stations.items() if r.measured_utc >= now - KEEP_S}
        return dict(self._stations)
