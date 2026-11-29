"""The answer of ``GET /v1/wind/field`` from the images the collector holds (``app/collectors/meteofrance_wind_field.py``)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from app.attribution import credit_text
from app.collectors.map_frames import Held, HeldLevel, nearest_hour
from app.collectors.meteofrance_wind_field import NOTE, LevelImage, MeteoFranceWindFieldCollector
from app.models.wind_field import WindFieldFrame, WindFieldLevel, WindFieldMap

LICENCE = "Licence Ouverte 2.0 (Etalab): name Météo-France and the run, do not alter the data"


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _frame(base: datetime, image: LevelImage) -> WindFieldFrame:
    return WindFieldFrame(
        valid_utc=int(image.valid.timestamp()),
        valid_at=_iso(image.valid),
        lead_hours=round((image.valid - base).total_seconds() / 3600),
        image=f"/v1/wind/field/{image.level.id}/{image.stamp}.png",
        scale_ms=image.scale_ms,
        size_bytes=len(image.png),
    )


def _level(base: datetime, held: HeldLevel[LevelImage]) -> WindFieldLevel:
    # The step nearest to the hour of the answer (the earlier one when two are as near): what this answer said before ADR 0062.
    image = min(held.frames, key=lambda item: (abs((item.valid - base).total_seconds()), item.valid))
    return WindFieldLevel(
        id=image.level.id,  # type: ignore[arg-type]
        model=image.level.model,  # type: ignore[arg-type]
        run_utc=int(image.run.timestamp()),
        run_at=_iso(image.run),
        valid_utc=int(image.valid.timestamp()),
        valid_at=_iso(image.valid),
        bbox=list(image.bbox),
        width=image.width,
        height=image.height,
        step_deg=image.step_lat,
        whole_world=image.whole_world,
        scale_ms=image.scale_ms,
        min_zoom=image.level.min_zoom,
        image=f"/v1/wind/field/{image.level.id}/{image.stamp}.png",
        size_bytes=len(image.png),
        frames=[_frame(base, item) for item in held.frames],
    )


async def wind_field_map(collector: Optional[MeteoFranceWindFieldCollector], now_unix: float) -> WindFieldMap:
    """The grids of the hour and their steps, or the status that says why there are none."""
    valid = nearest_hour(now_unix)
    common = {"note": NOTE, "licence": LICENCE}
    if collector is None:
        return WindFieldMap(status="not_configured", **common)
    fetched = await collector.field()
    if fetched is None:
        return WindFieldMap(status="unavailable", valid_utc=int(valid.timestamp()), valid_at=_iso(valid), **common)
    held: Held[LevelImage] = fetched.value
    return WindFieldMap(
        status="ok",
        valid_utc=int(held.base.timestamp()),
        valid_at=_iso(held.base),
        stale=fetched.stale,
        levels=[_level(held.base, level) for level in held.levels],
        attribution=credit_text("meteofrance_wind_field"),
        **common,
    )
