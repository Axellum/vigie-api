"""The weather of the towns of the card's Map page: what the instance's ``/v1/points`` (its ADR 0047) gives for the towns the
background names in view, kept per cell of the weather grid and asked at the pace the public server allows.

The public server answers ``/v1/points`` 20 times a minute and 100 times an hour for an address (vigie-web
``deploy/vps/Caddyfile``, zones ``points_minute`` and ``points_hour``), and every screen of a house shares that address. So one
reader per instance, for every entry and every card of Home Assistant: a cell is kept as long as a point's forecast (15 minutes);
the cells the screens ask meanwhile go in one request of 40 at most, ``BURST`` requests at once then one every ``EACH_S`` seconds, and
``PER_HOUR`` an hour at most (three quarters of the limits: a quarter is left to another client of the house); a 429 waits for its
``Retry-After``. The first requests of a gesture go at once: always 4 s apart, they left the towns of a map just moved without weather.
A screen that asks too soon gets what is kept and the seconds to wait.

What was read is kept on disk too (``kept.py``, ``.storage/vigie.towns.<digest of the address>``) with the time it was read, and
read back at the first request after a restart: a cell within its 15 minutes answers without a request; one past them but read
less than ``KEPT_S`` ago is served at once and read again in the background, and the card, told to ask again in a few seconds,
then gets the new one. A cell the reader never read waits for the request, as before.

**The moment "now" (``read(..., now=True)``) comes first from the summary of the towns** (``GET /v1/towns/weather``, ADR 0052 and
0089 of the API), as on the website (vigie-web ``townsNow.ts``): ONE answer the API keeps ready for a fixed list of about 3,800
towns, with the conditions of each cell of the grid and the rain of its next 3 hours (``rain_3h_mm``, the sum of the hours of the
model, the very figure the card adds up from ``/v1/points``). A cell it holds needs no ``/v1/points`` for "now"; the cells it does not
hold, and every other moment of the card (its hours and days, the sheet of a town), are read as before. The summary is asked when a
card asks for "now" and the one held is older than its ``max-age`` (``SUMMARY_FRESH_S``), with its ``ETag`` (a 304 while the API has
not read its towns again, twice an hour); a row read more than ``SUMMARY_MAX_AGE_S`` ago is not served, and an answer the API says
cannot be used (not ``ok``, ``stale``, without ``rain_3h_mm``, on another grid) is dropped at once: those cells are read as before. The
summary is the API's other zone of the public server (300 a minute for an address), not ``/v1/points``'s: it does not count in
``BURST``, ``EACH_S`` nor ``PER_HOUR``.

**The card may hold the whole summary** (``everywhere``): every row of it at once, so that a town drawn while the map moves has its
weather without another question. Nothing more is asked of the API for it; a card that holds the rows of the last answer (its ``tag``)
is told so, and gets no row again.

**The beaches and the ski areas of France come with it** (``places``, ADR 0095 of the API): the same answer has them after the towns,
each with its ``kind`` and its identifier in ``GET /v1/beaches`` or ``GET /v1/ski/areas`` (``place_id``). The reader keeps them with
the summary, without a request of their own, so that the Map page can draw them as it draws a town: their weather is that of their
cell, as a town's. What their pill shows of the place itself comes from two answers more, each for every place at once and read
again every ``MARKS_FRESH_S``: the turns of the sea at the beaches (``GET /v1/beaches/tides``) and the snow of the ski areas
(``GET /v1/ski/snow-summary``, with their size).
"""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from collections.abc import Callable, Coroutine
from typing import Any

from homeassistant.core import HomeAssistant, callback

from .api import VigieClient, VigieError, VigieRateLimitedError
from .const import DOMAIN
from .kept import Kept, towns_key

