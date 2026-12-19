"""Joint Typhoon Warning Center (JTWC): the tropical cyclones of the basins the National Hurricane Center does not cover.

The JTWC is the warning centre of the U.S. armed forces (Pearl Harbor). It is **not** the WMO's regional centre for these basins
(RSMC Tokyo for the western North Pacific, RSMC New Delhi for the north Indian Ocean, RSMC La Réunion, Nadi, and the Bureau of
Meteorology's centres for the southern hemisphere): the API relays its warnings as "what the JTWC says", never as the official
warning of the country a storm threatens (ADR 0077).

Two kinds of request, both without a key:

- ``https://www.metoc.navy.mil/jtwc/rss/jtwc.rss`` lists the storms that have a warning now, by basin: one ``item`` for the
  western North Pacific and the north Indian Ocean (guid ``NWPAC-NIO-WARNINGS``), one for the southern hemisphere
  (``SH-WARNINGS``), one for the central and eastern Pacific (``EPAC-CPAC-WARNINGS``, **ignored**: the NHC and the CPHC are the
  source there) and one for the weather outlooks (ignored). Each storm is a heading (``Typhoon 25W (Surigae) Warning #17``), the time
  of the warning and a link to the text of the warning. With no storm active the feed holds one item that says so. The feed is
  sent with an ``ETag`` and a ``Last-Modified`` and no ``Cache-Control``: it is asked conditionally.
- for each storm, the text of its warning (``wp3026web.txt``: ``wp`` western North Pacific, ``io`` north Indian Ocean, ``sh``
  southern hemisphere, then the storm number and the two digits of the year). The file of a storm is overwritten at each warning,
  so it is read once per warning number and forgotten when the storm leaves the feed. The text is the format of the U.S. military
  message (``WTPN31 PGTW 270900``): the classification, the name, the number, the warning position, the wind and the forecast
  positions at 12, 24, 36, 48, 72, 96 and 120 hours.

One storm is one hazard (category ``HURRICANE``, at its warning position); its forecast is served by
``GET /v1/geojson/hazards/{id}/forecast`` (``app/services/forecasts.py``) as the NHC's is: ``position`` points and a ``track`` line, **no
cone** (the JTWC publishes none in a format this reader knows; the wind radii of its texts are not read). The words of the JTWC are
not rewritten: the classification, the name and the warning number are as it writes them. The level and the speed unit are ours
and are the NHC's (``app/collectors/nhc.py``).

Nothing is made up: a storm whose text cannot be read (no position) is skipped and asked for again after ten minutes, a wind the text
does not give is ``None``, and a forecast position with no wind keeps its position.
"""

from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, ClassVar, Optional
from urllib.parse import urlsplit

import httpx

from app import clock
from app.collectors.base import BaseCollector, CacheEntry, Collected, short_title
from app.collectors.nhc import KNOT_KMH, ForecastPoint, StormForecast, cyclone_key, level_of
from app.models.schemas import HazardAlert, HazardCategory
from app.shapefile import POINT, POLYLINE, Shape
from app.storm_geo import geometry_of_shape

RSS_URL = "https://www.metoc.navy.mil/jtwc/rss/jtwc.rss"
TEXT_HOST = "www.metoc.navy.mil"

# The items of the feed that hold warnings of the basins this collector reads. The central and eastern Pacific item
# (``EPAC-CPAC-WARNINGS``) is the NHC's and the CPHC's, and the outlook item (``TROPICAL-ADVISORIES``) has no storm.
GUIDS = ("NWPAC-NIO-WARNINGS", "SH-WARNINGS")

# The basin letter of a storm's designation (``25W``, ``02B``, ``18P``, ``23S``): W western North Pacific, A Arabian Sea,
# B Bay of Bengal, S southern Indian Ocean (and the Australian region), P South Pacific.
BASINS = ("W", "A", "B", "S", "P")

# The file of a warning text and the product of its header, by prefix: ``wp3026web.txt`` is a ``WTPN`` message of the western North Pacific.
TEXT_FILE = re.compile(r"^(wp|io|sh)(\d{2})(\d{2})web\.txt$")
PRODUCT_BASINS = {"WTPN": ("W",), "WTIO": ("A", "B"), "WTPS": ("P",), "WTXS": ("S",)}

