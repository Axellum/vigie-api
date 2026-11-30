"""GeoSphere Austria collector: the official weather warnings of Austria as ``Vigilance`` objects.

GeoSphere's Warn API (https://openapi.hub.geosphere.at/warnapi/v1/, its specification ``openapi.json`` 1.1.0 read on 2026-11-30,
served at ``https://warnungen.zamg.at/wsapp/api``) is the dataset "warnungen v1" of its Data Hub
(https://data.hub.geosphere.at/en/dataset/warnungen-v1), **CC BY 4.0** (the dataset page and the ``license`` of the
specification). The warnings cover the permanently settled areas, by municipality; "the high alpine regions of Austria are not
covered by a warning" (the dataset page). Three of its addresses are read:

- ``getWarnstatus``: every warning the meteorologists issued, one GeoJSON feature per warning: ``warnid`` (``w<warnid>c<chgid>v
  <verlaufid>``: the warning, its version, its step), ``wtype`` (the documented codes ``1=storm, 2=rain, 3=snow, 4=black ice,
  5=thunderstorm, 6=heat, 7=cold``), ``wlevel`` (``1=yellow, 2=orange, 3=red``), ``start`` and ``end`` (Unix seconds; the start of
  2026-12-02 00:00 in Vienna was 1796166000, 2026-12-01 23:00 UTC), the municipality codes (``gemeinden``: 1,164 for one warning
  on 2026-11-30, not repeated in the answer) and their outline merged into one MultiPolygon;
- ``getGewitterAuto``: the automated thunderstorm warnings, one feature per municipality (``gemeindenr``, ``intensitaet``, a
  MultiPoint); no time, no text, no level. GeoSphere's warning page shows them under "Thunderstorm" (``showgwa`` is 1 for that
  type only, ``getRTConfig``), so their event is that name and their phenomenon ``thunderstorm``. MeteoAlarm's Austrian feed carries them as one-hour yellow warnings by district
  (identifiers with ``_ATNT_``, 98 in November 2026 in the archive of the public instance), so they are read too. GeoSphere's own
  warning map draws ``intensitaet`` 1 as a thunderstorm and 2 and 3 as a thunderstorm with hail (its script); no documentation
  gives it a level, so none is given here (the value stays in ``level_original``);
- ``getWarningsForCoords``: the municipality at a position, its outline, its name and the words of the warnings in force there, in
  German or English (``lang``). ``getWarnstatus`` carries no words, so each version of a warning is asked once per language, at a
  point inside its outline, and its words are kept while that version lasts; the municipality of an automated thunderstorm warning
  is asked once (its outline and name are kept). At most ``MAX_LOOKUPS`` of these requests are sent in one refresh: what is left
  waits for the next one, and the answer says how many warnings have no words or no outline yet.

The answers are in MGI / Austria Lambert (``EPSG:31287``, the specification: "This API returns GEOJSON in MGI/EPSG 31287 (Austria
Lambert) projection!"), brought to WGS 84 by ``app.collectors.austria_lambert``. GeoSphere simplified the outlines (tolerance
375 m) from Statistik Austria's municipalities of 2025-01-01.

The words, the times, the codes and the outlines are passed as GeoSphere gave them; the level and the phenomenon beside them are
ours (``derived``). ``event`` is the name GeoSphere's warning page gives each type (``getRTConfig``, read on 2026-11-30); the
headline is empty (the API gives none). No published request limit for this API (the specification; the Data Hub's 240 an hour
is for its dataset API): a ceiling of ours in ``app/collectors/budget.py``.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

import httpx
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from app.attribution import credit_text
from app.collectors.austria_lambert import geometry_to_wgs84
from app.collectors.base import BaseCollector, Collected, Fetched
from app.collectors.budget import BudgetExhaustedError
from app.geo import geojson_to_shape
from app.models.schemas import SeverityLevel
from app.models.vigilance import (
    Vigilance,
    VigilanceArea,
    VigilanceGeocode,
    VigilanceParameter,
    VigilancePhenomenon,
    VigilanceText,
)

logger = logging.getLogger(__name__)

API = "https://warnungen.zamg.at/wsapp/api"
WARNSTATUS_URL = f"{API}/getWarnstatus"
THUNDERSTORMS_URL = f"{API}/getGewitterAuto"
COORDS_URL = f"{API}/getWarningsForCoords"
TTL_SECONDS = 300
LANGUAGES = ("de", "en")
MAX_LOOKUPS = 30  # ``getWarningsForCoords`` requests in one refresh at most
MAX_MUNICIPALITIES = 3000  # outlines kept (Austria had 2,092 municipalities on 2025-01-01, the base of the API's outlines)
ISSUER = "GeoSphere Austria"
GEOCODE_SCHEME = "gemeindenr"  # the API's own name of the municipality code

# ``wlevel`` / ``warnstufeid`` -> our level (the specification: "1=yellow, 2=orange, 3=red").
LEVELS: dict[int, SeverityLevel] = {1: SeverityLevel.YELLOW, 2: SeverityLevel.ORANGE, 3: SeverityLevel.RED}

# ``wtype`` / ``warntypid`` -> our phenomenon (the specification: "1=storm, 2=rain, 3=snow, 4=black ice, 5=thunderstorm, 6=heat,
# 7=cold"; the grouping is ours). A code not in the list is "other".
PHENOMENA: dict[int, VigilancePhenomenon] = {
    1: VigilancePhenomenon.WIND,
    2: VigilancePhenomenon.RAIN,
    3: VigilancePhenomenon.SNOW_ICE,
    4: VigilancePhenomenon.SNOW_ICE,
    5: VigilancePhenomenon.THUNDERSTORM,
    6: VigilancePhenomenon.HEAT,
    7: VigilancePhenomenon.COLD,
}

# The name of each type on GeoSphere's warning page (``getRTConfig?lang=de`` and ``lang=en``, ``warnparameters[].label``, read on
# 2026-11-30); ``tools/check_live_feeds.py`` compares them with the page every week.
EVENT_NAMES: dict[int, dict[str, str]] = {
    1: {"de": "Wind", "en": "Wind"},
    2: {"de": "Regen", "en": "Rain"},
    3: {"de": "Schnee", "en": "Snow"},
    4: {"de": "Glatteis", "en": "Black Ice"},
    5: {"de": "Gewitter", "en": "Thunderstorm"},
    6: {"de": "Hitze", "en": "Heat Stress"},
    7: {"de": "Kälte", "en": "Cold Stress"},
}

# The titles GeoSphere's warning page gives the texts of a warning (``getRTConfig``, ``l10n``, read on 2026-11-30): ``text`` is the
# description, ``empfehlungen`` ("Handlungsempfehlungen", "recommended actions") the instruction; ``auswirkungen`` and
# ``meteotext`` are kept as parameters under the page's titles, ``updategrund`` (no title on the page) under its own name.
PARAMETER_TITLES: dict[str, dict[str, str]] = {
    "auswirkungen": {"de": "Mögliche Auswirkungen", "en": "possible impact and recommended actions"},
    "meteotext": {"de": "Meteorologische Beschreibung", "en": "meteorological description"},
    "updategrund": {"de": "updategrund", "en": "updategrund"},
}

WARNID = re.compile(r"^w(\d+)c(\d+)v(\d+)$")


@dataclass(frozen=True)
class Words:
    """The words of one version of a warning, in the languages that answered, and its time of issue."""

    texts: tuple[VigilanceText, ...]
    sent_utc: Optional[int]


@dataclass(frozen=True)
class Municipality:
    """A municipality as ``getWarningsForCoords`` gives it: its name and outline (WGS 84)."""

    name: Optional[str]
    shape: Optional[BaseGeometry]


@dataclass(frozen=True)
class GeoSphereWarnings:
    """The warnings and the automated thunderstorm warnings in force, and what could not be read."""

    vigilances: tuple[Vigilance, ...]
    warnings: int = 0  # warnings of ``getWarnstatus``
    thunderstorms: int = 0  # automated thunderstorm warnings of ``getGewitterAuto``
    skipped: int = 0  # features that could not be read (not served)
    without_words: int = 0  # warnings served without their words (not asked yet, or not found)
    without_outline: int = 0  # automated thunderstorm warnings served without the outline of their municipality


@dataclass(frozen=True)
class _Warning:
    warnid: str
    key: Optional[tuple[int, int, int]]
    wtype: int
    wlevel: int
    start: Optional[int]
    end: Optional[int]
    shape: Optional[BaseGeometry]


@dataclass(frozen=True)
class _Thunderstorm:
    municipality: str
    intensity: Optional[int]
    point: Optional[tuple[float, float]]  # lon, lat


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _clean(value: Any) -> Optional[str]:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _int(value: Any) -> Optional[int]:
    """An integer given as a number or as digits (``start`` is a string of digits); ``None`` otherwise."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def derive_level(code: Optional[int]) -> Optional[SeverityLevel]:
    return LEVELS.get(code) if code is not None else None


