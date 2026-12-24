"""Radar mosaics (rain actually measured) relayed from a vigie-meteo gateway (optional): Météo-France's over metropolitan France, the
Antilles, La Réunion and New Caledonia, EUMETNET OPERA's over Europe and ECCC's over North America.

Météo-France's ``DPRadar`` publishes one mosaic of the radars of metropolitan France every 5 minutes (the ``LAME_D_EAU`` product:
the rain accumulated over the 5 minutes before the date of the image, 500 m pixels, a file of HDF5 in a polar stereographic grid).
This API does not read it itself: the gateway (``Axellum/vigie-meteo``, ``GET /v1/radar/frames`` and
``GET /v1/radar/tiles/{epoch}/{z}/{x}/{y}.png``, read on 2026-11-18) downloads each image when it is published, keeps the last three
hours and draws Web Mercator PNG tiles on demand. This collector reads the list of its images (a few hundred bytes, cached two
minutes) and relays its tiles: a tile of an image the gateway no longer lists is refused, so a client cannot make this API ask the
gateway for anything else.

The three overseas mosaics (``ANTILLES``, ``REUNION``, ``NOUVELLE-CALEDONIE``, ADR 0037) are the same product on their own grids; the gateway
serves each under ``/v1/radar/{area}/...`` (the metropolitan one keeps its first routes, ``/v1/radar/frames`` and ``/v1/radar/tiles/...``)
and this collector asks for each area on its own, with its own list of images and its own tiles in memory.

Two mosaics of other services are drawn by the same gateway in the same classes and colours (ADR 0068): ``europe``, the composite of
the radars of Europe of EUMETNET OPERA (its maximum reflectivity, 1 km, every 5 minutes, read by the gateway from MeteoGate's Open
Radar Data API) and ``north-america``, ECCC's mosaic of the radars of Canada and the United States (GeoMet ``RADAR_1KM_RRAI``, every
6 minutes). Each area names the ``source_model`` the gateway must answer and the credit of its source (``WORLD_AREAS``).

Nothing is drawn or invented here: the tiles are the gateway's, the credit is the source's. The image that ends at a given time is
published about two minutes after it; a tile is immutable (its address holds the date), so it is cached for a day by the client and
for a few minutes in memory here, where a crowd asking for the same new tile at the same moment makes one request to the gateway.

The gateway draws a tile in two styles. ``classes`` (its default) has one colour per class of the legend: the rain of now
(``app/services/rain_now.py``) reads the classes back from these exact colours. ``smooth``, relayed to the maps, runs the colours between
the thresholds: the legend's colour at each threshold, and the same wet pixels. A gateway that does not know ``style`` answers its classes.

Without ``VIGIE_METEO_GATEWAY_URL`` there is no collector and the radar fields stay unknown (or RainViewer's, on a private instance).
"""

from __future__ import annotations

import asyncio
import math
import struct
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import SELF_HOSTED_CONNECTION, BaseCollector, build_user_agent, parse_iso_utc
from app.collectors.budget import RADAR_COMPUTED_QUOTA, CallBudget, budget_fraction_from_env

PROVIDER_ID = "meteofrance_radar"
SOURCE_MODEL = "meteofrance-lame-d-eau"
NOWCAST_SOURCE_MODEL = "meteofrance-piaf"
TTL_SECONDS = 45  # local self-hosted gateway (no Météo-France quota): follows faster PIAF and early Europe publication
TILE_TIMEOUT_S = 8.0
# A new connection to the gateway answers in about 0.1 s; one left without an answer (2 in 128 from the container of this API,
# 0 from its host, measured on 2026-11-24) is given up after 2 s and tried once more, rather than waiting the 8 s of a tile.
TILE_CONNECT_TIMEOUT_S = 2.0
TILE_CONNECT_RETRIES = 1
# The gateway keeps an idle connection 75 s (vigie-meteo#21): kept 30 s here, fewer new connections, and always closed by this side first.
TILE_KEEPALIVE_S = 30.0
TILE_CACHE_ENTRIES = 600  # a few kB each, up to about 20 kB for a wide rain in the smooth style
MAX_TILE_BYTES = 200_000
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# What the gateway tiles show: a Web Mercator slippy map of 256 px tiles, zoom 3 to 10 (read from the gateway's answer).
TILE_PATH = "/v1/radar/france/tiles/{epoch}/{z}/{x}/{y}.png"
NOWCAST_TILE_PATH = "/v1/radar/france/nowcast/tiles/{epoch}/{z}/{x}/{y}.png"
NOWCAST_KEY = "nowcast"
COMPUTED_KEY = "computed"
CLASSES = "classes"  # one colour per class of the legend: what `rain_now` reads back
SMOOTH = "smooth"  # colours running between the thresholds: what the maps show
TileKey = tuple[str, int, int, int, int, str]  # area (with its completeness pin) or PIAF run, epoch, z, x, y, style
MAX_LEGEND_CLASSES = 20

