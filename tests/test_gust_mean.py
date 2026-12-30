"""The gusts of the next two days in France told by three models (ADR 0145), off by default.

Zero network calls: the gateway and Open-Meteo are simulated with ``httpx.MockTransport`` (``World`` of ``test_wind_direction_mean.py``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

from app.attribution import CREDITS
from app.models.schemas import DeviceType
from app.services.gust_mean import CURVES, STRONG_KMH, enabled, guarded, stretch
from app.services.wind_direction_mean import WORLD, wind_direction_params
from tests import test_rain_mean_served as rain
from tests import test_wind_direction_mean as direction
from tests.helpers import SimClock
from tests.test_rain_mean_served import LYON, TURIN, date, point_of
from tests.test_temperature_mean_served import set_time
from tests.test_wind_direction_mean import FRENCH, Wind, flat, said

CREDIT = CREDITS["gusts_of_several_models"].text


WEAK, OTHER = flat(15.0, 180.0), flat(18.0, 90.0)


class World(direction.World):
    """The gusts are twice the speed, for the models of the mean as well."""

    def __init__(self, french: Wind = WEAK, best: Wind = OTHER, **others: Wind) -> None:
        calm = {model: flat(6.0, 180.0) for model in WORLD}
        super().__init__(french, best, **(calm | others))
        self.no_gust: set[tuple[str, int, int]] = set()

    def _with(self, answer: httpx.Response, model: str, of: Wind) -> httpx.Response:
        payload = super()._with(answer, model, of).json()
        for text in payload.get("hourly", {}).get("time", []):
            if any(m == model and text == f"{date(day)}T{hour:02d}:00" for m, day, hour in self.no_gust):
                payload["hourly"]["wind_gusts_10m"][payload["hourly"]["time"].index(text)] = None
        return httpx.Response(answer.status_code, json=payload)

    def winds(self, days: int = 5) -> dict[str, Any]:
        answer = super().winds(days)
        for model in WORLD:
            answer["hourly"][f"wind_gusts_10m_{model}"] = [
                None if (model, i // 24, i % 24) in self.no_gust else 2 * speed
                for i, speed in enumerate(answer["hourly"][f"wind_speed_10m_{model}"])
            ]
        return answer


@pytest.fixture()
def switched_on(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_GUST_MEAN", "1")
    return sim_clock


async def as_before(world: World, folder: Path, monkeypatch: pytest.MonkeyPatch, **asked: Any) -> dict[str, Any]:
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_GUST_MEAN", "0")
        return said(await point_of(world, folder, **asked))


def gusts_of(point: Any) -> dict[int, Optional[float]]:
    """By the hour (hours after the midnight of today), in the hours and in the steps of three hours."""
    return {(p.time_utc - rain.MIDNIGHT) // 3600: p.wind_gust_kmh for p in [*point.hourly, *point.medium_hourly]}


def test_the_curves_are_those_of_the_trial() -> None:
    assert len(CURVES) == 2
    for mean, served in CURVES:
        assert len(mean) == len(served) == 190
        assert all(a <= b for of in (mean, served) for a, b in zip(of, of[1:], strict=False))
    # A mean of 70 km/h is as rare as a gust of 71 in the forecast served.
    assert [round(stretch(curve, 70.0)) for curve in CURVES] == [71, 71]


def test_the_stretch_between_and_beyond_its_points() -> None:
    curve = ([10.0, 20.0, 20.0, 40.0], [8.0, 20.0, 22.0, 50.0])
    assert [stretch(curve, kmh) for kmh in (0.0, 10.0, 15.0, 20.0, 30.0, 40.0, 60.0)] == [8.0, 8.0, 14.0, 22.0, 36.0, 50.0, 70.0]


def test_a_strong_gust_is_never_lowered() -> None:
    low, high = STRONG_KMH
    for own in (high, high + 0.1, 90.0, 180.0):
        assert guarded(own, 0.0) == own and guarded(own, own + 7) == own + 7
    assert guarded(low, 3.0) == 3.0 and guarded(0.0, 12.0) == 12.0
    assert guarded((low + high) / 2, 5.0) == pytest.approx(((low + high) / 2 + 5.0) / 2)
    # No step: a gust a little stronger is never told weaker.
    told = [guarded(own / 10, own / 10 - 8) for own in range(80, 600)]
    assert all(later >= sooner for sooner, later in zip(told, told[1:], strict=False))


async def test_off_by_default_nothing_is_asked_nor_changed(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert not enabled({}) and not enabled({"VIGIE_GUST_MEAN": "0"}) and enabled({"VIGIE_GUST_MEAN": "1"})
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    world = World()
    off = await point_of(world, tmp_path)
    assert world.reads() == 0 and CREDIT not in off.weather_attribution
    monkeypatch.setattr("app.services.aggregator.with_mean_gusts", None)
    assert said(await point_of(World(), tmp_path)) == said(off)


@pytest.mark.parametrize(("setting", "moved"), [("VIGIE_GUST_MEAN", {"gusts"}), ("VIGIE_WIND_DIRECTION_MEAN", {"direction"})])
async def test_each_has_its_own_setting(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setting: str, moved: set[str]) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv(setting, "1")
    point = await point_of(World(**{model: flat(6.0, 240.0) for model in WORLD}), tmp_path)
    hour = next(p for p in point.hourly if p.time_utc == rain.MIDNIGHT + 36 * 3600)
    assert {name for name, changed in (("gusts", hour.wind_gust_kmh != 30.0), ("direction", hour.wind_deg != 180)) if changed} == moved


async def test_both_together_make_one_read(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_WIND_DIRECTION_MEAN", "1")
    world = World(**{model: flat(6.0, 240.0) for model in WORLD})
    point = await point_of(world, tmp_path)
    hour = next(p for p in point.hourly if p.time_utc == rain.MIDNIGHT + 36 * 3600)
    assert world.reads() == 1 and hour.wind_gust_kmh != 30.0 and hour.wind_deg != 180
    assert "wind_gusts_10m" in wind_direction_params(*LYON)["hourly"]


async def test_the_two_days_told_and_nothing_else_moves(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Weak winds: a gust of 30 for one model, 12 for the two others."""
    world = World()
    before = await as_before(world, tmp_path, monkeypatch)
    point = await point_of(world, tmp_path)
    full = [stretch(curve, 18.0) for curve in CURVES]  # (30 + 12 + 12) / 3
    for h, gust in gusts_of(point).items():
        if 24 <= h < 72:
            share = min(1, (h - 23) / 6, (72 - h) / 6)
            assert gust == pytest.approx(30 + (full[h // 24 - 1] - 30) * share, abs=0.06)
    assert CREDIT in point.weather_attribution
    after = said(point)
    for key in ("hourly", "medium_hourly"):
        for old, new in zip(before[key], after[key], strict=True):
            told = 24 <= (new["time_utc"] - rain.MIDNIGHT) // 3600 < 72
            assert new == ({**old, "wind_gust_kmh": new["wind_gust_kmh"]} if told else old)
    for n, (old, new) in enumerate(zip(before["daily"], after["daily"], strict=True)):
        assert new == ({**old, "gust_max": new["gust_max"]} if n in (1, 2) else old)
    moved = {"hourly", "medium_hourly", "daily", "weather_attribution"}
    assert {k: v for k, v in after.items() if k not in moved} == {k: v for k, v in before.items() if k not in moved}


@pytest.mark.parametrize("local", ["2026-12-26T00:10", "2026-12-26T08:10", "2026-12-26T17:10", "2026-12-26T23:40"])
@pytest.mark.parametrize("compact", [False, True])
async def test_a_strong_gust_that_was_served_is_never_lowered_at_any_hour(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, local: str, compact: bool
) -> None:
    """``best_match`` alone sees a storm: it is what is served after 72 hours, and in the third day until the evening."""
    set_time(switched_on, monkeypatch, local, 3600)
    calm = {model: flat(1.0, 180.0) for model in WORLD}
    for french in (flat(14.0, 180.0), flat(30.0, 180.0)):
        world = World(french=french, best=flat(45.0, 180.0), **calm)
        before = await as_before(world, tmp_path, monkeypatch, compact=compact)
        after = said(await point_of(world, tmp_path, compact=compact))
        pairs = [(old["gust_max"], new["gust_max"]) for old, new in zip(before["daily"], after["daily"], strict=True)]
        if not compact:
            pairs += [
                (old["wind_gust_kmh"], new["wind_gust_kmh"])
                for key in ("hourly", "medium_hourly")
                for old, new in zip(before[key], after[key], strict=True)
            ]
        assert all(new >= old for old, new in pairs if old is not None and old >= 40.0)
        assert after["daily"][3] == before["daily"][3]


async def test_the_gust_of_an_hour_is_the_one_at_its_end(switched_on: SimClock, tmp_path: Path) -> None:
    """Open-Meteo gives the strongest gust of the hour before a time, for the French models as for the two others."""
    peak = lambda day, hour: (60.0 if (day, hour) == (2, 14) else 10.0, 180.0)  # noqa: E731
    gusts = gusts_of(await point_of(World(french=peak, **{model: peak for model in WORLD}), tmp_path))
    assert max(range(48, 72), key=lambda h: gusts[h] or 0.0) == 48 + 13 and gusts[48 + 13] >= 120.0 and gusts[48 + 13] > gusts[48 + 14]


async def test_an_answer_read_before_midnight_still_does_after_it(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    service = world.service(tmp_path)
    days = []
    for local in ("2026-12-26T23:40", "2026-12-27T00:20"):
        set_time(switched_on, monkeypatch, local, 3600)
        point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        days.append([day.gust_max for day in point.daily[1:3]])
        assert CREDIT in point.weather_attribution
    assert world.reads() == 1 and days[0] == days[1]


async def test_in_summer_the_last_hour_after_midnight_stays_that_of_best_match(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Read at 23:40 and answered at 00:20: 23:00 of the second day is no longer in the hours, and is a step of three hours of ``best_match``."""

    async def steps() -> dict[int, Optional[float]]:
        world = World(french=flat(14.0, 180.0), best=flat(45.0, 180.0), **{model: flat(1.0, 180.0) for model in WORLD})
        service = world.service(tmp_path)
        for local in ("2026-10-16T23:40", "2026-10-17T00:20"):
            set_time(switched_on, monkeypatch, local, 7200)
            point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        return {p.time_utc: p.wind_gust_kmh for p in point.medium_hourly}

    told = await steps()
    monkeypatch.setenv("VIGIE_GUST_MEAN", "0")
    assert told == await steps() and 90.0 in told.values()


async def test_the_day_says_the_highest_of_its_hours(switched_on: SimClock, tmp_path: Path) -> None:
    def rising(top: float) -> Wind:
        return lambda _day, hour: (top if hour == 14 else 10.0, 180.0)

    point = await point_of(World(french=rising(35.0), ecmwf_ifs=rising(50.0), dwd_icon_eu=rising(55.0)), tmp_path)
    gusts = gusts_of(point)
    for day in (1, 2):
        assert point.daily[day].gust_max == max(gusts[24 * day + h] for h in range(24)) > 90


async def test_what_the_french_models_say_is_strong_is_not_lowered(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The two others see nothing at all, at every hour, passages included."""
    world = World(french=lambda day, hour: (30.0 + hour, 180.0), **{model: flat(1.0, 180.0) for model in WORLD})
    before = await as_before(world, tmp_path, monkeypatch)
    after = said(await point_of(world, tmp_path))
    assert after["hourly"] == before["hourly"]
    assert [day["gust_max"] for day in after["daily"][1:3]] == [106.0] * 2


async def test_a_gust_is_never_below_the_wind_of_its_hour(switched_on: SimClock, tmp_path: Path) -> None:
    class Flat(World):
        """Gusts of the models of the mean far below their speed."""

        def winds(self, days: int = 5) -> dict[str, Any]:
            answer = super().winds(days)
            for model in WORLD:
                answer["hourly"][f"wind_gusts_10m_{model}"] = [0.0] * len(answer["hourly"]["time"])
            return answer

    point = await point_of(Flat(french=flat(14.0, 180.0), ecmwf_ifs=flat(5.0, 180.0), dwd_icon_eu=flat(5.0, 180.0)), tmp_path)
    hours = [p for p in point.hourly if rain.MIDNIGHT + 30 * 3600 <= p.time_utc < rain.MIDNIGHT + 66 * 3600]
    assert hours and all(p.wind_gust_kmh == p.wind_kmh == 14.0 for p in hours)


def no_gust(model: str, day: int, hour: int) -> Callable[[World], None]:
    return lambda world: world.no_gust.add((model, day, hour))


@pytest.mark.parametrize(
    "fail",
    [
        lambda world: setattr(world, "refuse_wind", True),
                *(no_gust(model, day, 13) for model in WORLD for day in (1, 2)),
        no_gust(FRENCH, 3, 0),
    ],
)
async def test_a_model_that_is_missing_leaves_what_was_served(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: Callable[[World], None]
) -> None:
    world = World()
    fail(world)
    before = await as_before(world, tmp_path, monkeypatch)
    after = said(await point_of(world, tmp_path))
    assert world.reads() >= 1 and after == before


@pytest.mark.parametrize(("local", "offset"), [("2026-10-16T00:40", 7200), ("2026-12-26T00:40", 3600), ("2026-12-26T23:30", 3600)])
async def test_the_days_are_local_ones(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, local: str, offset: int
) -> None:
    set_time(switched_on, monkeypatch, local, offset)
    point = await point_of(World(), tmp_path)
    gusts = gusts_of(point)
    assert [day.date for day in point.daily[1:3]] == [date(1), date(2)]
    assert {gust for h, gust in gusts.items() if 0 <= h < 24} == {30.0} and all(gust != 30.0 for h, gust in gusts.items() if 24 <= h < 72)


async def test_a_compact_answer_has_the_same_days(switched_on: SimClock, tmp_path: Path) -> None:
    full, compact = await point_of(World(), tmp_path), await point_of(World(), tmp_path, compact=True)
    assert [day.gust_max for day in compact.daily[1:3]] == [day.gust_max for day in full.daily[1:3]]


async def test_out_of_france_and_at_an_altitude_that_is_asked_nothing_is_read(switched_on: SimClock, tmp_path: Path) -> None:
    world = World()
    await point_of(world, tmp_path, TURIN)
    await world.service(tmp_path).build_point_response(*LYON, device_type=DeviceType.WEB, compact=False, elevation_m=900)
    assert world.reads() == 0
