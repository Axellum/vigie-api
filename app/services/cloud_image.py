"""The clouds Meteosat sees now, put in the sky of now and of the next hours in metropolitan France (ADR 0134).

Off unless ``VIGIE_CLOUD_IMAGE`` is ``1`` / ``true`` / ``yes`` / ``on``. **One image is read every 15 minutes for the whole country**
(``CloudImageReader``) and held in memory (about 150 KB): an answer never waits for it, and asks nothing.

What is served now stays, to the last digit, when the image is missing or older than ``MAX_AGE_S``, when the radar cannot be read, when it rains or
rain is announced within the hour, where the nearest station sees less than 5 km (the image takes mist for a cloud, or misses it), where the image
would clear, by night, a sky the forecast says overcast (``night_keeps_overcast``), and for each hour with rain, snow, thunderstorm or fog.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Optional

import numpy as np

from app import clock
from app.collectors.eumetsat_cloud_mask import (
    AHEAD_S,
    CLOUD,
    LAT_STEP,
    LON_STEP,
    NORTH,
    STEP_S,
    UNKNOWN,
    WEST,
    CloudMask,
    EumetsatCloudMaskCollector,
)
from app.collectors.meteofrance_obs import MAX_AHEAD_S, MeteoFranceObsCollector, VisibilityReading
from app.models.schemas import CurrentWeather, HourlyWeatherPoint, RainNowcast
from app.services import measured_fog
from app.services.aurora_method import sun_and_moon
from app.services.rain_now import RainNow
from app.services.read_ahead import ReadAhead

ENV_FLAG = "VIGIE_CLOUD_IMAGE"
HOUR_S = 3600
#: An image is there 18 to 19 minutes after its time: it is asked for one minute later.
DELAY_S = 20 * 60
#: One image may be missing (its age is 34 minutes at most when none is), not two.
MAX_AGE_S = 50 * 60
RADIUS_KM = 10.0
#: The weight of the image from now on, the rest being the forecast's. Those of 1 and 2 hours were learned on 20 days of 2026; the end is set to reach
#: nothing at 4 hours without a step (ADR 0134).
WEIGHTS = ((0.0, 1.0), (HOUR_S, 0.8), (2.0 * HOUR_S, 0.65), (3.0 * HOUR_S, 0.35), (4.0 * HOUR_S, 0.0))
MIST_BELOW_M = 5000
MIST_KM = measured_fog.MAX_DISTANCE_KM
MIST_AGE_S = measured_fog.MAX_AGE_S
VISIBILITY_EVERY_S = 360
KM_PER_DEGREE = 111.2
#: From this cover on a sky is overcast: the limit of its code and of its icon.
OVERCAST_PCT = 80
#: The WMO codes of a sky without rain nor fog, from clear to overcast: the only ones the image can change.
SKY_CODES = frozenset({0, 1, 2, 3})


def sky_code(cover_pct: float) -> int:
    """The WMO code of a sky by its cloud cover, at the limits of Open-Meteo, which the codes that are served already follow."""
    return 0 if cover_pct < 20 else 1 if cover_pct < 50 else 2 if cover_pct < OVERCAST_PCT else 3


def share_of(mask: CloudMask, lat: float, lon: float) -> Optional[float]:
    """The part of the sky under clouds (%) within ``RADIUS_KM`` of a place, or ``None`` at the edge of the image or where a cell is unknown."""
    rows, columns = mask.cells.shape
    y, x = (NORTH - lat) / LAT_STEP - 0.5, (lon - WEST) / LON_STEP - 0.5
    km_y, km_x = LAT_STEP * KM_PER_DEGREE, LON_STEP * KM_PER_DEGREE * math.cos(math.radians(lat))
    top, bottom = math.ceil(y - RADIUS_KM / km_y), math.floor(y + RADIUS_KM / km_y)
    left, right = math.ceil(x - RADIUS_KM / km_x), math.floor(x + RADIUS_KM / km_x)
    if top < 0 or left < 0 or bottom >= rows or right >= columns:
        return None
    dy, dx = (np.arange(top, bottom + 1) - y) * km_y, (np.arange(left, right + 1) - x) * km_x
    seen = mask.cells[top : bottom + 1, left : right + 1][dy[:, None] ** 2 + dx**2 <= RADIUS_KM**2]
    return None if (seen == UNKNOWN).any() else float(100.0 * (seen == CLOUD).mean())


def weight_at(ahead_s: float) -> float:
    """The part of the image in the sky ``ahead_s`` after now."""
    return float(np.interp(ahead_s, [at for at, _ in WEIGHTS], [weight for _, weight in WEIGHTS]))


def _dry(hour: HourlyWeatherPoint) -> bool:
    return hour.weather_code in SKY_CODES and not hour.precipitation_mm


def dry_now(hours: Sequence[HourlyWeatherPoint], now_s: float) -> bool:
    """Whether the forecast has the hour in progress, without rain nor fog."""
    first = int(now_s // HOUR_S) * HOUR_S
    return any(hour.time_utc == first and _dry(hour) for hour in hours)


def night_keeps_overcast(lat: float, lon: float, now_s: float, share: float, hours: Sequence[HourlyWeatherPoint], current: Optional[CurrentWeather]) -> bool:
    """Whether the sun is down where the forecast says an overcast sky and the image does not: the image is then wrong more often than the forecast
    (low clouds are as warm as the ground), and what is served stays. By day, and to add clouds, the image is the better one (ADR 0134)."""
    if share >= OVERCAST_PCT:
        return False
    first = int(now_s // HOUR_S) * HOUR_S
    cover = next((hour.cloud_cover_pct for hour in hours if hour.time_utc == first), None)
    if cover is None:  # no hour, or a cover that is not known: the weather of now says enough
        overcast = current is not None and current.weather_code == 3
    else:
        overcast = cover >= OVERCAST_PCT
    return overcast and sun_and_moon(lat, lon, now_s)[0] < 0


def _levels(hour: HourlyWeatherPoint, cover: int) -> dict[str, Optional[int]]:
    """The clouds by level under a new cover: none covers more than the whole sky. What the image adds goes to the middle one: the image does
    not say the height, a sky drawn from the levels must have these clouds, and "low clouds" would be said of a mountain."""
    levels = {name: level for name in ("cloud_mid_pct", "cloud_low_pct", "cloud_high_pct") if (level := getattr(hour, name)) is not None}
    if not levels:
        return {}
    levels[next(iter(levels))] += max(0, cover - (hour.cloud_cover_pct or 0))
    return {name: min(level, cover) for name, level in levels.items()}


def hours_with(hours: Sequence[HourlyWeatherPoint], share: float, now_s: float) -> list[HourlyWeatherPoint]:
    """The hours with the image in those from the one in progress to four hours ahead.

    The cover of an hour is the one at its start, its code the one of the sky at its end (``HourlyWeatherPoint``): the code follows the cover of the next
    hour. A cover is left alone beside an hour of rain or fog. The image does not say at which level a cloud is: see ``_levels``."""
    out = list(hours)
    index = {hour.time_utc: i for i, hour in enumerate(hours)}
    first = int(now_s // HOUR_S) * HOUR_S
    for time_utc in range(first, first + 5 * HOUR_S, HOUR_S):
        i, weight = index.get(time_utc), weight_at(max(0.0, time_utc - now_s))
        if i is None or not weight:
            continue
        hour, before = hours[i], index.get(time_utc - HOUR_S)
        # What an hour already over held says nothing of the sky of now.
        if hour.cloud_cover_pct is None or not _dry(hour) or (time_utc > first and (before is None or not _dry(hours[before]))):
            continue
        cover = round(weight * share + (1 - weight) * hour.cloud_cover_pct)
        if cover != hour.cloud_cover_pct:
            out[i] = out[i].model_copy(update={"cloud_cover_pct": cover, **_levels(hour, cover)})
        if before is not None and time_utc > first:
            out[before] = out[before].model_copy(update={"weather_code": sky_code(cover)})
    return out


def is_sky(current: CurrentWeather) -> bool:
    """Whether the weather of now is a sky without rain nor fog, as the forecast says it: not a code the radar set."""
    return current.weather_code in SKY_CODES and current.model_weather_code is None


def current_with(current: CurrentWeather, share: float) -> CurrentWeather:
    """The weather of now with the code of the sky the image shows, when the code is one of a sky without rain nor fog and the radar did not set it.
    ``model_weather_code`` stays empty: the Home Assistant integration goes back to it when it reads the radar again."""
    code = sky_code(round(share))
    if not is_sky(current) or code == current.weather_code:
        return current
    return current.model_copy(update={"weather_code": code})


def dry_around(rain: RainNowcast, rain_now: Optional[RainNow]) -> bool:
    """Whether the radar was read and measures nothing within a kilometre, and the steps of the next minutes are known and dry. Unknown is not dry."""
    if rain_now is None or rain_now.near_mm_h or rain.wet_now or rain.rain_expected_60m:
        return False
    return rain.mm_per_step is not None and not any(rain.mm_per_step)


class Mist:
    """Where the stations see less than ``MIST_BELOW_M``."""

    def __init__(self, readings: Sequence[VisibilityReading]) -> None:
        self.at = np.array([r.measured_utc for r in readings], float)
        self.lat, self.lon = np.array([r.lat for r in readings], float), np.array([r.lon for r in readings], float)
        self.metres = np.array([r.visibility_m for r in readings], float)
        self.station = np.array([r.station_id for r in readings], str)

    def known(self, now_s: float) -> bool:
        return bool(self._recent(now_s).any())

    def _recent(self, now_s: float) -> np.ndarray:
        age = now_s - self.at
        return (age >= -MAX_AHEAD_S) & (age <= MIST_AGE_S)

    def near(self, lat: float, lon: float, now_s: float, but: str = "") -> bool:
        """Whether the nearest station, ``MIST_KM`` away at most, is in mist. ``but``: a station not to read, the one that judges."""
        km = np.hypot((self.lat - lat) * KM_PER_DEGREE, (self.lon - lon) * KM_PER_DEGREE * math.cos(math.radians(lat)))
        km = np.where(self._recent(now_s) & (self.station != but), km, np.inf)
        nearest = int(km.argmin()) if len(km) else -1
        return nearest >= 0 and km[nearest] <= MIST_KM and self.metres[nearest] < MIST_BELOW_M


def share_at(mask: Optional[CloudMask], mist: Mist, lat: float, lon: float, now_s: float, but: str = "") -> Optional[float]:
    """The part of the sky under clouds now (%), or ``None`` when what is served must stay as it is."""
    if mask is None or not -AHEAD_S <= now_s - mask.image_utc <= MAX_AGE_S:
        return None
    if not mist.known(now_s) or mist.near(lat, lon, now_s, but):
        return None
    return share_of(mask, lat, lon)


class CloudImageReader(ReadAhead):
    """Holds the last image and the visibility of the stations, read ahead for everyone while the application runs."""

    about, what, where = "clouds seen by Meteosat", "the image", ""

    def __init__(self, images: EumetsatCloudMaskCollector, stations: MeteoFranceObsCollector) -> None:
        super().__init__()
        self.images, self.stations = images, stations
        self.mask: Optional[CloudMask] = None
        self.mist = Mist(())
        self._visibility_at = 0.0

    def redact(self, text: str) -> str:
        return self.images.redact(self.stations.redact(text))

    async def check(self) -> bool:
        now = clock.wall()
        if now >= self._visibility_at:
            self._visibility_at = now + VISIBILITY_EVERY_S
            read = await measured_fog.read_visibility(self.stations)  # never fails: the package already read for the wind
            if read is not None:
                self.mist = Mist(read[0])
        asked = int(now - DELAY_S) // STEP_S * STEP_S
        if (self.mask is not None and self.mask.image_utc >= asked) or not self.may_ask(asked):
            return False
        self._failed = {key: value for key, value in self._failed.items() if key == asked}
        try:
            mask = await self.images.near(asked)
            if self.mask is not None and mask.image_utc > self.mask.image_utc and np.array_equal(mask.cells, self.mask.cells):
                raise ValueError("a new time on the same image")  # the server gives an old image: the clouds always move
        except Exception:
            self.note_failure(asked, 1, cheap=1)
            raise
        if mask.image_utc < asked:  # not there yet: asked again five minutes later
            self.note_failure(asked, 1, cheap=1)
        if self.mask is not None and mask.image_utc <= self.mask.image_utc:
            return False
        self.mask = mask
        return True

    def share(self, lat: float, lon: float, now_s: float) -> Optional[float]:
        return share_at(self.mask, self.mist, lat, lon, now_s)