DATA_TOWNS = f"{DOMAIN}_towns_readers"
GRID_DEG = 0.05  # the API's weather grid (vigie-web `WEATHER_GRID_DEG`): two towns of a cell share one reading
PER_REQUEST = 40  # the API's limit
HOURS = 40  # enough for tomorrow afternoon at any hour of today
DAYS = 4  # today and the next three
FRESH_S = 900  # as a point's forecast
RETRY_S = 60  # a cell the API could not read, asked again after a minute
BURST, EACH_S = 5, 6  # 5 requests at once, then one every 6 s: 15 in any minute at most, three quarters of the 20 of the public server
GAP_S = 4  # the least wait after a refusal of the server
PER_HOUR = 75  # three quarters of the 100 an hour of the public server
KEPT_S = 3 * 3600  # a cell nobody asked for so long is forgotten, and a reading older than this is not served
MAX_CELLS = 3000
SUMMARY_FRESH_S = 300  # the summary's own max-age (the API's docs/towns-weather.md): asked again no sooner
SUMMARY_RETRY_S = 60  # a summary that could not be read, asked again after a minute (what was read stays served meanwhile)
SUMMARY_BEHIND_S = 5  # a card given the summary held while a newer one is read behind asks again after this
SUMMARY_MAX_AGE_S = 7200  # a row read longer ago is not drawn (vigie-web `TOWNS_NOW_MAX_AGE_S`): its cell is read as before
PLACE_KINDS = ("beach", "ski_area")  # the places of the summary that are not towns (its `kind`, ADR 0095 of the API)
# A box of a Map page in a region of beaches mostly fits (about 300 in view at zoom 9 in Brittany), the 3,854 do not, nor the 1,157
# of Brittany alone (a large screen at zoom 9): past it, that many spread over the box (``spread_places``).
PLACES_PER_ASK = 1000
# What the card gets of each place: its identifier in its catalogue, its name, where it stands, its kind and, for a ski area, its size
# (``lifts``, ``drop_m``, ``ski_area_sizes``) and its snow (``snow_fill``, ``snow_top_cm``, ``ski_area_snow``); for a beach by
# the sea, the place of its curve in the ``tides`` of the answer (``tide``); each ``None`` for another kind, or unknown. Its weather is
# the one of its cell, asked as a town's (``vigie/card/towns``).
PLACE_FIELDS = ("id", "name", "lat", "lon", "kind", "lifts", "drop_m", "snow_fill", "snow_top_cm", "tide")
# The ski areas (their size, their snow, one answer) and the tides of the beaches (another): asked again 3 hours after, as the website
# does (vigie-web ``TownLayer``); the API makes the snow once a day and the tides every six hours, for two days ahead. Not read,
# the places are given without them (the ski areas are then ranked by name) and they are asked again 5 minutes later. The card is
# told when to ask its box again for them (``refresh_s``), apart from ``retry_s``, which keeps it from asking another box meanwhile.
MARKS_FRESH_S = 3 * 3600
MARKS_RETRY_S = 300

CURRENT_FIELDS = ("temp_c", "feels_like_c", "humidity_pct", "wind_kmh", "gust_kmh", "wind_deg", "weather_code")
HOUR_FIELDS = (
    "time_utc",
    "temp_c",
    "precipitation_mm",
    "precipitation_probability_pct",
    "wind_kmh",
    "wind_gust_kmh",
    "wind_deg",
    "cloud_cover_pct",
    "weather_code",
    "is_day",
)
DAY_FIELDS = ("date", "code", "tmin", "tmax", "rain_mm", "rain_probability_pct", "wind_max", "night_low", "day_high")
NOWCAST_FIELDS = ("interval_minutes", "start_utc", "horizon_minutes", "mm_per_step", "rate_5m_mm_h")
# What the card draws of a row of the summary, under the names of ``current`` (``wind_dir_deg`` of the API is the card's ``wind_deg``).
SUMMARY_FIELDS = (
    ("time_utc", "time_utc"),
    ("temp_c", "temp_c"),
    ("weather_code", "weather_code"),
    ("is_day", "is_day"),
    ("wind_kmh", "wind_kmh"),
    ("wind_dir_deg", "wind_deg"),
    ("gust_kmh", "gust_kmh"),
    ("rain_3h_mm", "rain_3h_mm"),
)
# What the card gets of each cell when it asks for the whole summary (``everywhere``): the cell, then its row.
EVERYWHERE_FIELDS = ("lat", "lon", *(name for _, name in SUMMARY_FIELDS))


def cell_of(lat: float, lon: float) -> tuple[float, float]:
    """The point of the weather grid nearest to a position, as the API and the website round it (4 decimals at most)."""

    def snap(value: float) -> float:
        return round(round(value / GRID_DEG) * GRID_DEG, 4) + 0.0

    lon_c = snap(lon)
    if lon_c > 180:
        lon_c -= 360
    elif lon_c < -180:
        lon_c += 360
    return (min(90.0, max(-90.0, snap(lat))), lon_c)


def _pick(item: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: item.get(k) for k in keys} if isinstance(item, dict) else {}


def town_weather(place: Any) -> dict[str, Any] | None:
    """What the card draws of a place of ``/v1/points``: now, the rain of the hour, the hours and the days; ``None`` for a place
    the API could not read (``current`` null and no day). In a long outage the days to come may be there without "now", which is
    then empty."""
    if not isinstance(place, dict) or not (isinstance(place.get("current"), dict) or place.get("daily")):
        return None
    nowcast = place.get("rain_nowcast")
    return {
        "utc_offset_s": place.get("utc_offset_s"),
        "current": _pick(place.get("current"), CURRENT_FIELDS),
        "rain_nowcast": _pick(nowcast, NOWCAST_FIELDS) if isinstance(nowcast, dict) else None,
        "hourly": [_pick(h, HOUR_FIELDS) for h in place.get("hourly") or [] if isinstance(h, dict)][:HOURS],
        "daily": [_pick(d, DAY_FIELDS) for d in place.get("daily") or [] if isinstance(d, dict)][:DAYS],
    }


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def join_credits(*credits: str | None) -> str | None:
    """Several credits as one, each of their parts (" | " between two) once, in the order first given; None without any
    (vigie-web ``joinCredits``)."""
    parts: dict[str, None] = {}
    for credit in credits:
        for part in (credit or "").split(" | "):
            if part.strip():
                parts[part.strip()] = None
    return " | ".join(parts) or None


