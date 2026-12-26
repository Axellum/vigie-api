"""The weather of a point at an altitude asked (``GET /v1/point?elevation=``) and the freezing level (iso 0) of its hours.

Zero network calls: every provider is simulated with ``httpx.MockTransport``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from app.attribution import credit_text
from app.collectors.grid import elevation_key
from app.collectors.meteofrance_overseas import MeteoFranceOverseasCollector
from app.collectors.meteofrance_weather import HOURLY_ASKED_HOURS, MeteoFranceWeatherCollector, with_freezing_level
from app.collectors.weather import MetNorwayCollector, OpenMeteoCollector, with_freezing_levels
from app.models.schemas import CircuitState, DeviceType, HourlyWeatherPoint
from tests import samples
from tests.conftest import World
from tests.helpers import Provider, SimClock, forecast_provider, make_service
from tests.test_meteofrance_overseas import FORT_DE_FRANCE
from tests.test_meteofrance_overseas import gateway as overseas_gateway
from tests.test_meteofrance_weather import VANNES, gateway_daily, gateway_now
from tests.test_point_hourly import BASE_UTC, _open_meteo_hourly_payload

CHAMONIX = (45.92, 6.87)  # a world point for the Open-Meteo path (outside nothing: Météo-France is not configured here)


def hourly_with_freezing(levels: list[Any] | None = None, **kw: Any) -> dict[str, Any]:
    """An Open-Meteo hourly answer of ``best_match`` that carries a freezing level all the same (1 500 m plus 10 m an hour, or
    ``levels``), as ICON gave it before ADR 0103: the hours must not take it."""
    payload = _open_meteo_hourly_payload(**kw)
    count = len(payload["hourly"]["time"])
    payload["hourly"]["freezing_level_height"] = levels if levels is not None else [1500.0 + 10 * i for i in range(count)]
    return payload


def gfs_freezing(levels: list[Any] | None = None, offset_s: int = 3600) -> dict[str, Any]:
    """The answer of the freezing-level request (``models=gfs_global``): 1 200 m plus 5 m an hour, or ``levels``, from 24 hours ago
    to the 78 hours asked ahead."""
    times = _open_meteo_hourly_payload(
        past_hours=OpenMeteoCollector.HOURLY_PAST_HOURS, forecast_hours=OpenMeteoCollector.FREEZING_FORECAST_HOURS, offset_s=offset_s
    )["hourly"]["time"]
    values = levels if levels is not None else [1200.0 + 5 * i for i in range(len(times))]
    return {"utc_offset_seconds": offset_s, "hourly": {"time": times, "freezing_level_height": values}}


def is_freezing_request(request: httpx.Request) -> bool:
    return request.url.params.get("models") == OpenMeteoCollector.FREEZING_MODEL


def open_meteo_router(hourly: dict[str, Any] | None = None, freezing: dict[str, Any] | None = None) -> Provider:
    """Open-Meteo: the "now", "daily" and "hourly" parts, each answered from its block, and the freezing levels of GFS."""
    base = samples.open_meteo_payload()
    h_payload = hourly if hourly is not None else hourly_with_freezing()
    f_payload = freezing if freezing is not None else gfs_freezing()

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if is_freezing_request(request):
            return httpx.Response(200, json=f_payload)
        if "past_hours" in params:
            return httpx.Response(200, json=h_payload)
        body: dict[str, Any] = {"utc_offset_seconds": base["utc_offset_seconds"], "elevation": 1036.0}
        body.update({block: base[block] for block in ("current", "minutely_15", "daily") if block in params})
        return httpx.Response(200, json=body)

    return Provider(answer=answer)


# ------------------------------------------------------------------------------------------------ the requests


def test_every_open_meteo_part_carries_the_elevation_asked_and_keeps_its_weight() -> None:
    collector = OpenMeteoCollector()
    for part in ("now", "daily", "hourly"):
        plain = OpenMeteoCollector.request_params(part, 45.9, 6.85)
        high = OpenMeteoCollector.request_params(part, 45.9, 6.85, 2400)
        assert "elevation" not in plain
        assert high["elevation"] == "2400"
        assert {k: v for k, v in high.items() if k != "elevation"} == plain
        assert collector.call_weight(high) == collector.call_weight(plain)


def test_the_hourly_part_no_longer_asks_for_the_freezing_level_and_weighs_1_7() -> None:
    params = OpenMeteoCollector.request_params("hourly", 45.9, 6.85)
    variables = params["hourly"].split(",")
    assert len(variables) == 17 and "freezing_level_height" not in variables
    assert OpenMeteoCollector().call_weight(params) == 1.7


def test_the_freezing_level_is_asked_of_gfs_alone_without_the_altitude_and_weighs_1() -> None:
    params = OpenMeteoCollector.request_params("freezing", 45.9, 6.85)
    assert params["models"] == "gfs_global" and params["hourly"] == "freezing_level_height"
    assert "elevation" not in params
    assert (params["forecast_hours"], params["past_hours"]) == ("78", "24")
    assert OpenMeteoCollector().call_weight(params) == 1.0
    # A model asked by its name elsewhere (ICON-D2 in the Netherlands) does not change it.
    assert OpenMeteoCollector.request_params("freezing", 52.1, 5.1, model="icon_d2")["models"] == "gfs_global"


def test_the_gateway_of_france_is_asked_at_the_elevation_too() -> None:
    for part in ("now", "daily"):
        plain = MeteoFranceWeatherCollector.request_params(part, 45.9, 6.85)
        assert "elevation" not in plain
        assert MeteoFranceWeatherCollector.request_params(part, 45.9, 6.85, 1350)["elevation"] == "1350"


def test_an_elevation_has_its_own_cache_entries_and_none_keeps_the_old_keys() -> None:
    om = OpenMeteoCollector(grid_deg=0.05)
    assert om.cache_keys_for(*CHAMONIX) == ("om-now:45.9,6.85", "om-daily:45.9,6.85")
    assert om.cache_keys_for(*CHAMONIX, 2400) == ("om-now:45.9,6.85@2400m", "om-daily:45.9,6.85@2400m")
    assert om.hourly_cache_key_for(*CHAMONIX) == "om-hourly:45.9,6.85"
    assert om.hourly_cache_key_for(*CHAMONIX, 1035) == "om-hourly:45.9,6.85@1035m"
    mf = MeteoFranceWeatherCollector("http://gateway.test")
    assert mf.cache_keys_for(*CHAMONIX, 2400) == ("mf-now:45.9,6.85@2400m", "mf-daily:45.9,6.85@2400m")
    assert elevation_key(None) == "" and elevation_key(-12) == "@-12m"


async def test_met_norway_is_asked_for_the_altitude_in_whole_metres(sim_clock: SimClock) -> None:
    provider = Provider(samples.metno_payload())
    collector = MetNorwayCollector(http_client=provider.client(), grid_deg=0.05)
    await collector.fetch_point(*CHAMONIX)
    await collector.fetch_point(*CHAMONIX, elevation_m=2400)
    await collector.fetch_point(*CHAMONIX, elevation_m=2400)  # cached
    assert provider.count == 2
    assert "altitude" not in provider.requests[0].url.params
    assert provider.requests[1].url.params["altitude"] == "2400"


# ------------------------------------------------------------------------------------------------ the freezing level


def test_the_freezing_level_of_each_hour_is_read_in_whole_metres_and_null_stays_null() -> None:
    payload = hourly_with_freezing(levels=[1890.4, None, 0.0, 2010.6], past_hours=0, forecast_hours=4)
    hours = OpenMeteoCollector.parse_hourly(payload)["hourly_all"]
    assert [h.freezing_level_m for h in hours] == [1890, None, 0, 2011]
    levels = OpenMeteoCollector.parse_freezing_levels(payload)["levels"]
    assert levels == [[BASE_UTC, 1890], [BASE_UTC + 7200, 0], [BASE_UTC + 3 * 3600, 2011]]
    assert OpenMeteoCollector.parse_freezing_levels({"hourly": {"time": []}}) == {"levels": []}
    assert OpenMeteoCollector.parse_freezing_levels({"error": True}) == {"levels": []}


def test_the_hours_of_the_models_of_france_take_the_freezing_level_of_open_meteo_and_its_credit() -> None:
    hours = [HourlyWeatherPoint(time_utc=BASE_UTC + 3600 * k, temp_c=1.0) for k in range(3)]
    public = {"hourly_all": [HourlyWeatherPoint(time_utc=BASE_UTC + 3600 * k, freezing_level_m=1600 + k) for k in (1, 2, 3)]}
    bundle = {"attribution": credit_text("meteofrance_weather"), "hourly_all": hours}
    merged = with_freezing_level(bundle, public)
    assert merged is not None
    assert [h.freezing_level_m for h in merged["hourly_all"]] == [None, 1601, 1602]
    assert [h.temp_c for h in merged["hourly_all"]] == [1.0, 1.0, 1.0]
    assert credit_text("open_meteo") in merged["attribution"] and credit_text("meteofrance_weather") in merged["attribution"]
    # Nothing to add: the bundle is the same object, its credits unchanged.
    assert with_freezing_level(bundle, None) is bundle
    assert with_freezing_level(bundle, {"hourly_all": []}) is bundle
    assert with_freezing_level(None, public) is None


def test_the_levels_are_set_hour_by_hour_and_an_hour_without_one_has_none() -> None:
    hours = [HourlyWeatherPoint(time_utc=BASE_UTC + 3600 * k, temp_c=1.0, freezing_level_m=2100) for k in range(3)]
    series = {"hourly_all": hours, "rain_hours": [(BASE_UTC, 0.2)]}
    out = with_freezing_levels(series, {BASE_UTC: 1250, BASE_UTC + 3600: 1240})
    assert [h.freezing_level_m for h in out["hourly_all"]] == [1250, 1240, None]  # never the level the hour had (another model's)
    assert [h.temp_c for h in out["hourly_all"]] == [1.0, 1.0, 1.0] and out["rain_hours"] == series["rain_hours"]
    assert [h.freezing_level_m for h in series["hourly_all"]] == [2100] * 3  # the cached series is not changed
    assert with_freezing_levels(out, {BASE_UTC: 1250, BASE_UTC + 3600: 1240}) is out  # nothing to change: the same object


async def test_a_failed_read_of_the_levels_leaves_the_hours_without_one_and_the_series_and_circuit_as_they_are(
    sim_clock: SimClock,
) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if is_freezing_request(request):
            return httpx.Response(503)
        return httpx.Response(200, json=hourly_with_freezing())

    provider = Provider(answer=answer)
    collector = OpenMeteoCollector(http_client=provider.client())
    for step in range(collector.failure_threshold + 1):  # a new cell each time: each read asks the levels again, and fails
        series = await collector.fetch_hourly(CHAMONIX[0] + 0.1 * step, CHAMONIX[1])
        assert len(series["hourly_all"]) == 96 and all(h.temp_c is not None for h in series["hourly_all"])
        # No level rather than the one of the hourly part of ``best_match`` (ICON's, 1 500 m and up here).
        assert all(h.freezing_level_m is None for h in series["hourly_all"])
    assert len([r for r in provider.requests if is_freezing_request(r)]) == collector.failure_threshold + 1
    assert collector.circuit_state == CircuitState.CLOSED


async def test_the_hours_of_a_model_asked_by_its_name_keep_the_levels_of_gfs(sim_clock: SimClock) -> None:
    """Where a model is asked by its name (ICON-D2 in the Netherlands, ADR 0071), its hours replace those of ``best_match``: the
    levels of GFS, read with the latter, are set on them again."""
    amsterdam = (52.35, 4.9)

    def answer(request: httpx.Request) -> httpx.Response:
        if is_freezing_request(request):
            return httpx.Response(200, json=gfs_freezing(offset_s=3600))
        return httpx.Response(200, json=hourly_with_freezing(offset_s=3600))

    provider = Provider(answer=answer)
    collector = OpenMeteoCollector(http_client=provider.client(), grid_deg=0.05)
    series = await collector.fetch_hourly(*amsterdam)
    named = [r for r in provider.requests if r.url.params.get("models") not in (None, OpenMeteoCollector.FREEZING_MODEL)]
    assert named, "a model asked by its name here"
    assert [h.freezing_level_m for h in series["hourly_all"][:3]] == [1200, 1205, 1210]


# ------------------------------------------------------------------------------------------------ the point


async def test_a_world_point_at_an_elevation_asks_every_part_there_and_says_so(sim_clock: SimClock, tmp_path: Path) -> None:
    provider = open_meteo_router()
    service = make_service(tmp_path / "world.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))

    high = await service.build_point_response(*CHAMONIX, device_type=DeviceType.GENERIC, compact=False, elevation_m=2400)
    assert high.coordinates.elevation_m == 2400
    assert high.forecast_elevation_m == 2400
    assert high.current is not None and high.daily and high.hourly
    assert len(provider.requests) == 4  # now, daily, hourly, and the freezing levels of GFS of the cell
    weather = [r for r in provider.requests if not is_freezing_request(r)]
    freezing = [r for r in provider.requests if is_freezing_request(r)]
    assert len(weather) == 3 and all(r.url.params.get("elevation") == "2400" for r in weather)
    assert len(freezing) == 1 and "elevation" not in freezing[0].url.params
    # 24 past hours, then the forecast: GFS's levels (1 200 m plus 5 an hour), not those of the hourly part (1 500 plus 10).
    assert [h.freezing_level_m for h in high.hourly[:2]] == [1320, 1325]

    plain = await service.build_point_response(*CHAMONIX, device_type=DeviceType.GENERIC, compact=False)
    assert plain.coordinates.elevation_m is None
    assert plain.forecast_elevation_m == 1036  # the ground of the node, as Open-Meteo says it with the days (ADR 0027)
    # Its own entries for the weather, asked again at the cell's altitude; the freezing levels are the cell's, read once (ADR 0103).
    assert len(provider.requests) == 7
    assert all("elevation" not in r.url.params and not is_freezing_request(r) for r in provider.requests[4:])
    assert [str(r.url) for r in provider.requests if is_freezing_request(r)] == [str(freezing[0].url)]
    assert [h.freezing_level_m for h in plain.hourly or []] == [h.freezing_level_m for h in high.hourly]


async def test_a_point_in_france_at_an_elevation_asks_the_gateway_there_and_takes_the_iso_0_of_open_meteo(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    # The gateway answers the hours it is asked: 72 and one more for the rain of the 72nd (ADR 0080).
    mf_hourly = _open_meteo_hourly_payload(past_hours=24, forecast_hours=HOURLY_ASKED_HOURS, offset_s=3600, include_uv_and_prob=False)
    daily_with_hourly = {**gateway_daily(), "hourly": mf_hourly["hourly"], "elevation": 23.4}

    def gw_answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=gateway_now() if "current" in request.url.params else daily_with_hourly)

    gateway = Provider(answer=gw_answer)
    public = open_meteo_router(hourly_with_freezing(offset_s=3600))
    service = make_service(
        tmp_path / "fr.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )

    point = await service.build_point_response(*VANNES, device_type=DeviceType.GENERIC, compact=False, elevation_m=1350)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    assert gateway.count == 2 and all(r.url.params["elevation"] == "1350" for r in gateway.requests)
    assert {r.url.params.get("elevation") for r in public.requests if not is_freezing_request(r)} == {"1350"}
    assert [r.url.params.get("elevation") for r in public.requests if is_freezing_request(r)] == [None]
    assert len(public.with_param("past_hours")) == 2  # the hourly part and the freezing levels
    assert point.hourly is not None and len(point.hourly) == 72
    assert all(h.freezing_level_m is not None for h in point.hourly)
    assert point.hourly[0].freezing_level_m == 1320  # the hour of now: 24 past hours of 5 m each above GFS's 1 200 m
    assert point.weather_attribution is not None and credit_text("open_meteo") in point.weather_attribution

    # Without an altitude asked, the one of the gateway's terrain is said, the compact profile included (ADR 0027).
    for compact in (False, True):
        assert (await service.build_point_response(*VANNES, compact=compact)).forecast_elevation_m == 23
    assert point.forecast_elevation_m == 1350
    asked = len(public.with_param("past_hours"))

    # The compact profile has no hours: neither Open-Meteo's hourly part nor the freezing levels are asked.
    await service.build_point_response(*VANNES, compact=True)
    assert len(public.with_param("past_hours")) == asked


# The two places of the study of 2026-12-20 (ADR 0103), at the node of the forecast grid where their ski area falls, the top and the
# foot of the area, and what Open-Meteo's public API gave there on 2026-12-21 at 06:00 UTC: the freezing level of ``best_match``
# (ICON's) asked at the top and at the foot, two levels for one place and one hour, and GFS's. Vigie's temperatures, the same hour:
# -8.1 and 0.9 degrees C at Chamonix, -13.3 and 2.0 at Val Thorens: the level lies between the foot and the top, far below ICON's
# at the top (about 1,190 m and 1,050 m by the two temperatures).
STUDY_PLACES = {
    "Chamonix": ((45.95, 6.85), 2486, 1047, (1870.0, 1230.0), 1250.0),
    "Val Thorens": ((45.25, 6.60), 3226, 886, (2150.0, 1390.0), 1180.0),
}


@pytest.mark.parametrize("name", sorted(STUDY_PLACES))
async def test_the_top_and_the_foot_of_a_ski_area_have_one_freezing_level_that_of_gfs(
    name: str, sim_clock: SimClock, tmp_path: Path
) -> None:
    (lat, lon), top_m, foot_m, (icon_top, icon_foot), gfs_level = STUDY_PLACES[name]
    mf_hourly = _open_meteo_hourly_payload(past_hours=24, forecast_hours=HOURLY_ASKED_HOURS, offset_s=3600, include_uv_and_prob=False)
    daily_with_hourly = {**gateway_daily(), "hourly": mf_hourly["hourly"]}

    def gw_answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=gateway_now() if "current" in request.url.params else daily_with_hourly)

    base = samples.open_meteo_payload()

    def om_answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if is_freezing_request(request):
            return httpx.Response(200, json=gfs_freezing(levels=[gfs_level] * (24 + 78)))
        if "past_hours" in params:
            icon = icon_top if int(params["elevation"]) > (top_m + foot_m) / 2 else icon_foot
            return httpx.Response(200, json=hourly_with_freezing(levels=[icon] * 96, offset_s=3600))
        body: dict[str, Any] = {"utc_offset_seconds": base["utc_offset_seconds"]}
        body.update({block: base[block] for block in ("current", "minutely_15", "daily") if block in params})
        return httpx.Response(200, json=body)

    gateway, public = Provider(answer=gw_answer), Provider(answer=om_answer)
    service = make_service(
        tmp_path / "study.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )
    top = await service.build_point_response(lat, lon, device_type=DeviceType.GENERIC, compact=False, elevation_m=top_m)
    foot = await service.build_point_response(lat, lon, device_type=DeviceType.GENERIC, compact=False, elevation_m=foot_m)

    assert top.weather_provider == foot.weather_provider == "Météo-France (AROME, ARPEGE)"
    assert top.hourly and foot.hourly and len(top.hourly) == len(foot.hourly) == 72
    # One level for the place, hour by hour, at the top and at the foot: GFS's.
    assert [h.freezing_level_m for h in top.hourly] == [h.freezing_level_m for h in foot.hourly] == [round(gfs_level)] * 72
    assert foot_m < gfs_level < top_m
    # ICON's, one per altitude asked, is in the answers of the hourly part, and in no hour.
    assert {round(icon_top), round(icon_foot)}.isdisjoint(h.freezing_level_m for h in [*top.hourly, *foot.hourly])
    # The weather is asked at each altitude; the levels once for the cell, without an altitude: the foot reads the entry of the top.
    freezing = [r for r in public.requests if is_freezing_request(r)]
    assert len(freezing) == 1 and "elevation" not in freezing[0].url.params
    assert len({r.url.params.get("elevation") for r in public.requests if not is_freezing_request(r)}) == 2


async def test_an_overseas_point_at_an_elevation_leaves_arome_om_which_takes_no_altitude(sim_clock: SimClock, tmp_path: Path) -> None:
    provider = overseas_gateway()
    service = make_service(
        tmp_path / "om.db",
        open_meteo=OpenMeteoCollector(http_client=forecast_provider().client()),
        meteofrance_overseas=MeteoFranceOverseasCollector("http://gateway.test", http_client=provider.client()),
    )
    high = await service.build_point_response(*FORT_DE_FRANCE, elevation_m=1200)
    assert high.weather_provider == "Open-Meteo" and provider.count == 0
    plain = await service.build_point_response(*FORT_DE_FRANCE)
    assert plain.weather_provider == "Météo-France (AROME Outre-mer)" and provider.count == 1


# ------------------------------------------------------------------------------------------------ the route


def test_the_route_rounds_the_elevation_to_the_metre_and_refuses_an_impossible_one(world: World) -> None:
    body = world.client.get("/v1/point?lat=45.92&lon=6.87&elevation=2400.4").json()
    assert body["coordinates"]["elevation_m"] == 2400
    assert world.client.get("/v1/point?lat=45.92&lon=6.87").json()["coordinates"]["elevation_m"] is None
    for bad in (-501, 9001, "haut"):
        assert world.client.get(f"/v1/point?lat=45.92&lon=6.87&elevation={bad}").status_code == 422


def test_elevations_within_50m_step_share_upstream_call_and_cache(
    world: World, monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock
) -> None:
    provider = forecast_provider()
    monkeypatch.setattr(world.aggregator, "open_meteo", OpenMeteoCollector(http_client=provider.client()))
    first = world.client.get("/v1/point?lat=45.92&lon=6.87&elevation=2412").json()
    second = world.client.get("/v1/point?lat=45.92&lon=6.87&elevation=2424").json()
    assert first["coordinates"]["elevation_m"] == 2400
    assert second["coordinates"]["elevation_m"] == 2400
    assert provider.count == 2  # now + daily fetched once for both points
    assert {r.url.params.get("elevation") for r in provider.requests} == {"2400"}
