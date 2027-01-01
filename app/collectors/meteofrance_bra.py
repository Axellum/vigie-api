"""Météo-France avalanche-risk bulletins (BRA): ``DPBRA/v1`` on ``public-api.meteofrance.fr``.

One bulletin per massif (35 massifs: the French Alps, Corsica and the Pyrenees), written every afternoon in the snow season and
published under **Licence Ouverte 2.0 (Etalab)** (https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesBRA).

* ``GET /public/DPBRA/v1/massif/BRA?id-massif=<code>&format=xml`` answers the bulletin of one massif (about 13 KB of XML). It is the
  only upstream call this module makes; the massif of a point is found **offline** with ``app/data/meteofrance-bra-massifs.geojson.gz``
  (the list of the massifs, ``tools/build_bra_massifs.py``), so there are at most 35 distinct requests, each cached 30 minutes.
* Needs ``VIGIE_METEOFRANCE_API_KEY`` (sent in the ``apikey`` header, never in a URL, redacted in every error and log line). Without it
  there is no collector: the French massifs are still recognised offline, and ``/v1/avalanches`` says the source is off.

The bulletin is normalised to the same ``AvalancheBulletin`` model as the CAAML sources. What Météo-France writes is kept in its own
words (French); what the API adds (the EAWS label of a level, the problem type of a typical avalanche situation) is derived and
said so in the field descriptions.

Typical avalanche situation codes (``STABILITE/SitAvalTyp`` ``SAT1`` and ``SAT2``). Read on the 35 live bulletins of 2026-11-16 and on the
printed bulletin of the same day: ``1`` goes with "neige récente / poudreuse" texts, ``2`` with the "neige ventée" label of the PDF
(Mont-Blanc), ``4`` with "neige humide" (PDF and texts), ``6`` with "pas de situation prédominante" (PDF of Haute-Bigorre). ``3`` and
``5`` were not in any bulletin of that day: they follow the order of the five EAWS avalanche problems (persistent weak layers, gliding
snow) and are **not confirmed**. Any other code is ignored.

Weather, snow cover and fresh snow (``METEO``, ``ENNEIGEMENT``, ``NEIGEFRAICHE``). The three were in each of the 35 live bulletins of
2026-12-31, one value for the whole massif. Météo-France describes them in
https://donneespubliques.meteofrance.fr/client/document/descriptif_bulletinrisqueavalanche_formatxml_20231026_309.pdf (version of
2023-10-26): metres, centimetres and km/h; ``PLUIENEIGE`` is ``-1`` in dry weather; the limits are those of the continuous snow cover. A
``LimiteNord`` or ``LimiteSud`` of ``0`` was seen only in past days (``BSH`` of Haute-Bigorre: both slopes on 2026-11-10, the south alone on
2026-11-11), on a slope without snow at the altitudes given: it is read as not given, as is any altitude that is not above 0. A value that is
missing, not a whole number or impossible is ``None``, and never costs the bulletin its danger level. ``FF1`` / ``FF2`` are only "force du
vent" there: mean wind or gust is **not confirmed**. A variable wind is ``_`` in the description and ``Vrb`` in its example.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import httpx
from shapely.geometry import Point, box, shape
from shapely.prepared import prep
from shapely.strtree import STRtree

from app import clock
from app.collectors.base import METEO_FRANCE_PORTAL_CONNECTION, BaseCollector
from app.models.avalanches import (
    EAWS_DANGER_LABELS,
    AvalancheBulletin,
    AvalancheDangerRating,
    AvalancheElevation,
    AvalancheProblem,
    AvalancheRegion,
    AvalancheTendency,
    MassifFreshSnow,
    MassifFreshSnowDay,
    MassifSnowCover,
    MassifSnowDepth,
    MassifWeatherStep,
    MassifWind,
)

BRA_URL = "https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA"
BRA_WEB_URL = "https://meteofrance.com/meteo-montagne"
BRA_ATTRIBUTION = (
    "Météo-France, bulletin d'estimation du risque d'avalanche (BRA, https://meteofrance.com/meteo-montagne). "
    "Licence Ouverte 2.0 (Etalab)"
)
KEY_ENV = "VIGIE_METEOFRANCE_API_KEY"
BRA_MASSIFS_PATH = Path(__file__).resolve().parent.parent / "data" / "meteofrance-bra-massifs.geojson.gz"
BRA_TTL_SECONDS = 1800
UNREADABLE_RETRY_S = 15 * 60.0  # a massif whose bulletin cannot be read is asked again this long after (ours)
REGION_PREFIX = "FR-BRA-"
_BOUNDARY_TOLERANCE_DEG = 0.005
_KEY_SHAPE = re.compile(r"^[A-Za-z0-9._\-+/=]{16,}$")
_ASPECTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
# The bulletin's French letters of a wind direction -> the API's.
_WIND_FROM = {"N": "N", "NE": "NE", "E": "E", "SE": "SE", "S": "S", "SO": "SW", "O": "W", "NO": "NW", "_": "variable", "VRB": "variable"}
# Past these a number is a mistake, not a measure (ours).
_MAX_ALTITUDE_M = 9000
_MAX_WIND_KMH = 400
_MAX_SNOW_CM = 3000
_TAG_RE = re.compile(r"<[^>]+>")
_SPACES_RE = re.compile(r"[ \t\r\f\v]+")
_BLANKS_RE = re.compile(r"\n{3,}")

# SAT code -> EAWS problem type (see the module docstring: 1, 2, 4 and 6 read on live bulletins, 3 and 5 not confirmed).
SAT_PROBLEMS: dict[str, str] = {
    "1": "new_snow",
    "2": "wind_slab",
    "3": "persistent_weak_layers",
    "4": "wet_snow",
    "5": "gliding_snow",
}


def meteofrance_bra_key_from_env(env: Optional[Mapping[str, str]] = None) -> tuple[Optional[str], Optional[str]]:
    """``(key, problem)`` read from ``VIGIE_METEOFRANCE_API_KEY``. A key with whitespace or fewer than 16 characters is refused
    without being quoted."""
    raw = ((env if env is not None else os.environ).get(KEY_ENV) or "").strip()
    if not raw:
        return None, None
    if not _KEY_SHAPE.match(raw):
        return None, f"{KEY_ENV} is set but is not shaped as a Météo-France API key: it is not used"
    return raw, None


# ----------------------------------------------------------------------------------------------------------------- massifs


@dataclass(frozen=True)
class _MassifShape:
    code: int
    name: Optional[str]
    area: float
    geom: Any
    prep: Any


class BRAMassifIndex:
    """Offline spatial index of the 35 Météo-France BRA massifs."""

    def __init__(self, path: Path = BRA_MASSIFS_PATH) -> None:
        with gzip.open(path, "rb") as fh:
            payload = json.loads(fh.read().decode("utf-8"))
        entries: list[_MassifShape] = []
        for feat in payload.get("features") or []:
            props = feat.get("properties") or {}
            code = props.get("code")
            raw_geom = feat.get("geometry")
            if not isinstance(code, int) or not raw_geom:
                continue
            geom = shape(raw_geom)
            if geom.is_empty:
                continue
            entries.append(_MassifShape(code, props.get("name"), float(geom.area), geom, prep(geom)))
        self._entries = tuple(entries)
        self._tree = STRtree([e.geom for e in self._entries])

    def matches(self, lat: float, lon: float) -> list[AvalancheRegion]:
        """The massif(s) holding the point, smallest first; a point within ``_BOUNDARY_TOLERANCE_DEG`` of a simplified edge falls back
        to the nearest massif."""
        pt = Point(lon, lat)
        hits = [self._entries[int(i)] for i in self._tree.query(pt) if self._entries[int(i)].prep.covers(pt)]
        if hits:
            hits.sort(key=lambda entry: entry.area)
        else:
            near: list[tuple[float, _MassifShape]] = []
            for i in self._tree.query(pt.buffer(_BOUNDARY_TOLERANCE_DEG)):
                entry = self._entries[int(i)]
                dist = float(entry.geom.distance(pt))
                if dist <= _BOUNDARY_TOLERANCE_DEG:
                    near.append((dist, entry))
            near.sort(key=lambda pair: (pair[0], pair[1].area))
            hits = [pair[1] for pair in near]
        return [AvalancheRegion(region_id=f"{REGION_PREFIX}{entry.code}", name=entry.name) for entry in hits]

    def touching(self, south: float, west: float, north: float, east: float) -> list[AvalancheRegion]:
        """The massifs a point of the rectangle could be matched with (``matches``): those within ``_BOUNDARY_TOLERANCE_DEG`` of it,
        smallest first. The rectangle is the grid cell of a node (ADR 0092)."""
        area = box(west, south, east, north).buffer(_BOUNDARY_TOLERANCE_DEG)
        hits = [self._entries[int(i)] for i in self._tree.query(area) if self._entries[int(i)].geom.intersects(area)]
        hits.sort(key=lambda entry: (entry.area, entry.code))
        return [AvalancheRegion(region_id=f"{REGION_PREFIX}{entry.code}", name=entry.name) for entry in hits]

    def codes(self) -> list[int]:
        return sorted(entry.code for entry in self._entries)


@lru_cache(maxsize=1)
def get_bra_index() -> BRAMassifIndex:
    return BRAMassifIndex()


def massif_code(region: AvalancheRegion) -> Optional[int]:
    """The massif code of a ``FR-BRA-<code>`` region, ``None`` for any other region."""
    if not region.region_id.startswith(REGION_PREFIX):
        return None
    tail = region.region_id[len(REGION_PREFIX):]
    return int(tail) if tail.isdigit() else None


# ------------------------------------------------------------------------------------------------------------------ parsing


def _last_sunday(year: int, month: int) -> date:
    first_of_next = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    last = first_of_next - timedelta(days=1)
    return last - timedelta(days=(last.weekday() + 1) % 7)


def paris_to_utc(naive: datetime) -> datetime:
    """A wall-clock time of Paris (the BRA dates carry no zone) as UTC. The rule is the European one (summer time from the last Sunday
    of March 02:00 to the last Sunday of October 03:00, the repeated hour read as summer time), written here so that no time-zone
    database is needed."""
    start = datetime.combine(_last_sunday(naive.year, 3), datetime.min.time()) + timedelta(hours=2)
    end = datetime.combine(_last_sunday(naive.year, 10), datetime.min.time()) + timedelta(hours=3)
    offset = timedelta(hours=2) if start <= naive < end else timedelta(hours=1)
    return (naive - offset).replace(tzinfo=timezone.utc)


def _parse_paris(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
        return paris_to_utc(parsed) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):  # OverflowError: a date at an end of the calendar
        return None


def clean_text(value: Any) -> Optional[str]:
    """Plain text with the provider's line breaks kept (the site renders them): tags stripped, spaces collapsed inside a line,
    at most one blank line in a row."""
    if not isinstance(value, str):
        return None
    text = _TAG_RE.sub(" ", value).replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(_SPACES_RE.sub(" ", line).strip() for line in text.split("\n"))
    text = _BLANKS_RE.sub("\n\n", text).strip()
    return text or None


def _text(root: ET.Element, path: str) -> Optional[str]:
    node = root.find(path)
    return clean_text(node.text) if node is not None and node.text else None


def _level(raw: Any) -> Optional[int]:
    return int(raw) if isinstance(raw, str) and raw.strip() in {"1", "2", "3", "4", "5"} else None


def _rating(level: int, elevation: Optional[AvalancheElevation], period: str = "all_day") -> AvalancheDangerRating:
    return AvalancheDangerRating(main_value=EAWS_DANGER_LABELS[level], level=level, valid_time_period=period, elevation=elevation)


def _band(level: Optional[int], rising: Optional[int], elevation: Optional[AvalancheElevation]) -> list[AvalancheDangerRating]:
    """One band of the massif: its level, or, when the bulletin says it changes during its day (``EVOLURISQUE1``/``2``: "indice de
    risque limité évoluant en marqué"), its level first and the one it turns to, as the CAAML sources write a change in the day
    (``earlier``, then ``later``). Météo-France gives no hour for the change, so none is said; dropping the second level would say
    "limité" where the bulletin says "marqué" (it is ``RISQUEMAXI``)."""
    if level is None:
        return []
    if rising is None or rising == level:
        return [_rating(level, elevation)]
    return [_rating(level, elevation, "earlier"), _rating(rising, elevation, "later")]


def _ratings(risque: ET.Element) -> list[AvalancheDangerRating]:
    low, high = _level(risque.get("RISQUE1")), _level(risque.get("RISQUE2"))
    low_rising, high_rising = _level(risque.get("EVOLURISQUE1")), _level(risque.get("EVOLURISQUE2"))
    altitude_raw = (risque.get("ALTITUDE") or "").strip()
    altitude = int(altitude_raw) if altitude_raw.isdigit() else None
    if altitude is not None:
        return _band(low, low_rising, AvalancheElevation(upper_bound=altitude)) + _band(
            high, high_rising, AvalancheElevation(lower_bound=altitude)
        )
    # No elevation band: the single level of the massif (RISQUE1 and how it changes, or RISQUEMAXI when RISQUE1 is empty).
    if low is not None:
        return _band(low, low_rising, None)
    single = _level(risque.get("RISQUEMAXI"))
    return [_rating(single, None)] if single is not None else []


def _problems(root: ET.Element, aspects: list[str]) -> list[AvalancheProblem]:
    sat = root.find("STABILITE/SitAvalTyp")
    if sat is None:
        return []
    problems: list[AvalancheProblem] = []
    seen: set[str] = set()
    for attr in ("SAT1", "SAT2"):
        ptype = SAT_PROBLEMS.get((sat.get(attr) or "").strip())
        if ptype is None or ptype in seen:
            continue
        seen.add(ptype)
        problems.append(AvalancheProblem(problem_type=ptype, aspects=list(aspects)))
    return problems


def _whole(raw: Optional[str], low: int, high: int) -> Optional[int]:
    """A whole number of the bulletin between ``low`` and ``high``, else ``None`` (``-1`` is how it says "none")."""
    text = (raw or "").strip()
    if not re.fullmatch(r"[0-9]{1,5}", text):
        return None
    return int(text) if low <= int(text) <= high else None


def _altitude(raw: Optional[str]) -> Optional[int]:
    return _whole(raw, 1, _MAX_ALTITUDE_M)


def _day(raw: Optional[str]) -> Optional[date]:
    """The day of a date of the bulletin, as written (Paris)."""
    try:
        return datetime.fromisoformat((raw or "").strip()).date()
    except ValueError:
        return None


def _weather(root: ET.Element) -> list[MassifWeatherStep]:
    table = root.find("METEO")
    if table is None:
        return []
    altitudes = [(n, _altitude(table.get(f"ALTITUDEVENT{n}"))) for n in (1, 2)]
    steps: list[MassifWeatherStep] = []
    for row in table.findall("ECHEANCE"):
        when = _parse_paris(row.get("DATE"))
        if when is None:
            continue
        winds: list[MassifWind] = []
        for n, altitude in altitudes:
            speed = _whole(row.get(f"FF{n}"), 0, _MAX_WIND_KMH)
            direction = _WIND_FROM.get((row.get(f"DD{n}") or "").strip().upper())
            if altitude is not None and (speed is not None or direction is not None):  # a wind without its altitude says nothing
                winds.append(MassifWind(elevation_m=altitude, speed_kmh=speed, direction=direction))
        freezing, limit = _altitude(row.get("ISO0")), _altitude(row.get("PLUIENEIGE"))
        if winds or freezing is not None or limit is not None:
            winds.sort(key=lambda wind: wind.elevation_m)
            steps.append(MassifWeatherStep(time=when, winds=winds, freezing_level_m=freezing, rain_snow_limit_m=limit))
    return sorted(steps, key=lambda step: step.time)


def _snow_cover(root: ET.Element) -> Optional[MassifSnowCover]:
    cover = root.find("ENNEIGEMENT")
    day = _day(cover.get("DATE")) if cover is not None else None
    if cover is None or day is None:
        return None
    depths: list[MassifSnowDepth] = []
    for row in cover.findall("NIVEAU"):
        altitude = _altitude(row.get("ALTI"))
        north, south = _whole(row.get("N"), 0, _MAX_SNOW_CM), _whole(row.get("S"), 0, _MAX_SNOW_CM)
        if altitude is not None and (north is not None or south is not None):
            depths.append(MassifSnowDepth(elevation_m=altitude, north_cm=north, south_cm=south))
    north_limit, south_limit = _altitude(cover.get("LimiteNord")), _altitude(cover.get("LimiteSud"))
    if not depths and north_limit is None and south_limit is None:
        return None
    depths.sort(key=lambda depth: depth.elevation_m)
    return MassifSnowCover(date=day, lower_limit_north_m=north_limit, lower_limit_south_m=south_limit, depths=depths)


def _fresh_snow(root: ET.Element) -> Optional[MassifFreshSnow]:
    fresh = root.find("NEIGEFRAICHE")
    if fresh is None:
        return None
    days: list[MassifFreshSnowDay] = []
    for row in fresh.findall("NEIGE24H"):
        day = _day(row.get("DATE"))
        low, high = _whole(row.get("SS24Min"), 0, _MAX_SNOW_CM), _whole(row.get("SS24Max"), 0, _MAX_SNOW_CM)
        if low is not None and high is not None and low > high:  # not a range: neither end can be trusted
            continue
        if day is not None and (low is not None or high is not None):
            days.append(MassifFreshSnowDay(date=day, min_cm=low, max_cm=high))
    if not days:
        return None
    return MassifFreshSnow(elevation_m=_altitude(fresh.get("ALTITUDESS")), days=sorted(days, key=lambda d: d.date))


def _join(*parts: Optional[str]) -> Optional[str]:
    kept = [p for p in parts if p]
    return "\n\n".join(kept) if kept else None


class UnreadableBulletin(ValueError):
    """A massif's bulletin is there, and cannot be placed or dated: the other massifs are not concerned."""


def parse_bra_xml(data: bytes, now_utc: datetime, *, region_name: Optional[str] = None) -> Optional[AvalancheBulletin]:
    """Normalise one ``BULLETINS_NEIGE_AVALANCHE`` document. ``None`` when there is no usable bulletin (empty answer, no massif
    code or no date, and no danger); raises ``ValueError`` when the document is not a BRA at all, ``UnreadableBulletin`` when it is one
    that gives a danger without its place or its date."""
    if not data or not data.strip():
        return None
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("BRA answer carries a DTD: refused")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError(f"BRA answer is not XML: {exc}") from exc
    if root.tag != "BULLETINS_NEIGE_AVALANCHE":
        raise ValueError(f"BRA answer has an unexpected root element <{root.tag}>")

    code = (root.get("ID") or "").strip()
    written_raw = (root.get("DATEBULLETIN") or "").strip()
    if not code.isdigit() or not written_raw:
        danger = root.find("CARTOUCHERISQUE/RISQUE")
        if danger is not None and (_ratings(danger) or _level(danger.get("RISQUEMAXI")) is not None):  # a danger is there, but not where or when: no "no bulletin"
            raise UnreadableBulletin("BRA answer has a danger and no massif code or no date")
        return None
    valid_from = _parse_paris(written_raw)
    if valid_from is None:  # a bulletin is there, but not when: no "no bulletin"
        raise UnreadableBulletin(f"BRA date {written_raw[:40]!r} cannot be read")
    # The two ends are the same in the recorded bulletins: one stands for the other when it is missing or cannot be read.
    valid_until = _parse_paris(root.get("DATEVALIDITE")) or _parse_paris(root.get("DATEECHEANCE"))

    risque = root.find("CARTOUCHERISQUE/RISQUE")
    max_level = _level(risque.get("RISQUEMAXI")) if risque is not None else None
    pente = root.find("CARTOUCHERISQUE/PENTE")
    aspects = [a for a in _ASPECTS if pente is not None and (pente.get(a) or "").strip().lower() == "true"]

    summary = _text(root, "CARTOUCHERISQUE/RESUME")
    if summary is None:
        summary = _join(_text(root, "CARTOUCHERISQUE/ACCIDENTEL"), _text(root, "CARTOUCHERISQUE/NATUREL"))
    stability_body = _text(root, "STABILITE/TEXTESANSTITRE") or _text(root, "STABILITE/TEXTE")

    tendency: list[AvalancheTendency] = []
    day2 = AvalancheTendency(
        valid_from=_parse_paris(risque.get("DATE_RISQUE_J2")) if risque is not None else None,
        highlights=_text(root, "CARTOUCHERISQUE/RisqueJ2"),
        comment=_text(root, "CARTOUCHERISQUE/CommentaireRisqueJ2"),
    )
    if any((day2.valid_from, day2.highlights, day2.comment)):
        tendency.append(day2)

    return AvalancheBulletin(
        bulletin_id=f"FR-BRA-{code}-{written_raw}",
        source="meteofrance_bra",
        lang="fr",
        publication_time=_parse_paris(root.get("DATEDIFFUSION")),
        valid_from=valid_from,
        valid_until=valid_until,
        unscheduled=(root.get("AMENDEMENT") or "").strip().lower() == "true",
        is_expired=valid_until is not None and now_utc > valid_until,
        max_danger_level=max_level,
        max_danger_label=EAWS_DANGER_LABELS.get(max_level) if max_level is not None else None,
        regions=[AvalancheRegion(region_id=f"{REGION_PREFIX}{int(code)}", name=(root.get("MASSIF") or "").strip() or region_name)],
        danger_ratings=_ratings(risque) if risque is not None else [],
        avalanche_problems=_problems(root, aspects),
        avalanche_activity_highlights=clean_text(risque.get("COMMENTAIRE")) if risque is not None else None,
        avalanche_activity_comment=summary,
        snowpack_highlights=_text(root, "STABILITE/TITRE"),
        snowpack_comment=_join(stability_body, _text(root, "QUALITE/TEXTE")),
        tendency=tendency,
        massif_weather=_weather(root),
        massif_snow_cover=_snow_cover(root),
        massif_fresh_snow=_fresh_snow(root),
        bulletin_url=BRA_WEB_URL,
        attribution=BRA_ATTRIBUTION,
    )


# ---------------------------------------------------------------------------------------------------------------- collector


@dataclass(frozen=True)
class BRAMassifBulletin:
    """What the API answered for one massif: the bulletin, or ``None`` when it publishes none (off season)."""

    code: int
    bulletin: Optional[AvalancheBulletin]
    fetched_utc: datetime


class MeteoFranceBRACollector(BaseCollector[BRAMassifBulletin]):
    """Cached collector of the Météo-France BRA of one massif (one cache entry per massif, one circuit for the service).

    A bulletin that cannot be read (``UnreadableBulletin``) is an answer of the service: it does not count towards the circuit, which
    would cut the other massifs. Its massif alone waits ``UNREADABLE_RETRY_S`` before it is asked again, and its last one held serves."""

    def __init__(self, api_key: str, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="meteofrance_bra",
            name="Météo-France BRA avalanche bulletins (DPBRA)",
            domain="avalanches",
            ttl_seconds=BRA_TTL_SECONDS,
            timeout_seconds=15.0,
            http_client=http_client,
            connection=METEO_FRANCE_PORTAL_CONNECTION,
        )
        self._key = api_key
        self._unreadable_since: dict[str, float] = {}  # massif's cache key -> when its bulletin could not be read
        self.secrets = (api_key,)

    def _record_failure(self, error_msg: str, cache_key: str = "global") -> None:
        if cache_key in self._unreadable_since:
            self.last_error = self.public_error(error_msg)
        else:
            super()._record_failure(error_msg, cache_key)

    def _can_attempt_network(self, cache_key: str = "global") -> bool:
        return self._unreadable_until(cache_key) is None and super()._can_attempt_network(cache_key)

    def _unreadable_until(self, cache_key: str) -> Optional[float]:
        """Until when a massif whose bulletin could not be read waits, or ``None``."""
        since = self._unreadable_since.get(cache_key)
        until = None if since is None else since + UNREADABLE_RETRY_S
        return until if until is not None and clock.monotonic() < until else None

    def _quiet_until(self, cache_key: str) -> Optional[float]:
        until = self._unreadable_until(cache_key)
        return super()._quiet_until(cache_key) if until is None else until

    def _circuit_token(self, cache_key: str) -> Any:
        since = self._unreadable_since.get(cache_key)
        return super()._circuit_token(cache_key) if since is None else since

    def _circuit_open_message(self, cache_key: str) -> str:
        if self._unreadable_until(cache_key) is not None:
            return f"{self.name}: the last bulletin of {cache_key} could not be read, it is asked again within {UNREADABLE_RETRY_S / 60:.0f} minutes"
        return super()._circuit_open_message(cache_key)

    async def fetch_massif(self, code: int, allow_stale_on_error: bool = True):  # type: ignore[no-untyped-def]
        """The bulletin of massif ``code`` (cached ``BRA_TTL_SECONDS``)."""
        return await self.fetch_ex(cache_key=f"massif:{code}", code=code, allow_stale_on_error=allow_stale_on_error)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> BRAMassifBulletin:
        code = int(kwargs["code"])
        self._unreadable_since.pop(f"massif:{code}", None)
        now_utc = datetime.fromtimestamp(clock.wall(), tz=timezone.utc)
        resp = await self._get(
            client,
            BRA_URL,
            params={"id-massif": str(code), "format": "xml"},
            headers={"apikey": self._key, "Accept": "application/xml, text/xml"},
        )
        if resp.status_code == 404:
            return BRAMassifBulletin(code, None, now_utc)
        resp.raise_for_status()
        if not resp.content.strip():  # not the 404 of a massif without a bulletin: nothing says that there is none
            raise ValueError("BRA answer is empty")
        try:
            bulletin = await clock.run_blocking(parse_bra_xml, resp.content, now_utc)
        except UnreadableBulletin:
            self._unreadable_since[f"massif:{code}"] = clock.monotonic()
            raise
        return BRAMassifBulletin(code, bulletin, now_utc)