def summary_rows(body: Any) -> dict[tuple[float, float], dict[str, Any]] | None:
    """The rows of an answer of ``GET /v1/towns/weather`` by cell of the weather grid, as the card draws them at the moment "now"
    (vigie-web ``townsNowFromApi``); ``None`` for an answer that cannot be used: not ``ok``, ``stale``, without ``rain_3h_mm`` (an API
    older than the summary's rain), on another grid, unreadable, or without a row to draw. Every value is read by the NAME of its field,
    never by its position (the API adds fields at the end); a value the API did not give stays ``None``, never a zero. Left out: a row
    without a temperature or the time of its reading, and the towns of a cell already given (two towns of one cell share their
    reading; the first, the most populated, stands). A town's cell is the node the API published for it (``grid_lat``, ``grid_lon``),
    else the one ``cell_of`` works out."""
    if not isinstance(body, dict) or not isinstance(body.get("fields"), list) or not isinstance(body.get("towns"), list):
        return None
    if body.get("status") != "ok" or body.get("stale") is not False:
        return None
    index: dict[str, int] = {}
    for i, name in enumerate(body["fields"]):
        if isinstance(name, str):
            index.setdefault(name, i)
    if not {"rain_3h_mm", "temp_c", "time_utc", "lat", "lon"} <= set(index):
        return None
    grid = body.get("grid_deg")
    if _number(grid) and abs(grid - GRID_DEG) > 1e-9:
        return None
    rows: dict[tuple[float, float], dict[str, Any]] = {}
    for raw in body["towns"]:
        if not isinstance(raw, list):
            continue

        def at(name: str, raw: list[Any] = raw) -> Any:
            i = index.get(name)
            return raw[i] if i is not None and i < len(raw) else None

        if not _number(at("temp_c")) or not _number(at("time_utc")):
            continue
        glat, glon, lat, lon = at("grid_lat"), at("grid_lon"), at("lat"), at("lon")
        if _number(glat) and _number(glon):
            cell = (round(glat, 4) + 0.0, round(glon, 4) + 0.0)
        elif _number(lat) and _number(lon):
            cell = cell_of(lat, lon)
        else:
            continue
        if cell in rows:
            continue
        row: dict[str, Any] = {}
        for field, name in SUMMARY_FIELDS:
            value = at(field)
            row[name] = (value if isinstance(value, bool) else None) if field == "is_day" else value if _number(value) else None
        code = row["weather_code"]
        if code is not None:
            row["weather_code"] = round(code)
        rows[cell] = row
    return rows or None


