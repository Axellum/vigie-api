"""The sixth to the eighth day in France told by ECMWF's two models (ADR 0149): the temperature and the rain, each off by default.

Zero network calls: the worlds of ``test_temperature_mean_later.py`` and ``test_rain_mean_served.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import pytest

from app.attribution import CREDITS
from app.collectors import rain_mean
from app.collectors.rain_chance import RAIN_CHANCE_MODEL
from app.collectors.rain_mean import AIFS, SERVED_LATER, daytime, rain_mean_params
from app.models.schemas import DeviceType
from app.services import temperature_mean_served as served
from app.services.means_told import means_told
from tests import test_rain_mean_served as rain
from tests import test_temperature_mean_later as later
from tests import test_temperature_mean_served as two_days
from tests.helpers import SimClock
from tests.test_rain_mean_served import LYON, Rain, amounts, at, dry, hours_of, label, point_of
from tests.test_temperature_mean_served import curve, flat, set_time, shown

IFS, GFS = rain_mean.LATER


@pytest.fixture()
def switched_on(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    for flag in ("TEMPERATURE_MEAN", "TEMPERATURE_MEAN_LATER", "TEMPERATURE_MEAN_WEEK", "RAIN_MEAN", "RAIN_MEAN_WEEK"):
        monkeypatch.setenv(f"VIGIE_{flag}", "1")
    means_told.clear()
    return sim_clock


def told_as(name: str) -> str:
    (step,) = [step for step, n in means_told.last_hour()[name].items() if n]
    return step


def test_each_needs_the_days_before_it() -> None:
    for enabled, name, before in (
        (served.week_enabled, "TEMPERATURE_MEAN_WEEK", "TEMPERATURE_MEAN_LATER"),
        (rain_mean.week_enabled, "RAIN_MEAN_WEEK", "RAIN_MEAN"),
    ):
        assert not enabled({}) and not enabled({f"VIGIE_{name}": "1"}) and not enabled({f"VIGIE_{before}": "1"})
        assert enabled({f"VIGIE_{name}": "1", f"VIGIE_{before}": "1"})
    assert served.temperature_mean_params(*LYON, later=True, week=True)["forecast_days"] == "10"
    assert rain_mean_params(*LYON)["forecast_days"] == "8" and AIFS not in rain_mean_params(*LYON)["models"]
    week = rain_mean_params(*LYON, week=True)
    assert week["forecast_days"] == "11" and week["models"].endswith(AIFS)


# ------------------------------------------------------------------------------------------------ the temperature


def after_the_week(shown_point: dict[str, Any]) -> list[Any]:
    """The days after the eighth, without the low of the night that starts in it: that one follows the evening of the eighth."""
    ninth, *later_ones = shown_point["daily"][9:]
    return [{**ninth, "night_low": None}, *later_ones]


async def without_the_week(world: later.World, folder: Path, monkeypatch: pytest.MonkeyPatch, **asked: Any) -> dict[str, Any]:
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_TEMPERATURE_MEAN_WEEK", "0")
        return shown(await two_days.point_of(world, folder, **asked))


async def test_the_three_days_more_follow_without_a_seam(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = later.World(ecmwf_ifs=flat(18.0), aifs=lambda _day, hour: 14.0 if hour < 15 else 20.0)
    before = await without_the_week(world, tmp_path, monkeypatch)
    point = await two_days.point_of(world, tmp_path)
    for day in (5, 6, 7, 8):
        back = pytest.approx([11 + 8 * k / 6 for k in range(5, 0, -1)], abs=0.051) if day == 8 else [19.0] * 5
        assert curve(point, day)[:19] == [16.0] * 15 + [19.0] * 4 and curve(point, day)[19:] == back
        assert (point.daily[day].tmin, point.daily[day].tmax) == (min(curve(point, day)), 19.0)
    midnight = rain.MIDNIGHT - 3600
    assert point.temp_hourly.seams_utc == [*(midnight + n * 86400 for n in (2, 4)), midnight + 9 * 86400 - 5 * 3600]
    after = shown(point)
    assert after["daily"][:6] == before["daily"][:6] and after_the_week(after) == after_the_week(before)
    assert CREDITS["temperature_of_the_week"].text in point.weather_attribution
    assert CREDITS["temperature_of_two_models"].text not in point.weather_attribution
    assert world.reads_of_all() == 2  # one for each of the two answers
    assert told_as("temperature_later") == "full"
    assert means_told.last_hour()["temperature_week"]["full"] == 1


async def test_the_lowest_and_the_highest_are_those_that_the_models_say(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """IFS gives an hour of six so far ahead: it says beside the warmest of each step, which its curve misses. AIFS has nothing beside its hours."""
    world = later.World(ecmwf_ifs=flat(12.0), aifs=lambda _day, hour: 10.0 if hour < 12 else 14.0)
    world.of_steps[IFS] = (8.0, 17.0)
    before = await without_the_week(world, tmp_path, monkeypatch)
    assert world.asked_of_steps == 0
    point = await two_days.point_of(world, tmp_path)
    assert world.asked_of_steps == 1
    assert [(point.daily[day].tmin, point.daily[day].tmax) for day in (6, 7, 8)] == [(9.0, 15.5)] * 3
    # The curve goes there too, so that the highest of the daylight that the screens write is that of the day.
    assert (min(curve(point, 7)), max(curve(point, 7))) == (9.0, 15.5) and point.daily[7].day_high.temp_c == 15.5
    assert curve(point, 5) == [11.0] * 12 + [13.0] * 12
    assert shown(point)["daily"][:6] == before["daily"][:6]


@pytest.mark.parametrize("said", [(None, None), (40.0, -40.0)])
async def test_the_day_is_never_narrower_than_its_hours(switched_on: SimClock, tmp_path: Path, said: tuple[Optional[float], Optional[float]]) -> None:
    world = later.World(ecmwf_ifs=lambda _day, hour: 12.0 if hour < 12 else 16.0, aifs=lambda _day, hour: 10.0 if hour < 12 else 14.0)
    world.of_steps = {IFS: said, AIFS: said}
    point = await two_days.point_of(world, tmp_path)
    assert [(point.daily[day].tmin, point.daily[day].tmax) for day in (6, 7, 8)] == [(11.0, 15.0)] * 3


async def test_a_model_whose_extremes_are_of_another_run_keeps_its_hours(switched_on: SimClock, tmp_path: Path) -> None:
    """One is warm when the other is cold: their mean is flat, and hides it."""
    world = later.World(ecmwf_ifs=lambda _day, hour: 12.0 if hour < 12 else 16.0, aifs=lambda _day, hour: 14.0 if hour < 12 else 10.0)
    world.of_steps[IFS] = (13.0, 13.0)
    point = await two_days.point_of(world, tmp_path)
    assert curve(point, 7) == [13.0] * 24 and (point.daily[7].tmin, point.daily[7].tmax) == (11.0, 15.0)


async def test_gfs_that_stands_in_says_its_own_days(switched_on: SimClock, tmp_path: Path) -> None:
    world = later.World(ecmwf_ifs=flat(12.0), ncep_gfs013=flat(12.0), aifs=flat(12.0))
    world.of_steps = {IFS: (0.0, 40.0), GFS: (10.0, 16.0)}
    world.no_hour |= {(IFS, 4, 13), (IFS, 7, 13)}
    point = await two_days.point_of(world, tmp_path)
    assert (point.daily[7].tmin, point.daily[7].tmax) == (11.0, 14.0)


async def test_the_height_of_the_place_counts_for_the_days_too(switched_on: SimClock, tmp_path: Path) -> None:
    world = later.World(ecmwf_ifs=flat(12.0), aifs=flat(12.0))
    world.of_steps[IFS] = (8.0, 18.0)
    world.height = 1200.0  # the place is 1,000 m lower
    point = await two_days.point_of(world, tmp_path)
    assert (point.daily[7].tmin, point.daily[7].tmax) == pytest.approx((10 + 6.5, 15 + 6.5))


async def test_the_ninth_day_is_as_it_was(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its source says a highest above all of its hours."""
    plain = later.World._open_meteo

    def with_a_peak(self: later.World, request: Any) -> Any:
        answer = plain(self, request)
        if "daily" not in request.url.params or "models" in request.url.params:
            return answer
        payload = answer.json()
        payload["daily"]["temperature_2m_max"][9:] = [23.0] * len(payload["daily"]["temperature_2m_max"][9:])
        return rain.httpx.Response(200, json=payload)

    monkeypatch.setattr(later.World, "_open_meteo", with_a_peak)
    world = later.World(aifs=flat(18.0))
    before = await without_the_week(world, tmp_path, monkeypatch)
    point = await two_days.point_of(world, tmp_path)
    after = shown(point)
    assert point.daily[9].tmax == 23.0 and after_the_week(after) == after_the_week(before)
    of_the_ninth = rain.MIDNIGHT + 9 * 86400
    for part in ("hourly", "medium_hourly"):
        assert [h for h in after[part] if h["time_utc"] >= of_the_ninth] == [h for h in before[part] if h["time_utc"] >= of_the_ninth]
    assert curve(point, 9) == [11.0] * 24
    steps = [*curve(point, 8)[18:], *curve(point, 9)[:1]]
    assert max(abs(b - a) for a, b in zip(steps, steps[1:], strict=False)) <= (18 + 14) / 2 / 6 - 11 / 6 + 0.11


