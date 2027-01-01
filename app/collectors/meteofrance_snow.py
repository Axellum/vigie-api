"""The snow on the ground in the French massifs, from open files of Météo-France on data.gouv.fr (Licence Ouverte 2.0, ADR 0053 and 0132).

- **The snow model** (``meteofrance_snow_model``), "Données de Modèle de Simulation Nivologique": one row a day per massif, per altitude (every
  300 m from 0 to 4,800 m), per aspect and per slope, with the total depth of snow (``neigetot``, cm). One gzipped CSV a year, rewritten every
  day at about 03:35 UTC with the day before (read on 2026-11-29: 11 MB for 2026, last day 2026-11-28). Only the newest day is kept: the flat ground
  (``exposition`` -1, ``pente`` 0) and the slopes of 20 and 40 degrees facing the eight aspects. The massifs are numbered as the avalanche bulletins (BRA): checked on 2026-11-29 against the 91
  measures of the snow stations of the second half of November, matched to their massif by ``meteofrance-bra-massifs.geojson.gz``
  (correlation 0.9, mean difference 8 cm).
- **The snow stations** (``meteofrance_nivo``), "Archive réseau nivo-météorologique": the observations of the mountain stations that partners
  run with Météo-France for the watch of the snowpack in winter, one gzipped CSV a year, rewritten every day at about 06:30 UTC (330 KB for 2026).
  The depth on the ground (``ht_neige``) and the fresh snow (``ssfrai``) are in metres; a station that gave no depth is not used.

Both files are on Météo-France's storage (``meteofrance.s3.sbg.io.cloud.ovh.net``) and asked conditionally (``If-None-Match``): a file that did not
change costs a 304. The file of a new year does not exist yet in its first hours (the 2027 file answered 404 on 2026-11-29): the file of the year
before is read then. The parsers run in a thread (``clock.run_blocking``): the model file is three million rows.
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import io
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import BaseCollector, CacheEntry, Collected, optional_float, parse_iso_utc

MODEL_PROVIDER_ID = "meteofrance_snow_model"
NIVO_PROVIDER_ID = "meteofrance_nivo"
POSTS_PROVIDER_ID = "meteofrance_snow_posts"
STORAGE = "https://meteofrance.s3.sbg.io.cloud.ovh.net/data"
MODEL_URL = STORAGE + "/REF_CC/NIVO/donnees_nivologiques_{year}.csv.gz"
NIVO_URL = STORAGE + "/OBS/NIVOSE/nivo_{year}.csv.gz"
# The daily climatology of Météo-France's posts, one file a department for the year before and the year (ADR 0132).
POSTS_URL = STORAGE + "/synchro_ftp/BASE/QUOT/Q_{department}_latest-{before}-{year}_autres-parametres.csv.gz"
# The departments the 35 massifs of the avalanche bulletins stand in (Corsica's two share the files of "20").
POSTS_DEPARTMENTS = ("04", "05", "06", "09", "11", "20", "26", "31", "38", "64", "65", "66", "73", "74")
POSTS_MAX_BYTES = 5_000_000
POSTS_DAYS_KEPT = 7
# The model file grows through the year (11 MB at the end of November 2026); the cap keeps a wrong answer from filling the memory.
MODEL_MAX_BYTES = 40_000_000
NIVO_MAX_BYTES = 8_000_000
MODEL_LEVEL_STEP_M = 300
# The aspects and the slopes of the model, in the order they are served (``exposition`` is a compass bearing:
# "en rose de 360, valeur -1 pour le plat", Météo-France's description of the fields, read on 2027-01-01).
MODEL_ASPECTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
MODEL_SLOPES_DEG = (20, 40)
MODEL_COLUMNS = ("num_massif", "dat", "altitude", "exposition", "pente", "neigetot")
NIVO_COLUMNS = ("lat", "lon", "Altitude", "name", "validity_time", "ht_neige", "ssfrai")
POSTS_COLUMNS = ("NUM_POSTE", "NOM_USUEL", "LAT", "LON", "ALTI", "AAAAMMJJ", "NEIGETOT06", "QNEIGETOT06")
DOUBTFUL = "2"  # Météo-France's quality code of a value its controls doubt
MAX_DEPTH_CM = 3000  # ours: the deepest snow ever measured is 1,182 cm (Mount Ibuki, Japan, 1927)
MISSING = ("", "-99", "mq")


@dataclass(frozen=True)
class SnowModelDay:
    """The newest day of the snow model: ``depths[massif][altitude_m]`` = total depth in cm, flat ground;
    ``slopes[massif][altitude_m][(slope_deg, aspect)]`` = total depth in cm of a slope, the same day."""

    date: str  # YYYY-MM-DD, the day the depths are for
    depths: dict[int, dict[int, int]] = field(default_factory=dict)
    slopes: dict[int, dict[int, dict[tuple[int, str], int]]] = field(default_factory=dict)


@dataclass(frozen=True)
class NivoObservation:
    """The newest observation of a snow station that gave a depth on the ground."""

    name: str
    lat: float
    lon: float
    elevation_m: int
    observed_utc: int
    depth_cm: int
    fresh_cm: Optional[int]


def _text(content: bytes) -> str:
    """The CSV as text: the storage sends the gzip file as it is (``binary/octet-stream``), a proxy could have decoded it."""
    raw = gzip.decompress(content) if content[:2] == b"\x1f\x8b" else content
    return raw.decode("utf-8")


def _columns(header: list[str], columns: tuple[str, ...]) -> list[int]:
    """Where each column is in the header; ``ValueError`` when one is missing."""
    missing = [name for name in columns if name not in header]
    if missing:
        raise ValueError(f"the file has no column {', '.join(missing)}")
    return [header.index(name) for name in columns]


def _reader(content: bytes, columns: tuple[str, ...]) -> csv.DictReader[str]:
    reader = csv.DictReader(io.StringIO(_text(content)), delimiter=";")
    _columns(list(reader.fieldnames or []), columns)
    return reader


def parse_snow_model(content: bytes) -> SnowModelDay:
    """The depths of the newest day of the model file: flat ground, and the slopes of that same day. ``ValueError`` when no row of flat
    ground has a depth: nothing is filled in, and a level or a slope whose depth is empty is left out (unknown, not zero)."""
    newest = newest_slopes = ""
    depths: dict[int, dict[int, int]] = {}
    slopes: dict[int, dict[int, dict[tuple[int, str], int]]] = {}
    # Three million rows: read as lists rather than dictionaries, which halves the time of a parsing.
    rows = csv.reader(io.StringIO(_text(content)), delimiter=";")
    header = next(rows, [])
    massif_at, day_at, altitude_at, aspect_at, slope_at, depth_at = _columns(header, MODEL_COLUMNS)
    for row in rows:
        if len(row) < len(header):  # an empty or a cut line
            continue
        day, aspect, slope = row[day_at], row[aspect_at], row[slope_at]
        flat = aspect == "-1" and slope == "0"
        if day < (newest if flat else newest_slopes) or len(day) != 8 or not day.isdigit():
            continue
        if flat:
            value = row[depth_at].strip()
            if value in MISSING:
                continue
            if day > newest:
                newest, depths = day, {}
            altitude = int(row[altitude_at])
            if altitude % MODEL_LEVEL_STEP_M:
                raise ValueError(f"an altitude of the model is not on its {MODEL_LEVEL_STEP_M} m grid: {altitude}")
            depth = _depth_cm(round(float(value)))
            if depth is not None:
                depths.setdefault(int(row[massif_at]), {})[altitude] = depth
            continue
        face, slope_depth = _SLOPES.get((slope, aspect)), _slope_depth_cm(row[depth_at])
        place = row[massif_at], row[altitude_at]
        if face is None or slope_depth is None or not all(text.isascii() and text.isdigit() for text in place):
            continue
        massif, altitude = int(place[0]), int(place[1])
        if altitude % MODEL_LEVEL_STEP_M:
            continue
        if day > newest_slopes:
            newest_slopes, slopes = day, {}
        slopes.setdefault(massif, {}).setdefault(altitude, {})[face] = slope_depth
    if not depths:
        raise ValueError("the model file has no depth of snow on flat ground")
    # The slopes of another day than the flat ground would be two days in one answer: they are left out.
    return SnowModelDay(
        date=f"{newest[:4]}-{newest[4:6]}-{newest[6:]}", depths=depths, slopes=slopes if newest_slopes == newest else {}
    )


def _depth_cm(centimetres: float) -> Optional[int]:
    """A depth in whole centimetres; ``None`` over ``MAX_DEPTH_CM``: a filler, not snow. ``ValueError`` when it is negative."""
    if centimetres < 0:
        raise ValueError("a depth of snow is negative")
    return round(centimetres) if centimetres <= MAX_DEPTH_CM else None


_SLOPES = {
    (str(slope), str(index * 45)): (slope, aspect) for slope in MODEL_SLOPES_DEG for index, aspect in enumerate(MODEL_ASPECTS)
}


def _slope_depth_cm(text: str) -> Optional[int]:
    """The depth of a slope, ``None`` when it is empty or impossible: the slopes are a complement, a bad one never costs the flat ground."""
    value = None if text.strip() in MISSING else optional_float(text)
    return None if value is None or value < 0 else _depth_cm(round(value))


def _metres_to_cm(value: str) -> Optional[int]:
    value = value.strip()
    if value in MISSING:
        return None
    return _depth_cm(round(float(value) * 100))


def parse_nivo(content: bytes) -> list[NivoObservation]:
    """The newest observation of every station that gave a depth on the ground, sorted by name."""
    newest: dict[str, NivoObservation] = {}
    for row in _reader(content, NIVO_COLUMNS):
        observed = parse_iso_utc(row["validity_time"])
        depth = _metres_to_cm(row["ht_neige"])
        name = row["name"].strip()
        if observed is None or depth is None or not name:
            continue
        kept = newest.get(name)
        if kept is not None and kept.observed_utc >= observed:
            continue
        newest[name] = NivoObservation(
            name=name,
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            elevation_m=round(float(row["Altitude"])),
            observed_utc=observed,
            depth_cm=depth,
            fresh_cm=_metres_to_cm(row["ssfrai"]),
        )
    return sorted(newest.values(), key=lambda obs: obs.name)


@dataclass(frozen=True)
class PostReading:
    """The newest depth of snow on the ground a climatological post wrote down (``NEIGETOT06``, read at 06:00 UTC, already in cm)."""

    name: str
    lat: float
    lon: float
    elevation_m: int
    observed_utc: int
    depth_cm: int


def parse_posts(content: bytes, *, since: str) -> list[PostReading]:
    """The newest reading of every post of a department's file, from ``since`` (YYYYMMDD) on; a doubtful or empty value is not used."""
    newest: dict[str, tuple[str, dict[str, str]]] = {}
    for row in _reader(content, POSTS_COLUMNS):
        post, day = row["NUM_POSTE"].strip(), row["AAAAMMJJ"].strip()
        if day < since or row["NEIGETOT06"].strip() in MISSING or row["QNEIGETOT06"].strip() == DOUBTFUL:
            continue
        if (optional_float(row["NEIGETOT06"]) or 0.0) > MAX_DEPTH_CM:  # a filler: the day before stands
            continue
        if post not in newest or newest[post][0] < day:
            newest[post] = (day, row)
    readings = []
    for day, row in newest.values():
        depth = round(float(row["NEIGETOT06"]))
        if depth < 0:
            raise ValueError("a depth of snow is negative")
        observed = datetime(int(day[:4]), int(day[4:6]), int(day[6:]), 6, tzinfo=UTC)
        readings.append(
            PostReading(
                name=row["NOM_USUEL"].strip(),
                lat=float(row["LAT"]),
                lon=float(row["LON"]),
                elevation_m=round(float(row["ALTI"])),
                observed_utc=int(observed.timestamp()),
                depth_cm=depth,
            )
        )
    return sorted(readings, key=lambda r: r.name)


