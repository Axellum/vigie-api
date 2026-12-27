"""NOAA CO-OPS: the official tide prediction at its harmonic prediction stations, for ``GET /v1/tides`` (ADR 0073).

The same terms as the tide gauges of ``coops_sea_level`` (public domain, "may be used freely by the public", attribution
requested; https://tidesandcurrents.noaa.gov/disclaimers.html, read 2026-11-30); no quota is published. CO-OPS lists its prediction
stations in its metadata API (``https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=tidepredictions``: 3,502
on 2026-11-30, 1,260 of type ``R``, harmonic, and 2,242 of type ``S``, subordinate, whose predictions are high and low waters only).
Only the harmonic stations are read: they give a whole curve. The list is read once a week; a station's prediction is two
requests a day, for the window of ``official_tides.window``:

``https://api.tidesandcurrents.noaa.gov/api/prod/datagetter?product=predictions&station=<id>&datum=MSL&units=metric``
``&time_zone=gmt&interval=6&format=json&begin_date=<yyyyMMdd>&end_date=<yyyyMMdd>&application=vigie`` (the heights every 6 minutes,
in metres against mean sea level) and the same with ``interval=hilo`` (the high and low waters, ``type`` ``H`` and ``L``).

A station that cannot answer on mean sea level (CO-OPS answers ``{"error": {"message": ...}}``) is remembered for the day as not
covered, in CO-OPS' words.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, NamedTuple, Optional, Union

import httpx

from app import clock
from app.callers import for_everyone
from app.collectors.base import BaseCollector, Collected, optional_float
from app.collectors.official_tides import DAY_S, NotCovered, OfficialTide, until_tomorrow, window
from app.collectors.sea_level_networks import metres, position

STATIONS_URL = "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json"
PREDICTIONS_URL = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
SOURCE = "coops_tides"
DATUM = "mean sea level (NOAA CO-OPS)"
STEP_S = 360
STATION_LIST_TTL_S = 7 * DAY_S  # the list of the prediction stations changes a few times a year
MAX_BYTES = 5_000_000
KINDS = {"H": "high", "L": "low"}

Answer = Union[OfficialTide, NotCovered]


class Station(NamedTuple):
    id: str
    name: Optional[str]
    lat: float
    lon: float


def parse_stations(payload: Any) -> tuple[Station, ...]:
    """The harmonic prediction stations (type ``R``) of the metadata list, placed."""
    stations = payload.get("stations") if isinstance(payload, dict) else None
    if not isinstance(stations, list):
        raise ValueError("CO-OPS prediction station list holds no stations")
    found: list[Station] = []
    for station in stations:
        if not isinstance(station, dict) or station.get("type") != "R":
            continue
        code = str(station.get("id") or "").strip()
        lat, lon = position(optional_float(station.get("lat")), optional_float(station.get("lng")))
        if code and lat is not None and lon is not None:
            found.append(Station(code, str(station.get("name") or "").strip() or None, lat, lon))
    if not found:
        raise ValueError("CO-OPS prediction station list holds no harmonic station")
    return tuple(found)


def _utc(text: Any) -> Optional[int]:
    try:
        return int(datetime.strptime(str(text), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def error_of(payload: Any) -> Optional[str]:
    """CO-OPS' words when the answer is an error, else ``None``."""
    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        return str(payload["error"].get("message") or "error").strip()
    return None


def _rows(payload: Any) -> list[dict[str, Any]]:
    rows = payload.get("predictions") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError("CO-OPS answer holds no predictions")
    return [row for row in rows if isinstance(row, dict)]


def parse_prediction(curve: Any, hilo: Any, station: Station) -> OfficialTide:
    """The heights (``interval=6``) and the high and low waters (``interval=hilo``) of a station as one ``OfficialTide``."""
    heights: dict[int, float] = {}
    for row in _rows(curve):
        when, height = _utc(row.get("t")), metres(optional_float(row.get("v")), 1.0)
        if when is not None and height is not None:
            heights[when] = height
    if len(heights) < 2:
        raise ValueError("CO-OPS answer holds fewer than two predicted heights")
    extremes: dict[int, tuple[int, str, float]] = {}
    for row in _rows(hilo):
        when, height, kind = _utc(row.get("t")), metres(optional_float(row.get("v")), 1.0), KINDS.get(str(row.get("type")))
        if when is not None and height is not None and kind is not None:
            extremes[when] = (when, kind, height)
    return OfficialTide(
        source=SOURCE,
        place_lat=station.lat,
        place_lon=station.lon,
        station_id=station.id,
        station_name=station.name,
        datum=DATUM,
        step_s=STEP_S,
        heights=tuple(sorted(heights.items())),
        extremes=tuple(extremes[t] for t in sorted(extremes)),
    )


def _day(unix: float) -> str:
    return datetime.fromtimestamp(unix, tz=timezone.utc).strftime("%Y%m%d")


class CoopsTidesCollector(BaseCollector[Any]):
    """CO-OPS' tide prediction at its harmonic stations: the list once a week, two requests a day for each station asked."""

    reads_a_place = True
    read_weight = 2.0  # two requests a station

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=SOURCE,
            name="NOAA CO-OPS tide prediction (data API)",
            domain="tides",
            ttl_seconds=DAY_S,
            timeout_seconds=30.0,
            http_client=http_client,
        )

    async def stations(self) -> tuple[Station, ...]:
        """The harmonic prediction stations, read once a week."""
        with for_everyone():
            res = await self.fetch_ex(cache_key="stations", ttl_seconds=STATION_LIST_TTL_S, part="stations")
        return res.value

    async def prediction(self, station: Station) -> Answer:
        """The prediction of ``station`` for the window of today, or ``NotCovered`` in CO-OPS' words."""
        first, _ = window(clock.wall())
        res = await self.fetch_ex(cache_key=f"{station.id},{first}", part="prediction", station=station)
        return res.value

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Any:
        if kwargs.get("part") == "stations":
            resp = await self._get(client, STATIONS_URL, params={"type": "tidepredictions"})
            resp.raise_for_status()
            if len(resp.content) > MAX_BYTES:
                raise ValueError(f"CO-OPS answer is larger than {MAX_BYTES} bytes")
            return parse_stations(resp.json())
        now = clock.wall()
        station: Station = kwargs["station"]
        first, last = window(now)
        base = {
            "product": "predictions",
            "station": station.id,
            "datum": "MSL",
            "units": "metric",
            "time_zone": "gmt",
            "format": "json",
            "begin_date": _day(first),
            "end_date": _day(last - 1),
            "application": "vigie",
        }
        curve = await self._get(client, PREDICTIONS_URL, params={**base, "interval": "6"})
        curve.raise_for_status()
        payload = curve.json()
        reason = error_of(payload)
        if reason is not None:
            return Collected(NotCovered(SOURCE, reason), fresh_for_s=until_tomorrow(now))
        hilo = await self._get(client, PREDICTIONS_URL, params={**base, "interval": "hilo"})
        hilo.raise_for_status()
        return Collected(parse_prediction(payload, hilo.json(), station), fresh_for_s=until_tomorrow(now))
