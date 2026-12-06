"""The gusts and hail soon at many places (``GET /v1/gusts-hail/soon``, ADR 0075): the strong gusts and the hail of the next hours.

Each place is read with the collector of ``short_term`` of ``GET /v1/point``: Météo-France's AROME-PI model through the vigie-meteo gateway,
in metropolitan France and Corsica (``MeteoFranceShortTermCollector.raw_steps``). Same cells (0.05 degree), same cache (5 minutes), same
budget (``meteofrance_shortterm`` in ``app/collectors/budget.py``): a place asked by ``/v1/point`` in the last minutes costs nothing, and
Météo-France is never asked (the gateway reads each run once). A place the gateway cannot give now is ``unknown``, never calm.

The answer gives the steps as they are, with no threshold of its own on the gusts: the engine of the alerts compares them with the threshold
each person chose. What Vigie adds is only read from the steps, and named in ``derived``: the strongest gust and when it comes, the hail
level (Météo-France's thresholds, as ``short_term`` reads them) and when the first hail comes.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Optional

from app.attribution import credit_text, merge_credits
from app.collectors.meteo_gateway import in_piaf_box
from app.collectors.meteofrance_shortterm import (
    HAIL_KG_M2,
    HAIL_SMALL_KG_M2,
    PROVIDER_ID,
    STEP_S,
    MeteoFranceShortTermCollector,
)
from app.models.gust_hail_soon import GustHailSoonPlace, GustHailSoonResponse

CONCURRENCY = 16
TIMEOUT_S = 10.0

DERIVED = ["gust_max_kmh", "gust_max_at_utc", "hail_level", "hail_max_kg_m2", "hail_first_at_utc", "horizon_minutes"]
NOTE = (
    "The strongest gust, the hail diagnostic and optional 15-minute precipitation (`rain_mm`, mean of the block) of each 15 minutes of the "
    "next hours (up to 6) at each place, from Météo-France's AROME-PI model (metropolitan France and Corsica), gusts and hail the worst of "
    "a block of about 4 x 3 km around the place. A model forecast, not a measure and not an official warning; the strongest gust and the hail "
    "level are worked out by Vigie from the steps. Not for safety."
)


def hail_level(kg_m2: float) -> str:
    """The level of a hail diagnostic, with Météo-France's thresholds (the ones of ``short_term``)."""
    return "hail" if kg_m2 >= HAIL_KG_M2 else "small_hail" if kg_m2 >= HAIL_SMALL_KG_M2 else "none"


async def _read_place(lat: float, lon: float, now_s: float, collector: Optional[MeteoFranceShortTermCollector]) -> GustHailSoonPlace:
    place = {"lat": round(lat, 4), "lon": round(lon, 4)}
    if not in_piaf_box(lat, lon):  # the box of the gateway's weather of France, the one of ``short_term`` (``in_france_box``)
        return GustHailSoonPlace(**place, status="outside")
    raw = None if collector is None else await collector.raw_steps(lat, lon)
    if raw is None:
        return GustHailSoonPlace(**place, status="unknown")
    if not raw.steps:  # the gateway answered 404: the place is off the model's map (the sea far from the coast)
        return GustHailSoonPlace(**place, status="outside")
    rows = [row for row in raw.steps if row[0] >= now_s]  # the steps not entirely past, as ``summarize`` keeps them
    if not rows:  # a run so old that every step is past: nothing ahead was read
        return GustHailSoonPlace(**place, status="unknown")
    ends = [row[0] for row in rows]
    gusts = [row[1] for row in rows]
    hail = [row[2] for row in rows]
    rain = [row[5] for row in rows]
    gust_max = max(gusts)
    hail_max = max(hail)
    return GustHailSoonPlace(
        **place,
        status="ok",
        source=PROVIDER_ID,
        run_utc=raw.run_utc,
        interval_minutes=STEP_S // 60,
        horizon_minutes=max(0, int(round((ends[-1] - now_s) / 60.0))),
        step_end_utc=ends,
        gust_kmh=gusts,
        hail_kg_m2=hail,
        rain_mm=rain,
        gust_max_kmh=gust_max,
        gust_max_at_utc=ends[gusts.index(gust_max)],
        hail_level=hail_level(hail_max),  # type: ignore[arg-type]
        hail_max_kg_m2=hail_max,
        hail_first_at_utc=next((end for end, value in zip(ends, hail, strict=True) if value >= HAIL_SMALL_KG_M2), None),
    )


async def build_gust_hail_soon(
    places: Sequence[tuple[float, float]], now_s: float, collector: Optional[MeteoFranceShortTermCollector]
) -> GustHailSoonResponse:
    """The gusts and hail soon at each place, in the order asked. At most ``CONCURRENCY`` places are read at a time; a place whose reading
    fails or takes longer than ``TIMEOUT_S`` is ``unknown``, never another's."""
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async def read(lat: float, lon: float) -> GustHailSoonPlace:
        async with semaphore:
            try:
                return await asyncio.wait_for(_read_place(lat, lon, now_s, collector), timeout=TIMEOUT_S)
            except Exception:
                return GustHailSoonPlace(lat=round(lat, 4), lon=round(lon, 4), status="unknown")

    out = list(await asyncio.gather(*(read(lat, lon) for lat, lon in places)))
    return GustHailSoonResponse(
        generated_utc=int(now_s),
        count=len(out),
        hail_small_kg_m2=HAIL_SMALL_KG_M2,
        hail_kg_m2=HAIL_KG_M2,
        places=out,
        derived=DERIVED,
        note=NOTE,
        attribution=merge_credits(credit_text(PROVIDER_ID)) if any(p.status == "ok" for p in out) else None,
    )
