"""KNMI collector: the public weather warnings of the Netherlands as ``Vigilance`` objects.

KNMI publishes them in the dataset ``KNMI-public-weather-warnings`` (version 1.0) of its data platform, under CC BY 4.0
(https://dataplatform.knmi.nl/dataset/knmi-public-weather-warnings-1-0, read on 2026-11-30). It replaces the dataset
``waarschuwingen_nederland_48h``, which has not been updated since 2026-11-02. Its technical documentation (in the same record) says:

- a file is published "whenever the status of a warning changes", plus a heartbeat at 05:30 UTC; each JSON file is a **complete
  snapshot** that replaces the one before ("Treat each successively published file as a full replacement");
- only a warning set whose ``operational_status`` is ``Actual`` is real warning information; ``publication_type`` ``test`` is a test;
- ``num_warning_sets`` and ``num_warnings`` must equal what the file holds;
- each warning part has a ``Polygon`` or ``MultiPolygon`` in WGS 84, a severity and a colour (one to one: ``Moderate`` yellow,
  ``Severe`` orange, ``Extreme`` red), Dutch and English texts on its set, and a ``status`` (``active``, ``cancelled``, ``expired``;
  a cancelled or expired one appears in one more snapshot);
- ``warning_type`` tells a warning from "potentially dangerous weather" (an early indication, up to a week ahead, which "may become a
  warning ... but it doesn't have to"): **only warnings are served here**, the indications are counted.

The files are read through the Open Data API, which needs a key (``VIGIE_KNMI_API_KEY``, sent in the ``Authorization`` header, never
in a URL, redacted in every error; without it there is no collector and MeteoAlarm answers for the Netherlands). One request lists
the newest JSON file (``maxKeys=1``, ``orderBy=filename``, newest first, from ``public_warnings``, as the fair use policy asks);
only when its name changed are two more sent: the temporary download address of the file, then the file itself (that address is
another host's: the key is not sent to it). The registered key allows 1,000 requests an hour
(https://developer.dataplatform.knmi.nl/open-data-api, read on 2026-11-30).

The fair use policy (https://developer.dataplatform.knmi.nl/fair-use, read on 2026-11-30) asks not to poll more often than a dataset
is updated, and points to the Notification Service (MQTT) to learn of new files. This one is updated at irregular times: 200 files
from 2026-10-13 to 2026-11-30, at most 20 in a day, a median of 89 minutes between two (counted from one listing on 2026-11-30). The
listing is asked every 10 minutes at most, and only while the Netherlands are asked for: at most 6 requests an hour, plus 2 per new
file. The Notification Service is not used (a session of its own, with a token of its own: not set up).

The temporary download address is signed: its query holds a security token, the signature and a parameter that names the user of
the key. It is never written anywhere: ``httpx`` logs every request with its address at the INFO level, so a filter on its logger
replaces the query of a signed address (``redact_signed``); a failed download raises an error without the address; and this
collector's ``redact`` (applied to every recorded error) removes it too.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import quote

import httpx

from app.attribution import credit_text
from app.collectors.base import BaseCollector, Collected, Fetched, parse_iso_utc
from app.geo import geojson_to_shape
from app.models.schemas import SeverityLevel
from app.models.vigilance import (
    Vigilance,
    VigilanceArea,
    VigilanceParameter,
    VigilancePhenomenon,
    VigilanceText,
)

KEY_ENV = "VIGIE_KNMI_API_KEY"
DATASET = "KNMI-public-weather-warnings"
VERSION = "1.0"
FILES_URL = f"https://api.dataplatform.knmi.nl/open-data/v1/datasets/{DATASET}/versions/{VERSION}/files"
JSON_PREFIX = "public_warnings"  # the JSON files are named public_warnings_<time>.json; the CAP files start with the WMO id
TTL_SECONDS = 600  # see the fair use policy above
# A snapshot of one fog warning over half the country was 75.6 KB (2026-11-29): the cap leaves room for many warnings, not for an
# endless answer.
MAX_SNAPSHOT_BYTES = 8_000_000

# ``color`` of a warning part -> our level (the documentation: one to one with the severity).
LEVELS: dict[str, SeverityLevel] = {
    "yellow": SeverityLevel.YELLOW,
    "orange": SeverityLevel.ORANGE,
    "red": SeverityLevel.RED,
}

# ``phenomenon`` of a warning set -> our phenomenon. The documentation lists fog, road ice, high temperature, low temperature, rain,
# snow, thunderstorm, waterspouts and wind; the values of the JSON were seen for fog only (``fog``, 2026-11-30), so the rules match the
# words of the English names, hyphens and underscores read as spaces. A value no rule covers is "other".
PHENOMENA: tuple[tuple[tuple[str, ...], VigilancePhenomenon], ...] = (
    (("fog",), VigilancePhenomenon.FOG),
    (("ice",), VigilancePhenomenon.SNOW_ICE),
    (("snow",), VigilancePhenomenon.SNOW_ICE),
    (("high", "temperature"), VigilancePhenomenon.HEAT),
    (("heat",), VigilancePhenomenon.HEAT),
    (("low", "temperature"), VigilancePhenomenon.COLD),
    (("cold",), VigilancePhenomenon.COLD),
    (("thunderstorm",), VigilancePhenomenon.THUNDERSTORM),
    (("rain",), VigilancePhenomenon.RAIN),
    (("waterspout",), VigilancePhenomenon.WIND),
    (("wind",), VigilancePhenomenon.WIND),
)

# A signed address (AWS signature version 4): its query is replaced wherever it would be written.
SIGNED_QUERY = re.compile(r"(https?://[^\s\"'<>?]+)\?[^\s\"'<>]*(?:X-Amz-|x-amz-)[^\s\"'<>]*")

ACTUAL = "actual"
ACTIVE = "active"
WARNING = "warning"


def knmi_key_from_env(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """The key of the Open Data API, read from ``VIGIE_KNMI_API_KEY`` (``None`` when it is not set: the source is then off)."""
    raw = ((env if env is not None else os.environ).get(KEY_ENV) or "").strip()
    return raw or None


def redact_signed(text: str) -> str:
    """``text`` with the query of every signed address replaced by ``REDACTED``."""
    return SIGNED_QUERY.sub(r"\1?REDACTED", text)


class SignedAddressFilter(logging.Filter):
    """Removes the query of a signed address from the records of a logger (``httpx`` logs each request with its address)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_signed(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact_signed(str(arg)) if isinstance(arg, (str, httpx.URL)) else arg for arg in record.args)
        return True