def derive_phenomenon(code: Optional[int]) -> Optional[VigilancePhenomenon]:
    return None if code is None else PHENOMENA.get(code, VigilancePhenomenon.OTHER)


def parse_create(value: Any) -> Optional[int]:
    """``2026-11-30 08:00:00+00`` (the ``create`` of a warning) -> UTC epoch seconds; ``None`` if it is not one."""
    text = _clean(value)
    if text is None:
        return None
    if re.search(r"[+-]\d{2}$", text):
        text += ":00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return int(parsed.timestamp()) if parsed.tzinfo is not None else None


def warning_key(warnid: Any) -> Optional[tuple[int, int, int]]:
    """``w20c202611300v31`` -> ``(20, 202611300, 31)``: the warning, its version (``chgid``) and its step (``verlaufid``)."""
    match = WARNID.match(warnid) if isinstance(warnid, str) else None
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def _shape_of(geometry: Any) -> Optional[BaseGeometry]:
    """The WGS 84 shape of a polygon of the API (``EPSG:31287``); ``None`` when it cannot be read."""
    try:
        return geojson_to_shape(geometry_to_wgs84(geometry))
    except ValueError:
        return None


def inner_point(shape: BaseGeometry) -> tuple[float, float]:
    """A point well inside a warning (in its largest polygon), to ask for its words: longitude and latitude, 5 decimals."""
    parts = list(shape.geoms) if isinstance(shape, MultiPolygon) else [shape]
    largest = max((p for p in parts if isinstance(p, Polygon)), key=lambda p: p.area, default=shape)
    point = largest.representative_point()
    return round(point.x, 5), round(point.y, 5)


