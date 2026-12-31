"""The weather of several places at their altitude in one request (``GET /v1/points?at=lat,lon,elevation``).

The Pistes page of the app draws a ski area in section from the weather of its top and of its foot: two reads of ``/v1/point``
(``elevation=``), which wait their turn at the share of that route the app keeps (the second area opened within a minute waited
40 to 54 s for one of its ends, measured on a phone on 2026-12-22). ``/v1/points`` reads both in one request, with the weather of
``/v1/point?elevation=`` at each height, and says the altitude it used (``elevation_m``) so that a client knows the instance
takes it. A place asked without an altitude reads, byte for byte, as it did before: the site, the Home Assistant card and the
screens read this route.

Zero network calls: every provider is simulated with ``httpx.MockTransport``.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DeviceType
from app.services import aggregator as aggregator_module
from app.services.rain_now import RainNow
from tests import samples
from tests.conftest import World
from tests.helpers import Provider, SimClock, make_service
from tests.test_point_elevation import (
    CHAMONIX,
    gfs_freezing,
    hourly_with_freezing,
    is_freezing_request,
    open_meteo_router,
)

FIXTURES = Path(__file__).parent / "fixtures" / "points_elevation"
TOP_M, FOOT_M = 2400, 1050
MADRID = "40.4168,-3.7038"  # vie-privee-ok: the centre of Madrid, the public example of tests/test_points.py
LAPSE_C_PER_M = 0.0065  # the standard atmosphere: the simulated provider is 6.5 degrees colder for each kilometre up


def _cooled(values: Any, elevation_m: float) -> Any:
    """A temperature, or a list of them, as the simulated provider gives it at ``elevation_m`` (null stays null)."""
    if isinstance(values, list):
        return [_cooled(v, elevation_m) for v in values]
    return None if values is None else round(values - LAPSE_C_PER_M * elevation_m, 1)


def lapse_router() -> Provider:
    """Open-Meteo whose temperatures depend on the ``elevation`` asked (the "now", "daily" and "hourly" parts), as the real one
    does; the freezing levels of GFS are asked without it (ADR 0103)."""
    base = samples.open_meteo_payload()
    hourly = hourly_with_freezing()
    freezing = gfs_freezing()

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if is_freezing_request(request):
            return httpx.Response(200, json=freezing)
        elevation = float(params["elevation"]) if "elevation" in params else 0.0
        if "past_hours" in params:
            body = copy.deepcopy(hourly)
            for key in ("temperature_2m", "apparent_temperature", "dew_point_2m"):
                body["hourly"][key] = _cooled(body["hourly"][key], elevation)
            return httpx.Response(200, json=body)
        body = {"utc_offset_seconds": base["utc_offset_seconds"]}
        body.update({block: copy.deepcopy(base[block]) for block in ("current", "minutely_15", "daily") if block in params})
        if "current" in body:
            for key in ("temperature_2m", "apparent_temperature"):
                body["current"][key] = _cooled(body["current"][key], elevation)
        if "daily" in body:
            for key in ("temperature_2m_min", "temperature_2m_max"):
                body["daily"][key] = _cooled(body["daily"][key], elevation)
        return httpx.Response(200, json=body)

    return Provider(answer=answer)


def _weather_asked_at(provider: Provider, elevation: str | None) -> int:
    return sum(1 for r in provider.requests if not is_freezing_request(r) and r.url.params.get("elevation") == elevation)


# ------------------------------------------------------------------------------------------------ the reading


async def test_the_top_and_the_foot_of_an_area_in_one_request_have_the_weather_of_v1_point_at_each_height(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    provider = lapse_router()
    service = make_service(tmp_path / "heights.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))

    answer = await service.build_points_response([CHAMONIX, CHAMONIX], hours=72, days=7, elevations=[TOP_M, FOOT_M])
    top, foot = answer.places

    assert (top.elevation_m, foot.elevation_m) == (TOP_M, FOOT_M)
    assert top.current is not None and foot.current is not None
    assert top.current.temp_c is not None and foot.current.temp_c is not None
    # Two heights of one place, two weathers: 1 350 m higher, about 8.8 degrees colder.
    assert foot.current.temp_c - top.current.temp_c == pytest.approx(LAPSE_C_PER_M * (TOP_M - FOOT_M), abs=0.11)
    assert [h.temp_c for h in top.hourly] != [h.temp_c for h in foot.hourly]
    assert [d.tmax for d in top.daily] != [d.tmax for d in foot.daily]
    # One reading of the provider for each height (now, daily, hourly), and the freezing levels once for the cell, without one.
    assert _weather_asked_at(provider, str(TOP_M)) == 3 and _weather_asked_at(provider, str(FOOT_M)) == 3
    assert [r.url.params.get("elevation") for r in provider.requests if is_freezing_request(r)] == [None]
    asked = len(provider.requests)

    for place, height in ((top, TOP_M), (foot, FOOT_M)):
        point = await service.build_point_response(*CHAMONIX, device_type=DeviceType.GENERIC, compact=False, elevation_m=height)
        assert point.coordinates.elevation_m == place.elevation_m
        assert point.current is not None and place.current is not None
        assert place.current.model_dump(exclude={"aqi_eu"}) == point.current.model_dump(exclude={"aqi_eu"})
        assert place.weather_provider == point.weather_provider and place.utc_offset_s == point.utc_offset_s
        assert point.hourly is not None and len(place.hourly) == min(72, len(point.hourly))
        for mine, theirs in zip(place.hourly, point.hourly, strict=False):
            assert mine.model_dump() == theirs.model_dump(include=set(mine.model_dump()))
        # The low clouds the section draws, those of /v1/point's hours.
        assert [h.cloud_low_pct for h in place.hourly] == [h.cloud_low_pct for h in point.hourly[: len(place.hourly)]]
        assert any(h.cloud_low_pct is not None for h in place.hourly)
        assert place.daily == point.daily[:7]
        # The hour by hour temperature the curve of the days draws, that of /v1/point at the height: hours, values and seams.
        assert place.temp_hourly is not None and place.temp_hourly == point.temp_hourly
    # /v1/point at the same heights read the same cache entries: not one more request to the provider.
    assert len(provider.requests) == asked


async def test_a_place_at_a_height_that_cannot_be_read_says_its_height_and_no_weather(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path / "fail.db", open_meteo=OpenMeteoCollector(http_client=lapse_router().client()))
    real = service.fetch_weather_with_fallback

    async def reading(lat: float, lon: float, **kw: Any) -> Any:
        if kw.get("elevation_m") == FOOT_M:
            raise RuntimeError("down")
        return await real(lat, lon, **kw)

    monkeypatch.setattr(service, "fetch_weather_with_fallback", reading)
    top, foot = (await service.build_points_response([CHAMONIX, CHAMONIX], elevations=[TOP_M, FOOT_M])).places
    assert top.current is not None and top.elevation_m == TOP_M
    assert foot.elevation_m == FOOT_M
    assert foot.current is None and foot.hourly == [] and foot.daily == [] and foot.weather_provider is None
    # Its answer keeps the key of the hour by hour temperature, null: a client tells an instance without temp_hourly by its
    # missing key, not by a null one.
    assert top.model_dump(mode="json")["temp_hourly"] is not None
    dumped = foot.model_dump(mode="json")
    assert "temp_hourly" in dumped and dumped["temp_hourly"] is None


async def test_one_altitude_per_place_or_none(sim_clock: SimClock, tmp_path: Path) -> None:
    service = make_service(tmp_path / "count.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    with pytest.raises(ValueError):
        await service.build_points_response([CHAMONIX, CHAMONIX], elevations=[TOP_M])


async def test_without_altitudes_the_provider_is_read_as_before(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path / "before.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    real = service.fetch_weather_with_fallback

    async def reading(*args: Any, **kw: Any) -> Any:
        calls.append((args, kw))
        return await real(*args, **kw)

    monkeypatch.setattr(service, "fetch_weather_with_fallback", reading)
    await service.build_points_response([CHAMONIX])
    await service.build_points_response([CHAMONIX], elevations=[None])
    assert calls == [(CHAMONIX, {"include_hourly": True})] * 2


def _radar_measures(monkeypatch: pytest.MonkeyPatch, mm_h: float) -> list[tuple[float, float]]:
    """The radar of Météo-France measuring ``mm_h`` on and around every place read (``measured_rain_now``); the places it was read at."""
    read_at: list[tuple[float, float]] = []

    async def measured(collector: Any, lat: float, lon: float, now_s: float) -> RainNow:
        read_at.append((lat, lon))
        return RainNow(image_utc=int(now_s) - 180, at_mm_h=mm_h, near_mm_h=mm_h, far_mm_h=mm_h)

    monkeypatch.setattr(aggregator_module, "measured_rain_now", measured)
    return read_at


@pytest.mark.parametrize(
    "radar_mm_h, code_now",
    [
        (0.0, 3),  # the model says rain, the radar measures none around: an overcast sky (ADR 0082)
        (10.0, 65),  # the model says a slight rain, the radar a heavy one: the model's rain at the radar's intensity (ADR 0101)
    ],
)
async def test_a_place_at_a_height_has_the_weather_code_of_now_of_v1_point_read_on_the_radar(
    radar_mm_h: float, code_now: int, sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read_at = _radar_measures(monkeypatch, radar_mm_h)
    service = make_service(tmp_path / "radar.db", open_meteo=OpenMeteoCollector(http_client=lapse_router().client()))

    top, plain = (await service.build_points_response([CHAMONIX, CHAMONIX], elevations=[TOP_M, None])).places
    # The radar is read for the place at a height only.
    assert read_at == [CHAMONIX]
    assert top.current is not None and plain.current is not None
    assert (top.current.weather_code, top.current.model_weather_code) == (code_now, 61)

    point = await service.build_point_response(*CHAMONIX, device_type=DeviceType.GENERIC, compact=False, elevation_m=TOP_M)
    assert point.current is not None
    assert top.current.model_dump(exclude={"aqi_eu"}) == point.current.model_dump(exclude={"aqi_eu"})
    assert top.rain_nowcast is not None and point.rain_nowcast is not None
    assert top.rain_nowcast.wet_now == point.rain_nowcast.wet_now is not None
    assert top.rain_nowcast.wet_now_source == point.rain_nowcast.wet_now_source
    # A place asked without an altitude keeps the model's code of now, as it always did.
    assert (plain.current.weather_code, plain.current.model_weather_code) == (61, None)


# ------------------------------------------------------------------------------------------------ the route


def _with_provider(world: World, monkeypatch: pytest.MonkeyPatch, provider: Provider) -> None:
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=provider.client()))


def test_the_route_reads_the_top_and_the_foot_at_their_height_and_says_it(
    world: World, monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock
) -> None:
    _with_provider(world, monkeypatch, lapse_router())
    response = world.client.get("/v1/points?at=45.92,6.87,2412&at=45.92,6.87,1040&at=45.92,6.87&hours=72&days=7")
    assert response.status_code == 200
    top, foot, plain = response.json()["places"]

    # Snapped to 50 m, as /v1/point does.
    assert (top["elevation_m"], foot["elevation_m"]) == (2400, 1050)
    assert top["current"]["temp_c"] < foot["current"]["temp_c"] < plain["current"]["temp_c"]
    assert all("cloud_low_pct" in h for h in [*top["hourly"], *foot["hourly"]])
    assert top["temp_hourly"]["temp_c"] != foot["temp_hourly"]["temp_c"]
    # The place asked without an altitude in the same request: as before, no key of the heights.
    assert "elevation_m" not in plain and "temp_hourly" not in plain
    assert all("cloud_low_pct" not in h for h in plain["hourly"])

    for place, asked in ((top, 2412), (foot, 1040)):
        point = world.client.get(f"/v1/point?lat=45.92&lon=6.87&compact=false&elevation={asked}").json()
        assert point["coordinates"]["elevation_m"] == place["elevation_m"]
        assert {k: v for k, v in place["current"].items() if k != "aqi_eu"} == {
            k: v for k, v in point["current"].items() if k != "aqi_eu"
        }
        assert place["hourly"] and len(place["hourly"]) <= len(point["hourly"])
        for mine, theirs in zip(place["hourly"], point["hourly"], strict=False):
            assert mine == {k: theirs[k] for k in mine}
        assert place["daily"] == point["daily"][:7]
        assert place["temp_hourly"] == point["temp_hourly"]


@pytest.mark.parametrize(
    "value",
    ["45.92,6.87,", "45.92,6.87,haut", "45.92,6.87,9001", "45.92,6.87,-501", "45.92,6.87,nan", "45.92,6.87,inf", "45.92,6.87,2400,1"],
)
def test_the_route_refuses_an_altitude_it_cannot_read(value: str, world: World) -> None:
    response = world.client.get("/v1/points", params=[("at", "44.9,6.65"), ("at", value)])
    assert response.status_code == 422
    assert "Place 2 (at=)" in response.text
    # The value is not repeated, nor its position: it may be where someone is (ADR 0092).
    assert "45.92" not in response.text and "6.87" not in response.text


def test_the_routes_of_the_rain_and_the_gusts_still_take_a_position_only(world: World) -> None:
    for route in ("/v1/rain/soon", "/v1/gusts-hail/soon"):
        assert world.client.get(route, params=[("at", "45.92,6.87,2400")]).status_code == 422


def test_a_place_at_a_height_is_never_counted_as_one_the_towns_summary_gives(
    world: World, monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock
) -> None:
    """The towns summary is read at the altitude of its cells (ADR 0089): a place asked at a height is counted out of it, once."""
    from tests.test_towns_weather import Instances, points_cells
    from tests.test_towns_weather import service as towns_service

    monkeypatch.setattr(world.aggregator, "towns_weather", towns_service(Instances()))
    _with_provider(world, monkeypatch, lapse_router())
    before = {reason: points_cells(reason) for reason in ("in_summary", "not_in_summary")}
    paris = "48.8566,2.3522"  # vie-privee-ok: the centre of Paris, a node of the summary (tests/test_towns_weather.py)
    near = "48.8567,2.3523"  # vie-privee-ok: in the same cell as the centre of Paris
    query = [("at", paris), ("at", f"{paris},300"), ("at", f"{paris},310"), ("at", f"{near},300"), ("at", f"{paris},600")]
    assert world.client.get("/v1/points", params=query).status_code == 200
    assert points_cells("in_summary") - before["in_summary"] == 1  # the place without an altitude
    # 300 m (310 snapped to it, and a position of the same cell), 600 m.
    assert points_cells("not_in_summary") - before["not_in_summary"] == 2


def medium_router() -> Provider:
    """Open-Meteo with 14 days and 14 days of hours, whose 3-hourly steps fill ``medium_hourly`` (as ``tests/test_points.py``)."""
    from tests.test_point_hourly import _open_meteo_hourly_payload, _open_meteo_router

    router = _open_meteo_router(_open_meteo_hourly_payload(past_hours=24, forecast_hours=336))
    daily_14 = {
        key: (vals * 3)[:14] if isinstance(vals, list) else vals for key, vals in samples.open_meteo_payload()["daily"].items()
    }
    daily_14["time"] = [f"2026-10-{18 + i:02d}" if 18 + i <= 31 else f"2026-11-{18 + i - 31:02d}" for i in range(14)]
    hours = router.answer
    assert hours is not None

    def answer(request: httpx.Request) -> httpx.Response:
        if "daily" in request.url.params:
            return httpx.Response(200, json={"utc_offset_seconds": 7200, "daily": daily_14})
        return hours(request)

    router.answer = answer
    return router


@pytest.mark.parametrize(
    "name, router, ask",
    [
        ("defaults", open_meteo_router, f"/v1/points?at=45.92,6.87&at={MADRID}"),
        (
            "long",
            open_meteo_router,
            f"/v1/points?at=45.92,6.87&at=45.921,6.871&at={MADRID}&hours=72&days=14&medium_range=true",
        ),
        ("medium", medium_router, f"/v1/points?at=45.92,6.87&at={MADRID}&hours=72&days=14&medium_range=true"),
    ],
)
def test_without_an_altitude_the_answer_is_the_same_byte_for_byte(
    name: str, router: Any, ask: str, world: World, monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock
) -> None:
    """The answers recorded on ``main`` before altitudes were taken (``edd94d6``), with the same simulated providers and clock;
    ``medium`` has the 3-hourly hours of ``medium_hourly``. Since then the days also tell ``night_low`` and ``day_high`` (ADR 0142):
    taken out, every byte is the one of before, but for four days of ``medium`` whose gust was below their strongest wind (41 and 42 km/h
    in these made-up answers): it is now that wind (ADR 0080, amended on 2026-12-31)."""
    _with_provider(world, monkeypatch, router())
    response = world.client.get(ask)
    assert response.status_code == 200
    if name == "medium":
        assert all(place["medium_hourly"] for place in response.json()["places"])
    before = re.sub(rb',"(?:night_low|day_high)":\{[^{}]*\}', b"", response.content)
    assert before == (FIXTURES / f"{name}.json").read_bytes()


def test_the_route_says_how_to_ask_an_altitude(world: World) -> None:
    spec = world.client.get("/openapi.json").json()
    at = next(p for p in spec["paths"]["/v1/points"]["get"]["parameters"] if p["name"] == "at")
    assert "lat,lon,elevation" in at["description"]
    place = spec["components"]["schemas"]["PointsPlace"]["properties"]
    assert "elevation_m" in place and "cloud_low_pct" in spec["components"]["schemas"]["PointsHour"]["properties"]