MAX_FEED_BYTES = 512 * 1024  # the feed is about 2 kB without a storm and some tens of kB with several
MAX_TEXT_BYTES = 128 * 1024  # a warning text is about 8 kB
MAX_STORMS = 30
MAX_TEXTS_AT_ONCE = 3
RETRY_TEXT_S = 600.0  # a text that could not be read is asked for again after ten minutes, not at every refresh
MAX_FORECAST_DAYS = 12  # a ddhhmm time further than this from the reference is not placed

# The classification words in the JTWC's own heading are kept; these capitalise the text's upper case (``SUPER TYPHOON`` -> ``Super Typhoon``).
HEADING = re.compile(r"(?:>|^)\s*([A-Za-z][A-Za-z \-]*?)\s+(\d{2})([A-Z])\s+\(([^)]+)\)\s+Warning\s+#(\d+)")
ISSUED = re.compile(r"Issued at\s+(\d{2})/(\d{4})Z")
TEXT_LINK = re.compile(r"href=['\"]([^'\"]+web\.txt)['\"][^>]*>\s*TC Warning Text", re.I)

PRODUCT = re.compile(r"^\s*(WT[A-Z]{2})\d{2} PGTW (\d{2})(\d{2})(\d{2})\b", re.M)
SUBJECT = re.compile(r"SUBJ/\s*([A-Z][A-Z \-]*?)\s+(\d{2})([A-Z])\s+\(([^)]+)\)\s+WARNING\s+NR\s+(\d+)\s*//")
POSITION = re.compile(r"(\d{2})(\d{2})(\d{2})Z\s*---\s*(?:NEAR\s+)?(\d{1,2}\.\d)([NS])\s+(\d{1,3}\.\d)([EW])")
WINDS = re.compile(r"MAX SUSTAINED WINDS\s*-\s*(\d+)\s*KT(?:,\s*GUSTS\s*(\d+)\s*KT)?")
FORECAST = re.compile(r"(\d+)\s+HRS,\s+VALID AT:\s*" + POSITION.pattern + r"(?P<rest>.*?)(?=\n\s*---|\n\s*REMARKS:|\Z)", re.S)
PRESENT = re.compile(r"PRESENT WIND DISTRIBUTION:(?P<block>.*?)REPEAT POSIT", re.S)
PRESSURE = re.compile(r"MINIMUM CENTRAL PRESSURE AT\s+(\d{2})(\d{2})(\d{2})Z\s+IS\s+(\d+)\s*MB")
FINAL = re.compile(r"FINAL WARNING", re.I)

# A line of a forecast block that is not one of the lines of its structure is what the JTWC says of the stage of the storm there
# (``DISSIPATING AS A SIGNIFICANT TROPICAL CYCLONE OVER WATER``, ``BECOMING EXTRATROPICAL``, ``EXTRATROPICAL``).
_STRUCTURE = re.compile(r"^\s*(MAX SUSTAINED|WIND RADII|RADIUS OF|\d{3}\s+NM|VECTOR TO|MOVEMENT|POSITION |EXTENDED OUTLOOK|LONG RANGE|---|\d+\s+HRS)")


@dataclass(frozen=True)
class FeedEntry:
    """One storm of the feed: what its heading says, and where the text of its warning is."""

    heading: str  # the JTWC's own words, e.g. ``Typhoon 25W (Surigae)``
    number: int  # storm number within the season, 25
    basin: str  # W, A, B, S or P
    name: str
    warning: int  # the warning number the feed says
    final: bool
    text_url: str
    season: int  # the year the text file name carries (``wp2526web.txt``: 2026)


@dataclass(frozen=True)
class JTWCStorm:
    """One storm as its warning text gives it, with its forecast."""

    id: str  # ``w252026``: the basin letter, the number and the year, lower case
    name: str
    classification: str  # as the JTWC writes it, capitalised: ``Super Typhoon``
    designation: str  # ``30W``
    basin: str
    number: int
    season: int
    warning: str  # the number as the text writes it: ``017``
    issued_utc: int
    position_utc: int
    lat: float
    lon: float
    intensity_kt: Optional[float]
    gust_kt: Optional[float]
    pressure_hpa: Optional[float]
    movement_dir_deg: Optional[float]
    movement_speed_kt: Optional[float]
    final: bool
    advisory_url: str
    forecast: Optional[StormForecast]
    stage: Optional[str] = None

    @property
    def title(self) -> str:
        return f"{self.classification} {self.designation} ({self.name})"