def parse_warnstatus(payload: Any) -> tuple[list[_Warning], int]:
    """The warnings of ``getWarnstatus`` and the number of features that could not be read.

    Raises ``ValueError`` when the answer is not a FeatureCollection (the collector keeps its last good answer).
    """
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
        raise ValueError("GeoSphere getWarnstatus: not a FeatureCollection")
    warnings: list[_Warning] = []
    skipped = 0
    for feature in payload["features"]:
        properties = _obj(_obj(feature).get("properties"))
        warnid, wtype, wlevel = _clean(properties.get("warnid")), _int(properties.get("wtype")), _int(properties.get("wlevel"))
        shape = _shape_of(_obj(feature).get("geometry"))
        if warnid is None or wtype is None or wlevel is None or shape is None:
            skipped += 1
            continue
        warnings.append(
            _Warning(
                warnid=warnid,
                key=warning_key(warnid),
                wtype=wtype,
                wlevel=wlevel,
                start=_int(properties.get("start")),
                end=_int(properties.get("end")),
                shape=shape,
            )
        )
    return warnings, skipped


def parse_thunderstorms(payload: Any) -> tuple[list[_Thunderstorm], int]:
    """The automated thunderstorm warnings of ``getGewitterAuto`` and the number of features that could not be read.

    The specification names the municipality ``gemeindenr`` (its example says ``gemeinde``): both are read. Raises ``ValueError``
    when the answer is not a FeatureCollection.
    """
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
        raise ValueError("GeoSphere getGewitterAuto: not a FeatureCollection")
    storms: list[_Thunderstorm] = []
    skipped = 0
    for feature in payload["features"]:
        properties = _obj(_obj(feature).get("properties"))
        code = properties.get("gemeindenr", properties.get("gemeinde"))
        municipality = str(code).strip() if isinstance(code, (int, str)) and not isinstance(code, bool) and str(code).strip() else None
        if municipality is None:
            skipped += 1
            continue
        point: Optional[tuple[float, float]] = None
        try:
            converted = geometry_to_wgs84(_obj(feature).get("geometry"))
            first = converted["coordinates"][0] if converted["type"] == "MultiPoint" else converted["coordinates"]
            point = (round(first[0], 5), round(first[1], 5))
        except (ValueError, IndexError, TypeError, KeyError):
            point = None
        storms.append(_Thunderstorm(municipality=municipality, intensity=_int(properties.get("intensitaet")), point=point))
    return storms, skipped