@pytest.mark.parametrize("weather", [5.0, 17.0])
async def test_no_step_at_the_end_when_the_weather_is_of_another_run(switched_on: SimClock, tmp_path: Path, weather: float) -> None:
    """The weather is kept for six hours, the models for one."""
    world = later.World(best=flat(weather), ecmwf_ifs=flat(12.0), aifs=flat(12.0))
    world.best_with_the_models = flat(11.0)
    point = await two_days.point_of(world, tmp_path)
    steps = [*curve(point, 8)[18:], *curve(point, 9)[:1]]
    assert steps[-1] == weather and max(abs(b - a) for a, b in zip(steps, steps[1:], strict=False)) <= abs(12 - weather) / 6 + 0.11


@pytest.mark.parametrize(("weather", "models", "higher"), [(-2.0, 0.0, 500.0), (-2.0, 0.0, 1000.0), (27.0, 25.0, -500.0), (27.0, 25.0, -1000.0)])
async def test_no_step_at_the_end_in_the_hills(switched_on: SimClock, tmp_path: Path, weather: float, models: float, higher: float) -> None:
    """A frost (a warm hour) is kept as it is at the height of the place, and the ninth day is served at that of the grid."""
    world = later.World(best=flat(weather), ecmwf_ifs=flat(models), aifs=flat(models))
    world.height -= higher
    point = await two_days.point_of(world, tmp_path)
    before, *steps = [*curve(point, 8)[18:], *curve(point, 9)[:1]]
    assert steps[-1] == weather and abs(before - weather) > 3
    assert max(abs(b - a) for a, b in zip([before, *steps], steps, strict=False)) <= abs(before - weather) / 6 + 0.11
    kept = [c <= weather for c in steps] if weather < 0 else [c >= weather for c in steps]
    assert all(kept)


