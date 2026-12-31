"""The moment "now" of the card's Map page from the API's summary of the towns (``GET /v1/towns/weather``, ADR 0052 and 0089 of the
API), as the website draws it (vigie-web ``townsNow.ts``): one answer for the cells it holds, ``/v1/points`` only for the others.
Its beaches and ski areas are the places of the Map page; a ski area comes with its size (``GET /v1/ski/snow-summary``).

``townsweather_2026-12-19.json`` is a real answer of the public instance (2026-12-19 at 08:10 UTC), cut down to nine of its 3,832
rows: the five cells of ``points_basque_2026-11-28.json`` but one (43.5, -1.45 has no town of the list), two of them with two
towns, and Paris, Lyon and Tokyo. ``skisnowsummary_2026-12-19.json`` is a real answer of the public instance too (2026-12-19 at
20:18 UTC), cut down to six of its 2,339 ski areas: Abriès, four of Chamonix and Céüse, whose drop is unknown."""

from __future__ import annotations

import asyncio
import copy
import time
from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie.api import VigieClient, VigieConnectionError, VigieNotFoundError, VigieRateLimitedError
from custom_components.vigie.towns import (
    FRESH_S,
    GAP_S,
    MARKS_FRESH_S,
    MARKS_RETRY_S,
    PLACES_PER_ASK,
    SUMMARY_BEHIND_S,
    SUMMARY_FRESH_S,
    SUMMARY_MAX_AGE_S,
    SUMMARY_RETRY_S,
    TownsReader,
    beach_tides,
    join_credits,
    ski_area_sizes,
    ski_area_snow,
    summary_places,
    summary_rows,
)

from .conftest import recorded, setup_entry
from .payloads import URL
from .test_towns import CELLS, POINTS, Clock, FakeClient

SUMMARY = recorded("townsweather_2026-12-19.json")
SIZES = recorded("skisnowsummary_2026-12-19.json")
# ``GET /v1/beaches/tides`` as the API answers it, three beaches: one with the second curve, one of a lake, one the summary has not.
CURVES = [[[-20, 0, -180], [360, 1, 200], [730, 0, -190]], [[-100, 0, -310], [270, 1, 330], [640, 0, -300]]]
TIDES = {
    "status": "ok",
    "start_utc": 1797660000,
    "end_utc": 1797660000 + 54 * 3600,
    "count": 3,
    "curves": CURVES,
    "fields": ["place_id", "lat", "lon", "curve"],
    "beaches": [["beach-aber-ar-biliou-73d0", 48.684, -3.925, 1], ["beach-lac", 45.8, 6.1, None], ["beach-ailleurs", 46.0, -1.4, 0]],
    "attribution": "Tide: test.",
}
READ_UTC = SUMMARY["generated_utc"]  # 2026-12-19 at 08:10:27 UTC; its rows were read at 08:00 UTC
IN_SUMMARY = [cell for cell in CELLS if cell != (43.5, -1.45)]
BIARRITZ, BAYONNE = (43.5, -1.55), (43.5, -1.5)
TAG = '"bf0b97ead1133d5fa19d4dd9de8e8f09-gzip"'


class SummaryClient(FakeClient):
    """``/v1/points`` as ``FakeClient``, and ``/v1/towns/weather`` with its tag: a 304 for the tag of the answer served."""

    def __init__(self) -> None:
        super().__init__()
        self.summary: Any = copy.deepcopy(SUMMARY)
        self.tag = TAG
        self.summary_asked: list[str | None] = []
        self.summary_error: Exception | None = None
        self.renamed: str | None = None  # the tag a 304 gives back, when the API renames the same answer
        self.gate: asyncio.Event | None = None  # /v1/points held until it is set
        self.waiting = False
        self.summary_gate: asyncio.Event | None = None  # /v1/towns/weather held until it is set
        self.sizes: Any = copy.deepcopy(SIZES)
        self.sizes_asked = 0
        self.sizes_error: Exception | None = None
        self.sizes_gate: asyncio.Event | None = None  # /v1/ski/snow-summary held until it is set
        self.tides: Any = copy.deepcopy(TIDES)
        self.tides_asked = 0
        self.tides_error: Exception | None = None

    async def points(self, places: list[tuple[float, float]], *, hours: int, days: int) -> Any:
        if self.gate is not None:
            self.waiting = True
            await self.gate.wait()
        return await super().points(places, hours=hours, days=days)

    async def towns_weather(self, etag: str | None = None) -> tuple[Any, str | None]:
        self.summary_asked.append(etag)
        await asyncio.sleep(0)
        if self.summary_gate is not None:
            await self.summary_gate.wait()
        if self.summary_error:
            raise self.summary_error
        if etag is not None and etag == self.tag:
            return None, self.renamed or etag
        return copy.deepcopy(self.summary), self.tag

    async def beach_tides(self) -> Any:
        self.tides_asked += 1
        await asyncio.sleep(0)
        if self.tides_error:
            raise self.tides_error
        return copy.deepcopy(self.tides)

    async def ski_snow_summary(self) -> Any:
        self.sizes_asked += 1
        await asyncio.sleep(0)
        if self.sizes_gate is not None:
            await self.sizes_gate.wait()
        if self.sizes_error:
            raise self.sizes_error
        return copy.deepcopy(self.sizes)


class Wall:
    def __init__(self) -> None:
        self.now = READ_UTC + 60.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def reader() -> tuple[TownsReader, SummaryClient, Clock, Wall]:
    client, clock, wall = SummaryClient(), Clock(), Wall()
    return TownsReader(client, clock, wall=wall), client, clock, wall  # type: ignore[arg-type]


def test_a_row_of_the_summary_is_what_a_pill_draws_by_the_name_of_its_fields() -> None:
    rows = summary_rows(SUMMARY)
    assert rows is not None
    assert set(rows) == {*IN_SUMMARY, (48.85, 2.35), (45.75, 4.85), (35.7, 139.75)}  # 9 towns, 7 cells
    assert rows[BIARRITZ] == {
        "time_utc": 1797667200, "temp_c": 15.5, "weather_code": 3, "is_day": True, "wind_kmh": 30.8, "wind_deg": 203,
        "gust_kmh": 60.5, "rain_3h_mm": 11.2,
    }
    assert rows[BAYONNE]["temp_c"] == 15.3 and rows[BAYONNE]["rain_3h_mm"] == 10.9  # Bayonne before Anglet, the most populated first
    # read by the name of a field, never by its place: the same rows with the columns in another order and one more at the end
    fields = SUMMARY["fields"]
    order = list(reversed(range(len(fields))))
    moved = {**SUMMARY, "fields": [fields[i] for i in order] + ["new"], "towns": [[row[i] for i in order] + [1] for row in SUMMARY["towns"]]}
    assert summary_rows(moved) == rows