def _conditional(previous: Optional[CacheEntry[Any]]) -> dict[str, str]:
    if previous is not None and previous.validators and previous.validators.get("ETag"):
        return {"If-None-Match": previous.validators["ETag"]}
    return {}


class _YearFileCollector(BaseCollector[Any]):
    """A yearly file of Météo-France's storage, asked conditionally, the file of the year before while the new one does not exist."""

    URL = ""
    MAX_BYTES = 0

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Any]:
        previous: Optional[CacheEntry[Any]] = kwargs.get("previous")
        year = datetime.fromtimestamp(clock.wall(), tz=UTC).year
        url = self.URL.format(year=year, before=year - 1, **kwargs.get("fields", {}))
        validators = previous.validators if previous is not None else None
        headers = _conditional(previous) if validators and validators.get("url") == url else {}
        response = await self._get_capped(client, url, max_bytes=self.MAX_BYTES, headers=headers)
        if response.status_code == 404:
            url = self.URL.format(year=year - 1, before=year - 2, **kwargs.get("fields", {}))
            headers = _conditional(previous) if validators and validators.get("url") == url else {}
            response = await self._get_capped(client, url, max_bytes=self.MAX_BYTES, headers=headers)
        if response.status_code == 304:
            if previous is None:
                raise ValueError(f"{self.provider_id}: 304 Not Modified to a request that was not conditional")
            return Collected(previous.value, validators=previous.validators)
        response.raise_for_status()
        value = await clock.run_blocking(self.parse, response.content)
        etag = response.headers.get("ETag")
        return Collected(value, validators={"url": url, "ETag": etag} if etag else {"url": url})

    @staticmethod
    def parse(content: bytes) -> Any:
        raise NotImplementedError


