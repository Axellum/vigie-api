"""The snow a source says in warm air is told as rain (ADR 0135)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from app.collectors.warm_snow import without_warm_snow
from app.models.schemas import DailyForecast, HourlyWeatherPoint

DAY = "2027-01-01"
MIDNIGHT = int(datetime(2027, 1, 1, tzinfo=timezone.utc).timestamp()) - 3600  # Paris


def _bundle(tmin: float, code: Optional[int], snow: Optional[float], temps: list[float], codes: list[int], whole: bool = False) -> dict[str, Any]:
    at = [MIDNIGHT + 3600 * h for h in range(24)]
    points = [HourlyWeatherPoint(time_utc=t, temp_c=c, weather_code=k) for t, c, k in zip(at, temps, codes, strict=True)]
    return {
        "utc_offset_s": 3600,
        "daily_10d": [DailyForecast(date=DAY, code=code, tmin=tmin, tmax=8.6, rain_mm=10.0, snowfall_cm=snow)],
        "hourly_all": points if whole else [],
        "code_hours": list(zip(at, codes, strict=True)),
        "temp_hours": list(zip(at, temps, strict=True)),
        "medium_hours": points[::3],
    }


def _snowy(first: int, last: int, code: int = 85) -> list[int]:
    return [code if first <= h < last else 3 for h in range(24)]


def test_saint_malo_has_showers_of_rain_not_of_snow_between_6_and_9_degrees() -> None:
    """Served on 2026-12-26 for 2027-01-01: code 85, 0.2 cm of snow in 10 mm of water, 5.5 to 8.6 °C."""
    for whole in (False, True):
        out = without_warm_snow(_bundle(5.5, 85, 0.2, [5.7] * 24, _snowy(10, 13), whole))
        day = out["daily_10d"][0]
        assert (day.code, day.snowfall_cm, day.rain_mm) == (80, 0.0, 10.0)
        assert [code for _, code in out["code_hours"]] == _snowy(10, 13, 80)
        assert [p.weather_code for p in out["hourly_all"]] == (_snowy(10, 13, 80) if whole else [])
        assert out["medium_hours"][4].weather_code == 80  # 12:00


def test_the_compact_answer_has_no_hours_and_goes_by_the_minimum_of_the_day() -> None:
    bundle = {key: value for key, value in _bundle(5.5, 85, 0.2, [5.7] * 24, _snowy(10, 13)).items() if not key.endswith("hours")}
    assert without_warm_snow(bundle)["daily_10d"][0].code == 80
    bundle["daily_10d"] = [bundle["daily_10d"][0].model_copy(update={"tmin": 3.9})]
    assert without_warm_snow(bundle)["daily_10d"][0].code == 85


def test_after_a_cold_night_the_icon_follows_the_hours_and_the_snow_of_the_day_stays() -> None:
    out = without_warm_snow(_bundle(1.8, 85, 1.3, [1.8] * 8 + [4.1] * 16, _snowy(10, 13)))
    assert (out["daily_10d"][0].code, out["daily_10d"][0].snowfall_cm) == (80, 1.3)


def test_snow_stays_snow_near_zero_and_where_one_end_of_the_hour_is_cold() -> None:
    cold = _bundle(-1.0, 73, 3.0, [0.5] * 24, _snowy(8, 20, 73))
    assert without_warm_snow(cold) == cold
    cooling = without_warm_snow(_bundle(1.0, 85, 0.5, [6.0] * 12 + [3.9] + [1.0] * 11, _snowy(10, 13)))
    assert [code for _, code in cooling["code_hours"]][10:13] == [80, 85, 85]
    assert cooling["daily_10d"][0].code == 85


def test_an_unknown_temperature_proves_nothing_and_weather_without_snow_is_the_same_object() -> None:
    unknown = {**_bundle(1.0, 85, 0.2, [5.0] * 24, _snowy(10, 13)), "temp_hours": [], "medium_hours": []}
    assert without_warm_snow(unknown) == unknown
    plain = _bundle(5.0, 63, 0.0, [6.0] * 24, [63] * 24)
    assert without_warm_snow(plain) is plain


def test_a_day_that_lacks_an_hour_keeps_its_code() -> None:
    bundle = _bundle(1.8, 85, 0.2, [5.0] * 24, _snowy(10, 13))
    bundle["code_hours"] = bundle["code_hours"][:19]
    assert without_warm_snow(bundle)["daily_10d"][0].code == 85
