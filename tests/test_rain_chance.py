"""The chance of rain of a point in France, ECMWF's asked by its name (ADR 0119).

Zero network calls: Open-Meteo is simulated with ``httpx.MockTransport`` and answers with the recorded answers of
``tests/fixtures/open_meteo_rain_chance/`` (Brest, 2026-12-25, a self-hosted instance: ``best_match`` and ``ecmwf_ifs025`` alone).
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

from app.attribution import CREDITS
from app.collectors import open_meteo_hosts, rain_chance
from app.collectors.meteofrance_weather import with_uv_and_rain_probability
from app.collectors.rain_chance import (
    RAIN_CHANCE_AT_ONCE,
    RAIN_CHANCE_KEEP_S,
    RAIN_CHANCE_MODEL,
    RAIN_CHANCE_PAUSE_S,
    RAIN_CHANCE_RETRY_S,
    RAIN_CHANCE_TTL_S,
    corrected_hour,
    parse_rain_chance,
)
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DeviceType, HourlyWeatherPoint
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).parent / "fixtures" / "open_meteo_rain_chance"
BREST = (48.4, -4.5)
OWN = "http://world.test/v1/forecast"
READ_AT = datetime(2026, 12, 25, 13, 39, 37, tzinfo=timezone.utc).timestamp()
Answer = Callable[[httpx.Request], httpx.Response]


def recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def part_of(request: httpx.Request) -> str:
    params = request.url.params
    if params.get("models") == RAIN_CHANCE_MODEL:
        return "chance"
    if params.get("models") == OpenMeteoCollector.FREEZING_MODEL:
        return "freezing"
    return "hourly" if "past_hours" in params else "daily" if "daily" in params else "now"


def refused(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(503)


def open_meteo(chance: Optional[Answer] = None, best_match: Optional[Answer] = None) -> Provider:
    """Open-Meteo answering from the recorded answers; ``chance`` and ``best_match`` replace those of each."""

    def answer(request: httpx.Request) -> httpx.Response:
        part = part_of(request)
        if part == "chance":
            return chance(request) if chance is not None else httpx.Response(200, json=recorded("ecmwf"))
        if part == "freezing":
            return httpx.Response(503)
        return best_match(request) if best_match is not None else httpx.Response(200, json=recorded(f"best_match_{part}"))

    return Provider(answer=answer)


def asked(provider: Provider) -> int:
    return sum(part_of(request) == "chance" for request in provider.requests)


@pytest.fixture()
def own_instance(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN)
    sim_clock.advance(READ_AT - SimClock.EPOCH)
    return sim_clock


def of_days(part: dict[str, Any]) -> list[Optional[int]]:
    return [day.rain_probability_pct for day in part["daily_10d"]]


SHARE = "precipitation_probability_3h_pct"


def of_hours(part: dict[str, Any], key: str = "hourly_all", name: str = "precipitation_probability_pct") -> dict[int, Optional[int]]:
    return {point.time_utc: getattr(point, name) for point in part[key]}


def recorded_days(name: str) -> list[Optional[int]]:
    return recorded(name)["daily"]["precipitation_probability_max"]


def recorded_hours(name: str) -> dict[int, Optional[int]]:
    """The recorded chances by the start of their hour: the value of a label is that of the hour before it (Open-Meteo)."""
    answer = recorded(name)
    return {
        int(datetime.fromisoformat(label).replace(tzinfo=timezone.utc).timestamp()) - answer["utc_offset_seconds"] - 3600: value
        for label, value in zip(answer["hourly"]["time"], answer["hourly"]["precipitation_probability"], strict=True)
    }


# ------------------------------------------------------------------------------------------------ what is served


async def test_the_days_and_the_hours_of_brest_get_the_european_chance(own_instance: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client())
    daily, hourly = await asyncio.gather(collector.fetch_daily(*BREST), collector.fetch_hourly(*BREST))

    assert recorded_days("ecmwf") != recorded_days("best_match_daily")  # else this test would show nothing
    assert None in recorded_days("best_match_daily") and None not in recorded_days("ecmwf")  # GEFS stops after about ten days there
    assert of_days(daily) == recorded_days("ecmwf")
    theirs = recorded_hours("ecmwf")
    for key, name in (("hourly_all", SHARE), ("medium_hours", "precipitation_probability_pct")):
        shares = of_hours(hourly, key, name)
        compared = [start for start in shares if start in theirs]
        assert len(compared) > 24 and all(shares[start] == theirs[start] for start in compared), key
    assert asked(provider) == 1  # the days and the hours, asked together, share one read


async def test_the_whole_point_gets_it_too(own_instance: SimClock) -> None:
    """``fetch_point``: the weather of a place in France when the gateway of the Météo-France models does not answer."""
    now = {"utc_offset_seconds": 3600, "current": {"temperature_2m": 9.0}}
    provider = open_meteo(
        best_match=lambda request: httpx.Response(200, json=now if part_of(request) == "now" else recorded("best_match_daily"))
    )
    point = await OpenMeteoCollector(http_client=provider.client()).fetch_point(*BREST)
    assert of_days(point) == recorded_days("ecmwf")


async def test_nothing_but_the_chance_changes(own_instance: SimClock) -> None:
    ours, without = (OpenMeteoCollector(http_client=open_meteo(chance).client()) for chance in (None, refused))
    day, hour = {"rain_probability_pct": None}, {"precipitation_probability_pct": None, SHARE: None}
    a, b = await ours.fetch_daily(*BREST), await without.fetch_daily(*BREST)
    assert of_days(a) != of_days(b)
    assert [d.model_copy(update=day) for d in a["daily_10d"]] == [d.model_copy(update=day) for d in b["daily_10d"]]
    assert {k: v for k, v in a.items() if k != "daily_10d"} == {k: v for k, v in b.items() if k != "daily_10d"}
    a, b = await ours.fetch_hourly(*BREST), await without.fetch_hourly(*BREST)
    assert of_hours(a) != of_hours(b)
    for key in ("hourly_all", "medium_hours"):
        assert [h.model_copy(update=hour) for h in a[key]] == [h.model_copy(update=hour) for h in b[key]]
    series = {"hourly_all", "medium_hours"}
    assert {k: v for k, v in a.items() if k not in series} == {k: v for k, v in b.items() if k not in series}


# ------------------------------------------------------------------------------------------------ the chance of one hour (ADR 0120)


@pytest.mark.parametrize(
    ("lead_h", "expected"),
    [
        (9, {5: 3, 10: 5, 20: 7, 30: 10, 40: 13, 50: 15, 60: 19, 70: 23, 80: 29, 90: 40, 100: 74}),
        (24, {5: 3, 10: 5, 20: 8, 30: 11, 40: 14, 50: 17, 60: 21, 70: 25, 80: 32, 90: 44, 100: 78}),
        (72, {5: 3, 10: 6, 20: 9, 30: 13, 40: 17, 50: 22, 60: 27, 70: 33, 80: 42, 90: 56, 100: 87}),
    ],
)
def test_the_correction_is_the_one_measured(lead_h: int, expected: dict[int, int]) -> None:
    """The table of the ADR, worked out apart from this code."""
    assert {share: corrected_hour(share, lead_h) for share in expected} == expected


def test_the_correction_only_lowers_and_keeps_the_order() -> None:
    for lead_h in (-24, 0, 9, 15, 48, 96, 144, 300):
        corrected = [corrected_hour(share, lead_h) for share in range(101)]
        assert corrected[0] == 0 and corrected == sorted(corrected)
        assert all(value <= share for share, value in enumerate(corrected))
        assert corrected[1] == 1  # a chance is never turned into none
    assert corrected_hour(60, -24) == corrected_hour(60, 9) and corrected_hour(60, 300) == corrected_hour(60, 144)


async def test_the_hours_of_brest_are_corrected_not_the_days_nor_the_three_hour_steps(own_instance: SimClock) -> None:
    collector = OpenMeteoCollector(http_client=open_meteo().client())
    hourly = await collector.fetch_hourly(*BREST)
    chances, shares = of_hours(hourly), of_hours(hourly, name=SHARE)
    known = {start: share for start, share in shares.items() if share is not None}
    # The run is taken as 15 hours old when it is read (``RUN_AGE_H``).
    assert {start: chances[start] for start in known} == {
        start: corrected_hour(share, (start - READ_AT) / 3600 + 15) for start, share in known.items()
    }
    assert any((chances[start] or 0) < share / 2 for start, share in known.items() if share >= 20)  # else this would show nothing
    assert set(of_hours(hourly, "medium_hours", SHARE).values()) == {None}  # a share beside a chance says that it was corrected
    assert of_days(await collector.fetch_daily(*BREST)) == recorded_days("ecmwf")


async def test_a_corrected_hour_does_not_move_while_its_read_is_kept(own_instance: SimClock) -> None:
    collector = OpenMeteoCollector(http_client=open_meteo().client())
    first = of_hours(await collector.fetch_hourly(*BREST))
    own_instance.advance(RAIN_CHANCE_TTL_S - 1)
    assert of_hours(await collector.fetch_hourly(*BREST)) == first


@pytest.mark.parametrize("corrected", [True, False])
async def test_the_hours_of_the_french_models_take_the_chance_its_share_and_its_credit(own_instance: SimClock, corrected: bool) -> None:
    public = await OpenMeteoCollector(http_client=open_meteo(None if corrected else refused).client()).fetch_hourly(*BREST)
    hours = [HourlyWeatherPoint(time_utc=point.time_utc, temp_c=9.0) for point in public["hourly_all"]]
    bundle = with_uv_and_rain_probability({"hourly_all": hours, "attribution": "Source: Météo-France"}, public)
    assert bundle is not None
    assert of_hours(bundle) == of_hours(public) and of_hours(bundle, name=SHARE) == of_hours(public, name=SHARE)
    assert (CREDITS["hourly_rain_chance"].text in bundle["attribution"]) is corrected


@pytest.mark.parametrize("corrected", [True, False])
async def test_the_answers_say_whose_figure_it_is(own_instance: SimClock, tmp_path: Path, corrected: bool) -> None:
    """The weather of Open-Meteo alone (no gateway of the Météo-France models), through ``/v1/point`` and ``/v1/points``."""

    def weather(request: httpx.Request) -> httpx.Response:
        now = {"utc_offset_seconds": 3600, "current": {"time": "2026-12-25T14:30", "temperature_2m": 9.0, "weather_code": 3}}
        return httpx.Response(200, json=now if part_of(request) == "now" else recorded(f"best_match_{part_of(request)}"))

    provider = open_meteo(None if corrected else refused, best_match=weather)
    service = make_service(tmp_path / "credit.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))
    point = await service.build_point_response(*BREST, device_type=DeviceType.GENERIC, compact=False)
    points = await service.build_points_response([BREST], hours=6)
    assert point.hourly and len(points.places[0].hourly) == 6
    assert any(hour.precipitation_probability_3h_pct is not None for hour in point.hourly) is corrected
    theirs = [hour.precipitation_probability_pct for hour in point.hourly[:6]]
    assert [hour.precipitation_probability_pct for hour in points.places[0].hourly] == theirs and None not in theirs
    credit = CREDITS["hourly_rain_chance"].text
    assert (credit in (point.weather_attribution or "")) is corrected and (credit in (points.attribution or "")) is corrected


# ------------------------------------------------------------------------------------------------ when it cannot be read


@pytest.mark.parametrize(
    "answer",
    [
        refused,
        lambda _request: httpx.Response(200, text="not json"),
        lambda _request: httpx.Response(200, json=[]),
        lambda _request: httpx.Response(200, json={"utc_offset_seconds": 3600, "daily": {"time": 5}, "hourly": {"time": None}}),
        lambda _request: httpx.Response(
            200,
            json={
                "utc_offset_seconds": 3600,
                "daily": {"time": ["2026-12-25"], "precipitation_probability_max": [None]},
                "hourly": {"time": ["2026-12-25T15:00"], "precipitation_probability": [None]},
            },
        ),
    ],
    ids=["503", "not json", "a list", "no times", "no value at all"],
)
async def test_a_chance_that_cannot_be_read_leaves_the_weather_and_the_circuit_as_they_were(
    own_instance: SimClock, answer: Answer, caplog: pytest.LogCaptureFixture
) -> None:
    provider = open_meteo(answer)
    collector = OpenMeteoCollector(http_client=provider.client())
    with caplog.at_level(logging.WARNING, logger="vigie.collectors"):
        assert of_days(await collector.fetch_daily(*BREST)) == recorded_days("best_match_daily")
        served = of_hours(await collector.fetch_hourly(*BREST))
        await collector.fetch_daily(48.6, -4.5)  # another cell, the same failure
    theirs = recorded_hours("best_match_hourly")
    assert all(served[start] == theirs[start] for start in served if start in theirs)  # another ensemble's: not corrected
    assert set(of_hours(await collector.fetch_hourly(*BREST), name=SHARE).values()) == {None}
    assert collector.consecutive_failures == 0
    said = [record.getMessage() for record in caplog.records if "chance of rain" in record.getMessage()]
    assert len(said) == 1 and "world.test" not in said[0] and "48.4" not in said[0]  # once an hour, neither the address nor the place


async def test_a_failed_read_is_made_again_after_its_delay_not_with_the_part(own_instance: SimClock) -> None:
    """The hours are kept 6 hours: one failure must not leave them another ensemble's chance that long."""
    failing = [True]
    provider = open_meteo(lambda _request: refused(_request) if failing[0] else httpx.Response(200, json=recorded("ecmwf")))
    collector = OpenMeteoCollector(http_client=provider.client())
    first = of_hours(await collector.fetch_hourly(*BREST))
    failing[0] = False
    assert of_hours(await collector.fetch_hourly(*BREST)) == first and asked(provider) == 1  # held
    own_instance.advance(RAIN_CHANCE_RETRY_S + 1)
    again = of_hours(await collector.fetch_hourly(*BREST))
    assert asked(provider) == 2 and again != first
    assert sum(part_of(request) == "hourly" for request in provider.requests) == 1  # the part itself was not read again


