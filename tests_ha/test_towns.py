"""The weather of the towns of the card's Map page (``vigie/card/towns``, ``towns.py``): one request of the instance's
``/v1/points`` for the cells the screens ask, kept 15 minutes, at the pace the public server allows (20 a minute, 100 an hour for an
address, three quarters of it for this reader).

``points_basque_2026-11-28.json`` is a real answer of the public instance for five cells of the Basque coast."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie.api import VigieConnectionError, VigieRateLimitedError
from custom_components.vigie.towns import (
    BURST,
    EACH_S,
    FRESH_S,
    GAP_S,
    KEPT_S,
    PER_HOUR,
    RETRY_S,
    TownsReader,
    cell_of,
    town_weather,
)

from .conftest import recorded, setup_entry
from .payloads import URL

POINTS = recorded("points_basque_2026-11-28.json")
CELLS = [(p["lat"], p["lon"]) for p in POINTS["places"]]

# What the public server lets an address ask of `/v1/points` (vigie-web `deploy/vps/Caddyfile`, zones `points_minute` and `points_hour`,
# keyed on the address, an IPv6 /64 counting as one). The reader leaves a quarter of it to the other clients of the house.
SERVER_PER_MINUTE, SERVER_PER_HOUR = 20, 100
SHARE = 0.75


def test_a_position_falls_on_the_cell_of_the_weather_grid() -> None:
    assert cell_of(43.4832, -1.5586) == (43.5, -1.55)  # Biarritz
    assert cell_of(43.4929, -1.4748) == (43.5, -1.45)  # Bayonne
    assert cell_of(-21.1151, 55.5364) == (-21.1, 55.55)
    assert cell_of(10.0, 179.99) == (10.0, 180.0) and cell_of(10.0, -179.99) == (10.0, -180.0)


def test_a_town_keeps_what_the_card_draws() -> None:
    town = town_weather(POINTS["places"][0])
    assert town is not None
    assert set(town) == {"utc_offset_s", "current", "rain_nowcast", "hourly", "daily"}
    assert town["current"] == {
        "temp_c": 14.6, "feels_like_c": 14.6, "humidity_pct": 72, "wind_kmh": 1.8, "gust_kmh": 5.0, "wind_deg": 143, "weather_code": 3,
    }
    assert town["rain_nowcast"] == {
        "interval_minutes": 15, "start_utc": 1795880700, "horizon_minutes": None, "mm_per_step": [0.0] * 4, "rate_5m_mm_h": [0.0] * 12,
    }  # an answer of before `horizon_minutes`: the card counts an hour
    assert len(town["hourly"]) == 40 and len(town["daily"]) == 4
    assert town["hourly"][0] == {
        "time_utc": 1795878000, "temp_c": 14.3, "precipitation_mm": 0.0, "precipitation_probability_pct": None, "wind_kmh": 1.8,
        "wind_gust_kmh": 4.3, "wind_deg": 259, "cloud_cover_pct": 67, "weather_code": 2, "is_day": True,
    }
    assert town["daily"][0] == {"date": "2026-11-28", "code": 3, "tmin": 6.8, "tmax": 15.5, "rain_mm": 0.0, "rain_probability_pct": 0, "wind_max": 15.4,
                                 "night_low": None, "day_high": None}  # an answer from before the two
    assert town_weather({**POINTS["places"][0], "current": None, "hourly": [], "daily": []}) is None
    # Hours into an outage the API has no "now" any more, but still the days to come: they stay.
    without_now = town_weather({**POINTS["places"][0], "current": None})
    assert without_now is not None and without_now["current"] == {} and without_now["daily"] == town["daily"]


class FakeClient:
    """``/v1/points`` as the instance answers it, or an error; each request kept."""

    base_url = URL

    def __init__(self) -> None:
        self.asked: list[list[tuple[float, float]]] = []
        self.error: Exception | None = None

    async def points(self, places: list[tuple[float, float]], *, hours: int, days: int) -> Any:
        assert (hours, days) == (40, 4)
        self.asked.append(list(places))
        await asyncio.sleep(0)
        if self.error:
            raise self.error
        by_cell = {(p["lat"], p["lon"]): p for p in POINTS["places"]}
        return {**POINTS, "places": [by_cell.get(cell, {**POINTS["places"][0], "lat": cell[0], "lon": cell[1]}) for cell in places]}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def reader() -> tuple[TownsReader, FakeClient, Clock]:
    client, clock = FakeClient(), Clock()
    return TownsReader(client, clock), client, clock  # type: ignore[arg-type]


async def test_the_towns_of_a_view_in_one_request_then_kept(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    towns, client, clock = reader
    answer = await towns.read([(43.4832, -1.5586), (43.4929, -1.4748), (43.49, -1.56)])  # two towns of one cell
    assert client.asked == [[(43.5, -1.55), (43.5, -1.45)]]
    assert [(t["lat"], t["lon"]) for t in answer["towns"]] == [(43.5, -1.55), (43.5, -1.45)]
    assert all(t["weather"]["current"]["temp_c"] for t in answer["towns"])
    assert answer["retry_s"] == FRESH_S and answer["paused"] is False and answer["attribution"].startswith("Source: Météo-France")
    clock.now += FRESH_S - 1
    await towns.read([(43.5, -1.55)])
    assert len(client.asked) == 1  # still fresh
    clock.now += 1
    await towns.read([(43.5, -1.55)])
    assert client.asked[-1] == [(43.5, -1.55)]


async def test_a_screen_that_asks_too_soon_gets_what_is_kept_and_when_to_ask_again(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    towns, client, clock = reader
    await towns.read(CELLS[:2])
    for i in range(BURST - 1):
        await towns.read([(50.0 + i, 0.0)])
    clock.now += 1
    answer = await towns.read(CELLS)  # three new cells, 1 s after the last request of the burst
    assert len(client.asked) == BURST
    assert [t["weather"] is not None for t in answer["towns"]] == [True, True, False, False, False]
    assert answer["retry_s"] == EACH_S - 1 and answer["paused"] is False
    clock.now += EACH_S - 1
    answer = await towns.read(CELLS)
    assert client.asked[-1] == CELLS[2:]  # only the missing ones
    assert all(t["weather"] for t in answer["towns"]) and answer["retry_s"] == FRESH_S - EACH_S  # the first two, read EACH_S s before


async def test_a_map_moved_a_few_times_in_a_row_has_its_towns_each_time(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    # One request every 4 s left the second view of a gesture without weather, up to 3.5 s on a real screen.
    towns, client, clock = reader
    for i in range(BURST):
        answer = await towns.read([(45.0 + i, 1.0)])
        assert answer["towns"][0]["weather"] is not None and len(client.asked) == i + 1
        clock.now += 1
    # Past the burst a view waits for EACH_S at most, not for the first of the burst to be 20 s old.
    for i in range(BURST):
        wait = (await towns.read([(55.0 + i, 1.0)]))["retry_s"]
        assert wait <= EACH_S
        clock.now += wait
        assert (await towns.read([(55.0 + i, 1.0)]))["towns"][0]["weather"] is not None


async def test_a_screen_left_on_during_an_outage_never_shows_an_old_reading_as_fresh(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    # Each failure gave the reading an age of 14 minutes again: after six hours it was still drawn as the weather of now.
    towns, client, clock = reader
    await towns.read(CELLS[:1])
    client.error, start = VigieConnectionError("down"), clock.now
    while clock.now - start < 2 * KEPT_S:
        clock.now += RETRY_S
        town, age = (await towns.read(CELLS[:1]))["towns"][0], clock.now - start
        assert town["weather"] is None if age > KEPT_S else town["age_s"] == age
    client.error = None
    clock.now += RETRY_S
    assert (await towns.read(CELLS[:1]))["towns"][0]["age_s"] == 0


async def test_a_reading_of_hours_ago_is_never_served_as_the_weather_of_now() -> None:
    # Nobody opened the map since the morning: the forecast held is not drawn while it is read again, it is waited for.
    client, clock, jobs = FakeClient(), Clock(), []
    towns = TownsReader(client, clock, spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1])  # type: ignore[arg-type]
    await towns.read(CELLS[:1])
    clock.now += KEPT_S
    held = await towns.read(CELLS[:1])
    assert held["towns"][0]["age_s"] == KEPT_S and len(jobs) == 1  # within its time: served, read again behind
    await asyncio.gather(*jobs)
    clock.now += KEPT_S + 1
    answer = await towns.read(CELLS[:1])
    assert answer["towns"][0]["age_s"] == 0 and len(client.asked) == 3 and len(jobs) == 1
    clock.now += KEPT_S + 1
    client.error = VigieConnectionError("down")
    answer = await towns.read(CELLS[:1])
    assert answer["towns"][0]["weather"] is None  # not read: unknown, never the one of hours ago


def test_the_pace_is_three_quarters_of_the_limits_of_the_public_server() -> None:
    assert BURST + 60 / EACH_S == SHARE * SERVER_PER_MINUTE  # 5 at once, then one every 6 s: 15 in any minute at most
    assert PER_HOUR == SHARE * SERVER_PER_HOUR  # 75 an hour


async def test_a_map_panned_without_a_pause_never_passes_the_share_of_the_server(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    """Two hours of a screen that asks a new cell every second: the requests that go, counted as the server counts them."""
    towns, client, clock = reader
    sent: list[float] = []
    for i in range(2 * 3600):
        before = len(client.asked)
        await towns.read([(40.0 + (i % 400) * 0.05, -4.0 + (i // 400) * 0.05)])
        sent += [clock.now] * (len(client.asked) - before)
        clock.now += 1
    assert sent, "nothing was asked"
    for start in sent:
        assert sum(1 for at in sent if start <= at < start + 60) <= SHARE * SERVER_PER_MINUTE
        assert sum(1 for at in sent if start <= at < start + 3600) <= SHARE * SERVER_PER_HOUR
    first_hour = [at for at in sent if at < sent[0] + 3600]
    assert len(first_hour) == PER_HOUR  # and it uses the share: the hour's requests go, none is held back by the minute's


async def test_the_share_of_the_hour_is_never_passed(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    towns, client, clock = reader
    first = clock.now
    for i in range(PER_HOUR):
        await towns.read([(40.0 + i * 0.1, 0.0)])
        clock.now += EACH_S
    answer = await towns.read([(50.0, 0.0)])
    assert len(client.asked) == PER_HOUR
    assert answer["paused"] is True and answer["retry_s"] == round(first + 3600 - clock.now)
    clock.now = first + 3600
    answer = await towns.read([(50.0, 0.0)])
    assert len(client.asked) == PER_HOUR + 1 and answer["paused"] is False


async def test_a_429_waits_for_its_retry_after(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    towns, client, clock = reader
    client.error = VigieRateLimitedError("/v1/points: HTTP 429", 120)
    answer = await towns.read(CELLS[:1])
    assert answer["towns"][0]["weather"] is None and answer["retry_s"] == 120
    client.error = None
    clock.now += 119
    await towns.read(CELLS[:1])
    assert len(client.asked) == 1
    clock.now += 1
    answer = await towns.read(CELLS[:1])
    assert len(client.asked) == 2 and answer["towns"][0]["weather"] is not None


@pytest.mark.parametrize(("retry_after", "waits"), [(1, GAP_S), (None, 60), (GAP_S + 10, GAP_S + 10)])
async def test_a_429_never_shortens_the_gap_and_without_a_retry_after_waits_a_minute(
    reader: tuple[TownsReader, FakeClient, Clock], retry_after: int | None, waits: int
) -> None:
    towns, client, clock = reader
    client.error = VigieRateLimitedError("/v1/points: HTTP 429", retry_after)
    answer = await towns.read(CELLS[:1])
    assert answer["towns"][0]["weather"] is None and answer["retry_s"] == waits
    client.error = None
    clock.now += waits - 1
    await towns.read(CELLS[:1])
    assert len(client.asked) == 1  # still waiting
    clock.now += 1
    await towns.read(CELLS[:1])
    assert len(client.asked) == 2


@pytest.mark.parametrize("limited", [True, False])
async def test_a_wait_asked_is_counted_from_the_answer_and_costs_nothing_meanwhile(
    reader: tuple[TownsReader, FakeClient, Clock], limited: bool
) -> None:
    towns, client, clock = reader
    error = VigieRateLimitedError("/v1/points: HTTP 429", 600) if limited else VigieConnectionError("/v1/points: HTTP 503")
    error.retry_after_s = 600
    answered = client.points

    async def slow(*args: Any, **kwargs: Any) -> Any:
        clock.now += 5  # the instance takes its time to say so
        return await answered(*args, **kwargs)

    client.points = slow  # type: ignore[method-assign]
    client.error = error
    await towns.read(CELLS[:1])
    until = clock.now + 600
    while clock.now < until - 60:
        clock.now += 60
        await towns.read(CELLS[:1])
    clock.now = until - 1
    await towns.read(CELLS[:1])
    assert len(client.asked) == 1 and len(towns._sent) == 1
    clock.now = until
    await towns.read(CELLS[:1])
    assert len(client.asked) == 2


async def test_a_failed_request_keeps_what_was_read_and_tries_again_a_minute_later(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    towns, client, clock = reader
    await towns.read(CELLS[:1])
    clock.now += FRESH_S
    client.error = VigieConnectionError("/v1/points: TimeoutError")
    answer = await towns.read(CELLS[:1])
    assert answer["towns"][0]["weather"] is not None and answer["retry_s"] == RETRY_S
    client.error = None
    clock.now += RETRY_S
    await towns.read(CELLS[:1])
    assert len(client.asked) == 3


async def test_two_screens_at_once_make_one_request(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    towns, client, _ = reader
    one, two = await asyncio.gather(towns.read(CELLS), towns.read(CELLS))
    assert len(client.asked) == 1
    assert one["towns"] == two["towns"] and all(t["weather"] for t in two["towns"])


async def test_a_place_the_api_could_not_read_is_asked_again_after_a_minute(reader: tuple[TownsReader, FakeClient, Clock]) -> None:
    towns, client, clock = reader

    async def unread(places: list[tuple[float, float]], *, hours: int, days: int) -> Any:
        client.asked.append(list(places))
        return {**POINTS, "places": [{**POINTS["places"][0], "current": None, "hourly": [], "daily": []}]}

    client.points = unread  # type: ignore[method-assign]
    answer = await towns.read(CELLS[:1])
    assert answer["towns"][0]["weather"] is None and answer["retry_s"] == RETRY_S
    clock.now += RETRY_S
    await towns.read(CELLS[:1])
    assert len(client.asked) == 2


@pytest.fixture
async def biarritz(hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None) -> MockConfigEntry:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    return biarritz_entry


async def test_the_card_asks_the_towns_through_home_assistant(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, biarritz: MockConfigEntry
) -> None:
    aioclient_mock.get(f"{URL}/v1/points", json=POINTS)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "vigie/card/towns", "at": [list(cell) for cell in CELLS]})
    reply = await client.receive_json()
    assert reply["success"], reply
    result = reply["result"]
    assert [(t["lat"], t["lon"]) for t in result["towns"]] == CELLS
    assert result["towns"][0]["weather"]["current"]["temp_c"] == 14.6 and result["language"] == hass.config.language
    asked = [call for call in aioclient_mock.mock_calls if call[1].path == "/v1/points"]
    assert len(asked) == 1
    assert asked[0][1].query.getall("at") == [f"{lat:.4f},{lon:.4f}" for lat, lon in CELLS]
    assert asked[0][1].query["hours"] == "40" and asked[0][1].query["days"] == "4"
    await client.send_json_auto_id({"type": "vigie/card/towns", "at": [[43.5, -1.55]] * 41})
    reply = await client.receive_json()
    assert not reply["success"] and reply["error"]["code"] == "invalid_format"
    await client.send_json_auto_id({"type": "vigie/card/towns", "at": [[95, 0]]})
    reply = await client.receive_json()
    assert not reply["success"] and reply["error"]["code"] == "invalid_format"


# ------------------------------------------------------------------------------------------------ kept on disk, across a restart
class FakeKept:
    """The file of ``kept.py`` in memory: what was written, and what the next start reads back."""

    def __init__(self, stored: dict[str, Any] | None = None) -> None:
        self.stored = stored or {}
        self.writes = 0

    async def async_load(self) -> dict[str, Any]:
        return self.stored

    def save(self, data: Callable[[], dict[str, Any]]) -> None:
        self.writes += 1
        self.stored = data()


class Wall:
    def __init__(self) -> None:
        self.now = 1_795_880_000.0

    def __call__(self) -> float:
        return self.now


async def test_what_was_read_is_kept_and_answers_after_a_restart_without_a_request() -> None:
    client, clock, wall, kept = FakeClient(), Clock(), Wall(), FakeKept()
    towns = TownsReader(client, clock, kept=kept, wall=wall)  # type: ignore[arg-type]
    first = await towns.read(CELLS)
    assert kept.writes == 1 and len(kept.stored["cells"]) == len(CELLS)
    # Home Assistant restarts 5 minutes later: a new reader, a new monotonic clock, the same file.
    wall.now += 300
    again, later = FakeClient(), Clock()
    later.now = 7.0
    restarted = TownsReader(again, later, kept=FakeKept(kept.stored), wall=wall)  # type: ignore[arg-type]
    answer = await restarted.read(CELLS)
    assert again.asked == []  # no request: within their 15 minutes
    assert [{**t, "age_s": None} for t in answer["towns"]] == [{**t, "age_s": None} for t in first["towns"]]
    assert answer["attribution"] == first["attribution"]
    # each reading says how long ago it was read, across the restart (the card draws "now" from it only while it is fresh)
    assert [t["age_s"] for t in first["towns"]] == [0] * len(CELLS) and [t["age_s"] for t in answer["towns"]] == [300] * len(CELLS)
    assert answer["retry_s"] == FRESH_S - 300


async def test_an_old_reading_is_served_at_once_and_read_again_behind() -> None:
    client, clock, wall, kept = FakeClient(), Clock(), Wall(), FakeKept()
    await TownsReader(client, clock, kept=kept, wall=wall).read(CELLS[:2])  # type: ignore[arg-type]
    wall.now += FRESH_S + 600  # a restart 25 minutes later
    jobs: list[Any] = []
    again = FakeClient()
    restarted = TownsReader(again, Clock(), kept=FakeKept(kept.stored), spawn=lambda job: jobs.append(asyncio.ensure_future(job)) or jobs[-1], wall=wall)  # type: ignore[arg-type]
    answer = await restarted.read(CELLS[:2])
    assert all(t["weather"] for t in answer["towns"])  # what was kept, at once
    assert [t["age_s"] for t in answer["towns"]] == [FRESH_S + 600] * 2  # and how old it is: not a reading of now
    assert answer["retry_s"] == 1  # the card asks again in a few seconds (it waits 5 at least)
    await asyncio.gather(*jobs)
    assert again.asked == [CELLS[:2]]  # read again, behind the answer
    fresh = await restarted.read(CELLS[:2])
    assert fresh["retry_s"] == FRESH_S and [t["age_s"] for t in fresh["towns"]] == [0, 0]


async def test_a_reading_older_than_three_hours_or_unreadable_is_not_used() -> None:
    town = town_weather(POINTS["places"][0])
    stored = {"attribution": "x", "cells": [[*CELLS[0], 1_795_880_000 - 3 * 3600, town], [*CELLS[1], "yesterday", town], ["bad"], [*CELLS[2], 1_795_880_000, None]]}
    client = FakeClient()
    answer = await TownsReader(client, Clock(), kept=FakeKept(stored), wall=Wall()).read(CELLS[:3])  # type: ignore[arg-type]
    assert client.asked == [CELLS[:3]]  # all three read, as if nothing was kept
    assert all(t["weather"] for t in answer["towns"])