def test_the_beaches_and_ski_areas_after_the_towns_add_their_cells_and_take_none_from_a_town() -> None:
    # The list as vigie-api#341 makes it: two columns more at the end (`kind`, `place_id`), the towns first, then the ski areas
    # and the beaches. The card draws the towns of its background, so a row is the weather of its cell whatever its kind: a beach
    # alone in its cell gives that cell, one in the cell of a town leaves the town's row.
    f = {name: i for i, name in enumerate(SUMMARY["fields"])}
    towns = [[*row, "town", None] for row in SUMMARY["towns"]]
    biarritz = next(row for row in towns if row[f["name"]] == "Biarritz")
    beach = [*biarritz]
    beach[f["id"]] = beach[-1] = "beach-test"
    beach[f["temp_c"]], beach[f["population"]], beach[-2] = 99.0, None, "beach"
    alone = [*beach]
    alone[f["id"]] = alone[-1] = "beach-alone"
    alone[f["grid_lat"]], alone[f["grid_lon"]] = 46.15, -1.35
    rows = summary_rows({**SUMMARY, "fields": [*SUMMARY["fields"], "kind", "place_id"], "towns": [*towns, beach, alone]})
    assert rows is not None and rows[BIARRITZ]["temp_c"] == 15.5  # the town's row, not the beach's
    assert rows[(46.15, -1.35)]["temp_c"] == 99.0 and len(rows) == 8


def with_places() -> dict[str, Any]:
    """The recorded answer as vigie-api#341 makes it (`kind` and `place_id` at the end), with a ski area and two beaches after the
    towns, one of them in the cell of Biarritz, and a row of a beach without its identifier."""
    f = {name: i for i, name in enumerate(SUMMARY["fields"])}
    towns = [[*row, "town", None] for row in SUMMARY["towns"]]

    def place(ident: str | None, name: str, kind: str, at: tuple[float, float], node: tuple[float, float]) -> list[Any]:
        row = [*towns[0]]
        row[f["id"]], row[f["name"]], row[f["name_fr"]], row[f["country"]], row[f["population"]] = ident or "beach-x", name, None, "FR", None
        row[f["lat"]], row[f["lon"]], row[f["grid_lat"]], row[f["grid_lon"]] = *at, *node
        return [*row[:-2], kind, ident]

    return {
        **SUMMARY,
        "fields": [*SUMMARY["fields"], "kind", "place_id"],
        "towns": [
            *towns,
            place("ski-abries-ebfb", "Abriès", "ski_area", (44.8013, 6.9511), (44.8, 6.95)),
            place("beach-corsaires", "Plage des Corsaires", "beach", (43.4881, -1.5615), BIARRITZ),
            place("beach-aber-ar-biliou-73d0", "Aber ar Biliou", "beach", (48.6835, -3.9247), (48.7, -3.9)),
            place(None, "Sans identifiant", "beach", (47.0, -2.0), (47.0, -2.0)),
        ],
    }


PLACES = [
    ["ski-abries-ebfb", "Abriès", 44.8013, 6.9511, "ski_area"],
    ["beach-corsaires", "Plage des Corsaires", 43.4881, -1.5615, "beach"],
    ["beach-aber-ar-biliou-73d0", "Aber ar Biliou", 48.6835, -3.9247, "beach"],
]
BRITTANY, FRANCE = (-5.2, 47.2, -1.0, 48.9), (-5.5, 41.0, 10.0, 51.5)
FIELDS = ["id", "name", "lat", "lon", "kind", "lifts", "drop_m", "snow_fill", "snow_top_cm", "tide"]
# What the card gets of them: the ski area of Abriès with its 6 lifts, its 849 m of drop (1,550 to 2,399 m) and its snow down to the
# foot, 21 cm at the top; the beaches without, and the tide of Aber ar Biliou, whose curve is the first of the answer. The beach of
# the Corsaires has none here.
GIVEN = [[*PLACES[0], 6, 849, 1.0, 21, None], [*PLACES[1], None, None, None, None, None], [*PLACES[2], None, None, None, None, 0]]


def test_the_beaches_and_ski_areas_of_the_summary_are_its_places_with_their_identifier() -> None:
    # Drawn as towns on the Map page (the owner, 2026-12-19): the summary has them, the card gets them from it.
    body = with_places()
    assert summary_places(body) == PLACES
    assert summary_rows(body)[BIARRITZ]["temp_c"] == 15.5  # the weather of a beach in a town's cell is the town's row, as before
    assert summary_places({**body, "stale": True}) == PLACES  # where they stand does not change with the weather
    assert summary_places({**body, "towns": [*body["towns"], body["towns"][-2]]}) == PLACES  # a place given twice, kept once
    assert summary_places(SUMMARY) is None and summary_places({"towns": []}) is None  # an API before them, an unreadable answer


def test_the_places_are_read_by_the_name_of_their_fields_and_one_out_of_the_world_or_without_a_name_is_left_out() -> None:
    body = with_places()
    fields = body["fields"]
    order = list(reversed(range(len(fields))))
    moved = {**body, "fields": [fields[i] for i in order] + ["new"], "towns": [[row[i] for i in order] + [1] for row in body["towns"]]}
    assert summary_places(moved) == PLACES  # the columns in another order, one more at the end
    f = {name: i for i, name in enumerate(fields)}
    wrong = []
    for n, change in enumerate(({"lat": 91.0}, {"lon": -181.0}, {"lat": "48.6"}, {"lon": True}, {"name": ""}, {"name": None})):
        row = [*body["towns"][-2]]  # Aber ar Biliou
        row[f["place_id"]] = row[f["id"]] = f"beach-wrong-{n}"
        for name, value in change.items():
            row[f[name]] = value
        wrong.append(row)
    assert summary_places({**body, "towns": [*body["towns"], *wrong]}) == PLACES


async def test_the_places_of_a_box_come_with_the_summary_without_a_request_of_their_own(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall],
) -> None:
    towns, client, clock, _ = reader
    client.summary = with_places()
    got = await towns.places(BRITTANY)
    tides = {"start_utc": TIDES["start_utc"], "curves": [CURVES[1]]}  # the curves of the beaches given, no other
    assert got == {"fields": FIELDS, "places": [GIVEN[2]], "count": 1, "tides": tides, "snow_day": None, "attribution": "Tide: test.", "retry_s": None, "refresh_s": MARKS_FRESH_S}
    areas = await towns.places(FRANCE, ("ski_area",))
    assert areas["places"] == [GIVEN[0]] and areas["snow_day"] == (SIZES["model_date"] if GIVEN[0][7] is not None else None)
    some = await towns.places(FRANCE, limit=2)
    assert some["places"] == GIVEN[:2] and some["count"] == 3
    # One answer for the places and for "now": nothing asked again before its time, no /v1/points.
    await towns.read([BIARRITZ], summary=True)
    assert client.summary_asked == [None] and client.asked == []
    # After its time, a 304: the places held stay.
    clock.now += SUMMARY_FRESH_S
    assert (await towns.places(BRITTANY))["places"] == [GIVEN[2]] and client.summary_asked == [None, TAG]
    # An answer without the columns (an API before them) leaves the ones held.
    client.summary, client.tag = copy.deepcopy(SUMMARY), '"other"'
    clock.now += SUMMARY_FRESH_S
    assert (await towns.places(BRITTANY))["places"] == [GIVEN[2]] and len(client.summary_asked) == 3


