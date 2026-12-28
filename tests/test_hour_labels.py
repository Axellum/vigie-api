"""Each hour of the point weather is the hour that STARTS at its time (ADR 0080), whatever its source.

An instant value (temperature, wind, clouds, pressure, day or night) is the forecast at the time; an amount over the hour
(precipitation, its probability, the gust, the UV index, the radiation, the weather code) covers the hour from the time to one hour
later. Open-Meteo (and the vigie-meteo gateway, which answers in its format) and the gateway's AROME-OM steps label such an amount by
the END of its hour, so their parsers read it one hour later; MET Norway's ``next_1_hours`` already starts at its time. In every
source, the rain of 14:00-15:00 UTC is at the label 14:00. The answers are made up in each source's shape; no test touches the network.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from app.collectors.meteofrance_overseas import MeteoFranceOverseasCollector, hourly_points, parse_gateway_overseas
from app.collectors.meteofrance_weather import HOURLY_ASKED_HOURS, LATER_HOURS, MeteoFranceWeatherCollector
from app.collectors.weather import PRECEDING_HOUR_VARIABLES, MetNorwayCollector, OpenMeteoCollector
from app.models.schemas import DeviceType
from tests.helpers import Provider, SimClock, forecast_provider, make_service
from tests.test_meteofrance_overseas import FORT_DE_FRANCE, NOW, hour, series
from tests.test_meteofrance_overseas import payload as overseas_payload
from tests.test_meteofrance_weather import VANNES, gateway_daily, gateway_provider
from tests.test_point_hourly import BASE_UTC, _open_meteo_hourly_payload, _open_meteo_router

T13, T14, T15, T16 = (int(datetime(2026, 12, 9, h, tzinfo=timezone.utc).timestamp()) for h in (13, 14, 15, 16))


def open_meteo_hours(local_times: list[str]) -> dict[str, Any]:
    """An Open-Meteo ``hourly`` block in local time (``timezone=auto``, UTC + 1): 14:00 local is 13:00 UTC.

    The 2.5 mm, the 80 %, the 65 km/h gust, the UV 3, the 300 W/m2 and the rain code 63 are all written at the LAST time, so they
    are the hour that ends then (Open-Meteo's "Preceding hour" rule)."""
    return {
        "utc_offset_seconds": 3600,
        "hourly": {
            "time": local_times,
            "temperature_2m": [10.0, 11.0, 12.0],
            "wind_speed_10m": [5.0, 6.0, 7.0],
            "wind_direction_10m": [90.0, 100.0, 110.0],
            "cloud_cover": [10, 20, 30],
            "pressure_msl": [1010.0, 1011.0, 1012.0],
            "is_day": [1, 1, 0],
            "precipitation": [0.0, 0.0, 2.5],
            "precipitation_probability": [0, 10, 80],
            "wind_gusts_10m": [20.0, 30.0, 65.0],
            "uv_index": [0.5, 1.0, 3.0],
            "shortwave_radiation": [50.0, 100.0, 300.0],
            "weather_code": [1, 2, 63],
        },
    }


def amounts(point: Any) -> tuple[Any, ...]:
    return (
        point.precipitation_mm,
        point.precipitation_probability_pct,
        point.wind_gust_kmh,
        point.uv_index,
        point.shortwave_wm2,
        point.weather_code,
    )


# ------------------------------------------------------------------------------------------------ Open-Meteo


def test_the_variables_read_one_hour_later_are_the_ones_open_meteo_gives_for_the_hour_before() -> None:
    # "Valid time" of https://open-meteo.com/en/docs, read on 2026-12-09; every other variable asked there is "Instant".
    assert PRECEDING_HOUR_VARIABLES == {
        "precipitation",  # Preceding hour sum
        "precipitation_probability",  # Preceding hour probability
        "wind_gusts_10m",  # Preceding hour max
        "uv_index",  # Preceding hour mean
        "shortwave_radiation",  # Preceding hour mean
        "weather_code",  # Instant for clouds and fog, preceding hour for precipitation
    }
    asked = set(OpenMeteoCollector.HOURLY_DETAIL_VARIABLES.split(","))
    assert PRECEDING_HOUR_VARIABLES <= asked


def test_open_meteo_puts_the_rain_of_14_to_15_at_14_and_keeps_the_instants_of_14() -> None:
    parsed = OpenMeteoCollector.parse_hourly(open_meteo_hours(["2026-12-09T14:00", "2026-12-09T15:00", "2026-12-09T16:00"]))
    hours = {p.time_utc: p for p in parsed["hourly_all"]}
    assert sorted(hours) == [T13, T14, T15]
    at14 = hours[T14]
    # The instants of 14:00 itself.
    assert (at14.temp_c, at14.wind_kmh, at14.wind_deg, at14.cloud_cover_pct, at14.pressure_hpa, at14.is_day) == (11.0, 6.0, 100, 20, 1011.0, True)
    # The amounts written at 15:00, which are the hour 14:00-15:00.
    assert amounts(at14) == (2.5, 80, 65.0, 3.0, 300.0, 63)
    assert amounts(hours[T13]) == (0.0, 10, 30.0, 1.0, 100.0, 2)
    # The last time gives only the hour before it: the hour that starts there is unknown, never 0 nor copied.
    assert hours[T15].temp_c == 12.0 and amounts(hours[T15]) == (None,) * 6


def test_open_meteo_never_takes_an_amount_from_a_time_that_is_not_one_hour_later() -> None:
    # 15:00 UTC is missing: the hour 14:00-15:00 is unknown, not the hour that ends at 16:00.
    parsed = OpenMeteoCollector.parse_hourly(open_meteo_hours(["2026-12-09T14:00", "2026-12-09T15:00", "2026-12-09T17:00"]))
    hours = {p.time_utc: p for p in parsed["hourly_all"]}
    assert sorted(hours) == [T13, T14, T16]
    assert amounts(hours[T14]) == (None,) * 6
    assert amounts(hours[T13]) == (0.0, 10, 30.0, 1.0, 100.0, 2)


def test_an_extra_hour_asked_gives_the_amounts_of_the_hour_before_it_and_no_point() -> None:
    parsed = OpenMeteoCollector.parse_hourly(
        open_meteo_hours(["2026-12-09T14:00", "2026-12-09T15:00", "2026-12-09T16:00"]), extra_hour=True
    )
    hours = {p.time_utc: p for p in parsed["hourly_all"]}
    assert sorted(hours) == [T13, T14]
    assert amounts(hours[T14]) == (2.5, 80, 65.0, 3.0, 300.0, 63)


async def test_on_a_point_hourly_rain_hourly_and_sky_hourly_agree_on_the_hour(sim_clock: SimClock, tmp_path: Path) -> None:
    payload = _open_meteo_hourly_payload(forecast_hours=336)
    times = len(payload["hourly"]["time"])
    # Rain only at the time BASE_UTC + 1 h: Open-Meteo's amount of the hour that starts at BASE_UTC (the hour in progress).
    payload["hourly"]["precipitation"] = [3.0 if i == 25 else 0.0 for i in range(times)]
    payload["hourly"]["weather_code"] = [63 if i == 25 else 2 for i in range(times)]
    payload["hourly"]["shortwave_radiation"] = [float(i) for i in range(times)]
    service = make_service(tmp_path / "labels.db", open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(payload).client()))
    point = await service.build_point_response(40.71, -74.01, device_type=DeviceType.WEB, compact=False)
    assert point.hourly is not None and point.rain_hourly is not None and point.sky_hourly is not None
    first, second = point.hourly[0], point.hourly[1]
    assert first.time_utc == point.rain_hourly.start_utc == point.sky_hourly.start_utc == BASE_UTC
    assert (first.precipitation_mm, first.weather_code, second.precipitation_mm, second.weather_code) == (3.0, 63, 0.0, 2)
    assert point.rain_hourly.mm_per_step[:2] == [3.0, 0.0]
    # The radiation of each hour is the value written one hour later, in ``hourly`` and in ``sky_hourly`` alike.
    assert (first.shortwave_wm2, second.shortwave_wm2) == (25.0, 26.0)
    assert point.sky_hourly.shortwave_wm2[:2] == [25, 26]