def summary_places(body: Any) -> list[list[Any]] | None:
    """The beaches and the ski areas of an answer of ``GET /v1/towns/weather`` (``kind`` and ``place_id``, ADR 0095 of the API), in
    the order of the answer, each as ``PLACE_FIELDS`` names it. Read by the NAME of their fields, as the rows; where a place stands
    does not change with the weather, so an answer whose weather cannot be drawn (``stale``, say) still gives them. ``None`` for an
    answer without these columns (an API before them) or unreadable; a row without its identifier, its name or a position is left out,
    and a place given twice is kept once."""
    if not isinstance(body, dict) or not isinstance(body.get("fields"), list) or not isinstance(body.get("towns"), list):
        return None
    index: dict[str, int] = {}
    for i, name in enumerate(body["fields"]):
        if isinstance(name, str):
            index.setdefault(name, i)
    if not {"kind", "place_id", "name", "lat", "lon"} <= set(index):
        return None
    places: list[list[Any]] = []
    seen: set[str] = set()
    for raw in body["towns"]:
        if not isinstance(raw, list):
            continue

        def at(name: str, raw: list[Any] = raw) -> Any:
            i = index.get(name)
            return raw[i] if i is not None and i < len(raw) else None

        kind, ident, name, lat, lon = at("kind"), at("place_id"), at("name"), at("lat"), at("lon")
        if kind not in PLACE_KINDS or not isinstance(ident, str) or not ident or ident in seen or not isinstance(name, str) or not name:
            continue
        if not (_number(lat) and _number(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        seen.add(ident)
        places.append([ident, name, lat, lon, kind])
    return places


def ski_area_sizes(body: Any) -> dict[str, tuple[int | None, int | None]] | None:
    """The size of each ski area of ``GET /v1/ski/snow-summary``, by its identifier: its lifts and its drop (the highest end of its
    lifts less the lowest, m), ``None`` when unknown, as the website ranks the ski areas of its map (vigie-web ``skiAreaSizes``).
    ``None`` for an answer without its list."""
    areas = body.get("areas") if isinstance(body, dict) else None
    if not isinstance(areas, list):
        return None
    sizes: dict[str, tuple[int | None, int | None]] = {}
    for area in areas:
        ident = area.get("id") if isinstance(area, dict) else None
        if not isinstance(ident, str) or not ident:
            continue
        lifts, foot, top = area.get("lifts"), area.get("foot_m"), area.get("top_m")
        sizes[ident] = (
            round(lifts) if _number(lifts) and lifts >= 0 else None,
            round(top - foot) if _number(top) and _number(foot) and top >= foot else None,
        )
    return sizes


def ski_area_snow(body: Any) -> dict[str, tuple[float | None, int | None]]:
    """The snow of each ski area of ``GET /v1/ski/snow-summary``, by its identifier: how far down it comes, from 0 (bare) to
    1 (to the foot of its lifts), and its depth at the top, cm; an area the snow model does not say anything of is left out."""
    areas = body.get("areas") if isinstance(body, dict) else None
    snow: dict[str, tuple[float | None, int | None]] = {}
    for area in areas if isinstance(areas, list) else []:
        if not isinstance(area, dict) or not isinstance(area.get("id"), str) or area.get("snow_model_status") != "available":
            continue
        fill, top = area.get("snow_fill_ratio"), area.get("top_depth_cm")
        snow[area["id"]] = (
            min(1.0, max(0.0, fill)) if _number(fill) else None,
            round(top) if _number(top) and top >= 0 else None,
        )
    return snow


class BeachTides:
    """The answer of ``GET /v1/beaches/tides``: its curves (the turns of the sea, ``[minutes from start_utc, 1 high or 0 low, cm above the
    mean sea level]``) and the one of each beach, by its identifier; the beaches of lakes have none."""

    def __init__(self, start_utc: int, curves: list[Any], of: dict[str, int], attribution: str | None) -> None:
        self.start_utc, self.curves, self.of, self.attribution = start_utc, curves, of, attribution


def beach_tides(body: Any) -> BeachTides | None:
    """The tides of the beaches of an answer, read by the NAME of its fields; ``None`` for one that cannot be used."""
    if not isinstance(body, dict) or body.get("status") != "ok" or not _number(body.get("start_utc")):
        return None
    fields, curves, beaches = body.get("fields"), body.get("curves"), body.get("beaches")
    if not isinstance(fields, list) or not isinstance(curves, list) or not isinstance(beaches, list) or not {"place_id", "curve"} <= set(fields):
        return None
    at_id, at_curve = fields.index("place_id"), fields.index("curve")
    good = [isinstance(c, list) and all(isinstance(t, list) and len(t) >= 3 and all(_number(v) for v in t[:3]) for t in c) for c in curves]
    of: dict[str, int] = {}
    for row in beaches:
        if not isinstance(row, list) or len(row) <= max(at_id, at_curve):
            continue
        ident, curve = row[at_id], row[at_curve]
        if isinstance(ident, str) and isinstance(curve, int) and not isinstance(curve, bool) and 0 <= curve < len(curves) and good[curve]:
            of[ident] = curve
    credit = body.get("attribution")
    return BeachTides(round(body["start_utc"]), curves, of, credit if isinstance(credit, str) and credit else None)


def spread_places(found: list[list[Any]], box: tuple[float, float, float, float], limit: int) -> list[list[Any]]:
    """``limit`` of these places of a box (``PLACE_FIELDS``) spread over it, in their order: the box cut in about ``limit``
    squares, the first place of each square, then the second, and so on. The API lists them by kind then by identifier, so its
    first ``limit`` left a whole side of a region out (the end of the alphabet: half of Brittany)."""
    if len(found) <= limit:
        return found
    west, south, east, north = box
    width = east - west if west <= east else east - west + 360  # a box across the antimeridian has its west east of its east
    side = math.sqrt(max(width * (north - south), 1e-12) / limit)
    squares: dict[tuple[int, int], list[int]] = {}
    for i, place in enumerate(found):
        squares.setdefault((int((place[2] - south) // side), int(((place[3] - west) % 360) // side)), []).append(i)
    rows = [squares[key] for key in sorted(squares)]
    chosen: list[int] = []
    depth = 0
    while len(chosen) < limit:
        layer = [row[depth] for row in rows if depth < len(row)]
        need = limit - len(chosen)
        if len(layer) > need:  # the last one, taken evenly over the squares rather than from the first ones (the south-west)
            layer = [layer[(2 * j + 1) * len(layer) // (2 * need)] for j in range(need)]
        chosen.extend(layer)
        depth += 1
    return [found[i] for i in sorted(chosen)]


def _in_box(lat: float, lon: float, box: tuple[float, float, float, float]) -> bool:
    """Whether a position is in a box ``west, south, east, north`` (one across the antimeridian has its west east of its east)."""
    west, south, east, north = box
    return south <= lat <= north and (west <= lon <= east if west <= east else lon >= west or lon <= east)


class _Asked:
    """An answer about every place of a kind: how it is read (``True`` once held), when it was last asked (monotonic) and whether that
    failed."""

    def __init__(self, read: Callable[[], Coroutine[Any, Any, bool]]) -> None:
        self.read = read
        self.asked: float | None = None
        self.failed = self.held = False
        self.lock = asyncio.Lock()
        self.again: Any = None


class TownsReader:
    """The towns' weather of one instance, for every screen of Home Assistant."""

    def __init__(
        self,
        client: VigieClient,
        clock: Callable[[], float] = time.monotonic,
        *,
        kept: Kept | None = None,
        spawn: Callable[[Coroutine[Any, Any, None]], Any] | None = None,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self._client = client
        self._clock = clock
        self._wall = wall  # the time of the disk, where a monotonic clock means nothing after a restart
        self._kept = kept
        self._loaded = kept is None
        self._spawn = spawn  # without it (the unit tests), a cell past its time always waits for its request
        self._again: Any = None  # the read in the background, while it runs
        self._cells: dict[tuple[float, float], tuple[float, dict[str, Any] | None, float]] = {}  # cell: read at, weather, asked at
        self._sent: deque[float] = deque()  # the requests of the last hour
        self._pace = -math.inf  # when the requests sent are all made up for, at one every EACH_S
        self._retry: dict[tuple[float, float], float] = {}  # a cell that could not be read: not asked again before
        self._not_before = 0.0
        self._lock = asyncio.Lock()  # two screens asking at once: one request, the second reads what it brought
        self.attribution: str | None = None
        # The summary of the towns (the moment "now"): its rows by cell, its tag, when it was last asked (monotonic) and whether that failed.
        self._summary: dict[tuple[float, float], dict[str, Any]] = {}
        self._summary_etag: str | None = None
        self._summary_tag = ""  # which answer the rows held come from, for a card that holds them too (``everywhere``)
        self._summary_asked: float | None = None
        self._summary_failed = False
        self._summary_not_before = 0.0
        # The summary asked once for every caller: the towns of a screen, under ``_lock`` (their /v1/points), and the places of a
        # box, which do not wait for /v1/points.
        self._summary_lock = asyncio.Lock()
        self._summary_again: Any = None
        self.summary_attribution: str | None = None
        self._places: list[list[Any]] = []  # the beaches and the ski areas of the last answer that had them (``summary_places``)
        # The size and the snow of the ski areas, and the tides of the beaches, each with when it is asked again.
        self._sizes: dict[str, tuple[int | None, int | None]] = {}
        self._snow: dict[str, tuple[float | None, int | None]] = {}
        self._snow_attribution: str | None = None
        self._snow_day: str | None = None
        self._tides: BeachTides | None = None
        self._areas_ask = _Asked(self._read_areas)
        self._tides_ask = _Asked(self._read_tides)

    def _due_in(self, cell: tuple[float, float], now: float) -> float:
        """Seconds before a cell is to be read again (0 or less: now)."""
        known = self._cells.get(cell)
        due = 0.0 if known is None else known[0] + (FRESH_S if known[1] is not None else RETRY_S) - now
        return max(due, self._retry[cell] - now) if cell in self._retry else due

    def _wait(self, now: float) -> float:
        """Seconds before the next request may go."""
        while self._sent and now - self._sent[0] >= 3600:
            self._sent.popleft()
        wait = max(self._not_before, self._pace - (BURST - 1) * EACH_S) - now
        if len(self._sent) >= PER_HOUR:
            wait = max(wait, self._sent[0] + 3600 - now)
        return max(0.0, wait)

    def _forget(self, now: float) -> None:
        old = [cell for cell, (_, _, asked) in self._cells.items() if now - asked > KEPT_S]
        for cell in old:
            del self._cells[cell]
        if len(self._cells) > MAX_CELLS:
            for cell, _ in sorted(self._cells.items(), key=lambda kv: kv[1][2])[: len(self._cells) - MAX_CELLS]:
                del self._cells[cell]
        self._retry = {cell: at for cell, at in self._retry.items() if at > now and cell in self._cells}

    async def read(self, positions: list[tuple[float, float]], *, summary: bool = False) -> dict[str, Any]:
        """The weather of the cells of these positions (40 at most), in their order: what is kept, after one request for the
        missing or old ones when the pace allows it. ``retry_s``: when to ask again, the soonest a cell of these is to be read
        again and the pace allows it; ``paused``: one is missing or old and the hour's share is used up. A town with a
        ``weather`` also has ``age_s``, how long ago it was read (a cell kept, from the disk too, is served at once and read
        again behind): the card draws "now" from a reading in full only while it is fresh, else from the summary's row.

        With ``summary``, for the moment "now" of the card: each town also has ``now``, the row of the summary of its cell (``None``
        when the summary does not hold it), and a cell the summary holds is not read through ``/v1/points``; its ``weather`` is
        then given only while it is fresh (read less than ``FRESH_S`` ago), else ``None``. ``retry_s`` counts the summary's own
        time for those cells."""
        cells = list(dict.fromkeys(cell_of(lat, lon) for lat, lon in positions))[:PER_REQUEST]
        async with self._lock:
            if not self._loaded:
                await self._load()
            if summary:
                await self._ask_summary()
            rows = self._rows(cells) if summary else {}
            now = self._clock()
            for cell in cells:
                if cell in rows and cell not in self._cells:
                    continue  # drawn from the summary, never read here: nothing to keep
                read_at, weather, _ = self._cells.get(cell, (-1e9, None, now))
                if weather is not None and now - read_at > KEPT_S:  # hours without a screen, or without an answer: not the weather of now
                    read_at, weather = -1e9, None
                self._cells[cell] = (read_at, weather, now)
            due = [cell for cell in cells if cell not in rows and self._due_in(cell, now) <= 0]
            if due and self._wait(now) == 0:
                if self._spawn is not None and all(self._cells[cell][1] is not None for cell in due):
                    # Every one of them has a reading, only older than its time: served now, read again behind.
                    if self._again is None or self._again.done():
                        self._again = self._spawn(self._read_again(due))
                else:
                    await self._fetch(due, now)
            now = self._clock()
            self._forget(now)
            if summary:
                # Read again after the wait for /v1/points: the summary read behind may have been replaced meanwhile (an answer the API
                # says cannot be used drops its rows), and two screens must not draw two summaries.
                rows = self._rows(cells)
            rest = [cell for cell in cells if cell not in rows]
            soonest = min((self._due_in(cell, now) for cell in rest), default=math.inf)
            retry = max(soonest, self._wait(now)) if rest else math.inf
            if rows or (summary and (self._summary_failed or not self._summary)):
                retry = min(retry, self._summary_due_in(now))  # a summary that failed is asked again after its minute
            towns: list[dict[str, Any]] = []
            for lat, lon in cells:
                read_at, weather, _ = self._cells.get((lat, lon), (0, None, 0))
                town: dict[str, Any] = {"lat": lat, "lon": lon, "weather": weather}
                if summary:
                    town["now"] = row = rows.get((lat, lon))
                    if row is not None and (weather is None or now - read_at >= FRESH_S):
                        town["weather"] = None  # beside the summary's row, only a forecast still fresh: an older one would draw an older "now"
                if town["weather"] is not None:
                    town["age_s"] = max(0, round(now - read_at))
                towns.append(town)
        # The credit of what is drawn: the summary's for its rows, the one of /v1/points (PIAF's nowcast, say) for a forecast read in full.
        credits = [self.summary_attribution] if rows else []
        if not rows or not self.summary_attribution or any(t["weather"] is not None for t in towns):
            credits.append(self.attribution)
        return {
            "towns": towns,
            "attribution": join_credits(*credits),
            "retry_s": max(1, round(retry)),
            "paused": soonest <= 0 and len(self._sent) >= PER_HOUR,
        }

    async def everywhere(self, have: str | None = None) -> dict[str, Any]:
        """Every row of the summary, for the moment "now" of a card that keeps them all: ``rows``, each as ``fields`` names it, those
        read less than ``SUMMARY_MAX_AGE_S`` ago; ``None`` when the card already holds those of this answer (``have``, the ``tag`` it was
        given with them). Read as for ``read(..., summary=True)``: waited for the first time, then behind. ``retry_s``: when to ask again,
        in a few seconds while a newer one is being read behind."""
        await self._ask_summary()
        same = bool(self._summary) and have == self._summary_tag
        rows = None if same else [[*cell, *row.values()] for cell, row in self._rows(list(self._summary)).items()]
        return {
            "tag": self._summary_tag,
            "fields": list(EVERYWHERE_FIELDS),
            "rows": rows,
            "attribution": self.summary_attribution,
            "retry_s": SUMMARY_BEHIND_S if self._summary_again is not None and not self._summary_again.done() else max(1, round(self._summary_due_in(self._clock()))),
        }

    async def places(self, box: tuple[float, float, float, float], kinds: tuple[str, ...] = PLACE_KINDS, limit: int = PLACES_PER_ASK) -> dict[str, Any]:
        """The beaches and the ski areas of the summary in a box ``west, south, east, north`` of the Map page, of these kinds, in the
        order of the answer (the API lists the ski areas, then the beaches), ``limit`` at most (``count``: how many the box holds;
        more than ``limit``, that many spread over the box, ``spread_places``). They come with the summary, asked as for the moment "now" (waited for the
        first time, read again behind after its time): no request of their own, and never behind the /v1/points of a screen.
        A ski area comes with its size and its snow, a beach with its tide (``_ask_marks``: one request every 3 hours for all of each
        kind), and the biggest ski areas come first (``_bigger_first``), so that a box spread keeps the biggest of each of its squares.
        ``tides``: the curves of the beaches given, which name them, an empty list when none of them is by the sea, ``None`` when
        the tides are not known; ``snow_day``: the day of the snow model, which can stop for days; ``attribution``: who the snow and
        the tides given come from.
        ``retry_s``: when none is held because the summary could not be read yet, when to ask again; ``None`` otherwise.
        ``refresh_s``: when to ask again for the snow and the tides, which change while a box does not."""
        await self._ask_summary(until_held=True)
        asks = [ask for kind, ask in (("ski_area", self._areas_ask), ("beach", self._tides_ask)) if kind in kinds]
        await asyncio.gather(*(self._ask_marks(ask) for ask in asks))
        found = sorted((place for place in self._places if place[4] in kinds and _in_box(place[2], place[3], box)), key=self._bigger_first)
        retry = None
        if not self._places and self._summary_failed:
            retry = max(1, round(self._summary_due_in(self._clock())))
        given: list[list[Any]] = []
        curves: dict[int, int] = {}  # the curves of the beaches given, in the order they are first named
        for place in spread_places(found, box, limit):
            if place[4] == "ski_area":
                given.append([*place, *self._sizes.get(place[0], (None, None)), *self._snow.get(place[0], (None, None)), None])
                continue
            curve = self._tides.of.get(place[0]) if self._tides is not None else None
            given.append([*place, None, None, None, None, None if curve is None else curves.setdefault(curve, len(curves))])
        tides = {"start_utc": self._tides.start_utc, "curves": [self._tides.curves[i] for i in curves]} if self._tides is not None and "beach" in kinds else None
        snow = any(p[7] is not None or p[8] is not None for p in given)
        credits = [self._snow_attribution] if snow else []
        if curves and self._tides is not None:
            credits.append(self._tides.attribution)
        return {
            "fields": list(PLACE_FIELDS),
            "places": given,
            "count": len(found),
            "tides": tides,
            "snow_day": self._snow_day if snow else None,
            "attribution": join_credits(*credits),
            "retry_s": retry,
            "refresh_s": MARKS_RETRY_S if any(ask.failed for ask in asks) else MARKS_FRESH_S,
        }

    def _bigger_first(self, place: list[Any]) -> tuple[Any, ...]:
        """The ski areas first, the most lifts, then the biggest drop, then by name (the card's order, vigie-web ``byImportance``),
        then the beaches in the order of the answer (a sort that keeps it)."""
        if place[4] != "ski_area":
            return (1,)
        lifts, drop = self._sizes.get(place[0], (None, None))
        return (0, -(lifts if lifts is not None else -1), -(drop if drop is not None else -1), place[1])

    async def _ask_marks(self, ask: _Asked) -> None:
        """An answer about every ski area or every beach, asked when the one held is older than 3 hours: waited for while none is
        held (the first time, and every 5 minutes while it cannot be read), read again behind afterwards, the one held given
        meanwhile."""
        async with ask.lock:
            now = self._clock()
            if ask.asked is not None and now < ask.asked + (MARKS_RETRY_S if ask.failed else MARKS_FRESH_S):
                return
            ask.asked = now
            if not ask.held or self._spawn is None:
                await self._read_marks(ask)
            elif ask.again is None or ask.again.done():
                ask.again = self._spawn(self._read_marks(ask))

    async def _read_marks(self, ask: _Asked) -> None:
        ask.failed = True  # until it is read: a read cut short (the card gone meanwhile) is asked again 5 minutes later
        try:
            read = await ask.read()
        except VigieError:  # an instance before the route (404) or that does not answer: the places go without it
            return
        if read:  # one that could not be used leaves the one held
            ask.held, ask.failed = True, False

    async def _read_areas(self) -> bool:
        body = await self._client.ski_snow_summary()
        sizes = ski_area_sizes(body)
        if sizes is None:
            return False
        credit = body.get("attribution")
        self._sizes, self._snow = sizes, ski_area_snow(body)
        self._snow_attribution = credit if isinstance(credit, str) and credit else None
        day = body.get("model_date")
        self._snow_day = day if isinstance(day, str) and day else None
        return True

    async def _read_tides(self) -> bool:
        tides = beach_tides(await self._client.beach_tides())
        if tides is None:
            return False
        self._tides = tides
        return True

    def _summary_due_in(self, now: float) -> float:
        """Seconds before the summary is to be asked again (0 or less: now)."""
        if self._summary_asked is None:
            return 0.0
        gap = SUMMARY_RETRY_S if self._summary_failed else SUMMARY_FRESH_S
        return max(self._summary_asked + gap, self._summary_not_before) - now

    async def _ask_summary(self, *, until_held: bool = False) -> None:
        """The summary, asked when the one held is older than its time: waited for the first time (nothing to draw "now"
        without it), read again behind afterwards, what is held being served meanwhile. Waited for too when every row held is too
        old to draw (no screen asked for two hours): served empty, it sent the towns of the view through /v1/points, one by one,
        which takes seconds, and the card came back for it 5 s later. ``until_held`` (the places of a box, which do not age):
        waited for only while no place is held, after a first one that could not be read too (else the card would get none a second
        time though the API answers again). The towns of a screen, which are read through /v1/points without it, never wait
        behind such a read once one has failed: they hold ``_lock``, the other screens behind them."""
        if not until_held and self._summary_failed and self._summary_lock.locked():
            return
        if until_held and self._places and self._summary_lock.locked():
            return  # the towns of another screen wait for it: the places held do not
        async with self._summary_lock:
            now = self._clock()
            past = not until_held and bool(self._summary) and not self._summary_failed and not self._rows(list(self._summary))
            again = self._summary_again
            if self._summary_due_in(now) > 0:
                if past and again is not None and not again.done():
                    await asyncio.wait({again})  # the places of the box asked for it first, behind: the towns wait for that one
                return
            wait = self._summary_asked is None or past or (until_held and not self._places)
            self._summary_asked = now
            if wait or self._spawn is None:
                await self._read_summary(now)
            elif self._summary_again is None or self._summary_again.done():
                self._summary_again = self._spawn(self._read_summary(now))

    async def _read_summary(self, now: float) -> None:
        try:
            body, etag = await self._client.towns_weather(self._summary_etag)
        except VigieRateLimitedError as err:
            self._summary_failed = True
            self._summary_not_before = self._clock() + max(SUMMARY_RETRY_S, err.retry_after_s or 60)
            return
        except VigieError:
            self._summary_failed = True  # what was read stays served, row by row, until its rows are too old
            return
        self._summary_failed = False
        if body is None:  # 304: the one held is still the API's (under the tag it gave again, if it gave one)
            if etag and self._summary:
                self._summary_etag = etag
            return
        places = summary_places(body)
        if places is not None:
            self._places = places  # an answer without the columns (an API before them) leaves the ones held
        rows = summary_rows(body)
        self._summary = rows or {}  # an answer the API says cannot be used is dropped at once: those cells are read as before
        self._summary_etag = etag if rows else None
        self._summary_tag = etag or f"{self._wall():.3f}"
        credit = body.get("attribution") if isinstance(body, dict) else None
        self.summary_attribution = credit if isinstance(credit, str) and rows else None

    def _rows(self, cells: list[tuple[float, float]]) -> dict[tuple[float, float], dict[str, Any]]:
        """The rows of the summary for these cells, those read less than ``SUMMARY_MAX_AGE_S`` ago."""
        wall = self._wall()
        return {
            cell: row
            for cell in cells
            if (row := self._summary.get(cell)) is not None and wall - row["time_utc"] <= SUMMARY_MAX_AGE_S
        }

    async def _read_again(self, cells: list[tuple[float, float]]) -> None:
        async with self._lock:
            now = self._clock()
            due = [cell for cell in cells if self._due_in(cell, now) <= 0]
            if due and self._wait(now) == 0:
                await self._fetch(due, now)

    async def _load(self) -> None:
        """What the disk kept, once (``{"attribution", "cells": [[lat, lon, read_utc, weather], ...]}``)."""
        self._loaded = True
        stored = await self._kept.async_load() if self._kept is not None else {}
        if isinstance(stored.get("attribution"), str) and self.attribution is None:
            self.attribution = stored["attribution"]
        self.seed(stored.get("cells") or [])

    def seed(self, cells: Any) -> int:
        """Readings the reader did not make itself, ``[lat, lon, read_utc, weather]`` each (``weather`` as ``town_weather``
        gives it): what the disk kept, and the place where a snapshot of the towns made by the instance could be given. Each
        takes the age it has; one older than ``KEPT_S``, from the future, unreadable, or of a cell already read is left out.
        Returns how many were taken."""
        now, wall, taken = self._clock(), self._wall(), 0
        for item in cells if isinstance(cells, list) else []:
            if not (isinstance(item, list) and len(item) == 4 and isinstance(item[3], dict)):
                continue
            lat, lon, read_utc, weather = item
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon, read_utc)):
                continue
            age, cell = wall - read_utc, (float(lat), float(lon))
            if 0 <= age < KEPT_S and cell not in self._cells:
                self._cells[cell] = (now - age, weather, now)
                taken += 1
        return taken

    def _kept_data(self) -> dict[str, Any]:
        now, wall = self._clock(), self._wall()
        return {
            "attribution": self.attribution,
            "cells": [[lat, lon, int(wall - (now - read_at)), weather] for (lat, lon), (read_at, weather, _) in self._cells.items() if weather is not None],
        }

    async def _fetch(self, due: list[tuple[float, float]], now: float) -> None:
        self._sent.append(now)
        self._pace = max(self._pace, now) + EACH_S
        try:
            answer = await self._client.points(due, hours=HOURS, days=DAYS)
        except VigieRateLimitedError as err:
            self._not_before = self._clock() + max(GAP_S, err.retry_after_s or 60)
            return
        except VigieError as err:
            if err.retry_after_s is not None:  # a 503 that says when to come back: nothing is sent, nor counted, until then
                self._not_before = self._clock() + max(GAP_S, err.retry_after_s)
            for cell in due:  # what was read before stays shown, at its age; asked again after a minute
                self._retry[cell] = now + RETRY_S
            return
        places = answer.get("places") if isinstance(answer, dict) else None
        places = places if isinstance(places, list) else []
        if isinstance(answer, dict) and isinstance(answer.get("attribution"), str):
            self.attribution = answer["attribution"]
        for i, cell in enumerate(due):
            weather = town_weather(places[i]) if i < len(places) else None
            self._cells[cell] = (now, weather, self._cells[cell][2])
            self._retry.pop(cell, None)
        if self._kept is not None:
            self._kept.save(self._kept_data)


@callback
def towns_reader(hass: HomeAssistant, client: VigieClient) -> TownsReader:
    """The one reader of an instance, shared by its entries (the limit of the public server is per address, not per entry)."""
    readers: dict[str, TownsReader] = hass.data.setdefault(DATA_TOWNS, {})
    reader = readers.get(client.base_url)
    if reader is None:
        reader = readers[client.base_url] = TownsReader(
            client,
            kept=Kept(hass, towns_key(client.base_url)),
            spawn=lambda job: hass.async_create_background_task(job, f"{DOMAIN} towns read"),
        )
    return reader