def words_of(answers: dict[str, Any], key: tuple[int, int, int], wtype: int) -> Optional[Words]:
    """The words of one version of a warning in the answers of ``getWarningsForCoords`` (by language), or ``None`` if none has it."""
    texts: list[VigilanceText] = []
    sent: Optional[int] = None
    for language in LANGUAGES:
        found = None
        for item in _obj(_obj(_obj(answers.get(language)).get("properties"))).get("warnings") or []:
            properties = _obj(_obj(item).get("properties"))
            if (_int(properties.get("warnid")), _int(properties.get("chgid")), _int(properties.get("verlaufid"))) == key:
                found = properties
                break
        if found is None:
            continue
        sent = sent if sent is not None else parse_create(found.get("create"))
        parameters = [
            VigilanceParameter(name=titles[language], value=value)
            for field, titles in PARAMETER_TITLES.items()
            if (value := _clean(found.get(field))) is not None
        ]
        text = VigilanceText(
            language=language,
            sender_name=ISSUER,
            event=EVENT_NAMES.get(wtype, {}).get(language),
            description=_clean(found.get("text")),
            instruction=_clean(found.get("empfehlungen")),
            parameters=parameters,
        )
        if text.description or text.instruction or text.parameters:
            texts.append(text)
    return Words(tuple(texts), sent) if texts else None


def municipality_of(answer: Any) -> Municipality:
    """The name and the outline of the municipality of a ``getWarningsForCoords`` answer."""
    feature = _obj(answer)
    location = _obj(_obj(_obj(feature.get("properties")).get("location")).get("properties"))
    return Municipality(name=_clean(location.get("name")), shape=_shape_of(feature.get("geometry")))


def _event(wtype: int) -> Optional[str]:
    names = EVENT_NAMES.get(wtype, {})
    return names.get("en") or names.get("de")


def warning_vigilance(warning: _Warning, words: Optional[Words]) -> Vigilance:
    level, phenomenon = derive_level(warning.wlevel), derive_phenomenon(warning.wtype)
    vigilance = Vigilance(
        id=f"geosphere:{warning.warnid}",
        source="geosphere",
        country="AT",
        attribution=credit_text("geosphere_warnings"),
        identifier=warning.warnid,
        sent_utc=words.sent_utc if words else None,
        onset_utc=warning.start,
        expires_utc=warning.end,
        level=level,
        level_original=str(warning.wlevel),
        phenomenon=phenomenon,
        phenomenon_original=str(warning.wtype),
        event=_event(warning.wtype),
        issuer=ISSUER,
        texts=list(words.texts) if words else [],
        area=VigilanceArea(has_polygon=warning.shape is not None),
        derived=[name for name, value in (("level", level), ("phenomenon", phenomenon)) if value is not None],
    )
    return vigilance.with_shape(warning.shape)


def thunderstorm_vigilance(storm: _Thunderstorm, municipality: Optional[Municipality]) -> Vigilance:
    shape = municipality.shape if municipality else None
    vigilance = Vigilance(
        id=f"geosphere:gewitterauto:{storm.municipality}",
        source="geosphere",
        country="AT",
        attribution=credit_text("geosphere_warnings"),
        identifier=f"gewitterauto:{storm.municipality}",
        level=None,
        level_original=None if storm.intensity is None else str(storm.intensity),
        phenomenon=VigilancePhenomenon.THUNDERSTORM,  # every feature of ``getGewitterAuto`` is a thunderstorm warning
        event=EVENT_NAMES[5]["en"],  # GeoSphere's page shows these warnings under "Thunderstorm" (``showgwa`` of type 5 only)
        issuer=ISSUER,
        area=VigilanceArea(
            description=municipality.name if municipality else None,
            geocodes=[VigilanceGeocode(scheme=GEOCODE_SCHEME, value=storm.municipality)],
            has_polygon=shape is not None,
        ),
        derived=["phenomenon"],
    )
    return vigilance.with_shape(shape)


