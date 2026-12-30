"""The temperature of the fourth and the fifth day in France as the mean of ECMWF's two models (ADR 0146), off by default.

Zero network calls: ``World`` of ``test_temperature_mean_served.py``, which also answers for AIFS and for ``best_match`` by name.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

from app.attribution import CREDITS
from app.models.schemas import DeviceType
from app.services.temperature_mean_served import (
    LATER,
    SERVED,
    WORLD,
    frost_kept,
    later_enabled,
    models_asked,
    temperature_mean_params,
)
from tests import test_rain_mean_served as rain
from tests import test_temperature_mean_served as two_days
from tests.helpers import SimClock
from tests.test_rain_mean_served import LYON, date, label, point_of
from tests.test_temperature_mean_served import Temperature, curve, flat, set_time, shown

CREDIT = CREDITS["temperature_of_two_models"].text
AIFS = "ecmwf_aifs025_single"
MODELS = temperature_mean_params(*LYON, later=True)["models"]


SIXTEEN = flat(16.0)


class World(two_days.World):
    def __init__(self, french: Temperature = two_days.TEN, best: Temperature = two_days.ELEVEN, aifs: Temperature = SIXTEEN, **others: Any) -> None:
        super().__init__(french, best, **others)
        self.aifs = aifs
        self.of_the_day: dict[str, tuple[Optional[float], Optional[float]]] = {}  # what a model says of each day, else that of its hours
        self.asked_of_days = 0
        self.best_with_the_models: Optional[Temperature] = None  # of another run than the weather

    def _open_meteo(self, request: httpx.Request) -> httpx.Response:
        if request.url.params.get("models") == MODELS:
            if self.refuse_temperature:
                return httpx.Response(503)
            answer = self.all_of_them(int(request.url.params["forecast_days"]))
            if "daily" in request.url.params:
                assert request.url.params["daily"] == "temperature_2m_max,temperature_2m_min"
                self.asked_of_days += 1
                answer["daily"] = self.days_of_models(answer["hourly"])
            return httpx.Response(200, json=answer)
        return super()._open_meteo(request)

    def all_of_them(self, days: int) -> dict[str, Any]:
        labels = [label(t) for t in range(rain.MIDNIGHT, rain.MIDNIGHT + days * 86400, 3600)]
        hourly: dict[str, Any] = {"time": labels}
        for model, of in (self.others_c | {AIFS: self.aifs, SERVED: self.best_with_the_models or self.best_c}).items():
            hourly[f"temperature_2m_{model}"] = self._said(model, of, labels)
        return {"utc_offset_seconds": rain.OFFSET, "elevation": self.height, "hourly": hourly}

    def days_of_models(self, hourly: dict[str, Any]) -> dict[str, Any]:
        count = len(hourly["time"]) // 24
        daily: dict[str, Any] = {"time": [date(day) for day in range(count)]}
        for name, hours in hourly.items():
            if name == "time":
                continue
            model = name.removeprefix("temperature_2m_")
            days = [[c for c in hours[24 * day : 24 * day + 24] if c is not None] for day in range(count)]
            low, high = self.of_the_day.get(model, (min, max))
            daily[f"temperature_2m_min_{model}"] = [min(day) for day in days] if low is min else [low] * count
            daily[f"temperature_2m_max_{model}"] = [max(day) for day in days] if high is max else [high] * count
        return daily

    def reads_of_all(self) -> int:
        return sum(request.url.params.get("models") == MODELS for request in self.open_meteo.requests)


@pytest.fixture()
def switched_on(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_TEMPERATURE_MEAN", "1")
    monkeypatch.setenv("VIGIE_TEMPERATURE_MEAN_LATER", "1")
    return sim_clock


async def with_two_days(world: World, folder: Path, monkeypatch: pytest.MonkeyPatch, **asked: Any) -> dict[str, Any]:
    """What the same world gives with the mean of the two days alone (ADR 0129)."""
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_TEMPERATURE_MEAN_LATER", "0")
        return shown(await point_of(world, folder, **asked))


def test_what_is_asked() -> None:
    assert not later_enabled({}) and later_enabled({"VIGIE_TEMPERATURE_MEAN_LATER": "1"})
    assert models_asked(False) == (*WORLD, AIFS) and models_asked(True) == (*WORLD, AIFS, SERVED) and set(LATER) == {"ecmwf_ifs", AIFS}
    assert temperature_mean_params(*LYON)["forecast_days"] == "5" and temperature_mean_params(*LYON, later=True)["forecast_days"] == "7"


def test_a_frost_is_kept() -> None:
    for served in (0.0, -0.1, -12.0):
        assert frost_kept(served, 4.0) == served and frost_kept(served, served - 3) == served - 3
    assert frost_kept(1.0, 4.0) == 4.0 and frost_kept(8.0, 4.0) == 4.0 and frost_kept(0.5, 4.5) == 2.5


async def test_it_needs_the_two_days_before(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_TEMPERATURE_MEAN_LATER", "1")
    world = World()
    point = await point_of(world, tmp_path)
    assert world.reads() == world.reads_of_all() == 0 and curve(point, 4)[12] == 11.0


async def test_the_two_days_more_are_the_mean_of_the_two_models(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(ecmwf_ifs=flat(18.0), aifs=lambda _day, hour: 14.0 if hour < 15 else 20.0)
    before = await with_two_days(world, tmp_path, monkeypatch)
    point = await point_of(world, tmp_path)
    # (10 + 18 + 14 + 14) / 4 = 14 on the third day; then 16, or 19 from 15:00 on; the last hour of the third day is 5 below.
    assert curve(point, 3) == [14.0] * 24
    assert curve(point, 4) == pytest.approx([16 - 5 * k / 6 for k in range(5, 0, -1)] + [16.0] * 10 + [19.0] * 9, abs=0.051)
    assert curve(point, 5) == [16.0] * 15 + [19.0] * 9
    assert curve(point, 6) == pytest.approx([11 + 8 * k / 6 for k in range(5, 0, -1)] + [11.0] * 19, abs=0.051)
    midnight = rain.MIDNIGHT - 3600
    assert point.temp_hourly.seams_utc == [midnight + n * 86400 for n in (2, 4, 6)]
    after = shown(point)
    assert [(day.tmin, day.tmax) for day in point.daily[4:6]] == [(min(curve(point, 4)), 19.0), (16.0, 19.0)]
    assert after["daily"][:4] == before["daily"][:4] and after["daily"][7:] == before["daily"][7:]
    warmth = dict.fromkeys(("tmin", "tmax", "night_low", "day_high"), 0)
    for n in (4, 5, 6):
        assert {**after["daily"][n], **warmth} == {**before["daily"][n], **warmth}
    assert CREDIT in point.weather_attribution and not any(CREDIT in str(part) for part in (before["weather_attribution"],))
    assert world.reads_of_all() == 1


async def test_a_frost_that_was_served_stays(switched_on: SimClock, tmp_path: Path) -> None:
    """Cold nights that ``best_match`` alone sees, at the seams too."""
    best = lambda _day, hour: -3.0 if hour < 8 or hour > 20 else 9.0  # noqa: E731
    point = await point_of(World(best=best), tmp_path)
    for day in (4, 5, 6):
        hours = curve(point, day)
        assert all(told <= -3.0 for h, told in enumerate(hours) if h < 8 or h > 20)
    assert [point.daily[day].tmin for day in (4, 5)] == [-3.0, -3.0]
    assert curve(point, 5)[12] == 15.0


async def test_a_frost_or_a_heat_of_the_day_alone_stays(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The source can say a lowest of the day under every one of its hours, and a highest above them."""
    plain = World._open_meteo

    def colder(self: World, request: httpx.Request) -> httpx.Response:
        payload = plain(self, request).json()
        if "daily" in payload:
            payload["daily"]["temperature_2m_min"] = [-0.4] * len(payload["daily"]["time"])
            payload["daily"]["temperature_2m_max"] = [25.4] * len(payload["daily"]["time"])
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(World, "_open_meteo", colder)
    world = World()
    for compact in (False, True):
        point = await point_of(world, tmp_path, compact=compact)
        assert [day.tmin for day in point.daily[4:7]] == [-0.4] * len(point.daily[4:7])
        assert [day.tmax for day in point.daily[4:7]] == [25.4] * len(point.daily[4:7])


