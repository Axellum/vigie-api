"""The official warnings of the national services for a point or a country, and the changes to push.

``VigilanceService`` joins the sources (MeteoAlarm feeds per country, the national services that have their own
collector, the NWS answer the hazards already use), finds the country of a point **offline** (``geoindex``), keeps the
warnings that cover the point, and adds the words of the issuer (the CAP documents) to the ones it returns. It asks the
providers as little as it can:

- A feed is asked only for the countries that are needed: the one(s) of the point or the country asked, and, for the
  scheduler, those of the watched zones, of the points a client follows, and of the countries asked for recently (at most
  ``RECENT_COUNTRIES_MAX`` of them, forgotten after ``RECENT_COUNTRIES_TTL_S``).
- **One source per country, the national one first.** Germany (DWD), Canada (ECCC) and New Zealand (MetService) have a
  collector of the national service: for such a country the national source is asked and MeteoAlarm's copies of the
  same warnings are not (so nothing is returned twice, and a request is saved). MeteoAlarm is asked for Germany only
  when the DWD gave no answer at all. Countries with no national collector keep MeteoAlarm. France has MeteoAlarm and
  Vigicrues (river floods, a different thing at a finer scale): see ``_without_covered_flooding``.
- **The other countries are served by the services of the WMO registry** (``swic``), each service its own source and its own
  ``coverage`` line, and only for a country that has none of the above: a registry service never answers for a country that has a
  collector (ADR 0003, 0005). Spain is the one exception, decided on evidence: AEMET's own feed has polygons where MeteoAlarm's
  Spanish feed has none, so it answers for Spain and MeteoAlarm stands in. Which services an instance reads depends on
  ``VIGIE_WMO_SOURCES`` (``swic_terms``).
- A CAP document is asked only for a warning that an answer returns, once (it never changes), and at most
  ``CAP_DOCUMENTS_PER_REQUEST`` new ones per request: the others come with the next request.
- The NWS answer is the hazards' own: no request of its own.
- The tsunami messages of the U.S. warning centres are the hazards' own too (no request of its own). They name coasts by UGC zone
  codes (United States, British Columbia) or by country (the international threat messages): listed by ``country=US`` or ``CA``,
  or by ``source=tsunami`` for all of them, never matched to a point. The NWS alert that relays the same message is listed once.

An answer says what it could not do (``coverage``): a country whose warnings name their areas with codes that
have no shape here is not "without warnings", it is "not matched to a point".
"""

from __future__ import annotations

import asyncio
import hashlib
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Optional

from app import clock, freshness
from app.attribution import METEOALARM_DISCLAIMER, credit_text, merge_credits
from app.collectors.base import CollectorUnavailableError
from app.collectors.disasters import NOAANWSCollector
from app.collectors.dwd import DWDCollector
from app.collectors.eccc import ECCCCollector
from app.collectors.geosphere import GeoSphereCollector
from app.collectors.knmi import KNMICollector
from app.collectors.meteoalarm import (
    COUNTRY_FEEDS,
    CapDocument,
    MeteoAlarmCapCollector,
    MeteoAlarmCollector,
    MeteoAlarmFeed,
    with_cap,
)
from app.collectors.meteofrance import MeteoFranceVigilanceCollector
from app.collectors.meteofrance_overseas_vigilance import COUNTRY_FEEDS as OVERSEAS_FEEDS
from app.collectors.meteofrance_overseas_vigilance import MeteoFranceOverseasVigilanceCollector
from app.collectors.metservice import MetServiceCollector
from app.collectors.smhi import SMHICollector
from app.collectors.swic import SwicCollector, notes_of
from app.collectors.swic_registry import SwicRegistryCollector, SwicSource, bundled_registry
from app.collectors.swic_terms import COUNTRY_OVERRIDES, credit_of, is_eligible, is_overridden, status_of, with_own_feed
from app.collectors.tsunami import TsunamiCollector, vtec_event_key
from app.collectors.vigicrues import VigicruesCollector
from app.geo import shape_to_geojson
from app.models.schemas import SEVERITY_RANK, SeverityLevel
from app.models.vigilance import (
    UncoveredCountry,
    Vigilance,
    VigilanceChange,
    VigilanceCountry,
    VigilanceCoverage,
    VigilanceGeoJSONCollection,
    VigilanceGeoJSONFeature,
    VigilancePhenomenon,
    VigilanceQuery,
    VigilancesResponse,
    VigilanceStatus,
    VigilanceText,
)
from app.services.geoindex import (
    DEFAULT_RIVER_RADIUS_KM,
    CountryIndex,
    GeometryIndex,
    PointLocator,
    geometry_of,
    localization_of,
)
from app.services.uncovered import reason_for, uncovered_country
from app.services.vigilance_archive import VigilanceArchive

RECENT_COUNTRIES_MAX = 8
RECENT_COUNTRIES_TTL_S = 3600
CAP_DOCUMENTS_PER_REQUEST = 40
CAP_CONCURRENCY = 4
FOLLOW_DECIMALS = 4  # a followed position is rounded to about 11 m

NWS_COUNTRY = "US"
FRANCE = "FR"
# The countries that have a national collector: the source is preferred to MeteoAlarm for them (Canada and New Zealand
# are not in MeteoAlarm at all; the Netherlands' KNMI is asked only when the instance has a key of its data platform).
NATIONAL_SOURCES: dict[str, str] = {"DE": "dwd", "CA": "eccc", "NZ": "metservice", "NL": "knmi", "SE": "smhi", "AT": "geosphere"}
SUPPORTED_COUNTRIES = sorted({*COUNTRY_FEEDS, NWS_COUNTRY, *NATIONAL_SOURCES})
# The sources whose warnings carry their words inline (no CAP document to fetch afterwards).
INLINE_TEXT_SOURCES = ("dwd", "eccc", "meteofrance", "metservice", "knmi", "smhi", "geosphere", "swic")
REGISTRY_RECHECK_S = 3600  # how often the registry cache is looked at (the registry itself is asked once a day)
REGISTRY_RETRY_S = 3600  # after a registry that did not answer (the snapshot bundled with the code is used meanwhile)
# Source -> key of its credit in ``app/attribution.py``, in the order the credits are printed.
CREDIT_KEYS: dict[str, str] = {
    "meteoalarm": "meteoalarm",
    "meteofrance": "meteofrance_vigilance",
    "dwd": "dwd_warnings",
    "eccc": "eccc_alerts",
    "metservice": "metservice_alerts",
    "knmi": "knmi_warnings",
    "smhi": "smhi_warnings",
    "geosphere": "geosphere_warnings",
    "vigicrues": "vigicrues",
    "noaa_nws": "noaa_nws",
    "tsunami": "noaa_tsunami",
    "swic": "wmo_swic",
}
# Whether the licence of a source whose collector is wired here was read and allows relaying its warnings (SOURCES.md). MetService is
# not: its feed says CC BY 4.0, the website terms it points to allow personal use only, and which one governs is not verified.
LICENCE_VERIFIED: dict[str, bool] = {
    "meteoalarm": True,
    "meteofrance": True,
    "noaa_nws": True,
    "tsunami": True,
    "dwd": True,
    "eccc": True,
    "vigicrues": True,
    "metservice": False,
    "knmi": True,
    "smhi": True,
    "geosphere": True,
}
# How old an answer may be before "nothing in force" stops meaning it (ADR 0140): the bound every client of the API follows (the
# integration, the site, the app, the surf verdicts). Past it MeteoAlarm is asked beside a national source that no longer answers.
UNSURE_AFTER_S = 3 * 3600
# The longest an answer is served stale: past a day the warnings it holds have been renewed or lifted by their issuer, and the source
# is ``unavailable`` with the age of its last answer. (A copy read back after a restart has its own, shorter bound: ADR 0099.)
STALE_MAX_AGE_S = 24 * 3600
# A list that its source stopped renewing is as old as its own date, however recently it was read. The usual rhythm, read on real
# answers: Météo-France's map at least at 6:00 and 16:00, the overseas maps once or twice a day, Vigicrues at 10:00 and 16:00, the
# feeds of MeteoAlarm every half hour even when they are empty, the status of the DWD every ten minutes.
CONTENT_MAX_AGE_S: dict[str, int] = {"meteofrance": 24 * 3600, "vigicrues": 36 * 3600, "meteoalarm": 6 * 3600, "dwd": 6 * 3600}
OVERSEAS_CONTENT_MAX_AGE_S = 48 * 3600
TSUNAMI_SOURCE = "tsunami"
TSUNAMI_COUNTRIES = ("US", "CA")  # the countries the UGC zone codes of the domestic tsunami messages belong to
FLOODING_WORD = "flooding"  # MeteoAlarm awareness type 12 (CAP profile v2.0): Météo-France's "inondation" (river floods)

