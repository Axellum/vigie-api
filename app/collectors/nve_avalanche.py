"""NVE avalanche warnings for Norway (the Norwegian Avalanche Warning Service, varsom.no): the avalanche API on ``api01.nve.no``.

NVE writes a warning a day for its forecast regions (24 "A" and 22 "B" regions), in the afternoon before the day it is for:
in the recording of 10 and 11 March 2026 every "A" region had one and no "B" region. The data is published under the
**Norwegian Licence for Open Government Data (NLOD)** with the credit "Varsler fra Snøskredvarslingen i Norge og
www.varsom.no" (https://api.nve.no/doc/snoeskredvarsel/, read on 2026-11-30).

* ``GET /hydrology/forecast/avalanche/v6.3.2/api/Warning/All/2/<today>/<tomorrow>`` (Norwegian dates) answers the warnings of
  every region for the two days, in English (``2``), about 130 KB. It is the only upstream call of this module: one request for
  the whole of Norway, cached 30 minutes, asked only when a client asks for a point in a region. The region of a point is found
  **offline** with ``app/data/nve-avalanche-regions.geojson.gz`` (NVE's own outlines, ``tools/build_nve_regions.py``).
* A region with no warning has an entry with ``RegId`` 0 and danger level 0 ("not assessed"): every region in summer, the
  "B" regions on both days of the March recording. Such an entry is no bulletin.
* The dates carry no zone. They are Norwegian time: the CAP version of the same warnings says ``+01:00`` on 2026-03-10 and
  ``+02:00`` on 2026-04-20 (Svalbard included), the European summer-time rule of ``paris_to_utc``.

What NVE writes is kept in its words. The English edition translates the main message, the problems, the advice and the
mountain weather, and leaves some long texts in Norwegian: they are served as NVE wrote them, never translated. What the API
adds is derived and said so in the field descriptions and in ``docs/data-sources.md``:

* the EAWS label of a level (NVE's levels 1 to 5 are the European avalanche danger scale: "published according to international
  standards", https://www.varsom.no/en/avalanches/about-avalanches/avalanche-danger-scale/);
* the EAWS problem type of ``AvalancheProblemTypeId`` (``NVE_PROBLEMS``) and ``slab`` / ``loose`` of ``AvalancheTypeId``;
* the aspects of ``ValidExpositions``, eight flags read N, NE, E, SE, S, SW, W, NW: the only order of the sixteen possible (a
  start and a direction) that agrees with seven bulletins of the 2025-2026 season whose text names the aspects;
* the heights of ``ExposedHeightFill``: 1 above ``ExposedHeight1``, 2 below it, 4 between ``ExposedHeight2`` and
  ``ExposedHeight1``, each checked against the text of real bulletins; 3 was in none and gives no height.
"""
from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import httpx
from shapely.geometry import Point, shape
from shapely.prepared import prep
from shapely.strtree import STRtree

from app import clock
from app.attribution import credit_text
from app.collectors.base import BaseCollector
from app.collectors.meteofrance_bra import paris_to_utc
from app.models.avalanches import (
    EAWS_DANGER_LABELS,
    AvalancheBulletin,
    AvalancheDangerRating,
    AvalancheElevation,
    AvalancheProblem,
    AvalancheRegion,
)

NVE_API_BASE = "https://api01.nve.no/hydrology/forecast/avalanche/v6.3.2/api"
NVE_WEB_URL = "https://www.varsom.no/en/avalanches/avalanche-warnings/"
NVE_ATTRIBUTION = credit_text("nve_avalanche")
NVE_REGIONS_PATH = Path(__file__).resolve().parent.parent / "data" / "nve-avalanche-regions.geojson.gz"
NVE_TTL_SECONDS = 1800
NVE_LANG_KEY = 2  # English; 1 is Norwegian
REGION_PREFIX = "NO-"
_BOUNDARY_TOLERANCE_DEG = 0.005
_ASPECTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
_NOT_GIVEN = {"not given", "ikke gitt"}
_SPACES_RE = re.compile(r"[ \t\f\v]+")
_BLANKS_RE = re.compile(r"\n{3,}")

# AvalancheProblemTypeId (the list of https://api.nve.no/doc/snoeskredvarsel/) -> EAWS avalanche problem. 0 ("not given") and any
# other id are left out.
NVE_PROBLEMS: dict[int, str] = {
    3: "new_snow",  # new snow (loose snow avalanches)
    7: "new_snow",  # new snow (slab avalanches)
    10: "wind_slab",  # wind-drifted snow (slab avalanches)
    30: "persistent_weak_layers",  # persistent weak layer (slab avalanches)
    5: "wet_snow",  # wet snow (loose snow avalanches)
    45: "wet_snow",  # wet snow (slab avalanches)
    50: "gliding_snow",  # glide avalanches
}
NVE_AVALANCHE_TYPES: dict[int, str] = {10: "slab", 20: "loose"}