class GeoSphereCollector(BaseCollector[GeoSphereWarnings]):
    """The warnings of Austria: ``getWarnstatus`` and ``getGewitterAuto`` every 5 minutes at most, the words and outlines once."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="geosphere_warnings",
            name="GeoSphere Austria weather warnings",
            domain="warnings",
            ttl_seconds=TTL_SECONDS,
            http_client=http_client,
        )
        self._words: dict[str, Optional[Words]] = {}  # warnid -> its words (``None``: asked, not found)
        self._municipalities: dict[str, Municipality] = {}

    async def fetch_warnings(self, allow_stale_on_error: bool = True) -> Fetched[GeoSphereWarnings]:
        return await self.fetch_ex(cache_key="warnings", allow_stale_on_error=allow_stale_on_error)

    async def _json(self, client: httpx.AsyncClient, url: str, params: Optional[dict[str, str]] = None) -> Any:
        resp = await self._get(client, url, params=params, headers={"Accept": "application/json"})
        resp.raise_for_status()
        return resp.json()

    async def _lookup(self, client: httpx.AsyncClient, point: tuple[float, float], language: str) -> Any:
        return await self._json(client, COORDS_URL, {"lon": f"{point[0]:.5f}", "lat": f"{point[1]:.5f}", "lang": language})

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[GeoSphereWarnings]:
        warnings, skipped = parse_warnstatus(await self._json(client, WARNSTATUS_URL))
        storms, storms_skipped = parse_thunderstorms(await self._json(client, THUNDERSTORMS_URL))
        lookups = MAX_LOOKUPS

        current = {w.warnid for w in warnings}
        self._words = {warnid: words for warnid, words in self._words.items() if warnid in current}
        for warning in warnings:
            if warning.warnid in self._words or warning.key is None or warning.shape is None or lookups < len(LANGUAGES):
                continue
            point = inner_point(warning.shape)
            answers: dict[str, Any] = {}
            try:
                for language in LANGUAGES:
                    lookups -= 1
                    answers[language] = await self._lookup(client, point, language)
            except (httpx.HTTPError, ValueError, BudgetExhaustedError) as exc:
                logger.info("GeoSphere: the words of %s could not be read: %s", warning.warnid, self.redact(str(exc)))
                continue  # asked again at the next refresh
            self._words[warning.warnid] = words_of(answers, warning.key, warning.wtype)

        for storm in storms:
            if storm.municipality in self._municipalities or storm.point is None or lookups < 1:
                continue
            lookups -= 1
            try:
                answer = await self._lookup(client, storm.point, "de")
            except (httpx.HTTPError, ValueError, BudgetExhaustedError) as exc:
                logger.info("GeoSphere: municipality %s could not be read: %s", storm.municipality, self.redact(str(exc)))
                continue
            found = municipality_of(answer)
            code = _int(_obj(_obj(_obj(_obj(answer).get("properties")).get("location")).get("properties")).get("gemeindenr"))
            if code is not None and str(code) != storm.municipality:
                found = Municipality(name=None, shape=None)  # the point fell in another municipality: no outline is claimed
            if len(self._municipalities) < MAX_MUNICIPALITIES:
                self._municipalities[storm.municipality] = found

        vigilances = [warning_vigilance(w, self._words.get(w.warnid)) for w in warnings]
        vigilances += [thunderstorm_vigilance(s, self._municipalities.get(s.municipality)) for s in storms]
        return Collected(
            GeoSphereWarnings(
                vigilances=tuple(vigilances),
                warnings=len(warnings),
                thunderstorms=len(storms),
                skipped=skipped + storms_skipped,
                without_words=sum(1 for w in warnings if self._words.get(w.warnid) is None),
                without_outline=sum(1 for s in storms if (m := self._municipalities.get(s.municipality)) is None or m.shape is None),
            )
        )
