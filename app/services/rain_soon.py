"""The rain soon at many places (``GET /v1/rain/soon``, ADR 0063): when the rain of the next minutes starts and stops.

Each place is read with the collectors of ``rain_nowcast`` of ``GET /v1/point``: Météo-France PIAF through the vigie-meteo gateway
in metropolitan France and Corsica (``MeteoGatewayRainCollector.rain_next_hour``), Météo-France's radar extended by the gateway in
Martinique and Guadeloupe (``RadarHalfHourCollector.rain_next_half_hour``). Same cells (0.01 degree), same caches, same budget
(``meteofrance_piaf`` in ``app/collectors/budget.py``): a place asked by ``/v1/point`` in the last minutes costs nothing, and no
weather provider is asked. A place the sources cannot give now is ``unknown``, never dry.

What Vigie adds is only read from the steps, and named in ``derived``: whether the current step is wet, when the first wet step
ahead starts, and when that run of wet steps ends.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Optional

from app.attribution import RAIN_PIAF, RAIN_RADAR_HALF_HOUR, credit_text, merge_credits
from app.collectors.meteo_gateway import MeteoGatewayRainCollector, in_piaf_box
from app.collectors.radar_half_hour import RadarHalfHourCollector, island_of
from app.models.rain_soon import RainSoonPlace, RainSoonResponse

STEP_S = 300
# A 5-minute step above this rate (mm/h) is wet: alone it makes its quarter of an hour at least 0.06 mm once rounded to 0.01 mm
# as ``quarter_hour_amounts`` does (0.7 / 12 = 0.058), above the 0.05 mm threshold of ``rain_expected_60m``
# (``aggregator.rain_nowcast_of``). So a wet step is never in a quarter of an hour that ``/v1/point`` calls dry (0.6 was not
# enough: 0.61 / 12 rounds to 0.05, which is not "rain"); a drizzle spread over a quarter of an hour can be "rain expected" there
# with no wet step here.
WET_RATE_MM_H = 0.7
CONCURRENCY = 16
TIMEOUT_S = 10.0

DERIVED = ["wet_now", "rain_starts_utc", "rain_ends_utc", "max_mm_h"]
NOTE = (
    "The rain of the next minutes at each place, every 5 minutes: Météo-France PIAF over metropolitan France and Corsica (60 minutes), "
    "Météo-France's radar extended by Vigie in Martinique and Guadeloupe (30 minutes). A forecast, not a measure and not an official "
    "warning; when the rain starts and stops is calculated by Vigie from the steps. Not for safety."
)


@dataclass(frozen=True)
class SoonReading:
    """What Vigie reads in the steps of one place at one time."""

    wet_now: Optional[bool]
    rain_starts_utc: Optional[int]
    rain_ends_utc: Optional[int]
    max_mm_h: Optional[float]


def read_steps(start_utc: int, rates: Sequence[float], now_s: float, wet_rate_mm_h: float = WET_RATE_MM_H) -> SoonReading:
    """The rain soon in 5-minute ``rates`` (mm/h) whose first step starts at ``start_utc``, read at ``now_s``.

    The steps already over are left out. ``wet_now`` is the step holding ``now_s`` (``None`` when ``now_s`` is before the first step
    or after the last); ``rain_starts_utc`` the start of the first wet step not yet over; ``rain_ends_utc`` the start of the first dry
    step after it, ``None`` when the rain lasts to the end of the steps."""
    end_utc = start_utc + STEP_S * len(rates)
    if not rates or now_s >= end_utc:
        return SoonReading(None, None, None, None)
    first = max(0, int((now_s - start_utc) // STEP_S))
    wet = [rate > wet_rate_mm_h for rate in rates]
    wet_now = wet[first] if now_s >= start_utc else None
    ahead = rates[first:]
    max_mm_h = round(max(ahead), 2)
    starts = next((i for i in range(first, len(rates)) if wet[i]), None)
    if starts is None:
        return SoonReading(wet_now, None, None, max_mm_h)
    ends = next((i for i in range(starts + 1, len(rates)) if not wet[i]), None)
    return SoonReading(
        wet_now,
        start_utc + STEP_S * starts,
        None if ends is None else start_utc + STEP_S * ends,
        max_mm_h,
    )


async def _read_place(
    lat: float,
    lon: float,
    now_s: float,
    piaf: Optional[MeteoGatewayRainCollector],
    radar: Optional[RadarHalfHourCollector],
) -> RainSoonPlace:
    place = {"lat": round(lat, 4), "lon": round(lon, 4)}
    if island_of(lat, lon) is not None:
        half_hour = None if radar is None else await radar.rain_next_half_hour(lat, lon)
        if half_hour is None:
            return RainSoonPlace(**place, status="unknown")
        source, start_utc, rates = "meteofrance_radar_nowcast", half_hour.start_utc, half_hour.mm_h
    elif in_piaf_box(lat, lon):
        hour = None if piaf is None else await piaf.rain_next_hour(lat, lon)
        if hour is None:
            return RainSoonPlace(**place, status="unknown")
        source, start_utc, rates = "meteofrance_piaf", hour.start_utc, hour.mm_h
    else:
        return RainSoonPlace(**place, status="outside")
    reading = read_steps(start_utc, rates, now_s)
    if reading.max_mm_h is None:  # every step is over: nothing ahead was read
        return RainSoonPlace(**place, status="unknown")
    return RainSoonPlace(
        **place,
        status="ok",
        source=source,  # type: ignore[arg-type]
        start_utc=start_utc,
        interval_minutes=STEP_S // 60,
        horizon_minutes=STEP_S * len(rates) // 60,
        rate_5m_mm_h=list(rates),
        max_mm_h=reading.max_mm_h,
        wet_now=reading.wet_now,
        rain_starts_utc=reading.rain_starts_utc,
        rain_ends_utc=reading.rain_ends_utc,
    )


async def build_rain_soon(
    places: Sequence[tuple[float, float]],
    now_s: float,
    piaf: Optional[MeteoGatewayRainCollector],
    radar: Optional[RadarHalfHourCollector],
) -> RainSoonResponse:
    """The rain soon at each place, in the order asked. At most ``CONCURRENCY`` places are read at a time; a place whose reading
    fails or takes longer than ``TIMEOUT_S`` is ``unknown``, never another's."""
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async def read(lat: float, lon: float) -> RainSoonPlace:
        async with semaphore:
            try:
                return await asyncio.wait_for(_read_place(lat, lon, now_s, piaf, radar), timeout=TIMEOUT_S)
            except Exception:
                return RainSoonPlace(lat=round(lat, 4), lon=round(lon, 4), status="unknown")

    out = list(await asyncio.gather(*(read(lat, lon) for lat, lon in places)))
    credits = []
    if any(p.source == "meteofrance_piaf" for p in out):
        credits.append(credit_text(*RAIN_PIAF))
    if any(p.source == "meteofrance_radar_nowcast" for p in out):
        credits.append(credit_text(*RAIN_RADAR_HALF_HOUR))
    return RainSoonResponse(
        generated_utc=int(now_s),
        count=len(out),
        wet_rate_mm_h=WET_RATE_MM_H,
        places=out,
        derived=DERIVED,
        note=NOTE,
        attribution=merge_credits(*credits) if credits else None,
    )
