"""Whether it rains now at a place, read on the latest radar image (ADR 0082).

The rain of the next minutes (``rain_nowcast`` of ``GET /v1/point``, ``GET /v1/rain/soon``) is a forecast: Météo-France's PIAF over
metropolitan France and Corsica, published 15 to 19 minutes after its time, so its step of "now" is a forecast made at least a quarter
of an hour before. On 2026-12-13 a shower of 0.5 to 8 mm/h measured by the radar fell for twenty minutes on a place whose PIAF said
dry at every step of "now". The radar mosaic of Météo-France is published about two minutes after the end of its 5 minutes of rain:
what it measured is what this module reads, and what "it rains now" means in this API.

**What is read.** The tiles of the gateway (``MeteoFranceRadarCollector.tile``, the same images and the same cache as the radar map),
zoom ``ZOOM``: 256 px PNG with a palette whose index is the intensity class of the 500 m cell of the mosaic under each pixel (the
gateway draws a cell per pixel up to that zoom, about 220 m a pixel in France). A colour is turned back into the lowest rate of its
class with the legend the gateway gives with its images (``RadarFrames.legend``): nothing is read finer than the classes the map
shows. A place beyond the range of the radars is drawn transparent like a dry one: only the places where Vigie reads the rain of the
next minutes from Météo-France are read (``measured_area_of``), where the mosaic covers the land.

**The rule.** It rains at the place when the latest image (ending at most ``MAX_AGE_S`` ago) measured at least ``AT_POINT_MM_H``
(the first class of the map) in the pixel of the place, or at least ``NEAR_MM_H`` within ``NEAR_RADIUS_M``: the drops measured some
hundreds of metres up drift with the wind before they reach the ground, and a place lies anywhere in its 500 m cell. When the tiles of
the latest image cannot be read, the image before it is read, if it is recent enough. Nothing is read: ``None`` (unknown), never dry.

**The forecast's step of now, with a shower close by** (ADR 0100, amending ADR 0082). An image ends 2 to 3 minutes before it can be
read, and a shower of 5 to 10 minutes was often shown once it was over (2026-12-20). So in metropolitan France and Corsica, where the
forecast is PIAF, it also rains at the place when the forecast's 5-minute step holding now is at least ``FORECAST_NOW_MM_H`` and the
latest image measured at least ``FAR_MM_H`` within ``FAR_RADIUS_M``: a shower the radar sees around the place, that the forecast puts
on it now (``RainNow.wet_with``). In the Antilles the steps are the radar itself, extended by Vigie: the disc is not read there. Rain measured on
the place still says rain whatever the forecast says, and a forecast of rain with no shower within ``FAR_RADIUS_M`` is still not rain
now.

**The intensity of the rain of now** (ADR 0101, amending ADR 0082). Where the radar measures rain on the place, the model's rain and
showers take the intensity of the rate measured (``code_of_measured_intensity``): on 2026-12-20 the model said a slight rain under a
shower of 16 to 32 mm/h. The model keeps the kind (rain or showers, thunderstorm, snow, freezing rain); a rain now said by the
forecast's step and a shower close by alone leaves the model's code as it is.
"""

from __future__ import annotations

import asyncio
import math
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Optional

from app.collectors.meteo_gateway import in_piaf_box
from app.collectors.meteofrance_radar import FRANCE, LegendClass, MeteoFranceRadarCollector
from app.collectors.radar_half_hour import island_of