# ----------------------------------------------------------------------------------------------------------------- regions


@dataclass(frozen=True)
class _RegionShape:
    region_id: int
    name: Optional[str]
    kind: Optional[str]
    area: float
    geom: Any
    prep: Any


class NVERegionIndex:
    """Offline spatial index of NVE's avalanche forecast regions (mainland Norway and Svalbard)."""

    def __init__(self, path: Path = NVE_REGIONS_PATH) -> None:
        with gzip.open(path, "rb") as fh:
            payload = json.loads(fh.read().decode("utf-8"))
        entries: list[_RegionShape] = []
        for feat in payload.get("features") or []:
            props = feat.get("properties") or {}
            region_id = props.get("id")
            raw_geom = feat.get("geometry")
            if not isinstance(region_id, int) or not raw_geom:
                continue
            geom = shape(raw_geom)
            if geom.is_empty:
                continue
            entries.append(_RegionShape(region_id, props.get("name"), props.get("type"), float(geom.area), geom, prep(geom)))
        self._entries = tuple(entries)
        self._tree = STRtree([e.geom for e in self._entries])

    def matches(self, lat: float, lon: float) -> list[AvalancheRegion]:
        """The region(s) holding the point, smallest first; a point within ``_BOUNDARY_TOLERANCE_DEG`` of a simplified edge falls
        back to the nearest region."""
        pt = Point(lon, lat)
        hits = [self._entries[int(i)] for i in self._tree.query(pt) if self._entries[int(i)].prep.covers(pt)]
        if hits:
            hits.sort(key=lambda entry: entry.area)
        else:
            near: list[tuple[float, _RegionShape]] = []
            for i in self._tree.query(pt.buffer(_BOUNDARY_TOLERANCE_DEG)):
                entry = self._entries[int(i)]
                dist = float(entry.geom.distance(pt))
                if dist <= _BOUNDARY_TOLERANCE_DEG:
                    near.append((dist, entry))
            near.sort(key=lambda pair: (pair[0], pair[1].area))
            hits = [pair[1] for pair in near]
        return [AvalancheRegion(region_id=f"{REGION_PREFIX}{entry.region_id}", name=entry.name) for entry in hits]

    def ids(self) -> list[int]:
        return sorted(entry.region_id for entry in self._entries)

    def kind_of(self, region_id: str) -> Optional[str]:
        """``"A"`` or ``"B"`` for a ``NO-<id>`` region of the index, ``None`` otherwise."""
        number = nve_region_number(region_id)
        return next((e.kind for e in self._entries if e.region_id == number), None)


@lru_cache(maxsize=1)
def get_nve_index() -> NVERegionIndex:
    return NVERegionIndex()


def nve_region_number(region_id: str) -> Optional[int]:
    """NVE's number of a ``NO-<id>`` region, ``None`` for any other region."""
    if not region_id.startswith(REGION_PREFIX):
        return None
    tail = region_id[len(REGION_PREFIX):]
    return int(tail) if tail.isdigit() else None


# ------------------------------------------------------------------------------------------------------------------ parsing


def norwegian_date(now_utc: datetime) -> date:
    """The date in Norway at ``now_utc`` (Central European time, with the European summer-time rule of ``paris_to_utc``)."""
    naive = now_utc.astimezone(timezone.utc).replace(tzinfo=None)
    summer = naive + timedelta(hours=2)
    if paris_to_utc(summer) == naive.replace(tzinfo=timezone.utc):
        return summer.date()
    return (naive + timedelta(hours=1)).date()


