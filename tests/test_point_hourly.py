"""Unit and API tests for hourly weather, 24h pressure history and hourly air quality on ``GET /v1/point``.

Zero network calls: every provider is mocked with ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.attribution import OPEN_METEO_WEATHER, credit_text
from app.collectors.flood_air import AIR_HOURLY_VARIABLES, OpenMeteoAirQualityCollector
from app.collectors.meteofrance_weather import (
    HOURLY_ASKED_HOURS as MF_ASKED_HOURS,
)
from app.collectors.meteofrance_weather import (
    HOURLY_VARIABLES as MF_HOURLY_VARIABLES,
)
from app.collectors.meteofrance_weather import (
    MeteoFranceWeatherCollector,
    merge_france_bundle,
    with_code_hours,
    with_medium_hours,
    with_rain_hours,
    with_sky_hours,
    with_temp_hours,
)
from app.collectors.weather import (
    MetNorwayCollector,
    OpenMeteoCollector,
    code_hourly_of,
    rain_hourly_of,
    sky_hourly_of,
    split_hourly_series,
    temp_hourly_of,
)
from app.models.schemas import DeviceType, HourlyWeatherPoint
from app.services.embedded_frame import verify_embedded_frame_crc
from tests import samples
from tests.conftest import World
from tests.helpers import SNAPSHOT_BUDGET_BYTES, Provider, SimClock, forecast_provider, make_service
from tests.test_meteofrance_weather import VANNES, gateway_daily, gateway_now, now_epoch

FRAME_BUDGET_BYTES = 8192
BASE_UTC = int(SimClock.EPOCH) // 3600 * 3600  # aligned on the simulation clock's UTC hour


def _local_iso(epoch_utc: int, offset_s: int) -> str:
    return (datetime.fromtimestamp(epoch_utc, tz=timezone.utc) + timedelta(seconds=offset_s)).strftime("%Y-%m-%dT%H:%M")


def _open_meteo_hourly_payload(
    *,
    base_utc: int = BASE_UTC,
    past_hours: int = 24,
    forecast_hours: int = 72,
    offset_s: int = 3600,
    include_uv_and_prob: bool = True,
) -> dict[str, Any]:
    total = past_hours + forecast_hours
    epochs = [base_utc + (i - past_hours) * 3600 for i in range(total)]
    hourly: dict[str, Any] = {
        "time": [_local_iso(ep, offset_s) for ep in epochs],
        "temperature_2m": [round(10.0 + (i % 12) * 0.5, 1) for i in range(total)],
        "apparent_temperature": [round(8.5 + (i % 12) * 0.5, 1) for i in range(total)],
        "dew_point_2m": [round(6.0 + (i % 6) * 0.3, 1) for i in range(total)],
        "precipitation": [0.4 if i % 6 == 0 else 0.0 for i in range(total)],
        "wind_speed_10m": [18.0 + (i % 10) for i in range(total)],
        "wind_gusts_10m": [32.0 + (i % 10) for i in range(total)],
        "wind_direction_10m": [(220 + i * 5) % 360 for i in range(total)],
        "cloud_cover": [(i * 7) % 101 for i in range(total)],
        "cloud_cover_low": [(i * 5) % 101 for i in range(total)],
        "cloud_cover_mid": [(i * 3) % 101 for i in range(total)],
        "cloud_cover_high": [(i * 2) % 101 for i in range(total)],
        "pressure_msl": [round(1005.0 + i * 0.15, 1) for i in range(total)],
        "shortwave_radiation": [240.0 if 6 <= (i % 24) <= 18 else 0.0 for i in range(total)],
        "weather_code": [61 if i % 6 == 0 else 2 for i in range(total)],
        "is_day": [1 if 6 <= (i % 24) <= 18 else 0 for i in range(total)],
    }
    if include_uv_and_prob:
        hourly["precipitation_probability"] = [(i * 10) % 100 for i in range(total)]
        hourly["uv_index"] = [3.2 if 8 <= (i % 24) <= 16 else 0.0 for i in range(total)]
    return {"utc_offset_seconds": offset_s, "hourly": hourly}


def _air_hourly_payload(base_utc: int = BASE_UTC, hours: int = 96, current_offset_hours: int = 12) -> dict[str, Any]:
    epochs = [base_utc + (i - current_offset_hours) * 3600 for i in range(hours)]
    times = [datetime.fromtimestamp(ep, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M") for ep in epochs]
    return {
        "utc_offset_seconds": 0,
        "current": {
            "time": times[current_offset_hours],
            "interval": 3600,
            "us_aqi": 44,
            "uv_index": 2.6,
        },
        "hourly": {
            "time": times,
            "pm2_5": [round(6.0 + (i % 10) * 0.4, 1) for i in range(hours)],
            "pm10": [round(12.0 + (i % 10) * 0.7, 1) for i in range(hours)],
            "ozone": [round(55.0 + (i % 12) * 1.5, 1) for i in range(hours)],
            "nitrogen_dioxide": [round(9.0 + (i % 8) * 0.5, 1) for i in range(hours)],
            "dust": [round(1.5 + (i % 5) * 0.2, 1) for i in range(hours)],
            "european_aqi": [25 + (i % 20) for i in range(hours)],
        },
    }


def _open_meteo_router(hourly_payload: dict[str, Any] | None = None, *, fail_hourly: bool = False) -> Provider:
    base = samples.open_meteo_payload()
    h_payload = hourly_payload if hourly_payload is not None else _open_meteo_hourly_payload()

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if "past_hours" in params:
            if fail_hourly:
                return httpx.Response(503)
            return httpx.Response(200, json=h_payload)
        if "daily" in params:
            return httpx.Response(200, json={"utc_offset_seconds": base["utc_offset_seconds"], "daily": base["daily"]})
        return httpx.Response(
            200,
            json={
                "utc_offset_seconds": base["utc_offset_seconds"],
                "current": base["current"],
                "minutely_15": base["minutely_15"],
            },
        )

    return Provider(answer=answer)


# ============================================================================
# Open-Meteo hourly weather & 24h pressure history
# ============================================================================


def test_open_meteo_hourly_request_params_and_weight() -> None:
    collector = OpenMeteoCollector()
    params = OpenMeteoCollector.request_params("hourly", 48.85, 2.35)
    assert len(params["hourly"].split(",")) == 17 and "freezing_level_height" not in params["hourly"]  # GFS's, apart (ADR 0103)
    # 14 days ahead for the precipitation of ``rain_hourly``: the weight counts days only beyond 14, so it stays 1.7.
    assert params["forecast_hours"] == "336"
    assert params["forecast_days"] == "14"
    assert params["past_hours"] == "48"  # 24 kept, and the whole of yesterday (ADR 0141)
    assert "current" not in params and "daily" not in params and "minutely_15" not in params
    assert collector.call_weight(params) == 1.7


def test_open_meteo_parse_hourly_and_split_at_now() -> None:
    payload = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=72, offset_s=7200)
    # Append an all-null trailing row (past model horizon) that must be skipped, not fabricated.
    for key, arr in payload["hourly"].items():
        arr.append(_local_iso(BASE_UTC + 73 * 3600, 7200) if key == "time" else None)

    parsed = OpenMeteoCollector.parse_hourly(payload)
    assert parsed["utc_offset_s"] == 7200
    assert len(parsed["hourly_all"]) == 96

    hourly, history = split_hourly_series(parsed["hourly_all"], reference_utc=BASE_UTC + 1800)
    assert hourly is not None and history is not None
    assert len(history) == 24
    assert len(hourly) == 72
    assert history[0].time_utc == BASE_UTC - 24 * 3600
    assert history[-1].time_utc == BASE_UTC - 3600
    assert hourly[0].time_utc == BASE_UTC
    assert hourly[-1].time_utc == BASE_UTC + 71 * 3600
    assert history[-1].time_utc < hourly[0].time_utc  # no boundary duplicate
    first = hourly[0]
    assert first.temp_c is not None and first.feels_like_c is not None and first.dew_point_c is not None
    assert first.precipitation_probability_pct is not None and first.uv_index is not None
    assert first.cloud_low_pct is not None and first.cloud_mid_pct is not None and first.cloud_high_pct is not None
    assert first.shortwave_wm2 is not None and isinstance(first.is_day, bool)

    # Three hours later against the same cached series: "now" advances cleanly with no stale forecast hours.
    later_hourly, later_history = split_hourly_series(parsed["hourly_all"], reference_utc=BASE_UTC + 3 * 3600 + 600)
    assert later_hourly is not None and later_history is not None
    assert later_hourly[0].time_utc == BASE_UTC + 3 * 3600
    assert len(later_hourly) == 69
    assert later_history[-1].time_utc == BASE_UTC + 2 * 3600
    assert len(later_history) == 24


def test_split_hourly_series_omits_null_pressure_from_history() -> None:
    points = [
        HourlyWeatherPoint(time_utc=BASE_UTC - 3600, temp_c=11.0, pressure_hpa=None),
        HourlyWeatherPoint(time_utc=BASE_UTC, temp_c=12.0, pressure_hpa=1012.5),
    ]
    hourly, history = split_hourly_series(points, reference_utc=BASE_UTC)
    assert hourly is not None and len(hourly) == 1
    assert history is None


@pytest.mark.asyncio
async def test_open_meteo_hourly_world_point_compact_vs_full(sim_clock: SimClock, tmp_path: Path) -> None:
    om_provider = _open_meteo_router()
    aqi_provider = Provider(_air_hourly_payload())
    service = make_service(
        tmp_path / "world.db",
        open_meteo=OpenMeteoCollector(http_client=om_provider.client()),
        air_quality=OpenMeteoAirQualityCollector(http_client=aqi_provider.client()),
    )

    # Compact profile stays lean and never sends the 17-variable hourly request (nor GFS's freezing levels read with it).
    compact_point = await service.build_point_response(40.71, -74.01, compact=True)
    assert compact_point.hourly is None
    assert compact_point.pressure_history is None
    assert compact_point.air_hourly is None
    assert len(om_provider.with_param("past_hours")) == 0

    # Full profile populates hourly (72h), pressure_history (24h), and air_hourly (72h).
    full_point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=False)
    assert full_point.hourly is not None and len(full_point.hourly) == 72
    assert full_point.pressure_history is not None and len(full_point.pressure_history) == 24
    assert full_point.air_hourly is not None and len(full_point.air_hourly) == 72
    assert full_point.hourly[0].time_utc == BASE_UTC
    assert full_point.pressure_history[-1].time_utc == BASE_UTC - 3600
    assert full_point.air_hourly[0].time_utc == BASE_UTC
    # The hourly part, then GFS's freezing levels of the cell, in an entry of their own (ADR 0103).
    assert [r.url.params.get("models") for r in om_provider.with_param("past_hours")] == [None, "gfs_global"]

    # Cached for 6 hours: polling again 3 hours later does not re-fetch om-hourly. GFS's answer here has no level (this router
    # answers it with the hourly payload): kept 10 minutes only, it is asked again.
    sim_clock.advance(3 * 3600.0)
    cached_point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=False)
    assert cached_point.hourly is not None
    assert [r.url.params.get("models") for r in om_provider.with_param("past_hours")] == [None, "gfs_global", "gfs_global"]


@pytest.mark.asyncio
async def test_open_meteo_hourly_failure_does_not_break_point(sim_clock: SimClock, tmp_path: Path) -> None:
    om_provider = _open_meteo_router(fail_hourly=True)
    service = make_service(tmp_path / "fail_hourly.db", open_meteo=OpenMeteoCollector(http_client=om_provider.client()))
    point = await service.build_point_response(40.71, -74.01, compact=False)
    assert point.current is not None and point.current.temp_c == 18.2
    assert point.hourly is None
    assert point.pressure_history is None


@pytest.mark.asyncio
async def test_open_meteo_hourly_uses_self_hosted_url_first(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    hosts: list[str] = []
    payload = _open_meteo_hourly_payload(past_hours=2, forecast_hours=4)

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(200, json=payload)

    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://open-meteo.internal:8081/v1/forecast")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        collector = OpenMeteoCollector(http_client=client)
        result = await collector.fetch_hourly(40.71, -74.01)
        assert len(result["hourly_all"]) == 6
        assert hosts == ["open-meteo.internal", "open-meteo.internal"]  # the hourly part, then GFS's freezing levels
        assert collector.usage.calls(sim_clock.monotonic()) == 0
    finally:
        await client.aclose()


# ============================================================================
# The precipitation of each hour of the forecast (``rain_hourly``)
# ============================================================================


def test_keep_rain_beyond_keeps_the_whole_hours_short_and_every_hour_of_rain() -> None:
    payload = _open_meteo_hourly_payload(past_hours=24, forecast_hours=336)
    kept = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(payload))
    # Whole: the 24 past hours, the 72 ahead and the 6 a cached answer can age. The precipitation: all 360 hours.
    assert len(kept["hourly_all"]) == 24 + 72 + 6
    assert kept["hourly_all"][-1].time_utc == BASE_UTC + 77 * 3600
    assert len(kept["rain_hours"]) == 360
    # The payload's 0.4 mm labelled BASE_UTC by Open-Meteo is the hour that ends then: the hour that starts an hour before.
    assert kept["rain_hours"][23] == (BASE_UTC - 3600, 0.4)
    assert kept["rain_hours"][24] == (BASE_UTC, 0.0)
    # The last time of the answer gives only the hour before it: the hour that starts then is unknown, never 0.
    assert kept["rain_hours"][-1] == (BASE_UTC + 335 * 3600, None)
    assert OpenMeteoCollector.keep_rain_beyond({"utc_offset_s": 0, "hourly_all": []})["rain_hours"] == []


def test_keep_rain_beyond_keeps_3h_medium_hours_from_72h_to_168h() -> None:
    payload = _open_meteo_hourly_payload(past_hours=24, forecast_hours=336)
    kept = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(payload))
    # Existing fields remain untouched.
    assert len(kept["hourly_all"]) == 24 + 72 + 6
    assert len(kept["rain_hours"]) == 360
    assert len(kept["sky_hours"]) == 360
    medium = kept["medium_hours"]
    assert medium
    assert all((p.time_utc // 3600) % 3 == 0 for p in medium)
    assert medium[0].time_utc >= BASE_UTC + 72 * 3600
    assert medium[-1].time_utc <= BASE_UTC + (168 + 6) * 3600
    assert OpenMeteoCollector.keep_rain_beyond({"utc_offset_s": 0, "hourly_all": []})["medium_hours"] == []

    # Missing leading past hours (e.g. skipped all-null rows) must not skip +72h..+77h from medium_hours.
    missing_past = {
        "utc_offset_seconds": payload["utc_offset_seconds"],
        "hourly": {k: v[6:] for k, v in payload["hourly"].items()},
    }
    kept_missing = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(missing_past))
    assert kept_missing["medium_hours"] == medium


def test_with_medium_hours_keeps_arpege_beyond_72h_and_completes_from_open_meteo() -> None:
    # Météo-France bundle stopping at +71h: Open-Meteo medium_hours completes from +72h on with credit.
    own_72h = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=11.0) for h in range(-24, 72)]
    bundle = {"attribution": "Météo-France", "hourly_all": own_72h}
    om_medium = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=14.0) for h in range(72, 175) if ((BASE_UTC + h * 3600) // 3600) % 3 == 0]
    out = with_medium_hours(bundle, {"medium_hours": om_medium})
    assert out is not None
    assert out["medium_hours"] == [p for p in om_medium if p.time_utc > BASE_UTC + 71 * 3600]
    assert credit_text(*OPEN_METEO_WEATHER) in out["attribution"]

    # When ARPEGE reaches +96h, hours +72h..+95h at 3h steps come from ARPEGE first, then Open-Meteo after.
    own_96h = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=9.0) for h in range(-24, 96)]
    arpege_bundle = {"attribution": "Météo-France", "hourly_all": own_96h}
    arpege_only = with_medium_hours(arpege_bundle, None)
    assert arpege_only is not None
    assert all(p.temp_c == 9.0 and (p.time_utc // 3600) % 3 == 0 for p in arpege_only["medium_hours"])
    assert arpege_only["medium_hours"][0].time_utc >= BASE_UTC + 72 * 3600
    assert arpege_only["medium_hours"][-1].time_utc <= BASE_UTC + 95 * 3600
    assert credit_text(*OPEN_METEO_WEATHER) not in arpege_only["attribution"]

    completed = with_medium_hours(arpege_bundle, {"medium_hours": om_medium})
    assert completed is not None
    assert [p for p in completed["medium_hours"] if p.time_utc <= BASE_UTC + 95 * 3600] == arpege_only["medium_hours"]
    assert all(p.temp_c == 14.0 and p.time_utc > BASE_UTC + 95 * 3600 for p in completed["medium_hours"] if p.time_utc > BASE_UTC + 95 * 3600)
    assert credit_text(*OPEN_METEO_WEATHER) in completed["attribution"]

    # Nothing after the model hours: bundle returned unchanged without Open-Meteo credit.
    assert with_medium_hours(bundle, {"medium_hours": [HourlyWeatherPoint(time_utc=BASE_UTC + 3 * 3600, temp_c=14.0)]}) is bundle
    assert with_medium_hours(bundle, None) is bundle
    assert with_medium_hours(None, {"medium_hours": om_medium}) is None


def test_with_medium_hours_reaches_day_7_when_france_bundle_has_fewer_than_96_points() -> None:
    om_medium = [
        HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=14.0)
        for h in range(51, 175)
        if ((BASE_UTC + h * 3600) // 3600) % 3 == 0
    ]
    # AROME-only 51h horizon with 24 past hours (75 points < 96): must still complete through +168h (day 7).
    own_51h = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=11.0) for h in range(-24, 51)]
    out_51h = with_medium_hours({"attribution": "Météo-France", "hourly_all": own_51h}, {"medium_hours": om_medium})
    assert out_51h is not None
    assert out_51h["medium_hours"][-1].time_utc >= BASE_UTC + 168 * 3600

    # 24 past hours with 1 all-null hour skipped + 72 forecast hours (95 points < 96): must still reach +168h.
    own_95 = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=11.0) for h in range(-24, 72) if h != -20]
    out_95 = with_medium_hours({"attribution": "Météo-France", "hourly_all": own_95}, {"medium_hours": om_medium})
    assert out_95 is not None
    assert out_95["medium_hours"][-1].time_utc >= BASE_UTC + 168 * 3600


def test_rain_hourly_of_puts_the_hours_of_hourly_first_then_the_later_ones() -> None:
    own = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=10.0, precipitation_mm=1.0) for h in range(-2, 3)]
    later = [(BASE_UTC + h * 3600, 5.0) for h in range(6)] + [(BASE_UTC + 7 * 3600, None), (BASE_UTC + 8 * 3600, 2.0)]
    rain = rain_hourly_of({"hourly_all": own, "rain_hours": later}, BASE_UTC + 1800)
    assert rain is not None
    assert rain.start_utc == BASE_UTC  # the hour in progress, never a past one
    assert rain.interval_minutes == 60
    # The hours of ``hourly`` (1 mm) where they are, Open-Meteo's (5 mm) after the last of them; an hour nobody gives is null.
    assert rain.mm_per_step == [1.0, 1.0, 1.0, 5.0, 5.0, 5.0, None, None, 2.0]


def test_rain_hourly_of_starts_at_the_next_hour_when_one_has_just_ended() -> None:
    own = [HourlyWeatherPoint(time_utc=BASE_UTC, temp_c=10.0, precipitation_mm=9.0)]
    later = [(BASE_UTC, 9.0), (BASE_UTC + 3600, 0.5)]
    for bundle in ({"hourly_all": own, "rain_hours": later}, {"hourly_all": [], "rain_hours": later}):
        last_second = rain_hourly_of(bundle, BASE_UTC + 3599)
        assert last_second is not None and (last_second.start_utc, last_second.mm_per_step) == (BASE_UTC, [9.0, 0.5])
        # On the hour, the 9 mm are the past: they are not the rain to come.
        ended = rain_hourly_of(bundle, BASE_UTC + 3600)
        assert ended is not None and (ended.start_utc, ended.mm_per_step) == (BASE_UTC + 3600, [0.5])


def test_rain_hourly_of_does_not_fill_a_hole_of_hourly_with_another_source() -> None:
    own = [
        HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=10.0, precipitation_mm=mm) for h, mm in enumerate([1.0, None, 1.0])
    ]
    rain = rain_hourly_of({"hourly_all": own, "rain_hours": [(BASE_UTC + h * 3600, 5.0) for h in range(4)]}, BASE_UTC)
    assert rain is not None and rain.mm_per_step == [1.0, None, 1.0, 5.0]


def test_rain_hourly_of_stops_at_the_days_of_the_forecast_and_needs_a_value() -> None:
    rain = rain_hourly_of({"hourly_all": [], "rain_hours": [(BASE_UTC + h * 3600, 0.2) for h in range(400)]}, BASE_UTC)
    assert rain is not None and len(rain.mm_per_step) == 14 * 24
    assert rain_hourly_of({"hourly_all": [], "rain_hours": [(BASE_UTC, None)]}, BASE_UTC) is None
    assert rain_hourly_of({"hourly_all": [], "rain_hours": [(BASE_UTC - 7200, 1.0)]}, BASE_UTC) is None  # over
    assert rain_hourly_of(None, BASE_UTC) is None


def test_with_rain_hours_adds_open_meteo_and_its_credit_only_for_later_hours() -> None:
    own = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=10.0, precipitation_mm=0.0) for h in range(3)]
    bundle = {"attribution": "Météo-France", "hourly_all": own}
    later = {"rain_hours": [(BASE_UTC + h * 3600, 0.5) for h in range(5)]}
    out = with_rain_hours(bundle, later)
    assert out is not None and out["rain_hours"] == [(BASE_UTC + 3 * 3600, 0.5), (BASE_UTC + 4 * 3600, 0.5)]
    assert credit_text(*OPEN_METEO_WEATHER) in out["attribution"]
    # Nothing after the models' hours: the bundle as it was, without Open-Meteo's credit.
    assert with_rain_hours(bundle, {"rain_hours": [(BASE_UTC + h * 3600, 0.5) for h in range(3)]}) is bundle
    assert with_rain_hours(bundle, None) is bundle


@pytest.mark.asyncio
async def test_rain_hourly_reaches_the_days_of_the_forecast_on_full_points_only(sim_clock: SimClock, tmp_path: Path) -> None:
    om_provider = _open_meteo_router(_open_meteo_hourly_payload(forecast_hours=336))
    service = make_service(tmp_path / "rain.db", open_meteo=OpenMeteoCollector(http_client=om_provider.client()))
    compact_point = await service.build_point_response(40.71, -74.01, compact=True)
    assert compact_point.rain_hourly is None
    point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=False)
    assert point.hourly is not None and len(point.hourly) == 72
    assert point.rain_hourly is not None and point.rain_hourly.start_utc == BASE_UTC
    # 335 hours: the last time of the answer (BASE_UTC + 335 h) gives only the rain of the hour before it.
    assert len(point.rain_hourly.mm_per_step) == 335
    # The payload has 0.4 mm at the times BASE_UTC + 6k h, each the hour that ends then: the hours that start 5, 11... h on.
    assert point.rain_hourly.mm_per_step[:12] == [0.0, 0.0, 0.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.0, 0.0, 0.0, 0.4]
    # Non-France Open-Meteo path exposes medium_hourly only on web + compact=false.
    assert point.medium_hourly is not None
    assert all((h.time_utc // 3600) % 3 == 0 for h in point.medium_hourly)
    assert point.medium_hourly[0].time_utc > point.hourly[-1].time_utc
    assert point.medium_hourly[-1].time_utc <= BASE_UTC + 168 * 3600
    assert compact_point.medium_hourly is None
    generic_point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.GENERIC, compact=False)
    assert generic_point.medium_hourly is None


@pytest.mark.asyncio
async def test_france_rain_hourly_goes_on_with_open_meteo_after_the_models(sim_clock: SimClock, tmp_path: Path) -> None:
    mf_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=MF_ASKED_HOURS, offset_s=3600, include_uv_and_prob=False)
    daily_with_hourly = {**gateway_daily(), "hourly": mf_hourly["hourly"]}

    def gw_answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=gateway_now() if "current" in request.url.params else daily_with_hourly)

    public_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=336, offset_s=3600)
    public_hourly["hourly"]["precipitation"] = [1.5] * len(public_hourly["hourly"]["time"])
    service = make_service(
        tmp_path / "fr-rain.db",
        open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(public_hourly).client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=Provider(answer=gw_answer).client()),
    )
    point = await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=False)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    rain = point.rain_hourly
    # 335 hours: Open-Meteo's last time gives only the hour before it.
    assert rain is not None and rain.start_utc == BASE_UTC and len(rain.mm_per_step) == 335
    # The 72 hours of the models first (0.4 mm at the times BASE_UTC + 6k h, each the hour that ends then: the hours that start
    # 5, 11... 71 h on; the 72nd keeps its rain thanks to the extra hour asked), then Open-Meteo's (1.5 mm) for the later ones.
    assert rain.mm_per_step[0] == 0.0 and rain.mm_per_step[5] == 0.4 and rain.mm_per_step[71] == 0.4
    assert set(rain.mm_per_step[72:]) == {1.5}


# ============================================================================
# The clouds by level and the radiation of each hour of the forecast (``sky_hourly``)
# ============================================================================


def test_keep_rain_beyond_keeps_the_sky_of_every_hour() -> None:
    payload = _open_meteo_hourly_payload(past_hours=24, forecast_hours=336)
    kept = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(payload))
    assert len(kept["sky_hours"]) == 360
    # Hour 24 of the payload: low (24 x 5) % 101, mid (24 x 3) % 101, high 24 x 2, and the night (no radiation).
    assert kept["sky_hours"][24] == (BASE_UTC, 19, 72, 48, 0.0)
    assert OpenMeteoCollector.keep_rain_beyond({"utc_offset_s": 0, "hourly_all": []})["sky_hours"] == []


def test_sky_hourly_of_takes_the_radiation_of_each_step_as_it_is() -> None:
    # The hours of ``hourly_all`` and ``sky_hours`` already start at their time (the parser read Open-Meteo's radiation one hour
    # later, ADR 0080): nothing is shifted here any more.
    own = [
        HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, cloud_low_pct=10, cloud_mid_pct=20, cloud_high_pct=30, shortwave_wm2=100.0 * max(h, 0))
        for h in range(-2, 3)
    ]
    later = [(BASE_UTC + h * 3600, 50, 60, 70, 500.0) for h in range(6)]
    later += [(BASE_UTC + 7 * 3600, None, None, None, None), (BASE_UTC + 8 * 3600, 1, 2, 3, 4.6)]
    sky = sky_hourly_of({"hourly_all": own, "sky_hours": later}, BASE_UTC + 1800)
    assert sky is not None
    assert sky.start_utc == BASE_UTC and sky.interval_minutes == 60  # the hour in progress, never a past one
    # The clouds of ``hourly`` where they are, Open-Meteo's after the last of them; a value nobody gives is null.
    assert sky.cloud_low_pct == [10, 10, 10, 50, 50, 50, None, None, 1]
    assert sky.cloud_high_pct == [30, 30, 30, 70, 70, 70, None, None, 3]
    # The radiation of a step is its own, rounded to the W/m2.
    assert sky.shortwave_wm2 == [0, 100, 200, 500, 500, 500, None, None, 5]


def test_sky_hourly_of_stops_at_the_days_of_the_forecast_and_needs_a_value() -> None:
    sky = sky_hourly_of({"hourly_all": [], "sky_hours": [(BASE_UTC + h * 3600, 10, 20, 30, 50.0) for h in range(400)]}, BASE_UTC)
    assert sky is not None and len(sky.cloud_low_pct) == len(sky.shortwave_wm2) == 14 * 24
    assert sky_hourly_of({"hourly_all": [], "sky_hours": [(BASE_UTC, None, None, None, None)]}, BASE_UTC) is None
    assert sky_hourly_of({"hourly_all": [], "sky_hours": [(BASE_UTC - 7200, 1, 1, 1, 1.0)]}, BASE_UTC) is None  # over
    assert sky_hourly_of(None, BASE_UTC) is None


def test_with_sky_hours_adds_open_meteo_and_its_credit_only_for_later_hours() -> None:
    own = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=10.0, cloud_low_pct=40) for h in range(3)]
    bundle = {"attribution": "Météo-France", "hourly_all": own}
    later = {"sky_hours": [(BASE_UTC + h * 3600, 80, 0, 0, 120.0) for h in range(5)]}
    out = with_sky_hours(bundle, later)
    assert out is not None and out["sky_hours"] == [(BASE_UTC + 3 * 3600, 80, 0, 0, 120.0), (BASE_UTC + 4 * 3600, 80, 0, 0, 120.0)]
    assert credit_text(*OPEN_METEO_WEATHER) in out["attribution"]
    # Nothing after the models' hours: the bundle as it was, without Open-Meteo's credit.
    assert with_sky_hours(bundle, {"sky_hours": [(BASE_UTC + h * 3600, 80, 0, 0, 120.0) for h in range(3)]}) is bundle
    assert with_sky_hours(bundle, None) is bundle


@pytest.mark.asyncio
async def test_sky_hourly_reaches_the_days_of_the_forecast_on_full_points_only(sim_clock: SimClock, tmp_path: Path) -> None:
    om_provider = _open_meteo_router(_open_meteo_hourly_payload(forecast_hours=336))
    service = make_service(tmp_path / "sky.db", open_meteo=OpenMeteoCollector(http_client=om_provider.client()))
    compact_point = await service.build_point_response(40.71, -74.01, compact=True)
    assert compact_point.sky_hourly is None
    point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=False)
    sky = point.sky_hourly
    assert sky is not None and sky.start_utc == BASE_UTC and len(sky.cloud_low_pct) == 336
    assert sky.cloud_low_pct[:3] == [19, 24, 29]
    # The payload's sun shines from 06:00 to 18:00 (UTC + 1): the step of 05:00 has the mean of the hour ending at 06:00.
    assert sky.shortwave_wm2[:7] == [0, 0, 0, 0, 0, 240, 240]


@pytest.mark.asyncio
async def test_france_sky_hourly_goes_on_with_open_meteo_after_the_models(sim_clock: SimClock, tmp_path: Path) -> None:
    mf_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=MF_ASKED_HOURS, offset_s=3600, include_uv_and_prob=False)
    daily_with_hourly = {**gateway_daily(), "hourly": mf_hourly["hourly"]}

    def gw_answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=gateway_now() if "current" in request.url.params else daily_with_hourly)

    public_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=336, offset_s=3600)
    public_hourly["hourly"]["cloud_cover_low"] = [90] * len(public_hourly["hourly"]["time"])
    service = make_service(
        tmp_path / "fr-sky.db",
        open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(public_hourly).client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=Provider(answer=gw_answer).client()),
    )
    point = await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=False)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    sky = point.sky_hourly
    assert sky is not None and sky.start_utc == BASE_UTC and len(sky.cloud_low_pct) == 336
    # The 72 hours of the models first (their own low clouds), then Open-Meteo's (90 %) for the later ones, with its credit.
    assert sky.cloud_low_pct[:3] == [19, 24, 29]
    assert set(sky.cloud_low_pct[72:]) == {90}
    assert credit_text(*OPEN_METEO_WEATHER) in (point.weather_attribution or "")
    # Medium-range 3-hour steps beyond +72 h up to +168 h are populated on web + compact=false.
    assert point.medium_hourly is not None and len(point.medium_hourly) == 32
    assert all((h.time_utc // 3600) % 3 == 0 for h in point.medium_hourly)
    assert point.medium_hourly[0].time_utc > point.hourly[-1].time_utc
    assert point.medium_hourly[-1].time_utc <= BASE_UTC + 168 * 3600


# ============================================================================
# The temperature of each hour of the forecast (``temp_hourly``)
# ============================================================================


def test_keep_rain_beyond_keeps_the_temperature_of_every_hour() -> None:
    payload = _open_meteo_hourly_payload(past_hours=24, forecast_hours=336)
    kept = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(payload))
    assert len(kept["temp_hours"]) == 360
    # Hour 24 of the payload is BASE_UTC: 10.0 + (24 % 12) x 0.5, an instant, read at its own time.
    assert kept["temp_hours"][24] == (BASE_UTC, 10.0)
    assert kept["temp_hours"][25] == (BASE_UTC + 3600, 10.5)
    assert OpenMeteoCollector.keep_rain_beyond({"utc_offset_s": 0, "hourly_all": []})["temp_hours"] == []


def test_temp_hourly_of_takes_the_hours_of_hourly_first_then_open_meteo() -> None:
    own = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=10.0 + h) for h in range(-2, 3)]
    later = [(BASE_UTC + h * 3600, 20.0) for h in range(6)]
    later += [(BASE_UTC + 7 * 3600, None), (BASE_UTC + 8 * 3600, 3.04)]
    temp = temp_hourly_of({"hourly_all": own, "temp_hours": later}, BASE_UTC + 1800)
    assert temp is not None
    assert temp.start_utc == BASE_UTC and temp.interval_minutes == 60  # the hour in progress, never a past one
    # The temperatures of ``hourly`` where they are, Open-Meteo's after the last of them; an hour nobody gives is null. Open-Meteo
    # says 20.0 at the last hour of ``hourly`` (12.0): its next hours are brought down by 8.0 x 5/6, 4/6, 3/6, ... (the seam).
    assert temp.temp_c == [10.0, 11.0, 12.0, 13.3, 14.7, 16.0, None, None, 3.0]
    assert temp.seams_utc == [BASE_UTC + 2 * 3600]


def test_temp_hourly_of_stops_at_the_days_of_the_forecast_and_needs_a_value() -> None:
    temp = temp_hourly_of({"hourly_all": [], "temp_hours": [(BASE_UTC + h * 3600, 5.0) for h in range(400)]}, BASE_UTC)
    assert temp is not None and len(temp.temp_c) == 14 * 24
    assert temp_hourly_of({"hourly_all": [], "temp_hours": [(BASE_UTC, None)]}, BASE_UTC) is None
    assert temp_hourly_of({"hourly_all": [], "temp_hours": [(BASE_UTC - 7200, 1.0)]}, BASE_UTC) is None  # over
    assert temp_hourly_of(None, BASE_UTC) is None


def test_with_temp_hours_adds_open_meteo_and_its_credit_only_for_later_hours() -> None:
    own = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, temp_c=10.0) for h in range(3)]
    bundle = {"attribution": "Météo-France", "hourly_all": own}
    out = with_temp_hours(bundle, {"temp_hours": [(BASE_UTC + h * 3600, 25.0) for h in range(5)]})
    # The later hours, and the last hour of the models: the difference there is the step ``temp_hourly_of`` fades.
    assert out is not None and out["temp_hours"] == [(BASE_UTC + h * 3600, 25.0) for h in (2, 3, 4)]
    assert credit_text(*OPEN_METEO_WEATHER) in out["attribution"]
    # Nothing after the models' hours: the bundle as it was, without Open-Meteo's credit.
    assert with_temp_hours(bundle, {"temp_hours": [(BASE_UTC + h * 3600, 25.0) for h in range(3)]}) is bundle
    assert with_temp_hours(bundle, None) is bundle


# The seams read on 2026-12-11: ``/v1/point?compact=false`` of the public instance at 08:01 UTC (its hourly part cached before the
# run of 00 UTC of ECMWF IFS came in, at 07:44 UTC) and our Open-Meteo at 08:02 UTC (that run in).
SEEN_AT = int(datetime(2026, 12, 11, 7, 40, tzinfo=timezone.utc).timestamp())  # when the step of Paris was seen
RUN_SEAM_DAY = int(datetime(2026, 12, 16, 10, tzinfo=timezone.utc).timestamp())  # 10:00 UTC, the first hour of the tests below
RUN_SEAM = RUN_SEAM_DAY + 8 * 3600  # 18:00 UTC: the +144 h of the run of 18 UTC on 2026-12-10


def _one_hour_steps(values: list[Any]) -> list[float]:
    return [round(b - a, 1) for a, b in zip(values, values[1:], strict=False)]


def test_temp_hourly_of_fades_the_seam_between_two_runs_of_ecmwf_in_paris() -> None:
    # Paris, 16/12 from 10:00 to 08:00 UTC the next day: 6.5 at 18:00, the last hour of the newer run, then 9.9 (the older one).
    served = [8.6, 8.9, 9.2, 9.3, 9.2, 9.0, 8.2, 7.2, 6.5, 9.9, 9.9, 9.9, 9.9, 9.8, 9.7, 9.5, 9.3, 8.9, 8.6, 8.4, 8.3, 8.3, 8.4]
    assert max(_one_hour_steps(served)) == 3.4  # the step drawn before
    bundle = {"hourly_all": [], "temp_hours": [(RUN_SEAM_DAY + i * 3600, c) for i, c in enumerate(served)]}
    temp = temp_hourly_of(bundle, SEEN_AT)
    assert temp is not None and temp.start_utc == RUN_SEAM_DAY
    assert temp.seams_utc == [RUN_SEAM]
    # Off the mean slope by 3.75: the older run is brought down by 3.75 x 5/6, 4/6, ... and is untouched from 00:00 UTC on.
    assert temp.temp_c[:9] == served[:9]
    assert temp.temp_c[9:14] == [6.8, 7.4, 8.0, 8.7, 9.2]
    assert temp.temp_c[14:] == served[14:]
    # From 18:00 UTC on it rises by 0.7 an hour at most; the largest step left is the newer run's own (8.2 to 7.2 at 17:00).
    assert max(_one_hour_steps(temp.temp_c[8:15])) <= 0.7
    assert max(abs(s) for s in _one_hour_steps(temp.temp_c)) == 1.0


def test_temp_hourly_of_fades_the_seam_between_two_runs_of_ecmwf_in_lorient() -> None:
    # Lorient, the same hours: 8.3 at 18:00 UTC while the evening cools, then 9.9.
    served = [12.4, 12.7, 12.7, 12.6, 12.3, 11.7, 10.6, 9.3, 8.3, 9.9, 9.4, 9.0, 8.6, 8.2, 7.9, 7.7, 7.5, 7.4, 7.3, 7.4, 7.5, 7.9, 8.5]
    bundle = {"hourly_all": [], "temp_hours": [(RUN_SEAM_DAY + i * 3600, c) for i, c in enumerate(served)]}
    temp = temp_hourly_of(bundle, SEEN_AT)
    assert temp is not None and temp.seams_utc == [RUN_SEAM]
    assert temp.temp_c[:9] == served[:9] and temp.temp_c[14:] == served[14:]
    assert temp.temp_c[9:14] == [7.9, 7.8, 7.8, 7.8, 7.8]
    assert all(s <= 0.1 for s in _one_hour_steps(temp.temp_c[7:15]))  # it goes on cooling, it no longer jumps up


def test_temp_hourly_of_fades_the_step_where_open_meteo_takes_over_from_the_models() -> None:
    # Lorient on 14/12, the last hours of the Météo-France models (to 06:00 UTC), then Open-Meteo, 3.2 above them at 06:00.
    day = int(datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp())
    models = [7.1, 7.5, 7.9, 8.4, 8.6, 8.8, 9.0]
    open_meteo = [12.2, 12.1, 12.0, 12.2, 12.8, 13.3, 13.7, 13.7]  # from 06:00 UTC
    bundle = {
        "hourly_all": [HourlyWeatherPoint(time_utc=day + h * 3600, temp_c=c) for h, c in enumerate(models)],
        "temp_hours": [(day + (6 + h) * 3600, c) for h, c in enumerate(open_meteo)],
    }
    temp = temp_hourly_of(bundle, day)
    assert temp is not None and temp.seams_utc == [day + 6 * 3600]
    # Before: 9.0 then 12.1, a step of 3.1 in one hour. After: the models untouched, Open-Meteo reached at 12:00 UTC.
    assert temp.temp_c == models + [9.4, 9.9, 10.6, 11.7, 12.8, 13.7, 13.7]
    assert max(_one_hour_steps(temp.temp_c)) <= 1.1


def test_temp_hourly_of_leaves_a_step_the_hours_around_explain() -> None:
    # A real fall at 06:00 UTC in the window of the seams, on the slope of the hours around it: no seam.
    falling = [10.0 - 1.1 * i for i in range(8)]  # from 14:00 UTC, through 18:00
    bundle = {"hourly_all": [], "temp_hours": [(RUN_SEAM + (i - 4) * 3600, round(c, 1)) for i, c in enumerate(falling)]}
    temp = temp_hourly_of(bundle, RUN_SEAM - 130 * 3600)
    assert temp is not None and temp.seams_utc == [] and temp.temp_c == [round(c, 1) for c in falling]
    # A step off the slope at 18:00 UTC but 35 hours ahead (the models give every hour there: it can be a front), and the same step
    # 130 hours ahead at 22:00 UTC (no run of ECMWF IFS ends then): untouched.
    steep = [20.0, 20.4, 15.9, 15.6, 15.4]
    for first, ahead in ((RUN_SEAM - 3600, 35), (RUN_SEAM + 3 * 3600, 130)):
        bundle = {"hourly_all": [], "temp_hours": [(first + i * 3600, c) for i, c in enumerate(steep)]}
        temp = temp_hourly_of(bundle, first + 3600 - ahead * 3600)
        assert temp is not None and temp.seams_utc == [] and temp.temp_c == steep


@pytest.mark.asyncio
async def test_temp_hourly_reaches_the_days_of_the_forecast_on_full_points_only(sim_clock: SimClock, tmp_path: Path) -> None:
    om_provider = _open_meteo_router(_open_meteo_hourly_payload(forecast_hours=336))
    service = make_service(tmp_path / "temp.db", open_meteo=OpenMeteoCollector(http_client=om_provider.client()))
    compact_point = await service.build_point_response(40.71, -74.01, compact=True)
    assert compact_point.temp_hourly is None
    for device_type in (DeviceType.WEB, DeviceType.GENERIC):  # every client of the full point, not only the web one
        point = await service.build_point_response(40.71, -74.01, device_type=device_type, compact=False)
        temp = point.temp_hourly
        # 336 hours: a temperature is an instant, so the last time of the answer gives its own hour.
        assert temp is not None and temp.start_utc == BASE_UTC and len(temp.temp_c) == 336
        assert temp.temp_c[:3] == [10.0, 10.5, 11.0]
        # The first hours agree with ``hourly``.
        assert point.hourly is not None and [h.temp_c for h in point.hourly[:3]] == temp.temp_c[:3]


@pytest.mark.asyncio
async def test_france_temp_hourly_goes_on_with_open_meteo_after_the_models(sim_clock: SimClock, tmp_path: Path) -> None:
    mf_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=MF_ASKED_HOURS, offset_s=3600, include_uv_and_prob=False)
    daily_with_hourly = {**gateway_daily(), "hourly": mf_hourly["hourly"]}

    def gw_answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=gateway_now() if "current" in request.url.params else daily_with_hourly)

    public_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=336, offset_s=3600)
    public_hourly["hourly"]["temperature_2m"] = [25.0] * len(public_hourly["hourly"]["time"])
    service = make_service(
        tmp_path / "fr-temp.db",
        open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(public_hourly).client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=Provider(answer=gw_answer).client()),
    )
    point = await service.build_point_response(*VANNES, device_type=DeviceType.GENERIC, compact=False)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    temp = point.temp_hourly
    assert temp is not None and temp.start_utc == BASE_UTC and len(temp.temp_c) == 336
    # The 72 hours of the models first (their own temperatures), then Open-Meteo's (25.0) for the later ones, with its credit.
    assert temp.temp_c[:3] == [10.0, 10.5, 11.0]
    assert set(temp.temp_c[77:]) == {25.0}
    # Open-Meteo is 9.5 above the models at their last hour (15.5): the step is spread over its first six hours.
    assert temp.temp_c[71] == 15.5 and temp.temp_c[72:77] == [17.1, 18.7, 20.2, 21.8, 23.4]
    assert temp.seams_utc == [BASE_UTC + 71 * 3600]
    assert credit_text(*OPEN_METEO_WEATHER) in (point.weather_attribution or "")


# ============================================================================
# The weather code of each hour of the forecast (``code_hourly``)
# ============================================================================


def test_keep_rain_beyond_keeps_the_weather_code_of_every_hour() -> None:
    payload = _open_meteo_hourly_payload(past_hours=24, forecast_hours=336)
    kept = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(payload))
    assert len(kept["code_hours"]) == 360
    # The code is the one of the hour before its time: the hour of row 24 (BASE_UTC) takes row 25 (2), the hour of row 29 row 30 (61).
    assert kept["code_hours"][24] == (BASE_UTC, 2)
    assert kept["code_hours"][29] == (BASE_UTC + 5 * 3600, 61)
    assert OpenMeteoCollector.keep_rain_beyond({"utc_offset_s": 0, "hourly_all": []})["code_hours"] == []


def test_code_hourly_of_takes_the_hours_of_hourly_first_then_open_meteo() -> None:
    own = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, weather_code=60 + h) for h in range(-2, 3)]
    later = [(BASE_UTC + h * 3600, 95) for h in range(6)]
    later += [(BASE_UTC + 7 * 3600, None), (BASE_UTC + 8 * 3600, 0)]
    code = code_hourly_of({"hourly_all": own, "code_hours": later}, BASE_UTC + 1800)
    assert code is not None
    assert code.start_utc == BASE_UTC and code.interval_minutes == 60  # the hour in progress, never a past one
    # The codes of ``hourly`` where they are, Open-Meteo's after the last of them; an hour nobody gives is null, and a clear sky (0) stays 0.
    assert code.code == [60, 61, 62, 95, 95, 95, None, None, 0]


def test_code_hourly_of_stops_at_the_days_of_the_forecast_and_needs_a_value() -> None:
    code = code_hourly_of({"hourly_all": [], "code_hours": [(BASE_UTC + h * 3600, 3) for h in range(400)]}, BASE_UTC)
    assert code is not None and len(code.code) == 14 * 24
    assert code_hourly_of({"hourly_all": [], "code_hours": [(BASE_UTC, None)]}, BASE_UTC) is None
    assert code_hourly_of({"hourly_all": [], "code_hours": [(BASE_UTC - 7200, 1)]}, BASE_UTC) is None  # over
    assert code_hourly_of(None, BASE_UTC) is None


def test_with_code_hours_adds_open_meteo_and_its_credit_only_for_later_hours() -> None:
    own = [HourlyWeatherPoint(time_utc=BASE_UTC + h * 3600, weather_code=3) for h in range(3)]
    bundle = {"attribution": "Météo-France", "hourly_all": own}
    out = with_code_hours(bundle, {"code_hours": [(BASE_UTC + h * 3600, 95) for h in range(5)]})
    assert out is not None and out["code_hours"] == [(BASE_UTC + 3 * 3600, 95), (BASE_UTC + 4 * 3600, 95)]
    assert credit_text(*OPEN_METEO_WEATHER) in out["attribution"]
    # Nothing after the models' hours: the bundle as it was, without Open-Meteo's credit.
    assert with_code_hours(bundle, {"code_hours": [(BASE_UTC + h * 3600, 95) for h in range(3)]}) is bundle
    assert with_code_hours(bundle, None) is bundle


@pytest.mark.asyncio
async def test_code_hourly_reaches_the_days_of_the_forecast_on_full_points_only(sim_clock: SimClock, tmp_path: Path) -> None:
    om_provider = _open_meteo_router(_open_meteo_hourly_payload(forecast_hours=336))
    service = make_service(tmp_path / "code.db", open_meteo=OpenMeteoCollector(http_client=om_provider.client()))
    compact_point = await service.build_point_response(40.71, -74.01, compact=True)
    assert compact_point.code_hourly is None
    for device_type in (DeviceType.WEB, DeviceType.GENERIC):  # every client of the full point, not only the web one
        point = await service.build_point_response(40.71, -74.01, device_type=device_type, compact=False)
        code = point.code_hourly
        # 335 hours: the last time of the answer gives only the code of the hour before it, as for the rain.
        assert code is not None and code.start_utc == BASE_UTC and len(code.code) == 335
        assert all(isinstance(c, int) for c in code.code)
        # The first hours agree with ``hourly``.
        assert point.hourly is not None and [h.weather_code for h in point.hourly[:6]] == code.code[:6]


@pytest.mark.asyncio
async def test_france_code_hourly_goes_on_with_open_meteo_after_the_models(sim_clock: SimClock, tmp_path: Path) -> None:
    mf_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=MF_ASKED_HOURS, offset_s=3600, include_uv_and_prob=False)
    daily_with_hourly = {**gateway_daily(), "hourly": mf_hourly["hourly"]}

    def gw_answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=gateway_now() if "current" in request.url.params else daily_with_hourly)

    public_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=336, offset_s=3600)
    public_hourly["hourly"]["weather_code"] = [95] * len(public_hourly["hourly"]["time"])
    service = make_service(
        tmp_path / "fr-code.db",
        open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(public_hourly).client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=Provider(answer=gw_answer).client()),
    )
    point = await service.build_point_response(*VANNES, device_type=DeviceType.GENERIC, compact=False)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    code = point.code_hourly
    # 335 hours: Open-Meteo's last time gives only the code of the hour before it.
    assert code is not None and code.start_utc == BASE_UTC and len(code.code) == 335
    # The 72 hours of the models first (their own codes, 2 or 61), then Open-Meteo's (95) for the later ones, with its credit.
    assert set(code.code[:72]) <= {2, 61}
    assert set(code.code[72:]) == {95}
    assert credit_text(*OPEN_METEO_WEATHER) in (point.weather_attribution or "")


# ============================================================================
# France gateway (Météo-France AROME / ARPEGE)
# ============================================================================


@pytest.mark.asyncio
async def test_france_gateway_populates_hourly_and_pressure_history_without_fabricating_uv_or_prob(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    mf_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=MF_ASKED_HOURS, offset_s=3600, include_uv_and_prob=False)
    daily_with_hourly = {**gateway_daily(), "hourly": mf_hourly["hourly"]}

    def gw_answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=gateway_now() if "current" in request.url.params else daily_with_hourly)

    gateway = Provider(answer=gw_answer)
    public_hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, offset_s=7200, include_uv_and_prob=False)["hourly"]
    public = forecast_provider({**samples.open_meteo_payload(), "hourly": public_hourly})
    service = make_service(
        tmp_path / "fr.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
        air_quality=OpenMeteoAirQualityCollector(http_client=Provider(_air_hourly_payload()).client()),
    )

    point = await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=False)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    assert point.hourly is not None and len(point.hourly) == 72
    assert point.pressure_history is not None and len(point.pressure_history) == 24
    assert point.air_hourly is not None and len(point.air_hourly) == 72
    # Météo-France models do not provide UV index or precipitation probability: stay null.
    assert all(h.uv_index is None and h.precipitation_probability_pct is None for h in point.hourly)
    assert all(h.temp_c is not None and h.pressure_hpa is not None and h.shortwave_wm2 is not None for h in point.hourly)
    # Gateway received only 2 requests (now + daily/hourly); public Open-Meteo is asked for its hourly part once, and for GFS's
    # freezing levels with it, which the models do not give (this sample answers without one: the hours keep none).
    assert gateway.count == 2
    assert [r.url.params.get("models") for r in public.with_param("past_hours")] == [None, "gfs_global"]
    assert all(h.freezing_level_m is None for h in point.hourly)
    daily_req = next(r for r in gateway.requests if "daily" in r.url.params)
    assert daily_req.url.params["hourly"] == MF_HOURLY_VARIABLES
    # One hour more than the 72 kept: the last one gives the rain of the hour before it (ADR 0080).
    # 25 more, not kept here, give the weather code of the third day (ADR 0127).
    assert daily_req.url.params["forecast_hours"] == "98"
    assert daily_req.url.params["past_hours"] == "48"
    assert "uv_index" not in daily_req.url.params["hourly"] and "probability" not in daily_req.url.params["hourly"]


def test_merge_france_bundle_keeps_hourly_all_optional() -> None:
    now = OpenMeteoCollector.parse_now(gateway_now())
    days = [d for d in OpenMeteoCollector.parse_daily(gateway_daily())["daily_10d"] if d.tmax is not None]
    bundle = merge_france_bundle(
        {"utc_offset_s": 3600, "current": now["current"], "rain_next_60m": now["rain_next_60m"], "daily": days},
        None,
        None,
        *VANNES,
        now_epoch(),
    )
    assert bundle["hourly_all"] == []


# ============================================================================
# MET Norway fallback (honest nulls)
# ============================================================================


@pytest.mark.asyncio
async def test_met_norway_fallback_populates_available_hourly_fields_and_leaves_unknowns_null(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    metno_payload = {
        "properties": {
            "timeseries": [
                {
                    "time": datetime.fromtimestamp(BASE_UTC, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "data": {
                        "instant": {
                            "details": {
                                "air_temperature": 14.8,
                                "relative_humidity": 81.0,
                                "air_pressure_at_sea_level": 1009.5,
                                "wind_speed": 6.0,
                                "wind_from_direction": 255.0,
                                "cloud_area_fraction": 75.4,
                            }
                        },
                        "next_1_hours": {
                            "summary": {"symbol_code": "lightrain_day"},
                            "details": {"precipitation_amount": 1.6},
                        },
                    },
                },
                {
                    "time": datetime.fromtimestamp(BASE_UTC + 3600, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "data": {
                        "instant": {
                            "details": {
                                "air_temperature": 12.0,
                                "air_pressure_at_sea_level": 1010.2,
                                "wind_speed": 5.0,
                                "wind_from_direction": 260.0,
                                "cloud_area_fraction": 30.0,
                            }
                        },
                        "next_1_hours": {
                            "summary": {"symbol_code": "partlycloudy_night"},
                            "details": {"precipitation_amount": 0.0},
                        },
                    },
                },
                {
                    "time": datetime.fromtimestamp(BASE_UTC + 7200, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "data": {
                        "instant": {"details": {"air_temperature": 10.5, "wind_speed": 4.0}},
                        # Only next_6_hours: hourly precipitation_mm and weather_code must stay None.
                        "next_6_hours": {
                            "summary": {"symbol_code": "rain"},
                            "details": {"precipitation_amount": 4.2},
                        },
                    },
                },
            ]
        }
    }
    failing_om = Provider(answer=lambda _req: httpx.Response(503))
    metno = Provider(metno_payload)
    service = make_service(
        tmp_path / "metno.db",
        open_meteo=OpenMeteoCollector(http_client=failing_om.client()),
        met_norway=MetNorwayCollector(http_client=metno.client()),
    )

    point = await service.build_point_response(59.91, 10.75, compact=False)
    assert point.fallback_used is True
    assert point.pressure_history is None
    assert point.hourly is not None and len(point.hourly) == 3

    h0, h1, h2 = point.hourly
    assert (h0.temp_c, h0.precipitation_mm, h0.wind_kmh, h0.wind_deg, h0.cloud_cover_pct, h0.pressure_hpa) == (
        14.8,
        1.6,
        21.6,
        255,
        75,
        1009.5,
    )
    assert h0.weather_code == 61 and h0.is_day is True
    assert h1.weather_code == 2 and h1.is_day is False
    # 6-hour aggregate must never be copied into an hourly precipitation slot.
    assert h2.precipitation_mm is None and h2.weather_code is None and h2.is_day is None
    for h in point.hourly:
        assert h.feels_like_c is None
        assert h.dew_point_c is None
        assert h.precipitation_probability_pct is None
        assert h.wind_gust_kmh is None
        assert h.cloud_low_pct is None and h.cloud_mid_pct is None and h.cloud_high_pct is None
        assert h.uv_index is None and h.shortwave_wm2 is None


# ============================================================================
# Air quality hourly (CAMS via Open-Meteo)
# ============================================================================


def test_air_quality_reads_current_from_hourly_and_builds_72h_series() -> None:
    payload = _air_hourly_payload(base_utc=BASE_UTC, hours=96, current_offset_hours=12)
    status = OpenMeteoAirQualityCollector.parse_response(payload)

    # Current values absent from ``current`` are picked from ``hourly`` at ``current.time`` (index 12).
    assert status.us_aqi == 44 and status.uv_index == 2.6
    assert status.european_aqi == payload["hourly"]["european_aqi"][12]
    assert status.pm2_5_ugm3 == payload["hourly"]["pm2_5"][12]
    assert status.pm10_ugm3 == payload["hourly"]["pm10"][12]
    assert status.dust_ugm3 == payload["hourly"]["dust"][12]

    series = status.hourly_series
    assert series is not None and len(series) == 72
    assert series[0].time_utc == BASE_UTC
    assert series[0].ozone == payload["hourly"]["ozone"][12]
    assert series[0].nitrogen_dioxide == payload["hourly"]["nitrogen_dioxide"][12]
    assert series[-1].time_utc == BASE_UTC + 71 * 3600

    # Private hourly series is not serialized inside AirQualityStatus JSON (keeps compact profile untouched).
    dumped = status.model_dump()
    assert "hourly_series" not in dumped and "_hourly" not in dumped


@pytest.mark.asyncio
async def test_air_quality_stale_cache_preserves_hourly_series(sim_clock: SimClock) -> None:
    fail = False
    payload = _air_hourly_payload()

    def answer(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503) if fail else httpx.Response(200, json=payload)

    collector = OpenMeteoAirQualityCollector(http_client=Provider(answer=answer).client())
    fresh = await collector.fetch_air_quality(48.85, 2.35)
    assert fresh.hourly_series is not None and len(fresh.hourly_series) == 72

    fail = True
    sim_clock.advance(3605.0)
    stale = await collector.fetch_air_quality(48.85, 2.35)
    assert stale.stale is True
    assert stale.hourly_series is not None and len(stale.hourly_series) == 72


def test_air_quality_request_params_include_hourly_variables() -> None:
    outside = OpenMeteoAirQualityCollector.request_params(40.71, -74.01)
    inside = OpenMeteoAirQualityCollector.request_params(48.85, 2.35)
    assert outside["current"] == "us_aqi,uv_index"
    assert outside["hourly"].split(",") == list(AIR_HOURLY_VARIABLES)
    assert inside["hourly"].split(",")[: len(AIR_HOURLY_VARIABLES)] == list(AIR_HOURLY_VARIABLES)
    assert OpenMeteoAirQualityCollector().call_weight(outside) == 1.0
    assert OpenMeteoAirQualityCollector().call_weight(inside) == 1.4


# ============================================================================
# Compact /v1/snapshot and /v1/embedded/frame remain untouched and under budget
# ============================================================================


def test_compact_point_snapshot_and_embedded_frame_stay_under_budget(world: World) -> None:
    point_compact = world.client.get("/v1/point?lat=47.75&lon=-3.36&compact=true").json()
    assert point_compact["hourly"] is None
    assert point_compact["pressure_history"] is None
    assert point_compact["air_hourly"] is None
    assert len(json.dumps(point_compact, separators=(",", ":")).encode("utf-8")) < SNAPSHOT_BUDGET_BYTES

    snap = world.client.get("/v1/snapshot?device_type=tab5&compact=true").json()
    assert len(json.dumps(snap, separators=(",", ":")).encode("utf-8")) < SNAPSHOT_BUDGET_BYTES
    for zone in snap["zones"]:
        assert "hourly" not in zone and "air_hourly" not in zone

    frame = world.client.get("/v1/embedded/frame?device_type=waveshare-7b&lat=47.75&lon=-3.36").text
    assert verify_embedded_frame_crc(frame) is True
    assert len(frame.encode("utf-8")) < FRAME_BUDGET_BYTES
