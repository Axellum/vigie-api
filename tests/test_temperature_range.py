"""How far the temperature of the next three days in France may be from what is told (ADR 0135), off by default.

Zero network calls: the ``World`` of ``test_temperature_mean_served.py``, where each model has a temperature.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
import pytest

from app.attribution import CREDITS
from app.models.schemas import DeviceType
from app.services.daily_minimum import FRENCH
from app.services.temperature_range import DAYS, LINES, WORLD, bounds, days_of, enabled
from tests import test_rain_mean_served as rain
from tests.helpers import SimClock
from tests.test_rain_mean_served import LYON, TURIN, date, point_of
from tests.test_temperature_mean_served import World, a_hole, curve, flat, set_time

CREDIT = CREDITS["temperature_range"].text


@pytest.fixture()
def switched_on(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_TEMPERATURE_RANGE", "1")
    return sim_clock


def of_day(point: Any, day: int) -> list[tuple[float, float]]:
    told = point.temperature_range
    return list(zip(told.low_c, told.high_c, strict=True))[24 * (day - 1) : 24 * day]


@pytest.mark.parametrize("line", LINES, ids=str)
def test_the_bounds_never_cross_and_hold_what_is_served(line: tuple[str, int, bool]) -> None:
    before = 0.0
    for apart in np.arange(0.0, 12.0, 0.25):  # the three models from the same to 12 °C apart
        told = np.array([[10.0 - apart], [10.0], [10.0 + apart]])
        low, high = bounds(*line, told, np.array([10.0]))
        assert low[0] < 10.0 < high[0]
        assert high[0] - low[0] >= before - 0.11  # the farther apart, the wider, but for the rounding
        before = high[0] - low[0]
        assert bounds(*line, told, np.array([-20.0]))[0][0] == -20.0 and bounds(*line, told, np.array([40.0]))[1][0] == 40.0


def test_every_day_has_its_lines() -> None:
    assert set(LINES) == {(what, day, high) for what in ("hour", "lowest", "highest") for day in DAYS for high in (False, True)}


async def test_off_by_default_nothing_is_asked_and_the_key_is_not_there(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert not enabled({}) and not enabled({"VIGIE_TEMPERATURE_RANGE": "0"}) and enabled({"VIGIE_TEMPERATURE_RANGE": "1"})
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    world = World()
    point = await point_of(world, tmp_path)
    assert world.reads() == 0 and "temperature_range" not in point.model_dump_json() and CREDIT not in point.weather_attribution


@pytest.mark.parametrize("mean", ["0", "1"])
async def test_it_only_adds_itself(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mean: str) -> None:
    monkeypatch.setenv("VIGIE_TEMPERATURE_MEAN", mean)
    world = World(ecmwf_ifs=lambda day, hour: 9.0 + day + hour / 5)
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_TEMPERATURE_RANGE", "0")
        before = (await point_of(world, tmp_path)).model_dump()
    reads = world.reads()
    after = (await point_of(world, tmp_path)).model_dump()
    assert world.reads() == reads + 1  # another service, and a single request for the two
    assert after.pop("temperature_range") is not None
    assert CREDIT in after.pop("weather_attribution") and CREDIT not in before.pop("weather_attribution")
    after.pop("server_utc"), before.pop("server_utc")
    assert after == before


async def test_the_three_days_around_the_mean_of_the_three_models(switched_on: SimClock, tmp_path: Path) -> None:
    """10 (Météo-France's), 13 and 16: 13 on average, 2.449 apart. The American model is not in it."""
    point = await point_of(World(ecmwf_ifs=flat(13.0), dwd_icon_eu=flat(16.0), ncep_gfs013=flat(-30.0)), tmp_path)
    told = point.temperature_range
    assert (told.share_pct, told.start_utc, len(told.low_c), len(told.high_c)) == (80, rain.MIDNIGHT + 86400, 72, 72)
    assert [day.date for day in told.days] == [date(1), date(2), date(3)]
    assert of_day(point, 1) == [(9.0, 15.7)] * 24  # 13 - 1.1385 × 2.449 - 1.167, 13 + 0.4955 × 2.449 + 1.4708
    assert of_day(point, 2) == [(9.2, 15.7)] * 24 and of_day(point, 3) == [(9.3, 15.8)] * 24
    tomorrow, served = told.days[0], point.daily[1]
    assert (tomorrow.tmin_low, tomorrow.tmin_high) == (min(8.8, served.tmin), 15.2)  # 13 - 0.7894 × 2.449 - 2.2366, 13 + 0.4817 × 2.449 + 1.0553
    assert (tomorrow.tmax_low, tomorrow.tmax_high) == (10.6, max(15.8, served.tmax))


async def test_it_holds_what_is_served_everywhere(switched_on: SimClock, tmp_path: Path) -> None:
    """``best_match``, served from 48 hours ahead on, is far from the three models."""
    point = await point_of(World(best=flat(25.0)), tmp_path)
    for n in DAYS:
        assert all(low <= c <= high for c, (low, high) in zip(curve(point, n), of_day(point, n), strict=True))
        told, day = point.temperature_range.days[n - 1], point.daily[n]
        assert told.tmin_low <= day.tmin <= told.tmin_high and told.tmax_low <= day.tmax <= told.tmax_high
    assert of_day(point, 3)[12][1] == 25.0


async def test_models_that_agree_make_it_narrower(switched_on: SimClock, tmp_path: Path) -> None:
    async def width(**others: Any) -> float:
        low, high = of_day(await point_of(World(best=flat(10.0), **others), tmp_path), 1)[12]
        return high - low

    same, apart = await width(ecmwf_ifs=flat(10.0), dwd_icon_eu=flat(10.0)), await width(ecmwf_ifs=flat(7.0), dwd_icon_eu=flat(13.0))
    assert 2.5 < same < 3.5 < apart


async def test_the_models_are_brought_to_the_height_of_the_place(switched_on: SimClock, tmp_path: Path) -> None:
    world = World(ecmwf_ifs=flat(10.0), dwd_icon_eu=flat(10.0))
    as_high = of_day(await point_of(world, tmp_path), 1)[0]
    world = World(ecmwf_ifs=flat(7.4), dwd_icon_eu=flat(7.4))
    world.height = 600.0  # 400 m above the place: 2.6 °C more there
    assert of_day(await point_of(world, tmp_path), 1)[0] == as_high


async def test_the_mountains_have_lines_of_their_own(switched_on: SimClock, tmp_path: Path) -> None:
    said = []
    for height in (799.0, 800.0):
        world = World()
        world.height = world.gateway_height = height
        said.append(of_day(await point_of(world, tmp_path), 1)[0])
    assert said[0] != said[1]


@pytest.mark.parametrize(
    ("fail", "days"),
    [
        (lambda world: setattr(world, "refuse_temperature", True), 0),
        (lambda world: setattr(world, "height", None), 0),
        (lambda world: setattr(world, "gateway_height", None), 0),
        *((a_hole(model, 1, 13), 0) for model in WORLD),
        *((a_hole(model, 3, 23), 2) for model in (*WORLD, FRENCH)),
        (a_hole("ncep_gfs013", 2, 13), 3),
    ],
    ids=["the instance", "the height of the cell", "that of the place", *(f"{m}, day 1" for m in WORLD), *(f"{m}, day 3" for m in (*WORLD, FRENCH)), "the American"],
)
async def test_a_day_in_full_or_not_at_all(switched_on: SimClock, tmp_path: Path, fail: Callable[[World], None], days: int) -> None:
    world = World()
    fail(world)
    point = await point_of(world, tmp_path)
    assert world.reads() >= 1 and point.temp_hourly is not None
    if not days:
        assert "temperature_range" not in point.model_dump() and CREDIT not in point.weather_attribution
    else:
        assert len(point.temperature_range.days) == days and len(point.temperature_range.low_c) == len(point.temperature_range.high_c) == 24 * days


@pytest.mark.parametrize(
    ("local", "offset"),
    [("2026-10-16T00:40", 7200), ("2026-10-16T23:30", 7200), ("2026-12-26T00:40", 3600), ("2026-12-26T23:30", 3600)],
)
async def test_the_days_are_local_ones_at_any_hour(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, local: str, offset: int) -> None:
    set_time(switched_on, monkeypatch, local, offset)
    told = (await point_of(World(), tmp_path)).temperature_range
    assert [day.date for day in told.days] == [date(1), date(2), date(3)] and told.start_utc == rain.MIDNIGHT + 86400


async def test_an_answer_read_before_midnight_still_does_after_it(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    service = world.service(tmp_path)
    for local in ("2026-12-26T23:40", "2026-12-27T00:20"):
        set_time(switched_on, monkeypatch, local, 3600)
        point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        assert [day.date for day in point.temperature_range.days] == [date(1), date(2), date(3)]
    assert world.reads() == 1


@pytest.mark.parametrize(
    ("today", "count", "first"),
    [("2026-09-28", 0, None), ("2026-09-30", 3, "2026-10-01"), ("2027-03-28", 3, "2027-03-29"), ("2027-03-29", 2, "2027-03-30"), ("2027-03-31", 0, None)],
)
def test_the_season(today: str, count: int, first: Optional[str]) -> None:
    noon = datetime.fromisoformat(f"{today}T12:00").replace(tzinfo=timezone.utc).timestamp()
    days = list(days_of(noon, 7200))
    assert len(days) == count and (days[0] if days else None) == first


async def test_nothing_is_asked_where_it_is_not_told(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Out of France, in a compact answer, for several places at once, at an altitude, out of the season."""
    world = World()
    service = world.service(tmp_path)
    said = [
        await point_of(world, tmp_path, TURIN),
        await point_of(world, tmp_path, compact=True),
        await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False, elevation_m=900),
        await service.build_points_response([LYON, TURIN]),
    ]
    assert await service.warm_point(*LYON)
    monkeypatch.setattr("app.services.temperature_range.MONTHS", frozenset({7}))
    said.append(await point_of(world, tmp_path))
    assert world.reads() == 0 and all("temperature_range" not in point.model_dump_json() for point in said)


async def test_without_an_instance_of_our_own_it_stays_off(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The public API is never asked."""
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL", raising=False)
    monkeypatch.setenv("VIGIE_TEMPERATURE_RANGE", "1")
    world = World()
    await point_of(world, tmp_path)
    assert world.reads() == 0
