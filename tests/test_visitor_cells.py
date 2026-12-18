"""The distinct forecast cells visitors ask for (``vigie_api_visitor_distinct_cells_current_hour`` and ``..._last_hour``).

Only ``GET /v1/point`` and ``GET /v1/points`` count. A cell is the position on a grid of 0.05 degrees, two whole numbers kept in
memory for the current UTC hour: no place reaches a label, a log line or an answer, and the set cannot grow without a bound.
"""

from __future__ import annotations

import logging
from typing import Iterator
from unittest.mock import AsyncMock

import pytest

from app import metrics, visitor_cells
from app.services import points_warm
from tests.conftest import World
from tests.helpers import SimClock

CURRENT = "vigie_api_visitor_distinct_cells_current_hour"
LAST = "vigie_api_visitor_distinct_cells_last_hour"

# One cell of the grid of 0.05 degrees: (48.85, 2.35) are its cell indexes (977, 47); the three places below fall in it.
PARIS = (48.8566, 2.3522)
PARIS_TOO = (48.8600, 2.3500)
PARIS_AGAIN = (48.8490, 2.3480)
# The cell to the north, and the cell to the east
NORTH = (48.9000, 2.3500)
EAST = (48.8500, 2.4000)


@pytest.fixture(autouse=True)
def _fresh_cells() -> Iterator[None]:
    visitor_cells.reset()
    yield
    visitor_cells.reset()


def _scrape(world: World) -> tuple[int, int]:
    """What ``/internal/metrics`` says: (this hour, the hour before)."""
    assert world.client.get("/internal/metrics").status_code == 200
    current = metrics.REGISTRY.get_sample_value(CURRENT)
    last = metrics.REGISTRY.get_sample_value(LAST)
    assert current is not None and last is not None
    return int(current), int(last)


def _ask_point(world: World, place: tuple[float, float]) -> None:
    assert world.client.get("/v1/point", params={"lat": place[0], "lon": place[1]}).status_code == 200


def test_the_same_cell_asked_twice_is_one_cell(world: World) -> None:
    _ask_point(world, PARIS)
    _ask_point(world, PARIS)
    _ask_point(world, PARIS_TOO)  # another position of the same cell
    _ask_point(world, PARIS_AGAIN)
    assert _scrape(world) == (1, 0)


def test_neighbouring_cells_are_distinct_cells(world: World) -> None:
    for place in (PARIS, NORTH, EAST):
        _ask_point(world, place)
    assert _scrape(world) == (3, 0)


def test_points_counts_each_distinct_cell_of_its_places(world: World) -> None:
    query = [("at", f"{lat},{lon}") for lat, lon in (PARIS, PARIS_TOO, NORTH, EAST)]
    assert world.client.get("/v1/points", params=query).status_code == 200
    assert _scrape(world) == (3, 0)
    assert world.client.get("/v1/points", params=query).status_code == 200  # the same places again: the same cells
    _ask_point(world, PARIS)
    assert _scrape(world) == (3, 0)


def test_a_request_the_route_refuses_asks_for_no_cell(world: World) -> None:
    assert world.client.get("/v1/point", params={"lat": 91.0, "lon": 2.35}).status_code == 422
    assert world.client.get("/v1/points", params=[("at", "48.85,2.35"), ("at", "not-a-place")]).status_code == 422
    assert _scrape(world) == (0, 0)