async def test_a_compact_answer_has_the_same_days(switched_on: SimClock, tmp_path: Path) -> None:
    world = later.World(ecmwf_ifs=flat(18.0), aifs=lambda _day, hour: 12.0 if hour < 15 else 20.0)
    world.of_steps[IFS] = (9.0, 22.0)
    whole = await two_days.point_of(world, tmp_path)
    compact = await two_days.point_of(world, tmp_path, compact=True)
    assert len(compact.daily) == 5  # it stops before the week
    assert [(d.tmin, d.tmax) for d in compact.daily] == [(d.tmin, d.tmax) for d in whole.daily[:5]]


async def test_a_frost_and_a_heat_that_were_served_stay(switched_on: SimClock, tmp_path: Path) -> None:
    best = lambda _day, hour: -3.0 if hour < 8 else 26.0 if hour == 15 else 9.0  # noqa: E731
    point = await two_days.point_of(later.World(best=best), tmp_path)
    for day in (6, 7, 8, 9):
        assert all(c <= -3.0 for c in curve(point, day)[:8]) and curve(point, day)[15] >= 26.0
        assert day == 9 or (point.daily[day].tmin == -3.0 and point.daily[day].tmax == 26.0)


@pytest.mark.parametrize(
    ("missing", "noon", "step"),
    [
        ((), 15.0, "full"),
        ((GFS,), 15.0, "full"),
        (((IFS, 4), (IFS, 7)), 14.0, "short"),  # GFS and AIFS on the five days
        (((IFS, 7),), 11.0, "served"),  # IFS stops after the fifth day: these two days keep it, the three others go
        (((AIFS, 7),), 11.0, "served"),
        (((SERVED_LATER, 8),), 11.0, "served"),
        (((IFS, 4), (IFS, 7), (GFS, 7)), 11.0, "served"),
    ],
)
async def test_a_model_missing(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: tuple[Any, ...], noon: float, step: str
) -> None:
    world = later.World(ecmwf_ifs=flat(14.0), ncep_gfs013=flat(12.0))
    for hole in missing:
        model, day = (hole, 7) if isinstance(hole, str) else hole
        world.no_hour.add((model, day, 13))
    before = await without_the_week(world, tmp_path, monkeypatch)
    means_told.clear()
    point = await two_days.point_of(world, tmp_path)
    after = shown(point)
    assert [curve(point, day)[12] for day in (6, 7, 8)] == [noon] * 3
    assert after["daily"][:6] == before["daily"][:6]
    assert told_as("temperature_week") == step
    if step == "served":
        assert after == before


