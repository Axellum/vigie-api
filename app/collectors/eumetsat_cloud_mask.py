"""EUMETSAT: whether Meteosat sees a cloud over France, one image every 15 minutes (ADR 0134).

**What is read.** The Cloud Mask of Meteosat at 0 degree (layer ``msg_fes:clm`` of EUMETView's public WMS, ``view.eumetsat.int``, no
registration), over metropolitan France only, as a small image: about 9 KB. Its colours are exact: white is a cloud, green clear land,
blue clear sea. Any other colour is unknown, never clear.

**The time of the image** is the one the answer says (``Warning: 99 Nearest value used: time=...``): the server gives the nearest image it has
when the one asked is missing, without an error. An answer that does not say its time is refused. An error comes as XML with a status of 200.

**When.** An image is there 18 to 19 minutes after its time (measured on 2026-12-26).

**Licence.** CC BY 4.0 with an attribution (Data Policy, articles 4 to 6), see ``app/attribution.py``.

**Load.** One request every 15 minutes for everyone (96 a day), whoever asks for a place.
"""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
import numpy as np

from app import clock
from app.collectors.base import BaseCollector, CollectorUnavailableError, parse_iso_utc
from app.services.rain_now import _unfilter

URL = "https://view.eumetsat.int/geoserver/ows"
LAYER = "msg_fes:clm"
STEP_S = 900
#: South, west, north, east: metropolitan France and Corsica.
SOUTH, WEST, NORTH, EAST = 40.8, -6.0, 51.6, 10.4
LAT_STEP, LON_STEP = 0.03, 0.04
ROWS, COLUMNS = 360, 410
CLEAR, CLOUD, UNKNOWN = 0, 1, 255
COLOURS = {(255, 255, 255): CLOUD, (0, 192, 0): CLEAR, (0, 0, 255): CLEAR}
#: An image with fewer clouds than this, from the Atlantic to the Alps and the North Sea, is not believed.
EMPTY = 0.01
#: An image dated later than this is not believed.
AHEAD_S = 60
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_TIME = re.compile(r"time=([0-9TZ:.-]+)")


@dataclass(frozen=True)
class CloudMask:
    """One image: ``cells`` (rows from north to south, columns from west to east) holds ``CLEAR``, ``CLOUD`` or ``UNKNOWN``."""

    image_utc: int
    cells: np.ndarray


def cells_of(png: bytes) -> np.ndarray:
    """The image as ``CLEAR``, ``CLOUD`` and ``UNKNOWN``. ``ValueError`` when it is not the 8-bit image with a palette that was asked."""
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"not an image: {png[:200]!r}")
    position, header, palette, alpha, data = 8, b"", b"", b"", bytearray()
    while position + 8 <= len(png):
        length = int.from_bytes(png[position : position + 4], "big")
        kind, body = png[position + 4 : position + 8], png[position + 8 : position + 8 + length]
        position += 12 + length
        if kind == b"IHDR":
            header = body
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            alpha = body
        elif kind == b"IDAT":
            data += body
    if len(header) != 13 or struct.unpack(">IIBBBBB", header) != (COLUMNS, ROWS, 8, 3, 0, 0, 0):
        raise ValueError("the cloud image has not the size or the format asked")
    meaning = np.full(256, UNKNOWN, np.uint8)
    for i in range(min(256, len(palette) // 3)):
        if i >= len(alpha) or alpha[i] == 255:
            meaning[i] = COLOURS.get((palette[3 * i], palette[3 * i + 1], palette[3 * i + 2]), UNKNOWN)
    try:
        raw = zlib.decompress(bytes(data))
    except zlib.error as error:
        raise ValueError(f"the cloud image is cut or damaged: {error}") from None
    cells: np.ndarray = meaning[np.frombuffer(b"".join(_unfilter(raw, COLUMNS, ROWS)), np.uint8).reshape(ROWS, COLUMNS)]
    if (cells == UNKNOWN).mean() > 0.5:
        raise ValueError("the colours of the cloud image are not those of the cloud mask")
    # Two images of some 1,600 of 2026 came without a single cloud, the one before and the one after having over 90 %. The clearest true one had 16 %.
    if (cells == CLOUD).mean() < EMPTY:
        raise ValueError("no cloud in the whole cloud image: it is empty, not a clear sky")
    return cells


def time_of(response: httpx.Response) -> int:
    """The time of the image that was given."""
    said = _TIME.search(response.headers.get("Warning", ""))
    image_utc = parse_iso_utc(said.group(1)) if said else None
    if image_utc is None:
        raise ValueError("the answer does not say the time of its image")
    return image_utc


class EumetsatCloudMaskCollector(BaseCollector[CloudMask]):
    """The image of a given time, or the nearest one the server has."""

    listed = False  # read in shadow, it is counted in the metrics only

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="eumetsat_cloud_mask",
            name="EUMETSAT Meteosat Cloud Mask (EUMETView)",
            domain="weather",
            ttl_seconds=STEP_S,
            timeout_seconds=TIMEOUT,
            http_client=http_client,
        )

    async def near(self, asked_utc: int) -> CloudMask:
        """An answer kept from an earlier read is not one: ``CollectorUnavailableError``."""
        fetched = await self.fetch_ex(force_refresh=True, asked_utc=asked_utc)
        if fetched.stale:
            raise CollectorUnavailableError(self.last_error or "the cloud image was not given")
        return fetched.value

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> CloudMask:
        asked = datetime.fromtimestamp(int(kwargs["asked_utc"]), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        params = {
            "service": "WMS",
            "version": "1.3.0",
            "request": "GetMap",
            "layers": LAYER,
            "styles": "",
            "crs": "EPSG:4326",
            "bbox": f"{SOUTH},{WEST},{NORTH},{EAST}",
            "width": str(COLUMNS),
            "height": str(ROWS),
            "format": "image/png8",
            "time": asked,
        }
        response = await self._get(client, URL, params=params)
        response.raise_for_status()
        cells = await clock.run_blocking(cells_of, response.content)
        image_utc = time_of(response)
        if image_utc > clock.wall() + AHEAD_S:
            raise ValueError("the cloud image is dated in the future")
        return CloudMask(image_utc, cells)


class ServedCloudMaskCollector(EumetsatCloudMaskCollector):
    """The same when answers use it: in the public lists of the sources."""

    listed = True
