"""DWD: the lightning seen by Meteosat's Lightning Imager over France and around (ADR 0064).

**What is read.** The DWD's public GeoServer (``maps.dwd.de``, no registration) holds the last 72 hours of the flashes of the
Lightning Imager of MTG-I1 over Europe, as a layer of outlines (``dwd:Accumulated_Flash_Geometry``, WFS). No page describing its fields was
found; what follows was read in its answers on 2026-12-23:

- one row is a flash in one image of the last five minutes: ``GROUP_END_TIME`` is the time of the **image** (about one a minute; the
  longest gap in 72 hours was five minutes and a half), and ``NORMALIZED_GROUP_TIME`` how recent the flash is in it, from 1 (now) to 0
  (five minutes ago). The time of the flash is worked out: the time of the image less ``(1 - NORMALIZED_GROUP_TIME)`` times five minutes;
- so the same flash comes back in up to five images, at the same time to the second: it is kept once;
- the frame of the outline (``bbox``) comes without the outline itself, which is five times heavier and not asked for. **Its order is south,
  west, north, east**, not that of GeoJSON: a row whose place is not in the box asked for is refused, so a change of order would show;
- a number (``FLASH_ID``) keeps one frame, but nearly half of them come back at another time (1,548 of 3,442 in four days), up to four
  minutes apart. The service does not say whether that is one long flash or several in a row at the same place: each time is kept, under
  the same number.

**What it is not.** Lightning seen from space, between clouds as well as to the ground, and an area rather than a point: not a strike, and
not a warning. The newest image is about a minute old when it is asked for; read every five minutes, the one held here is about four minutes old
(ADR 0064). "No flash" is only known when the layer is up to date, which an empty answer does not say: the time of the newest image, anywhere in
the layer, is read first, and goes with the flashes.

**Licence.** The service names https://www.dwd.de/copyright as its access constraints: CC BY 4.0 with a source note. EUMETSAT's Data Policy
grants the derived products of the instrument under CC BY 4.0 as well, with an attribution: both are in the credit (``app/attribution.py``).

**Load.** Two requests every five minutes. The server is slow (4 to 35 seconds) and sometimes closes the connection before the end.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import BaseCollector, CollectorUnavailableError, optional_float, parse_iso_utc

URL = "https://maps.dwd.de/geoserver/dwd/ows"
LAYER = "dwd:Accumulated_Flash_Geometry"
FIELDS = "FLASH_ID,GROUP_END_TIME,NORMALIZED_GROUP_TIME"
#: South, west, north, east: France, and what can reach it in an hour or two. In a filter of this server the latitude comes first: the other
#: way round, it answers "nothing" and no error.
BOX = (40.0, -8.0, 53.0, 12.0)
#: A flash at the edge of the box has its middle a little outside.
EDGE_DEG = 2.0
READ_EVERY_S = 300
IMAGE_SPAN_S = 300.0
#: An answer is cut at this many rows (about 5 MB), the oldest first: the rest is read at once, from where it stopped.
MAX_ROWS = 20_000
#: The images of the last minutes are asked again at the next read: one could come late.
OVERLAP_S = 300
#: An image dated later than this is not believed: the reads that follow would start from the future, and find nothing.
AHEAD_S = 600
#: This server needs more than the few seconds the others take.
TIMEOUT = httpx.Timeout(60.0, connect=15.0)
KM_PER_DEGREE = 111.2


@dataclass(frozen=True)
class Flash:
    """One flash at one time: the middle of its frame, and half the diagonal of the frame (no part of the flash is farther)."""

    flash_id: int
    time_utc: int
    lat: float
    lon: float
    radius_km: float


@dataclass(frozen=True)
class LightningRead:
    """The flashes of the images after ``since_utc``, up to ``layer_utc``: the newest image that was there, or the last one read whole
    when the answer was cut (``complete`` is then false)."""

    since_utc: int
    layer_utc: int
    complete: bool
    flashes: tuple[Flash, ...]


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rows_of(content: bytes) -> tuple[list[Any], bool]:
    """The rows of an answer, and whether they are all there. ``ValueError`` for anything that is not GeoJSON (the server says its own errors in
    XML, with a status of 400)."""
    try:
        body = json.loads(content)
    except ValueError:
        raise ValueError(f"not a GeoJSON answer: {content[:200]!r}") from None
    features = body.get("features") if isinstance(body, Mapping) else None
    if not isinstance(features, list):
        raise ValueError("the answer has no list of features")
    matched = body.get("numberMatched")  # the server could cut an answer shorter than asked: it says how many rows there are
    return features, len(features) >= matched if isinstance(matched, int) else len(features) < MAX_ROWS


def _properties(row: Any) -> Mapping[str, Any]:
    properties = row.get("properties") if isinstance(row, Mapping) else None
    return properties if isinstance(properties, Mapping) else {}


def image_time(row: Any) -> Optional[int]:
    return parse_iso_utc(_properties(row).get("GROUP_END_TIME"))


def _frame(row: Any) -> Optional[tuple[float, float, float, float]]:
    """South, west, north, east of the flash, or ``None`` when it is not a frame in or at the edge of the box asked for."""
    bbox = row.get("bbox") if isinstance(row, Mapping) else None
    values = [optional_float(v) for v in bbox] if isinstance(bbox, list) else []
    if len(values) != 4 or any(v is None for v in values):
        return None
    south, west, north, east = (float(v) for v in values if v is not None)
    in_box = BOX[0] - EDGE_DEG <= (south + north) / 2 <= BOX[2] + EDGE_DEG and BOX[1] - EDGE_DEG <= (west + east) / 2 <= BOX[3] + EDGE_DEG
    return (south, west, north, east) if in_box and south <= north and west <= east else None


def parse_flash(row: Any) -> Optional[Flash]:
    """One row, or ``None`` when its number, its time or its place cannot be read: nothing is guessed."""
    properties = _properties(row)
    number, image, recent = optional_float(properties.get("FLASH_ID")), image_time(row), optional_float(properties.get("NORMALIZED_GROUP_TIME"))
    frame = _frame(row)
    if number is None or image is None or recent is None or not 0.0 <= recent <= 1.0 or frame is None:
        return None
    south, west, north, east = frame
    lat = (south + north) / 2
    radius = math.hypot(north - south, (east - west) * math.cos(math.radians(lat))) / 2 * KM_PER_DEGREE
    return Flash(int(number), round(image - (1.0 - recent) * IMAGE_SPAN_S), lat, (west + east) / 2, radius)


def parse_flashes(rows: list[Any]) -> tuple[Flash, ...]:
    """Each flash once for each of its times. ``ValueError`` when there are rows and none can be read: the layer has changed."""
    found = {(flash.flash_id, flash.time_utc): flash for flash in map(parse_flash, rows) if flash is not None}
    if rows and not found:
        raise ValueError(f"none of the {len(rows)} rows of the lightning layer could be read")
    return tuple(sorted(found.values(), key=lambda flash: (flash.time_utc, flash.flash_id)))


def parse_read(content: bytes, since: int, layer: int) -> LightningRead:
    """The answer for the images after ``since`` up to ``layer``, the newest one."""
    rows, complete = rows_of(content)
    flashes = parse_flashes(rows)
    if complete:
        return LightningRead(since, layer, True, flashes)
    images = sorted({at for at in map(image_time, rows) if at is not None})
    if not images:
        raise ValueError("the answer is cut and holds no row that says its time")
    # The last image may be cut: the next read takes it again, unless it fills the answer alone (what is left out comes back in the next ones).
    return LightningRead(since, images[-2] if len(images) > 1 else images[-1], False, flashes)


class DwdLightningCollector(BaseCollector[LightningRead]):
    """The flashes over France and around since a given time."""

    shown_as = "DWD lightning seen by Meteosat (maps.dwd.de), in shadow"
    listed = False  # read in shadow, it is counted in the metrics only (ADR 0064)

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="dwd_lightning",
            name=self.shown_as,
            domain="weather",
            ttl_seconds=READ_EVERY_S,
            timeout_seconds=TIMEOUT,
            http_client=http_client,
        )

    async def since(self, since_utc: int) -> LightningRead:
        """What came after ``since_utc``. An answer kept from an earlier read is not one: ``CollectorUnavailableError``."""
        fetched = await self.fetch_ex(force_refresh=True, since_utc=since_utc)
        if fetched.stale:
            raise CollectorUnavailableError(self.last_error or "the lightning layer did not answer")
        return fetched.value

    async def _ask(self, client: httpx.AsyncClient, **params: str) -> bytes:
        asked = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": LAYER, "outputFormat": "application/json"}
        response = await self._get(client, URL, params={**asked, **params})
        response.raise_for_status()
        return response.content

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> LightningRead:
        since = int(kwargs["since_utc"])
        newest, _ = rows_of(await self._ask(client, count="1", sortBy="GROUP_END_TIME D", propertyName="GROUP_END_TIME"))
        layer = image_time(newest[0]) if newest else None
        if layer is None:
            raise ValueError("the lightning layer does not say the time of its newest image")
        if layer > clock.wall() + AHEAD_S:
            raise ValueError(f"the newest image of the lightning layer is dated {_iso(layer)}, in the future")
        south, west, north, east = BOX
        where = f"BBOX(GEOM,{south},{west},{north},{east}) AND GROUP_END_TIME > '{_iso(since)}' AND GROUP_END_TIME <= '{_iso(layer)}'"
        content = await self._ask(client, count=str(MAX_ROWS), sortBy="GROUP_END_TIME", propertyName=FIELDS, cql_filter=where)
        return await clock.run_blocking(parse_read, content, since, layer)
