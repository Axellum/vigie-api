"""Kartverket (the Norwegian Mapping Authority, Hydrographic Service): the official tide prediction at a position of the Norwegian
coast, for ``GET /v1/tides`` (ADR 0073).

The same API and terms as the tide gauges of ``kartverket_sea_level`` (CC BY 4.0, crediting "the Norwegian Mapping Authority,
Hydrographic Service"; no quota published, https://vannstand.kartverket.no/tideapi_en.html, read 2026-11-30). Kartverket's
communication protocol (revision of June 2025) says that "all requests for water level information for a position are based on a
model where the Norwegian coast has been divided into tidal zones", each taking the prediction of a permanent gauge "with assigned
correction factor for height and delay for time shift". Two requests a day for a position, snapped to ``SNAP_DEG``, for the window
of ``official_tides.window``:

``https://vannstand.kartverket.no/tideapi.php?tide_request=locationdata&lat=<lat>&lon=<lon>&datatype=pre&refcode=msl&interval=10``
``&tzone=0&dst=0&lang=en&fromtime=<start>&totime=<end>`` (the predicted heights, every 10 minutes, in cm against mean sea level)

and the same with ``datatype=tab`` (Kartverket's tide table: its high and low waters, ``flag="high"`` and ``flag="low"``). A
position outside every zone answers ``<error>Position outside area</error>`` (seen on 2026-11-30 for Brest): it is remembered for
the day as not covered.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Optional, Union

import httpx

from app import clock
from app.collectors.base import BaseCollector, Collected, optional_float
from app.collectors.official_tides import DAY_S, NotCovered, OfficialTide, until_tomorrow, window
from app.collectors.sea_level_networks import metres

URL = "https://vannstand.kartverket.no/tideapi.php"
SOURCE = "kartverket_tides"
DATUM = "mean sea level (Kartverket)"
SNAP_DEG = 0.01  # about a kilometre: the tidal zones are larger
STEP_S = 600
MAX_BYTES = 2_000_000

Answer = Union[OfficialTide, NotCovered]


def snap(value: float) -> float:
    """A coordinate on the grid of ``SNAP_DEG``."""
    return round(round(value / SNAP_DEG) * SNAP_DEG, 2)


def _utc(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return int(when.astimezone(timezone.utc).timestamp())


def _root(content: bytes) -> ET.Element:
    return ET.fromstring(content)


def _prediction_data(root: ET.Element) -> ET.Element:
    block = root.find("locationdata")
    if block is None:
        raise ValueError("Kartverket answer holds no locationdata")
    reference = (block.findtext("reflevelcode") or "").strip().upper()
    if reference != "MSL":
        raise ValueError(f"Kartverket answer is against {reference or 'nothing'}, not MSL")
    data = next((d for d in block.iter("data") if d.get("type") == "prediction"), None)
    if data is None or data.get("unit") != "cm":
        raise ValueError("Kartverket answer holds no prediction in cm")
    return data


def outside(content: bytes) -> Optional[str]:
    """Kartverket's words when the answer is an error (``Position outside area``), else ``None``."""
    root = _root(content)
    if root.tag == "error":
        return (root.text or "").strip() or "error"
    return None


def parse_prediction(pre: bytes, tab: bytes, lat: float, lon: float) -> OfficialTide:
    """The heights (``datatype=pre``) and the tide table (``datatype=tab``) of a position as one ``OfficialTide``."""
    pre_root = _root(pre)
    data = _prediction_data(pre_root)
    heights: dict[int, float] = {}
    for value in data.iter("waterlevel"):
        when = _utc(value.get("time"))
        height = metres(optional_float(value.get("value")), 0.01)
        if value.get("flag") == "pre" and when is not None and height is not None:
            heights[when] = height
    if len(heights) < 2:
        raise ValueError("Kartverket answer holds fewer than two predicted heights")
    extremes: dict[int, tuple[int, str, float]] = {}
    for value in _prediction_data(_root(tab)).iter("waterlevel"):
        when = _utc(value.get("time"))
        height = metres(optional_float(value.get("value")), 0.01)
        kind = value.get("flag")
        if kind in ("high", "low") and when is not None and height is not None:
            extremes[when] = (when, kind, height)
    location = pre_root.find("locationdata/location")
    station_id = station_name = note = None
    if location is not None:
        station_id = (location.get("code") or "").strip() or None
        station_name = (location.get("name") or "").strip() or None
        descr = (location.get("descr") or "").strip()
        factor, delay = location.get("factor"), location.get("delay")
        parts = [descr] if descr else []
        if factor is not None and delay is not None:
            parts.append(f"factor {factor}, delay {delay} minutes")
        quality = (data.get("qualityClass") or "").strip()
        if quality:
            parts.append(quality)
        note = "; ".join(parts) or None
    return OfficialTide(
        source=SOURCE,
        place_lat=lat,
        place_lon=lon,
        station_id=station_id,
        station_name=station_name,
        datum=DATUM,
        step_s=STEP_S,
        heights=tuple(sorted(heights.items())),
        extremes=tuple(extremes[t] for t in sorted(extremes)),
        note=note,
    )


def _time(unix: float) -> str:
    return datetime.fromtimestamp(unix, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M")


class KartverketTidesCollector(BaseCollector[Answer]):
    """Kartverket's tide prediction at a position: two requests a day for each position asked, snapped to ``SNAP_DEG``."""

    reads_a_place = True
    read_weight = 2.0  # two requests a position

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=SOURCE,
            name="Kartverket tide prediction (water level API)",
            domain="tides",
            ttl_seconds=DAY_S,
            timeout_seconds=30.0,
            http_client=http_client,
        )

    async def prediction(self, lat: float, lon: float) -> Answer:
        """The prediction at the position nearest to ``lat, lon`` on the grid, for the window of today, or ``NotCovered``."""
        now = clock.wall()
        place = (snap(lat), snap(lon))
        first, _ = window(now)
        res = await self.fetch_ex(cache_key=f"{place[0]:.2f},{place[1]:.2f},{first}", place=place)
        return res.value

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Answer]:
        now = clock.wall()
        lat, lon = kwargs["place"]
        first, last = window(now)
        base = {
            "tide_request": "locationdata",
            "lat": f"{lat:.2f}",
            "lon": f"{lon:.2f}",
            "refcode": "msl",
            "tzone": "0",
            "dst": "0",
            "lang": "en",
            "fromtime": _time(first),
            "totime": _time(last),
        }
        pre = await self._get(client, URL, params={**base, "datatype": "pre", "interval": "10"})
        pre.raise_for_status()
        if len(pre.content) > MAX_BYTES:
            raise ValueError(f"Kartverket answer is larger than {MAX_BYTES} bytes")
        reason = outside(pre.content)
        if reason is not None:
            if "outside" not in reason.lower():  # another error is not an answer about the place
                raise ValueError(f"Kartverket answered an error: {reason}")
            return Collected(NotCovered(SOURCE, reason), fresh_for_s=until_tomorrow(now))
        tab = await self._get(client, URL, params={**base, "datatype": "tab"})
        tab.raise_for_status()
        return Collected(parse_prediction(pre.content, tab.content, lat, lon), fresh_for_s=until_tomorrow(now))
