"""DMI (Danish Meteorological Institute): the latest sea level measured by the tide gauges of Denmark (ADR 0072).

DMI's open data is under **CC BY 4.0**, commercial use included (https://www.dmi.dk/friedata/dokumentation/terms-of-use, read
2026-11-30); its API needs no key, and its fair use allows "500 requests per 5 seconds"
(https://www.dmi.dk/friedata/dokumentation/faq, read 2026-11-30). Every 10 minutes, for every gauge at once:

- ``/v2/oceanObs/collections/observation/items?parameterId=sealev_dvr&datetime=<30 minutes ago>/..`` and the same for
  ``sea_reg``, about 40 KB and 120 KB;
- ``/v2/oceanObs/collections/station/items?status=Active&datetime=<now>``, once a day: the name, the position and the owner of each
  gauge, of the version of each gauge valid now.

The parameters, as DMI's documentation defines them (https://www.dmi.dk/friedata/dokumentation/oceanographic-observations-data,
read 2026-11-30), in cm, every 10 minutes:

- ``sealev_dvr``: "Sea level relative to DVR90 (Danish Vertical Reference 1990)", recommended for DMI's stations after 1997:
  read first;
- ``sea_reg``: "Sea level registration", recommended for the data of the Coastal Authority, which "is measured in DVR90". Read
  for a gauge that sent no ``sealev_dvr``, when its owner is the Coastal Authority or DMI (where a DMI gauge sends both, they were
  equal at 178 of 183 times and 1 cm apart at the 5 others, on 2026-11-30). A gauge of another owner (harbours and municipalities)
  is left out: DMI does not say the reference of its levels.

A gauge the list does not hold is placed where its observation says and has no name; only its ``sealev_dvr`` is read.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, NamedTuple, Optional

import httpx

from app import clock
from app.collectors.base import Collected, optional_float
from app.collectors.sea_level_networks import (
    GAUGE_LIST_TTL_S,
    TEN_MINUTES_S,
    GaugeReading,
    LatestGauges,
    SeaLevelNetwork,
    SeaLevelNetworkCollector,
    gauge_id,
    metres,
    position,
)

OBSERVATIONS_URL = "https://opendataapi.dmi.dk/v2/oceanObs/collections/observation/items"
STATIONS_URL = "https://opendataapi.dmi.dk/v2/oceanObs/collections/station/items"
NETWORK = SeaLevelNetwork(
    source="dmi_sea_level",
    provider="DMI (Danish Meteorological Institute)",
    country="DK",
    licence="CC BY 4.0",
    datum="DVR90",
)
PARAMETERS = ("sealev_dvr", "sea_reg")
# The owners whose ``sea_reg`` DMI says (or was seen) to be in DVR90.
SEA_REG_OWNERS = frozenset({"DMI", "Kystdirektoratet / Coastal Authority"})
LOOK_BACK_S = 30 * 60  # a gauge a little late still answers
# The observations of xx:x0 are in the API less than a minute later (2026-11-30): asked again from xx:x1.
PUBLISHED_AT_S = 60
LIMIT = 10_000  # about 400 values of ``sea_reg`` in 30 minutes


class Gauge(NamedTuple):
    name: Optional[str]
    lat: Optional[float]
    lon: Optional[float]
    owner: Optional[str]


Readings = dict[str, GaugeReading]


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


def parse_stations(payload: Any) -> dict[str, Gauge]:
    """The gauges valid now: ``{stationId: Gauge}`` (the newest version of a gauge that the answer holds twice)."""
    gauges: dict[str, tuple[str, Gauge]] = {}
    for feature in _features(payload, "station"):
        props = feature["properties"]
        code = str(props.get("stationId") or "").strip()
        if not code:
            continue
        lat, lon = _point(feature)
        name = str(props.get("name") or "").strip() or None
        owner = str(props.get("owner") or "").strip() or None
        since = str(props.get("validFrom") or "")
        if code not in gauges or since >= gauges[code][0]:
            gauges[code] = (since, Gauge(name, lat, lon, owner))
    if not gauges:
        raise ValueError("DMI station list holds no gauge")
    return {code: gauge for code, (_, gauge) in gauges.items()}


def _newest(payload: Any, parameter: str) -> dict[str, tuple[int, float, dict[str, Any]]]:
    """``{stationId: (observed, value, feature)}``, the newest observation of each gauge for one parameter."""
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


def parse_observations(answers: dict[str, Any], gauges: dict[str, Gauge]) -> Readings:
    """The two answers (by parameter) as one reading per gauge, keyed ``DK-<id>``: ``sealev_dvr`` first, else ``sea_reg`` of a
    gauge of DMI or the Coastal Authority."""
    newest = {
        code: value
        for code, value in _newest(answers["sea_reg"], "sea_reg").items()
        if code in gauges and gauges[code].owner in SEA_REG_OWNERS
    }
    newest.update(_newest(answers["sealev_dvr"], "sealev_dvr"))
    readings: Readings = {}
    for code, (observed, cm, feature) in newest.items():
        gauge = gauges.get(code)
        lat, lon = (gauge.lat, gauge.lon) if gauge is not None and gauge.lat is not None else _point(feature)
        level = metres(cm, 0.01)
        if level is None or lat is None or lon is None:
            continue
        gid = gauge_id(NETWORK.country, code)
        readings[gid] = GaugeReading(
            gauge_id=gid,
            measured_utc=observed,
            level_m=level,
            lat=lat,
            lon=lon,
            name=gauge.name if gauge is not None else None,
        )
    return readings


def seconds_to_next_observation(now_unix: float) -> float:
    """Seconds until the next ``xx:x1``, when the observations of ``xx:x0`` are in the API (at least a minute)."""
    return max(60.0, (PUBLISHED_AT_S - now_unix % TEN_MINUTES_S) % TEN_MINUTES_S)


def _iso(now_unix: float) -> str:
    return datetime.fromtimestamp(now_unix, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class DmiSeaLevelCollector(SeaLevelNetworkCollector):
    """The latest sea level of DMI's tide gauges: two filtered requests every 10 minutes, the list of the gauges once a day."""

    network = NETWORK

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="DMI sea level of the tide gauges (oceanObs API)",
            domain="tides",
            ttl_seconds=TEN_MINUTES_S,
            timeout_seconds=20.0,
            http_client=http_client,
        )

    async def fetch_latest(self) -> LatestGauges:
        gauges = await self.fetch_ex(cache_key="stations", ttl_seconds=GAUGE_LIST_TTL_S, part="stations")
        current = await self.fetch_ex(cache_key="current", part="current", gauges=gauges.value)
        return LatestGauges(readings=current.value, stale=gauges.stale or current.stale)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Any:
        now = clock.wall()
        if kwargs.get("part") == "stations":
            params = {"status": "Active", "datetime": _iso(now), "limit": "10000"}
            resp = await self._get(client, STATIONS_URL, params=params)
            resp.raise_for_status()
            return parse_stations(resp.json())
        answers: dict[str, Any] = {}
        for parameter in PARAMETERS:
            params = {"parameterId": parameter, "datetime": f"{_iso(now - LOOK_BACK_S)}/..", "limit": str(LIMIT)}
            resp = await self._get(client, OBSERVATIONS_URL, params=params)
            resp.raise_for_status()
            answers[parameter] = resp.json()
        readings = parse_observations(answers, kwargs["gauges"])
        return Collected(readings, fresh_for_s=seconds_to_next_observation(now))