@pytest.mark.parametrize(("today", "sixth"), [("2027-04-22", 15.0), ("2027-04-23", 11.0)])
async def test_the_season_ends_with_the_eighth_day_and_the_two_before_go_on(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, today: str, sixth: float
) -> None:
    set_time(switched_on, monkeypatch, f"{today}T10:10")
    point = await two_days.point_of(later.World(), tmp_path)
    assert (curve(point, 5)[12], curve(point, 6)[12]) == (15.0, sixth)
    assert ("temperature_week" in means_told.last_hour()) == (sixth == 15.0)


# ------------------------------------------------------------------------------------------------ the rain

DAYS = (6, 7, 8)


class RainWorld(rain.World):
    """The same, whose Open-Meteo has AIFS too: its rain alone, as the instance does."""

    def __init__(self, best: Rain = dry, aifs: Rain = dry, **others: Rain) -> None:
        super().__init__(best=best, **others)
        self.aifs = aifs

    def _open_meteo(self, request: Any) -> Any:
        if request.url.params.get("models") == RAIN_CHANCE_MODEL and self.share is not None:
            labels = range(rain.MIDNIGHT, rain.MIDNIGHT + 14 * 86400, 3600)
            hourly = {"time": [label(t) for t in labels], "precipitation_probability": [self.share] * len(labels)}
            days = {"time": [rain.date(day) for day in range(14)], "precipitation_probability_max": [self.share] * 14}
            return rain.httpx.Response(200, json={"utc_offset_seconds": rain.OFFSET, "hourly": hourly, "daily": days})
        if request.url.params.get("models") == rain_mean_params(*LYON, week=True)["models"]:
            answer = self.mean_answer(int(request.url.params["forecast_days"]))
            times = answer["hourly"]["time"]
            labels = range(rain.MIDNIGHT, rain.MIDNIGHT + len(times) * 3600, 3600)
            assert times[-1] == label(labels[-1])
            mm: list[Optional[float]] = list(amounts(self.aifs, labels))
            for i, t in enumerate(labels):
                if (AIFS, (t - 3600 - rain.MIDNIGHT) // 86400) in self.holes and (t - 3600 - rain.MIDNIGHT) % 86400 // 3600 == 13:
                    mm[i] = None
            for variable in ("precipitation", "snowfall", "cloud_cover", "weather_code"):
                answer["hourly"][f"{variable}_{AIFS}"] = mm if variable == "precipitation" else [None] * len(mm)
            return rain.httpx.Response(503) if self.refuse_mean else rain.httpx.Response(200, json=answer)
        return super()._open_meteo(request)


def every(*wet: tuple[int, float]) -> Rain:
    return at(*((day, hour, mm) for day in DAYS for hour, mm in wet))


def as_drawn(point: Any) -> list[tuple[Any, Any]]:
    return [(point.daily[day].rain_mm, point.daily[day].code) for day in DAYS]


def said(point: Any) -> dict[str, Any]:
    whole = point.model_dump()
    return {key: whole[key] for key in ("daily", "hourly", "medium_hourly", "temp_hourly", "rain_hourly", "code_hourly", "sky_hourly", "current")}


async def without_week_rain(world: rain.World, folder: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_RAIN_MEAN_WEEK", "0")
        return said(await point_of(world, folder))


@pytest.mark.parametrize(
    ("best", "others", "likely", "expected"),
    [
        ([1.0, 1.0], [[1.0, 1.0], [0.6, 0.7]], False, [0.0, 0.0]),  # 1.65 mm: under the threshold
        ([1.0, 1.0], [[1.0, 1.0], [0.6, 0.8]], False, None),  # 1.7: the amount served stays
        ([1.0, 1.0], [[1.0, 1.0], [0.6, 0.7]], True, None),  # ECMWF's members say that it rains
        ([0.0, 0.0], [[0.0, 0.0], [0.6, 0.7]], False, None),  # dry for all
        ([0.0, 0.1], [[0.0, 0.1], [0.4, 5.1]], False, [0.0, 2.8]),  # the served one has none: the mean, in its wet hour
    ],
)
def test_the_rain_of_a_daytime(best: list[float], others: list[list[float]], likely: bool, expected: Optional[list[float]]) -> None:
    assert daytime(best, others, likely) == expected


async def test_a_small_rain_of_one_model_goes_and_that_of_the_night_stays(switched_on: SimClock, tmp_path: Path) -> None:
    seen = every((3, 2.0), (10, 0.9), (19, 0.9), (20, 0.4))
    point = await point_of(RainWorld(best=seen, ecmwf_ifs=seen), tmp_path)
    for day in DAYS:
        hours, codes = hours_of(point, day), hours_of(point, day, "code_hourly", "code")
        assert [h for h, mm in enumerate(hours) if mm] == [3, 20] == [h for h, code in enumerate(codes) if code >= 51]
    assert as_drawn(point) == [(2.4, 2)] * 3
    assert CREDITS["rain_of_several_models"].text in point.weather_attribution


async def test_a_rain_of_both_keeps_the_amount_served(switched_on: SimClock, tmp_path: Path) -> None:
    seen = every((10, 3.0), (11, 9.0))
    point = await point_of(RainWorld(best=seen, ecmwf_ifs=seen, aifs=every((15, 1.0))), tmp_path)
    assert as_drawn(point) == [(12.0, 61)] * 3 and hours_of(point, 7)[10:16] == [3.0, 9.0, 0.0, 0.0, 0.0, 0.0]
    assert told_as("rain_week") == "full"


async def test_a_rain_aifs_alone_sees_is_added_with_its_code(switched_on: SimClock, tmp_path: Path) -> None:
    point = await point_of(RainWorld(aifs=every((14, 8.0))), tmp_path)
    assert as_drawn(point) == [(4.0, 63)] * 3 and hours_of(point, 8)[14] == 4.0


@pytest.mark.parametrize("share", [70, None])
async def test_a_dry_day_is_not_said_beside_a_high_chance_nor_an_unknown_one(switched_on: SimClock, tmp_path: Path, share: Optional[int]) -> None:
    seen = every((10, 1.0))
    world = RainWorld(best=seen, ecmwf_ifs=seen)
    world.share = share
    assert as_drawn(await point_of(world, tmp_path)) == [(1.0, 61)] * 3


@pytest.mark.parametrize(
    ("missing", "rains", "step"),
    [
        ((), False, "full"),
        ((GFS,), False, "full"),
        ((IFS,), False, "short"),  # AIFS alone: 1 mm
        ((AIFS,), True, "short"),  # IFS and GFS: 2 mm
        ((IFS, GFS), False, "short"),
        ((AIFS, IFS), True, "served"),
        ((AIFS, GFS), True, "served"),
        ((SERVED_LATER,), True, "served"),
    ],
)
async def test_a_model_of_the_rain_missing(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: tuple[str, ...], rains: bool, step: str
) -> None:
    seen = every((10, 2.0))
    world = RainWorld(best=seen, ecmwf_ifs=seen, ncep_gfs013=seen, aifs=every((10, 1.0)))
    world.holes = {(model, day) for model in missing for day in DAYS}
    before = await without_week_rain(world, tmp_path, monkeypatch)
    means_told.clear()
    point = await point_of(world, tmp_path)
    assert [day.rain_mm for day in point.daily[6:9]] == ([2.0] * 3 if rains else [0.0] * 3)
    assert told_as("rain_week") == step
    if step == "served":
        assert said(point)["daily"] == before["daily"]


async def test_the_instance_refuses(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = every((10, 1.0))
    world = RainWorld(best=seen, ecmwf_ifs=seen)
    world.refuse_mean = True
    before = await without_week_rain(world, tmp_path, monkeypatch)
    means_told.clear()
    point = await point_of(world, tmp_path)
    assert said(point) == before and as_drawn(point) == [(1.0, 61)] * 3
    assert told_as("rain_week") == "served"


@pytest.mark.parametrize("what", ["snow", "thunder", "snow of the day", "snow of the night"])
async def test_snow_and_thunder_are_left_alone(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, what: str) -> None:
    seen = every((10, 1.0))
    world = RainWorld(best=seen, ecmwf_ifs=seen)
    if what == "snow":
        world.frozen = {(GFS, day, 17) for day in DAYS}
    elif what == "thunder":
        world.thunder = {(day, 17) for day in DAYS}
    elif what == "snow of the day":
        world.snow_on = 7
    else:
        plain = world.mean_answer

        def with_snow(days: int = 8) -> dict[str, Any]:
            answer = plain(days)
            answer["hourly"][f"weather_code_{SERVED_LATER}"][7 * 24 + 23] = 71  # the hour of 22:00
            return answer

        monkeypatch.setattr(world, "mean_answer", with_snow)
    point = await point_of(world, tmp_path)
    alone = [6, 7, 8] if what in ("snow", "thunder") else [7]
    assert [day for day in DAYS if point.daily[day].rain_mm == 1.0] == alone
    assert all(point.daily[day].rain_mm == 0.0 for day in DAYS if day not in alone)


async def test_a_day_of_snow_keeps_the_total_of_its_altitude(switched_on: SimClock, tmp_path: Path) -> None:
    """Its hours are those of the cell: their sum, 1.8 mm here, is not that of the place."""

    def seen(day: int, hour: int) -> float:
        return 1.0 if hour == 10 else 0.8 if (day, hour) == (7, 23) else 0.0

    world = RainWorld(best=seen, ecmwf_ifs=seen)
    world.snow_on = 7
    point = await point_of(world, tmp_path)
    assert (point.daily[7].rain_mm, point.daily[7].code) == (1.0, 61)


async def test_the_snow_of_aifs_changes_nothing_before(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = RainWorld(served=at((2, 10, 0.3)), best=at((4, 10, 0.3)))
    plain = world.mean_answer

    def with_snow(days: int = 8) -> dict[str, Any]:
        answer = plain(days)
        answer["hourly"] = SnowOfAifs(answer["hourly"])
        return answer

    monkeypatch.setattr(world, "mean_answer", with_snow)
    point = await point_of(world, tmp_path)
    assert (point.daily[2].rain_mm, point.daily[4].rain_mm) == (0.0, 0.0)
    assert told_as("rain_week") == "full"


class SnowOfAifs(dict[str, Any]):
    """Hours in which AIFS has snow, whatever the instance is said to have."""

    def __setitem__(self, key: str, value: Any) -> None:
        super().__setitem__(key, [0.7] * len(value) if key == f"snowfall_{AIFS}" else value)


@pytest.mark.parametrize(
    ("today", "said"),
    [
        ("2027-07-10", {"rain"}),
        ("2027-04-21", {"rain", "rain_week", "temperature", "temperature_later", "temperature_week"}),
        ("2027-04-24", {"rain", "rain_week", "temperature", "temperature_later"}),  # the sixth day is 30 April
        ("2027-04-27", {"rain", "temperature"}),
    ],
)
async def test_no_backup_is_said_of_what_is_out_of_its_season(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, today: str, said: set[str]
) -> None:
    """An outage counts only what would be told without it."""
    set_time(switched_on, monkeypatch, f"{today}T10:10")
    for refused in (True, False):
        means_told.clear()
        world = Both()
        world.refuse_mean = world.refuse_temperature = refused
        await point_of(world, tmp_path)
        assert set(means_told.last_hour()) == said, refused


class Both(RainWorld, later.World):
    """The rain of one and the temperature of the other."""

    def __init__(self) -> None:
        later.World.__init__(self)
        self.aifs_rain = dry

    def _open_meteo(self, request: Any) -> Any:
        if request.url.params.get("models") == rain_mean_params(*LYON, week=True)["models"]:
            self.aifs, kept = dry, self.aifs
            try:
                return RainWorld._open_meteo(self, request)
            finally:
                self.aifs = kept
        return later.World._open_meteo(self, request)


async def test_the_other_days_and_the_rest_stay(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def make() -> RainWorld:
        patchy = rain.patchy
        return RainWorld(best=patchy(7), aifs=patchy(19), served=patchy(3), ecmwf_ifs=patchy(11), ncep_gfs013=patchy(13), dwd_icon_eu=patchy(17))

    before = await without_week_rain(make(), tmp_path, monkeypatch)
    point = await point_of(make(), tmp_path)
    after = said(point)
    assert after["daily"][:6] == before["daily"][:6] and after["daily"][9:] == before["daily"][9:] and after["daily"] != before["daily"]
    end = (rain.MIDNIGHT + 6 * 86400 - point.rain_hourly.start_utc) // 3600
    assert after["rain_hourly"]["mm_per_step"][:end] == before["rain_hourly"]["mm_per_step"][:end]
    for part in ("temp_hourly", "sky_hourly", "current"):
        assert after[part] == before[part]
    for day in DAYS:
        hours, codes = hours_of(point, day), hours_of(point, day, "code_hourly", "code")
        assert point.daily[day].rain_mm == pytest.approx(sum(hours), abs=0.0501)
        assert [code >= 51 for code in codes] == [mm > 0 for mm in hours]


async def test_the_rain_of_the_week_stops_in_may(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The sixth day is 30 April: told; the seventh and the eighth are in May."""
    set_time(switched_on, monkeypatch, "2027-04-24T10:10")
    seen = every((10, 1.0))
    world = RainWorld(best=seen, ecmwf_ifs=seen)
    service = world.service(tmp_path)
    point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
    assert [day.rain_mm for day in point.daily[6:9]] == [0.0, 1.0, 1.0]