def install_log_filter() -> None:
    """Put the filter on the logger of ``httpx`` once (httpcore logs no address: hosts and ports only)."""
    logger = logging.getLogger("httpx")
    if not any(isinstance(existing, SignedAddressFilter) for existing in logger.filters):
        logger.addFilter(SignedAddressFilter())


@dataclass(frozen=True)
class KNMIWarnings:
    """The warnings in force in one snapshot, and what it held that is not served."""

    vigilances: tuple[Vigilance, ...]
    file: Optional[str] = None  # the name of the snapshot read
    generated_utc: Optional[int] = None
    outlooks: int = 0  # parts of "potentially dangerous weather": early indications, not warnings
    not_active: int = 0  # parts cancelled or expired (they appear in one more snapshot), or of a set that is not actual
    skipped: int = 0  # parts that could not be read


def derive_level(colour: Optional[str]) -> Optional[SeverityLevel]:
    return LEVELS.get(colour.strip().lower()) if colour else None


def derive_phenomenon(value: Optional[str]) -> Optional[VigilancePhenomenon]:
    if not value or not value.strip():
        return None
    words = value.lower().replace("-", " ").replace("_", " ")
    for needed, phenomenon in PHENOMENA:
        if all(word in words for word in needed):
            return phenomenon
    return VigilancePhenomenon.OTHER


