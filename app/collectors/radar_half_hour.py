"""The rain of the next half hour in Martinique and Guadeloupe: Météo-France's radar extended by a vigie-meteo gateway (ADR 0050).

The Antilles have no PIAF (Météo-France's nowcast covers metropolitan France only) and the model of the islands, AROME-OM, gives
hourly rain: this API had no rain for the next minutes there. The gateway (``Axellum/vigie-meteo``) keeps the 5-minute images of
Météo-France's ANTILLES radar mosaic, measures how the showers of each island moved over the last 30 minutes, and moves the latest
image along that motion: ``GET /v1/radar/antilles/nowcast?lat=&lon=``. Read on 2026-11-28 from the gateway's code:

- the answer is ``{"area", "island", "radar_time", "interval_minutes": 5, "horizon_minutes": 30, "min_mm_h": 0.5, "steps":
  [{"start", "end", "mm_h"}], "motion", "source_model": "vigie-radar-extrapolation", "attribution"}``;
- ``radar_time`` is the end of the 5 minutes of rain of the latest image, the start of the first step; six steps of 5 minutes,
  ``mm_h`` 0 under 0.5 mm/h, ``null`` where the radars do not see the point;
- 404 for a point outside the islands or an area the gateway does not extend, 503 without an image of the last 15 minutes.

The method was measured on 11 hours of images of both islands before it was written into the gateway (its own repository
says how); nothing is announced beyond 30 minutes, the half hour the measures support. A half hour with a step unknown is unknown
as a whole, never completed. Without ``VIGIE_METEO_GATEWAY_URL``, or with ``VIGIE_METEO_GATEWAY_OVERSEAS=0``, there is no collector.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import SELF_HOSTED_CONNECTION, BaseCollector
from app.collectors.grid import DEFAULT_RAIN_NOWCAST_GRID_DEG, coord_str, snap_to_grid

PROVIDER_ID = "meteofrance_radar_nowcast"
SOURCE_MODEL = "vigie-radar-extrapolation"
TTL_SECONDS = 120  # a new radar image every 5 minutes; the gateway lets its answer be kept 60 seconds
STEP_S = 300
STEPS = 6  # 30 minutes
HORIZON_MINUTES = STEPS * STEP_S // 60
# The newest the gateway extends is at most 15 minutes old; a copy kept by this API (or served when the gateway fails) is
# dropped once its first step is more than 20 minutes old: at least 10 minutes of it are still ahead.
MAX_AGE_S = 1200
MAX_MM_H = 500.0  # above this a value is not rain
# The islands the gateway extends the radar over (south, north, west, east), as its ``app/radar_nowcast.py`` drew them on
# 2026-11-28: Martinique; Guadeloupe with Marie-Galante, les Saintes and la Désirade. The gateway takes 0.05 degree around each
# box; this API asks within 0.04 of it, so that a point moved to its cell of the grid (0.005 degree at most) is still served.
ISLANDS: tuple[tuple[str, tuple[float, float, float, float]], ...] = (
    ("martinique", (14.375, 14.9, -61.25, -60.8)),
    ("guadeloupe", (15.825, 16.525, -61.825, -60.975)),
)
MARGIN_DEG = 0.04


def island_of(lat: float, lon: float) -> Optional[str]:
    """The island whose rain the gateway extends around the point, else ``None`` (the gateway is not asked)."""
    for name, (south, north, west, east) in ISLANDS:
        if south - MARGIN_DEG <= lat <= north + MARGIN_DEG and west - MARGIN_DEG <= lon <= east + MARGIN_DEG:
            return name
    return None


@dataclass(frozen=True)
class RadarSteps:
    """The six 5-minute rates of one answer of the gateway: ``mm_h[i]`` from ``start_utc + i * 300``, ``None`` where the radars
    do not see the point."""

    start_utc: int
    mm_h: tuple[Optional[float], ...]


@dataclass(frozen=True)
class HalfHourOfRain:
    """The rain of the next half hour at a point: six 5-minute rates (mm/h), the first from ``start_utc`` (the end of the
    latest radar image)."""

    start_utc: int
    mm_h: list[float]


def _epoch(value: Any) -> int:
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError("time without a time zone")
    return int(moment.timestamp())


def parse_radar_nowcast(payload: Any) -> RadarSteps:
    """The steps of an answer of the gateway. ``ValueError`` when it is not the radar extended by the gateway, or a step
    cannot be read (other steps, other lengths, a rate out of range)."""
    if not isinstance(payload, dict):
        raise ValueError("gateway answer is not an object")
    model = payload.get("source_model")
    if model != SOURCE_MODEL:
        raise ValueError(f"gateway answer is not the extended radar (source_model={str(model)[:40]!r})")
    if payload.get("interval_minutes") != STEP_S // 60:
        raise ValueError("gateway steps are not 5 minutes long")
    start = _epoch(payload.get("radar_time"))
    steps = payload.get("steps")
    if not isinstance(steps, list) or len(steps) != STEPS:
        raise ValueError("gateway answer without six steps")
    rates: list[Optional[float]] = []
    for index, item in enumerate(steps):
        if not isinstance(item, dict):
            raise ValueError("gateway step is not an object")
        if _epoch(item.get("start")) != start + index * STEP_S or _epoch(item.get("end")) != start + (index + 1) * STEP_S:
            raise ValueError("gateway steps do not follow the radar time")
        rate = item.get("mm_h")
        if rate is None:
            rates.append(None)
            continue
        if isinstance(rate, bool) or not isinstance(rate, (int, float)):
            raise ValueError("gateway step with a rain rate that is not a number")
        rate = float(rate)
        if not math.isfinite(rate) or rate < 0.0 or rate > MAX_MM_H:
            raise ValueError("gateway step with a rain rate out of range")
        rates.append(round(rate, 2))
    return RadarSteps(start_utc=start, mm_h=tuple(rates))


def quarter_hour_amounts(rates: list[float]) -> list[float]:
    """Two 15-minute amounts (mm) from six 5-minute rates (mm/h): each rate lasts 5 minutes, 1/12 of an hour."""
    return [round(sum(rates[i : i + 3]) / 12.0, 2) for i in range(0, len(rates), 3)]


class RadarHalfHourCollector(BaseCollector[RadarSteps]):
    """The extended radar of a point through the gateway, cached per cell of the rain grid (0.01 degree,
    ``VIGIE_GRID_RAIN_NOWCAST_DEG``, the grid of PIAF)."""

    reads_a_place = True
    read_weight = 1.0

    def __init__(
        self,
        base_url: str,
        grid_deg: float = DEFAULT_RAIN_NOWCAST_GRID_DEG,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(
            provider_id=PROVIDER_ID,
            name="Météo-France radar extended by Vigie, rain of the next half hour in the Antilles (vigie-meteo gateway)",
            domain="weather",
            ttl_seconds=TTL_SECONDS,
            failure_threshold=3,
            recovery_timeout_seconds=120,
            timeout_seconds=8.0,
            http_client=http_client,
            connection=SELF_HOSTED_CONNECTION,
        )
        self.base_url = base_url.rstrip("/")
        self.grid_deg = grid_deg

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> RadarSteps:
        kwargs.pop("previous", None)
        lat, lon = float(kwargs["lat"]), float(kwargs["lon"])
        response = await self._get(
            client, f"{self.base_url}/v1/radar/antilles/nowcast", params={"lat": coord_str(lat), "lon": coord_str(lon)}
        )
        response.raise_for_status()
        return parse_radar_nowcast(response.json())

    async def rain_next_half_hour(self, lat: float, lon: float) -> Optional[HalfHourOfRain]:
        """Six 5-minute rates (mm/h) from the end of the latest radar image, or ``None`` (outside the islands, gateway down,
        image too old, a step the radars do not see)."""
        if island_of(lat, lon) is None:
            return None
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        try:
            steps = await self.fetch(f"radar-half-hour:{coord_str(s_lat)},{coord_str(s_lon)}", lat=s_lat, lon=s_lon)
        except Exception:
            return None
        if clock.wall() - steps.start_utc > MAX_AGE_S or any(rate is None for rate in steps.mm_h):
            return None
        return HalfHourOfRain(start_utc=steps.start_utc, mm_h=[float(rate) for rate in steps.mm_h])  # type: ignore[arg-type]
