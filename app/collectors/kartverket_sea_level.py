"""Kartverket (the Norwegian Mapping Authority, Hydrographic Service): the latest sea level measured by the permanent tide gauges
of Norway, and its predicted tide for the same time (ADR 0072).

Kartverket's water level API is "open for everybody and does not require registration, but the Norwegian Mapping Authority,
Hydrographic Service must be credited"; its data is under **CC BY 4.0**
(https://kartverket.no/en/api-and-data/tidal-and-water-level-data, read 2026-11-30). It publishes no quota: it asks not to "abuse
the API by excessive polling of data" and says it "should be able to handle about 20 requests per second, but remember that you
share this resource with all other users" (https://vannstand.kartverket.no/tideapi_en.html, read 2026-11-30). One request every
10 minutes answers every permanent gauge, with its name and position (the communication protocol, revision of June 2025, linked
from that page: "If empty or not given, data from all public stations is returned"):

``https://vannstand.kartverket.no/tideapi.php?tide_request=stationdata&datatype=all&refcode=msl&interval=10&tzone=0&lang=en``
``&fromtime=<40 minutes ago>&totime=<now>``

``refcode=msl`` gives every level against mean sea level, in cm; ``tzone=0`` gives the times in UTC. Each gauge answers its
observations (``flag="obs"``) and its tidal predictions (``flag="pre"``), every 10 minutes (33 gauges on 2026-11-30, 32 with an
observation; Kaupanger's "may be delayed", its service message says). The latest observed time of each gauge is kept, with the
prediction of the same time when the answer holds one.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import optional_float
from app.collectors.sea_level_networks import (
    TEN_MINUTES_S,
    GaugeReading,
    LatestGauges,
    SeaLevelNetwork,
    SeaLevelNetworkCollector,
    gauge_id,
    metres,
    position,
)

URL = "https://vannstand.kartverket.no/tideapi.php"
NETWORK = SeaLevelNetwork(
    source="kartverket_sea_level",
    provider="Kartverket (Norwegian Mapping Authority, Hydrographic Service)",
    country="NO",
    licence="CC BY 4.0",
    datum="mean sea level (Kartverket)",
)
LOOK_BACK_S = 40 * 60  # the four latest 10-minute times: a gauge a little late still answers
MAX_BYTES = 1_000_000
UNIT = "cm"
REFERENCE = "MSL"

Readings = dict[str, GaugeReading]


def _utc(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:  # asked with tzone=0: a time without an offset is not what was asked
        return None
    return int(when.astimezone(timezone.utc).timestamp())


def _levels(data: ET.Element, flag: str) -> dict[int, float]:
    """``{time: cm}`` of the values of one ``<data>`` block that carry ``flag``."""
    if data.get("unit") != UNIT or (data.get("reflevelcode") or "").upper() != REFERENCE:
        raise ValueError(f"Kartverket answer is in {data.get('unit')} against {data.get('reflevelcode')}, not {UNIT} against {REFERENCE}")
    levels: dict[int, float] = {}
    for value in data.iter("waterlevel"):
        if value.get("flag") != flag:
            continue
        when = _utc(value.get("time"))
        cm = optional_float(value.get("value"))
        if when is not None and cm is not None:
            levels[when] = cm
    return levels


def parse_stationdata(content: bytes) -> Readings:
    """The latest observed level of each gauge of the answer, keyed ``NO-<code>``, with the prediction of the same time."""
    root = ET.fromstring(content)
    block = root.find("stationdata")
    if block is None:
        raise ValueError("Kartverket answer holds no stationdata")
    readings: Readings = {}
    for location in block.iter("location"):
        code = (location.get("code") or "").strip()
        lat, lon = position(optional_float(location.get("latitude")), optional_float(location.get("longitude")))
        if not code or lat is None or lon is None:
            continue
        observed: dict[int, float] = {}
        predicted: dict[int, float] = {}
        for data in location.iter("data"):
            if data.get("type") == "observation":
                observed.update(_levels(data, "obs"))
            elif data.get("type") == "prediction":
                predicted.update(_levels(data, "pre"))
        if not observed:
            continue
        when = max(observed)
        level = metres(observed[when], 0.01)
        if level is None:
            continue
        gid = gauge_id(NETWORK.country, code)
        readings[gid] = GaugeReading(
            gauge_id=gid,
            measured_utc=when,
            level_m=level,
            lat=lat,
            lon=lon,
            name=(location.get("name") or "").strip() or None,
            predicted_m=metres(predicted.get(when), 0.01),
        )
    return readings


def _time(now_unix: float) -> str:
    return datetime.fromtimestamp(now_unix, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M")


class KartverketSeaLevelCollector(SeaLevelNetworkCollector):
    """The latest sea level of Kartverket's permanent tide gauges, with its prediction: one request every 10 minutes."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="Kartverket sea level of the permanent tide gauges (water level API)",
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
            "tide_request": "stationdata",
            "datatype": "all",
            "refcode": "msl",
            "interval": "10",
            "tzone": "0",
            "lang": "en",
            "fromtime": _time(now - LOOK_BACK_S),
            "totime": _time(now),
        }
        resp = await self._get(client, URL, params=params)
        resp.raise_for_status()
        if len(resp.content) > MAX_BYTES:
            raise ValueError(f"Kartverket answer is larger than {MAX_BYTES} bytes")
        return parse_stationdata(resp.content)