def _norwegian_time(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return paris_to_utc(parsed) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def clean_text(value: Any) -> Optional[str]:
    """NVE's text with its line breaks kept: spaces collapsed inside a line, at most one blank line in a row; ``None`` when empty."""
    if not isinstance(value, str):
        return None
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(_SPACES_RE.sub(" ", line).strip() for line in text.split("\n"))
    text = _BLANKS_RE.sub("\n\n", text).strip()
    return text or None


def _join(*parts: Optional[str]) -> Optional[str]:
    kept = [p for p in parts if p]
    return "\n\n".join(kept) if kept else None


def _level(raw: Any) -> Optional[int]:
    """A danger level 1 to 5; 0 ("not assessed"), anything else or nothing is unknown."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if 1 <= raw <= 5 else None
    if isinstance(raw, str) and raw.strip() in {"1", "2", "3", "4", "5"}:
        return int(raw.strip())
    return None


def _int(raw: Any) -> Optional[int]:
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else None


def aspects_of(raw: Any) -> list[str]:
    """The aspects of ``ValidExpositions`` (eight ``0``/``1`` flags, N first, clockwise); anything else gives none."""
    if not isinstance(raw, str) or len(raw) != 8 or set(raw) - {"0", "1"}:
        return []
    return [aspect for aspect, flag in zip(_ASPECTS, raw, strict=True) if flag == "1"]


def elevation_of(fill: Any, height1: Any, height2: Any) -> Optional[AvalancheElevation]:
    """The heights of a problem: fill 1 above ``height1``, 2 below it, 4 between ``height2`` and ``height1``; 3, 0 or a height
    that is missing gives none."""
    h1, h2 = _int(height1), _int(height2)
    if fill == 1 and h1 is not None:
        return AvalancheElevation(lower_bound=h1)
    if fill == 2 and h1 is not None:
        return AvalancheElevation(upper_bound=h1)
    if fill == 4 and h1 is not None and h2 is not None and h2 < h1:
        return AvalancheElevation(lower_bound=h2, upper_bound=h1)
    return None


def _problems(raw_list: Any) -> list[AvalancheProblem]:
    if not isinstance(raw_list, list):
        return []
    problems: list[AvalancheProblem] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        ptype = NVE_PROBLEMS.get(_int(item.get("AvalancheProblemTypeId")) or 0)
        if ptype is None:
            continue
        level = _level(item.get("DangerLevel"))
        size = _int(item.get("DestructiveSizeExtId"))
        problems.append(
            AvalancheProblem(
                problem_type=ptype,
                danger_rating_value=EAWS_DANGER_LABELS[level] if level is not None else None,
                danger_level=level,
                elevation=elevation_of(item.get("ExposedHeightFill"), item.get("ExposedHeight1"), item.get("ExposedHeight2")),
                aspects=aspects_of(item.get("ValidExpositions")),
                avalanche_size=size if size is not None and 1 <= size <= 5 else None,
                avalanche_type=NVE_AVALANCHE_TYPES.get(_int(item.get("AvalancheTypeId")) or 0),
                comment=clean_text(item.get("TriggerSenitivityPropagationDestuctiveSizeText")),
            )
        )
    return problems


def _advice(raw_list: Any) -> list[str]:
    if not isinstance(raw_list, list):
        return []
    texts = [clean_text(item.get("Text")) for item in raw_list if isinstance(item, dict)]
    return [text for text in texts if text]


def _mountain_weather(raw: Any) -> list[str]:
    if not isinstance(raw, dict) or not isinstance(raw.get("MeasurementTexts"), list):
        return []
    items = [item for item in raw["MeasurementTexts"] if isinstance(item, dict)]
    items.sort(key=lambda item: _int(item.get("SortOrder")) or 0)
    texts = [clean_text(item.get("Text")) for item in items]
    return [text for text in texts if text]


def _emergency(raw: Any) -> Optional[str]:
    text = clean_text(raw)
    return text if text is not None and text.lower() not in _NOT_GIVEN else None


def parse_nve_warning(item: dict[str, Any], now_utc: datetime) -> Optional[AvalancheBulletin]:
    """One warning of ``Warning/All`` as a bulletin; ``None`` for an entry that is no warning (``RegId`` 0) or has no region or
    no validity."""
    reg_id = _int(item.get("RegId"))
    region_id = _int(item.get("RegionId"))
    if not reg_id or region_id is None:
        return None
    valid_from = _norwegian_time(item.get("ValidFrom"))
    valid_until = _norwegian_time(item.get("ValidTo"))
    if valid_from is None or valid_until is None:
        return None
    level = _level(item.get("DangerLevel"))
    name = clean_text(item.get("RegionName"))
    return AvalancheBulletin(
        bulletin_id=str(reg_id),
        source="nve_avalanche",
        lang="en" if item.get("LangKey") == 2 else None,
        publication_time=_norwegian_time(item.get("PublishTime")),
        valid_from=valid_from,
        valid_until=valid_until,
        next_update=_norwegian_time(item.get("NextWarningTime")),
        is_expired=now_utc > valid_until,
        max_danger_level=level,
        max_danger_label=EAWS_DANGER_LABELS[level] if level is not None else None,
        regions=[AvalancheRegion(region_id=f"{REGION_PREFIX}{region_id}", name=name)],
        danger_ratings=[AvalancheDangerRating(main_value=EAWS_DANGER_LABELS[level], level=level)] if level is not None else [],
        avalanche_problems=_problems(item.get("AvalancheProblems")),
        avalanche_activity_highlights=_join(clean_text(item.get("MainText")), _emergency(item.get("EmergencyWarning"))),
        avalanche_activity_comment=_join(
            clean_text(item.get("AvalancheDanger")),
            clean_text(item.get("LatestAvalancheActivity")),
            clean_text(item.get("LatestObservations")),
        ),
        snowpack_comment=_join(clean_text(item.get("SnowSurface")), clean_text(item.get("CurrentWeaklayers"))),
        advice=_advice(item.get("AvalancheAdvices")),
        mountain_weather=_mountain_weather(item.get("MountainWeather")),
        bulletin_url=NVE_WEB_URL,
        attribution=NVE_ATTRIBUTION,
    )


@dataclass(frozen=True)
class NVEFeed:
    """What ``Warning/All`` answered: the warnings by region, and every region the answer names (with a warning or not)."""

    bulletins: tuple[AvalancheBulletin, ...]
    by_region: dict[str, tuple[AvalancheBulletin, ...]]
    regions_in_answer: frozenset[str]
    fetched_utc: datetime

    def match_region(self, region_id: str) -> list[AvalancheBulletin]:
        return list(self.by_region.get(region_id, ()))


def parse_nve_warnings(payload: Any, now_utc: datetime) -> NVEFeed:
    """Normalise the answer of ``Warning/All``; raises ``ValueError`` when it is not a list of warnings."""
    if not isinstance(payload, list):
        raise ValueError("NVE Warning/All did not return a list")
    bulletins: list[AvalancheBulletin] = []
    by_region: dict[str, list[AvalancheBulletin]] = {}
    named: set[str] = set()
    for item in payload:
        if not isinstance(item, dict):
            continue
        region_id = _int(item.get("RegionId"))
        if region_id is None:
            continue
        named.add(f"{REGION_PREFIX}{region_id}")
        bulletin = parse_nve_warning(item, now_utc)
        if bulletin is None:
            continue
        bulletins.append(bulletin)
        by_region.setdefault(bulletin.regions[0].region_id, []).append(bulletin)
    if payload and not named:
        raise ValueError("NVE Warning/All answered entries without a RegionId")
    return NVEFeed(
        bulletins=tuple(bulletins),
        by_region={rid: tuple(sorted(items, key=lambda b: b.valid_from or now_utc)) for rid, items in by_region.items()},
        regions_in_answer=frozenset(named),
        fetched_utc=now_utc,
    )


# ---------------------------------------------------------------------------------------------------------------- collector


def warnings_url(today: date) -> str:
    """The address of the warnings of every region for ``today`` and the next day (Norwegian dates), in English."""
    return f"{NVE_API_BASE}/Warning/All/{NVE_LANG_KEY}/{today.isoformat()}/{(today + timedelta(days=1)).isoformat()}"


class NVEAvalancheCollector(BaseCollector[NVEFeed]):
    """Cached collector of NVE's avalanche warnings: one request for the whole of Norway every 30 minutes at most."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None, region_index: Optional[NVERegionIndex] = None) -> None:
        super().__init__(
            provider_id="nve_avalanche",
            name="NVE avalanche warnings (Varsom, Norway)",
            domain="avalanches",
            ttl_seconds=NVE_TTL_SECONDS,
            timeout_seconds=20.0,
            http_client=http_client,
        )
        self._region_index = region_index

    @property
    def region_index(self) -> NVERegionIndex:
        if self._region_index is None:
            self._region_index = get_nve_index()
        return self._region_index

    async def fetch_feed(self, allow_stale_on_error: bool = True):  # type: ignore[no-untyped-def]
        """The warnings of today and tomorrow in Norway (cached ``NVE_TTL_SECONDS``)."""
        return await self.fetch_ex(cache_key="feed", allow_stale_on_error=allow_stale_on_error)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> NVEFeed:
        now_utc = datetime.fromtimestamp(clock.wall(), tz=timezone.utc)
        resp = await self._get(client, warnings_url(norwegian_date(now_utc)), headers={"Accept": "application/json"})
        resp.raise_for_status()
        payload = resp.json()
        return await clock.run_blocking(parse_nve_warnings, payload, now_utc)