# ------------------------------------------------------------------------------------------------ Météo-France, metropolitan France


async def test_the_gateway_of_france_puts_the_rain_of_14_to_15_at_14_and_its_last_hour_keeps_its_rain(day_of: Callable[[str], None]) -> None:
    day_of("2026-11-18T06:50+00:00")
    # Local times (UTC + 1, as the gateway answers with ``timezone=auto``): 14:00 local, 13:00 UTC, then one an hour.
    times = [datetime.fromtimestamp(T13 + 3600 * (i + 1), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M") for i in range(HOURLY_ASKED_HOURS)]
    hourly = {
        "time": times,
        "temperature_2m": [float(i) for i in range(len(times))],
        "precipitation": [0.0, 0.0, 2.5] + [0.0] * (len(times) - 4) + [1.2],
        "wind_gusts_10m": [20.0, 30.0, 65.0] + [10.0] * (len(times) - 3),
    }
    gateway = gateway_provider(daily={**gateway_daily(), "hourly": hourly})
    collector = MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client())
    bundle = await collector.fetch_point(*VANNES)
    daily_request = next(r for r in gateway.requests if "daily" in r.url.params)
    assert daily_request.url.params["forecast_hours"] == str(HOURLY_ASKED_HOURS + LATER_HOURS) == "98"
    hours = {p.time_utc: p for p in bundle["hourly_all"]}
    # 72 hours kept: the 73rd time asked only gives the rain of the hour before it.
    assert len(hours) == 72 and max(hours) == T13 + 71 * 3600
    assert (hours[T14].temp_c, hours[T14].precipitation_mm, hours[T14].wind_gust_kmh) == (1.0, 2.5, 65.0)
    assert hours[T13 + 71 * 3600].precipitation_mm == 1.2


# ------------------------------------------------------------------------------------------------ Météo-France, overseas


def test_the_overseas_steps_put_the_rain_and_the_gust_of_14_to_15_at_14() -> None:
    # A gateway step is the hour that ENDS at its time for the rain and the gust ("Pluie de l'heure qui finit à `time`").
    steps = [hour(0, temp=27.0, rain=0.0, cloud=10.0, gust=20.0), hour(1, temp=28.0, rain=3.0, cloud=90.0, gust=55.0), hour(2, temp=29.0)]
    points = {p.time_utc: p for p in hourly_points(parse_gateway_overseas(overseas_payload(steps)))}
    at0 = points[NOW]
    # The instants of the step itself; the rain, the gust and our weather code of the step one hour later.
    assert (at0.temp_c, at0.cloud_cover_pct) == (27.0, 10)
    assert (at0.precipitation_mm, at0.wind_gust_kmh, at0.weather_code) == (3.0, 55.0, 63)
    # The last step has no step after it: its hour's rain, gust and code are unknown.
    last = points[NOW + 2 * 3600]
    assert last.temp_c == 29.0 and (last.precipitation_mm, last.wind_gust_kmh, last.weather_code) == (None, None, None)


async def test_an_overseas_point_gives_the_same_hour_in_hourly_and_rain_hourly(sim_clock: SimClock, tmp_path: Path) -> None:
    steps = series(-30, 40)
    for step in steps:
        if step["time"] == hour(1)["time"]:  # the step that ends one hour after the hour in progress starts
            step["precip_mm"] = 4.2
    provider = Provider(answer=lambda request: httpx.Response(200, json=overseas_payload(steps)))
    service = make_service(
        tmp_path / "om-labels.db",
        open_meteo=OpenMeteoCollector(http_client=forecast_provider().client()),
        meteofrance_overseas=MeteoFranceOverseasCollector("http://gateway.test", http_client=provider.client()),
    )
    point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
    assert point.weather_provider == "Météo-France (AROME Outre-mer)"
    assert point.hourly is not None and point.rain_hourly is not None
    first = point.hourly[0]
    assert first.time_utc == point.rain_hourly.start_utc == NOW  # the hour in progress on the simulation clock
    assert first.precipitation_mm == point.rain_hourly.mm_per_step[0] == 4.2


# ------------------------------------------------------------------------------------------------ MET Norway


def test_met_norway_next_hour_already_starts_at_its_time() -> None:
    payload = {
        "properties": {
            "timeseries": [
                {
                    "time": "2026-12-09T14:00:00Z",
                    "data": {
                        "instant": {"details": {"air_temperature": 11.0}},
                        "next_1_hours": {"summary": {"symbol_code": "rain"}, "details": {"precipitation_amount": 2.5}},
                    },
                },
                {
                    "time": "2026-12-09T15:00:00Z",
                    "data": {
                        "instant": {"details": {"air_temperature": 12.0}},
                        "next_1_hours": {"summary": {"symbol_code": "cloudy"}, "details": {"precipitation_amount": 0.0}},
                    },
                },
            ]
        }
    }
    hours = {p.time_utc: p for p in MetNorwayCollector.parse_response(payload)["hourly_all"]}
    assert (hours[T14].temp_c, hours[T14].precipitation_mm, hours[T14].weather_code) == (11.0, 2.5, 63)
    assert (hours[T15].precipitation_mm, hours[T15].weather_code) == (0.0, 3)
