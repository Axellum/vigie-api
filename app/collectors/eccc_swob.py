"""ECCC (Environment and Climate Change Canada): the 10-minute wind of the Canadian surface weather stations, from their SWOB
observations (ADR 0065).

ECCC's open data is under the ECCC Data Servers End-use Licence, which grants the use of the information "including for commercial
purposes", acknowledging the source ("Data Source: Environment and Climate Change Canada";
https://eccc-msc.github.io/open-data/licence/readme_en/, read 2026-11-30). Its usage policy asks to contact ECCC at 86,400 requests
a day or more and to "request and retrieve only data you intend to use" (https://eccc-msc.github.io/open-data/usage-policy/readme_en/,
read 2026-11-30).

The collection ``swob-realtime`` of the MSC GeoMet OGC API (``https://api.weather.gc.ca/collections/swob-realtime/items``) holds one
record for each observation of each station. One request every 10 minutes asks the records of one instant, the last ``xx:x0`` that
is 2 minutes old, with only the properties read: at ``xx:x0`` every minute station and every station that reports each 10 minutes or
each hour answers (720 stations with a wind at 10:00 UTC on 2026-11-30, 475 KB). A station that sent the same observation twice
(``...-minute-swob.xml`` and ``...-swob.xml``) is read once.

The properties, as each record names its unit (``-uom``, read as ``km/h``):

- ``avg_wnd_spd_10m_pst10mts``: the mean wind speed at 10 m over the past 10 minutes -> ``wind_speed_kmh`` (a station without it is
  left out; a unit other than ``km/h`` is refused);
- ``max_wnd_spd_10m_pst10mts``: "the highest instantaneous wind speed no matter what the value" over the past 10 minutes (the
  SWOB-ML Product User Guide, 5.2.1, https://dd.weather.gc.ca/today/observations/doc/SWOB-ML_Product_User_Guide_v8.17_e.pdf, read
  2026-11-30; not the reported "wind gust", which has thresholds) -> ``wind_gust_kmh``;
- ``avg_wnd_dir_10m_pst10mts``: the mean direction -> ``wind_from_deg``;
- ``msc_id-value``, ``stn_nam-value`` (the name, in capitals, as ECCC writes it), ``date_tm-value`` (UTC), and the position of the
  record (longitude, latitude and elevation, as given).

The "10m" of the labels is the standard height: the same guide says the anemometer of the "Compact" stations of the 2015 PanAm
Games mesonet can stand elsewhere (about 2.5 m, or on a roof) with the same label. The answer gives no height: ``anemometer_m`` is
``None``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import Collected, optional_float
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

ITEMS_URL = "https://api.weather.gc.ca/collections/swob-realtime/items"
NETWORK = StationNetwork(source="eccc_swob", provider="ECCC (Environment and Climate Change Canada)", country="CA", licence="ECCC Data Servers End-use Licence")
SPEED, GUST, DIRECTION = "avg_wnd_spd_10m_pst10mts", "max_wnd_spd_10m_pst10mts", "avg_wnd_dir_10m_pst10mts"
PROPERTIES = ("msc_id-value", "stn_nam-value", "date_tm-value", SPEED, f"{SPEED}-uom", DIRECTION, GUST, f"{GUST}-uom")
# The records of xx:x0 are in the API within about a minute (2026-11-30): the instant asked is the last xx:x0 at least 2 minutes old.
DELAY_S = 120
LIMIT = 10_000
MAX_BYTES = 8_000_000


def instant(now_unix: float) -> int:
    """The instant asked: the last ``xx:x0`` at least ``DELAY_S`` old."""
    return int((now_unix - DELAY_S) // TEN_MINUTES_S * TEN_MINUTES_S)


def _utc(text: Any) -> Optional[int]:
    try:
        return int(datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp())
    except ValueError:
        return None


def parse_records(payload: Any) -> Readings:
    """The records of one instant: one reading per station that sent a 10-minute mean wind, keyed ``CA-<MSC id>``."""
    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise ValueError("ECCC SWOB answer is not a GeoJSON FeatureCollection")
    readings: Readings = {}
    for feature in payload["features"]:
        props = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(props, dict):
            continue
        mean = optional_float(props.get(SPEED))
        if mean is None:
            continue
        for unit_of in (SPEED, GUST):
            unit = props.get(f"{unit_of}-uom")
            if props.get(unit_of) is not None and unit != "km/h":
                raise ValueError(f"ECCC SWOB gives {unit_of} in {unit!r}, not km/h")
        code = str(props.get("msc_id-value") or "").strip()
        measured = _utc(props.get("date_tm-value"))
        geometry = feature.get("geometry")
        coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
        lat, lon = (None, None)
        if isinstance(coords, list) and len(coords) >= 2:
            lat, lon = position(optional_float(coords[1]), optional_float(coords[0]))
        speed = kmh(mean)
        if not code or measured is None or lat is None or lon is None or speed is None:
            continue
        sid = station_id(NETWORK.country, code)
        if sid in readings and readings[sid].measured_utc >= measured:
            continue  # the same observation sent twice (minute and hourly files): read once
        elevation = optional_float(coords[2]) if isinstance(coords, list) and len(coords) >= 3 else None
        readings[sid] = StationReading(
            station_id=sid,
            measured_utc=measured,
            wind_speed_kmh=speed,
            wind_gust_kmh=kmh(optional_float(props.get(GUST))),
            wind_from_deg=direction(optional_float(props.get(DIRECTION)), speed),
            air_temp_c=None,
            humidity_pct=None,
            pressure_hpa=None,
            precip_6m_mm=None,
            lat=lat,
            lon=lon,
            name=str(props.get("stn_nam-value") or "").strip() or None,
            alt_m=None if elevation is None else int(round(elevation)),
        )
    return readings


class EcccSwobCollector(StationNetworkCollector):
    """The 10-minute wind of ECCC's surface weather stations: the SWOB records of one instant, every 10 minutes."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="ECCC SWOB surface weather observations (MSC GeoMet OGC API)",
            domain="weather",
            ttl_seconds=TEN_MINUTES_S,
            timeout_seconds=30.0,
            http_client=http_client,
        )

    async def fetch_latest(self) -> LatestStations:
        res = await self.fetch_ex(cache_key="latest")
        return LatestStations(readings=res.value, stale=res.stale)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Any:
        now = clock.wall()
        at = instant(now)
        params = {
            "f": "json",
            "limit": str(LIMIT),
            "datetime": datetime.fromtimestamp(at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "properties": ",".join(PROPERTIES),
        }
        resp = await self._get(client, ITEMS_URL, params=params)
        resp.raise_for_status()
        if len(resp.content) > MAX_BYTES:
            raise ValueError(f"ECCC SWOB answer is larger than {MAX_BYTES} bytes")
        readings = parse_records(resp.json())
        # asked again once the next xx:x0 is DELAY_S old
        return Collected(readings, fresh_for_s=max(60.0, at + TEN_MINUTES_S + DELAY_S - now))
