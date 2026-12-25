"""DWD ICON-D2 asked by its name in the Netherlands and the west of Germany, ``best_match`` for what it leaves unknown (ADR 0071).

Zero network calls: Open-Meteo is simulated with ``httpx.MockTransport`` and answers with the recorded answers of
``tests/fixtures/open_meteo_icon_d2/`` (Amsterdam, 2026-11-30, ICON-D2 alone and ``best_match``).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

from app.collectors.base import CircuitState
from app.collectors.named_models import ICON_D2_NETHERLANDS, ICON_D2_WESTERN_GERMANY, NamedModel, named_model_at
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DeviceType
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).parent / "fixtures" / "open_meteo_icon_d2"
AMSTERDAM = (52.35, 4.9)  # a cell of the 0.05-degree grid, where the answers were recorded
MUENSTER = (51.96, 7.63)
READ_AT = datetime(2026, 11, 30, 10, 50, tzinfo=timezone.utc).timestamp()  # when they were read


def recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def part_of(request: httpx.Request) -> str:
    params = request.url.params
    if params.get("models") == OpenMeteoCollector.FREEZING_MODEL:
        return "freezing"
    if "past_hours" in params:
        return "hourly"
    return "daily" if "daily" in params else "now"


def gfs_levels() -> dict[str, Any]:
    """The answer of the freezing level of GFS (ADR 0103), made up: the hours of the recorded hourly part of ``best_match``, 900 m
    plus 10 m an hour (the recorded answers have none of their own: they were read before GFS gave it)."""
    times = recorded("best_match_hourly")["hourly"]["time"]
    return {"utc_offset_seconds": recorded("best_match_hourly")["utc_offset_seconds"],
            "hourly": {"time": times, "freezing_level_height": [900.0 + 10 * i for i in range(len(times))]}}


def open_meteo(icon_d2: Optional[Callable[[str], httpx.Response]] = None) -> Provider:
    """Open-Meteo answering each part from the recorded answers; ``icon_d2`` replaces the answers of ``models=icon_d2``, and GFS
    answers its freezing levels (``gfs_levels``)."""

    def answer(request: httpx.Request) -> httpx.Response:
        part = part_of(request)
        if part == "freezing":
            return httpx.Response(200, json=gfs_levels())
        if request.url.params.get("models") == "icon_d2":
            return icon_d2(part) if icon_d2 is not None else httpx.Response(200, json=recorded(f"icon_d2_{part}"))
        assert "models" not in request.url.params
        return httpx.Response(200, json=recorded(f"best_match_{part}"))

    return Provider(answer=answer)


@pytest.fixture()
def at_reading(sim_clock: SimClock) -> SimClock:
    sim_clock.advance(READ_AT - SimClock.EPOCH)
    return sim_clock


# ------------------------------------------------------------------------------------------------ where


@pytest.mark.parametrize(
    ("place", "lat", "lon", "named"),
    [
        ("Amsterdam", 52.35, 4.9, ICON_D2_NETHERLANDS),
        ("Rotterdam", 51.9, 4.5, ICON_D2_NETHERLANDS),
        ("Groningen", 53.2, 6.55, ICON_D2_NETHERLANDS),
        ("Den Helder", 52.95, 4.75, ICON_D2_NETHERLANDS),
        ("Emden", 53.35, 7.2, ICON_D2_WESTERN_GERMANY),
        ("Kleve", 51.8, 6.15, ICON_D2_WESTERN_GERMANY),
        ("Muenster", 51.95, 7.65, ICON_D2_WESTERN_GERMANY),
        ("Dortmund, the first cell north of the box of PIAF", 51.55, 7.45, ICON_D2_WESTERN_GERMANY),
        ("Osnabrueck (east of the branch of best_match, which gives ICON-D2 there)", 52.3, 8.05, None),
        ("Hamburg", 53.55, 10.0, None),
        ("Cologne (inside the box of PIAF)", 50.95, 6.95, None),
        ("Eindhoven (inside the box of PIAF)", 51.45, 5.45, None),
        ("Brussels", 50.85, 4.35, None),
        ("the North Sea, far from the coast", 53.0, 3.5, None),
        ("Berlin", 52.5, 13.4, None),
        ("London", 51.5, -0.1, None),
        ("Bonaire (Caribbean Netherlands)", 12.15, -68.25, None),
    ],
)
def test_icon_d2_is_named_in_the_netherlands_and_the_west_of_germany_outside_the_box_of_piaf(
    place: str, lat: float, lon: float, named: Optional[NamedModel]
) -> None:
    assert named_model_at(lat, lon) is named, place


def test_a_request_of_icon_d2_names_it_and_weighs_what_the_same_request_of_best_match_weighs() -> None:
    collector = OpenMeteoCollector()
    for part in ("now", "daily", "hourly"):
        plain = OpenMeteoCollector.request_params(part, *AMSTERDAM)
        named = OpenMeteoCollector.request_params(part, *AMSTERDAM, model="icon_d2")
        assert "models" not in plain
        assert named == {**plain, "models": "icon_d2"}
        assert collector.call_weight(named) == collector.call_weight(plain)
    assert collector.cache_keys_for(*AMSTERDAM) == ("om-now:52.35,4.9", "om-daily:52.35,4.9")
    assert collector.cache_keys_for(*AMSTERDAM, model="icon_d2") == ("om-now-icon_d2:52.35,4.9", "om-daily-icon_d2:52.35,4.9")
    assert collector.hourly_cache_key_for(*AMSTERDAM, model="icon_d2") == "om-hourly-icon_d2:52.35,4.9"


# ------------------------------------------------------------------------------------------------ the forecast of a point


async def test_amsterdam_takes_icon_d2_where_it_has_values_and_best_match_for_the_rest(at_reading: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)

    bundle = await collector.fetch_point(*AMSTERDAM)

    assert len(provider.requests) == 4
    assert sorted((part_of(r), r.url.params.get("models", "")) for r in provider.requests) == [
        ("daily", ""), ("daily", "icon_d2"), ("now", ""), ("now", "icon_d2"),
    ]
    assert bundle["provider_name"] == "Open-Meteo (DWD ICON-D2)"
    assert not bundle.get("stale")

    # The current conditions are ICON-D2's; it has no UV index, which stays best_match's.
    icon_now = OpenMeteoCollector.parse_now(recorded("icon_d2_now"))
    best_now = OpenMeteoCollector.parse_now(recorded("best_match_now"))
    current = bundle["current"]
    assert icon_now["current"].temp_c != best_now["current"].temp_c  # the answers differ, so the test can tell them apart
    assert current.model_dump(exclude={"uv_index"}) == icon_now["current"].model_dump(exclude={"uv_index"})
    assert icon_now["current"].uv_index is None and current.uv_index == best_now["current"].uv_index is not None
    assert bundle["rain_next_60m"] == icon_now["rain_next_60m"]
    assert bundle["rain_next_60m_start_utc"] == icon_now["rain_next_60m_start_utc"]

    # Today and tomorrow are ICON-D2's (it covers them whole), their UV best_match's; the days after are best_match's.
    icon_days = OpenMeteoCollector.parse_daily(recorded("icon_d2_daily"))["daily_10d"]
    best_days = OpenMeteoCollector.parse_daily(recorded("best_match_daily"))["daily_10d"]
    days = bundle["daily_10d"]
    assert len(days) == 14
    assert [d.tmax for d in icon_days[:3]] != [d.tmax for d in best_days[:3]]
    for day, icon, best in zip(days[:2], icon_days, best_days, strict=False):
        assert day.model_dump(exclude={"uv_max"}) == icon.model_dump(exclude={"uv_max"})
        assert icon.uv_max is None and day.uv_max == best.uv_max is not None
    assert icon_days[2].tmax is None
    assert days[2:] == best_days[2:]

    # The 48 hours of cloud cover are ICON-D2's.
    assert [cover for _, cover in bundle["hourly_cloud_cover"]] == recorded("icon_d2_daily")["hourly"]["cloud_cover"]


async def test_each_part_of_icon_d2_has_its_own_cache_entry(at_reading: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)

    first = await collector.fetch_point(*AMSTERDAM)
    again = await collector.fetch_point(52.351, 4.901)  # the same cell
    assert len(provider.requests) == 4
    assert again == first

    at_reading.advance(collector.ttl_seconds + 1)  # the "now" parts expire, the "daily" parts do not
    await collector.fetch_point(*AMSTERDAM)
    assert sorted((part_of(r), r.url.params.get("models", "")) for r in provider.requests[4:]) == [("now", ""), ("now", "icon_d2")]


async def test_the_detailed_hours_are_icon_d2_s_where_it_has_a_temperature(at_reading: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)

    hours = (await collector.fetch_hourly(*AMSTERDAM))["hourly_all"]

    assert sorted(r.url.params.get("models") or "" for r in provider.requests) == ["", "gfs_global", "icon_d2"]
    # The freezing level of every hour is GFS's (ADR 0103), those of ICON-D2 too.
    assert [h.freezing_level_m for h in hours] == [round(v) for v in gfs_levels()["hourly"]["freezing_level_height"]]
    icon = recorded("icon_d2_hourly")["hourly"]
    best = recorded("best_match_hourly")["hourly"]
    assert len(hours) == len(best["time"]) == 96
    covered = [i for i, t in enumerate(icon["temperature_2m"]) if t is not None]
    assert covered == list(range(72))  # 24 past hours and 48 ahead: the runs of ICON-D2 reach 48 hours
    assert [hours[i].temp_c for i in covered] == [icon["temperature_2m"][i] for i in covered]
    assert [hours[i].temp_c for i in range(72, 96)] == best["temperature_2m"][72:]
    # ICON-D2 has no UV index: every hour keeps best_match's.
    assert all(v is None for v in icon["uv_index"])
    parsed_best = OpenMeteoCollector.parse_hourly(recorded("best_match_hourly"))["hourly_all"]
    assert [h.uv_index for h in hours] == [h.uv_index for h in parsed_best]


async def test_a_west_german_point_reads_the_quarters_of_icon_d2_not_the_hour_cut_in_four(at_reading: SimClock) -> None:
    """Muenster: ``best_match`` reads no quarter-hour model there (ADR 0071, amendment of 2026-12-25). The rain of the two "now"
    answers is made up after what our instance gave that day: an hour cut in four against the four quarters of ICON-D2."""

    def answer(request: httpx.Request) -> httpx.Response:
        part = part_of(request)
        named = request.url.params.get("models") == "icon_d2"
        payload = recorded(f"{'icon_d2' if named else 'best_match'}_{part}")
        if part == "now":
            quarters = [0.0, 0.4, 0.0, 0.0] if named else [0.1, 0.1, 0.1, 0.1]
            payload["minutely_15"] = {**payload["minutely_15"], "precipitation": quarters}
        return httpx.Response(200, json=payload)

    provider = Provider(answer=answer)
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)

    bundle = await collector.fetch_point(*MUENSTER)

    assert sorted((part_of(r), r.url.params.get("models", "")) for r in provider.requests) == [
        ("daily", ""), ("daily", "icon_d2"), ("now", ""), ("now", "icon_d2"),
    ]
    assert {(r.url.params["latitude"], r.url.params["longitude"]) for r in provider.requests} == {("51.95", "7.65")}
    assert bundle["rain_next_60m"] == [0.0, 0.4, 0.0, 0.0]
    assert bundle["provider_name"] == "Open-Meteo (DWD ICON-D2)"


async def test_outside_the_named_areas_only_best_match_is_asked(at_reading: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)

    for lat, lon in ((52.5, 13.4), (51.45, 5.45), (50.85, 4.35)):  # Berlin, Eindhoven (box of PIAF), Brussels
        bundle = await collector.fetch_point(lat, lon)
        assert bundle["provider_name"] == "Open-Meteo"
        await collector.fetch_hourly(lat, lon)
    # now, daily and hourly of best_match at each place, and the freezing level of GFS read with the hourly part (ADR 0103)
    assert len(provider.requests) == 12
    assert sorted(r.url.params.get("models", "") for r in provider.requests) == [""] * 9 + ["gfs_global"] * 3


# ------------------------------------------------------------------------------------------------ when ICON-D2 fails


async def test_when_icon_d2_fails_the_weather_is_best_match_s(at_reading: SimClock) -> None:
    provider = open_meteo(icon_d2=lambda part: httpx.Response(503))
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)

    bundle = await collector.fetch_point(*AMSTERDAM)
    hours = (await collector.fetch_hourly(*AMSTERDAM))["hourly_all"]

    assert bundle["provider_name"] == "Open-Meteo"
    assert bundle["current"].temp_c == recorded("best_match_now")["current"]["temperature_2m"]
    assert [d.tmax for d in bundle["daily_10d"]] == recorded("best_match_daily")["daily"]["temperature_2m_max"]
    assert [h.temp_c for h in hours] == recorded("best_match_hourly")["hourly"]["temperature_2m"]


async def test_icon_d2_without_a_current_temperature_is_not_a_failure_of_open_meteo(at_reading: SimClock) -> None:
    def icon_d2(part: str) -> httpx.Response:
        payload = recorded(f"icon_d2_{part}")
        if part == "now":
            payload["current"]["temperature_2m"] = None
        return httpx.Response(200, json=payload)

    provider = open_meteo(icon_d2=icon_d2)
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)

    bundle: dict[str, Any] = {}
    for _ in range(collector.failure_threshold + 1):
        bundle = await collector.fetch_point(*AMSTERDAM)
        at_reading.advance(collector.ttl_seconds + 1)

    # The circuit breaker, shared with best_match, never saw a failure.
    assert collector.consecutive_failures == 0 and collector.circuit_state == CircuitState.CLOSED
    # The current conditions are best_match's; the days ICON-D2 covers are still its own.
    assert bundle["provider_name"] == "Open-Meteo"
    assert bundle["current"].temp_c == recorded("best_match_now")["current"]["temperature_2m"]
    assert bundle["daily_10d"][0].tmax == recorded("icon_d2_daily")["daily"]["temperature_2m_max"][0]


async def test_the_expired_forecast_of_a_point_keeps_the_values_of_icon_d2(at_reading: SimClock) -> None:
    provider = open_meteo()
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)
    fresh = await collector.fetch_point(*AMSTERDAM)

    at_reading.advance(2 * collector.DAILY_TTL_SECONDS)
    stale = collector.get_stale_point(*AMSTERDAM)

    assert stale is not None
    assert stale["provider_name"] == "Open-Meteo (DWD ICON-D2)"
    assert stale["current"] == fresh["current"] and stale["daily_10d"] == fresh["daily_10d"]


# ------------------------------------------------------------------------------------------------ the answer of the API


async def test_the_point_of_amsterdam_is_served_by_icon_d2(at_reading: SimClock, tmp_path: Path) -> None:
    provider = open_meteo()
    service = make_service(tmp_path / "nl.db", open_meteo=OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05))

    point = await service.build_point_response(*AMSTERDAM, device_type=DeviceType.GENERIC, compact=False)

    assert point.weather_provider == "Open-Meteo (DWD ICON-D2)"
    assert point.current is not None and point.current.temp_c == recorded("icon_d2_now")["current"]["temperature_2m"]
    assert len(provider.requests) == 7  # now, daily and hourly, each of best_match and of ICON-D2, and the freezing level of GFS
