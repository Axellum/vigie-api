"""Precomputed snow summary for every ski area (``GET /v1/ski/snow-summary``).

Combines three in-memory / cached sources with zero per-area network calls:
- the bundled ski-area catalogue (``beaches._area_catalog()``, 2,079 areas);
- offline massif matching via ``get_bra_index()`` (the 35 Météo-France BRA massifs);
- Météo-France's daily flat-ground snow model (``MeteoFranceSnowModelCollector``) and the latest cached
  fresh-snow forecast (``SkiSnowfallService.latest_if_ready()``, non-blocking).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Optional

from app import clock
from app.attribution import credit_text, merge_credits
from app.collectors.meteofrance_bra import get_bra_index, massif_code
from app.collectors.meteofrance_snow import MeteoFranceSnowModelCollector, SnowModelDay
from app.etag import etag_of
from app.models.beaches import SkiArea
from app.models.ski_snow_summary import SnowModelStatus
from app.services import beaches, ski_snowfall
from app.services.snow import CREDIT_MODEL, levels_between, model_too_old

CACHE_CONTROL = "public, max-age=900, stale-while-revalidate=3600"
NOTE = "Massif flat-ground snow model depth, not piste snowpack and not resort opening status. Not for safety."
DERIVED = ("massif_code", "massif_name", "snowline_m", "snow_fill_ratio", "snowfall_24h_cm", "snowfall_48h_cm")


@dataclass(frozen=True)
class _CatalogAreaWithMassif:
    area: SkiArea
    massif_code: Optional[int]
    massif_name: Optional[str]


@lru_cache(maxsize=1)
def _catalog_with_massifs() -> tuple[tuple[_CatalogAreaWithMassif, ...], str, str]:
    catalog = beaches._area_catalog()
    bra_index = get_bra_index()
    items: list[_CatalogAreaWithMassif] = []
    for entry in catalog.entries:
        area = entry.area
        regions = bra_index.matches(area.lat, area.lon)
        code = massif_code(regions[0]) if regions else None
        name = regions[0].name if code is not None else None
        items.append(_CatalogAreaWithMassif(area=area, massif_code=code, massif_name=name))
    return tuple(items), catalog.osm_data_utc, catalog.ign_read_utc


def compute_area_snow(
    *,
    massif: Optional[int],
    foot_m: Optional[int],
    top_m: Optional[int],
    day: Optional[SnowModelDay],
) -> tuple[SnowModelStatus, Optional[int], Optional[int], Optional[int], Optional[float]]:
    """Compute ``(snow_model_status, foot_depth_cm, top_depth_cm, snowline_m, snow_fill_ratio)`` without fabricating values."""
    if massif is None:
        return "outside_coverage", None, None, None, None
    if day is None or foot_m is None or top_m is None or top_m <= foot_m:
        return "unavailable", None, None, None, None
    depths = day.depths.get(massif, {})
    levels, _ = levels_between(depths, foot_m, top_m)
    # levels_between returns elevations top-down (top_m -> foot_m) and omits out-of-range endpoints.
    if not levels or levels[0].elevation_m != top_m or levels[-1].elevation_m != foot_m:
        return "unavailable", None, None, None, None
    top_depth_cm = levels[0].depth_cm
    foot_depth_cm = levels[-1].depth_cm
    if foot_depth_cm > 0:
        return "available", foot_depth_cm, top_depth_cm, foot_m, 1.0
    if top_depth_cm <= 0:
        return "available", foot_depth_cm, top_depth_cm, None, 0.0
    snowline_m = top_m
    for level in reversed(levels):  # bottom-to-top: foot_m .. top_m
        if level.depth_cm > 0:
            snowline_m = level.elevation_m
            break
    ratio = round(max(0.05, min(1.0, (top_m - snowline_m) / (top_m - foot_m))), 3)
    return "available", foot_depth_cm, top_depth_cm, snowline_m, ratio


def serialize_summary(
    day: Optional[SnowModelDay],
    snowfall_by_id: Optional[Mapping[str, ski_snowfall.Reading]],
    snowfall_credits: tuple[str, ...],
) -> tuple[bytes, str]:
    """Build and serialize the full snow-summary response as UTF-8 JSON bytes and its ETag."""
    items, osm_data_utc, ign_read_utc = _catalog_with_massifs()
    now = int(clock.wall())
    shown = None if day is None or model_too_old(day.date, now) else day  # a model that stopped is not drawn (ADR 0132)
    rows: list[dict[str, Any]] = []
    for item in items:
        area = item.area
        status, foot_depth_cm, top_depth_cm, snowline_m, snow_fill_ratio = compute_area_snow(
            massif=item.massif_code,
            foot_m=area.foot_m,
            top_m=area.top_m,
            day=shown,
        )
        reading = snowfall_by_id.get(area.id) if snowfall_by_id is not None else None
        rows.append(
            {
                "id": area.id,
                "name": area.name,
                "lat": area.lat,
                "lon": area.lon,
                "country": area.country,
                "foot_m": area.foot_m,
                "top_m": area.top_m,
                "lifts": area.lifts,
                "lift_kinds": {
                    "drag": area.lift_kinds.drag,
                    "chair": area.lift_kinds.chair,
                    "gondola": area.lift_kinds.gondola,
                    "other": area.lift_kinds.other,
                },
                "massif_code": item.massif_code,
                "massif_name": item.massif_name,
                "snow_model_status": status,
                "foot_depth_cm": foot_depth_cm,
                "top_depth_cm": top_depth_cm,
                "snowline_m": snowline_m,
                "snow_fill_ratio": snow_fill_ratio,
                "snowfall_24h_cm": None if reading is None else reading.snowfall_24h_cm,
                "snowfall_48h_cm": None if reading is None else reading.snowfall_48h_cm,
                "snowfall_read_utc": None if reading is None else reading.read_utc,
            }
        )
    attribution = merge_credits(
        credit_text(*CREDIT_MODEL),
        credit_text(*ski_snowfall.LIST_CREDITS),
        credit_text(*snowfall_credits) if snowfall_credits else None,
    )
    payload = {
        "status": "ok",
        "generated_utc": now,
        "generated_at": datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model_date": None if day is None else day.date,
        "osm_data_utc": osm_data_utc,
        "ign_read_utc": ign_read_utc,
        "count": len(rows),
        "areas": rows,
        "derived": list(DERIVED),
        "attribution": attribution or "",
        "note": NOTE,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return body, etag_of(body)


_CacheKey = tuple[Optional[str], Optional[int], Optional[str], int, bool]
_cache_lock = threading.Lock()
_cached_key: Optional[_CacheKey] = None
_cached_answer: Optional[tuple[bytes, str]] = None


def clear_cache() -> None:
    """Reset the in-memory pre-serialized summary cache (for tests)."""
    global _cached_key, _cached_answer
    with _cache_lock:
        _cached_key = None
        _cached_answer = None


async def answer(
    model: Optional[MeteoFranceSnowModelCollector],
    snowfall_service: Optional[ski_snowfall.SkiSnowfallService],
) -> tuple[bytes, str]:
    """Return pre-serialized ``(body, etag)`` keyed by ``(model_date, snowfall_etag)``."""
    global _cached_key, _cached_answer
    day: Optional[SnowModelDay] = None
    if model is not None:
        try:
            day = await model.fetch_day()
        except Exception:
            day = None
    if snowfall_service is not None:
        snowfall_by_id, snowfall_etag, snowfall_credits = snowfall_service.latest_if_ready()
    else:
        snowfall_by_id, snowfall_etag, snowfall_credits = None, None, ()

    key: _CacheKey = (
        None if day is None else day.date,
        None if day is None else id(day),
        snowfall_etag,
        len(snowfall_by_id or ()),  # the readings grown too old leave one after the other
        day is not None and model_too_old(day.date, clock.wall()),
    )
    with _cache_lock:
        if _cached_key == key and _cached_answer is not None:
            return _cached_answer

    built = await clock.run_blocking(serialize_summary, day, snowfall_by_id, snowfall_credits)
    with _cache_lock:
        _cached_key = key
        _cached_answer = built
    return built