async def test_a_frost_the_mean_sees_is_told(switched_on: SimClock, tmp_path: Path) -> None:
    point = await point_of(World(ecmwf_ifs=flat(-2.0), aifs=flat(-4.0)), tmp_path)
    assert curve(point, 5) == [-3.0] * 24 and point.daily[5].tmin == -3.0


async def test_the_heights(switched_on: SimClock, tmp_path: Path) -> None:
    """The cell is 400 m above the place: 2.6 °C more there."""
    world = World()
    world.height = 600.0
    assert curve(await point_of(world, tmp_path), 5)[12] == pytest.approx(17.6)


@pytest.mark.parametrize("height", [600.0, 200.0, 187.0, 0.0])
async def test_a_frost_and_a_warm_afternoon_stay_at_any_height(switched_on: SimClock, tmp_path: Path, height: float) -> None:
    """The place is at 200 m; ``best_match`` is served as it is, at the height of the cell."""
    world = World(best=lambda _day, hour: -0.2 if hour < 8 else 26.0 if hour == 15 else 9.0)
    world.height = height
    for day in (4, 5):
        hours = curve(await point_of(world, tmp_path), day)
        assert all(c <= -0.2 for c in hours[:8])
        assert hours[15] >= 26.0


def a_hole(model: str, day: int, hour: int) -> Callable[[World], None]:
    return lambda world: world.no_hour.add((model, day, hour))


