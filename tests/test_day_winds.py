"""The dominant wind direction and the strongest gust of each day of ``daily`` (``/v1/point``), worked out from the hours the
forecast already asks for: no variable and no request more. Zero network: every provider is mocked."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.day_winds import MIN_HOURS, summarise_day, summarise_days, winds_of_points, with_day_winds
from app.collectors.meteofrance_overseas import daily_forecasts, parse_gateway_overseas
from app.collectors.meteofrance_weather import with_day_winds as with_france_day_winds
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DailyForecast, DeviceType, HourlyWeatherPoint
from tests import samples
from tests.helpers import Provider, SimClock, make_service
from tests.test_meteofrance_overseas import OFFSET as OM_OFFSET
from tests.test_meteofrance_overseas import hour as overseas_hour
from tests.test_meteofrance_overseas import local_midnight_hour
from tests.test_meteofrance_overseas import payload as overseas_payload
from tests.test_point_hourly import _open_meteo_hourly_payload

OFFSET_S = 3600


def local_date(epoch: int, offset_s: int = OFFSET_S) -> str:
    return (datetime.fromtimestamp(epoch, tz=timezone.utc) + timedelta(seconds=offset_s)).date().isoformat()


def wind_payload(forecast_hours: int = 336) -> dict[str, Any]:
    """The hourly answer of Open-Meteo (24 past hours, then ``forecast_hours``) with a wind of our own: 10 km/h from the west, gusts
    of 40, everywhere."""
    payload = _open_meteo_hourly_payload(past_hours=24, forecast_hours=forecast_hours, offset_s=OFFSET_S)
    total = len(payload["hourly"]["time"])
    payload["hourly"]["wind_speed_10m"] = [10.0] * total
    payload["hourly"]["wind_gusts_10m"] = [40.0] * total
    payload["hourly"]["wind_direction_10m"] = [270.0] * total
    return payload


def full_days(payload: dict[str, Any]) -> list[str]:
    """The local dates of the answer that have their 24 hours (its first and last days are cut)."""
    counts: dict[str, int] = {}
    for stamp in payload["hourly"]["time"][:-1]:  # the last time gives only the hour before it
        counts[stamp[:10]] = counts.get(stamp[:10], 0) + 1
    return sorted(d for d, n in counts.items() if n == 24)


def winds(payload: dict[str, Any]) -> dict[str, tuple[int | None, float | None]]:
    kept = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(payload))
    return {date: (deg, gust) for date, deg, gust in kept["wind_days"]}


# ------------------------------------------------------------------------------------------------ the summary of a day


def test_the_direction_is_the_mean_of_the_hours_weighted_by_their_speed() -> None:
    """12 hours of 10 km/h from the north and 12 of 30 from the east: the east wins, not the unweighted mean (45 degrees)."""
    hours = [(10.0, 20.0, 0.0)] * 12 + [(30.0, 50.0, 90.0)] * 12
    deg, gust = summarise_day(hours)
    assert deg == round(math.degrees(math.atan2(360.0, 120.0))) == 72
    assert gust == 50.0


def test_the_direction_wraps_around_north() -> None:
    assert summarise_day([(10.0, 10.0, 350.0)] * 12 + [(10.0, 10.0, 10.0)] * 12)[0] == 0
    assert summarise_day([(10.0, 10.0, 359.7)] * 24)[0] == 0  # 360 is 0, never 360
    assert summarise_day([(10.0, 10.0, 355.0)] * 24)[0] == 355


def test_a_day_with_no_wind_or_opposite_winds_has_no_dominant_direction() -> None:
    assert summarise_day([(0.0, 5.0, 90.0)] * 24) == (None, 5.0)
    assert summarise_day([(10.0, 15.0, 90.0)] * 12 + [(10.0, 15.0, 270.0)] * 12) == (None, 15.0)


def test_a_day_needs_18_hours_known() -> None:
    assert MIN_HOURS == 18
    assert summarise_day([(10.0, 40.0, 270.0)] * 18) == (270, 40.0)
    assert summarise_day([(10.0, 40.0, 270.0)] * 17) == (None, None)
    # The direction and the gust are counted on their own: 18 gusts with 17 directions, a gust without a direction.
    hours = [(10.0, 40.0, 270.0)] * 17 + [(None, 45.0, None)]
    assert summarise_day(hours) == (None, 45.0)
    assert summarise_day([(10.0, None, 270.0)] * 24) == (270, None)
    assert summarise_days([("2026-12-01", None, None, None)] * 24) == []  # nothing known: no row


# ------------------------------------------------------------------------------------------------ Open-Meteo, 336 hours


def test_the_14_days_of_hours_give_each_whole_day_its_direction_and_its_strongest_gust() -> None:
    payload = wind_payload()
    days = full_days(payload)
    assert len(days) >= 13  # 24 + 336 hours from the middle of a day: 14 whole days
    # One gust of 95 km/h in the middle of day 6 (in an hour of the hours the 72 whole ones no longer cover), a wind from the south
    # for that whole day.
    target = days[5]
    for i, stamp in enumerate(payload["hourly"]["time"]):
        if stamp[:10] == target:
            payload["hourly"]["wind_direction_10m"][i] = 180.0
            if stamp.endswith("T14:00"):
                payload["hourly"]["wind_gusts_10m"][i + 1] = 95.0  # a gust is labelled by the end of its hour
    got = winds(payload)
    assert got[target] == (180, 95.0)
    for date in days:
        if date != target:
            assert got[date] == (270, 40.0), date


def test_the_days_the_hours_do_not_whole_cover_have_nothing() -> None:
    """Each value of a day needs 18 hours known for it. The answer's first day is cut by its start (24 past hours from the middle of
    a day) and its last by its end: a gust is given for the hour that starts at a time (read one hour later), so the last time of the
    answer has a direction but no gust."""
    payload = wind_payload()
    got = winds(payload)
    times = payload["hourly"]["time"]
    with_direction: dict[str, int] = {}
    with_gust: dict[str, int] = {}
    for stamp in times:
        with_direction[stamp[:10]] = with_direction.get(stamp[:10], 0) + 1
    for stamp in times[:-1]:
        with_gust[stamp[:10]] = with_gust.get(stamp[:10], 0) + 1
    assert any(n < MIN_HOURS for n in with_direction.values())  # the test has a day that is cut
    for date, n in with_direction.items():
        deg, gust = got.get(date, (None, None))
        assert (deg is not None) == (n >= MIN_HOURS), (date, n)
        assert (gust is not None) == (with_gust.get(date, 0) >= MIN_HOURS), (date, n)


def test_a_gap_in_the_hours_of_a_day_leaves_it_unknown() -> None:
    payload = wind_payload()
    target = full_days(payload)[3]
    nulls = 0
    for i, stamp in enumerate(payload["hourly"]["time"]):
        if stamp[:10] == target and nulls < 7:  # 7 hours without wind: 17 of 24 known
            payload["hourly"]["wind_speed_10m"][i] = None
            nulls += 1
    assert winds(payload)[target] == (None, 40.0)  # the gusts are counted on their own
    nulls = 0
    payload = wind_payload()
    for i, stamp in enumerate(payload["hourly"]["time"]):
        if stamp[:10] == target and nulls < 6:  # 18 of 24 known: enough
            payload["hourly"]["wind_speed_10m"][i] = None
            nulls += 1
    assert winds(payload)[target] == (270, 40.0)


def test_the_cache_keeps_a_row_a_day_and_not_the_hours() -> None:
    kept = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(wind_payload()))
    assert len(kept["wind_days"]) <= 15
    assert all(isinstance(row, tuple) and len(row) == 3 for row in kept["wind_days"])
    assert len(kept["hourly_all"]) == 24 + 72 + 6  # the hours kept whole did not change


def test_the_hourly_request_is_the_one_it_was_and_weighs_the_same() -> None:
    """The summary is read from the hours already asked for: the variables, the days and the weight of the request are unchanged
    by it. (The freezing level left this request for one of its own, from GFS, on 2026-12-21: ADR 0103.)"""
    params = OpenMeteoCollector.request_params("hourly", 48.85, 2.35)
    assert params["hourly"] == OpenMeteoCollector.HOURLY_DETAIL_VARIABLES
    assert len(params["hourly"].split(",")) == 17 and "freezing_level_height" not in params["hourly"]
    assert {"wind_speed_10m", "wind_gusts_10m", "wind_direction_10m"} <= set(params["hourly"].split(","))
    assert "_dominant" not in params["hourly"] and "_dominant" not in OpenMeteoCollector.DAILY_VARIABLES
    assert (params["forecast_hours"], params["forecast_days"], params["past_hours"]) == ("336", "14", "48")
    assert OpenMeteoCollector().call_weight(params) == 1.7
    assert OpenMeteoCollector().call_weight(OpenMeteoCollector.request_params("daily", 48.85, 2.35)) == 1.0


def test_the_days_stay_those_of_the_place_over_a_change_of_time() -> None:
    """The day of an hour is the date of the local time the source wrote: the hours after the clocks change are not moved a day."""
    payload = wind_payload(forecast_hours=96)
    payload["hourly"]["time"] = [f"2026-03-{27 + i // 24}T{i % 24:02d}:00" for i in range(len(payload["hourly"]["time"]))]
    payload["hourly"]["wind_gusts_10m"] = [40.0] * len(payload["hourly"]["time"])
    payload["hourly"]["wind_gusts_10m"][1 + 24 + 23] = 77.0  # the gust of the hour that starts 23:00 on the 28th (labelled 00:00 the 29th)
    got = winds(payload)
    assert got["2026-03-28"][1] == 77.0
    assert got["2026-03-29"][1] == 40.0


# ------------------------------------------------------------------------------------------------ the days of a bundle


def day(date: str, **kw: Any) -> DailyForecast:
    return DailyForecast(date=date, tmin=1.0, tmax=9.0, wind_max=30.0, **kw)


def test_with_day_winds_sets_the_two_fields_from_the_first_source_that_has_the_day() -> None:
    days = [day("2026-12-01"), day("2026-12-02"), day("2026-12-03")]
    out = with_day_winds(days, [("2026-12-01", 90, 55.0)], [("2026-12-01", 270, 10.0), ("2026-12-02", 180, None)])
    assert [(d.wind_deg, d.gust_max) for d in out] == [(90, 55.0), (180, None), (None, None)]
    assert with_day_winds(days, []) == days  # an answer cached before the change has no wind_days: the fields stay unknown
    # The gust of a day that lacks some hours is not below the strongest wind of the day (30 km/h here).
    assert with_day_winds(days[:1], [("2026-12-01", 90, 25.0)])[0].gust_max == 30.0
    already = [day("2026-12-01", wind_deg=10, gust_max=20.0)]
    assert with_day_winds(already, [("2026-12-01", 90, 55.0)]) == already  # what a day has is kept


def test_the_fields_are_optional_and_bounded() -> None:
    assert DailyForecast(date="2026-12-01").wind_deg is None and DailyForecast(date="2026-12-01").gust_max is None
    assert DailyForecast.model_validate({"date": "2026-12-01"}).model_dump()["wind_deg"] is None  # an old cached day
    for bad in ({"wind_deg": 360}, {"wind_deg": -1}, {"gust_max": -1.0}):
        with pytest.raises(ValueError):
            DailyForecast(date="2026-12-01", **bad)


# ------------------------------------------------------------------------------------------------ the point, Open-Meteo


def point_router(hourly: dict[str, Any], dates: list[str], offset_s: int = OFFSET_S) -> Provider:
    base = samples.open_meteo_payload()
    daily = {**base["daily"], "time": dates}
    for key, values in list(daily.items()):
        if key != "time":
            daily[key] = (list(values) * 3)[: len(dates)]

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if "past_hours" in params:
            return httpx.Response(200, json=hourly)
        if "daily" in params:
            return httpx.Response(200, json={"utc_offset_seconds": offset_s, "daily": daily})
        return httpx.Response(200, json={"utc_offset_seconds": offset_s, "current": base["current"], "minutely_15": base["minutely_15"]})

    return Provider(answer=answer)


@pytest.mark.asyncio
async def test_point_gives_each_day_its_direction_and_gust_on_full_points_only(sim_clock: SimClock, tmp_path: Path) -> None:
    payload = wind_payload()
    days = full_days(payload)
    target = days[8]  # beyond the 72 hours kept whole
    for i, stamp in enumerate(payload["hourly"]["time"]):
        if stamp[:10] == target:
            payload["hourly"]["wind_direction_10m"][i] = 45.0
    dates = [days[0], days[1], target, "2099-01-01"]  # a day the hours know nothing of
    service = make_service(tmp_path / "winds.db", open_meteo=OpenMeteoCollector(http_client=point_router(payload, dates).client()))
    compact = await service.build_point_response(40.71, -74.01, compact=True)
    assert [(d.wind_deg, d.gust_max) for d in compact.daily] == [(None, None)] * 4  # no hourly part asked: nothing more asked
    point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=False)
    assert [d.date for d in point.daily] == dates
    assert [(d.wind_deg, d.gust_max) for d in point.daily] == [(270, 40.0), (270, 40.0), (45, 40.0), (None, None)]
    body = point.model_dump(mode="json")
    assert body["daily"][2]["wind_deg"] == 45 and body["daily"][2]["gust_max"] == 40.0
    assert body["daily"][3]["wind_deg"] is None and body["daily"][3]["gust_max"] is None


# ------------------------------------------------------------------------------------------------ Météo-France


def mf_hours(date: str, speed: float, deg: float, gust: float, count: int = 24) -> list[HourlyWeatherPoint]:
    start = int(datetime.fromisoformat(f"{date}T00:00:00").replace(tzinfo=timezone.utc).timestamp()) - OFFSET_S
    return [HourlyWeatherPoint(time_utc=start + 3600 * h, wind_kmh=speed, wind_deg=int(deg), wind_gust_kmh=gust) for h in range(count)]


def test_france_takes_the_models_hours_where_they_cover_a_day_and_open_meteo_after_them() -> None:
    bundle: dict[str, Any] = {
        "utc_offset_s": OFFSET_S,
        "attribution": "Météo-France",
        "daily_10d": [day("2026-12-01"), day("2026-12-02"), day("2026-12-03"), day("2026-12-04")],
        "hourly_all": mf_hours("2026-12-01", 20.0, 90.0, 60.0) + mf_hours("2026-12-02", 20.0, 90.0, 61.0, count=10),
    }
    public = {"wind_days": [("2026-12-01", 270, 30.0), ("2026-12-02", 200, 31.0), ("2026-12-03", 180, 32.0)]}
    out = with_france_day_winds(bundle, public)
    assert out is not None
    # Day 1: the models'; day 2 (10 hours of the models only) and day 3: Open-Meteo's; day 4: nobody's.
    assert [(d.wind_deg, d.gust_max) for d in out["daily_10d"]] == [(90, 60.0), (200, 31.0), (180, 32.0), (None, None)]
    assert "Open-Meteo" in out["attribution"]
    # Without Open-Meteo's hours: the models' day alone, and no credit more.
    models_only = with_france_day_winds(bundle, None)
    assert models_only is not None
    assert [(d.wind_deg, d.gust_max) for d in models_only["daily_10d"]] == [(90, 60.0), (None, None), (None, None), (None, None)]
    assert models_only["attribution"] == "Météo-France"
    # Nothing to add: the bundle itself.
    empty: dict[str, Any] = {"utc_offset_s": OFFSET_S, "daily_10d": [day("2026-12-01")], "hourly_all": []}
    assert with_france_day_winds(empty, None) is empty
    assert with_france_day_winds(None, public) is None


def test_the_hours_of_the_models_are_cut_into_days_at_the_places_offset() -> None:
    points = mf_hours("2026-12-01", 20.0, 90.0, 60.0)
    assert [row[0] for row in winds_of_points(points, OFFSET_S)] == ["2026-12-01"]
    assert winds_of_points(points, None) == []
    assert local_date(points[0].time_utc) == "2026-12-01"


# ------------------------------------------------------------------------------------------------ the overseas territories


def test_overseas_days_have_the_direction_and_the_gust_of_their_hours() -> None:
    start = local_midnight_hour()
    steps = [overseas_hour(start - 1 + i) for i in range(25)]
    for i, step in enumerate(steps):
        step["wind_direction_deg"] = 90.0
        step["gust_kmh"] = 29.0 + i  # the strongest, 53, at the last step of the day
    steps[3]["wind_direction_deg"] = 360.0  # 360 is north, as 0: one hour of north among 23 of east (equal speeds) is 87.5 degrees
    (only,) = daily_forecasts(parse_gateway_overseas(overseas_payload(steps)))
    assert (only.wind_deg, only.gust_max) == (88, 53.0)
    assert only.wind_max == 18.0
    # A day with few hours known for the wind: only the hours that have them count, fewer than 18 leave the fields unknown.
    for step in steps[:7]:
        step["wind_kmh"] = None
        step["wind_direction_deg"] = None
    (sparse,) = daily_forecasts(parse_gateway_overseas(overseas_payload(steps)))
    assert (sparse.wind_deg, sparse.gust_max) == (None, 53.0)
    assert OM_OFFSET == -4 * 3600


@pytest.mark.asyncio
async def test_overseas_days_past_the_model_take_the_wind_of_open_meteos_hours(sim_clock: SimClock, tmp_path: Path) -> None:
    """AROME-OM covers about a day and a half: the days after it come from Open-Meteo's daily part, which has no direction and no gust.
    They take them from Open-Meteo's hourly part, as a point of metropolitan France does (seen at Fort-de-France on 2026-12-20: none on
    the 14 days)."""
    from app.collectors.meteofrance_overseas import MeteoFranceOverseasCollector
    from tests.test_meteofrance_overseas import FORT_DE_FRANCE, gateway

    payload = _open_meteo_hourly_payload(past_hours=24, forecast_hours=336, offset_s=OM_OFFSET)
    total = len(payload["hourly"]["time"])
    payload["hourly"]["wind_speed_10m"] = [10.0] * total
    payload["hourly"]["wind_gusts_10m"] = [40.0] * total
    payload["hourly"]["wind_direction_10m"] = [270.0] * total
    payload["utc_offset_seconds"] = OM_OFFSET
    days = full_days(payload)
    service = make_service(
        tmp_path / "om-winds.db",
        open_meteo=OpenMeteoCollector(http_client=point_router(payload, days, offset_s=OM_OFFSET).client()),
        meteofrance_overseas=MeteoFranceOverseasCollector("http://gateway.test", http_client=gateway().client()),
    )
    point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
    assert point.weather_provider == "Météo-France (AROME Outre-mer)"
    by_date = {d.date: (d.wind_deg, d.gust_max) for d in point.daily}
    late = [date for date in days if date in by_date][-5:]
    assert len(late) == 5
    # The model's steps blow from 80 degrees with gusts of 30 (tests/test_meteofrance_overseas.py) and stop about 40 hours ahead: the
    # last days are Open-Meteo's, from 270 degrees with gusts of 40, or the strongest wind of the day where the daily part has more.
    strongest = {d.date: d.wind_max for d in point.daily}
    assert [by_date[date] for date in late] == [(270, max(40.0, strongest[date] or 0.0)) for date in late]
    assert all(deg is not None and gust is not None for deg, gust in by_date.values())
    assert (80, 30.0) in by_date.values()  # a day the model covers keeps its own wind
    assert point.weather_attribution is not None and "Open-Meteo" in point.weather_attribution


def test_the_compact_snapshot_zones_do_not_carry_the_two_fields() -> None:
    """The snapshot is held to 16 KiB and its display reads neither: a zone's days stay what they were."""
    from app.models.schemas import ZoneWeather

    assert "wind_deg" not in ZoneWeather.model_fields["daily_10d"].annotation.__args__[0].model_fields  # type: ignore[union-attr]
    assert "wind_deg" in DailyForecast.model_fields and "gust_max" in DailyForecast.model_fields
