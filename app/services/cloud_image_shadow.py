"""The clouds Meteosat sees now, put in the forecast at 117 stations beside what is served, and served to nobody (ADR 0134).

On when ``VIGIE_CLOUD_IMAGE_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default). At each round hour, the forecast that is served is read at the
stations of ``app/data/cloud-stations.json``, which measure the cloud cover, and goes through the very functions of ``app/services/cloud_image.py``. The file of
the hour (``cloud-image-shadow/<day>/<hour>.npz``) holds both, for the hour and the four that follow, with the age of the image and where mist left it out.

Two things are not those of an answer: the radar is not read (only the rain of the forecast leaves an hour alone: the hours when the station itself measures
rain are to be left out of the comparison), and a station is never told its own mist.
"""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Optional

import numpy as np

from app import clock
from app.collectors.eumetsat_cloud_mask import CloudMask
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CurrentWeather, HourlyWeatherPoint
from app.services import daily_minimum as dm
from app.services.cloud_image import (
    MAX_AGE_S,
    CloudImageReader,
    Mist,
    current_with,
    dry_now,
    hours_with,
    night_keeps_overcast,
    share_at,
)
from app.services.read_ahead import ReadAhead
from app.services.shadow_files import ShadowFiles, beside_the_database
from app.services.station_turns import PLACES_A_REQUEST, request

ENV_FLAG = "VIGIE_CLOUD_IMAGE_SHADOW"
STATIONS = Path(__file__).resolve().parents[1] / "data" / "cloud-stations.json"
HOUR_S = 3600
#: An hour not worked out by then is left: the forecast and the image would no longer be those of the hour.
LATE_S = 15 * 60
#: Until then a recent image is waited for (after a start, the first one takes a moment); later the file says there was none.
WAIT_S = 10 * 60
KEEP_DAYS = 400
VARIABLES = "cloud_cover,weather_code,precipitation"
HOURS = 5  # the one of the turn and the four that follow
UNKNOWN = 255


def stations() -> dm.Places:
    rows = json.loads(STATIONS.read_text(encoding="utf-8"))["stations"]
    number, lat, lon, alt = (np.array(column) for column in zip(*rows, strict=True))
    return dm.Places(number, lat, lon, alt, alt)


def hours_of(said: bytes, places: int, turn: int) -> list[list[HourlyWeatherPoint]]:
    """The hours of each station from the turn on, read as those of an answer are. ``ValueError`` when one of the first is missing."""
    answer = json.loads(said)
    items = answer if isinstance(answer, list) else [answer]
    if len(items) != places:
        raise ValueError(f"not the hours of {places} places")
    out = []
    for item in items:
        hours = [hour for hour in OpenMeteoCollector.parse_hourly(item)["hourly_all"] if turn <= hour.time_utc <= turn + HOURS * HOUR_S]
        if [hour.time_utc for hour in hours] != [turn + HOUR_S * i for i in range(HOURS + 1)]:
            raise ValueError("the forecast lacks an hour")
        out.append(hours)
    return out


def table(values: Sequence[Sequence[Optional[int]]]) -> np.ndarray:
    return np.array([[UNKNOWN if value is None else value for value in row] for row in values], np.uint8)


class CloudImageShadow(ReadAhead):
    """Works out and stores each hour while the application runs."""

    about, what = "clouds seen by Meteosat", "the forecast"

    def __init__(self, french: MeteoFranceWeatherCollector, reader: CloudImageReader, files: Optional[ShadowFiles] = None) -> None:
        super().__init__()
        self.french, self.reader = french, reader
        self.files = ShadowFiles(beside_the_database("cloud-image-shadow"), KEEP_DAYS) if files is None else files
        self._done: Optional[int] = None

    def redact(self, text: str) -> str:
        return self.french.redact(text)

    async def check(self) -> bool:
        now = clock.wall()
        turn = int(now // HOUR_S) * HOUR_S
        if now - turn > LATE_S or turn == self._done or not self.may_ask(turn):
            return False
        if await clock.run_blocking(self.files.path(turn).exists):
            self._done = turn
            return False
        if now - turn < WAIT_S and (self.reader.mask is None or now - self.reader.mask.image_utc > MAX_AGE_S or not self.reader.mist.known(now)):
            return False
        started = time.perf_counter()
        # What is held now is what an answer would use: read before the forecast, which can take a while.
        mask, mist = self.reader.mask, self.reader.mist
        try:
            places = await clock.run_blocking(stations)
            hours: list[list[HourlyWeatherPoint]] = []
            for start in range(0, len(places.station), PLACES_A_REQUEST):
                part = slice(start, start + PLACES_A_REQUEST)
                asked = {**request(places, part, VARIABLES, (dm.FRENCH,), 2), "timeformat": "iso8601"}  # as the parser of the answers reads it
                said = await self.french.hours_of_places(asked)
                hours += await clock.run_blocking(hours_of, said, len(places.station[part]), turn)
            await clock.run_blocking(self.store, turn, places, hours, mask, mist, now, started)
        except Exception:
            self.note_failure(turn, 1, cheap=1)
            raise
        self._done = turn
        self._failed.clear()
        return True

    def store(self, turn: int, places: dm.Places, served: list[list[HourlyWeatherPoint]], mask: Optional[CloudMask], mist: Mist, now_s: float, started: float) -> None:
        seen, now, shares, kept = [], [], [], []
        for number, lat, lon, hours in zip(places.station, places.lat, places.lon, served, strict=True):
            share = share_at(mask, mist, float(lat), float(lon), now_s, but=f"{int(number):08d}")
            shares.append(np.nan if share is None else share)
            share = share if dry_now(hours, turn) else None
            kept.append(share is not None and night_keeps_overcast(float(lat), float(lon), turn, share, hours, None))
            share = None if kept[-1] else share
            seen.append(hours if share is None else hours_with(hours, share, turn))
            # The code of now is not in this request: the one of the hour stands for it.
            told = CurrentWeather(weather_code=hours[0].weather_code)
            now.append((told if share is None else current_with(told, share)).weather_code)
        self.files.write(
            turn,
            image_utc=0 if mask is None else mask.image_utc,
            station=places.station,
            share=np.array(shares, np.float32),  # NaN: the image was not used there (none, too old, mist, or no visibility known)
            kept_overcast=np.array(kept),  # by night, the image did not clear an overcast sky: ``share`` says what it saw
            served_cover=table([[hour.cloud_cover_pct for hour in hours[:HOURS]] for hours in served]),
            served_code=table([[hour.weather_code for hour in hours[:HOURS]] for hours in served]),
            image_cover=table([[hour.cloud_cover_pct for hour in hours[:HOURS]] for hours in seen]),
            image_code=table([[hour.weather_code for hour in hours[:HOURS]] for hours in seen]),
            image_code_now=table([[code] for code in now]),
            in_mist=np.array([mist.near(float(a), float(o), now_s, f"{int(n):08d}") for n, a, o in zip(places.station, places.lat, places.lon, strict=True)]),
            visibility_known=mist.known(now_s),
            seconds=time.perf_counter() - started,
        )
