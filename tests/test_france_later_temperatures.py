"""In France under 500 m, the temperatures of the hours from 48 hours ahead on come from Open-Meteo (ADR 0028, amendment of 2026-12-25).

Zero network calls: every provider is mocked with ``httpx.MockTransport``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.attribution import OPEN_METEO_WEATHER, credit_text
from app.collectors.meteofrance_weather import HOURLY_ASKED_HOURS, MeteoFranceWeatherCollector, with_later_temperatures
from app.collectors.weather import OpenMeteoCollector, temp_hourly_of
from app.models.schemas import DailyForecast, DeviceType, HourlyWeatherPoint
from tests.helpers import Provider, SimClock, make_service
from tests.test_meteofrance_weather import VANNES, gateway_daily, gateway_now
from tests.test_point_hourly import BASE_UTC, _open_meteo_hourly_payload, _open_meteo_router

SEAM = BASE_UTC + 48 * 3600
TURIN = (45.07, 7.69)  # in the box of the gateway, not in France


def _hours(temp: float, wind: float = 40.0, count: int = 72, past: int = 24) -> list[HourlyWeatherPoint]:
    return [
        HourlyWeatherPoint(
            time_utc=BASE_UTC + h * 3600, temp_c=temp, feels_like_c=temp - 2, dew_point_c=temp - 4, wind_kmh=wind, wind_gust_kmh=wind + 20
        )
        for h in range(-past, count)
    ]


def _bundle(temp: float = 10.0, days: Optional[list[DailyForecast]] = None) -> dict[str, Any]:
    return {"attribution": "MF", "utc_offset_s": 0, "hourly_all": _hours(temp), "daily_10d": days or []}


def _public(temp: float = 16.0, elevation: Optional[float] = 40.0, count: int = 78) -> dict[str, Any]:
    return {"hourly_all": _hours(temp, wind=5.0, count=count), "elevation_m": elevation}


def test_the_hours_move_from_one_forecast_to_the_other_over_six_hours() -> None:
    bundle = _bundle()
    out = with_later_temperatures(bundle, _public(), 45.0, BASE_UTC + 1200)
    assert out is not None and out is not bundle
    at = {p.time_utc: p for p in out["hourly_all"]}
    assert all(p.temp_c == 10.0 for t, p in at.items() if t <= SEAM)
    assert [at[SEAM + k * 3600].temp_c for k in range(8)] == [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 16.0]
    # The felt temperature and the dew point move with it.
    assert [at[SEAM + k * 3600].feels_like_c for k in (0, 3, 6, 7)] == [8.0, 11.0, 14.0, 14.0]
    assert [at[SEAM + k * 3600].dew_point_c for k in (0, 3, 6, 7)] == [6.0, 9.0, 12.0, 12.0]
    # The wind and the gust stay the models'.
    assert all(p.wind_kmh == 40.0 and p.wind_gust_kmh == 60.0 for p in out["hourly_all"])
    assert credit_text(*OPEN_METEO_WEATHER) in out["attribution"]
    # The cached parts are not changed.
    assert all(p.temp_c == 10.0 for p in bundle["hourly_all"])


def test_the_curve_of_the_days_lists_the_seam_and_has_no_second_one() -> None:
    public = _public()
    out = with_later_temperatures(_bundle(), public, 45.0, BASE_UTC)
    assert out is not None
    out["temp_hours"] = [(BASE_UTC + h * 3600, 16.0) for h in range(71, 336)]
    temp = temp_hourly_of(out, BASE_UTC)
    assert temp is not None and temp.seams_utc == [SEAM]
    steps = [abs(b - a) for a, b in zip(temp.temp_c, temp.temp_c[1:], strict=False) if a is not None and b is not None]
    assert max(steps) <= 1.0  # six degrees apart, one a hour


@pytest.mark.parametrize(
    ("own", "public"),
    [
        (500.0, _public(elevation=480.0)),  # at 500 m or higher in one answer
        (480.0, _public(elevation=510.0)),
        (300.0, _public(elevation=401.0)),  # two altitudes too far apart
        (None, _public()),
        (45.0, _public(elevation=None)),
        (45.0, _public(count=60)),  # hours missing at Open-Meteo
        (45.0, _public(temp=10.0)),  # the same forecast on both sides: no seam to say
        (45.0, None),
    ],
)
def test_the_hours_stay_the_models_when_the_two_answers_cannot_be_joined(own: Optional[float], public: Optional[dict[str, Any]]) -> None:
    bundle = _bundle()
    assert with_later_temperatures(bundle, public, own, BASE_UTC) is bundle


def test_two_altitudes_100_m_apart_are_still_one_place_and_colder_hours_take_their_dew_point_along() -> None:
    out = with_later_temperatures(_bundle(16.0), _public(10.0, elevation=400.0), 300.0, BASE_UTC)
    assert out is not None
    at = {p.time_utc: p for p in out["hourly_all"]}
    assert [(at[SEAM + k * 3600].temp_c, at[SEAM + k * 3600].dew_point_c) for k in (0, 1, 5, 6)] == [
        (16.0, 12.0),
        (15.0, 11.0),
        (11.0, 7.0),
        (10.0, 6.0),
    ]


def test_an_hour_of_the_passage_the_models_have_not_stays_unknown() -> None:
    bundle = _bundle()
    gap = SEAM + 2 * 3600
    bundle["hourly_all"] = [p.model_copy(update={"temp_c": None}) if p.time_utc == gap else p for p in bundle["hourly_all"]]
    out = with_later_temperatures(bundle, _public(), 45.0, BASE_UTC)
    assert out is not None
    at = {p.time_utc: p for p in out["hourly_all"]}
    assert [at[SEAM + k * 3600].temp_c for k in (1, 2, 3)] == [11.0, None, 13.0]


@pytest.mark.parametrize(
    ("now", "read_at", "expected"),
    [
        # Noon in Paris on 1 November (11:00 UTC): the seam is at noon on the 3rd, whose morning stays the models'.
        ("2026-11-01T11:10", "2026-11-01T11:00", {"2026-11-02": (1.0, 2.0), "2026-11-03": (3.0, 10.0), "2026-11-04": (3.0, 3.0)}),
        # 23:10 in Paris on 31 October: the passage goes on in the first hours of day 3, which the day follows.
        ("2026-10-31T22:10", "2026-10-31T22:00", {"2026-11-02": (1.0, 2.0), "2026-11-03": (3.0, 8.8), "2026-11-04": (1.0, 2.0)}),
        # 00:05 in Paris on 1 November, the models' part read an hour before: their last hour is 22:00 on the 3rd, a day of 23
        # hours the last of which Open-Meteo gives.
        ("2026-10-31T23:05", "2026-10-31T22:00", {"2026-11-02": (1.0, 2.0), "2026-11-03": (3.0, 10.0), "2026-11-04": (1.0, 2.0)}),
    ],
)
def test_a_day_past_the_seam_agrees_with_its_hours_in_the_time_of_the_place(
    now: str, read_at: str, expected: dict[str, tuple[float, float]]
) -> None:
    def epoch(text: str) -> int:
        return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())

    def hours(temp: float, count: int) -> list[HourlyWeatherPoint]:
        return [
            HourlyWeatherPoint(time_utc=epoch(read_at) + h * 3600, temp_c=temp, feels_like_c=temp, dew_point_c=temp) for h in range(-24, count)
        ]

    dates = ["2026-10-31", "2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"]
    bundle = {
        "utc_offset_s": 3600,
        "hourly_all": hours(10.0, 72),
        "daily_10d": [DailyForecast(date=d, tmin=1.0, tmax=2.0, wind_max=50.0) for d in dates],
    }
    public = {"hourly_all": hours(3.0, 78), "temp_hours": [(p.time_utc, p.temp_c) for p in hours(3.0, 336)], "elevation_m": 40.0}
    out = with_later_temperatures(bundle, public, 45.0, epoch(now))
    assert out is not None
    days = {day.date: (day.tmin, day.tmax) for day in out["daily_10d"]}
    assert days == dict.fromkeys(dates, (1.0, 2.0)) | expected
    assert all(day.wind_max == 50.0 for day in out["daily_10d"])
    # Without Open-Meteo's later hours, a day that has not its 24 hours keeps what it had.
    short = with_later_temperatures(bundle, {**public, "temp_hours": []}, 45.0, epoch(now))
    assert short is not None
    assert {day.date: (day.tmin, day.tmax) for day in short["daily_10d"]}["2026-11-04"] == (1.0, 2.0)


def test_a_day_is_not_read_across_two_forecasts_when_the_models_stop_during_the_passage() -> None:
    # The models' last hour is 3 hours after the seam, half-way: the hours after it are Open-Meteo's alone in ``temp_hours``, with a
    # step ``temp_hourly`` spreads later on. A minimum read on both would be that of no served curve.
    last = SEAM + 3 * 3600
    bundle = _bundle()
    bundle["hourly_all"] = [p for p in bundle["hourly_all"] if p.time_utc <= last]
    dates = sorted({datetime.fromtimestamp(BASE_UTC + h * 3600, tz=timezone.utc).date().isoformat() for h in range(96)})
    bundle["daily_10d"] = [DailyForecast(date=d, tmin=1.0, tmax=2.0) for d in dates]
    public = {**_public(), "temp_hours": [(BASE_UTC + h * 3600, 16.0) for h in range(-24, 336)]}
    out = with_later_temperatures(bundle, public, 45.0, BASE_UTC)
    assert out is not None and out["hourly_all"][-1].temp_c == 13.0
    assert datetime.fromtimestamp(last, tz=timezone.utc).hour != 23  # its day is not over
    assert [(day.tmin, day.tmax) for day in out["daily_10d"]] == [(1.0, 2.0)] * len(dates)


def _service(tmp_path: Path, elevation: float) -> tuple[Any, Provider, Provider]:
    mf = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=HOURLY_ASKED_HOURS, offset_s=3600, include_uv_and_prob=False)
    daily = {**gateway_daily(), "hourly": mf["hourly"], "elevation": elevation}
    gateway = Provider(answer=lambda r: httpx.Response(200, json=gateway_now() if "current" in r.url.params else daily))
    hourly = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=336, offset_s=3600)
    hourly["hourly"]["temperature_2m"] = [25.0] * len(hourly["hourly"]["time"])
    public = _open_meteo_router({**hourly, "elevation": elevation})
    service = make_service(
        tmp_path / "later.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )
    return service, gateway, public


async def test_a_point_of_france_is_served_with_them_and_costs_no_request_more(sim_clock: SimClock, tmp_path: Path) -> None:
    service, gateway, public = _service(tmp_path, 20.0)
    point = await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=False)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    assert len(point.hourly) == 72
    temps = [h.temp_c for h in point.hourly]
    assert temps[:49] == [round(10.0 + (h % 12) * 0.5, 1) for h in range(49)]
    assert set(temps[54:]) == {25.0}
    # ``hourly`` and ``temp_hourly`` say the same thing at the same hour, and the seam is given once.
    assert point.temp_hourly.temp_c[:72] == temps and point.temp_hourly.seams_utc == [SEAM]
    assert [h.wind_kmh for h in point.hourly] == [18.0 + ((h + 24) % 10) for h in range(72)]
    assert credit_text(*OPEN_METEO_WEATHER) in (point.weather_attribution or "")
    assert gateway.count == 2 and len(public.with_param("past_hours")) == 2  # as before: the hourly part and GFS's freezing level
    # The map's route reads the same bundle.
    places = await service.build_points_response([VANNES], hours=72)
    assert [h.temp_c for h in places.places[0].hourly] == temps


@pytest.mark.parametrize(("place", "elevation", "asked"), [(TURIN, 240.0, None), (VANNES, 900.0, None), (VANNES, 300.0, 300)])
async def test_a_place_out_of_france_high_up_or_asked_at_an_altitude_keeps_the_models(
    sim_clock: SimClock, tmp_path: Path, place: tuple[float, float], elevation: float, asked: Optional[int]
) -> None:
    service, _gateway, _public_api = _service(tmp_path, elevation)
    point = await service.build_point_response(*place, device_type=DeviceType.WEB, compact=False, elevation_m=asked)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    assert [h.temp_c for h in point.hourly] == [round(10.0 + (h % 12) * 0.5, 1) for h in range(72)]
    assert point.temp_hourly.seams_utc == [BASE_UTC + 71 * 3600]  # the seam of before, after the last hour of the models
