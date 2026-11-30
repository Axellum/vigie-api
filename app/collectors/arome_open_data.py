"""A second way to AROME over France when Météo-France's API portal does not answer: the model's GRIB2 packages on data.gouv.fr
(ADR 0070).

**When.** The wind, rain and cloud maps read the AROME grid of France from the WCS of the portal (``meteofrance_wind_field.py``,
``meteofrance_rain_field.py``, ``meteofrance_cloud_field.py``). When a request to the portal fails (no connection, a timeout, an error
answer such as 401, 403, 429 or 5xx, or the call budget of the key used up), that frame is made from the packages instead, and so
are the frames of the next ``HOLD_S`` seconds; the portal is then asked again. A run the portal does not have (it answers 400 or 404)
is not a failure: the packages are not asked for it. The ARPEGE grids (Europe, the world) have no second way here, nor have the
rain every quarter of an hour (AROME-PI) and the lightning forecast: the packages do not hold them.

**Where.** The dataset "Paquets Arome - Résolution 0,025°" of Météo-France on data.gouv.fr (Licence Ouverte 2.0), whose files are
on a public object store, read without a key:
``https://meteofrance-pnt.s3.rbx.io.cloud.ovh.net/pnt/<run>/arome/0025/<package>/arome__0025__<package>__<steps>__<run>.grib2``,
``<run>`` like ``2026-11-30T03:00:00Z``, ``<steps>`` the group of the step (``00H06H``, ``07H12H`` ... ``43H48H``, ``49H51H``).
Measured on 2026-11-30: a file is 20 to 57 MB (``SP1`` 97 messages for the first group, ``SP2`` 79), on the grid of the WCS (12 W-16 E,
37.5-55.4 N, 0.025 degree, 1121 x 717 points, CCSDS packing, a bitmap outside the model's area); the runs of 00 and 03 UTC were
whole 2 h 51 to 2 h 54 after their time, the one of 18 UTC on the 29th 5 h 06 after (the portal lists a run about 2 h after it).

**How.** A file is never read whole: the store answers ranges of bytes, so each message is read on its own. The messages of a file
are found by walking it from its start, one request of ``HEADER_BYTES`` per message (the length of a message is in its first 16
bytes, its parameter and its step in its section 4); the walk stops at the message asked and is kept (``_Walk``), so that a file is
walked once whatever the map that asks. The message is then read whole (0.2 to 0.9 MB; the last ``KEEP_MESSAGES`` are kept) and
decoded by the same code as the portal's answers:

* the wind: ``10u`` and ``10v`` (GRIB2 discipline 0, category 2, numbers 2 and 3, 10 m above the ground), instants, package ``SP1``;
* the rain: ``tp`` (0, 1, 52, the surface), accumulated from the start of the run (product template 4.8): the total of the hour
  ending at step ``n`` is ``tp(0-n) - tp(0-(n-1))``, and ``tp(0-1)`` for the first hour, the same as the ``_PT1H`` of the WCS;
* the clouds: ``lcc``, ``mcc`` and ``hcc`` (0, 6, 3 to 5, the surface), instants, package ``SP2``.

The requests to the store are spaced by their own ``Pacer`` (``REQUESTS_PER_MINUTE``); they are not counted in the budget of the
portal's key. ``VIGIE_AROME_OPEN_DATA=0`` switches the second way off.
"""

from __future__ import annotations

import os
import re
import struct
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, TypeVar

import httpx

from app import clock
from app.collectors.base import BaseCollector
from app.collectors.budget import BudgetExhaustedError
from app.collectors.map_frames import Pacer, RunMissingError
from app.models.schemas import SecondSourceUse

BASE_URL = "https://meteofrance-pnt.s3.rbx.io.cloud.ovh.net/pnt"
SWITCH_ENV = "VIGIE_AROME_OPEN_DATA"
SOURCE = "data.gouv.fr, Météo-France \"Paquets Arome - Résolution 0,025°\" (Licence Ouverte 2.0)"
# The groups of steps of the files of a run (read in the listing of the store on 2026-11-30).
GROUPS: tuple[tuple[int, int], ...] = ((0, 6), (7, 12), (13, 18), (19, 24), (25, 30), (31, 36), (37, 42), (43, 48), (49, 51))
HEADER_BYTES = 512  # sections 0, 1, 3 and 4 of a message of these files take 167 bytes
LONG_HEADER_BYTES = 8192  # read when section 4 is not in the first ``HEADER_BYTES``
MAX_MESSAGE_BYTES = 4_000_000  # one field of the grid of France is 0.2 to 0.9 MB
HOLD_S = 600.0  # after a failure of the portal, its frames are made from the packages for this long
REQUESTS_PER_MINUTE = 600.0
KEEP_FILES = 64  # the walks kept: 9 groups of 2 packages for 3 runs, and some room
KEEP_MESSAGES = 6  # the last messages read, kept: the rain of an hour reads the total of the hour before, read for the frame before

