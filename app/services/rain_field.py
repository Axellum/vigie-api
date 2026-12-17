"""The answer of ``GET /v1/rain/field`` from the collectors (``app/collectors/meteofrance_rain_field.py`` and ``meteofrance_rain_nowcast.py``)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from app.attribution import credit_text
from app.collectors.map_frames import Held, HeldLevel, nearest_hour
from app.collectors.meteofrance_rain_field import (
    LICENCE,
    NOTE,
    RAIN_LEGEND,
    MeteoFranceRainFieldCollector,
    RainFrameImage,
)
from app.collectors.meteofrance_rain_nowcast import NOTE as NOWCAST_NOTE
from app.collectors.meteofrance_rain_nowcast import MeteoFranceRainNowcastCollector
from app.models.rain_field import (
    RainFieldFrame,
    RainFieldLegendClass,
    RainFieldLevel,
    RainFieldMap,
    RainFieldNowcast,
    RainFieldQuarterFrame,
)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _frame(level_id: str, base: datetime, item: RainFrameImage) -> RainFieldFrame:
    return RainFieldFrame(
        stamp=item.stamp,
        valid_utc=int(item.valid.timestamp()),
        valid_at=_iso(item.valid),
        lead_hours=round((item.valid - base).total_seconds() / 3600),
        url=f"/v1/rain/field/{level_id}/{item.stamp}.png",
        size_bytes=len(item.png),
    )


def _level(base: datetime, held: HeldLevel[RainFrameImage]) -> RainFieldLevel:
    first = held.frames[0]
    return RainFieldLevel(
        id=held.level.id,
        model=held.level.model,
        bounds=list(first.bounds),
        width=first.width,
        height=first.height,
        min_zoom=held.level.min_zoom,
        run_utc=int(held.run.timestamp()),
        run_at=_iso(held.run),
        frames=[_frame(held.level.id, base, frame) for frame in held.frames],
    )


def _nowcast(held: Held[RainFrameImage]) -> Optional[RainFieldNowcast]:
    if not held.levels:
        return None
    level = held.levels[0]
    first = level.frames[0]
    return RainFieldNowcast(
        bounds=list(first.bounds),
        width=first.width,
        height=first.height,
        min_zoom=level.level.min_zoom,
        run_utc=int(level.run.timestamp()),
        run_at=_iso(level.run),
        frames=[
            RainFieldQuarterFrame(
                stamp=frame.stamp,
                valid_utc=int(frame.valid.timestamp()),
                valid_at=_iso(frame.valid),
                url=f"/v1/rain/field/{level.level.id}/{frame.stamp}.png",
                size_bytes=len(frame.png),
            )
            for frame in level.frames
        ],
        note=NOWCAST_NOTE,
    )


async def rain_field_map(
    collector: Optional[MeteoFranceRainFieldCollector],
    now_unix: float,
    nowcast: Optional[MeteoFranceRainNowcastCollector] = None,
) -> RainFieldMap:
    """The forecast rain overlays across world, Europe and France (and the quarter hours), or why none can be served."""
    base = nearest_hour(now_unix)
    common = {"note": NOTE, "licence": LICENCE}
    if collector is None:
        return RainFieldMap(status="not_configured", **common)
    fetched = await collector.field()
    if fetched is None:
        return RainFieldMap(status="unavailable", base_utc=int(base.timestamp()), base_at=_iso(base), **common)
    held: Held[RainFrameImage] = fetched.value
    quarter: Optional[RainFieldNowcast] = None
    complete = held.complete and not collector.filling
    if nowcast is not None:
        near = await nowcast.field()
        if near is not None:
            quarter = _nowcast(near.value)
            complete = complete and near.value.complete and not nowcast.filling
    return RainFieldMap(
        status="ok",
        base_utc=int(held.base.timestamp()),
        base_at=_iso(held.base),
        stale=fetched.stale,
        complete=complete,
        levels=[_level(held.base, level) for level in held.levels],
        legend=[RainFieldLegendClass(min_mm_h=c.min_mm_h, color=c.color, alpha=c.alpha) for c in RAIN_LEGEND],
        nowcast=quarter,
        attribution=credit_text("meteofrance_rain_field"),
        **common,
    )