class MeteoFranceSnowModelCollector(_YearFileCollector):
    """The newest day of Météo-France's snow model, flat ground and slopes, every massif."""

    URL = MODEL_URL
    MAX_BYTES = MODEL_MAX_BYTES

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=MODEL_PROVIDER_ID,
            name="Météo-France snow model of the massifs (data.gouv.fr)",
            domain="weather",
            # Rewritten once a day (about 03:35 UTC): asked every 3 hours, a 304 when nothing changed.
            ttl_seconds=3 * 3600,
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=60.0,
            http_client=http_client,
        )

    @staticmethod
    def parse(content: bytes) -> SnowModelDay:
        return parse_snow_model(content)

    async def fetch_day(self) -> SnowModelDay:
        return await self.fetch("model")


class MeteoFranceNivoCollector(_YearFileCollector):
    """The newest observation of every snow station of Météo-France's network."""

    URL = NIVO_URL
    MAX_BYTES = NIVO_MAX_BYTES

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NIVO_PROVIDER_ID,
            name="Météo-France snow stations, nivo-meteorological network (data.gouv.fr)",
            domain="weather",
            # Rewritten once a day (about 06:30 UTC) with the morning observations: asked every hour, a 304 when nothing changed.
            ttl_seconds=3600,
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=20.0,
            http_client=http_client,
        )

    @staticmethod
    def parse(content: bytes) -> list[NivoObservation]:
        return parse_nivo(content)

    async def fetch_stations(self) -> list[NivoObservation]:
        return await self.fetch("stations")


