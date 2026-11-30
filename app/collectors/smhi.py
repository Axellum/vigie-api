"""SMHI collector: the impact-based weather warnings and messages of Sweden as ``Vigilance`` objects.

SMHI publishes them as open data, one JSON document of every warning in force
(https://opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json, 87 KB, 15 KB with gzip on 2026-11-30): a warning per
event, an area per level and place, each area with a polygon in WGS 84 (``EPSG:4326``), the Swedish and English texts, the level, the
event and the times. The lists of events (16), levels (4) and text titles are the issuer's own (``metadata/events.json``,
``metadata/warninglevels.json``, ``metadata/descriptionTitles.json``, read on 2026-11-30).

The terms (https://www.smhi.se/data/oppna-data/information-om-oppna-data/villkor-for-anvandning, read on 2026-11-30) give the
impact-based warnings and messages licence terms of their own: free to use, "även för kommersiella ändamål" (also for commercial
purposes), and "Informationen får inte ändras och källan till informationen skall alltid anges" (the information must not be changed,
and its source must always be given). So the words, the times and the areas are passed as SMHI wrote them; the level and the phenomenon
beside them are ours (``derived``). The same page asks to use the documented APIs only, not to download the same data again, and to
cache as the server's headers say: the document is asked every 5 minutes at most, conditionally (it sends an ``ETag`` and a
``Last-Modified``), and only while Sweden is asked for. The CAP version of the same warnings (an RSS of 41 MB on 2026-11-30, every
document since the start) is not read.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app.attribution import credit_text
from app.collectors.base import BaseCollector, CacheEntry, Collected, Fetched, parse_iso_utc
from app.geo import geojson_to_shape
from app.models.schemas import SeverityLevel
from app.models.vigilance import (
    Vigilance,
    VigilanceArea,
    VigilanceParameter,
    VigilancePhenomenon,
    VigilanceText,
)

WARNINGS_URL = "https://opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json"
TTL_SECONDS = 300
LANGUAGES = ("sv", "en")

# ``warningLevel.code`` -> our level. ``MESSAGE`` ("Meddelande") is a message below the yellow warnings: served, with no level.
LEVELS: dict[str, SeverityLevel] = {
    "YELLOW": SeverityLevel.YELLOW,
    "ORANGE": SeverityLevel.ORANGE,
    "RED": SeverityLevel.RED,
}

# ``event.code`` -> our phenomenon: the 16 events of SMHI's list (``metadata/events.json``, 2026-11-30). The grouping is ours: the wind
# at sea and in the mountains are wind; the ice accretion at sea and the sea levels are coastal; a high flow is a flood; the risk of
# water shortage has no group of its own (other). A code not in the list is "other".
PHENOMENA: dict[str, VigilancePhenomenon] = {
    "THUNDER": VigilancePhenomenon.THUNDERSTORM,
    "WIND": VigilancePhenomenon.WIND,
    "WIND_MOUNTAINS": VigilancePhenomenon.WIND,
    "WIND_SEA": VigilancePhenomenon.WIND,
    "STRONG_COOLING": VigilancePhenomenon.COLD,
    "SNOW": VigilancePhenomenon.SNOW_ICE,
    "BLACK_ICE": VigilancePhenomenon.SNOW_ICE,
    "RAIN": VigilancePhenomenon.RAIN,
    "HIGH_TEMPERATURES": VigilancePhenomenon.HEAT,
    "ICE_ACCRETION": VigilancePhenomenon.COASTAL,
    "LOW_SEA_LEVEL": VigilancePhenomenon.COASTAL,
    "HIGH_SEALEVEL": VigilancePhenomenon.COASTAL,
    "WATER_SHORTAGE": VigilancePhenomenon.OTHER,
    "HIGH_FLOW": VigilancePhenomenon.FLOOD,
    "FLOODING": VigilancePhenomenon.FLOOD,
    "FIRE": VigilancePhenomenon.FIRE,
}

# The titles of SMHI's texts (``metadata/descriptionTitles.json``): the description of the incident is the description, "What should I
# think about?" the instruction; every other text is kept as a parameter named by its title.
DESCRIPTION_TITLE = "INCIDENT"
INSTRUCTION_TITLE = "AFFECT"


@dataclass(frozen=True)
class SMHIWarnings:
    """The warnings and messages in the document, and the areas that could not be read."""

    vigilances: tuple[Vigilance, ...]
    warnings: int = 0  # warnings (events) in the document
    skipped: int = 0  # areas that could not be read


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _clean(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value.strip() else None


def derive_level(code: Optional[str]) -> Optional[SeverityLevel]:
    return LEVELS.get(code.strip().upper()) if code else None


def derive_phenomenon(code: Optional[str]) -> Optional[VigilancePhenomenon]:
    if not code or not code.strip():
        return None
    return PHENOMENA.get(code.strip().upper(), VigilancePhenomenon.OTHER)


def _texts(warning: dict[str, Any], area: dict[str, Any]) -> list[VigilanceText]:
    """SMHI's Swedish and English words, untouched: the event description as the headline, the texts of the area, then the warning's."""
    descriptions = [d for d in [*(area.get("descriptions") or []), *(warning.get("descriptions") or [])] if isinstance(d, dict)]
    headline_words, event_words = _obj(area.get("eventDescription")), _obj(warning.get("event"))
    out: list[VigilanceText] = []
    for language in LANGUAGES:
        description = instruction = None
        parameters: list[VigilanceParameter] = []
        for item in descriptions:
            title, text = _obj(item.get("title")), _clean(_obj(item.get("text")).get(language))
            if text is None:
                continue
            code = _clean(title.get("code"))
            if code == DESCRIPTION_TITLE and description is None:
                description = text
            elif code == INSTRUCTION_TITLE and instruction is None:
                instruction = text
            else:
                parameters.append(VigilanceParameter(name=_clean(title.get(language)) or code or "text", value=text))
        text = VigilanceText(
            language=language,
            headline=_clean(headline_words.get(language)) or _clean(event_words.get(language)),
            description=description,
            instruction=instruction,
            parameters=parameters,
        )
        if text.headline or text.description or text.instruction or text.parameters:
            out.append(text)
    return out


def parse_area(warning: dict[str, Any], area: dict[str, Any]) -> Vigilance:
    """One area of one warning. Raises ``ValueError`` when it has no identifier."""
    area_id = area.get("id")
    if not isinstance(area_id, int) and not _clean(area_id):
        raise ValueError("an SMHI warning area without id")
    event = _obj(warning.get("event"))
    event_code = _clean(event.get("code"))
    level_code = _clean(_obj(area.get("warningLevel")).get("code"))
    level, phenomenon = derive_level(level_code), derive_phenomenon(event_code)
    feature = _obj(area.get("area"))
    shape = geojson_to_shape(feature.get("geometry") if feature.get("type") == "Feature" else feature)
    names = _obj(area.get("areaName"))
    vigilance = Vigilance(
        id=f"smhi:{warning.get('id')}:{area_id}",
        source="smhi",
        country="SE",
        attribution=credit_text("smhi_warnings"),
        identifier=f"{warning.get('id')}:{area_id}",
        sent_utc=parse_iso_utc(area.get("published")) or parse_iso_utc(area.get("created")),
        onset_utc=parse_iso_utc(area.get("approximateStart")),
        expires_utc=parse_iso_utc(area.get("approximateEnd")),
        level=level,
        level_original=level_code,
        phenomenon=phenomenon,
        phenomenon_original=event_code,
        event=_clean(event.get("en")) or _clean(event.get("sv")),
        issuer="SMHI",
        texts=_texts(warning, area),
        area=VigilanceArea(description=_clean(names.get("en")) or _clean(names.get("sv")), has_polygon=shape is not None),
        derived=[name for name, value in (("level", level), ("phenomenon", phenomenon)) if value is not None],
    )
    return vigilance.with_shape(shape)


def parse_warnings(payload: Any) -> SMHIWarnings:
    """The whole document. Raises ``ValueError`` when it is not a list of warnings (the collector keeps its last good one)."""
    if not isinstance(payload, list):
        raise ValueError("SMHI warnings: the document is not a list")
    vigilances: list[Vigilance] = []
    skipped = 0
    warnings = [w for w in payload if isinstance(w, dict)]
    for warning in warnings:
        for area in warning.get("warningAreas") or []:
            if not isinstance(area, dict):
                skipped += 1
                continue
            try:
                vigilances.append(parse_area(warning, area))
            except (ValueError, TypeError, KeyError, AttributeError):
                skipped += 1
    return SMHIWarnings(tuple(vigilances), len(warnings), skipped)


class SMHICollector(BaseCollector[SMHIWarnings]):
    """The warnings of Sweden: one conditional request every 5 minutes at most."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="smhi_warnings",
            name="SMHI impact-based weather warnings",
            domain="warnings",
            ttl_seconds=TTL_SECONDS,
            http_client=http_client,
        )

    async def fetch_warnings(self, allow_stale_on_error: bool = True) -> Fetched[SMHIWarnings]:
        return await self.fetch_ex(cache_key="warnings", allow_stale_on_error=allow_stale_on_error)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[SMHIWarnings]:
        previous: Optional[CacheEntry[SMHIWarnings]] = kwargs.get("previous")
        headers = {"Accept": "application/json"}
        if previous is not None and previous.validators:
            if previous.validators.get("ETag"):
                headers["If-None-Match"] = previous.validators["ETag"]
            if previous.validators.get("Last-Modified"):
                headers["If-Modified-Since"] = previous.validators["Last-Modified"]
        resp = await self._get(client, WARNINGS_URL, headers=headers)
        if resp.status_code == 304:
            if previous is None:
                raise ValueError("SMHI answered 304 Not Modified to a request that was not conditional")
            return Collected(previous.value, validators=previous.validators)
        resp.raise_for_status()
        warnings = parse_warnings(resp.json())
        validators = {name: resp.headers[name] for name in ("ETag", "Last-Modified") if resp.headers.get(name)}
        return Collected(warnings, validators=validators or None)