async def test_the_last_chance_read_stands_for_six_hours_when_it_cannot_be_read_again(own_instance: SimClock) -> None:
    failing = [False]
    provider = open_meteo(lambda _request: refused(_request) if failing[0] else httpx.Response(200, json=recorded("ecmwf")))
    collector = OpenMeteoCollector(http_client=provider.client())
    await collector.fetch_daily(*BREST)
    failing[0] = True
    own_instance.advance(RAIN_CHANCE_TTL_S + 1)
    assert of_days(await collector.fetch_daily(*BREST)) == recorded_days("ecmwf")
    assert asked(provider) == 2
    own_instance.advance(RAIN_CHANCE_KEEP_S)
    assert of_days(await collector.fetch_daily(*BREST)) == recorded_days("best_match_daily")


async def test_a_slow_instance_does_not_hold_up_the_weather(own_instance: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    """The caller waits for the chance ``RAIN_CHANCE_WAIT_S`` at most; the read goes on and serves the next one."""
    monkeypatch.setattr(rain_chance, "RAIN_CHANCE_WAIT_S", 0.02)
    ready, seen = asyncio.Event(), []

    async def answer(request: httpx.Request) -> httpx.Response:
        part = part_of(request)
        seen.append(part)
        if part == "chance":
            await ready.wait()
            return httpx.Response(200, json=recorded("ecmwf"))
        return httpx.Response(200, json=recorded("best_match_daily"))

    collector = OpenMeteoCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    first = await asyncio.wait_for(collector.fetch_daily(*BREST), 1.0)
    assert of_days(first) == recorded_days("best_match_daily")
    ready.set()
    assert of_days(await collector.fetch_daily(*BREST)) == recorded_days("ecmwf")
    assert seen.count("chance") == 1 and seen.count("daily") == 1


async def test_a_slow_instance_keeps_its_places_for_the_weather(own_instance: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    """Many cells at once while the chance hangs: two reads at most are sent, the weather of all of them and of a place elsewhere is served,
    and once one is late the ones that waited for their turn are not sent."""
    monkeypatch.setattr(rain_chance, "RAIN_CHANCE_WAIT_S", 0.02)
    late, sent = asyncio.Event(), []

    async def answer(request: httpx.Request) -> httpx.Response:
        if part_of(request) == "chance":
            sent.append(request)
            await late.wait()
            raise httpx.ReadTimeout("late", request=request)
        return httpx.Response(200, json=recorded("best_match_daily"))

    collector = OpenMeteoCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    cells = [(43.0 + step / 10, 1.0) for step in range(12)]
    async with asyncio.timeout(5.0):
        parts = await asyncio.gather(*(collector.fetch_daily(*cell) for cell in cells))
        assert [of_days(part) for part in parts] == [recorded_days("best_match_daily")] * len(cells)
        await collector.fetch_daily(35.7, 139.7)  # Tokyo, where the chance is not even asked
        assert len(sent) == RAIN_CHANCE_AT_ONCE and len(collector.rain_chance._reading) == len(cells)
        late.set()
        await asyncio.gather(*collector.rain_chance._reading.values())
    assert len(sent) == RAIN_CHANCE_AT_ONCE and not collector.rain_chance._reading


async def test_a_late_chance_is_not_asked_again_for_a_minute_and_does_not_set_the_instance_aside(own_instance: SimClock) -> None:
    def late(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("late", request=request)

    provider = open_meteo(late)
    collector = OpenMeteoCollector(http_client=provider.client())
    for step in range(6):
        await collector.fetch_daily(43.4 + step, 2.0)
    assert asked(provider) == 1  # the slowness is the instance's: no other cell is asked
    for step in range(6):
        own_instance.advance(RAIN_CHANCE_PAUSE_S)
        await collector.rain_chance.at(43.4 + step, 2.0)
    assert asked(provider) == 7
    assert not open_meteo_hosts._HOST_PAUSED_UNTIL and not collector.self_hosted_paused_until and not collector.self_hosted_late_in_a_row


async def test_a_late_chance_leaves_the_one_that_is_kept(own_instance: SimClock) -> None:
    slow = [False]

    def answer(request: httpx.Request) -> httpx.Response:
        if slow[0]:
            raise httpx.ReadTimeout("late", request=request)
        return httpx.Response(200, json=recorded("ecmwf"))

    collector = OpenMeteoCollector(http_client=open_meteo(answer).client())
    await collector.fetch_daily(*BREST)
    slow[0] = True
    own_instance.advance(RAIN_CHANCE_TTL_S + 1)
    for _ in range(2):  # the read that is late, then the pause
        assert of_days(await collector.fetch_daily(*BREST)) == recorded_days("ecmwf")


async def test_when_the_instance_is_left_aside_the_chance_is_not_asked(own_instance: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client())
    collector.self_hosted_paused_until[collector.BASE_URL] = own_instance.monotonic() + 60
    assert of_days(await collector.fetch_daily(*BREST)) == recorded_days("best_match_daily")  # the public API's
    assert asked(provider) == 0
    own_instance.advance(60)
    assert of_days(await collector.fetch_daily(*BREST)) == recorded_days("ecmwf")  # asked as soon as the instance is, not five minutes later


def test_a_loop_that_was_closed_does_not_leave_its_cell_unread(own_instance: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rain_chance, "RAIN_CHANCE_WAIT_S", 0.02)
    hanging = [True]

    async def answer(request: httpx.Request) -> httpx.Response:
        if hanging[0]:
            await asyncio.Event().wait()
        return httpx.Response(200, json=recorded("ecmwf"))

    collector = OpenMeteoCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    chances = []
    for _ in range(2):
        loop = asyncio.new_event_loop()
        chances.append(loop.run_until_complete(collector.rain_chance.at(*BREST)))
        left = asyncio.all_tasks(loop)
        for task in left:  # ended without a word, as with a loop that is dropped
            task._log_destroy_pending = False  # type: ignore[attr-defined]
        loop.close()
        hanging[0] = False
    assert chances[0] is None and chances[1] is not None


# ------------------------------------------------------------------------------------------------ where and how it is asked


async def test_only_our_own_instance_is_asked(sim_clock: SimClock) -> None:
    """Without one, no request more to the public API, whose quota is counted."""
    sim_clock.advance(READ_AT - SimClock.EPOCH)
    provider = open_meteo()
    await OpenMeteoCollector(http_client=provider.client()).fetch_daily(*BREST)
    assert asked(provider) == 0


@pytest.mark.parametrize(("place", "lat", "lon"), [("Berlin", 52.5, 13.4), ("Lisbon", 38.7, -9.15), ("Fort-de-France", 14.6, -61.05)])
async def test_elsewhere_the_chance_stays_best_match_s(own_instance: SimClock, place: str, lat: float, lon: float) -> None:
    provider = open_meteo()
    await OpenMeteoCollector(http_client=provider.client()).fetch_daily(lat, lon)
    assert asked(provider) == 0, place


async def test_one_request_without_the_altitude_serves_every_altitude_of_a_place(own_instance: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client())
    for elevation in (120, 900, None):
        await collector.fetch_daily(*BREST, elevation_m=elevation)
        await collector.fetch_hourly(*BREST, elevation_m=elevation)
    requests = [dict(request.url.params) for request in provider.requests if part_of(request) == "chance"]
    assert requests == [
        {
            "latitude": "48.4", "longitude": "-4.5", "timezone": "auto", "models": "ecmwf_ifs025",
            "daily": "precipitation_probability_max", "hourly": "precipitation_probability",
            "forecast_days": "14", "forecast_hours": "336", "past_hours": "24",
        }
    ]  # fmt: skip


async def test_the_cells_kept_are_bounded(own_instance: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rain_chance, "RAIN_CHANCE_MAX_CELLS", 2)
    collector = OpenMeteoCollector(http_client=open_meteo().client())
    for lat in (44.0, 45.0, 46.0):
        await collector.rain_chance.at(lat, 2.0)
    assert list(collector.rain_chance._kept) == [(45.0, 2.0), (46.0, 2.0)] and not collector.rain_chance._reading


def test_an_hour_or_a_day_without_a_value_is_unknown() -> None:
    chance = parse_rain_chance(
        {
            "utc_offset_seconds": 7200,
            "hourly": {"time": ["2026-07-01T02:00", "2026-07-01T03:00", "2026-07-01T04:00"], "precipitation_probability": [10, None, 101]},
            "daily": {"time": ["2026-07-01", "2026-07-02"], "precipitation_probability_max": [40, None]},
        },
        read_at=0.0,
        read_utc=0.0,
    )
    start = int(datetime(2026, 6, 30, 23, tzinfo=timezone.utc).timestamp())  # 01:00 to 02:00 in Paris
    assert [chance.of_hour(start + 3600 * k) for k in (-1, 0, 1, 2, 3)] == [None, 10, None, 100, None]
    assert chance.of_hour(start + 60) is None
    assert chance.days == {"2026-07-01": 40}