@dataclass(frozen=True)
class JTWCState:
    """What the feed lists, the storms with their text read."""

    storms: tuple[JTWCStorm, ...] = ()
    unreadable: int = 0  # storms of the feed whose heading or link could not be read
    texts_failed: int = 0  # storms whose warning text could not be read this time (they are not hazards: no position)
    ignored: int = 0  # storms of the central and eastern Pacific, the NHC's (counted, not read)


@dataclass(frozen=True)
class Feed:
    """The feed as it is read: the storms of the basins kept and the time of its build."""

    entries: tuple[FeedEntry, ...]
    reference_utc: Optional[int]
    unreadable: int
    ignored: int


class _Unreadable(ValueError):
    """A warning text that is not the message this reader knows."""


def _title_case(words: str) -> str:
    return " ".join(word.capitalize() for word in words.split())


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


# ----------------------------------------------------------------------------------------------------------------- the feed


def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _child_text(element: ET.Element, name: str) -> str:
    for child in element:
        if _tag(child) == name:
            return child.text or ""
    return ""


def _entry_url(value: str) -> Optional[str]:
    """The address of a warning text, only when it is an https address of the JTWC's own server and a warning file."""
    parts = urlsplit(value.strip())
    name = parts.path.rsplit("/", 1)[-1]
    if parts.scheme == "https" and parts.hostname == TEXT_HOST and parts.path.startswith("/jtwc/products/") and TEXT_FILE.match(name):
        return f"https://{TEXT_HOST}{parts.path}"
    return None


def parse_feed(content: bytes) -> Feed:
    """The storms of the feed. A document that is not the JTWC's feed raises ``ValueError``; a feed with no storm is not an error."""
    if len(content) > MAX_FEED_BYTES:
        raise ValueError("JTWC feed is larger than any feed ever was")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise ValueError(f"JTWC answer is not an XML document: {exc}") from exc
    channel = next((child for child in root if _tag(child) == "channel"), None) if _tag(root) == "rss" else None
    if channel is None:
        raise ValueError("JTWC answer is not an RSS feed (no channel)")
    built = _child_text(channel, "lastBuildDate") or _child_text(channel, "pubDate")
    try:
        reference = int(parsedate_to_datetime(built).timestamp())
    except (TypeError, ValueError):
        reference = None
    entries: list[FeedEntry] = []
    unreadable = ignored = 0
    for item in (child for child in channel if _tag(child) == "item"):
        guid = _child_text(item, "guid").strip()
        description = _child_text(item, "description")
        if guid == "EPAC-CPAC-WARNINGS":
            ignored += len(TEXT_LINK.findall(description))
            continue
        if guid not in GUIDS:
            continue
        found, bad = _entries_of(description)
        entries.extend(found)
        unreadable += bad
    return Feed(entries=tuple(entries[:MAX_STORMS]), reference_utc=reference, unreadable=unreadable, ignored=ignored)


def _entries_of(description: str) -> tuple[list[FeedEntry], int]:
    """The storms of one basin item: a heading, then (before the next heading) the time and the link of its warning text."""
    headings = list(HEADING.finditer(description))
    links = len(TEXT_LINK.findall(description))
    entries: list[FeedEntry] = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(description)
        segment = description[heading.end() : end]
        link = TEXT_LINK.search(segment)
        url = None if link is None else _entry_url(link.group(1))
        file = TEXT_FILE.match(url.rsplit("/", 1)[-1]) if url else None
        basin = heading.group(3)
        if url is None or file is None or basin not in BASINS:
            continue
        entries.append(
            FeedEntry(
                heading=_clean(f"{heading.group(1)} {heading.group(2)}{basin} ({heading.group(4)})"),
                number=int(heading.group(2)),
                basin=basin,
                name=_clean(heading.group(4)),
                warning=int(heading.group(5)),
                final=bool(FINAL.search(heading.group(0) + segment[: (link.start() if link else len(segment))])),
                text_url=url,
                season=2000 + int(file.group(3)),
            )
        )
    # A heading with no usable link or basin, and a link with no heading, are storms of the feed that could not be read.
    return entries, (len(headings) - len(entries)) + max(0, links - len(headings))


# ------------------------------------------------------------------------------------------------------ the warning text


