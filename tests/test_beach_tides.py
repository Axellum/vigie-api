"""The tide at the beaches of France in one answer (``GET /v1/beaches/tides``). Nothing here touches the network."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import clock
from app.main import app
from app.services import beach_tides, beaches, tides, towns_weather

NOW = 1798240275  # 2026-12-25 23:11 UTC


@pytest.fixture(scope="module")
def answer() -> dict:
    import json

    return json.loads(beach_tides.serialize(NOW)[0])


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))
    beach_tides.clear_cache()
    yield TestClient(app)
    beach_tides.clear_cache()


def _places() -> dict[str, towns_weather.Town]:
    return {town.place_id: town for town in towns_weather.load_towns() if town.kind == towns_weather.KIND_BEACH}


def test_every_beach_of_the_list_has_a_row_in_its_order(answer: dict) -> None:
    assert answer["fields"] == ["place_id", "lat", "lon", "curve"]
    assert [tuple(row[:3]) for row in answer["beaches"]] == [(key, place.lat, place.lon) for key, place in _places().items()]
    assert answer["count"] == len(answer["beaches"]) > 3000
    used = {row[3] for row in answer["beaches"]} - {None}
    assert used <= set(range(len(answer["curves"])))


def test_one_high_water_per_tide_changes_no_other_beach_than_those_with_two() -> None:
    """The rule of the two bumps (``tides.find_extremes(..., semidiurnal=True)``) over every curve of the coast, for the seven days from
    2027-02-20 00:00 UTC: spring tides then, when the high water of the bay of Seine is cut in two. No other curve loses a turn."""
    model, coast = tides.model(), beach_tides._coast()
    moments = tides.mjd_from_unix(1803081600) + np.arange(7 * 1440) / 1440.0
    touched = {}
    with tides.shared_oscillations():
        for number, curve in enumerate(coast.curves):
            if curve.indices is None:
                heights = model.heights(curve.constants, moments)
            else:
                heights = model.harmonic_heights(curve.indices, curve.constants, moments)
            every, kept = tides.find_extremes(moments, heights), tides.find_extremes(moments, heights, semidiurnal=curve.semidiurnal)
            assert set(kept) <= set(every)
            if kept != every:
                touched[number] = len(every) - len(kept)
    beaches_touched = [(lat, lon) for _, lat, lon, number in coast.beaches if number in touched]
    assert len(coast.curves) > 1000 and beaches_touched
    # The beaches of three gauges and no other: Ouistreham, the mouth of the Seine (Deauville, Trouville) and Le Havre.
    assert len(touched) == 3 and all(49.2 < lat < 49.6 and -0.5 < lon < 0.2 for lat, lon in beaches_touched)
    # The answer has the rule: one turn every six hours or so, none between two bumps.
    curves = beach_tides.curves_over(1803081600, 1803081600 + 7 * 86400)
    for number in touched:
        minutes = [turn[0] for turn in curves[number]]
        assert min(b - a for a, b in zip(minutes, minutes[1:], strict=False)) > 180


def test_a_beach_read_on_the_model_has_one_high_water_per_tide_too() -> None:
    """The west of the Cotentin has no gauge near: at the spring tide of the evening of 2027-03-02 its high water has a dip, at about 18:54 UTC."""
    coast, start = beach_tides._coast(), 1803945600  # 2027-03-02 00:00 UTC
    number = min(coast.beaches, key=lambda beach: abs(beach[1] - 49.06) + abs(beach[2] + 1.60))[3]
    assert coast.curves[number].indices is None
    minutes = [turn[0] for turn in beach_tides.curves_over(start, start + 2 * 86400)[number]]
    assert min(b - a for a, b in zip(minutes, minutes[1:], strict=False)) > 180


def test_the_window_holds_two_days_from_now_and_the_turns_around_it(answer: dict) -> None:
    assert answer["start_utc"] % beach_tides.STEP_S == 0
    assert answer["start_utc"] <= NOW < answer["start_utc"] + beach_tides.STEP_S
    assert answer["end_utc"] - NOW >= 48 * 3600
    last = (answer["end_utc"] - answer["start_utc"]) // 60
    for curve in (answer["curves"][number] for *_, number in answer["beaches"] if number is not None):
        minutes = [turn[0] for turn in curve]
        assert minutes == sorted(minutes)
        assert minutes[0] <= 0 < minutes[1] and minutes[-2] < last <= minutes[-1]
        assert all(before[1] != after[1] for before, after in zip(curve, curve[1:], strict=False))
        assert all((after[2] >= before[2]) == bool(after[1]) for before, after in zip(curve, curve[1:], strict=False))


@pytest.mark.parametrize("some", range(6))
def test_the_turns_are_those_of_the_tide_at_the_point(answer: dict, some: int) -> None:
    places = _places()
    rows = [row for row in answer["beaches"] if row[3] is not None][some * 50 :: 300]
    assert len(rows) >= 5
    for place_id, _, _, number in rows:
        place = places[place_id]
        single = tides.tides_at(place.lat, place.lon, answer["start_utc"], beach_tides.WINDOW_S / 86400, 60, NOW)
        end = beach_tides.WINDOW_S // 60  # its own minute left out: a turn a few seconds after the window rounds to it
        expected = [[(e.time_utc - answer["start_utc"]) // 60, int(e.kind == "high")] for e in single.extremes]
        expected = [turn for turn in expected if turn[0] < end]
        given = [turn[:2] for turn in answer["curves"][number] if 0 <= turn[0] < end]
        assert given == expected, place_id


def test_a_beach_of_a_lake_has_no_tide(answer: dict) -> None:
    inland = {entry.beach.id for entry in beaches.beach_entries() if entry.beach.water == "inland"}
    rows = [number for place_id, *_, number in answer["beaches"] if place_id in inland]
    assert len(rows) > 100
    assert set(rows) == {None}
    # nor has one of a marine lake, a lagoon or a closed bay, nor one that may be sheltered: the clients would show the ocean there
    exposure = {entry.beach.id: entry.beach.exposure for entry in beaches.beach_entries()}
    assert {exposure[place_id] for place_id, *_, number in answer["beaches"] if number is not None} == {"open"}
    assert all(number is not None for place_id, *_, number in answer["beaches"] if exposure[place_id] == "open")
    # a beach of the ocean more than a kilometre from the line of the IGN is not one of a lake
    assert next(row[3] for row in answer["beaches"] if row[0] == "beach-grande-plage-de-gavres-0b6e") is not None
    assert sum(number is not None for *_, number in answer["beaches"]) > 1700


def test_the_beaches_of_one_gauge_share_its_curve(answer: dict) -> None:
    places = _places()
    of_gauge: dict[str, set[int]] = {}
    for place_id, *_, number in answer["beaches"]:
        gauge = None if number is None else tides.harmonic_station_for(places[place_id].lat, places[place_id].lon)
        if gauge is not None:
            of_gauge.setdefault(gauge.station_id, set()).add(number)
    assert len(of_gauge) > 10
    assert all(len(numbers) == 1 for numbers in of_gauge.values())


def test_the_route_serves_it_with_its_tag(client: TestClient) -> None:
    first = client.get("/v1/beaches/tides")
    assert first.status_code == 200
    assert first.headers["cache-control"] == beach_tides.CACHE_CONTROL
    body = first.json()
    assert body["status"] == "ok"
    assert "FES2022" in body["attribution"] and "REFMAR" in body["attribution"]
    assert "not for navigation" in body["disclaimer"]
    again = client.get("/v1/beaches/tides", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and not again.content
    operation = app.openapi()["paths"]["/v1/beaches/tides"]["get"]
    assert operation["tags"] == ["Sea"] and "304" in operation["responses"]


def test_the_answer_is_worked_out_once_for_six_hours(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[float] = []
    serialize = beach_tides.serialize
    monkeypatch.setattr(beach_tides, "serialize", lambda now: calls.append(now) or serialize(now))
    tag = client.get("/v1/beaches/tides").headers["etag"]
    assert client.get("/v1/beaches/tides").headers["etag"] == tag
    assert len(calls) == 1
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW + beach_tides.STEP_S))
    assert client.get("/v1/beaches/tides").headers["etag"] != tag
    assert len(calls) == 2


async def test_the_requests_that_wait_for_it_do_not_take_a_thread_each(monkeypatch: pytest.MonkeyPatch) -> None:
    """The threads are those of every route: a few pages opened together at the start of six hours must not hold them all."""
    threads, most = 0, 0

    async def run_blocking(work: Callable[[], tuple[bytes, str]]) -> tuple[bytes, str]:
        nonlocal threads, most
        threads += 1
        most = max(most, threads)
        await asyncio.sleep(0)
        threads -= 1
        return work()

    beach_tides.clear_cache()
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))
    monkeypatch.setattr(clock, "run_blocking", run_blocking)
    monkeypatch.setattr(beach_tides, "serialize", lambda now: (b"{}", "tag"))
    assert await asyncio.gather(*(beach_tides.ready() for _ in range(5))) == [(b"{}", "tag")] * 5
    assert most == 1
    most = 0
    assert await beach_tides.ready() == (b"{}", "tag") and most == 0  # the answer kept takes none
    beach_tides.clear_cache()


def test_a_request_that_gives_up_or_fails_leaves_the_others_their_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    started = 0

    async def run_blocking(_: Callable[[], tuple[bytes, str]]) -> tuple[bytes, str]:
        nonlocal started
        started += 1
        mine = started
        await asyncio.sleep(0.01)
        if mine == 2:
            raise ValueError("outside the table")
        return b"{}", f"tag {mine}"

    async def one_loop() -> None:
        first = asyncio.create_task(beach_tides.ready())
        await asyncio.sleep(0)
        first.cancel()
        # The work of the request that gave up goes on: the three that come next wait for it, without a thread each.
        assert await asyncio.gather(*(beach_tides.ready() for _ in range(3))) == [(b"{}", "tag 1")] * 3
        assert first.cancelled()
        with pytest.raises(ValueError):
            await beach_tides.ready()
        assert await beach_tides.ready() == (b"{}", "tag 3")
        left = asyncio.create_task(beach_tides.ready())  # not done when its loop ends
        await asyncio.sleep(0)
        assert not left.done()

    async def another_loop() -> None:
        assert await beach_tides.ready() == (b"{}", "tag 5")

    beach_tides.clear_cache()
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))
    monkeypatch.setattr(clock, "run_blocking", run_blocking)
    asyncio.run(one_loop())
    asyncio.run(another_loop())


def test_a_time_outside_the_table_is_a_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "_wall", lambda: 2_500_000_000.0)
    assert client.get("/v1/beaches/tides").status_code == 503


def test_the_places_whose_waves_alone_are_unknown_are_named_and_have_no_curve(answer: dict) -> None:
    """A client takes a curve for the open sea and shows its waves: these places have none (ADR 0139)."""
    alone = set(answer["tide_without_waves"])
    without = {key for key, *_, number in answer["beaches"] if number is None}
    named = alone & {key for key, *_ in answer["beaches"]}
    assert len(named) > 300 and named <= without
    assert any(key.startswith("bathing-") for key in alone)