def test_the_size_of_a_ski_area_is_its_lifts_and_its_drop_by_its_identifier() -> None:
    sizes = ski_area_sizes(SIZES)
    assert sizes == {
        "ski-abries-ebfb": (6, 849),
        "ski-aiguille-du-midi-chamonix-5b6c": (4, 2741),
        "ski-ceuse-6dc7": (0, None),  # no lift gives a height
        "ski-les-chosalets-chamonix-b35b": (1, 57),
        "ski-les-grands-montets-2b69": (7, 1523),
        "ski-les-houches-chamonix-5466": (14, 890),
    }
    wrong = [
        {"id": "a", "lifts": True, "foot_m": 2000, "top_m": 1500},  # a boolean, a top under its foot
        {"id": "b", "lifts": -1, "foot_m": None, "top_m": 1500},
        {"id": "", "lifts": 3},
        {"name": "no id", "lifts": 3},
        "not an area",
    ]
    assert ski_area_sizes({"areas": wrong}) == {"a": (None, None), "b": (None, None)}
    assert ski_area_sizes({"status": "ok"}) is None and ski_area_sizes(None) is None


async def test_the_ski_areas_come_with_their_size_read_every_3_hours_and_the_beaches_ask_none(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall],
) -> None:
    towns, client, clock, _ = reader
    client.summary = with_places()
    assert (await towns.places(BRITTANY, ("beach",)))["places"] == [GIVEN[2]] and client.sizes_asked == 0
    assert (await towns.places(FRANCE))["places"] == GIVEN and client.sizes_asked == 1
    clock.now += MARKS_FRESH_S - 1
    assert (await towns.places(FRANCE, ("ski_area",)))["places"] == [GIVEN[0]] and client.sizes_asked == 1
    # 3 hours after, asked again; one that cannot be read leaves the size held, and is asked again 5 minutes later.
    client.sizes_error = VigieConnectionError("down")
    clock.now += 1
    got = await towns.places(FRANCE, ("ski_area",))
    assert got["places"] == [GIVEN[0]] and got["retry_s"] is None and client.sizes_asked == 2
    clock.now += MARKS_RETRY_S - 1
    await towns.places(FRANCE, ("ski_area",))
    assert client.sizes_asked == 2
    client.sizes_error, client.sizes["areas"][0]["lifts"] = None, 7
    clock.now += 1
    assert (await towns.places(FRANCE, ("ski_area",)))["places"] == [[*PLACES[0], 7, *GIVEN[0][6:]]] and client.sizes_asked == 3


def test_the_snow_of_a_ski_area_is_unknown_where_the_model_does_not_say_never_none() -> None:
    snow = ski_area_snow(SIZES)
    assert snow["ski-les-grands-montets-2b69"] == (1.0, 169) and "ski-ceuse-6dc7" not in snow  # outside the massifs of the model
    odd = {"id": "a", "snow_model_status": "available", "snow_fill_ratio": 1.4, "top_depth_cm": None}
    assert ski_area_snow({"areas": [odd, {**odd, "id": None}, "x"]}) == {"a": (1.0, None)} and ski_area_snow(None) == {}


def test_the_tides_of_the_beaches_are_read_by_the_name_of_their_fields() -> None:
    tides = beach_tides(TIDES)
    assert tides is not None and tides.of == {"beach-aber-ar-biliou-73d0": 1, "beach-ailleurs": 0} and tides.start_utc == TIDES["start_utc"]
    moved = {**TIDES, "fields": ["curve", "new", "place_id"], "beaches": [[1, 0, "a"], [2, 0, "no such curve"], [True, 0, "b"], [0], "x"]}
    assert getattr(beach_tides(moved), "of", None) == {"a": 1}
    assert getattr(beach_tides({**TIDES, "curves": [[[0, 1]], CURVES[1]]}), "of", None) == {"beach-aber-ar-biliou-73d0": 1}  # a turn cut short
    for wrong in (None, {**TIDES, "status": "off"}, {**TIDES, "start_utc": None}, {**TIDES, "fields": ["curve"]}, {**TIDES, "beaches": None}):
        assert beach_tides(wrong) is None


async def test_the_tides_are_read_every_3_hours_and_an_older_instance_gives_the_beaches_without(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall],
) -> None:
    towns, client, clock, _ = reader
    client.summary, client.tides_error = with_places(), VigieNotFoundError("too old")
    got = await towns.places(BRITTANY, ("beach",))
    assert got["places"] == [[*PLACES[2], None, None, None, None, None]] and got["tides"] is None and got["attribution"] is None
    assert got["retry_s"] is None and got["refresh_s"] == MARKS_RETRY_S and client.sizes_asked == 0
    client.tides_error = None
    clock.now += MARKS_RETRY_S
    got = await towns.places(BRITTANY, ("beach",))
    assert got["places"] == [GIVEN[2]] and got["refresh_s"] == MARKS_FRESH_S and client.tides_asked == 2
    clock.now += MARKS_FRESH_S - 1
    await towns.places(BRITTANY)
    assert client.tides_asked == 2
    # An answer that cannot be used leaves the one held.
    client.tides = {"status": "off"}
    clock.now += 1
    got = await towns.places(BRITTANY, ("beach",))
    assert got["places"] == [GIVEN[2]] and got["refresh_s"] == MARKS_RETRY_S and client.tides_asked == 3
    assert (await towns.places(FRANCE, ("ski_area",)))["tides"] is None and client.tides_asked == 3