def _instant(day: int, hour: int, minute: int, reference_utc: int) -> Optional[int]:
    """The UTC instant of a ``ddhhmm`` time: the day, hour and minute are the text's, the month and year are the ones that put
    it closest to ``reference_utc`` (a forecast of five days is read across a month end)."""
    reference = datetime.fromtimestamp(reference_utc, tz=timezone.utc)
    best: Optional[datetime] = None
    for months in (-1, 0, 1):
        year, month = divmod(reference.year * 12 + (reference.month - 1) + months, 12)
        try:
            candidate = datetime(year, month + 1, day, hour, minute, tzinfo=timezone.utc)
        except ValueError:
            continue
        if best is None or abs(candidate - reference) < abs(best - reference):
            best = candidate
    if best is None or abs(best - reference) > timedelta(days=MAX_FORECAST_DAYS):
        return None
    return int(best.timestamp())


def _coordinates(lat: str, ns: str, lon: str, ew: str) -> tuple[float, float]:
    latitude = float(lat) * (1.0 if ns == "N" else -1.0)
    longitude = float(lon) * (1.0 if ew == "E" else -1.0)
    if not -90.0 <= latitude <= 90.0 or not -180.0 <= longitude <= 180.0:
        raise _Unreadable(f"position {lat}{ns} {lon}{ew} is outside the globe")
    return latitude, longitude


def _stage(block: str) -> Optional[str]:
    lines = [_clean(line) for line in block.splitlines() if line.strip() and not _STRUCTURE.match(line)]
    return " ".join(lines) or None


def _winds(block: str) -> tuple[Optional[float], Optional[float]]:
    found = WINDS.search(block)
    if found is None:
        return None, None
    return float(found.group(1)), None if found.group(2) is None else float(found.group(2))


def parse_warning_text(content: str, entry: FeedEntry, reference_utc: Optional[int] = None) -> JTWCStorm:
    """The storm of a warning text. A text that is not a JTWC warning, or has no position, raises ``ValueError``.

    ``reference_utc`` (the build time of the feed, else now) places the ``ddhhmm`` times in a month and a year.
    """
    if len(content) > MAX_TEXT_BYTES:
        raise _Unreadable("JTWC text is larger than any warning ever was")
    text = content.replace("\r", "").upper()
    product, subject = PRODUCT.search(text), SUBJECT.search(text)
    if product is None or subject is None:
        raise _Unreadable("not a JTWC tropical cyclone warning (no WTxx header or no subject line)")
    designation_basin = subject.group(3)
    if designation_basin not in PRODUCT_BASINS.get(product.group(1), ()):
        raise _Unreadable(f"basin {designation_basin} is not one of the product {product.group(1)}")
    reference = reference_utc if reference_utc is not None else int(clock.wall())
    issued = _instant(int(product.group(2)), int(product.group(3)), int(product.group(4)), reference)
    start = text.find("WARNING POSITION:")
    where = POSITION.search(text, start) if start >= 0 else None
    if issued is None or where is None:
        raise _Unreadable("no warning position or no issue time")
    position_utc = _instant(int(where.group(1)), int(where.group(2)), int(where.group(3)), issued)
    if position_utc is None:
        raise _Unreadable("the warning position has no valid time")
    lat, lon = _coordinates(where.group(4), where.group(5), where.group(6), where.group(7))
    present = PRESENT.search(text)
    present_block = present.group("block") if present else ""
    wind, gust = _winds(present_block)
    moved = re.search(r"MOVEMENT PAST SIX HOURS\s*-\s*(\d+)\s+DEGREES AT\s+(\d+)\s+KTS", text)
    pressure = next(
        (float(p.group(4)) for p in PRESSURE.finditer(text) if _instant(int(p.group(1)), int(p.group(2)), int(p.group(3)), issued) == position_utc),
        None,
    )
    stage = _stage(present_block)
    points = [
        ForecastPoint(
            tau_h=0,
            valid_utc=position_utc,
            geometry=_point(lat, lon),
            wind_kt=wind,
            gust_kt=gust,
            pressure_hpa=pressure,
            stage=stage,
            category=None,
        )
    ]
    for found in FORECAST.finditer(text):
        valid = _instant(int(found.group(2)), int(found.group(3)), int(found.group(4)), position_utc)
        f_lat, f_lon = _coordinates(found.group(5), found.group(6), found.group(7), found.group(8))
        f_wind, f_gust = _winds(found.group("rest"))
        points.append(
            ForecastPoint(
                tau_h=int(found.group(1)),
                valid_utc=valid,
                geometry=_point(f_lat, f_lon),
                wind_kt=f_wind,
                gust_kt=f_gust,
                pressure_hpa=None,
                stage=_stage(found.group("rest")),
                category=None,
            )
        )
    warning = subject.group(5)
    track = _track(points)
    classification = _title_case(subject.group(1))
    name = _title_case(subject.group(4))
    designation = f"{subject.group(2)}{designation_basin}"
    forecast = StormForecast(
        advisory=warning,
        issued_utc=issued,
        cones=(),
        tracks=(track,) if track is not None else (),
        points=tuple(points) if len(points) > 1 else (),
        watches_warnings=(),
        bytes_read=len(content.encode("utf-8", "replace")),
    )
    season = entry.season
    return JTWCStorm(
        id=f"{designation_basin.lower()}{subject.group(2)}{season}",
        name=name,
        classification=classification,
        designation=designation,
        basin=designation_basin,
        number=int(subject.group(2)),
        season=season,
        warning=warning,
        issued_utc=issued,
        position_utc=position_utc,
        lat=lat,
        lon=lon,
        intensity_kt=wind,
        gust_kt=gust,
        pressure_hpa=pressure,
        movement_dir_deg=None if moved is None else float(moved.group(1)),
        movement_speed_kt=None if moved is None else float(moved.group(2)),
        final=entry.final or bool(FINAL.search(text)),
        advisory_url=entry.text_url,
        forecast=forecast if forecast.points else None,
        stage=stage,
    )


