"""The hours of a forecast by steps of three or six hours go through the lowest and the highest of each step (ADR 0150). Zero network calls."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

import pytest

from app.collectors.coarse_hours import (
    EXTREMES_OF_STEPS,
    extremes_of_days,
    first_hour_moved,
    through_extremes,
    with_hours_through_extremes,
)
from app.collectors.weather import OpenMeteoCollector

NOW = int(datetime(2026, 12, 30, 20, tzinfo=timezone.utc).timestamp())
PARIS = 3600
MIDNIGHT = NOW // 86400 * 86400 - PARIS  # of today, in Paris
DAYS = 14
FIRST_STEP = 6 * 24 + 1  # 01:00 in Paris on the sixth day, 00:00 UTC


def answer(degrees: Any, extremes: Any, offset: int = PARIS, days: int = DAYS) -> dict[str, Any]:
    """``degrees``: of an hour, counted from the midnight of today. ``extremes``: ``(lowest, highest)`` of the step whose first hour is given."""
    start = NOW // 86400 * 86400 - offset
    hours = range(24 * days)
    names = [datetime.fromtimestamp(start + 3600 * k + offset, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M") for k in hours]
    begins = [((start // 3600 + k - 1) // 6 * 6) - start // 3600 for k in hours]
    said = [extremes(b) for b in begins]
    hourly = {
        "time": names,
        "temperature_2m": [degrees(k) for k in hours],
        "temperature_2m_min": [low for low, _ in said],
        "temperature_2m_max": [high for _, high in said],
    }
    return {"utc_offset_seconds": offset, "hourly": hourly}


def around(degrees: Any, warmer: float = 0.0, colder: float = 0.0) -> Any:
    """The extremes of the hours of each step, wider by so much."""
    return lambda b: (min(degrees(k) for k in range(b, b + 7)) - colder, max(degrees(k) for k in range(b, b + 7)) + warmer)


def slope(k: int) -> float:
    """Colder until 07:00, warmer until 13:00, then colder: the values at the ends of the steps are the coldest and the warmest of the curve."""
    of_day = (k - 1) % 24
    return float(abs(of_day - 6) if of_day < 12 else 6 - (of_day - 12) / 2)


def moved(payload: dict[str, Any]) -> list[float]:
    return with_hours_through_extremes(payload, NOW)["hourly"]["temperature_2m"]


def test_the_hours_go_through_the_highest_and_the_lowest_of_the_step() -> None:
    payload = answer(slope, around(slope, warmer=2.0, colder=1.0))
    hours = moved(payload)
    for begin in range(FIRST_STEP, 24 * DAYS - 6, 6):
        low, high = around(slope, 2.0, 1.0)(begin)
        of_step = hours[begin : begin + 7]
        assert (of_step[0], of_step[-1]) == (slope(begin), slope(begin + 6))  # what the model gives is never moved
        assert max(of_step) == pytest.approx(high) and min(of_step) == pytest.approx(low)
    assert payload["hourly"]["temperature_2m"] == [slope(k) for k in range(24 * DAYS)]  # the answer is not modified


def test_nothing_moves_before_the_sixth_day_nor_at_a_midnight() -> None:
    hours = moved(answer(slope, around(slope, warmer=3.0)))
    assert first_hour_moved(NOW, PARIS) == MIDNIGHT + 6 * 86400
    assert hours[: FIRST_STEP + 1] == [slope(k) for k in range(FIRST_STEP + 1)] and hours != [slope(k) for k in range(24 * DAYS)]
    steps = [abs(hours[24 * day] - hours[24 * day - 1]) for day in range(7, DAYS)]
    assert max(steps) <= 3.0


def test_the_hour_of_the_highest_is_that_of_the_curve() -> None:
    def afternoon(k: int) -> float:
        return 10.0 - abs((k - 1) % 24 - 15)  # the warmest at 16:00, inside a step

    hours = moved(answer(afternoon, around(afternoon, warmer=2.0)))
    of_day = hours[7 * 24 : 8 * 24]
    assert of_day.index(max(of_day)) == 16 and max(of_day) == 12.0


def test_a_step_wider_than_its_extremes_is_cut_to_them() -> None:
    """The curve drawn between the values of the model can go beyond what the model says."""

    def swing(k: int) -> float:
        return 14.0 if (k - 1) % 6 == 3 else 10.0

    hours = moved(answer(swing, lambda _begin: (10.0, 11.0)))
    assert max(hours[FIRST_STEP : 24 * DAYS - 6]) == 11.0


@pytest.mark.parametrize("offset", [19800, -12600])
def test_a_place_of_half_hours_is_left_as_it_is(offset: int) -> None:
    payload = answer(slope, around(slope, warmer=2.0), offset)
    assert with_hours_through_extremes(payload, NOW) is payload and extremes_of_days(payload, NOW) == {}


def test_hours_that_are_told_one_by_one_do_not_move() -> None:
    payload = answer(slope, around(slope))
    hours = payload["hourly"]
    hours["temperature_2m_max"] = [max(slope(k - 1), slope(k)) + 0.3 for k in range(24 * DAYS)]
    hours["temperature_2m_min"] = [min(slope(k - 1), slope(k)) - 0.3 for k in range(24 * DAYS)]
    assert with_hours_through_extremes(payload, NOW) is payload and extremes_of_days(payload, NOW) == {}


def test_steps_of_three_hours_too() -> None:
    def said(k: int) -> tuple[float, float]:
        begin = (k - 2) // 3 * 3 + 1  # the steps end at 01:00, 04:00… in Paris
        return min(slope(n) for n in range(begin, begin + 4)), max(slope(n) for n in range(begin, begin + 4)) + 1.0

    payload = answer(slope, around(slope))
    payload["hourly"]["temperature_2m_min"], payload["hourly"]["temperature_2m_max"] = (list(v) for v in zip(*map(said, range(24 * DAYS)), strict=True))
    hours = moved(payload)
    for begin in range(FIRST_STEP, 24 * DAYS - 12, 3):
        assert max(hours[begin : begin + 4]) == pytest.approx(said(begin + 1)[1]) and hours[begin] == slope(begin)


@pytest.mark.parametrize("wrong", [None, "12", float("nan"), True])
def test_an_extreme_that_is_missing_leaves_its_step(wrong: Any) -> None:
    payload = answer(slope, around(slope, warmer=2.0))
    begin = FIRST_STEP + 24
    payload["hourly"]["temperature_2m_max"][begin + 3] = wrong
    hours = moved(payload)
    assert hours[begin : begin + 7] == [slope(k) for k in range(begin, begin + 7)] and max(hours[begin + 24 : begin + 48]) == 8.0


def test_the_extremes_of_another_run_move_nothing() -> None:
    """While a run is being published, the hours can be of the new one and their extremes of the old one."""
    payload = answer(slope, lambda _begin: (-9.0, -5.0))
    assert with_hours_through_extremes(payload, NOW) is payload and extremes_of_days(payload, NOW) == {}


def test_one_step_that_is_not_of_the_model_does_not_stop_the_others() -> None:
    """Where the model ends, Open-Meteo goes on with another."""
    said = around(slope, warmer=2.0)
    last = 24 * DAYS - 11
    payload = answer(slope, lambda b: (20.0, 21.0) if b == last else said(b))
    hours = moved(payload)
    assert max(hours[7 * 24 : 8 * 24]) == 8.0 and hours[last:] == [slope(k) for k in range(last, 24 * DAYS)]


@pytest.mark.parametrize("broken", [None, [], {}, {"hourly": None}, {"hourly": {"time": ["x"]}, "utc_offset_seconds": 0}])
def test_an_answer_that_is_none_is_given_back(broken: Any) -> None:
    assert with_hours_through_extremes(broken, NOW) is broken and extremes_of_days(broken, NOW) == {}


def cold_front(k: int) -> float:
    """A mild evening on the seventh day, and a cold day after it."""
    return 11.0 if k < 8 * 24 else max(3.0, 11.0 - (k - 8 * 24))


def test_a_day_has_not_the_highest_of_the_evening_before() -> None:
    """The step from 19:00 to 01:00 is written at the hours 0 and 1 of the day too: Open-Meteo's own day takes its highest, 13 °C at 20:00."""
    payload = answer(cold_front, around(cold_front, warmer=2.0))
    of_day = payload["hourly"]["temperature_2m_max"][8 * 24 : 9 * 24]
    assert max(of_day) == 13.0
    days = extremes_of_days(with_hours_through_extremes(payload, NOW), NOW)
    assert days["2027-01-07"][1] <= 12.0
    assert set(days) == {f"2027-01-{day:02d}" for day in range(5, 13)}


