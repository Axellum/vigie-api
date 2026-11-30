"""FMI (Finnish Meteorological Institute): the latest sea level measured by the tide gauges of Finland (ADR 0072).

FMI's open data is under **CC BY 4.0** (https://en.ilmatieteenlaitos.fi/open-data-licence, read 2026-11-30). Its download service
allows "20000 requests per day" and "600 requests per 5 minutes" (https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services,
read 2026-11-30); this collector shares that quota with FMI's weather stations (``fmi_stations``). One request every 10 minutes
answers the 14 tide gauges, with their name and position:

``https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature&storedquery_id=fmi::observations::mareograph::instant::multipointcoverage``
``&parameters=WATLEV&timestep=10&starttime=<30 minutes ago>&endtime=<now>``

The stored query is described by FMI as "Sea level and temperature observations from 14 locations. Time step is 1 minute."; it
refuses a request without ``endtime`` ("The start time is later than the end time", 2026-11-30). ``WATLEV`` is "Water level", in mm,
an instant value (``https://opendata.fmi.fi/meta?observableProperty=observation&param=WATLEV``, read 2026-11-30). FMI's guidance
says its sea level is "referred to the theoretical mean water (= theoretical mean sea level) or N2000-system"
(https://en.ilmatieteenlaitos.fi/guidance-to-observations, read 2026-11-30); the N2000 one is the parameter named
``WLEVN2K_PT1S_INSTANT``, so ``WATLEV`` is read as the level against the theoretical mean water, which FMI describes as "an estimate
for the long-term expectation value of sea level, made for practical purposes" (https://en.ilmatieteenlaitos.fi/sea-level-height-systems,
read 2026-11-30). ``NaN`` is a value the gauge did not send. The latest time with a level of each gauge is kept.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import optional_float
from app.collectors.fmi_stations import NS, WFS_URL, _number, _pos, _stations
from app.collectors.sea_level_networks import (
    TEN_MINUTES_S,
    GaugeReading,
    LatestGauges,
    SeaLevelNetwork,
    SeaLevelNetworkCollector,
    gauge_id,
    metres,
)

NETWORK = SeaLevelNetwork(
    source="fmi_sea_level",
    provider="FMI (Finnish Meteorological Institute)",
    country="FI",
    licence="CC BY 4.0",
    datum="theoretical mean water (FMI)",
)
STORED_QUERY = "fmi::observations::mareograph::instant::multipointcoverage"
PARAMETER = "WATLEV"
LOOK_BACK_S = 30 * 60  # the three latest 10-minute times: a gauge a little late still answers
MAX_BYTES = 1_000_000

Readings = dict[str, GaugeReading]


def parse_coverage(content: bytes) -> Readings:
    """The latest level of each gauge of the answer, keyed ``FI-<fmisid>``."""
    root = ET.fromstring(content)
    fields = [f.get("name") for f in root.iter(f"{{{NS['swe']}}}field")]
    if fields != [PARAMETER]:
        raise ValueError(f"FMI answer has the fields {fields}, not {[PARAMETER]}")
    positions = (root.findtext(".//gmlcov:positions", None, NS) or "").split()
    values = (root.findtext(".//gml:doubleOrNilReasonTupleList", None, NS) or "").split()
    if not positions or len(positions) % 3 or len(values) != len(positions) // 3:
        raise ValueError("FMI answer has no coverage, or its positions and values do not match")
    gauges = _stations(root)
    readings: Readings = {}
    for index, text in enumerate(values):
        where = _pos(f"{positions[3 * index]} {positions[3 * index + 1]}")
        measured = optional_float(positions[3 * index + 2])
        gauge = gauges.get(where) if where is not None else None
        level = metres(_number(text), 0.001)
        if gauge is None or measured is None or level is None:
            continue
        gid = gauge_id(NETWORK.country, gauge.fmisid)
        previous = readings.get(gid)
        if previous is not None and previous.measured_utc >= int(measured):
            continue
        readings[gid] = GaugeReading(
            gauge_id=gid,
            measured_utc=int(measured),
            level_m=level,
            lat=gauge.lat,
            lon=gauge.lon,
            name=gauge.name,
        )
    return readings


def _iso(now_unix: float) -> str:
    return datetime.fromtimestamp(now_unix, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")


class FmiSeaLevelCollector(SeaLevelNetworkCollector):
    """The latest sea level of FMI's tide gauges: one request for every gauge every 10 minutes."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="FMI sea level of the tide gauges (open data WFS)",
            domain="tides",
            ttl_seconds=TEN_MINUTES_S,
            timeout_seconds=30.0,
            http_client=http_client,
        )

    async def fetch_latest(self) -> LatestGauges:
        res = await self.fetch_ex(cache_key="latest")
        return LatestGauges(readings=res.value, stale=res.stale)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Readings:
        now = clock.wall()
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "getFeature",
            "storedquery_id": STORED_QUERY,
            "parameters": PARAMETER,
            "timestep": "10",
            "starttime": _iso(now - LOOK_BACK_S),
            "endtime": _iso(now),
        }
        resp = await self._get(client, WFS_URL, params=params)
        resp.raise_for_status()
        if len(resp.content) > MAX_BYTES:
            raise ValueError(f"FMI answer is larger than {MAX_BYTES} bytes")
        return parse_coverage(resp.content)