def _point(lat: float, lon: float) -> dict[str, Any]:
    geometry = geometry_of_shape(Shape(POINT, (((lon, lat),),)))
    assert geometry is not None
    return geometry


def _track(points: list[ForecastPoint]) -> Optional[dict[str, Any]]:
    """The line through the positions, in order, cut at the date line like the NHC's (``app/storm_geo.py``)."""
    positions = tuple((float(p.geometry["coordinates"][0]), float(p.geometry["coordinates"][1])) for p in points)
    if len(positions) < 2:
        return None
    return geometry_of_shape(Shape(POLYLINE, (positions,)))


# ----------------------------------------------------------------------------------------------------------------- the hazard


def hazard_of(storm: JTWCStorm) -> HazardAlert:
    """The hazard of a storm: its warning position, our level from the wind (the NHC's table), the wind in km/h (the unit of GDACS cyclones)."""
    kmh = None if storm.intensity_kt is None else round(storm.intensity_kt * KNOT_KMH, 1)
    return HazardAlert(
        id=f"jtwc_{storm.id}",
        category=HazardCategory.HURRICANE,
        severity=level_of(storm.intensity_kt),
        title=short_title(storm.title),
        source="JTWC",
        sources=["JTWC"],
        timestamp_utc=storm.issued_utc,
        lat=round(storm.lat, 4),
        lon=round(storm.lon, 4),
        value_primary=kmh,
        value_unit="km/h",
        tsunami_warning=False,
    ).with_event_key(cyclone_key(storm.name, _calendar_year(storm.issued_utc)))


def _calendar_year(instant: int) -> int:
    """The year GDACS writes at the end of a storm's event name (``ALFRED-25``) is the calendar year; a southern storm that spans
    New Year can be keyed with the other year for a while (ADR 0077: not verified)."""
    return datetime.fromtimestamp(instant, tz=timezone.utc).year


# ------------------------------------------------------------------------------------------------------------ the collector


