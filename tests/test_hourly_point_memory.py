"""The memory an hour of forecast takes in the weather caches (``HourlyWeatherPoint.model_post_init``)."""

from __future__ import annotations

import gc
import tracemalloc
from datetime import datetime, timedelta, timezone
from typing import Any

from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import HourlyWeatherPoint

ALL_FIELDS = set(HourlyWeatherPoint.model_fields)
HOURS = 96


def full_hour(time_utc: int = 0) -> HourlyWeatherPoint:
    return HourlyWeatherPoint(**{**dict.fromkeys(ALL_FIELDS), "time_utc": time_utc})


def payload() -> dict[str, Any]:
    """An hourly answer with a value for every hour, each number an object of its own as in a decoded answer."""
    first = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    return {
        "utc_offset_seconds": 0,
        "hourly": {
            "time": [(first + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(HOURS)],
            "temperature_2m": [10 + i / 7 for i in range(HOURS)],
            "wind_speed_10m": [20 + i / 7 for i in range(HOURS)],
            "pressure_msl": [1000 + i / 7 for i in range(HOURS)],
        },
    }


def test_the_hours_of_a_forecast_share_one_set_of_field_names() -> None:
    hours = OpenMeteoCollector.parse_hourly(payload())["hourly_all"]
    assert len(hours) > 24
    assert {id(hour.model_fields_set) for hour in hours} == {id(full_hour().model_fields_set)}
    assert hours[0].model_fields_set == ALL_FIELDS


def test_an_hour_given_some_fields_keeps_its_own_set() -> None:
    hour = HourlyWeatherPoint(time_utc=0, temp_c=1.0)
    assert hour.model_fields_set == {"time_utc", "temp_c"}
    hour.wind_kmh = 3.0
    assert hour.model_fields_set == {"time_utc", "temp_c", "wind_kmh"}
    assert full_hour().model_fields_set == ALL_FIELDS


def test_changing_or_copying_an_hour_leaves_the_shared_set_as_it_is() -> None:
    hour = full_hour()
    hour.temp_c = 5.0
    copied = hour.model_copy(update={"freezing_level_m": 1200, "not_a_field": 1})
    assert copied.model_fields_set is not hour.model_fields_set
    assert (hour.temp_c, copied.temp_c, copied.freezing_level_m, hour.freezing_level_m) == (5.0, 5.0, 1200, None)
    assert full_hour().model_fields_set == ALL_FIELDS
    assert hour.model_dump(exclude_unset=True) == hour.model_dump()


def test_a_subclass_never_reaches_the_shared_set() -> None:
    class LongerHour(HourlyWeatherPoint):
        extra: int = 0

    hour = LongerHour(**{**dict.fromkeys(ALL_FIELDS), "time_utc": 0})
    hour.extra = 2
    assert hour.model_fields_set == ALL_FIELDS | {"extra"}
    assert full_hour().model_fields_set == ALL_FIELDS


def test_an_hour_in_memory_stays_light() -> None:
    """About 0.6 KiB an hour with the shared set, about 2.8 KiB when each hour has its own."""
    full_hour()
    gc.collect()
    tracemalloc.start()
    try:
        before = tracemalloc.get_traced_memory()[0]
        hours = [full_hour(1_797_930_000 + i) for i in range(500)]
        used = tracemalloc.get_traced_memory()[0] - before
    finally:
        tracemalloc.stop()
    assert used / len(hours) < 1500