async def test_the_read_ahead_of_the_main_towns_asks_for_no_cell(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    warm = AsyncMock(return_value=True)
    monkeypatch.setattr(world.aggregator, "warm_point", warm)
    result = await points_warm.warm_main_towns(world.aggregator, count=5)
    assert result.read == 5
    assert warm.await_count == 5
    assert _scrape(world) == (0, 0)


def test_the_watched_points_ask_for_no_cell(world: World) -> None:
    assert world.client.get("/v1/watched-points").status_code == 200
    assert world.client.get("/v1/watched-points/status").status_code == 200
    assert _scrape(world) == (0, 0)


def test_the_other_ways_to_read_a_place_are_not_counted(world: World) -> None:
    """The count is the one of the two routes that visitors read a place from: a position given to another route is not in it."""
    world.client.get("/v1/rain/soon", params=[("at", "48.85,2.35")])
    world.client.get("/v1/gusts-hail/soon", params=[("at", "48.85,2.35")])
    assert _scrape(world) == (0, 0)


def test_the_hour_that_ends_becomes_the_last_hour_and_the_set_starts_again(world: World, sim_clock: SimClock) -> None:
    for place in (PARIS, NORTH, EAST):
        _ask_point(world, place)
    assert _scrape(world) == (3, 0)

    sim_clock.advance(3600)  # the next UTC hour, nobody has asked yet: the scrape alone moves the hour
    assert _scrape(world) == (0, 3)

    _ask_point(world, PARIS)  # a cell of the hour that ended is a new cell in this one
    assert _scrape(world) == (1, 3)

    sim_clock.advance(3600)
    assert _scrape(world) == (0, 1)


def test_an_hour_without_a_request_leaves_nothing_to_report_as_the_last_hour(world: World, sim_clock: SimClock) -> None:
    _ask_point(world, PARIS)
    sim_clock.advance(2 * 3600)  # nobody asked in the hour between
    _ask_point(world, NORTH)
    assert _scrape(world) == (1, 0)


def test_the_hour_changes_at_the_start_of_a_utc_hour_not_after_an_hour(sim_clock: SimClock) -> None:
    cells = visitor_cells.VisitorCells()
    start = sim_clock.time()
    into_the_hour = start % 3600
    cells.note(*PARIS, now=start)
    cells.note(*NORTH, now=start + (3600 - into_the_hour) - 1)  # the last second of the hour
    assert cells.counts(now=start + (3600 - into_the_hour) - 1) == (2, 0)
    assert cells.counts(now=start + (3600 - into_the_hour)) == (0, 2)  # the first second of the next one


def test_the_set_is_bounded_and_the_count_stops_at_the_bound() -> None:
    cells = visitor_cells.VisitorCells(max_cells=5)
    for index in range(40):  # a client that walks the planet, one cell after another
        cells.note(index * 0.05, 100.0, now=1_000_000.0)
    assert cells.counts(now=1_000_000.0) == (5, 0)
    assert len(cells._cells) == 5
    cells.note(0.0, 100.0, now=1_000_000.0)  # a cell it already holds changes nothing
    assert cells.counts(now=1_000_000.0) == (5, 0)

    # The hour that follows starts again from nothing: the bound is for one hour, and the count of the last hour is the bound
    assert cells.counts(now=1_000_000.0 + 3600) == (0, 5)
    cells.note(10.0, 10.0, now=1_000_000.0 + 3600)
    assert cells.counts(now=1_000_000.0 + 3600) == (1, 5)
    assert visitor_cells.MAX_CELLS == 32_768


def test_the_corners_of_the_planet_have_their_own_cells_and_a_cell_holds_the_positions_within_half_a_step() -> None:
    cells = visitor_cells.VisitorCells()
    corners = [(-90.0, -180.0), (-90.0, 180.0), (90.0, -180.0), (90.0, 180.0), (0.0, 0.0), (0.0, 0.05), (0.05, 0.0), (-0.05, -0.05)]
    for lat, lon in corners:
        cells.note(lat, lon, now=0.0)
    assert cells.counts(now=0.0)[0] == len(corners)
    cells.note(0.0, 0.02, now=0.0)  # in the cell of (0, 0)
    cells.note(0.0, 0.026, now=0.0)  # in the cell of (0, 0.05)
    assert cells.counts(now=0.0)[0] == len(corners)


def test_a_position_that_is_not_a_number_is_not_a_cell() -> None:
    cells = visitor_cells.VisitorCells()
    cells.note(float("nan"), 2.35, now=0.0)
    cells.note(48.85, float("inf"), now=0.0)
    assert cells.counts(now=0.0) == (0, 0)


def test_no_place_reaches_the_exposition_a_log_line_or_an_answer(world: World, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        answer = world.client.get("/v1/point", params={"lat": PARIS[0], "lon": PARIS[1]})
        for lat, lon in (NORTH, EAST):
            _ask_point(world, (lat, lon))
        payload = world.client.get("/internal/metrics").text
    assert answer.status_code == 200
    assert f"{CURRENT} 3.0" in payload and f"{LAST} 0.0" in payload
    # the cell indexes are not a label, a name or a comment either (the values of the samples are the counts)
    for line in payload.splitlines():
        text = line if line.startswith("#") else line.rpartition(" ")[0]
        for needle in ("48.85", "2.35", "977", "978", "2.40"):
            assert needle not in text, f"{needle!r} in {line!r}"
    assert not [record for record in caplog.records if "visitor" in record.getMessage().lower()]


def test_the_application_records_the_two_gauges_without_a_label(world: World) -> None:
    payload = world.client.get("/internal/metrics").text
    assert f"{CURRENT} 0.0" in payload
    assert f"{LAST} 0.0" in payload
    assert f"{CURRENT}{{" not in payload and f"{LAST}{{" not in payload