class JTWCCollector(BaseCollector[list[HazardAlert]]):
    """The active storms of the JTWC: one conditional request for the feed every ten minutes, one text per new warning."""

    # 600 s: the feed is sent with an ETag and a Last-Modified and with no Cache-Control (read on 2026-12-01), so the lifetime is
    # ours; the JTWC issues a warning every six hours (a position update every three, in the text), so ten minutes show it soon
    # and a refresh that finds nothing new is a ``304`` of a few hundred bytes.
    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="jtwc_storms",
            name="Joint Typhoon Warning Center (tropical cyclones outside the NHC's basins)",
            domain="disasters",
            ttl_seconds=600,
            http_client=http_client,
        )
        # The storms of the last feed read, with their text (see ``storm_for``).
        self.last_state: JTWCState = JTWCState()
        self._feed: Optional[Feed] = None
        self._texts: dict[tuple[str, int], JTWCStorm] = {}  # (text address, warning number of the feed) -> the storm read
        self._failed: dict[tuple[str, int], float] = {}  # a text that could not be read -> when to ask for it again

    # The storms and their warnings are held apart (``last_state``): they are kept with the hazards for a restart.
    kept_state_type: ClassVar[Any] = JTWCState

    def _kept_state(self) -> JTWCState:
        return self.last_state

    def _restore_kept_state(self, state: JTWCState) -> None:
        self.last_state = state

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[list[HazardAlert]]:
        previous: Optional[CacheEntry[list[HazardAlert]]] = kwargs.get("previous")
        headers = {"Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.5"}
        if previous is not None and previous.validators:
            for name, header in (("ETag", "If-None-Match"), ("Last-Modified", "If-Modified-Since")):
                if previous.validators.get(name):
                    headers[header] = previous.validators[name]
        response = await self._get(client, RSS_URL, headers=headers)
        if response.status_code == 304:
            if previous is None or self._feed is None:
                raise ValueError("JTWC answered 304 Not Modified to a request that was not conditional")
            if self.last_state.texts_failed:
                # The feed did not change, but a text could not be read when it did: it is not left unread until the next warning.
                before = self.last_state
                self.last_state = await self._with_texts(client, self._feed)
                if self.last_state.storms != before.storms:
                    return Collected([hazard_of(storm) for storm in self.last_state.storms], validators=previous.validators)
            return Collected(previous.value, validators=previous.validators)
        response.raise_for_status()
        feed = parse_feed(response.content)
        self._feed = feed
        self.last_state = await self._with_texts(client, feed)
        validators = {name: response.headers[name] for name in ("ETag", "Last-Modified") if response.headers.get(name)}
        return Collected([hazard_of(storm) for storm in self.last_state.storms], validators=validators or None)

    async def _with_texts(self, client: httpx.AsyncClient, feed: Feed) -> JTWCState:
        """Read the texts that are not held yet (a text never changes), forget the ones no storm of the feed points to any more."""
        wanted = {(entry.text_url, entry.warning) for entry in feed.entries}
        for key in [key for key in self._texts if key not in wanted]:
            del self._texts[key]
        for key in [key for key, until in self._failed.items() if until <= clock.monotonic() or key not in wanted]:
            del self._failed[key]
        semaphore = asyncio.Semaphore(MAX_TEXTS_AT_ONCE)

        async def load(entry: FeedEntry) -> None:
            key = (entry.text_url, entry.warning)
            async with semaphore:
                try:
                    response = await self._get(client, entry.text_url, headers={"Accept": "text/plain, */*;q=0.5"})
                    response.raise_for_status()
                    if len(response.content) > MAX_TEXT_BYTES:
                        raise ValueError("JTWC text is larger than any warning ever was")
                    storm = parse_warning_text(response.content.decode("utf-8", "replace"), entry, feed.reference_utc)
                except Exception:  # the storm is not a hazard (no position), and its text is asked for again in ten minutes
                    self._failed[key] = clock.monotonic() + RETRY_TEXT_S
                    return
                if int(storm.warning) < entry.warning:  # an older warning than the feed names (a copy of the file that is late)
                    self._failed[key] = clock.monotonic() + RETRY_TEXT_S
                    return
                # The same warning as the feed says, or a newer one (the file is overwritten at each warning, the feed is read again soon):
                # a warning never changes, so it is read once.
                self._texts[key] = storm

        todo = [entry for entry in feed.entries if (entry.text_url, entry.warning) not in self._texts and (entry.text_url, entry.warning) not in self._failed]
        await asyncio.gather(*(load(entry) for entry in todo))
        storms: list[JTWCStorm] = []
        failed = 0
        for entry in feed.entries:
            storm = self._texts.get((entry.text_url, entry.warning))
            if storm is None:
                failed += 1
            else:
                storms.append(storm)
        # Two entries of one storm (it cannot be, but the feed is not ours): the first is kept.
        unique = list({storm.id: storm for storm in reversed(storms)}.values())
        unique.reverse()
        return JTWCState(storms=tuple(unique), unreadable=feed.unreadable, texts_failed=failed, ignored=feed.ignored)

    def storm_for(self, hazard_id: str) -> Optional[JTWCStorm]:
        """The storm of a hazard id (``jtwc_w302026``) in the last feed read."""
        return next((storm for storm in self.last_state.storms if f"jtwc_{storm.id}" == hazard_id), None)