ZOOM = 9
TILE = 256
MAX_AGE_S = 15 * 60
AT_POINT_MM_H = 0.1
NEAR_MM_H = 0.5
NEAR_RADIUS_M = 1000.0
FAR_MM_H = 0.5
FAR_RADIUS_M = 5000.0
FORECAST_NOW_MM_H = 0.1
TIMEOUT_S = 4.0
# The tiles only the disc of ``FAR_RADIUS_M`` needs are asked with the others, and waited for at most this long once the tiles of the
# place are in, so a slow one never costs the reading of the place.
FAR_WAIT_S = 1.0
_MARGIN_S = 0.25  # what is kept of ``TIMEOUT_S`` for the reading of the pixels
STEP_S = 300  # the steps of the rain of the next minutes
IMAGES_TRIED = 2
_METRES_PER_PIXEL_AT_ZOOM_0 = 156543.03392
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class RainNow:
    """What the radar measured at a place in one image: the lowest rate of the class of the pixel of the place, and the strongest
    class within ``NEAR_RADIUS_M`` and within ``FAR_RADIUS_M`` (mm/h, 0 when nothing was measured; ``far_mm_h`` ``None`` when the
    wider disc was not read: outside metropolitan France and Corsica, or a tile of it not read in time)."""

    image_utc: int  # the end of the 5 minutes of rain of the image (UTC epoch seconds)
    at_mm_h: float
    near_mm_h: float
    far_mm_h: Optional[float] = None

    @property
    def wet(self) -> bool:
        """Rain measured on the place (ADR 0082)."""
        return self.at_mm_h >= AT_POINT_MM_H or self.near_mm_h >= NEAR_MM_H

    def wet_with(self, forecast_now_mm_h: Optional[float]) -> bool:
        """Whether it rains now, the forecast's step of now (mm/h, ``None`` when there is none) taken in (ADR 0100): rain measured on
        the place, or a wet step of now with a shower measured within ``FAR_RADIUS_M``."""
        return self.wet or self.forecast_wet(forecast_now_mm_h)

    def forecast_wet(self, forecast_now_mm_h: Optional[float]) -> bool:
        """The forecast's step of now is wet and the radar measured a shower within ``FAR_RADIUS_M``."""
        return (
            forecast_now_mm_h is not None
            and forecast_now_mm_h >= FORECAST_NOW_MM_H
            and self.far_mm_h is not None
            and self.far_mm_h >= FAR_MM_H
        )

    @property
    def dry_around(self) -> bool:
        """Nothing at all measured within ``NEAR_RADIUS_M``: not even the lightest class."""
        return self.near_mm_h <= 0.0


