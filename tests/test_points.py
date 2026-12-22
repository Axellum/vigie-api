"""The weather of several places in one request (``GET /v1/points``, ADR 0047), for the weather icons of a map.

Zero network calls: every provider is simulated with ``httpx.MockTransport`` or mocked.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import POINTS_MAX, DeviceType
from app.services import aggregator as aggregator_module
from tests.conftest import World
from tests.helpers import SimClock, make_service
from tests.test_point_elevation import CHAMONIX, gfs_freezing, is_freezing_request, open_meteo_router

ANNECY = (45.9, 6.13)  # another cell than Chamonix (0.05 deg grid)
CHAMONIX_NEXT_DOOR = (45.921, 6.871)  # the same forecast cell as Chamonix


async def test_each_place_has_the_weather_of_v1_point_there(sim_clock: SimClock, tmp_path: Path) -> None:
    provider = open_meteo_router()
    service = make_service(tmp_path / "points.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))

    answer = await service.build_points_response([CHAMONIX, ANNECY], hours=6, days=3)
    point = await service.build_point_response(*CHAMONIX, device_type=DeviceType.GENERIC, compact=False)

    assert answer.hours == 6 and answer.days == 3
    assert [(p.lat, p.lon) for p in answer.places] == [CHAMONIX, ANNECY]  # the order asked
    chamonix = answer.places[0]
    assert point.current is not None and chamonix.current is not None and chamonix.current.temp_c is not None
    assert chamonix.current.model_dump(exclude={"aqi_eu"}) == point.current.model_dump(exclude={"aqi_eu"})  # air: /v1/point only
    assert chamonix.weather_provider == point.weather_provider and chamonix.utc_offset_s == point.utc_offset_s
    assert point.hourly is not None and len(chamonix.hourly) == 6
    # The hours from the current one, field by field those of /v1/point.
    for mine, theirs in zip(chamonix.hourly, point.hourly[:6], strict=True):
        assert mine.model_dump() == theirs.model_dump(include=set(mine.model_dump()))
    assert chamonix.daily == point.daily[:3]
    assert answer.attribution and point.weather_attribution and "Open-Meteo" in answer.attribution


async def test_two_places_of_one_cell_cost_one_reading(sim_clock: SimClock, tmp_path: Path) -> None:
    provider = open_meteo_router()
    service = make_service(tmp_path / "cell.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))

    answer = await service.build_points_response([CHAMONIX, CHAMONIX_NEXT_DOOR])

    # now, daily, hourly and the freezing level of GFS (ADR 0103), once for the two places
    assert len(provider.requests) == 4 and sum(is_freezing_request(r) for r in provider.requests) == 1
    first, second = answer.places
    assert first.current == second.current and first.hourly == second.hourly
    assert (second.lat, second.lon) == CHAMONIX_NEXT_DOOR  # each place keeps the position asked

    await service.build_points_response([CHAMONIX])
    assert len(provider.requests) == 4  # and a place asked again comes from the cache


async def test_a_place_that_fails_or_is_too_slow_has_no_weather_and_the_others_keep_theirs(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path / "fail.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    real = service.fetch_weather_with_fallback

    async def reading(lat: float, lon: float, **kw: Any) -> Any:
        if (lat, lon) == ANNECY:
            raise RuntimeError("down")
        if lat < 0:
            await asyncio.sleep(1)  # longer than the bound set below
        return await real(lat, lon, **kw)

    monkeypatch.setattr(service, "fetch_weather_with_fallback", reading)
    monkeypatch.setattr(aggregator_module, "POINTS_TIMEOUT_S", 0.05)

    answer = await service.build_points_response([CHAMONIX, ANNECY, (-33.9, 18.4)])

    good, failed, slow = answer.places
    assert good.current is not None and good.hourly
    for place in (failed, slow):
        assert place.current is None and place.hourly == [] and place.daily == [] and place.weather_provider is None


async def test_concurrent_points_requests_share_points_concurrency_cap(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path / "shared_sem.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    real = service.fetch_weather_with_fallback
    in_flight = 0
    peak = 0

    async def tracked(lat: float, lon: float, **kw: Any) -> Any:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.02)
        try:
            return await real(lat, lon, **kw)
        finally:
            in_flight -= 1

    monkeypatch.setattr(service, "fetch_weather_with_fallback", tracked)
    monkeypatch.setattr(aggregator_module, "POINTS_CONCURRENCY", 2)

    places_a = [(45.0, 5.0), (45.2, 5.2)]
    places_b = [(46.0, 6.0), (46.2, 6.2)]
    await asyncio.gather(
        service.build_points_response(places_a, hours=6, days=2),
        service.build_points_response(places_b, hours=6, days=2),
    )
    assert peak == 2


# ------------------------------------------------------------------------------------------------ the route


def test_the_route_answers_each_place_in_the_order_asked(world: World) -> None:
    response = world.client.get("/v1/points", params=[("at", "40.4168,-3.7038"), ("at", "52.52,13.405"), ("days", "2")])
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == "1.0" and body["days"] == 2 and body["hours"] == 36
    assert [(p["lat"], p["lon"]) for p in body["places"]] == [(40.4168, -3.7038), (52.52, 13.405)]
    for place in body["places"]:
        assert place["current"] is not None and place["weather_provider"]
        assert len(place["daily"]) <= 2
    assert "nearby_hazards" not in body["places"][0]  # the weather only: hazards stay in /v1/point


def test_the_route_documents_itself_in_openapi(world: World) -> None:
    spec = world.client.get("/openapi.json").json()
    route = spec["paths"]["/v1/points"]["get"]
    assert "Embedded & GPS" in route["tags"]
    assert {p["name"] for p in route["parameters"]} == {"at", "hours", "days", "medium_range"}


@pytest.mark.parametrize(
    "params",
    [
        [],
        [("at", "abc")],
        [("at", "48.8")],
        # A third number is an altitude since the top and the foot of a ski area are read in one request
        # (tests/test_points_elevation.py); a fourth is still refused, and so is a position out of range with an altitude.
        [("at", "48.8,2.3,1,0")],
        [("at", "91,0,1000")],
        [("at", "91,0")],
        [("at", "0,181")],
        [("at", "nan,nan")],
        [("at", "inf,0")],
        [("at", "48.8,2.3"), ("hours", "0")],
        [("at", "48.8,2.3"), ("hours", "73")],
        [("at", "48.8,2.3"), ("days", "15")],
        [("at", f"{45 + k / 100},6") for k in range(POINTS_MAX + 1)],
    ],
)
def test_the_route_refuses_what_is_not_1_to_40_positions(world: World, params: list[tuple[str, str]]) -> None:
    assert world.client.get("/v1/points", params=params).status_code == 422


async def test_points_medium_range_returns_3h_steps_up_to_168h_without_extra_upstream_calls(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    from tests.test_point_hourly import BASE_UTC, _open_meteo_hourly_payload, _open_meteo_router

    base_daily = _open_meteo_router(_open_meteo_hourly_payload(past_hours=24, forecast_hours=336))
    # Extend daily payload to 14 days to verify days=14 + medium_range=true together.
    from tests import samples

    daily_14 = {
        key: (vals * 3)[:14] if isinstance(vals, list) else vals
        for key, vals in samples.open_meteo_payload()["daily"].items()
    }
    daily_14["time"] = [f"2026-10-{18 + i:02d}" if 18 + i <= 31 else f"2026-11-{18 + i - 31:02d}" for i in range(14)]
    orig_answer = base_daily.answer

    def answer_14d(request: Any) -> Any:
        import httpx

        if "daily" in request.url.params:
            return httpx.Response(200, json={"utc_offset_seconds": 7200, "daily": daily_14})
        if is_freezing_request(request):  # GFS with levels: kept 6 hours (an answer without one, 10 minutes)
            return httpx.Response(200, json=gfs_freezing())
        assert orig_answer is not None
        return orig_answer(request)

    base_daily.answer = answer_14d
    service = make_service(tmp_path / "medium.db", open_meteo=OpenMeteoCollector(http_client=base_daily.client()))

    default_resp = await service.build_points_response([CHAMONIX], hours=72, days=14)
    assert len(base_daily.requests) == 4  # now, daily, hourly once, and the freezing levels of GFS of the cell (ADR 0103)
    assert sum(is_freezing_request(r) for r in base_daily.requests) == 1
    assert default_resp.places[0].medium_hourly is None
    assert len(default_resp.places[0].hourly) == 72
    assert len(default_resp.places[0].daily) == 14

    medium_resp = await service.build_points_response([CHAMONIX], hours=72, days=14, medium_range=True)
    assert len(base_daily.requests) == 4  # zero extra upstream calls
    place = medium_resp.places[0]
    assert len(place.hourly) == 72
    assert place.medium_hourly is not None and len(place.medium_hourly) == 32
    assert all((h.time_utc // 3600) % 3 == 0 for h in place.medium_hourly)
    assert place.medium_hourly[0].time_utc > place.hourly[-1].time_utc
    assert place.medium_hourly[-1].time_utc <= BASE_UTC + 168 * 3600

    # Advancing inside the 6-hour hourly TTL still avoids overlap and reaches +168 h from the new now.
    sim_clock.advance(4 * 3600)
    aged_resp = await service.build_points_response([CHAMONIX], hours=72, days=14, medium_range=True)
    assert len([r for r in base_daily.with_param("past_hours") if not is_freezing_request(r)]) == 1
    assert sum(is_freezing_request(r) for r in base_daily.requests) == 1  # nor the freezing levels, kept as long
    aged_place = aged_resp.places[0]
    assert aged_place.medium_hourly is not None
    assert aged_place.medium_hourly[0].time_utc > aged_place.hourly[-1].time_utc
    assert aged_place.medium_hourly[-1].time_utc <= BASE_UTC + 172 * 3600


def test_the_route_medium_range_flag_controls_medium_hourly(
    world: World, monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock
) -> None:
    import httpx

    from tests import samples
    from tests.test_point_hourly import _open_meteo_hourly_payload, _open_meteo_router

    base_router = _open_meteo_router(_open_meteo_hourly_payload(past_hours=24, forecast_hours=336))
    daily_14 = {
        key: (vals * 3)[:14] if isinstance(vals, list) else vals
        for key, vals in samples.open_meteo_payload()["daily"].items()
    }
    daily_14["time"] = [f"2026-10-{18 + i:02d}" if 18 + i <= 31 else f"2026-11-{18 + i - 31:02d}" for i in range(14)]
    orig_answer = base_router.answer

    def answer_14d(request: Any) -> Any:
        if "daily" in request.url.params:
            return httpx.Response(200, json={"utc_offset_seconds": 7200, "daily": daily_14})
        assert orig_answer is not None
        return orig_answer(request)

    base_router.answer = answer_14d
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=base_router.client()))

    without_flag = world.client.get("/v1/points", params=[("at", "40.4168,-3.7038"), ("hours", "72"), ("days", "14")])
    assert without_flag.status_code == 200
    assert without_flag.json()["places"][0]["medium_hourly"] is None

    with_flag = world.client.get(
        "/v1/points",
        params=[("at", "40.4168,-3.7038"), ("hours", "72"), ("days", "14"), ("medium_range", "true")],
    )
    assert with_flag.status_code == 200
    body = with_flag.json()
    place = body["places"][0]
    assert len(place["hourly"]) == 72
    assert len(place["daily"]) == 14
    assert place["medium_hourly"] is not None and len(place["medium_hourly"]) == 32
    assert place["medium_hourly"][0]["time_utc"] > place["hourly"][-1]["time_utc"]
    assert len(base_router.requests) == 4 and sum(is_freezing_request(r) for r in base_router.requests) == 1


async def test_points_exposes_cached_hiking_hourly_fields_without_extra_upstream_calls(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    provider = open_meteo_router()
    service = make_service(tmp_path / "hiking_fields.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))

    answer = await service.build_points_response([CHAMONIX], hours=6, days=2)
    point = await service.build_point_response(*CHAMONIX, device_type=DeviceType.GENERIC, compact=False)

    assert len(provider.requests) == 4 and sum(is_freezing_request(r) for r in provider.requests) == 1
    assert point.hourly is not None
    hiking_fields = ("feels_like_c", "dew_point_c", "shortwave_wm2", "freezing_level_m")
    for mine, theirs in zip(answer.places[0].hourly, point.hourly[:6], strict=True):
        for field in hiking_fields:
            assert getattr(mine, field) is not None
            assert getattr(mine, field) == getattr(theirs, field)


async def test_points_preserves_none_when_hourly_hiking_fields_are_absent(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    from tests.test_point_hourly import _open_meteo_hourly_payload

    hourly = _open_meteo_hourly_payload()
    for key in ("apparent_temperature", "dew_point_2m", "shortwave_radiation"):
        hourly["hourly"].pop(key, None)
    freezing = gfs_freezing(levels=[None] * len(gfs_freezing()["hourly"]["time"]))
    provider = open_meteo_router(hourly=hourly, freezing=freezing)
    service = make_service(tmp_path / "hiking_none.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))

    answer = await service.build_points_response([CHAMONIX], hours=6, days=2)
    assert len(provider.requests) == 4 and sum(is_freezing_request(r) for r in provider.requests) == 1
    for hour in answer.places[0].hourly:
        assert hour.feels_like_c is None
        assert hour.dew_point_c is None
        assert hour.shortwave_wm2 is None
        assert hour.freezing_level_m is None