def _clean(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value.strip() else None


def _obj(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _texts(warning_set: dict[str, Any], part: dict[str, Any]) -> list[VigilanceText]:
    """The Dutch and English words of KNMI, untouched: the set's texts, the part's guidance and area description."""
    texts, guidance, areas = _obj(warning_set.get("texts")), _obj(part.get("guidance")), _obj(part.get("area_description"))
    out: list[VigilanceText] = []
    for language in ("nl", "en"):
        words, advice = _obj(texts.get(language)), _obj(guidance.get(language))
        parameters = [
            VigilanceParameter(name=name, value=value)
            for name, value in (
                ("detailed_description", _clean(words.get("detailed_description"))),
                ("impact", _clean(advice.get("impact"))),
                ("area_description", _clean(areas.get(language))),
            )
            if value is not None
        ]
        text = VigilanceText(
            language=language,
            headline=_clean(words.get("headline")),
            description=_clean(words.get("description")),
            instruction=_clean(advice.get("instruction")),
            parameters=parameters,
        )
        if text.headline or text.description or text.instruction or text.parameters:
            out.append(text)
    return out


def parse_part(warning_set: dict[str, Any], part: dict[str, Any], issuer: Optional[str] = None) -> Vigilance:
    """One warning part as a warning. Raises ``ValueError`` when it has no identifier."""
    part_id = _clean(part.get("part_uuid"))
    if part_id is None:
        raise ValueError("a warning part without part_uuid")
    phenomenon = _clean(warning_set.get("phenomenon"))
    colour = _clean(part.get("color"))
    shape = geojson_to_shape(part.get("area"))
    areas = _obj(part.get("area_description"))
    parameters = [
        VigilanceParameter(name=name, value=str(part[key]))
        for name, key in (("severity", "severity"), ("certainty", "certainty"), ("probability_percentage_range", "probability_percentage_range"))
        if _clean(part.get(key))
    ]
    texts = _texts(warning_set, part)
    if texts:
        texts[0] = texts[0].model_copy(update={"parameters": [*texts[0].parameters, *parameters]})
    vigilance = Vigilance(
        id=f"knmi:{part_id}",
        source="knmi",
        country="NL",
        attribution=credit_text("knmi_warnings"),
        identifier=part_id,
        sent_utc=parse_iso_utc(part.get("version_dt")) or parse_iso_utc(warning_set.get("version_dt")),
        onset_utc=parse_iso_utc(part.get("onset")),
        expires_utc=parse_iso_utc(part.get("expires")),
        level=derive_level(colour),
        level_original=colour,
        phenomenon=derive_phenomenon(phenomenon),
        phenomenon_original=phenomenon,
        event=phenomenon,
        issuer=issuer,
        texts=texts,
        area=VigilanceArea(description=_clean(areas.get("en")) or _clean(areas.get("nl")), has_polygon=shape is not None),
        derived=[name for name, value in (("level", derive_level(colour)), ("phenomenon", derive_phenomenon(phenomenon))) if value is not None],
    )
    return vigilance.with_shape(shape)


def parse_snapshot(payload: Any, file: Optional[str] = None) -> KNMIWarnings:
    """One JSON snapshot. Raises ``ValueError`` when it is not KNMI's shape or its counters do not match what it holds (the
    documentation asks to check both): the collector then keeps its last good snapshot."""
    if not isinstance(payload, dict) or not isinstance(payload.get("metadata"), dict):
        raise ValueError("KNMI snapshot without metadata")
    sets = payload.get("warnings")
    if not isinstance(sets, list):
        raise ValueError("KNMI snapshot without a warnings list")
    parts_held = sum(len(s.get("parts") or []) for s in sets if isinstance(s, dict))
    if payload.get("num_warning_sets") != len(sets) or payload.get("num_warnings") != parts_held:
        raise ValueError(
            f"KNMI snapshot counters do not match: {payload.get('num_warning_sets')} sets and {payload.get('num_warnings')} parts "
            f"declared, {len(sets)} and {parts_held} held"
        )
    metadata = payload["metadata"]
    generated = parse_iso_utc(metadata.get("generated_at"))
    issuer = _clean(_obj(metadata.get("producer")).get("name"))
    if str(metadata.get("publication_type") or "").lower() == "test":
        return KNMIWarnings((), file, generated, not_active=parts_held)
    vigilances: list[Vigilance] = []
    outlooks = not_active = skipped = 0
    for warning_set in sets:
        if not isinstance(warning_set, dict):
            continue
        parts = [p for p in warning_set.get("parts") or [] if isinstance(p, dict)]
        if str(warning_set.get("operational_status") or "").lower() != ACTUAL or str(warning_set.get("status") or "").lower() != ACTIVE:
            not_active += len(parts)
            continue
        if str(warning_set.get("warning_type") or "").lower() != WARNING:
            outlooks += len(parts)
            continue
        for part in parts:
            if str(part.get("status") or "").lower() != ACTIVE:
                not_active += 1
                continue
            try:
                vigilances.append(parse_part(warning_set, part, issuer))
            except (ValueError, TypeError, KeyError, AttributeError):
                skipped += 1
    return KNMIWarnings(tuple(vigilances), file, generated, outlooks, not_active, skipped)


class KNMICollector(BaseCollector[KNMIWarnings]):
    """The warnings of the Netherlands: one listing request per refresh, the newest snapshot downloaded only when it is new."""

    def __init__(self, api_key: str, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="knmi_warnings",
            name="KNMI public weather warnings",
            domain="warnings",
            ttl_seconds=TTL_SECONDS,
            http_client=http_client,
        )
        self._key = api_key
        self.secrets = (api_key,)
        self._last: Optional[KNMIWarnings] = None  # the last snapshot read: not downloaded again while it is the newest
        install_log_filter()

    def redact(self, text: str) -> str:
        return redact_signed(super().redact(text))

    async def fetch_warnings(self, allow_stale_on_error: bool = True) -> Fetched[KNMIWarnings]:
        return await self.fetch_ex(cache_key="warnings", allow_stale_on_error=allow_stale_on_error)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[KNMIWarnings]:
        auth = {"Authorization": self._key}
        listing = await self._get(
            client,
            FILES_URL,
            params={"maxKeys": "1", "sorting": "desc", "orderBy": "filename", "begin": JSON_PREFIX},
            headers=auth,
        )
        listing.raise_for_status()
        files = _obj(listing.json()).get("files")
        if not isinstance(files, list) or not files or not isinstance(files[0], dict):
            raise ValueError("KNMI listing without a file")
        name = str(files[0].get("filename") or "")
        if not name.startswith(JSON_PREFIX) or not name.endswith(".json"):
            raise ValueError(f"KNMI listing: the newest file is not a JSON snapshot ({name[:80]!r})")
        if self._last is not None and self._last.file == name:
            return Collected(self._last)
        address = await self._get(client, f"{FILES_URL}/{quote(name)}/url", headers=auth)
        address.raise_for_status()
        url = _obj(address.json()).get("temporaryDownloadUrl")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError("KNMI gave no download address")
        # Another host's address (signed, it expires): the key is not sent to it, the answer is capped, and an error does not carry it.
        try:
            snapshot = await self._get_capped(client, url, max_bytes=MAX_SNAPSHOT_BYTES)
        except httpx.HTTPError as failed:
            raise ValueError(f"KNMI download of {name} failed: {type(failed).__name__}") from None
        if snapshot.status_code >= 400:
            raise ValueError(f"KNMI download of {name} answered HTTP {snapshot.status_code}")
        warnings = parse_snapshot(snapshot.json(), name)
        self._last = warnings
        return Collected(warnings)