def test_the_days_and_the_hours_agree() -> None:
    payload = {**answer(cold_front, around(cold_front, warmer=2.0)), "daily_units": {}}
    payload["daily"] = {
        "time": [f"2026-12-{day}" for day in (30, 31)] + [f"2027-01-{day:02d}" for day in range(1, 13)],
        "temperature_2m_max": [40.0] * DAYS,
        "temperature_2m_min": [-40.0] * DAYS,
    }

    def days_of(told: dict[str, Any]) -> list[tuple[Optional[float], Optional[float]]]:
        return [(day.tmin, day.tmax) for day in OpenMeteoCollector.parse_daily(told)["daily_10d"]]

    told = with_hours_through_extremes(payload, NOW)
    hours = [round(c, 1) for c in told["hourly"]["temperature_2m"]]
    days = days_of(told)
    assert days[:6] == [(-40.0, 40.0)] * 6
    assert days[6:] == [(min(hours[24 * n : 24 * n + 24]), max(hours[24 * n : 24 * n + 24])) for n in range(6, DAYS)]


def test_only_our_own_instance_is_asked_for_them() -> None:
    for part in ("daily", "hourly"):
        public = OpenMeteoCollector.request_params(part, 48.85, 2.35)
        own = OpenMeteoCollector.own_params(part, public)
        assert own is not None and own["hourly"].endswith(EXTREMES_OF_STEPS) and "temperature_2m," in own["hourly"]
        assert "temperature_2m_max" not in public["hourly"] and {**own, "hourly": ""} == {**public, "hourly": ""}
    assert OpenMeteoCollector.own_params("now", OpenMeteoCollector.request_params("now", 48.85, 2.35)) is None


def test_lists_of_other_lengths_move_nothing() -> None:
    assert through_extremes(0, [1.0] * 7, [0.0] * 6, [2.0] * 7, 0) == {} and through_extremes(0, [1.0] * 7, None, [2.0] * 7, 0) == {}