def forecast_step_now(start_utc: Optional[int], rates: Optional[Sequence[float]], now_s: Optional[float]) -> Optional[float]:
    """The rate (mm/h) of the 5-minute step of ``rates`` (the first starting at ``start_utc``) that holds ``now_s``; ``None`` when no
    step holds it."""
    if start_utc is None or rates is None or now_s is None or now_s < start_utc:
        return None
    i = int((now_s - start_utc) // STEP_S)
    return float(rates[i]) if i < len(rates) else None


def measured_area_of(lat: float, lon: float) -> Optional[str]:
    """The radar area read for a place: ``antilles`` on the islands whose rain is extended, ``france`` where PIAF is read; else ``None``
    (no rain of the next minutes from Météo-France there, and a radar that may not see the place)."""
    if island_of(lat, lon) is not None:
        return "antilles"
    if in_piaf_box(lat, lon):
        return FRANCE
    return None


# ------------------------------------------------------------------------------------------------ the tiles


def _unfilter(raw: bytes, width: int, height: int) -> list[bytes]:
    """The rows of an 8-bit, one-byte-per-pixel PNG image, its filters undone (PNG specification, section 9)."""
    stride = width + 1
    if len(raw) != stride * height:
        raise ValueError("radar tile: the image data has not the size of the image")
    rows: list[bytes] = []
    previous = bytes(width)
    for r in range(height):
        kind = raw[r * stride]
        line = bytearray(raw[r * stride + 1 : (r + 1) * stride])
        if kind == 1:
            for i in range(1, width):
                line[i] = (line[i] + line[i - 1]) & 0xFF
        elif kind == 2:
            for i in range(width):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif kind == 3:
            for i in range(width):
                left = line[i - 1] if i else 0
                line[i] = (line[i] + (left + previous[i]) // 2) & 0xFF
        elif kind == 4:
            for i in range(width):
                a = line[i - 1] if i else 0
                b = previous[i]
                c = previous[i - 1] if i else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 0xFF
        elif kind != 0:
            raise ValueError("radar tile: unknown PNG filter")
        previous = bytes(line)
        rows.append(previous)
    return rows


def tile_rates(png: bytes, legend: Sequence[LegendClass]) -> tuple[int, list[bytes], list[float]]:
    """The size, rows of palette indices and the rate of each index (mm/h, the lowest of its class; 0 for a transparent index) of
    a radar tile of the gateway. ``ValueError`` when it is not a PNG with a palette whose colours are those of ``legend``."""
    if not png.startswith(_PNG_SIGNATURE):
        raise ValueError("radar tile: not a PNG")
    pos, header, palette, alpha, data = 8, None, b"", b"", bytearray()
    while pos + 8 <= len(png):
        (length,) = struct.unpack(">I", png[pos : pos + 4])
        kind, body = png[pos + 4 : pos + 8], png[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            alpha = body
        elif kind == b"IDAT":
            data += body
        elif kind == b"IEND":
            break
    if header is None:
        raise ValueError("radar tile: no header")
    width, height, depth, colour, _, _, interlace = header
    if depth != 8 or colour != 3 or interlace != 0 or not palette or len(palette) % 3:
        raise ValueError("radar tile: not an 8-bit image with a palette")
    by_colour = {c.color.lower(): c.min_mm_h for c in legend}
    rates: list[float] = []
    for i in range(len(palette) // 3):
        opacity = alpha[i] if i < len(alpha) else 255
        colour_hex = "#%02x%02x%02x" % tuple(palette[3 * i : 3 * i + 3])
        if opacity == 0:
            rates.append(0.0)
        elif colour_hex in by_colour:
            rates.append(by_colour[colour_hex])
        else:
            raise ValueError("radar tile: a colour that is not in the legend")
    rows = _unfilter(zlib.decompress(bytes(data)), width, height)
    for row in rows:
        if max(row, default=0) >= len(rates):
            raise ValueError("radar tile: an index beyond the palette")
    return width, rows, rates


def _pixel(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    """The position of a place in the pixels of the whole Web Mercator map at ``zoom`` (x to the east, y to the south)."""
    size = TILE * 2**zoom
    lat = max(-85.0, min(85.0, lat))
    x = (lon + 180.0) / 360.0 * size
    y = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * size
    return x, y


def _tiles_around(x: float, y: float, radius: float) -> set[tuple[int, int]]:
    return {
        (tx, ty)
        for tx in range(int((x - radius) // TILE), int((x + radius) // TILE) + 1)
        for ty in range(int((y - radius) // TILE), int((y + radius) // TILE) + 1)
    }


async def _read_image(
    collector: MeteoFranceRadarCollector,
    area: str,
    epoch: int,
    legend: Sequence[LegendClass],
    lat: float,
    lon: float,
    zoom: int,
    deadline: Optional[float] = None,
) -> Optional[RainNow]:
    """The radar at a place in one image, or ``None`` when a tile within ``NEAR_RADIUS_M`` is not served. The tiles only the disc of
    ``FAR_RADIUS_M`` needs (read in metropolitan France and Corsica only) are asked at the same time and waited for at most
    ``FAR_WAIT_S`` once the others are in, and before ``deadline`` (the loop's clock); one that is not served in time, fails or is not
    a drawing of the gateway leaves ``far_mm_h`` unknown, never the rest."""
    x, y = _pixel(lat, lon, zoom)
    metres = _METRES_PER_PIXEL_AT_ZOOM_0 * math.cos(math.radians(lat)) / 2**zoom
    near_radius, far_radius = NEAR_RADIUS_M / metres, FAR_RADIUS_M / metres
    needed = sorted(_tiles_around(x, y, near_radius))
    wide = area == FRANCE
    beside = sorted(_tiles_around(x, y, far_radius) - set(needed)) if wide else []
    others = {key: asyncio.ensure_future(collector.tile(epoch, zoom, key[0], key[1], area)) for key in beside}
    tiles: dict[tuple[int, int], tuple[int, list[bytes], list[float]]] = {}
    try:
        pngs = await asyncio.gather(*(collector.tile(epoch, zoom, tx, ty, area) for tx, ty in needed))
        for key, png in zip(needed, pngs, strict=True):
            if png is None:
                return None
            tiles[key] = tile_rates(png, legend)
        if others:
            loop = asyncio.get_running_loop()
            wait = FAR_WAIT_S if deadline is None else max(0.0, min(FAR_WAIT_S, deadline - loop.time()))
            await asyncio.wait(others.values(), timeout=wait)
        for key, task in others.items():
            if not task.done() or task.cancelled() or task.exception() is not None:
                continue
            png = task.result()
            if png is not None:
                try:
                    tiles[key] = tile_rates(png, legend)
                except (ValueError, zlib.error, struct.error):  # not a drawing of the gateway, its data or its chunks broken
                    pass
    finally:
        for task in others.values():
            if not task.done():
                task.cancel()  # the download itself goes on for the cache (``MeteoFranceRadarCollector._tile`` shields it)
            elif not task.cancelled():
                task.exception()  # read, so that a failure is not reported as never retrieved

    def rate(px: int, py: int) -> Optional[float]:
        tile = tiles.get((px // TILE, py // TILE))
        if tile is None:
            return None
        width, rows, rates = tile
        if width != TILE:  # a tile drawn smaller than a full one holds no rain (the gateway draws its tiles full)
            return 0.0
        return rates[rows[py % TILE][px % TILE]]

    def strongest(radius: float) -> Optional[float]:
        best = 0.0
        for px in range(int(x - radius), int(x + radius) + 1):
            for py in range(int(y - radius), int(y + radius) + 1):
                if (px + 0.5 - x) ** 2 + (py + 0.5 - y) ** 2 <= radius * radius:
                    found = rate(px, py)
                    if found is None:
                        return None
                    best = max(best, found)
        return best

    at = rate(int(x), int(y)) or 0.0
    near = max(strongest(near_radius) or 0.0, at)
    far = strongest(far_radius) if wide else None
    return RainNow(image_utc=epoch, at_mm_h=at, near_mm_h=near, far_mm_h=None if far is None else max(far, near))


async def _measure(
    collector: MeteoFranceRadarCollector, lat: float, lon: float, now_s: float, deadline: Optional[float] = None
) -> Optional[RainNow]:
    area = measured_area_of(lat, lon)
    if area is None:
        return None
    frames = await collector.frames(area)
    if frames is None or not frames.legend:
        return None
    zoom = max(frames.min_zoom, min(ZOOM, frames.max_zoom))
    for epoch in list(reversed(frames.epochs))[:IMAGES_TRIED]:
        if epoch < now_s - MAX_AGE_S:
            break
        reading = await _read_image(collector, area, epoch, frames.legend, lat, lon, zoom, deadline)
        if reading is not None:
            return reading
    return None


async def measured_rain_now(
    collector: Optional[MeteoFranceRadarCollector], lat: float, lon: float, now_s: float
) -> Optional[RainNow]:
    """What the radar measured at a place in its latest image, or ``None`` when it cannot be known now (no gateway, a place where
    the radar is not read, no image of the last ``MAX_AGE_S``, a tile that fails or is slow)."""
    if collector is None:
        return None
    deadline = asyncio.get_running_loop().time() + TIMEOUT_S - _MARGIN_S
    try:
        return await asyncio.wait_for(_measure(collector, lat, lon, now_s, deadline), timeout=TIMEOUT_S)
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------ the weather code of now

# The WMO codes of rain the radar replaces when it measures nothing at all around the place (drizzle, too fine for the radar, freezing
# rain, snow and thunderstorms are left to the model).
RAIN_CODES = frozenset({61, 63, 65, 80, 81, 82})
# The WMO codes of precipitation: one of them is kept when the radar measures rain (the model knows rain from snow or a thunderstorm),
# but for the intensity of its rain (``RAIN_FAMILIES``, ADR 0101).
PRECIPITATION_CODES = frozenset({*range(51, 68), *range(71, 78), *range(80, 87), 95, 96, 99})
# The families of rain of the model, slight, moderate and heavy: rain and showers. Where the radar measures rain on the place, the
# family is the model's and the intensity the radar's (ADR 0101).
RAIN_FAMILIES = ((61, 63, 65), (80, 81, 82))
# Drizzle: kept under a slight rate (the radar cannot tell it from a slight rain), rain from a moderate one (ADR 0101).
DRIZZLE_CODES = frozenset({51, 53, 55})
CLOUDY_CODE = 3  # overcast: what is left of a sky the model said rainy when the radar measures no rain
SNOW_BELOW_C = 0.5
# The bounds of the intensity of the rain of now (mm/h): slight below ``MODERATE_FROM_MM_H``, moderate below ``HEAVY_FROM_MM_H``, heavy
# from it. The radar's rate is the lowest of its class (ADR 0082): the bounds of the WMO (2.5 and 7.6 mm/h) set on the edges of the
# classes, each class where most of it lies (the class of 2 to 4 mm/h is moderate, the one of 8 to 16 heavy; ADR 0101).
MODERATE_FROM_MM_H = 2.0
HEAVY_FROM_MM_H = 8.0


def intensity_of(rate_mm_h: float) -> int:
    """0 for a slight rain, 1 for a moderate one, 2 for a heavy one (``MODERATE_FROM_MM_H``, ``HEAVY_FROM_MM_H``)."""
    return 0 if rate_mm_h < MODERATE_FROM_MM_H else 1 if rate_mm_h < HEAVY_FROM_MM_H else 2


def measured_rate(rain_now: RainNow) -> float:
    """The rate the radar measured on the place (``RainNow.wet``): the strongest class within ``NEAR_RADIUS_M``, the pixel of the
    place included, whether that pixel is wet or dry. The drops measured some hundreds of metres up drift with the wind, and a place
    lies anywhere in its 500 m cell (ADR 0082, 0101)."""
    return max(rain_now.at_mm_h, rain_now.near_mm_h)


def code_of_measured_rain(rain_now: RainNow, temp_c: Optional[float], forecast_now_mm_h: Optional[float] = None) -> int:
    """The WMO code of the rain of now: slight, moderate or heavy (``intensity_of``), as snow under ``SNOW_BELOW_C``. Its rate is the
    radar's on the place (``RainNow.wet``), else the forecast's step of now (``RainNow.forecast_wet``)."""
    rate = measured_rate(rain_now) if rain_now.wet else forecast_now_mm_h or 0.0
    level = intensity_of(rate)
    snow = temp_c is not None and temp_c < SNOW_BELOW_C
    return (71, 73, 75)[level] if snow else (61, 63, 65)[level]


def code_of_measured_intensity(model_code: int, rain_now: RainNow) -> int:
    """The model's code with the intensity of the rain the radar measured on the place (``RainNow.wet``, ADR 0101): rain and showers
    keep their family; drizzle becomes rain at a moderate or heavy rate; any other code (thunderstorms, snow, freezing rain) is kept."""
    level = intensity_of(measured_rate(rain_now))
    for family in RAIN_FAMILIES:
        if model_code in family:
            return family[level]
    if model_code in DRIZZLE_CODES and level > 0:
        return RAIN_FAMILIES[0][level]
    return model_code


def weather_code_now(
    model_code: Optional[int], rain_now: Optional[RainNow], temp_c: Optional[float], forecast_now_mm_h: Optional[float] = None
) -> Optional[int]:
    """The weather code of now: the model's, unless the radar says otherwise. Rain now (``RainNow.wet_with`` the forecast's step of
    now, ``forecast_now_mm_h``) turns a code without precipitation into rain; rain measured on the place sets the intensity of the
    model's rain (``code_of_measured_intensity``; not a rain now of the forecast's step alone, ADR 0101); no rain now and nothing
    measured around the place turn a code of rain into an overcast sky. An unknown code stays unknown."""
    if model_code is None or rain_now is None:
        return model_code
    wet = rain_now.wet_with(forecast_now_mm_h)
    if wet and model_code not in PRECIPITATION_CODES:
        return code_of_measured_rain(rain_now, temp_c, forecast_now_mm_h)
    if rain_now.wet:
        return code_of_measured_intensity(model_code, rain_now)
    if not wet and rain_now.dry_around and model_code in RAIN_CODES:
        return CLOUDY_CODE
    return model_code