@pytest.mark.parametrize("fail", [a_hole(AIFS, 4, 3), a_hole(AIFS, 5, 23), a_hole(SERVED, 5, 23)])
async def test_without_one_of_them_the_two_days_stay(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: Callable[[World], None]
) -> None:
    world = World()
    fail(world)
    assert shown(await point_of(world, tmp_path)) == await with_two_days(world, tmp_path, monkeypatch)
    assert world.reads_of_all() >= 1


@pytest.mark.parametrize(("local", "offset"), [("2026-10-16T00:40", 7200), ("2026-12-26T00:40", 3600), ("2026-12-26T23:30", 3600)])
@pytest.mark.parametrize("compact", [False, True])
async def test_the_days_are_local_ones_and_the_same_in_a_compact_answer(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, local: str, offset: int, compact: bool
) -> None:
    set_time(switched_on, monkeypatch, local, offset)
    point = await point_of(World(aifs=flat(18.0), best=lambda _day, hour: 0.5 if hour == 6 else 11.0), tmp_path, compact=compact)
    told = 1 if compact else 2  # a compact answer has five days
    assert [day.date for day in point.daily[4 : 4 + told]] == [date(4), date(5)][:told]
    # 16 and 13 at the seam; 0.5 at six in the morning in what is served: half of the guard.
    assert [(day.tmin, day.tmax) for day in point.daily[4 : 4 + told]] == [(8.2, 16.0)] * told


async def test_an_answer_read_before_midnight_still_does_after_it(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    service = world.service(tmp_path)
    for local in ("2026-12-26T23:40", "2026-12-27T00:20"):
        set_time(switched_on, monkeypatch, local, 3600)
        point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        assert curve(point, 5) == [15.0] * 24
    assert world.reads_of_all() == 1


@pytest.mark.parametrize(("today", "noon_4", "noon_5"), [("2027-04-25", 15.0, 15.0), ("2027-04-26", 11.0, 11.0)])
async def test_the_season_ends_with_the_fifth_day(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, today: str, noon_4: float, noon_5: float
) -> None:
    set_time(switched_on, monkeypatch, f"{today}T10:10")
    point = await point_of(World(), tmp_path)
    assert (curve(point, 3)[12], curve(point, 4)[12], curve(point, 5)[12]) == (13.0, noon_4, noon_5)


async def test_the_hours_the_steps_and_the_days_say_the_same(switched_on: SimClock, tmp_path: Path) -> None:
    """A curve that looks like the seam between two runs of ECMWF at 18:00 UTC is not smoothed twice."""

    def step(day: int, hour: int) -> Optional[float]:
        return 4.0 + hour / 4 + (6.0 if hour > 19 else 0.0)

    point = await point_of(World(ecmwf_ifs=step, aifs=step), tmp_path)
    told = {point.temp_hourly.start_utc + 3600 * i: c for i, c in enumerate(point.temp_hourly.temp_c)}
    steps = [h for h in point.medium_hourly if h.time_utc < rain.MIDNIGHT + 6 * 86400]
    assert steps and all(hour.temp_c == told[hour.time_utc] for hour in steps)
    for n in (4, 5):
        assert (point.daily[n].tmin, point.daily[n].tmax) == (min(curve(point, n)), max(curve(point, n)))
