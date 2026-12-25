"""The chance of rain of a point in France, ECMWF's asked by its name (ADR 0119).

Zero network calls: Open-Meteo is simulated with ``httpx.MockTransport`` and answers with the recorded answers of
``tests/fixtures/open_meteo_rain_chance/`` (Brest, 2026-12-25, a self-hosted instance: ``best_match`` and ``ecmwf_ifs025`` alone).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

from app.collectors.rain_chance import RAIN_CHANCE_MODEL, rain_chance_params, with_rain_chance
from app.collectors.weather import OpenMeteoCollector
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "open_meteo_rain_chance"
BREST = (48.4, -4.5)
OWN = "http://world.test/v1/forecast"
READ_AT = datetime(2026, 12, 25, 13, 45, tzinfo=timezone.utc).timestamp()


def recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def part_of(request: httpx.Request) -> str:
    params = request.url.params
    if params.get("models") == OpenMeteoCollector.FREEZING_MODEL:
        return "freezing"
    return "hourly" if "past_hours" in params else "daily" if "daily" in params else "now"


def of_the_chance(request: httpx.Request) -> bool:
    return request.url.params.get("models") == RAIN_CHANCE_MODEL


def open_meteo(chance: Optional[Callable[[httpx.Request], httpx.Response]] = None) -> Provider:
    """Open-Meteo answering from the recorded answers; ``chance`` replaces the answers about the chance of ECMWF."""

    def answer(request: httpx.Request) -> httpx.Response:
        if of_the_chance(request):
            return chance(request) if chance is not None else httpx.Response(200, json=recorded(f"ecmwf_{part_of(request)}"))
        if part_of(request) == "freezing":
            return httpx.Response(503)
        return httpx.Response(200, json=recorded(f"best_match_{part_of(request)}"))

    return Provider(answer=answer)


@pytest.fixture()
def own_instance(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN)
    sim_clock.advance(READ_AT - SimClock.EPOCH)
    return sim_clock


def chances(days: list[Any]) -> list[Optional[int]]:
    return [day.rain_probability_pct for day in days]


async def test_the_days_and_the_hours_of_brest_get_the_european_chance(own_instance: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client())
    daily = await collector.fetch_daily(*BREST)
    hourly = await collector.fetch_hourly(*BREST)

    theirs = recorded("ecmwf_daily")["daily"]["precipitation_probability_max"]
    before = recorded("best_match_daily")["daily"]["precipitation_probability_max"]
    assert theirs != before  # the two ensembles do not say the same at Brest, or this test would show nothing
    assert None in before and None not in theirs  # GEFS stops after about ten days there
    assert chances(daily["daily_10d"]) == [round(value) for value in theirs]

    ecmwf = recorded("ecmwf_hourly")["hourly"]["precipitation_probability"]
    given = {point.time_utc: point.precipitation_probability_pct for point in hourly["hourly_all"]}
    offset = recorded("ecmwf_hourly")["utc_offset_seconds"]
    # the value of a label is the chance of the hour before it (Open-Meteo), served under the start of that hour
    starts = [int(datetime.fromisoformat(t).replace(tzinfo=timezone.utc).timestamp()) - offset - 3600 for t in recorded("ecmwf_hourly")["hourly"]["time"]]
    compared = [(given[start], round(value)) for start, value in zip(starts, ecmwf, strict=True) if start in given]
    assert len(compared) > 72 and all(served == value for served, value in compared)


async def test_nothing_but_the_chance_changes(own_instance: SimClock) -> None:
    ours = await OpenMeteoCollector(http_client=open_meteo().client()).fetch_daily(*BREST)
    without = await OpenMeteoCollector(http_client=open_meteo(lambda _request: httpx.Response(503)).client()).fetch_daily(*BREST)
    blank = {"rain_probability_pct": None}
    assert [d.model_copy(update=blank) for d in ours["daily_10d"]] == [d.model_copy(update=blank) for d in without["daily_10d"]]
    assert ours["hourly_cloud_cover"] == without["hourly_cloud_cover"]


@pytest.mark.parametrize(
    "answer",
    [
        lambda _request: httpx.Response(503),
        lambda _request: httpx.Response(200, text="not json"),
        lambda _request: httpx.Response(200, json=[]),
        lambda _request: httpx.Response(200, json={"utc_offset_seconds": 3600, "daily": {"time": None}}),
    ],
    ids=["503", "not json", "a list", "no time"],
)
async def test_a_chance_that_cannot_be_read_leaves_the_weather_and_the_circuit_as_they_were(
    own_instance: SimClock, answer: Callable[[httpx.Request], httpx.Response]
) -> None:
    provider = open_meteo(answer)
    collector = OpenMeteoCollector(http_client=provider.client())
    daily = await collector.fetch_daily(*BREST)
    before = recorded("best_match_daily")["daily"]["precipitation_probability_max"]
    assert chances(daily["daily_10d"]) == [None if value is None else round(value) for value in before]
    assert collector.consecutive_failures == 0


async def test_only_our_own_instance_is_asked(sim_clock: SimClock) -> None:
    """Without one, no request more to the public API, whose quota is counted."""
    sim_clock.advance(READ_AT - SimClock.EPOCH)
    provider = open_meteo()
    await OpenMeteoCollector(http_client=provider.client()).fetch_daily(*BREST)
    assert not any(of_the_chance(request) for request in provider.requests)


@pytest.mark.parametrize(("place", "lat", "lon"), [("Berlin", 52.5, 13.4), ("Lisbon", 38.7, -9.15), ("Fort-de-France", 14.6, -61.05)])
async def test_elsewhere_the_chance_stays_best_match_s(own_instance: SimClock, place: str, lat: float, lon: float) -> None:
    provider = open_meteo()
    await OpenMeteoCollector(http_client=provider.client()).fetch_daily(lat, lon)
    assert not any(of_the_chance(request) for request in provider.requests), place


async def test_the_request_names_one_model_one_variable_and_no_altitude(own_instance: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client())
    await collector.fetch_daily(*BREST, elevation_m=120)
    await collector.fetch_hourly(*BREST, elevation_m=120)
    asked = [dict(request.url.params) for request in provider.requests if of_the_chance(request)]
    place = {"latitude": "48.4", "longitude": "-4.5", "timezone": "auto", "models": "ecmwf_ifs025", "forecast_days": "14"}
    assert asked == [
        {**place, "daily": "precipitation_probability_max"},
        {**place, "hourly": "precipitation_probability", "forecast_hours": "336", "past_hours": "24"},
    ]


def test_the_two_answers_are_joined_by_time() -> None:
    ours = {"utc_offset_seconds": 3600, "daily": {"time": ["2026-12-25", "2026-12-26", "2026-12-27"], "precipitation_probability_max": [10, 20, 30]}}
    theirs = {"utc_offset_seconds": 3600, "daily": {"time": ["2026-12-26", "2026-12-27"], "precipitation_probability_max": [55, None]}}
    assert with_rain_chance("daily", ours, theirs)["daily"]["precipitation_probability_max"] == [10, 55, 30]
    assert ours["daily"]["precipitation_probability_max"] == [10, 20, 30]  # the answer given is not written in


def test_answers_of_two_local_times_are_not_joined() -> None:
    ours = {"utc_offset_seconds": 3600, "daily": {"time": ["2026-12-25"], "precipitation_probability_max": [10]}}
    theirs = {"utc_offset_seconds": 0, "daily": {"time": ["2026-12-25"], "precipitation_probability_max": [55]}}
    assert with_rain_chance("daily", ours, theirs) is ours


def test_the_request_of_the_chance_covers_what_its_part_covers() -> None:
    for part in ("daily", "hourly"):
        params = OpenMeteoCollector.request_params(part, *BREST)
        chance = rain_chance_params(part, params)
        assert {name: chance[name] for name in ("latitude", "longitude", "timezone", "forecast_days")} == {
            name: params[name] for name in ("latitude", "longitude", "timezone", "forecast_days")
        }
