"""The answer of ``GET /v1/cloud/field`` from the collector (``app/collectors/meteofrance_cloud_field.py``)."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from app.attribution import credit_text
from app.collectors.map_frames import Held, HeldLevel, nearest_hour
from app.collectors.meteofrance_cloud_field import LICENCE, NOTE, CloudFrameImage, MeteoFranceCloudFieldCollector
from app.models.cloud_field import CloudFieldFrame, CloudFieldLevel, CloudFieldMap


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _frame(level_id: str, base: datetime, item: CloudFrameImage) -> CloudFieldFrame:
    return CloudFieldFrame(
        stamp=item.stamp,
        valid_utc=int(item.valid.timestamp()),
        valid_at=_iso(item.valid),
        lead_hours=round((item.valid - base).total_seconds() / 3600),
        url=f"/v1/cloud/field/{level_id}/{item.stamp}.png",
        size_bytes=len(item.png),
    )


def _level(base: datetime, held: HeldLevel[CloudFrameImage]) -> CloudFieldLevel:
    first = held.frames[0]
    return CloudFieldLevel(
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


async def cloud_field_map(collector: Optional[MeteoFranceCloudFieldCollector], now_unix: float) -> CloudFieldMap:
    """The cloud cover frames over France, or the status that says why there are none."""
    base = nearest_hour(now_unix)
    common = {"note": NOTE, "licence": LICENCE}
    if collector is None:
        return CloudFieldMap(status="not_configured", **common)
    fetched = await collector.field()
    if fetched is None:
        return CloudFieldMap(status="unavailable", base_utc=int(base.timestamp()), base_at=_iso(base), **common)
    held: Held[CloudFrameImage] = fetched.value
    return CloudFieldMap(
        status="ok",
        base_utc=int(held.base.timestamp()),
        base_at=_iso(held.base),
        stale=fetched.stale,
        complete=held.complete and not collector.filling,
        levels=[_level(held.base, level) for level in held.levels],
        attribution=credit_text("meteofrance_cloud_field"),
        **common,
    )