COUNTRIES_POINTER = "The countries this instance reads: GET /v1/vigilances/countries."
# A position in no country: at sea, further from a coast than ``COAST_MARGIN_DEG`` (about 25 km).
NO_COUNTRY_NOTE = (
    "No country was found for this point (it lies at sea, further than about 25 km from a coast), so no national warning source is "
    f"read for it. {COUNTRIES_POINTER}"
)
ECCC_NOTE = (
    "Read from MSC GeoMet (the Datamart CAP files cannot be polled, see docs/data-sources.md): the CAP instruction and "
    "sender are not in that form, so `instruction` and `issuer` are empty."
)
NWS_NOTE = (
    "Only the Severe and Extreme alerts are read (the request the hazards already use). An alert that names "
    "zones (UGC codes) instead of a polygon is not matched to a point; ask by country to list it."
)
TSUNAMI_NOTE = (
    "Read from tsunami.gov, the U.S. Tsunami Warning Centers: a warning, watch or advisory (domestic messages, areas named with UGC "
    "zone codes) or a threat message (international, areas named with countries). None has a shape on this instance, so none is "
    "matched to a point: list them with `country=US`, `country=CA` or `source=tsunami`. An information statement is not an alert "
    "and is not listed."
)


@dataclass(frozen=True)
class FollowedPoint:
    """A position the scheduler watches for changes: a watched zone (everyone is told) or a point a client follows."""

    key: str
    lat: float
    lon: float
    label: dict[str, Any]
    audience: str = "all"  # "all" (broadcast) or "followers" (the clients that follow this point)


@dataclass
class SourceData:
    """What one source gave for one country, and what the API knows of it."""

    source: str
    country: Optional[str]
    vigilances: list[Vigilance]
    coverage: VigilanceCoverage
    note: Optional[str] = None  # what is worth saying about this source for this country, in every answer
    fallback: bool = False  # asked only because the national service did not answer: in the answer, not in the push tracking
    source_id: Optional[str] = None  # for a service of the WMO registry (``swic``): its id there
    credit: Optional[str] = None  # the credit of this very source, when it is not the one of its kind (a registry service has its own)
    seen: Optional[list[Vigilance]] = None  # everything the source listed, in force or not (the archive keeps it all)
    restored: bool = False  # the answer is the copy kept before a restart, read back because the source failed (ADR 0099)
    partial: bool = False  # a part of the list served could not be read: it ends no warning (ADR 0140)
    read_now: bool = False  # a partial list that the source gave now, not an old one served again: the archive keeps what it lists
    age_s: Optional[int] = None  # the age of the answer, which the coverage of a partial one does not give
    unread_codes: tuple[str, ...] = ()  # the NUTS3 codes of the areas the answer does not tell, when they are known

    @property
    def key(self) -> str:
        """What tells one source from another when one fails and another answers: the registry service, else the source."""
        return source_key(self.source, self.source_id)


def source_key(source: str, source_id: Optional[str] = None) -> str:
    """``swic:mx-smn-es`` for a service of the registry (each fails on its own), the name of the source for any other."""
    return f"{source}:{source_id}" if source_id else source


def vigilance_source_key(vigilance: Vigilance) -> str:
    """The key of the source of a warning (a registry warning carries its service in its id: ``swic:<service>:<identifier>:...``)."""
    if vigilance.source == "swic":
        parts = vigilance.id.split(":", 2)
        return source_key("swic", parts[1] if len(parts) > 2 else None)
    return vigilance.source


def level_rank(level: Optional[SeverityLevel]) -> int:
    """Rank of a level; -1 for an unknown one (it is below every known level)."""
    return -1 if level is None else SEVERITY_RANK[level]


def is_active(vigilance: Vigilance, now_utc: float) -> bool:
    """A warning that is not cancelled and whose end (the later of ``ends`` and ``expires``) is not past."""
    if vigilance.status == VigilanceStatus.CANCEL:
        return False
    end = max((t for t in (vigilance.ends_utc, vigilance.expires_utc) if t is not None), default=None)
    return end is None or end >= now_utc


def track_key(vigilance: Vigilance) -> str:
    """What identifies "the same warning" from one update to the next: source, phenomenon and area.

    An update of a MeteoAlarm warning is a new document with a new identifier, so the identifier cannot follow a
    warning in time; its source, its phenomenon and its area can.
    """
    codes = ",".join(sorted(f"{code.scheme}:{code.value}" for code in vigilance.area.geocodes))
    if not codes:
        basis = vigilance.shape.wkb_hex[:4096] if vigilance.shape is not None else (vigilance.area.description or vigilance.id)
        codes = "area:" + hashlib.sha1(basis.encode()).hexdigest()[:12]
    what = vigilance.phenomenon.value if vigilance.phenomenon else (vigilance.phenomenon_original or "?")
    return f"{vigilance.source}|{vigilance.country}|{what}|{codes}"


def parse_languages(value: Optional[str]) -> Optional[tuple[str, ...]]:
    """``fr,en`` -> ``("fr", "en")``: the language tags to keep (a prefix of the tag of each text); ``None`` keeps all."""
    if not value:
        return None
    tags = tuple(tag.strip().lower() for tag in value.split(",") if tag.strip())
    return tags or None


def keep_the_strongest(vigilances: list[Vigilance]) -> dict[str, Vigilance]:
    """One warning per ``track_key``: the highest level (then the earliest onset) when several overlap."""
    kept: dict[str, Vigilance] = {}
    for vigilance in vigilances:
        key = track_key(vigilance)
        current = kept.get(key)
        if current is None or (level_rank(vigilance.level), -(vigilance.onset_utc or 0)) > (
            level_rank(current.level),
            -(current.onset_utc or 0),
        ):
            kept[key] = vigilance
    return kept


def _age_of(data: SourceData) -> Optional[int]:
    """The age of the answer, partial or not."""
    return data.age_s if data.partial else data.coverage.fetched_age_s


def _more_recent(fallback: SourceData, copy: SourceData) -> bool:
    """Whether the answer of ``fallback`` is more recent than ``copy``, an old answer or a copy read back after a restart: a fresh
    answer always is, a stale one when it is younger."""
    if fallback.coverage.status == "ok" or fallback.read_now:
        return True
    age_s, copy_age_s = _age_of(fallback), _age_of(copy)
    return fallback.coverage.status == "stale" and age_s is not None and copy_age_s is not None and age_s < copy_age_s


def _too_old_to_tell(data: SourceData) -> bool:
    """Whether the source gave nothing, or an answer whose silence no longer means that nothing is in force."""
    age_s = _age_of(data)
    return data.coverage.status == "unavailable" or (age_s is not None and age_s > UNSURE_AFTER_S)


def _same_warning(vigilance: Vigilance) -> set[tuple[str, Optional[VigilancePhenomenon]]]:
    """What a warning of Météo-France and its copy by MeteoAlarm share: the areas and the phenomenon. "Rain-flood", a flood for the API,
    is Météo-France's "pluie-inondation", a rain warning."""
    rain = (vigilance.phenomenon_original or "").lower() == "rain-flood"
    phenomenon = VigilancePhenomenon.RAIN if rain else vigilance.phenomenon
    return {(code.value, phenomenon) for code in vigilance.area.geocodes}


def _hours(seconds: float) -> str:
    return f"{seconds / 3600:.0f} h"


def checked(data: SourceData, content_max_age_s: Optional[int] = None, unread: int = 0) -> SourceData:
    """``data`` with a ``coverage`` that never lets an old or incomplete answer pass for "nothing in force" (ADR 0140).

    - A list older than ``content_max_age_s`` by its own date is ``stale``, of that age.
    - Past ``STALE_MAX_AGE_S`` nothing of it is served: ``unavailable``, with the age of the last answer.
    - An answer with ``unread`` parts that could not be read serves the others, ``stale`` with no age: no client takes that for
      "nothing in force", and each still shows the warnings.
    """
    coverage = data.coverage
    if coverage.status == "unavailable":
        return data
    notes = [data.note] if data.note else []
    if content_max_age_s is not None and coverage.feed_updated_utc is not None:
        content_age_s = int(clock.wall()) - coverage.feed_updated_utc
        if content_age_s > content_max_age_s:
            coverage.status = "stale"
            coverage.fetched_age_s = max(content_age_s, coverage.fetched_age_s or 0)
            notes.append(f"The source answers, but its list has not been renewed for {_hours(content_age_s)}.")
    if coverage.status == "stale" and coverage.fetched_age_s is not None and coverage.fetched_age_s > STALE_MAX_AGE_S:
        notes.append(f"Its last list is {_hours(coverage.fetched_age_s)} old: too old to be served.")
        gone = coverage.model_copy(update={"status": "unavailable", "note": " ".join(notes)})
        return SourceData(data.source, data.country, [], gone, source_id=data.source_id, credit=data.credit)
    if unread:
        data.partial = True
        data.read_now = coverage.status == "ok"
        data.age_s = coverage.fetched_age_s
        coverage.status = "stale"
        coverage.fetched_age_s, coverage.copy_age_s = None, data.age_s
        notes.append(f"{unread} parts of the answer could not be read: a warning may be missing.")
    data.note = " ".join(notes) or None
    return data