_CONTENT_RANGE = re.compile(r"^bytes (\d+)-(\d+)/(\d+)$")


def second_way_on(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the maps may read the packages when the portal fails (on unless ``VIGIE_AROME_OPEN_DATA`` is ``0``, ``false``, ``no`` or ``off``)."""
    source = env if env is not None else os.environ
    return (source.get(SWITCH_ENV) or "").strip().lower() not in ("0", "false", "no", "off")


def group_of(step_h: int) -> str:
    """The group of steps whose file holds ``step_h`` (``ValueError`` beyond the last one)."""
    for first, last in GROUPS:
        if first <= step_h <= last:
            return f"{first:02d}H{last:02d}H"
    raise ValueError(f"no file of the packages holds the step {step_h} h")


def package_url(run: datetime, package: str, step_h: int) -> str:
    """The address of the file of ``package`` that holds ``step_h`` of ``run``."""
    stamp = run.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    steps = group_of(step_h)
    return f"{BASE_URL}/{stamp}/arome/0025/{package}/arome__0025__{package}__{steps}__{stamp}.grib2"


# ============================================================================
# The parameters and the headers of the messages
# ============================================================================


@dataclass(frozen=True)
class Parameter:
    """A field of the packages: the file it is in (its package), what it is (discipline, category and number of the GRIB2 code table
    4.2, the type of its first fixed surface and, for a height above the ground, that height in metres)."""

    package: str
    discipline: int
    category: int
    number: int
    surface: int
    height_m: Optional[float] = None
    label: str = ""


WIND_U = Parameter("SP1", 0, 2, 2, 103, 10.0, "10u")
WIND_V = Parameter("SP1", 0, 2, 3, 103, 10.0, "10v")
TOTAL_PRECIPITATION = Parameter("SP1", 0, 1, 52, 1, None, "tp")
LOW_CLOUDS = Parameter("SP2", 0, 6, 3, 1, None, "lcc")
MEDIUM_CLOUDS = Parameter("SP2", 0, 6, 4, 1, None, "mcc")
HIGH_CLOUDS = Parameter("SP2", 0, 6, 5, 1, None, "hcc")

Key = tuple[int, int, int, int, Optional[float], int, int]


def key_of(parameter: Parameter, start_h: int, end_h: int) -> Key:
    """How a message is found in a walk: its field and its steps (equal for an instant)."""
    return (parameter.discipline, parameter.category, parameter.number, parameter.surface, parameter.height_m, start_h, end_h)


class SectionFourFurther(ValueError):
    """The bytes read end before the section 4 of the message."""


@dataclass(frozen=True)
class Header:
    """What the start of a GRIB2 message says: its length, its run, its field and its steps (``start_h`` and ``end_h`` hours after the
    run, equal for an instant; ``None`` for a product template or a unit of time not read here)."""

    length: int
    run: datetime
    discipline: int
    category: int
    number: int
    surface: int
    height_m: Optional[float]
    start_h: Optional[int]
    end_h: Optional[int]

    @property
    def key(self) -> Optional[Key]:
        if self.start_h is None or self.end_h is None:
            return None
        return (self.discipline, self.category, self.number, self.surface, self.height_m, self.start_h, self.end_h)


def _hours(unit: int, value: int) -> Optional[int]:
    """A time of a section 4 in hours (unit 1: hours, 0: minutes when it makes whole hours, 2: days); ``None`` otherwise."""
    if unit == 1:
        return value
    if unit == 0 and value % 60 == 0:
        return value // 60
    if unit == 2:
        return value * 24
    return None


def read_header(head: bytes) -> Header:
    """The header of the GRIB2 message ``head`` begins with (sections 0, 1 and 4); ``ValueError`` when it is not the start of one, and
    ``SectionFourFurther`` when its section 4 is beyond the bytes given."""
    if len(head) < 16 or head[:4] != b"GRIB" or head[7] != 2:
        raise ValueError("not the start of a GRIB2 message")
    length = struct.unpack(">Q", head[8:16])[0]
    discipline = head[6]
    run: Optional[datetime] = None
    pos = 16
    while pos + 5 <= len(head):
        size = struct.unpack(">I", head[pos : pos + 4])[0]
        number = head[pos + 4]
        if size < 5 or number > 8:
            raise ValueError("not a section of a GRIB2 message")
        if number == 1:
            section = head[pos : pos + size]
            if len(section) < 19:
                raise SectionFourFurther("section 1 is cut")
            year = struct.unpack(">H", section[12:14])[0]
            run = datetime(year, section[14], section[15], section[16], section[17], section[18], tzinfo=timezone.utc)
        elif number == 4:
            section = head[pos : pos + size]
            if len(section) < 34:
                raise SectionFourFurther("section 4 is cut")
            if run is None:
                raise ValueError("section 4 before section 1")
            template = struct.unpack(">H", section[7:9])[0]
            surface = section[22]
            height_m: Optional[float] = None
            if surface == 103:  # a height above the ground: its value is a scaled integer (the scale is a signed byte)
                scale, scaled = section[23], struct.unpack(">I", section[24:28])[0]
                if scale != 255 and scaled != 0xFFFFFFFF:
                    exponent = -(scale & 0x7F) if scale & 0x80 else scale
                    height_m = round(scaled / 10**exponent, 3)
            start = _hours(section[17], struct.unpack(">I", section[18:22])[0])
            end: Optional[int] = start
            if template == 8:  # an accumulation, an average ...: the length of its time range is in octets 50 to 53
                if len(section) < 53:
                    raise SectionFourFurther("section 4 is cut")
                span = _hours(section[48], struct.unpack(">I", section[49:53])[0])
                end = None if start is None or span is None else start + span
            elif template != 0:
                start = end = None
            return Header(length, run, discipline, section[9], section[10], surface, height_m, start, end)
        pos += size
    raise SectionFourFurther("section 4 is beyond the bytes read")


# ============================================================================
# The reader
# ============================================================================


@dataclass
class _Walk:
    """What is known of one file: the messages found so far (offset and length), where the walk stopped, the size of the file."""

    found: dict[Key, tuple[int, int]] = field(default_factory=dict)
    next_offset: int = 0
    size: Optional[int] = None


@dataclass
class Tally:
    """Requests and bytes sent to the store for one map."""

    requests: int = 0
    bytes: int = 0


class AromePackages:
    """Single messages of the AROME packages read by ranges of bytes (see the module); one is shared by the three maps."""

    def __init__(self, per_minute: float = REQUESTS_PER_MINUTE) -> None:
        self._walks: "OrderedDict[str, _Walk]" = OrderedDict()
        self._messages: "OrderedDict[tuple[str, int], bytes]" = OrderedDict()  # (file, offset) -> the message
        self._pacer = Pacer(per_minute)
        self.requests = 0
        self.bytes = 0

    async def message(
        self, client: httpx.AsyncClient, run: datetime, parameter: Parameter, start_h: int, end_h: int, tally: Optional[Tally] = None
    ) -> bytes:
        """The whole GRIB2 message of ``parameter`` from ``start_h`` to ``end_h`` hours after ``run`` (equal for an instant).

        ``RunMissingError`` when the store has no such file (yet); ``ValueError`` when the file does not hold the message or is not
        what it should be; the errors of ``httpx`` when the store does not answer."""
        url = package_url(run, parameter.package, end_h)
        walk = self._walk_of(url)
        key = key_of(parameter, start_h, end_h)
        while key not in walk.found:
            if walk.size is not None and walk.next_offset >= walk.size:
                raise ValueError(f"{parameter.label} from {start_h} to {end_h} h is not in {url.rsplit('/', 1)[-1]}")
            await self._walk_one(client, url, run, walk, tally)
        offset, length = walk.found[key]
        kept = self._messages.get((url, offset))
        if kept is not None:
            self._messages.move_to_end((url, offset))
            return kept
        if length > MAX_MESSAGE_BYTES:
            raise ValueError(f"a message of {length} bytes, more than the {MAX_MESSAGE_BYTES} allowed")
        data, _size = await self._range(client, url, offset, length, tally)
        if len(data) != length or data[:4] != b"GRIB" or data[-4:] != b"7777":
            raise ValueError("the bytes read are not the whole message the walk found")
        self._messages[(url, offset)] = data
        while len(self._messages) > KEEP_MESSAGES:
            self._messages.popitem(last=False)
        return data

    def _walk_of(self, url: str) -> _Walk:
        walk = self._walks.get(url)
        if walk is None:
            walk = self._walks[url] = _Walk()
            while len(self._walks) > KEEP_FILES:
                self._walks.popitem(last=False)
        else:
            self._walks.move_to_end(url)
        return walk

    async def _walk_one(self, client: httpx.AsyncClient, url: str, run: datetime, walk: _Walk, tally: Optional[Tally]) -> None:
        """Read the header of the message at the end of the walk and add it."""
        offset = walk.next_offset
        head, size = await self._range(client, url, offset, HEADER_BYTES, tally)
        try:
            header = read_header(head)
        except SectionFourFurther:
            head, size = await self._range(client, url, offset, LONG_HEADER_BYTES, tally)
            header = read_header(head)
        if header.length < 16 or offset + header.length > size:
            raise ValueError(f"a message runs past the end of {url.rsplit('/', 1)[-1]}")
        if header.run != run:
            raise ValueError(f"{url.rsplit('/', 1)[-1]} holds the run of {header.run:%Y-%m-%d %H} UTC")
        walk.size = size
        if header.key is not None:
            walk.found.setdefault(header.key, (offset, header.length))
        walk.next_offset = max(walk.next_offset, offset + header.length)

    async def _range(
        self, client: httpx.AsyncClient, url: str, offset: int, length: int, tally: Optional[Tally]
    ) -> tuple[bytes, int]:
        """``length`` bytes of the file from ``offset`` (fewer at its end) and the size of the file."""
        await self._pacer.wait()
        self.requests += 1
        if tally is not None:
            tally.requests += 1
        response = await BaseCollector._read_capped(
            client, url, max_bytes=length, headers={"Range": f"bytes={offset}-{offset + length - 1}"}
        )
        if response.status_code == 404:
            raise RunMissingError(f"the packages have not {url.rsplit('/', 1)[-1]} (HTTP 404)")
        response.raise_for_status()
        match = _CONTENT_RANGE.match(response.headers.get("Content-Range", ""))
        if response.status_code != 206 or match is None:
            raise ValueError(f"the store did not answer a range of bytes (HTTP {response.status_code})")
        first, last, size = (int(group) for group in match.groups())
        data = response.content
        if first != offset or len(data) != last - first + 1:
            raise ValueError("the store answered another range of bytes")
        self.bytes += len(data)
        if tally is not None:
            tally.bytes += len(data)
        return data, size


# ============================================================================
# The second way of a map
# ============================================================================

F = TypeVar("F")


class SecondWay:
    """When the portal fails for the AROME grid of a map, its frames come from the packages (see the module). One per map."""

    def __init__(self, packages: AromePackages) -> None:
        self.packages = packages
        self.tally = Tally()  # what this map sent to the store
        self.frames = 0
        self.portal_failures = 0
        self.last_used_utc: Optional[int] = None
        self.last_portal_error: Optional[str] = None
        self._aside_until: Optional[float] = None  # monotonic: the portal is not asked before

    async def make(
        self,
        portal: Callable[[], Awaitable[F]],
        from_packages: Callable[[], Awaitable[F]],
        redact: Callable[[str], str],
        note_failure: Optional[Callable[[str], None]] = None,
    ) -> F:
        """The frame from the portal, or from the packages when the portal fails or was left aside after a failure.

        When the packages fail too, the error of the portal is raised (``RunMissingError`` of the packages as it is: an older run is
        then asked, as when the portal lacks a run). ``note_failure`` is told of a failure of the portal (not of a budget used up) that
        the map engine will not see, for the hourly history of the source (ADR 0069): when the packages made up for it or lacked the run."""
        failure: Optional[BaseException] = None
        if self._aside_until is None or clock.monotonic() >= self._aside_until:
            try:
                return await portal()
            except (httpx.HTTPError, OSError, BudgetExhaustedError) as exc:
                self.portal_failures += 1
                self.last_portal_error = redact(f"{type(exc).__name__}: {exc}")[:240]
                self._aside_until = clock.monotonic() + HOLD_S
                failure = exc
        unseen = failure is not None and not isinstance(failure, BudgetExhaustedError) and note_failure is not None
        try:
            frame = await from_packages()
        except RunMissingError:
            if unseen and note_failure is not None:
                note_failure(f"{type(failure).__name__}: {failure}")
            raise
        except Exception as exc:
            if failure is not None:
                raise failure from exc
            raise
        if unseen and note_failure is not None:
            note_failure(f"{type(failure).__name__}: {failure}")
        self.frames += 1
        self.last_used_utc = int(clock.wall())
        return frame

    def use(self) -> SecondSourceUse:
        """What this map took from the packages since the start (``second_source`` of its health)."""
        return SecondSourceUse(
            source=SOURCE,
            frames=self.frames,
            requests=self.tally.requests,
            bytes=self.tally.bytes,
            portal_failures=self.portal_failures,
            last_used_utc=self.last_used_utc,
            last_portal_error=self.last_portal_error,
        )
