"""The snow on the ground in the French massifs, from two open files of Météo-France on data.gouv.fr (Licence Ouverte 2.0, ADR 0053).

- **The snow model** (``meteofrance_snow_model``), "Données de Modèle de Simulation Nivologique": one row a day per massif, per altitude (every
  300 m from 0 to 4,800 m), per aspect and per slope, with the total depth of snow (``neigetot``, cm). One gzipped CSV a year, rewritten every
  day at about 03:35 UTC with the day before (read on 2026-11-29: 11 MB for 2026, last day 2026-11-28). Only the newest day of the flat ground
  (``exposition`` -1, ``pente`` 0) is kept. The massifs are numbered as the avalanche bulletins (BRA): checked on 2026-11-29 against the 91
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

import csv
import gzip
import io
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import BaseCollector, CacheEntry, Collected, parse_iso_utc

MODEL_PROVIDER_ID = "meteofrance_snow_model"
NIVO_PROVIDER_ID = "meteofrance_nivo"
STORAGE = "https://meteofrance.s3.sbg.io.cloud.ovh.net/data"
MODEL_URL = STORAGE + "/REF_CC/NIVO/donnees_nivologiques_{year}.csv.gz"
NIVO_URL = STORAGE + "/OBS/NIVOSE/nivo_{year}.csv.gz"
# The model file grows through the year (11 MB at the end of November 2026); the cap keeps a wrong answer from filling the memory.
MODEL_MAX_BYTES = 40_000_000
NIVO_MAX_BYTES = 8_000_000
MODEL_LEVEL_STEP_M = 300
MODEL_COLUMNS = ("num_massif", "dat", "altitude", "exposition", "pente", "neigetot")
NIVO_COLUMNS = ("lat", "lon", "Altitude", "name", "validity_time", "ht_neige", "ssfrai")
MISSING = ("", "-99", "mq")


@dataclass(frozen=True)
class SnowModelDay:
    """The newest day of the snow model: ``depths[massif][altitude_m]`` = total depth in cm, flat ground."""

    date: str  # YYYY-MM-DD, the day the depths are for
    depths: dict[int, dict[int, int]] = field(default_factory=dict)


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


def _reader(content: bytes, columns: tuple[str, ...]) -> csv.DictReader[str]:
    reader = csv.DictReader(io.StringIO(_text(content)), delimiter=";")
    missing = [name for name in columns if name not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"the file has no column {', '.join(missing)}")
    return reader


def parse_snow_model(content: bytes) -> SnowModelDay:
    """The depths of the newest day of the model file, flat ground only. ``ValueError`` when no row of flat ground has a depth: nothing is
    filled in, and a level whose depth is empty is left out (unknown, not zero)."""
    newest = ""
    depths: dict[int, dict[int, int]] = {}
    for row in _reader(content, MODEL_COLUMNS):
        if row["exposition"] != "-1" or row["pente"] != "0":
            continue
        day = row["dat"]
        value = row["neigetot"].strip()
        if len(day) != 8 or not day.isdigit() or day < newest or value in MISSING:
            continue
        if day > newest:
            newest, depths = day, {}
        altitude = int(row["altitude"])
        if altitude % MODEL_LEVEL_STEP_M:
            raise ValueError(f"an altitude of the model is not on its {MODEL_LEVEL_STEP_M} m grid: {altitude}")
        depth = round(float(value))
        if depth < 0:
            raise ValueError("a depth of snow is negative")
        depths.setdefault(int(row["num_massif"]), {})[altitude] = depth
    if not depths:
        raise ValueError("the model file has no depth of snow on flat ground")
    return SnowModelDay(date=f"{newest[:4]}-{newest[4:6]}-{newest[6:]}", depths=depths)


def _metres_to_cm(value: str) -> Optional[int]:
    value = value.strip()
    if value in MISSING:
        return None
    centimetres = round(float(value) * 100)
    if centimetres < 0:
        raise ValueError("a depth of snow is negative")
    return centimetres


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
        url = self.URL.format(year=year)
        validators = previous.validators if previous is not None else None
        headers = _conditional(previous) if validators and validators.get("url") == url else {}
        response = await self._get_capped(client, url, max_bytes=self.MAX_BYTES, headers=headers)
        if response.status_code == 404:
            url = self.URL.format(year=year - 1)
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
    """The newest day of Météo-France's snow model, flat ground, every massif."""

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