class MeteoFranceSnowPostsCollector(_YearFileCollector):
    """The newest depth of snow of Météo-France's climatological posts in the departments of the massifs (ADR 0132). Read only when the
    snow model has stopped."""

    URL = POSTS_URL
    MAX_BYTES = POSTS_MAX_BYTES

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=POSTS_PROVIDER_ID,
            name="Météo-France daily climatology, snow on the ground at the posts (data.gouv.fr)",
            domain="weather",
            # Rewritten once a day (07:02 UTC on 2026-12-26): asked every 3 hours, a 304 when nothing changed.
            ttl_seconds=3 * 3600,
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=30.0,
            http_client=http_client,
        )

    @staticmethod
    def parse(content: bytes) -> list[PostReading]:
        since = datetime.fromtimestamp(clock.wall() - POSTS_DAYS_KEPT * 86400, tz=UTC)
        return parse_posts(content, since=f"{since:%Y%m%d}")

    async def fetch_readings(self) -> list[PostReading]:
        """The readings of every department that could be read; the error of the first one when none could."""
        answers = await asyncio.gather(
            *(self.fetch(d, fields={"department": d}) for d in POSTS_DEPARTMENTS), return_exceptions=True
        )
        read = [a for a in answers if not isinstance(a, BaseException)]
        if not read:
            raise next(a for a in answers if isinstance(a, BaseException))
        return [reading for department in read for reading in department]