FRANCE = "france"
# The areas of the radar, by the name this API and the gateway give them in an address, with the box of their grid (west, south, east,
# north; the boxes of the files of 2026-11-21, widened by at most 0.02 degree): a point inside one is given that radar. The box is not
# the range of the radars (a point of the box may be beyond them: its tiles are transparent there, as in France).
AREA_BOXES: dict[str, tuple[float, float, float, float]] = {
    "antilles": (-66.0, 10.59, -57.0, 21.0),
    "reunion": (51.0, -25.02, 62.02, -16.0),
    "new-caledonia": (159.7, -27.27, 171.58, -16.2),
}


@dataclass(frozen=True)
class WorldRadarArea:
    """A radar mosaic of another service the gateway draws as Météo-France's (ADR 0068)."""

    box: tuple[float, float, float, float]  # west, south, east, north (degrees): the box of the grid, as the gateway gives it
    source_model: str  # the ``source_model`` the gateway answers for it
    credit: str  # a key of ``app.attribution.CREDITS``


# The boxes are the ones the gateway answered on 2026-11-30 (``Axellum/vigie-meteo``, ``app/radar_world.py``). They do not touch the
# boxes of Météo-France's mosaics in a way that matters: a point of France or of an overseas grid is given Météo-France's radar first.
WORLD_AREAS: dict[str, WorldRadarArea] = {
    "europe": WorldRadarArea((-39.54, 31.74, 57.82, 73.93), "eumetnet-opera-dbzh", "eumetnet_opera_radar"),
    "north-america": WorldRadarArea((-170.33, 16.91, -49.99, 67.2), "eccc-radar-1km-rrai", "eccc_radar"),
}
AREAS: tuple[str, ...] = (FRANCE, *AREA_BOXES, *WORLD_AREAS)


def tile_path(area: str = FRANCE) -> str:
    """The path of the tiles of an area, relative to the root of this API."""
    return f"/v1/radar/{area}/tiles/{{epoch}}/{{z}}/{{x}}/{{y}}.png"


def computed_tile_path(area: str) -> str:
    """The path of the tiles of the computed images of an area, relative to the root of this API."""
    return f"/v1/radar/{area}/computed/{{start}}/{{end}}/{{epoch}}/{{z}}/{{x}}/{{y}}.png"


def overseas_area_of(lat: float, lon: float) -> Optional[str]:
    """The overseas radar area whose grid holds a point (``antilles``, ``reunion``, ``new-caledonia``), else ``None``."""
    for area, (west, south, east, north) in AREA_BOXES.items():
        if west <= lon <= east and south <= lat <= north:
            return area
    return None


def world_area_of(lat: float, lon: float) -> Optional[str]:
    """The radar area of another service whose grid holds a point (``europe``, ``north-america``), else ``None``."""
    for area, world in WORLD_AREAS.items():
        west, south, east, north = world.box
        if west <= lon <= east and south <= lat <= north:
            return area
    return None


def source_model_of(area: str) -> str:
    """The ``source_model`` the gateway answers for an area."""
    world = WORLD_AREAS.get(area)
    return SOURCE_MODEL if world is None else world.source_model


def credit_of(area: str) -> str:
    """The key of the credit of an area's radar (``app.attribution.CREDITS``)."""
    world = WORLD_AREAS.get(area)
    return PROVIDER_ID if world is None else world.credit


def credits_of(area: str, *, complete: bool = True) -> tuple[str, ...]:
    """The keys of every credit the images of an area owe. The ``europe`` mosaic the gateway serves is Météo-France's rain rate where it
    measures well and OPERA's elsewhere (ADR 0088): both are credited when OPERA is present, Météo-France alone on France-only fallback frames."""
    if area == "europe":
        return (credit_of(area), PROVIDER_ID) if complete else (PROVIDER_ID,)
    return (credit_of(area),)



