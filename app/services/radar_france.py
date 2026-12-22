"""The radar mosaics (Météo-France's over metropolitan France, the Antilles, La Réunion and New Caledonia, OPERA's over Europe, ECCC's over
North America): what ``GET /v1/radar/{area}`` says (the tiles are relayed by ``main.py``)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from app import clock
from app.attribution import credit_text
from app.collectors.meteofrance_radar import (
    FRANCE,
    NOWCAST_TILE_PATH,
    MeteoFranceRadarCollector,
    computed_tile_path,
    credits_of,
    tile_path,
)
from app.models.radar import (
    RadarComputed,
    RadarFrame,
    RadarFrance,
    RadarLegendClass,
    RadarNowcastFrame,
    RadarNowcastFrance,
)

LICENCE = "Licence Ouverte 2.0 (Météo-France, dataset 'Package Radar' of data.gouv.fr; see SOURCES.md)"
NOTE = (
    "The rain the radars of Météo-France measured, over the area named (the places the radars do not see are transparent): the "
    "rain accumulated over the 5 minutes before each image, shown as intensity classes (`legend`). An image is published about two "
    "minutes after its date and drawn by a gateway of this project; the tiles are not a forecast. **Not for safety.**"
)
# The mosaics of other services (ADR 0068): the gateway draws them in the same classes and colours as Météo-France's.
WORLD_TEXTS: dict[str, tuple[str, str]] = {
    "europe": (
        "The rain the radars of Europe measured, in one mosaic (the places no radar sees are transparent): Météo-France's rain rate where "
        "its radars measure well, EUMETNET OPERA's composite elsewhere (the strongest echo of each column, turned into a rain rate by the "
        "Marshall-Palmer relation, nothing under 15 dBZ, one class lower to match Météo-France's), blended over about 10 km at the junction. "
        "Every 5 minutes, shown as intensity classes (`legend`). An image is published about four minutes after its date and drawn by a "
        "gateway of this project; the tiles are not a forecast. **Not for safety.**",
        "CC BY 4.0 (EUMETNET OPERA, as the Open Radar Data documentation states it) and Licence Ouverte 2.0 (Météo-France); see SOURCES.md",
    ),
    "north-america": (
        "The rain the radars of Canada and the United States measured (ECCC's North American mosaic; the places no radar sees are "
        "transparent), every 6 minutes, shown as intensity classes (`legend`, read back from the colours of ECCC's images). An image is "
        "drawn by a gateway of this project; the tiles are not a forecast. **Not for safety.**",
        "ECCC Data Server End-use Licence (see SOURCES.md)",
    ),
}
# An image is published about two minutes after its date. When the newest one is older than this, the mosaic is not given: on 14/12/2026 the
# gateway stopped reading the files of Météo-France, and for four days the list kept answering `ok` with the last image of that day, so a map
# centred on France drew an old rain and left out the fresh mosaic of Europe under it.
MAX_AGE_SECONDS = 30 * 60
NOWCAST_LICENCE = "Not verified (free of charge on the Météo-France API portal; catalogue entry names no licence; see SOURCES.md)"
NOWCAST_NOTE = (
    "Short-term rain nowcast (+5 min up to +90 min) from Météo-France PIAF, 5-minute steps drawn as tiles by a vigie-meteo gateway. "
    "A forecast, not a radar measure. Not for safety."
)


COMPUTED_NOTE = (
    "Computed, not measured: the rain of the two measured images around it, moved along the motion of the showers found between them and "
    "mixed (a plain cross-fade where no motion is found). For an animation; the measured images are the ones of `frames`. Not for safety."
)


def _iso_utc(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


async def radar_france(collector: Optional[MeteoFranceRadarCollector], area: str = FRANCE) -> RadarFrance:
    """The images of the radar of an area and how to ask for their tiles."""
    note, licence = WORLD_TEXTS.get(area, (NOTE, LICENCE))
    base = {"area": area, "note": note, "licence": licence, "attribution": credit_text(*credits_of(area))}
    if collector is None:
        return RadarFrance(status="not_configured", frames=[], **base)
    frames = await collector.frames(area)
    if frames is None or clock.wall() - frames.epochs[-1] > MAX_AGE_SECONDS:
        return RadarFrance(status="unavailable", frames=[], **base)
    live_base = {
        **base,
        "attribution": credit_text(*credits_of(area, complete=frames.latest_complete_epoch is not None)),
    }
    return RadarFrance(
        status="ok",
        frames=[
            RadarFrame(epoch=e, time=_iso_utc(e), complete=frames.is_complete(e), stamp=frames.stamp_of(e))
            for e in frames.epochs
        ],
        computed=None
        if frames.computed is None
        else RadarComputed(
            step_seconds=frames.computed.step_seconds,
            max_gap_seconds=frames.computed.max_gap_seconds,
            tile_url_template=computed_tile_path(area),
            note=COMPUTED_NOTE,
        ),
        latest_utc=frames.epochs[-1],
        interval_minutes=frames.interval_minutes,
        tile_url_template=tile_path(area),
        bounds=list(frames.bounds),
        min_zoom=frames.min_zoom,
        max_zoom=frames.max_zoom,
        legend=[RadarLegendClass(min_mm_h=c.min_mm_h, color=c.color, alpha=c.alpha) for c in frames.legend],
        **live_base,
    )


async def radar_nowcast_france(collector: Optional[MeteoFranceRadarCollector]) -> RadarNowcastFrance:
    """The PIAF forecast rain frames over France and how to ask for their tiles."""
    base = {
        "area": FRANCE,
        "note": NOWCAST_NOTE,
        "licence": NOWCAST_LICENCE,
        "attribution": credit_text("meteofrance_piaf_tiles"),
    }
    if collector is None:
        return RadarNowcastFrance(status="not_configured", frames=[], **base)
    nowcast = await collector.nowcast_frames()
    if nowcast is None:
        return RadarNowcastFrance(status="unavailable", frames=[], **base)
    return RadarNowcastFrance(
        status="ok",
        run_utc=nowcast.run_utc,
        run_at=_iso_utc(nowcast.run_utc),
        frames=[
            RadarNowcastFrame(epoch=f.epoch, time=_iso_utc(f.epoch), lead_minutes=f.lead_minutes)
            for f in nowcast.frames
        ],
        interval_minutes=max(1, nowcast.step_seconds // 60),
        tile_url_template=f"{NOWCAST_TILE_PATH}?run={nowcast.run_utc}",  # the next run draws the same times again
        bounds=list(nowcast.bounds),
        min_zoom=nowcast.min_zoom,
        max_zoom=nowcast.max_zoom,
        legend=[RadarLegendClass(min_mm_h=c.min_mm_h, color=c.color, alpha=c.alpha) for c in nowcast.legend],
        **base,
    )