class VigilanceService:
    """The warnings for a point or a country, and the changes to push."""

    def __init__(
        self,
        meteoalarm: MeteoAlarmCollector,
        meteoalarm_cap: MeteoAlarmCapCollector,
        noaa_nws: NOAANWSCollector,
        countries: CountryIndex,
        geometries: GeometryIndex,
        watched_zones: Callable[[], list[dict[str, Any]]],
        *,
        dwd: Optional[DWDCollector] = None,
        eccc: Optional[ECCCCollector] = None,
        metservice: Optional[MetServiceCollector] = None,
        knmi: Optional[KNMICollector] = None,
        smhi: Optional[SMHICollector] = None,
        geosphere: Optional[GeoSphereCollector] = None,
        meteofrance: Optional[MeteoFranceVigilanceCollector] = None,
        meteofrance_overseas: Optional[MeteoFranceOverseasVigilanceCollector] = None,
        vigicrues: Optional[VigicruesCollector] = None,
        tsunami: Optional[TsunamiCollector] = None,
        swic: Optional[SwicCollector] = None,
        swic_registry: Optional[SwicRegistryCollector] = None,
        swic_mode: str = "verified",
        archive: Optional[VigilanceArchive] = None,
    ) -> None:
        self.meteoalarm = meteoalarm
        self.archive = archive
        self.meteoalarm_cap = meteoalarm_cap
        self.noaa_nws = noaa_nws
        self.dwd = dwd
        self.eccc = eccc
        self.metservice = metservice
        self.knmi = knmi
        self.smhi = smhi
        self.geosphere = geosphere
        self.meteofrance = meteofrance
        self.meteofrance_overseas = meteofrance_overseas
        self.vigicrues = vigicrues
        self.tsunami = tsunami
        self.swic = swic
        self.swic_registry = swic_registry
        self.swic_mode = swic_mode if swic is not None else "off"
        self._registry: Optional[tuple[SwicSource, ...]] = None  # the live registry, once read; else the bundled snapshot
        self._registry_checked_at: Optional[float] = None
        self._registry_failed = False
        self._swic_cache: Optional[tuple[object, dict[str, list[SwicSource]], dict[str, list[SwicSource]]]] = None
        self.countries = countries
        self.geometries = geometries
        self._watched_zones = watched_zones
        self._recent: OrderedDict[str, float] = OrderedDict()
        self._tracked: dict[str, dict[str, Vigilance]] = {}
        self._known: dict[str, set[str]] = {}  # per followed point, the sources that have answered at least once

    # ------------------------------------------------------------------ the countries that are needed

    def remember(self, country: str) -> None:
        """Note that a country was asked for: the scheduler keeps its feed fresh for a while."""
        self._recent.pop(country, None)
        self._recent[country] = clock.monotonic()
        while len(self._recent) > RECENT_COUNTRIES_MAX:
            self._recent.popitem(last=False)

    def recent_countries(self) -> list[str]:
        """The countries asked for within the last ``RECENT_COUNTRIES_TTL_S`` seconds."""
        now = clock.monotonic()
        for country in [c for c, asked in self._recent.items() if now - asked > RECENT_COUNTRIES_TTL_S]:
            del self._recent[country]
        return list(self._recent)

    def _national(self, country: str) -> Optional[str]:
        """The national source asked for a country (``dwd``...), or ``None`` when MeteoAlarm is the source (or none is wired)."""
        source = NATIONAL_SOURCES.get(country)
        return source if source is not None and getattr(self, source) is not None else None

    # ------------------------------------------------------------------ the services of the WMO registry

    def _registry_now(self) -> tuple[SwicSource, ...]:
        """The registry as known now: the one read from the WMO, else the snapshot bundled with the code."""
        if self._registry is not None:
            return self._registry
        return bundled_registry()

    async def ensure_registry(self) -> None:
        """Look at the registry cache now and then (it is asked once a day, and not again for ten minutes after a miss)."""
        if self.swic is None or self.swic_registry is None:
            return
        now = clock.monotonic()
        wait = REGISTRY_RETRY_S if self._registry_failed else REGISTRY_RECHECK_S
        if self._registry_checked_at is not None and now - self._registry_checked_at < wait:
            return
        self._registry_checked_at = now
        try:
            self._registry = (await self.swic_registry.fetch_registry()).value
            self._registry_failed = False
        except (CollectorUnavailableError, ValueError):
            self._registry_failed = True  # the bundled snapshot (or the last registry) stays

    def _overseas(self, country: str) -> bool:
        """A French overseas territory read from Météo-France's overseas feeds (``DPVigilance``, ADR 0036)."""
        return self.meteofrance_overseas is not None and country in OVERSEAS_FEEDS

    def _covered(self, country: str) -> bool:
        """A country that has a collector of its own (MeteoAlarm's 39, the United States, Germany, Canada, New Zealand, the French
        overseas territories when their feeds are read)."""
        return country in COUNTRY_FEEDS or country == NWS_COUNTRY or country in NATIONAL_SOURCES or self._overseas(country)

    def _swic_index(self) -> tuple[dict[str, list[SwicSource]], dict[str, list[SwicSource]]]:
        """The registry services by country: the ones this instance reads, and (for a note) all the ones it could read.

        A registry service answers for a country that has no collector; the only exception is ``COUNTRY_OVERRIDES`` (a national service
        read before MeteoAlarm), whose record names its own feed when the registry gives MeteoAlarm's copy (``with_own_feed``).
        The registry is the live one when it was read, else the bundled snapshot.
        """
        registry = self._registry_now()
        if self._swic_cache is not None and self._swic_cache[0] is registry:
            return self._swic_cache[1], self._swic_cache[2]
        read: dict[str, list[SwicSource]] = {}
        every: dict[str, list[SwicSource]] = {}
        for source in registry:
            if source.country is None or not is_eligible(source, "all"):
                continue
            if self._covered(source.country) and not is_overridden(source):
                continue
            source = with_own_feed(source)
            every.setdefault(source.country, []).append(source)
            if self.swic is not None and is_eligible(source, self.swic_mode):
                read.setdefault(source.country, []).append(source)
        self._swic_cache = (registry, read, every)
        return read, every

    def registry_state(self) -> tuple[object, str]:
        """What the sources of the registry depend on besides the collectors' caches: the registry read (or ``None``) and the mode."""
        return (self._registry, self.swic_mode)

    def swic_sources(self, country: str) -> list[SwicSource]:
        """The registry services this instance reads for a country."""
        return self._swic_index()[0].get(country, [])

    def supported_countries(self) -> list[str]:
        """The countries this instance has a source for: the collectors' (``SUPPORTED_COUNTRIES``) and the registry services it reads."""
        overseas = OVERSEAS_FEEDS if self.meteofrance_overseas is not None else ()
        return sorted({*SUPPORTED_COUNTRIES, *overseas, *self._swic_index()[0]})

    def _has_source(self, country: str) -> bool:
        """Whether something is asked for a country (the NWS for the United States, else its plan)."""
        return country == NWS_COUNTRY or bool(self._plan(country))

    def uncovered_reason(self, country: str) -> Optional[UncoveredCountry]:
        """Why this instance reads no source for a country (``None`` when it reads one): the country, its name and the reason."""
        if self._has_source(country):
            return None
        # The registry's services never answer for a country that has a collector (``_swic_index``): they are no reason for it.
        services = [] if self._covered(country) else [service for service in self._registry_now() if service.country == country]
        reason = reason_for(country, services, self.swic_mode, metservice_off=self.metservice is None)
        return uncovered_country(country, self.countries.name(country), reason)

    def uncovered_of(self, countries: list[str]) -> list[UncoveredCountry]:
        """The reasons for the countries of this list that have no source here, in the order given."""
        return [found for country in countries if (found := self.uncovered_reason(country)) is not None]

    def countries_listing(self, with_uncovered: bool = False) -> list[VigilanceCountry | UncoveredCountry]:
        """What this instance serves, country by country, with the settings it runs with (``GET /v1/vigilances/countries``).

        ``with_uncovered`` adds, after the same entries (unchanged), every other country of the borders with its reason, all sorted
        by country code.
        """
        listing: list[VigilanceCountry | UncoveredCountry] = []
        for country in self.supported_countries():
            names = ["noaa_nws"] if country == NWS_COUNTRY else self._plan(country)
            if names and self.tsunami is not None and country in TSUNAMI_COUNTRIES:
                names = [*names, TSUNAMI_SOURCE]  # the tsunami messages that name the country (no request of its own)
            if not names:
                continue  # New Zealand with MetService turned off: nothing answers for it
            verified = all(
                status_of(name.split(":", 1)[1]) == "verified" if name.startswith("swic:") else LICENCE_VERIFIED[name] for name in names
            )
            listing.append(VigilanceCountry(country=country, sources=names, licence_verified=verified))
        if with_uncovered:
            listing.extend(self.uncovered_of([country for country in self.countries.countries() if not self._has_source(country)]))
            listing.sort(key=lambda item: item.country)
        return listing

    def _plan(self, country: str) -> list[str]:
        """The sources asked for a country, in order. The NWS is not here: it costs no request of its own."""
        swic = [f"swic:{source.source_id}" for source in self.swic_sources(country)]
        if swic and country in COUNTRY_OVERRIDES:
            return swic  # MeteoAlarm stands in only if they all fail
        national = self._national(country)
        if national is not None:
            return [national]
        if self._overseas(country):
            return ["meteofrance"]  # the overseas feeds of Météo-France; no MeteoAlarm, no registry service stands in
        if country == FRANCE and self.meteofrance is not None:
            plan = ["meteofrance"]
            if self.vigicrues is not None:
                plan.append("vigicrues")
            return plan + swic
        plan = ["meteoalarm"] if country in COUNTRY_FEEDS else []
        if country == FRANCE and self.vigicrues is not None:
            plan.append("vigicrues")
        return plan + swic

    def needed_countries(self, extra_points: Optional[list[tuple[float, float]]] = None) -> list[str]:
        """The countries worth keeping fresh (those with a feed of their own): watched zones, followed points, recent requests."""
        needed: set[str] = set()
        points = [(float(z["lat"]), float(z["lon"])) for z in self._watched_zones()] + list(extra_points or [])
        for lat, lon in points:
            needed.update(self.countries.countries_for_point(lat, lon))
        needed.update(self.recent_countries())
        return sorted(country for country in needed if self._plan(country))

    # ------------------------------------------------------------------ the sources

    async def _meteoalarm(self, country: str) -> SourceData:
        key = f"atom:{country}"
        try:
            fetched = await self.meteoalarm.fetch_country(country)
        except (CollectorUnavailableError, ValueError) as exc:
            return SourceData(
                "meteoalarm",
                country,
                [],
                VigilanceCoverage(source="meteoalarm", country=country, status="unavailable", note=f"The provider gave no answer: {exc}"),
            )
        feed: MeteoAlarmFeed = fetched.value
        now = clock.wall()
        vigilances = [v for v in feed.vigilances if is_active(v, now)]
        data = SourceData(
            "meteoalarm",
            country,
            vigilances,
            VigilanceCoverage(
                source="meteoalarm",
                country=country,
                status="stale" if fetched.stale else "ok",
                feed_updated_utc=feed.updated_utc,
                fetched_age_s=self._age(self.meteoalarm, key),
            ),
            seen=list(feed.vigilances),
        )
        return checked(data, CONTENT_MAX_AGE_S["meteoalarm"], feed.broken)

    async def _nws(self) -> SourceData:
        try:
            fetched = await self.noaa_nws.fetch_vigilances()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("noaa_nws", NWS_COUNTRY, exc)
        now = clock.wall()
        vigilances = [v for v in fetched.value if is_active(v, now)]
        data = SourceData(
            "noaa_nws",
            NWS_COUNTRY,
            vigilances,
            VigilanceCoverage(
                source="noaa_nws",
                country=NWS_COUNTRY,
                status="stale" if fetched.stale else "ok",
                fetched_age_s=self._age(self.noaa_nws, "global"),
            ),
            seen=list(fetched.value),
        )
        return checked(data)

    async def _tsunami(self, country: Optional[str]) -> SourceData:
        """The tsunami messages in force that name a country (``US``, ``CA``), or all of them (``None``)."""
        assert self.tsunami is not None
        try:
            fetched = await self.tsunami.fetch_vigilances()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable(TSUNAMI_SOURCE, country, exc)
        now = clock.wall()
        named = [v for v in fetched.value if country is None or v.country == country]
        vigilances = [v for v in named if is_active(v, now)]
        data = SourceData(
            TSUNAMI_SOURCE,
            country,
            vigilances,
            VigilanceCoverage(
                source=TSUNAMI_SOURCE,
                country=country,
                status="stale" if fetched.stale else "ok",
                feed_updated_utc=self.tsunami.last_state.updated_utc,
                fetched_age_s=self._age(self.tsunami, "global"),
            ),
            note=TSUNAMI_NOTE,
            seen=named,
        )
        return checked(data)

    @staticmethod
    def _vtec_keys(vigilance: Vigilance) -> set[str]:
        """The keys of the VTEC codes in the parameters of a warning (the NWS and the tsunami centres both carry them)."""
        return {
            key
            for text in vigilance.texts
            for parameter in text.parameters
            if parameter.name == "VTEC" and (key := vtec_event_key(parameter.value)) is not None
        }

    def _without_relayed_tsunami(self, sources: list[SourceData], tsunami: SourceData) -> int:
        """Leave out the NWS alerts that carry the VTEC code of a tsunami message of the centres: the same message, listed once.

        Returns how many were left out.
        """
        keys = {key for vigilance in tsunami.vigilances for key in self._vtec_keys(vigilance)}
        dropped = 0
        if not keys:
            return dropped
        for data in sources:
            if data.source == "noaa_nws":
                kept = [v for v in data.vigilances if not (self._vtec_keys(v) & keys)]
                dropped += len(data.vigilances) - len(kept)
                data.vigilances = kept
        return dropped

    @staticmethod
    def _unavailable(source: str, country: Optional[str], exc: Exception) -> SourceData:
        return SourceData(
            source,
            country,
            [],
            VigilanceCoverage(source=source, country=country, status="unavailable", note=f"The provider gave no answer: {exc}"),
        )

    def _national_data(
        self,
        source: str,
        country: str,
        collector: Any,
        key: str,
        fetched: Any,
        vigilances: list[Vigilance],
        updated_utc: Optional[int] = None,
        note: Optional[str] = None,
        *,
        content_max_age_s: Optional[int] = None,
        unread: int = 0,
    ) -> SourceData:
        now = clock.wall()
        active = [v for v in vigilances if is_active(v, now)]
        data = SourceData(
            source,
            country,
            active,
            VigilanceCoverage(
                source=source,
                country=country,
                status="stale" if fetched.stale else "ok",
                feed_updated_utc=updated_utc,
                fetched_age_s=self._age(collector, key),
            ),
            note=note,
            seen=list(vigilances),
            restored=bool(getattr(fetched, "restored", False)),
        )
        return checked(data, content_max_age_s, unread)

    async def _dwd(self) -> SourceData:
        assert self.dwd is not None
        try:
            fetched = await self.dwd.fetch_status()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("dwd", "DE", exc)
        status = fetched.value
        return self._national_data(
            "dwd",
            "DE",
            self.dwd,
            "status",
            fetched,
            list(status.vigilances),
            status.updated_utc,
            content_max_age_s=CONTENT_MAX_AGE_S["dwd"],
            unread=status.broken,
        )

    async def _meteofrance_overseas(self, country: str) -> SourceData:
        """What the overseas feeds of Météo-France say for one territory (one cached read per feed, shared by its territories)."""
        assert self.meteofrance_overseas is not None
        feed = OVERSEAS_FEEDS[country]
        try:
            fetched = await self.meteofrance_overseas.fetch_feed(feed)
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("meteofrance", country, exc)
        status = fetched.value
        mine = [v for v in status.vigilances if v.country == country]
        updated_utc = status.updates.get(country, status.updated_utc)
        unread = country in status.unread
        if unread and not mine:
            return self._unavailable("meteofrance", country, ValueError("the feed holds no readable map of this territory"))
        return self._national_data(
            "meteofrance",
            country,
            self.meteofrance_overseas,
            feed,
            fetched,
            mine,
            updated_utc,
            content_max_age_s=OVERSEAS_CONTENT_MAX_AGE_S,
            unread=int(unread),
        )

    async def _meteofrance(self, country: str = FRANCE) -> SourceData:
        if country != FRANCE:
            return await self._meteofrance_overseas(country)
        assert self.meteofrance is not None
        try:
            fetched = await self.meteofrance.fetch_status()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("meteofrance", FRANCE, exc)
        status = fetched.value
        data = self._national_data(
            "meteofrance",
            FRANCE,
            self.meteofrance,
            "status",
            fetched,
            list(status.vigilances),
            status.updated_utc,
            content_max_age_s=CONTENT_MAX_AGE_S["meteofrance"],
            unread=len(status.unread),
        )
        data.unread_codes = status.unread
        return data

    async def _eccc(self) -> SourceData:
        assert self.eccc is not None
        try:
            fetched = await self.eccc.fetch_alerts()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("eccc", "CA", exc)
        alerts = fetched.value
        return self._national_data("eccc", "CA", self.eccc, "alerts", fetched, list(alerts.vigilances), note=ECCC_NOTE, unread=alerts.broken)

    async def _metservice(self) -> SourceData:
        assert self.metservice is not None
        try:
            fetched = await self.metservice.fetch_feed()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("metservice", "NZ", exc)
        feed = fetched.value
        note = (
            f"{feed.unreadable} of the {feed.items} items of the feed could not be read as a CAP alert (an address that is not "
            "MetService's, or a document the server no longer has): they are not in this answer."
            if feed.unreadable
            else None
        )
        return self._national_data("metservice", "NZ", self.metservice, "feed", fetched, list(feed.vigilances), note=note, unread=feed.unreadable)

    async def _knmi(self) -> SourceData:
        assert self.knmi is not None
        try:
            fetched = await self.knmi.fetch_warnings()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("knmi", "NL", exc)
        snapshot = fetched.value
        left = [
            f"{count} {words}"
            for count, words in (
                (snapshot.outlooks, 'parts of "potentially dangerous weather" (early indications that may or may not become a warning)'),
                (snapshot.open_sea, "maritime warnings of the North Sea districts (shipping areas of the open sea)"),
                (snapshot.skipped, "parts or maritime warnings that could not be read"),
            )
            if count
        ]
        note = f"Not in this answer: {'; '.join(left)}." if left else None
        return self._national_data(
            "knmi", "NL", self.knmi, "warnings", fetched, list(snapshot.vigilances), snapshot.generated_utc, note=note, unread=snapshot.skipped
        )

    async def _smhi(self) -> SourceData:
        assert self.smhi is not None
        try:
            fetched = await self.smhi.fetch_warnings()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("smhi", "SE", exc)
        document = fetched.value
        note = f"{document.skipped} areas of the document could not be read: they are not in this answer." if document.skipped else None
        return self._national_data("smhi", "SE", self.smhi, "warnings", fetched, list(document.vigilances), note=note, unread=document.skipped)

    async def _geosphere(self) -> SourceData:
        assert self.geosphere is not None
        try:
            fetched = await self.geosphere.fetch_warnings()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("geosphere", "AT", exc)
        warnings = fetched.value
        left = [
            f"{count} {words}"
            for count, words in (
                (warnings.skipped, "parts of GeoSphere's answers could not be read and are not in this answer"),
                (warnings.without_words, "warnings are served without their words (not read yet: they are asked once per version)"),
                (
                    warnings.without_outline,
                    "automated thunderstorm warnings are served without the outline of their municipality (not read yet): they "
                    "cannot be matched to a point",
                ),
            )
            if count
        ]
        note = " ".join(f"{item}." for item in left) or None
        return self._national_data(
            "geosphere", "AT", self.geosphere, "warnings", fetched, list(warnings.vigilances), note=note, unread=warnings.skipped
        )

    async def _vigicrues(self) -> SourceData:
        assert self.vigicrues is not None
        try:
            fetched = await self.vigicrues.fetch_flow()
        except (CollectorUnavailableError, ValueError) as exc:
            return self._unavailable("vigicrues", FRANCE, exc)
        flow = fetched.value
        note = (
            f"{len(flow.vigilances)} of the {flow.sections} river sections are above green; a position gets those within "
            "its river radius (`river_radius_km`), with their distance."
        )
        if flow.skipped:
            note += f" {flow.skipped} sections above green could not be read."
        return self._national_data(
            "vigicrues",
            FRANCE,
            self.vigicrues,
            "flow",
            fetched,
            list(flow.vigilances),
            flow.updated_utc,
            note,
            content_max_age_s=CONTENT_MAX_AGE_S["vigicrues"],
            unread=flow.skipped,
        )

    async def _swic(self, source: SwicSource) -> SourceData:
        """One service of the WMO registry: its own feeds (and the WMO's copy), read like any source, its own ``coverage`` line."""
        assert self.swic is not None
        country = source.country or ""
        try:
            fetched = await self.swic.fetch_source(source)
        except (CollectorUnavailableError, ValueError) as exc:
            data = self._unavailable("swic", country, exc)
            data.coverage.source_id = source.source_id
            data.source_id = source.source_id
            data.credit = credit_of(source)
            return data
        feed = fetched.value
        now = clock.wall()
        active = [v for v in feed.vigilances if is_active(v, now)]
        notes = notes_of(feed)
        if status_of(source.source_id) != "verified":
            notes.append("The terms of this service were not verified (SOURCES.md): the instance reads it because VIGIE_WMO_SOURCES=all.")
        coverage = VigilanceCoverage(
            source="swic",
            source_id=source.source_id,
            country=country,
            status="stale" if fetched.stale else "ok",
            feed_updated_utc=feed.updated_utc,
            fetched_age_s=self._age(self.swic, source.source_id),
        )
        data = SourceData(
            "swic",
            country,
            active,
            coverage,
            note=" ".join(notes) or None,
            source_id=source.source_id,
            credit=credit_of(source),
            seen=list(feed.vigilances),
        )
        return checked(data, unread=len(feed.feed_errors) + feed.pending + feed.unreadable)

    async def _ask(self, entry: str, country: str) -> SourceData:
        """One entry of the plan of a country: a source by name (``dwd``, ``meteoalarm``...) or ``swic:<service>``."""
        if entry.startswith("swic:"):
            service = next((s for s in self.swic_sources(country) if s.source_id == entry.split(":", 1)[1]), None)
            assert service is not None
            return await self._swic(service)
        if entry == "meteoalarm":
            return await self._meteoalarm(country)
        if entry == "meteofrance":
            return await self._meteofrance(country)
        return await getattr(self, f"_{entry}")()

    @staticmethod
    def _age(collector: Any, key: str) -> Optional[int]:
        """The age of the answer held for ``key``, or of the copy read back after a restart (ADR 0099)."""
        cached_age_s = getattr(collector, "cached_age_s", None)
        if cached_age_s is not None:
            return cached_age_s(key)
        entry = collector._cache.get(key)
        return None if entry is None else max(0, int(clock.monotonic() - entry.stored_at))

    async def _country_sources(self, country: str) -> list[SourceData]:
        """The sources of one country, then the tsunami messages that name it (United States, Canada)."""
        sources = await self._national_sources(country)
        if self.tsunami is not None and country in TSUNAMI_COUNTRIES:
            tsunami = await self._tsunami(country)
            dropped = self._without_relayed_tsunami(sources, tsunami)
            if dropped:
                tsunami.note = f"{TSUNAMI_NOTE} {dropped} NWS alert(s) with the VTEC code of one of these messages are listed here, not twice."
            sources.append(tsunami)
        return sources

    async def _national_sources(self, country: str) -> list[SourceData]:
        """The sources of one country: the national one first; MeteoAlarm only if there is none, or it gave no answer."""
        if country == NWS_COUNTRY:
            return [await self._nws()]
        services = self.swic_sources(country)
        if services and country in COUNTRY_OVERRIDES:  # the national services (ADR 0006, 0066); MeteoAlarm if every one of them failed
            group = list(await asyncio.gather(*(self._swic(service) for service in services)))
            if all(_too_old_to_tell(data) for data in group):
                fallback = await self._stand_in(country)
                silent = all(data.coverage.status == "unavailable" for data in group)
                if silent or (not fallback.partial and all(_more_recent(fallback, data) for data in group)):
                    return [*(self._giving_way(data) for data in group), fallback]
            return group
        national = self._national(country)
        if national is not None:
            data = await getattr(self, f"_{national}")()
            return await self._with_meteoalarm_fallback(data, country) if country in COUNTRY_FEEDS else [data]
        if self._overseas(country):
            return [await self._meteofrance_overseas(country)]
        if country == FRANCE and self.meteofrance is not None:
            sources = await self._with_meteoalarm_fallback(await self._meteofrance(), country)
            if self.vigicrues is not None:
                sources.append(await self._vigicrues())
            return sources
        sources = []
        if country in COUNTRY_FEEDS:
            sources.append(await self._meteoalarm(country))
        if country == FRANCE and self.vigicrues is not None:
            sources.append(await self._vigicrues())
        if services:
            sources.extend(await asyncio.gather(*(self._swic(service) for service in services)))
        return sources

    async def _with_meteoalarm_fallback(self, data: SourceData, country: str) -> list[SourceData]:
        """The national source of ``country``, and MeteoAlarm when the national source gave no answer, or none for ``UNSURE_AFTER_S``.

        When Météo-France's map leaves departments out, MeteoAlarm is asked for those only (``unread_codes``).

        A copy of the national source kept before a restart and read back (ADR 0099) gives way to MeteoAlarm when MeteoAlarm answers,
        as the national source did without a copy, or serves its own last answer and that answer is more recent than the copy (the newest
        answer wins); it stays when MeteoAlarm has nothing more recent.

        A national answer, old or read back, stays too when some of MeteoAlarm's copies have no shape here: at a point, its warnings would
        go and nothing would stand in for them.
        """
        if data.unread_codes and not _too_old_to_tell(data) and not data.restored:
            fallback = await self._stand_in(country)
            missing = set(data.unread_codes)
            told: dict[Any, int] = {}  # what the map does tell of these departments: the coast alone, or the next day, may be missing
            for v in data.vigilances:
                for key in _same_warning(v):
                    told[key] = max(told.get(key, -1), level_rank(v.level))
            fallback.vigilances = [
                v
                for v in fallback.vigilances
                if any(code.value in missing for code in v.area.geocodes)
                and not any(key in told and told[key] >= level_rank(v.level) for key in _same_warning(v))
            ]
            fallback.note = "Used for the areas that the answer of the national service does not tell."
            return [data, fallback]
        if not _too_old_to_tell(data) and not data.restored:
            return [data]
        fallback = await self._stand_in(country)
        if data.coverage.status == "unavailable" or (not fallback.partial and _more_recent(fallback, data)):
            return [self._giving_way(data), fallback]
        return [data]

    async def _stand_in(self, country: str) -> SourceData:
        """MeteoAlarm's copy of the warnings of a country whose national service does not tell them.

        A copy that cannot be matched to a point is a warning that may be missing there: the answer is then partial, with no age.
        """
        fallback = await self._meteoalarm(country)
        fallback.fallback = True
        words = "Used because the national service gave no answer; its copies of the warnings may not be matched to a point."
        fallback.note = f"{words} {fallback.note}" if fallback.note else words
        coverage = fallback.coverage
        if coverage.status != "unavailable" and any(localization_of(v, self.geometries) == "none" for v in fallback.vigilances):
            if not fallback.partial:
                fallback.partial, fallback.read_now, fallback.age_s = True, coverage.status == "ok", coverage.fetched_age_s
            coverage.status, coverage.fetched_age_s, coverage.copy_age_s = "stale", None, fallback.age_s
        return fallback

    @staticmethod
    def _giving_way(data: SourceData) -> SourceData:
        """A source whose last answer gives way to MeteoAlarm's: ``unavailable``, with the age of that answer."""
        if data.coverage.status == "unavailable":
            return data
        kept = ", kept from before a restart," if data.restored else ""
        gave_way = data.coverage.model_copy(
            update={
                "status": "unavailable",
                "fetched_age_s": _age_of(data),
                "copy_age_s": None,
                "note": f"The provider gave no answer; its last answer{kept} gives way to MeteoAlarm, whose answer is more recent.",
            }
        )
        return SourceData(data.source, data.country, [], gave_way, source_id=data.source_id, credit=data.credit)

    async def _sources(self, countries: list[str], archive: bool = True) -> list[SourceData]:
        """The sources of these countries; ``archive=False`` when the caller archives them itself, once their words are read."""
        groups = await asyncio.gather(*(self._country_sources(country) for country in countries))
        sources = [data for group in groups for data in group]
        if archive:
            await self._archive_seen(sources)
        return sources

    # ------------------------------------------------------------------ the archive

    async def _archive_seen(self, sources: list[SourceData], documents: Optional[dict[str, Optional[CapDocument]]] = None) -> None:
        """Give the archive what the sources that answered listed (a stale answer was already given when it was fresh).

        ``documents``: the CAP documents an answer has just read, by address (the others are looked for in the cache).
        """
        if self.archive is None:
            return
        answered = [data for data in sources if data.coverage.status == "ok"]
        partial = [data for data in sources if data.read_now]  # what it lists was seen; the source is not noted as read
        if not answered and not partial:
            return
        seen = [
            (vigilance, self._held_document(vigilance, documents or {}))
            for data in [*answered, *partial]
            for vigilance in (data.seen if data.seen is not None else data.vigilances)
        ]
        await self.archive.observe([(data.key, data.country) for data in answered], seen, self._as_archived)

    def _held_document(self, vigilance: Vigilance, documents: dict[str, Optional[CapDocument]]) -> Optional[CapDocument]:
        """The CAP document of a MeteoAlarm warning when the API already holds it (the archive asks for none)."""
        if vigilance.source != "meteoalarm" or not vigilance.link:
            return None
        document = documents.get(vigilance.link)
        if document is None:
            entry = self.meteoalarm_cap._cache.get(vigilance.link)
            document = entry.value if entry is not None else None
        return document if document is not None and document.available else None

    def _as_archived(self, vigilance: Vigilance, document: Optional[CapDocument]) -> Vigilance:
        """The warning as an answer serves it: the issuer's words in every language, and how it is matched to a point here."""
        return self._localized(with_cap(vigilance, document, None) if document is not None else vigilance)

    # ------------------------------------------------------------------ localization and the words of the issuer

    def _localized(self, vigilance: Vigilance, locator: Optional[PointLocator] = None) -> Vigilance:
        """The warning with how a point can be matched to its area on this instance (and, for a river section, how far it is)."""
        localization = localization_of(vigilance, self.geometries)
        update: dict[str, Any] = {"area": vigilance.area.model_copy(update={"localization": localization})}
        if locator is not None:
            update["distance_km"] = locator.distance_km(vigilance)
        return vigilance.model_copy(update=update)

    def _finish_coverage(self, data: SourceData) -> None:
        """Count the warnings of the feed and the ones whose area has no shape here."""
        not_matchable = [v for v in data.vigilances if localization_of(v, self.geometries) == "none"]
        data.coverage.warnings_in_feed = len(data.vigilances)
        data.coverage.warnings_not_matchable = len(not_matchable)
        schemes = sorted({code.scheme for v in not_matchable for code in v.area.geocodes})
        notes: list[str] = []
        if not_matchable and data.source != TSUNAMI_SOURCE:  # the tsunami note says it in its own words
            what = " and ".join(schemes) if schemes else "their area"
            notes.append(
                f"{len(not_matchable)} of {len(data.vigilances)} warnings name their area with {what} codes whose shape is not "
                "available on this instance: they cannot be matched to a point (ask by country to list them)."
            )
        if data.source == "noaa_nws":
            notes.append(NWS_NOTE)
        if data.note:
            notes.append(data.note)
        if notes:
            data.coverage.note = " ".join(notes)

    async def _with_texts(
        self, vigilances: list[Vigilance], languages: Optional[tuple[str, ...]]
    ) -> tuple[list[Vigilance], int, dict[str, Optional[CapDocument]]]:
        """Add the words of the issuer to MeteoAlarm warnings; returns them, how many are still without, and the documents by address.

        The CAP documents already held cost nothing. Of the others, the first ``CAP_DOCUMENTS_PER_REQUEST`` are
        asked (the strongest warnings first, the list is sorted); the rest wait for the next request.
        """
        cap = self.meteoalarm_cap
        urls = list(dict.fromkeys(v.link for v in vigilances if v.source == "meteoalarm" and v.link))
        held = {url for url in urls if cap._get_cached_if_fresh(url) is not None}
        wanted = [url for url in urls if url not in held]
        missing = wanted[:CAP_DOCUMENTS_PER_REQUEST]
        if len(wanted) > len(missing) and (witness := freshness.current()) is not None:
            witness.taint("CAP documents still to read: meteoalarm_cap")  # the next request reads more: an answer kept now would hold them back
        semaphore = asyncio.Semaphore(CAP_CONCURRENCY)

        async def load(url: str) -> tuple[str, Optional[CapDocument]]:
            async with semaphore:
                try:
                    return url, (await cap.fetch_document(url)).value
                except (CollectorUnavailableError, ValueError):
                    return url, None

        documents = dict(await asyncio.gather(*(load(url) for url in [*held, *missing])))
        enriched: list[Vigilance] = []
        without = 0
        for vigilance in vigilances:
            if vigilance.source in INLINE_TEXT_SOURCES:
                enriched.append(self._in_languages(vigilance, languages))
                continue
            if vigilance.source != "meteoalarm" or not vigilance.link:
                enriched.append(vigilance)
                continue
            document = documents.get(vigilance.link)
            if document is None or not document.available:
                without += 1
                enriched.append(vigilance)
            else:
                enriched.append(with_cap(vigilance, document, languages))
        return enriched, without, documents

    @staticmethod
    def _in_languages(vigilance: Vigilance, languages: Optional[tuple[str, ...]]) -> Vigilance:
        """The warning with only the texts in the languages asked for (a prefix of the language tag); all by default."""
        if not languages:
            return vigilance
        texts: list[VigilanceText] = [t for t in vigilance.texts if (t.language or "").lower().startswith(languages)]
        return vigilance.model_copy(update={"texts": texts})

    def _forget_unlinked_documents(self) -> None:
        """Drop the CAP documents that no cached feed links to any more (a warning ended)."""
        linked = {
            v.link
            for entry in self.meteoalarm._cache.values()
            for v in entry.value.vigilances
            if v.link
        }
        self.meteoalarm_cap.prune(linked)

    # ------------------------------------------------------------------ the answers

    def _response(
        self,
        query: VigilanceQuery,
        countries: list[str],
        sources: list[SourceData],
        vigilances: list[Vigilance],
        without_texts: int,
        uncovered: Optional[list[UncoveredCountry]] = None,
    ) -> VigilancesResponse:
        uncovered = uncovered or []
        coverage = [data.coverage for data in sources]
        used = {data.source for data in sources}
        answered = {data.source for data in sources if data.coverage.status != "unavailable"}  # a source that said nothing is not credited
        service_credits = [data.credit for data in sources if data.source == "swic" and data.coverage.status != "unavailable" and data.credit]
        if without_texts:
            for item in coverage:
                if item.source == "meteoalarm":
                    extra = (
                        f"{without_texts} of the warnings returned have no text yet (the CAP document is not available, "
                        f"or at most {CAP_DOCUMENTS_PER_REQUEST} new ones are fetched per request)."
                    )
                    item.note = f"{item.note} {extra}" if item.note else extra
                    break
        note = None
        if not sources:
            # Nothing was asked: the note names each country and why (a position in no country is at sea).
            reasons = " ".join(f"{item.name} ({item.country}): {item.reason}" for item in uncovered)
            note = f"{reasons} {COUNTRIES_POINTER}" if reasons else NO_COUNTRY_NOTE
        return VigilancesResponse(
            server_utc=int(clock.wall()),
            query=query,
            countries=countries,
            vigilances=vigilances,
            coverage=coverage,
            uncovered=uncovered,
            attribution=merge_credits(
                *(credit_text(credit) for source, credit in CREDIT_KEYS.items() if source in answered and source != "swic"),
                *service_credits,
            ),
            disclaimer=METEOALARM_DISCLAIMER if "meteoalarm" in used else None,
            note=note,
        )

    @staticmethod
    def _sorted(vigilances: list[Vigilance]) -> list[Vigilance]:
        return sorted(vigilances, key=lambda v: (-level_rank(v.level), v.onset_utc or 0, v.id))

    def _without_covered_flooding(self, found: list[Vigilance]) -> list[Vigilance]:
        """France: the MeteoAlarm "flooding" warnings that a Vigicrues river section in the same answer already says, finer.

        MeteoAlarm's French warnings of type "flooding" (awareness type 12) are Météo-France's "inondation" vigilance, one
        colour per département, which is built from the Vigicrues sections. The same flood is then in the answer twice, as a
        département and as a river section. The rule: a "flooding" warning is left out when a Vigicrues section of the answer
        crosses its département **at the same level or higher**; when no section does (the département is warned but no
        section within the radius, or only a lower one), it stays, because it says something the sections do not. "Rain-flood"
        (pluie-inondation) is another vigilance and always stays. Without a Vigicrues answer nothing is left out.
        """
        rivers = [v for v in found if v.source == "vigicrues" and v.shape is not None]
        if not rivers:
            return found
        kept: list[Vigilance] = []
        for vigilance in found:
            is_fr_flood = vigilance.country == FRANCE and (
                (vigilance.source == "meteoalarm" and (vigilance.phenomenon_original or "").lower() == FLOODING_WORD)
                or (vigilance.source == "meteofrance" and vigilance.phenomenon == VigilancePhenomenon.FLOOD)
            )
            if is_fr_flood:
                department, _ = geometry_of(vigilance, self.geometries)
                if department is not None and any(
                    level_rank(river.level) >= level_rank(vigilance.level) and river.shape.intersects(department)  # type: ignore[union-attr]
                    for river in rivers
                ):
                    continue
            kept.append(vigilance)
        return kept

    async def for_point(
        self,
        lat: float,
        lon: float,
        languages: Optional[tuple[str, ...]] = None,
        river_radius_km: float = DEFAULT_RIVER_RADIUS_KM,
    ) -> VigilancesResponse:
        """The warnings that cover the exact position (a polygon of the source, a code whose shape is known, or a river section within ``river_radius_km``)."""
        await self.ensure_registry()
        supported = set(self.supported_countries())
        at_point = self.countries.countries_for_point(lat, lon)
        countries = [c for c in at_point if c in supported]
        for country in countries:
            self.remember(country)
        sources = await self._sources(countries, archive=False)
        locator = PointLocator(lat, lon, self.geometries, river_radius_km)
        found: list[Vigilance] = []
        for data in sources:
            self._finish_coverage(data)
            found.extend(self._localized(v, locator) for v in data.vigilances if locator.covering(v))
        ordered = self._sorted(self._without_covered_flooding(found))
        enriched, without, documents = await self._with_texts(ordered, languages)
        await self._archive_seen(sources, documents)  # with the words of the CAP documents just read
        self._forget_unlinked_documents()
        query = VigilanceQuery(lat=lat, lon=lon, river_radius_km=river_radius_km)
        return self._response(query, countries, sources, enriched, without, self.uncovered_of(at_point))

    def knows(self, country: str) -> bool:
        """Whether a code is a country this instance can answer about: one it serves, or one of its borders (it then says why it reads nothing)."""
        country = country.upper()
        return country in self.supported_countries() or country in self.countries.countries()

    async def for_country(self, country: str, languages: Optional[tuple[str, ...]] = None) -> VigilancesResponse:
        """Every warning of a country, whether or not its area can be matched to a point.

        A country of the borders that this instance reads nothing for is answered like a position in it: no warning, and the reason in
        ``uncovered`` and ``note`` (``reason_code`` for a client to translate). Only a code that is no country here raises ``KeyError``.
        """
        country = country.upper()
        await self.ensure_registry()
        if country not in self.supported_countries():
            uncovered = self.uncovered_of([country]) if country in self.countries.countries() else []
            if not uncovered:
                raise KeyError(country)
            return self._response(VigilanceQuery(country=country), [], [], [], 0, uncovered)
        self.remember(country)
        sources = await self._sources([country], archive=False)
        found: list[Vigilance] = []
        for data in sources:
            self._finish_coverage(data)
            found.extend(self._localized(v) for v in data.vigilances)
        ordered = self._sorted(self._without_covered_flooding(found))
        enriched, without, documents = await self._with_texts(ordered, languages)
        await self._archive_seen(sources, documents)  # with the words of the CAP documents just read
        self._forget_unlinked_documents()
        return self._response(VigilanceQuery(country=country), [country], sources, enriched, without, self.uncovered_of([country]))

    async def for_world(self, languages: Optional[tuple[str, ...]] = None) -> VigilancesResponse:
        """Every warning in force of every country this instance serves, and every tsunami message (``GET /v1/events`` without a country).

        The feeds are read through the same caches as ``for_country`` (a feed is asked at most once per its cache lifetime, whatever
        the number of requests) and at most ``CAP_DOCUMENTS_PER_REQUEST`` new CAP documents are asked. The countries are not
        remembered: a world view does not make the scheduler keep every feed fresh.
        """
        await self.ensure_registry()
        countries = self.supported_countries()
        groups = await asyncio.gather(*(self._national_sources(country) for country in countries))
        sources = [data for group in groups for data in group]
        if self.tsunami is not None:
            tsunami = await self._tsunami(None)
            self._without_relayed_tsunami(sources, tsunami)
            sources.append(tsunami)
        found: list[Vigilance] = []
        for data in sources:
            self._finish_coverage(data)
            found.extend(self._localized(v) for v in data.vigilances)
        ordered = self._sorted(self._without_covered_flooding(found))
        enriched, without, documents = await self._with_texts(ordered, languages)
        await self._archive_seen(sources, documents)
        self._forget_unlinked_documents()
        return self._response(VigilanceQuery(), countries, sources, enriched, without)

    def box_of(self, vigilance: Vigilance) -> Optional[tuple[float, float, float, float]]:
        """The box (west, south, east, north) around the area of a warning: its own shape, else the shapes of its codes known here."""
        if vigilance.shape is not None and not vigilance.shape.is_empty:
            return tuple(float(b) for b in vigilance.shape.bounds)  # type: ignore[return-value]
        bounds = [area.bounds for code in vigilance.area.geocodes if (area := self.geometries.get(code.scheme, code.value)) is not None]
        if not bounds:
            return None
        return (min(b[0] for b in bounds), min(b[1] for b in bounds), max(b[2] for b in bounds), max(b[3] for b in bounds))

    async def for_tsunami(self) -> VigilancesResponse:
        """Every tsunami message in force, whatever the coast it names (``source=tsunami``)."""
        if self.tsunami is None:
            raise KeyError(TSUNAMI_SOURCE)
        data = await self._tsunami(None)
        await self._archive_seen([data])
        self._finish_coverage(data)
        found = [self._localized(v) for v in data.vigilances]
        return self._response(VigilanceQuery(source=TSUNAMI_SOURCE), [], [data], self._sorted(found), 0)

    def to_geojson(self, response: VigilancesResponse) -> VigilanceGeoJSONCollection:
        """The same answer as a GeoJSON FeatureCollection (RFC 7946); the geometry is null where the area has no shape here."""
        features: list[VigilanceGeoJSONFeature] = []
        for vigilance in response.vigilances:
            geometry, origin = geometry_of(vigilance, self.geometries)
            properties = vigilance.model_dump(mode="json", exclude={"id"})
            properties["geometry_source"] = origin
            features.append(
                VigilanceGeoJSONFeature(
                    id=vigilance.id,
                    geometry=None if geometry is None else shape_to_geojson(geometry),
                    properties=properties,
                )
            )
        return VigilanceGeoJSONCollection(
            metadata={
                "query": response.query.model_dump(),
                "countries": response.countries,
                "coverage": [item.model_dump() for item in response.coverage],
                "uncovered": [item.model_dump() for item in response.uncovered],
                "attribution": response.attribution,
                "disclaimer": response.disclaimer,
                "note": response.note,
                "server_utc": response.server_utc,
            },
            features=features,
        )

    # ------------------------------------------------------------------ the changes to push

    async def _current(self, lat: float, lon: float) -> tuple[dict[str, Vigilance], set[str], set[str], set[str]]:
        """The warnings covering a position by ``track_key`` (without the issuer's words: a cheap, cached read).

        With them, the sources that answered, those that did not or not whole (the picture is incomplete for the latter only), and
        the keys of the warnings still in force that a river section says better (see ``_without_covered_flooding``).
        The copies a fallback source gives of a national service's warnings are left out (they are in the answer, not in
        the pushes).
        """
        supported = set(self.supported_countries())
        countries = [c for c in self.countries.countries_for_point(lat, lon) if c in supported]
        sources = [data for data in await self._sources(countries) if not data.fallback]
        locator = PointLocator(lat, lon, self.geometries)
        found = [v for data in sources for v in data.vigilances if locator.covering(v)]
        shown = keep_the_strongest(self._without_covered_flooding(found))
        covered = set(keep_the_strongest(found)) - set(shown)
        silent = {data.key for data in sources if data.coverage.status == "unavailable"}
        incomplete = {data.key for data in sources if data.partial}  # it answered, and what it no longer lists may only be unread
        return shown, {data.key for data in sources} - silent, silent | incomplete, covered

    async def refresh(self, points: list[FollowedPoint]) -> None:
        """Keep the feeds of the needed countries fresh (a cached feed costs nothing): called by the scheduler."""
        await self.ensure_registry()
        extra = [(p.lat, p.lon) for p in points]
        countries = self.needed_countries(extra)
        fetches = [self._ask(entry, country) for country in countries for entry in self._plan(country)]
        results = await asyncio.gather(*fetches, return_exceptions=True)
        await self._archive_seen([data for data in results if isinstance(data, SourceData)])

    async def poll_changes(self, points: list[FollowedPoint]) -> list[tuple[FollowedPoint, VigilanceChange]]:
        """Compare, for each followed point, the warnings now with the ones the last call saw.

        A warning that appears, whose level goes up, or that ends (expires, is cancelled or is no longer listed)
        is a change. The first look at a point only sets the baseline: nothing is pushed for what was already there.
        An unreadable source never ends a warning: what it had said of the point is kept as it was, while the other
        sources of the point go on being followed (France: Vigicrues down, MeteoAlarm still pushes). A source that
        answers for the first time after the baseline (it was down then) sets its own baseline: what it already
        had in force is not pushed as new.
        """
        changes: list[tuple[FollowedPoint, VigilanceChange]] = []
        seen = {point.key for point in points}
        for key in [k for k in self._tracked if k not in seen]:
            del self._tracked[key]
            self._known.pop(key, None)
        for point in points:
            try:
                current, answered, silent, covered = await self._current(point.lat, point.lon)
            except Exception:
                continue
            previous = self._tracked.get(point.key)
            known = self._known.get(point.key, set())
            if previous is not None and silent:
                # What a silent source said at the last look still stands, and still covers the flooding warnings it covered.
                # A source that answers, but not whole, may stay so for long: what it no longer lists stands until its own end only.
                now_utc = clock.wall()
                merged = {
                    **{
                        key: v
                        for key, v in previous.items()
                        if vigilance_source_key(v) in silent and (vigilance_source_key(v) not in answered or is_active(v, now_utc))
                    },
                    **current,
                }
                kept = {v.id for v in self._without_covered_flooding(list(merged.values()))}
                current = {key: v for key, v in merged.items() if v.id in kept}
            self._tracked[point.key] = current
            self._known[point.key] = known | answered
            if previous is None:
                continue
            now = int(clock.wall())
            for key, vigilance in current.items():
                before = previous.get(key)
                if before is None:
                    if vigilance_source_key(vigilance) not in known:
                        continue  # the first answer of that source: its baseline
                    changes.append((point, self._change(point, "appeared", vigilance, None, now)))
                elif level_rank(vigilance.level) > level_rank(before.level) >= 0:
                    changes.append((point, self._change(point, "upgraded", vigilance, before.level, now)))
            for key, vigilance in previous.items():
                if key not in current and key not in covered:  # a warning a river section now says better has not ended
                    changes.append((point, self._change(point, "ended", vigilance, None, now)))
        return await self._with_texts_for_changes(changes)

    @staticmethod
    def _change(
        point: FollowedPoint, kind: str, vigilance: Vigilance, previous_level: Optional[SeverityLevel], now: int
    ) -> VigilanceChange:
        label = {"lat": point.lat, "lon": point.lon, **point.label}
        return VigilanceChange(
            server_utc=now,
            change=kind,  # type: ignore[arg-type]
            point=label,
            vigilance=vigilance,
            previous_level=previous_level,
            attribution=vigilance.attribution,
            disclaimer=METEOALARM_DISCLAIMER if vigilance.source == "meteoalarm" else None,
        )

    async def _with_texts_for_changes(
        self, changes: list[tuple[FollowedPoint, VigilanceChange]]
    ) -> list[tuple[FollowedPoint, VigilanceChange]]:
        """Add the issuer's words to the warnings of the changes only (an ended warning keeps what it had)."""
        wanted = [change.vigilance for _, change in changes if change.change != "ended"]
        if not wanted:
            return changes
        enriched, _, _ = await self._with_texts(wanted, None)
        by_id = {v.id: v for v in enriched}
        out: list[tuple[FollowedPoint, VigilanceChange]] = []
        locators: dict[str, PointLocator] = {}
        for point, change in changes:
            locator = locators.setdefault(point.key, PointLocator(point.lat, point.lon, self.geometries))
            replacement = by_id.get(change.vigilance.id)
            if replacement is not None and change.change != "ended":
                change = change.model_copy(update={"vigilance": self._localized(replacement, locator), "attribution": replacement.attribution})
            else:
                change = change.model_copy(update={"vigilance": self._localized(change.vigilance, locator)})
            out.append((point, change))
        return out