async def test_ski_areas_without_their_size_are_given_and_it_is_asked_again_5_minutes_later_behind_once_held() -> None:
    # An instance before the route (404), or one that does not answer: the ski areas come without their size (the card then ranks
    # them by name), with no `retry_s`, which would keep the card from asking another box meanwhile; the next ask 5 minutes later
    # reads it. Held, it is read again behind (`spawn`): the places of a box never wait for it.
    client, clock, wall = SummaryClient(), Clock(), Wall()
    jobs: list[Any] = []
    towns = TownsReader(client, clock, wall=wall, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    client.summary, client.sizes_error = with_places(), VigieNotFoundError("too old")
    got = await towns.places(FRANCE)
    assert got["places"] == [[*PLACES[0], None, None, None, None, None], *GIVEN[1:]] and got["retry_s"] is None
    client.sizes_error = None
    clock.now += MARKS_RETRY_S - 1
    assert (await towns.places(FRANCE))["places"][0] == [*PLACES[0], None, None, None, None, None] and client.sizes_asked == 1
    clock.now += 1
    got = await towns.places(FRANCE)
    assert got["places"] == GIVEN and got["retry_s"] is None and client.sizes_asked == 2  # waited for: none held
    await asyncio.gather(*jobs)  # the summary, read again behind meanwhile (its own time)
    client.sizes_gate = asyncio.Event()
    clock.now += MARKS_FRESH_S
    got = await asyncio.wait_for(towns.places(FRANCE), 1)  # held: read behind, the one held given meanwhile
    assert got["places"] == GIVEN and not client.sizes_gate.is_set()
    client.sizes_error = VigieConnectionError("down")
    client.sizes_gate.set()
    await asyncio.gather(*jobs)
    assert client.sizes_asked == 3 and (await towns.places(FRANCE))["places"] == GIVEN  # kept when that read fails


async def test_a_read_of_the_size_cut_short_is_asked_again_5_minutes_later(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    # The card gone while the first size was read (its ask cancelled): asked again 5 minutes later, not 3 hours.
    towns, client, clock, _ = reader
    client.summary, client.sizes_gate = with_places(), asyncio.Event()
    ask = asyncio.ensure_future(towns.places(FRANCE))
    while client.sizes_asked < 1:
        await asyncio.sleep(0)
    ask.cancel()
    with pytest.raises(asyncio.CancelledError):
        await ask
    client.sizes_gate = None
    clock.now += MARKS_RETRY_S
    assert (await towns.places(FRANCE))["places"] == GIVEN and client.sizes_asked == 2


def test_a_box_spread_keeps_the_biggest_ski_area_of_each_of_its_squares() -> None:
    # More places than one answer gives: the biggest ski areas come first, so the one kept in a square is the biggest.
    towns = TownsReader(SummaryClient())  # type: ignore[arg-type]
    towns._places = [
        ["ski-les-chosalets-chamonix-b35b", "Les Chosalets (Chamonix)", 45.95, 6.95, "ski_area"],
        ["ski-les-grands-montets-2b69", "Les Grands Montets", 45.951, 6.951, "ski_area"],
        ["ski-ceuse-6dc7", "Céüse", 44.5, 5.9, "ski_area"],
        ["beach-x", "Plage", 45.952, 6.952, "beach"],
    ]
    towns._sizes = ski_area_sizes(SIZES) or {}
    towns._summary_asked = towns._areas_ask.asked = towns._tides_ask.asked = 0.0
    got = asyncio.run(towns.places((5.5, 44.0, 7.5, 46.5), limit=2))  # two squares: Céüse alone, the three of Chamonix
    assert [place[0] for place in got["places"]] == ["ski-les-grands-montets-2b69", "ski-ceuse-6dc7"] and got["count"] == 4


async def test_the_places_never_wait_for_the_points_of_a_screen(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    # A screen reads a cell the summary does not hold (/v1/points, held here); the places of a box moved meanwhile come at once.
    towns, client, _, _ = reader
    client.summary, client.gate = with_places(), asyncio.Event()
    screen = asyncio.ensure_future(towns.read([(43.5, -1.45)], summary=True))
    while not client.waiting:
        await asyncio.sleep(0)
    got = await asyncio.wait_for(towns.places(BRITTANY), 1)
    assert got["places"] == [GIVEN[2]] and client.summary_asked == [None] and not screen.done()
    client.gate.set()
    assert (await screen)["towns"][0]["weather"] is not None


async def test_a_summary_that_fails_says_when_to_ask_the_places_again_and_keeps_those_read(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall],
) -> None:
    towns, client, clock, _ = reader
    client.summary, client.summary_error = with_places(), VigieConnectionError("down")
    none = {"start_utc": TIDES["start_utc"], "curves": []}  # the tides are known, and no beach is given
    nothing = {"fields": FIELDS, "places": [], "count": 0, "tides": none, "snow_day": None, "attribution": None, "refresh_s": MARKS_FRESH_S}
    assert await towns.places(BRITTANY) == {**nothing, "retry_s": SUMMARY_RETRY_S}
    client.summary_error = None
    clock.now += SUMMARY_RETRY_S
    assert (await towns.places(BRITTANY))["places"] == [GIVEN[2]]
    client.summary_error = VigieConnectionError("down again")
    clock.now += SUMMARY_FRESH_S
    got = await towns.places(BRITTANY)
    assert got["places"] == [GIVEN[2]] and got["retry_s"] is None and len(client.summary_asked) == 3


async def test_after_a_summary_that_could_not_be_read_the_next_ask_waits_for_it_while_none_is_held() -> None:
    # In Home Assistant a summary past its time is read behind (`spawn`), what is held served meanwhile; with none held (the API
    # down at the start), a card asking a minute later would get no place a second time though the API answers again.
    client, clock, wall = SummaryClient(), Clock(), Wall()
    jobs: list[Any] = []
    towns = TownsReader(client, clock, wall=wall, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    client.summary, client.summary_error = with_places(), VigieConnectionError("down")
    assert (await towns.places(BRITTANY))["retry_s"] == SUMMARY_RETRY_S
    client.summary_error = None
    clock.now += SUMMARY_RETRY_S
    got = await towns.places(BRITTANY)
    assert got["places"] == [GIVEN[2]] and got["retry_s"] is None and jobs == []
    # Held, the next one past its time is read behind: the places held are given at once.
    client.summary_error = VigieConnectionError("down again")
    clock.now += SUMMARY_FRESH_S
    assert (await towns.places(BRITTANY))["places"] == [GIVEN[2]] and len(jobs) == 1
    await asyncio.gather(*jobs)
    assert (await towns.places(BRITTANY))["places"] == [GIVEN[2]]  # what was read stays served after a failure behind


async def test_after_a_summary_that_failed_the_towns_of_a_screen_never_wait_for_the_next_one() -> None:
    # The towns are read through /v1/points without it, under the lock every screen waits on: only the first summary is waited
    # for (nothing to draw "now" without it); the next ones are read behind, and a screen never waits behind one the places
    # wait for (30 s at most for an API that does not answer, every minute).
    client, clock, wall = SummaryClient(), Clock(), Wall()
    jobs: list[Any] = []
    towns = TownsReader(client, clock, wall=wall, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    client.summary, client.summary_error = with_places(), VigieConnectionError("down")
    await towns.read([BIARRITZ], summary=True)
    assert len(client.summary_asked) == 1 and jobs == []
    clock.now += SUMMARY_RETRY_S
    await towns.read([BIARRITZ], summary=True)
    assert len(jobs) == 1  # asked again behind the answer
    await asyncio.gather(*jobs)
    clock.now += SUMMARY_RETRY_S
    client.summary_error, client.summary_gate = None, asyncio.Event()
    places = asyncio.ensure_future(towns.places(BRITTANY))  # waits for the summary, none held
    while len(client.summary_asked) < 3:
        await asyncio.sleep(0)
    screen = await asyncio.wait_for(towns.read([BIARRITZ], summary=True), 1)
    assert screen["towns"][0]["now"] is None and screen["towns"][0]["weather"] is not None  # read through /v1/points meanwhile
    client.summary_gate.set()
    assert (await places)["places"] == [GIVEN[2]]


async def test_places_held_from_an_answer_too_old_to_draw_do_not_make_the_next_ask_wait() -> None:
    # An answer the API says cannot be used gives no row, but where its places stand holds: the next one is read behind.
    client, clock, wall = SummaryClient(), Clock(), Wall()
    jobs: list[Any] = []
    towns = TownsReader(client, clock, wall=wall, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    client.summary = {**with_places(), "stale": True}
    assert (await towns.places(BRITTANY))["places"] == [GIVEN[2]] and towns._summary == {}
    clock.now += SUMMARY_FRESH_S
    assert (await towns.places(BRITTANY))["places"] == [GIVEN[2]] and len(jobs) == 1
    await asyncio.gather(*jobs)


async def test_a_box_of_more_places_than_one_answer_gives_has_them_spread_over_it(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall],
) -> None:
    # Brittany alone holds 1,157 beaches; the API lists them by identifier, so its first ones left a whole side out.
    towns, client, _, _ = reader
    body = with_places()
    f = {name: i for i, name in enumerate(body["fields"])}
    coast = []
    for i in range(40):  # from the west to the east, in the order of their identifiers
        row = [*body["towns"][-2]]
        row[f["place_id"]] = row[f["id"]] = f"beach-coast-{i:02d}"
        row[f["lat"]], row[f["lon"]] = 48.0, -5.0 + 0.1 * i
        coast.append(row)
    client.summary = {**body, "towns": [*body["towns"], *coast]}
    got = await towns.places(BRITTANY, ("beach",), limit=10)
    lons = [place[3] for place in got["places"]]
    assert got["count"] == 41 and len(got["places"]) == 10
    assert min(lons) < -4.8 and max(lons) > -2.0  # both ends of the coast (its last fifth), not its first ten in the west
    assert sum(lon < -3.1 for lon in lons) in (4, 5, 6)  # as many on each half, give or take one
    ids = [place[0] for place in got["places"]]
    assert ids[0] == "beach-aber-ar-biliou-73d0" and ids[1:] == sorted(ids[1:])  # in the order of the answer
    assert (await towns.places(BRITTANY, ("beach",), limit=41))["places"] == [GIVEN[2], *[[r[f["place_id"]], r[f["name"]], r[f["lat"]], r[f["lon"]], "beach", None, None, None, None, None] for r in coast]]


async def test_a_box_across_the_antimeridian_spreads_its_places_over_both_its_sides(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall],
) -> None:
    # Thirty places in a corner east of it, three alone west of it: each side has its squares, so the three are not drowned.
    towns, client, _, _ = reader
    body = with_places()
    f = {name: i for i, name in enumerate(body["fields"])}
    far = []
    for n, (lat, lon) in enumerate([(-17.0 + 0.01 * i, 178.0 + 0.01 * i) for i in range(30)] + [(-17.5, -177.5), (-18.5, -176.8), (-16.5, -176.3)]):
        row = [*body["towns"][-2]]
        row[f["place_id"]] = row[f["id"]] = f"beach-far-{n:02d}"
        row[f["lat"]], row[f["lon"]] = lat, lon
        far.append(row)
    client.summary = {**body, "towns": [*body["towns"], *far]}
    got = await towns.places((177.0, -20.0, -176.0, -16.0), limit=6)
    assert got["count"] == 33 and len(got["places"]) == 6
    assert sum(place[3] < 0 for place in got["places"]) == 3  # the three west of the antimeridian


async def test_a_box_across_the_antimeridian_holds_both_its_sides(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    towns, client, _, _ = reader
    body = with_places()
    f = {name: i for i, name in enumerate(body["fields"])}
    far = []
    for ident, lon in (("beach-east", 175.0), ("beach-west", -175.0), ("beach-greenwich", 0.0)):
        row = [*body["towns"][-2]]
        row[f["place_id"]], row[f["id"]], row[f["lat"]], row[f["lon"]] = ident, ident, -17.5, lon
        far.append(row)
    client.summary = {**body, "towns": [*body["towns"], *far]}
    got = await towns.places((170.0, -20.0, -170.0, 20.0))
    assert [place[0] for place in got["places"]] == ["beach-east", "beach-west"]


@pytest.mark.parametrize(
    "change",
    [
        {"status": "pending"},
        {"stale": True},
        {"grid_deg": 0.1},
        {"fields": [f if f != "rain_3h_mm" else "rain_3h" for f in SUMMARY["fields"]]},  # an API older than the summary's rain
        {"towns": "nothing"},
        {"towns": []},
    ],
)
def test_an_answer_the_api_says_cannot_be_used_gives_no_row(change: dict[str, Any]) -> None:
    assert summary_rows({**SUMMARY, **change}) is None


def test_a_row_without_a_temperature_or_a_time_is_left_out_and_a_missing_value_stays_unknown() -> None:
    f = {name: i for i, name in enumerate(SUMMARY["fields"])}
    towns = copy.deepcopy(SUMMARY["towns"])
    towns[0][f["temp_c"]] = None  # Tokyo
    towns[1][f["time_utc"]] = None  # Paris
    towns[2][f["rain_3h_mm"]] = None  # Lyon: a sum of three hours of which one is missing
    towns[2][f["is_day"]] = None
    towns[2][f["gust_kmh"]] = "60"
    rows = summary_rows({**SUMMARY, "towns": towns})
    assert rows is not None and (35.7, 139.75) not in rows and (48.85, 2.35) not in rows
    assert rows[(45.75, 4.85)]["rain_3h_mm"] is None and rows[(45.75, 4.85)]["is_day"] is None and rows[(45.75, 4.85)]["gust_kmh"] is None


async def test_now_draws_the_cells_of_the_summary_and_reads_only_the_others(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    towns, client, clock, _ = reader
    answer = await towns.read(CELLS, summary=True)
    assert client.summary_asked == [None]  # one request for the five cells
    assert client.asked == [[(43.5, -1.45)]]  # and /v1/points only for the cell it does not hold
    by_cell = {(t["lat"], t["lon"]): t for t in answer["towns"]}
    assert [(t["lat"], t["lon"]) for t in answer["towns"]] == CELLS
    assert by_cell[BIARRITZ]["now"]["temp_c"] == 15.5 and by_cell[BIARRITZ]["weather"] is None
    assert by_cell[(43.5, -1.45)]["now"] is None and by_cell[(43.5, -1.45)]["weather"]["current"]["temp_c"]
    # the credit of both: the rows are the summary's, Bayonne's forecast (its nowcast, PIAF's) comes from /v1/points
    assert answer["attribution"] == join_credits(SUMMARY["attribution"], POINTS["attribution"])
    assert "PIAF" in POINTS["attribution"] and "PIAF" in answer["attribution"]
    assert answer["retry_s"] == SUMMARY_FRESH_S  # the summary's own time, sooner than the 15 minutes of the cell read
    only_rows = await towns.read(IN_SUMMARY, summary=True)
    assert only_rows["attribution"] == SUMMARY["attribution"]  # nothing read in full drawn: the summary's alone
    # without `now` (another moment), as before: the cells read through /v1/points at its pace, the summary not asked
    clock.now += GAP_S
    again = await towns.read(CELLS)
    assert client.summary_asked == [None] and len(client.asked) == 2 and client.asked[-1] == IN_SUMMARY
    assert all("now" not in t and t["weather"] for t in again["towns"])


async def test_a_forecast_still_fresh_is_given_beside_the_row_and_an_older_one_is_not(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    towns, client, clock, _ = reader
    await towns.read([BIARRITZ])  # read in full first (another moment of the card, or its sheet)
    answer = await towns.read([BIARRITZ], summary=True)
    assert answer["towns"][0]["weather"] is not None and answer["towns"][0]["now"] is not None
    clock.now += FRESH_S
    answer = await towns.read([BIARRITZ], summary=True)
    assert answer["towns"][0]["weather"] is None and answer["towns"][0]["now"] is not None  # the row draws "now"
    assert len(client.asked) == 1  # and the old forecast is not read again for "now"


async def test_the_summary_is_asked_again_after_its_time_with_its_tag(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    towns, client, clock, wall = reader
    await towns.read(IN_SUMMARY, summary=True)
    clock.now += SUMMARY_FRESH_S - 1
    wall.now += SUMMARY_FRESH_S - 1
    await towns.read(IN_SUMMARY, summary=True)
    assert client.summary_asked == [None]  # within its max-age
    clock.now += 1
    wall.now += 1
    answer = await towns.read(IN_SUMMARY, summary=True)
    assert client.summary_asked == [None, TAG]  # a 304: the rows held stay served
    assert all(t["now"] for t in answer["towns"]) and client.asked == []
    # the API reads its towns again: a new tag, new rows
    f = SUMMARY["fields"].index("temp_c")
    client.summary["towns"] = [[*row[:f], 20.0, *row[f + 1 :]] for row in SUMMARY["towns"]]
    client.tag = '"new-gzip"'
    clock.now += SUMMARY_FRESH_S
    answer = await towns.read(IN_SUMMARY, summary=True)
    assert client.summary_asked[-1] == TAG and all(t["now"]["temp_c"] == 20.0 for t in answer["towns"])
    clock.now += SUMMARY_FRESH_S
    await towns.read(IN_SUMMARY, summary=True)
    assert client.summary_asked[-1] == '"new-gzip"'


async def test_a_304_that_renames_the_tag_keeps_the_rows_under_the_new_tag(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    towns, client, clock, _ = reader
    await towns.read(IN_SUMMARY, summary=True)
    client.renamed = '"renamed-gzip"'  # the same answer under another tag (another encoding at the proxy, say)
    clock.now += SUMMARY_FRESH_S
    answer = await towns.read(IN_SUMMARY, summary=True)
    assert all(t["now"] for t in answer["towns"])
    client.tag, client.renamed = '"renamed-gzip"', None
    clock.now += SUMMARY_FRESH_S
    await towns.read(IN_SUMMARY, summary=True)
    assert client.summary_asked == [None, TAG, '"renamed-gzip"']  # the tag the API gave last goes back


async def test_two_screens_never_draw_two_summaries_when_it_changes_during_a_read() -> None:
    # Screen one waits for /v1/points (a cell the summary does not hold) while the summary, read behind, turns out unusable:
    # both screens then get the same thing, the cells read as before, asked again in a few seconds.
    client, clock, wall = SummaryClient(), Clock(), Wall()
    jobs: list[Any] = []
    towns = TownsReader(client, clock, wall=wall, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    await towns.read(IN_SUMMARY, summary=True)
    clock.now += SUMMARY_FRESH_S
    client.summary, client.tag = {**SUMMARY, "stale": True}, '"stale-gzip"'
    client.gate = asyncio.Event()
    one = asyncio.ensure_future(towns.read(CELLS, summary=True))  # 43.5, -1.45 is read through /v1/points
    while not client.waiting:  # screen one holds the lock and waits for /v1/points
        await asyncio.sleep(0)
    await asyncio.gather(*jobs)  # the summary read behind is now dropped
    client.gate.set()
    first = await one
    second = await towns.read(CELLS, summary=True)
    assert [t["now"] for t in first["towns"]] == [t["now"] for t in second["towns"]] == [None] * len(CELLS)
    assert first["retry_s"] <= GAP_S and all(t["weather"] for t in second["towns"])


async def test_a_row_read_more_than_two_hours_ago_is_not_drawn_and_its_cell_is_read_as_before(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall],
) -> None:
    towns, client, _, wall = reader
    wall.now = SUMMARY["oldest_time_utc"] + SUMMARY_MAX_AGE_S + 1
    answer = await towns.read(IN_SUMMARY, summary=True)
    assert client.asked == [IN_SUMMARY] and all(t["now"] is None and t["weather"] for t in answer["towns"])


@pytest.mark.parametrize("whole", [True, False])
async def test_after_hours_without_a_screen_the_summary_is_waited_for_and_the_towns_are_not_read_one_by_one(whole: bool) -> None:
    # Every row held is too old to draw. Read behind, the summary came with no row, the card asked again 5 s later, and the towns of the
    # view went through /v1/points, which takes seconds for 40 of them.
    client, clock, wall = SummaryClient(), Clock(), Wall()
    jobs: list[Any] = []
    towns = TownsReader(client, clock, wall=wall, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    await towns.read(IN_SUMMARY, summary=True)
    for step in (clock, wall):
        step.now += SUMMARY_MAX_AGE_S + 3600
    f = SUMMARY["fields"].index("time_utc")
    client.tag, client.summary = '"later"', {**SUMMARY, "towns": [[*row[:f], row[f] + SUMMARY_MAX_AGE_S + 3600, *row[f + 1:]] for row in SUMMARY["towns"]]}
    if whole:
        answer = await towns.everywhere(TAG)
        assert answer["rows"] and answer["retry_s"] == SUMMARY_FRESH_S
    else:
        assert all(t["now"] for t in (await towns.read(IN_SUMMARY, summary=True))["towns"])
    assert client.asked == [] and jobs == [] and len(client.summary_asked) == 2
    # The API down since: the second screen does not wait for it, the first one did.
    for step in (clock, wall):
        step.now += SUMMARY_MAX_AGE_S + 3600
    client.summary_error = VigieConnectionError("down")
    await towns.everywhere()
    clock.now += SUMMARY_RETRY_S
    await towns.everywhere()
    assert len(jobs) == 1
    await asyncio.gather(*jobs)


async def test_after_hours_without_a_screen_the_places_are_given_at_once_and_the_towns_wait_for_the_same_read() -> None:
    client, clock, wall = SummaryClient(), Clock(), Wall()
    client.summary = with_places()
    jobs: list[Any] = []
    towns = TownsReader(client, clock, wall=wall, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    held = await towns.places((-180.0, -90.0, 180.0, 90.0))
    await asyncio.gather(*jobs)
    for step in (clock, wall):
        step.now += SUMMARY_MAX_AGE_S + 3600
    f, asks = SUMMARY["fields"].index("time_utc"), len(client.summary_asked)
    client.tag, client.summary = '"later"', {**with_places(), "towns": [[*row[:f], row[f] + SUMMARY_MAX_AGE_S + 3600, *row[f + 1:]] for row in with_places()["towns"]]}
    again = await towns.places((-180.0, -90.0, 180.0, 90.0))
    assert again["places"] == held["places"] and held["places"]
    answer = await towns.everywhere(TAG)
    assert answer["rows"] and len(client.summary_asked) == asks + 1
    await asyncio.gather(*jobs)


async def test_a_summary_the_api_says_cannot_be_used_is_dropped_at_once(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    towns, client, clock, _ = reader
    await towns.read([BIARRITZ], summary=True)
    client.summary = {**SUMMARY, "stale": True}
    client.tag = '"stale-gzip"'
    clock.now += SUMMARY_FRESH_S
    answer = await towns.read([BIARRITZ], summary=True)
    assert answer["towns"][0]["now"] is None and answer["towns"][0]["weather"] is not None and client.asked == [[BIARRITZ]]
    clock.now += SUMMARY_FRESH_S
    await towns.read([BIARRITZ], summary=True)
    assert client.summary_asked[-1] is None  # its tag is not kept: the next one is asked whole


@pytest.mark.parametrize(
    ("error", "waits"),
    [(VigieConnectionError("/v1/towns/weather: TimeoutError"), SUMMARY_RETRY_S), (VigieRateLimitedError("/v1/towns/weather: HTTP 429", 240), 240)],
)
async def test_a_summary_that_fails_keeps_what_was_read_and_is_asked_again_later(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall], error: Exception, waits: int
) -> None:
    towns, client, clock, _ = reader
    await towns.read([BIARRITZ], summary=True)
    clock.now += SUMMARY_FRESH_S
    client.summary_error = error
    answer = await towns.read([BIARRITZ], summary=True)
    assert answer["towns"][0]["now"] is not None and client.asked == []  # the rows held, row by row
    assert answer["retry_s"] == waits
    client.summary_error = None
    clock.now += waits - 1
    await towns.read([BIARRITZ], summary=True)
    assert len(client.summary_asked) == 2
    clock.now += 1
    await towns.read([BIARRITZ], summary=True)
    assert len(client.summary_asked) == 3


async def test_a_first_summary_that_fails_reads_the_towns_as_before(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    towns, client, _, _ = reader
    client.summary_error = VigieConnectionError("/v1/towns/weather: TimeoutError")
    answer = await towns.read(IN_SUMMARY, summary=True)
    assert client.asked == [IN_SUMMARY] and all(t["now"] is None and t["weather"] for t in answer["towns"])
    assert answer["retry_s"] == SUMMARY_RETRY_S  # the card asks again when the summary may be asked, not in 15 minutes


async def test_the_summary_is_read_again_behind_the_answer_and_never_counts_in_the_share_of_points() -> None:
    client, clock, wall = SummaryClient(), Clock(), Wall()
    jobs: list[Any] = []
    towns = TownsReader(client, clock, wall=wall, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    await towns.read([BIARRITZ], summary=True)  # the first one is waited for: nothing to draw "now" without it
    assert client.summary_asked == [None] and jobs == []
    clock.now += SUMMARY_FRESH_S
    answer = await towns.read([BIARRITZ], summary=True)
    assert answer["towns"][0]["now"] is not None and answer["retry_s"] == SUMMARY_FRESH_S  # served at once, asked behind
    await asyncio.gather(*jobs)
    assert client.summary_asked == [None, TAG]
    assert towns._wait(clock.now) == 0 and client.asked == []  # no request of /v1/points went, none is held back


async def test_two_screens_at_once_ask_the_summary_once(reader: tuple[TownsReader, SummaryClient, Clock, Wall]) -> None:
    towns, client, _, _ = reader
    one, two = await asyncio.gather(towns.read(IN_SUMMARY, summary=True), towns.read(IN_SUMMARY, summary=True))
    assert client.summary_asked == [None] and one["towns"] == two["towns"]


@pytest.fixture
async def biarritz(hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None) -> MockConfigEntry:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    return biarritz_entry


async def test_the_card_asks_now_through_home_assistant(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, biarritz: MockConfigEntry
) -> None:
    # The reader made by Home Assistant reads the wall clock: the recorded rows are moved to 10 minutes ago, so that they are never
    # too old to be drawn (`SUMMARY_MAX_AGE_S`), whatever the day the test runs.
    f = {name: i for i, name in enumerate(SUMMARY["fields"])}
    summary = copy.deepcopy(SUMMARY)
    for row in summary["towns"]:
        row[f["time_utc"]] = int(time.time()) - 600
    aioclient_mock.get(f"{URL}/v1/towns/weather", json=summary, headers={"ETag": TAG})
    aioclient_mock.get(f"{URL}/v1/points", json={**POINTS, "places": [POINTS["places"][1]]})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "vigie/card/towns", "at": [list(cell) for cell in CELLS], "now": True})
    reply = await client.receive_json()
    assert reply["success"], reply
    towns = reply["result"]["towns"]
    assert [t["now"] is not None for t in towns] == [cell in IN_SUMMARY for cell in CELLS]
    asked = [call[1] for call in aioclient_mock.mock_calls]
    assert [url.path for url in asked].count("/v1/towns/weather") == 1
    points = [url for url in asked if url.path == "/v1/points"]
    assert len(points) == 1 and points[0].query.getall("at") == ["43.5000,-1.4500"]
    # the whole summary: the rows of the same answer, not asked of the instance again; then none for the card that holds its tag
    await client.send_json_auto_id({"type": "vigie/card/towns_now"})
    whole = (await client.receive_json())["result"]
    assert len(whole["rows"]) == 7 and [*IN_SUMMARY[0]] in [row[:2] for row in whole["rows"]]
    await client.send_json_auto_id({"type": "vigie/card/towns_now", "tag": whole["tag"]})
    assert (await client.receive_json())["result"]["rows"] is None
    assert len(aioclient_mock.mock_calls) == len(asked)
    await client.send_json_auto_id({"type": "vigie/card/towns_now", "entry_id": "none"})
    assert (await client.receive_json())["error"]["code"] == "not_found"
    for wrong in ({"at": [[43.5, -1.55]], "now": "yes"}, {"at": [["43.5", -1.55]]}, {"at": [[True, -1.55]]}):
        await client.send_json_auto_id({"type": "vigie/card/towns", **wrong})
        reply = await client.receive_json()
        assert not reply["success"] and reply["error"]["code"] == "invalid_format", wrong


async def test_the_card_asks_the_places_of_a_box_through_home_assistant(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, biarritz: MockConfigEntry
) -> None:
    aioclient_mock.get(f"{URL}/v1/towns/weather", json=with_places(), headers={"ETag": TAG})
    aioclient_mock.get(f"{URL}/v1/ski/snow-summary", json=SIZES)
    aioclient_mock.get(f"{URL}/v1/beaches/tides", json=TIDES)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "vigie/card/town_places", "bbox": list(BRITTANY)})
    reply = await client.receive_json()
    assert reply["success"], reply
    assert reply["result"]["places"] == [GIVEN[2]] and reply["result"]["fields"][0] == "id" and reply["result"]["count"] == 1
    assert reply["result"]["tides"]["curves"] == [CURVES[1]]
    await client.send_json_auto_id({"type": "vigie/card/town_places", "bbox": list(FRANCE), "kinds": ["ski_area"], "limit": 5})
    reply = await client.receive_json()
    assert reply["success"] and reply["result"]["places"] == [GIVEN[0]]
    paths = [call[1].path for call in aioclient_mock.mock_calls]
    assert paths.count("/v1/towns/weather") == 1 and paths.count("/v1/ski/snow-summary") == 1
    wrongs = (
        {"bbox": [-1.0, 48.9, -5.2, 47.2]},  # its south above its north
        {"bbox": list(BRITTANY), "kinds": ["town"]},
        {"bbox": list(BRITTANY), "kinds": []},
        {"bbox": list(BRITTANY), "limit": 0},
        {"bbox": list(BRITTANY), "limit": True},  # an int to Python, not a number of places
        {"bbox": list(BRITTANY), "limit": PLACES_PER_ASK + 1},
        {"bbox": [False, 47.2, True, 48.9]},  # booleans, which were taken for 0 and 1
        {"bbox": [-5.2, 47.2, -1.0, "48.9"]},  # a text
    )
    for wrong in wrongs:
        await client.send_json_auto_id({"type": "vigie/card/town_places", **wrong})
        reply = await client.receive_json()
        assert not reply["success"] and reply["error"]["code"] == "invalid_format", wrong


async def test_the_whole_summary_is_given_once_and_a_card_that_holds_it_gets_no_row_again(
    reader: tuple[TownsReader, SummaryClient, Clock, Wall],
) -> None:
    towns, client, clock, wall = reader
    first = await towns.everywhere()
    rows = {(row[0], row[1]): dict(zip(first["fields"][2:], row[2:], strict=True)) for row in first["rows"]}
    assert rows == summary_rows(SUMMARY)  # the rows a view of the map gets, all of them
    assert first["fields"][:2] == ["lat", "lon"] and first["retry_s"] == SUMMARY_FRESH_S and first["attribution"] == SUMMARY["attribution"]
    assert client.asked == [] and len(client.summary_asked) == 1  # nothing asked of /v1/points
    # the same answer: no row, whether or not a view asked meanwhile; another tag: every row
    await towns.read(IN_SUMMARY, summary=True)
    assert (await towns.everywhere(first["tag"]))["rows"] is None and (await towns.everywhere("another"))["rows"] == first["rows"]
    assert len(client.summary_asked) == 1
    # past its time a newer one is read: its rows, under another tag
    clock.now += SUMMARY_FRESH_S + 1
    client.tag, client.summary["towns"] = '"new"', client.summary["towns"][:3]
    newer = await towns.everywhere(first["tag"])
    assert newer["tag"] != first["tag"] and 0 < len(newer["rows"]) < len(first["rows"])
    # a row too old to draw is not given
    wall.now += SUMMARY_MAX_AGE_S
    assert (await towns.everywhere())["rows"] == []


async def test_a_card_given_the_summary_held_while_a_newer_one_is_read_behind_asks_again_soon() -> None:
    client, clock, tasks = SummaryClient(), Clock(), []

    def spawn(coro: Any) -> asyncio.Task[None]:
        tasks.append(asyncio.ensure_future(coro))
        return tasks[-1]

    towns = TownsReader(client, clock, wall=Wall(), spawn=spawn)  # type: ignore[arg-type]
    first = await towns.everywhere()
    clock.now += SUMMARY_FRESH_S + 1
    client.tag, client.summary_gate = '"new"', asyncio.Event()
    held = await towns.everywhere(first["tag"])
    assert held["rows"] is None and held["retry_s"] == SUMMARY_BEHIND_S  # not waited for
    client.summary_gate.set()
    await asyncio.gather(*tasks)
    newer = await towns.everywhere(first["tag"])
    assert len(newer["rows"]) == len(first["rows"]) and newer["retry_s"] == SUMMARY_FRESH_S


async def test_the_tag_goes_back_to_the_instance_and_its_304_is_read(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    client = VigieClient(async_get_clientsession(hass), URL)
    aioclient_mock.get(f"{URL}/v1/towns/weather", json=SUMMARY, headers={"ETag": TAG})
    assert await client.towns_weather() == (SUMMARY, TAG)
    assert "If-None-Match" not in (aioclient_mock.mock_calls[-1][3] or {})  # nothing held yet: the whole answer
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/v1/towns/weather", status=304, headers={"ETag": '"renamed-gzip"'})
    assert await client.towns_weather(TAG) == (None, '"renamed-gzip"')  # not modified, under the tag it gives now
    assert aioclient_mock.mock_calls[-1][3]["If-None-Match"] == TAG
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/v1/towns/weather", status=304)
    assert await client.towns_weather(TAG) == (None, TAG)  # a 304 without a tag keeps the one sent


def test_credits_are_joined_part_by_part_each_once() -> None:
    assert join_credits("A | B", None, "B | C", "") == "A | B | C"
    assert join_credits(None, "") is None