def _transparent_png() -> bytes:
    """A 1x1 fully transparent PNG: the answer for a tile that does not touch the radar's area (no need to ask the gateway)."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(5)))  # one row: the filter byte and one RGBA pixel, all zero
        + chunk(b"IEND", b"")
    )


TRANSPARENT_PNG = _transparent_png()


@dataclass(frozen=True)
class LegendClass:
    """One intensity class of the tiles: it starts at ``min_mm_h`` and runs to the start of the next one."""

    min_mm_h: float
    color: str
    alpha: float


@dataclass(frozen=True)
class ComputedFrames:
    """The images the gateway can compute between two measured ones that follow each other (ADR 0111): not measures."""

    step_seconds: int
    max_gap_seconds: int


@dataclass(frozen=True)
class RadarFrames:
    """The images the gateway keeps, oldest first (``epochs`` = the end of the 5 minutes of rain, UTC seconds)."""

    epochs: tuple[int, ...]
    bounds: tuple[float, float, float, float]  # west, south, east, north (degrees)
    min_zoom: int
    max_zoom: int
    legend: tuple[LegendClass, ...]
    interval_minutes: int = 5  # 6 for ECCC's mosaic
    incomplete_epochs: frozenset[int] = frozenset()
    computed: Optional[ComputedFrames] = None  # None: this gateway computes none

    def has_computed(self, start: int, end: int, epoch: int) -> bool:
        """Whether an image can be computed at ``epoch`` between the images ``start`` and ``end``: both complete, one after the other,
        not too far apart, ``epoch`` a whole number of steps after the first."""
        if self.computed is None or not start < epoch < end or end - start > self.computed.max_gap_seconds:
            return False
        complete = [e for e in self.epochs if self.is_complete(e)]
        return (start, end) in pairwise(complete) and (epoch - start) % self.computed.step_seconds == 0

    def is_complete(self, epoch: int) -> bool:
        return epoch not in self.incomplete_epochs

    def stamp_of(self, epoch: int) -> str:
        return str(epoch) if self.is_complete(epoch) else f"{epoch}-0"

    @property
    def latest_stamp(self) -> str:
        return self.stamp_of(self.epochs[-1])

    @property
    def latest_complete_epoch(self) -> Optional[int]:
        """The newest epoch whose mosaic is complete (includes OPERA on ``europe``), else ``None``."""
        for epoch in reversed(self.epochs):
            if self.is_complete(epoch):
                return epoch
        return None


@dataclass(frozen=True)
class NowcastFrame:
    """One 5-minute forecast frame of a PIAF nowcast run."""

    epoch: int
    lead_minutes: int


@dataclass(frozen=True)
class NowcastFrames:
    """The PIAF forecast frames the gateway serves, earliest lead first."""

    run_utc: int
    frames: tuple[NowcastFrame, ...]
    bounds: tuple[float, float, float, float]  # west, south, east, north (degrees)
    min_zoom: int
    max_zoom: int
    step_seconds: int
    legend: tuple[LegendClass, ...]

    @property
    def epochs(self) -> tuple[int, ...]:
        return tuple(f.epoch for f in self.frames)


def _number(value: Any, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"radar frames: {what} is not a number")
    return float(value)


def _parse_bounds_and_zoom(payload: dict[str, Any], label: str) -> tuple[tuple[float, float, float, float], int, int, tuple[LegendClass, ...]]:
    bounds = payload.get("bounds")
    if not isinstance(bounds, list) or len(bounds) != 4:
        raise ValueError(f"{label}: the bounds are not four numbers")
    west, south, east, north = (_number(v, "a bound") for v in bounds)
    if not (-180.0 <= west < east <= 180.0 and -90.0 <= south < north <= 90.0):
        raise ValueError(f"{label}: the bounds are not a box")
    min_zoom, max_zoom = payload.get("min_zoom"), payload.get("max_zoom")
    if (
        not isinstance(min_zoom, int)
        or not isinstance(max_zoom, int)
        or isinstance(min_zoom, bool)
        or isinstance(max_zoom, bool)
        or not 0 <= min_zoom <= max_zoom <= 22
    ):
        raise ValueError(f"{label}: the zoom range is not valid")
    legend: list[LegendClass] = []
    raw_legend = payload.get("legend")
    if isinstance(raw_legend, list):
        for entry in raw_legend[:MAX_LEGEND_CLASSES]:
            if not isinstance(entry, dict) or not isinstance(entry.get("color"), str) or len(entry["color"]) != 7:
                raise ValueError(f"{label}: a legend class cannot be read")
            legend.append(
                LegendClass(_number(entry.get("min_mm_h"), "a legend threshold"), entry["color"], _number(entry.get("alpha"), "an alpha"))
            )
    return (west, south, east, north), min_zoom, max_zoom, tuple(legend)


def _parse_computed(raw: Any) -> Optional[ComputedFrames]:
    """What the gateway says of its computed images; ``None`` when it says nothing, or nothing usable (the measured images still are)."""
    if not isinstance(raw, dict):
        return None
    step, gap = raw.get("step_seconds"), raw.get("max_gap_seconds")
    if isinstance(step, bool) or isinstance(gap, bool) or not isinstance(step, int) or not isinstance(gap, int):
        return None
    return ComputedFrames(step, gap) if 10 <= step < gap <= 3600 else None


def parse_frames(payload: Any, source_model: str = SOURCE_MODEL) -> RadarFrames:
    """The images of a gateway answer. ``ValueError`` when the answer is not the radar of ``source_model`` (Météo-France's by default)
    or cannot be read."""
    if not isinstance(payload, dict):
        raise ValueError("radar frames: the answer is not an object")
    if payload.get("source_model") != source_model:
        raise ValueError(f"radar frames: unexpected source_model {str(payload.get('source_model'))[:40]!r}")
    raw_frames = payload.get("frames")
    if not isinstance(raw_frames, list) or not raw_frames:
        raise ValueError("radar frames: no frame")
    epochs: list[int] = []
    incomplete: set[int] = set()
    for item in raw_frames:
        if not isinstance(item, dict):
            raise ValueError("radar frames: a frame is not an object")
        epoch = item.get("epoch")
        if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch <= 0:
            raise ValueError("radar frames: a frame without a valid epoch")
        complete = item.get("complete", True)
        if not isinstance(complete, bool):
            raise ValueError("radar frames: complete is not a boolean")
        epochs.append(epoch)
        if not complete:
            incomplete.add(epoch)
    bounds, min_zoom, max_zoom, legend = _parse_bounds_and_zoom(payload, "radar frames")
    interval = payload.get("interval_minutes", 5)
    if isinstance(interval, bool) or not isinstance(interval, int) or not 1 <= interval <= 60:
        raise ValueError("radar frames: interval_minutes is not a number of minutes")
    return RadarFrames(
        epochs=tuple(sorted(set(epochs))),
        bounds=bounds,
        min_zoom=min_zoom,
        max_zoom=max_zoom,
        legend=legend,
        interval_minutes=interval,
        incomplete_epochs=frozenset(incomplete),
        computed=_parse_computed(payload.get("computed")),
    )


def parse_nowcast_frames(payload: Any) -> NowcastFrames:
    """Parse ``GET /v1/rain-nowcast/frames`` from the vigie-meteo gateway; ``ValueError`` when invalid."""
    if not isinstance(payload, dict):
        raise ValueError("nowcast frames: the answer is not an object")
    if payload.get("source_model") != NOWCAST_SOURCE_MODEL:
        raise ValueError(f"nowcast frames: unexpected source_model {str(payload.get('source_model'))[:40]!r}")
    raw_run = payload.get("run_utc")
    if isinstance(raw_run, int) and not isinstance(raw_run, bool) and raw_run > 0:
        run_utc = raw_run
    else:
        parsed_run = parse_iso_utc(raw_run)
        if parsed_run is None or parsed_run <= 0:
            raise ValueError("nowcast frames: missing or invalid run_utc")
        run_utc = parsed_run
    raw_frames = payload.get("frames")
    if not isinstance(raw_frames, list) or not raw_frames:
        raise ValueError("nowcast frames: no frame")
    by_epoch: dict[int, NowcastFrame] = {}
    for item in raw_frames:
        if not isinstance(item, dict):
            raise ValueError("nowcast frames: a frame is not an object")
        epoch = item.get("epoch")
        if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch <= 0:
            raise ValueError("nowcast frames: a frame without a valid epoch")
        lead = item.get("lead_minutes")
        if isinstance(lead, bool) or not isinstance(lead, int) or lead <= 0:
            raise ValueError("nowcast frames: a frame without a valid lead_minutes")
        by_epoch[epoch] = NowcastFrame(epoch=epoch, lead_minutes=lead)
    raw_step = payload.get("step_seconds", 300)
    if isinstance(raw_step, bool) or not isinstance(raw_step, int) or raw_step <= 0:
        raise ValueError("nowcast frames: step_seconds is not a positive integer")
    bounds, min_zoom, max_zoom, legend = _parse_bounds_and_zoom(payload, "nowcast frames")
    ordered = tuple(by_epoch[e] for e in sorted(by_epoch))
    return NowcastFrames(
        run_utc=run_utc,
        frames=ordered,
        bounds=bounds,
        min_zoom=min_zoom,
        max_zoom=max_zoom,
        step_seconds=raw_step,
        legend=legend,
    )


def tile_touches(frames: RadarFrames | NowcastFrames, z: int, x: int, y: int) -> bool:
    """Whether the Web Mercator tile ``z/x/y`` overlaps the box of the radar/nowcast (else its tile is transparent, no request needed)."""
    n = 2**z
    west = x / n * 360.0 - 180.0
    east = (x + 1) / n * 360.0 - 180.0

    def lat(row: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * row / n))))

    north, south = lat(y), lat(y + 1)
    return west < frames.bounds[2] and east > frames.bounds[0] and south < frames.bounds[3] and north > frames.bounds[1]


class MeteoFranceRadarCollector(BaseCollector[RadarFrames]):
    """The list of the radar images (and PIAF nowcast frames) of the gateway, and the relay of their tiles."""

    def __init__(self, base_url: str, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=PROVIDER_ID,
            name="Radar mosaics of Météo-France, OPERA and ECCC (vigie-meteo gateway)",
            domain="weather",
            ttl_seconds=TTL_SECONDS,
            failure_threshold=3,
            recovery_timeout_seconds=120,
            timeout_seconds=8.0,
            http_client=http_client,
            connection=SELF_HOSTED_CONNECTION,
        )
        self.base_url = base_url.rstrip("/")
        self._tiles: OrderedDict[TileKey, bytes] = OrderedDict()
        self._tiles_inflight: dict[TileKey, asyncio.Task[tuple[Optional[bytes], bool, Optional[bool]]]] = {}
        self._tile_client: Optional[httpx.AsyncClient] = None
        self.computed_budget = CallBudget(RADAR_COMPUTED_QUOTA, budget_fraction_from_env())
        self._nowcast_cache: Optional[tuple[float, NowcastFrames]] = None
        self._nowcast_inflight: Optional[asyncio.Task[Optional[NowcastFrames]]] = None

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> RadarFrames:
        kwargs.pop("previous", None)
        area = kwargs.pop("area", FRANCE)
        path = "/v1/radar/frames" if area == FRANCE else f"/v1/radar/{area}/frames"
        response = await self._get(client, f"{self.base_url}{path}")
        response.raise_for_status()
        return parse_frames(response.json(), source_model_of(area))

    async def frames(self, area: str = FRANCE) -> Optional[RadarFrames]:
        """The images the gateway lists for an area, or ``None`` when it does not answer or lists none (an expired list is not served:
        a tile of an image the gateway has purged would be a 404)."""
        if area not in AREAS:
            return None
        try:
            return await self.fetch("global" if area == FRANCE else f"area:{area}", allow_stale_on_error=False, area=area)
        except Exception:
            return None

    async def nowcast_frames(self) -> Optional[NowcastFrames]:
        """The PIAF forecast frames the gateway lists, or ``None`` when unavailable (expired lists are not served)."""
        now = clock.monotonic()
        if self._nowcast_cache is not None and now < self._nowcast_cache[0]:
            return self._nowcast_cache[1]
        task = self._nowcast_inflight
        if task is None:
            task = asyncio.ensure_future(self._fetch_nowcast_frames())
            self._nowcast_inflight = task

            def _clear(_t: asyncio.Task[Optional[NowcastFrames]]) -> None:
                if self._nowcast_inflight is _t:
                    self._nowcast_inflight = None

            task.add_done_callback(_clear)
        return await asyncio.shield(task)

    async def _fetch_nowcast_frames(self) -> Optional[NowcastFrames]:
        try:
            response = await self._get(self._http_client(), f"{self.base_url}/v1/rain-nowcast/frames", follow_redirects=False)
            response.raise_for_status()
            parsed = parse_nowcast_frames(response.json())
        except Exception:
            return None
        self._nowcast_cache = (clock.monotonic() + TTL_SECONDS, parsed)
        return parsed

    async def rain_inputs(self) -> Optional[bytes]:
        """What the radar sees around each public rain gauge at the gateway's last image (``.npz``), for the learned rain worked out in
        shadow (ADR 0113); ``None`` when the gateway does not work it out, or fails. Never an answer to a client."""
        try:
            response = await self._get(self._http_client(), f"{self.base_url}/v1/rain-model/inputs", follow_redirects=False)
            response.raise_for_status()
        except Exception:
            return None
        return response.content

    async def forecast_step(self, run: int, step: int) -> Any:
        """One quarter of an hour of a run of AROME-PI (UTC seconds; the first step is 1), as the gateway keeps it for the rain map, for the same
        shadow (ADR 0115). Raises when the gateway does not hold the run, or fails. Never an answer to a client."""
        query = {"run": str(run), "step": str(step)}
        response = await self._get(self._http_client(), f"{self.base_url}/v1/shortterm/grid", params=query, follow_redirects=False)
        response.raise_for_status()
        return response.json()

    async def tile(self, epoch: int, z: int, x: int, y: int, area: str = FRANCE) -> Optional[bytes]:
        """The PNG of a tile, in the classes of the legend, of the image of an area ending at ``epoch``: ``None`` when the gateway has no such image; raises when it fails."""
        body, _ = await self.tile_with_status(epoch, z, x, y, area)
        return body

    async def tile_with_status(
        self,
        epoch: int,
        z: int,
        x: int,
        y: int,
        area: str = FRANCE,
        *,
        complete: Optional[int] = None,
        style: str = CLASSES,
    ) -> tuple[Optional[bytes], Optional[bool]]:
        """The PNG of a radar tile and its upstream completeness (`True`, `False`, or `None` when the gateway omits the header)."""
        key_area = f"radar-prov:{area}" if complete == 0 else (f"radar-comp:{area}" if complete == 1 else area)
        body, _, upstream_complete = await self._tile((key_area, epoch, z, x, y, style))
        return body, upstream_complete

    async def nowcast_tile(self, epoch: int, z: int, x: int, y: int, run: int) -> tuple[Optional[bytes], bool]:
        """A PIAF forecast tile, for a map (``smooth``), ending at ``epoch``, asked of the gateway for the run ``run`` (the run of the frames this API lists),
        and whether the gateway drew it with that run.

        A new run every 5 minutes draws the same times again, so a tile is kept here under its run, and only when the gateway drew it with
        that run; a tile of another run (the gateway has the next one already, or its other process is a run behind) is relayed and not
        kept. ``None`` when the gateway has no such frame; raises on error.
        """
        body, exact, _ = await self._tile((f"{NOWCAST_KEY}:{run}", epoch, z, x, y, SMOOTH))
        return body, exact

    async def computed_tile(self, start: int, end: int, epoch: int, z: int, x: int, y: int, area: str = FRANCE) -> Optional[bytes]:
        """A tile, for a map (``smooth``), of the image computed at ``epoch`` between the measured ones ``start`` and ``end``: ``None`` when
        the gateway has no such image; raises when it fails. Not kept here: an animation has many times more of them than of measured
        tiles, which they would push out, and the gateway keeps them on disk. Counted in a budget of their own, for the same reason."""
        body, _, _ = await self._tile((f"{COMPUTED_KEY}:{area}:{start}:{end}", epoch, z, x, y, SMOOTH))
        return body

    async def _tile(self, key: TileKey) -> tuple[Optional[bytes], bool, Optional[bool]]:
        lookup_key = (key[0].removeprefix("radar-comp:"), *key[1:]) if key[0].startswith("radar-comp:") else key
        cached = self._tiles.get(lookup_key)
        if cached is not None:
            self._tiles.move_to_end(lookup_key)
            cached_complete: Optional[bool] = False if lookup_key[0].startswith("radar-prov:") else (True if key[0].startswith("radar-comp:") else None)
            return cached, True, cached_complete
        task = self._tiles_inflight.get(key)
        if task is None:
            task = asyncio.ensure_future(self._fetch_tile(key))
            self._tiles_inflight[key] = task
            task.add_done_callback(lambda _t, k=key: self._tiles_inflight.pop(k, None))
        return await asyncio.shield(task)

    async def _fetch_tile(self, key: TileKey) -> tuple[Optional[bytes], bool, Optional[bool]]:
        """The tile of ``key`` from the gateway, whether it matches the requested PIAF run, and its upstream completeness."""
        area_key, epoch, z, x, y, style = key
        client = self._tile_http_client()
        run: Optional[str] = None
        want_complete: Optional[int] = None
        area = area_key
        if area_key.startswith("radar-prov:"):
            area = area_key.split(":", 1)[1]
            want_complete = 0
        elif area_key.startswith("radar-comp:"):
            area = area_key.split(":", 1)[1]
            want_complete = 1

        stamp = f"{epoch}-{want_complete}" if want_complete is not None else str(epoch)
        if area_key.startswith(NOWCAST_KEY + ":"):
            run = area_key.split(":", 1)[1]
            path = f"/v1/rain-nowcast/tiles/{epoch}/{z}/{x}/{y}.png"
        elif area_key.startswith(COMPUTED_KEY + ":"):
            _, area, start, end = area_key.split(":")
            path = f"/v1/radar/{area}/computed/{start}/{end}/{epoch}/{z}/{x}/{y}.png"
        elif area == FRANCE:
            path = f"/v1/radar/tiles/{stamp}/{z}/{x}/{y}.png"
        else:
            path = f"/v1/radar/{area}/tiles/{stamp}/{z}/{x}/{y}.png"
        url = f"{self.base_url}{path}"
        params = {} if run is None else {"run": run}
        if style != CLASSES:
            params["style"] = style
        # A kept connection the gateway closed just as the request left is asked once more by ``_get``.
        computed = area_key.startswith(COMPUTED_KEY + ":")
        response = await self._get(client, url, params=params or None, budget=self.computed_budget if computed else None)
        if response.status_code == 404:
            return None, False, None
        response.raise_for_status()
        body = response.content
        if not body.startswith(PNG_SIGNATURE) or len(body) > MAX_TILE_BYTES:
            raise ValueError("radar tile: the gateway did not answer a PNG of a reasonable size")
        # The gateway names the run that drew a PIAF tile (`X-Piaf-Run`); an older gateway names none: not that run's for sure.
        exact = run is None or response.headers.get("x-piaf-run") == run
        raw_complete = response.headers.get("x-radar-complete")
        upstream_complete: Optional[bool] = None if raw_complete is None else (raw_complete != "0")
        if want_complete == 1 and upstream_complete is False:
            return None, False, False
        # Bare URLs never cache provisional merged Europe tiles (`X-Radar-Complete: 0`); provisional-pinned (`-0`) keys are isolated.
        cacheable = exact and (upstream_complete is not False or want_complete == 0) and not computed
        if cacheable:
            store_key = (area, epoch, z, x, y, style) if want_complete == 1 else key
            self._tiles[store_key] = body
            while len(self._tiles) > TILE_CACHE_ENTRIES:
                self._tiles.popitem(last=False)
        return body, exact, upstream_complete

    def _tile_http_client(self) -> httpx.AsyncClient:
        """The client of the tiles (one for the life of the collector, so its connections to the gateway are kept and reused)."""
        if self._external_client is not None:
            return self._external_client
        if self._tile_client is None:
            self._tile_client = httpx.AsyncClient(
                timeout=httpx.Timeout(TILE_TIMEOUT_S, connect=TILE_CONNECT_TIMEOUT_S),
                # The limits go to the transport: a client given a transport ignores its own. Default numbers, longer keep-alive.
                transport=httpx.AsyncHTTPTransport(
                    retries=TILE_CONNECT_RETRIES,
                    limits=httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=TILE_KEEPALIVE_S),
                ),
                headers={"User-Agent": build_user_agent(), "Accept": "image/png"},
                follow_redirects=False,
            )
        return self._tile_client

    async def aclose(self) -> None:
        if self._tile_client is not None:
            await self._tile_client.aclose()
            self._tile_client = None
        await super().aclose()
