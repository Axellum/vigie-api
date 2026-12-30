"""What is told when one of the models of a mean is missing (ADR 0147): the rest, a stand-in, or what was served."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import pytest

from app.collectors import rain_mean
from app.models.schemas import DeviceType
from app.services.gust_mean import CURVES, stretch
from app.services.temperature_mean_served import AIFS, FIRST_DAY, GFS, ICON, IFS, SERVED, WORLD, frost_kept, models_told
from app.services.wind_direction_mean import WORLD as WINDS
from tests import test_gust_mean as gusts
from tests import test_rain_mean_served as rain
from tests import test_temperature_mean_later as later
from tests import test_temperature_mean_served as two_days
from tests import test_wind_direction_mean as winds
from tests.helpers import SimClock
from tests.test_temperature_mean_served import LYON, curve, flat, point_of


def test_the_models_of_the_two_days() -> None:
    told = {
        frozenset(known): set(models)
        for n in range(5)
        for known in combinations((*WORLD, AIFS), n)
        if (models := models_told(known))
    }
    assert told == {
        frozenset({IFS, GFS, ICON, AIFS}): {IFS, GFS, ICON},
        frozenset({IFS, GFS, ICON}): {IFS, GFS, ICON},
        frozenset({IFS, ICON, AIFS}): {IFS, ICON},
        frozenset({IFS, ICON}): {IFS, ICON},
        frozenset({IFS, GFS, AIFS}): {IFS, GFS, AIFS},
        frozenset({GFS, ICON, AIFS}): {GFS, ICON, AIFS},
        frozenset({GFS, ICON}): {GFS, ICON},
        frozenset({IFS, AIFS}): {IFS, AIFS},
        frozenset({GFS, AIFS}): {GFS, AIFS},
        frozenset({ICON, AIFS}): {ICON, AIFS},
    }


@pytest.fixture()
def temperature(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_TEMPERATURE_MEAN", "1")
    monkeypatch.setenv("VIGIE_TEMPERATURE_MEAN_LATER", "1")
    return sim_clock


#: Météo-France's 10, IFS 18, GFS 14, ICON-EU 16, AIFS 20: every mean is another number.
FIVE = {IFS: flat(18.0), GFS: flat(14.0), ICON: flat(16.0), "aifs": flat(20.0)}


@pytest.mark.parametrize(("missing", "third", "fifth"), [((), 14.5, 19.0), ((GFS,), 14.7, 19.0), ((ICON,), 15.5, 19.0), ((IFS,), 15.0, 17.0)])
@pytest.mark.parametrize("hour", [0, 13, 23])
async def test_one_model_short_the_temperature_goes_on(
    temperature: SimClock, tmp_path: Path, missing: tuple[str, ...], third: float, fifth: float, hour: int
) -> None:
    """One hour of the two days is enough for a model to be left out of both."""
    world = later.World(**FIVE)
    world.no_hour |= {(model, 3, hour) for model in missing} | {(model, 5, hour) for model in missing}
    point = await point_of(world, tmp_path)
    assert curve(point, 3)[12] == third and curve(point, 5)[12] == fifth
    assert two_days.CREDIT in point.weather_attribution
    assert world.reads_of_all() == 1


async def test_without_ifs_a_french_frost_stays(temperature: SimClock, tmp_path: Path) -> None:
    cold = lambda _day, hour: -2.0 if hour < 8 else 10.0  # noqa: E731
    world = later.World(french=cold, **FIVE)
    assert curve(await point_of(world, tmp_path), 3)[4] > 0
    world.no_hour.add((IFS, 3, 13))
    told = curve(await point_of(world, tmp_path), 3)
    assert told[:8] == [-2.0] * 8 and told[12] == 15.0
    assert frost_kept(-2.0, 5.0) == -2.0
    # Only then: with IFS the mean of the trial has no such guard.
    world = later.World(french=cold, **FIVE)
    world.no_hour.add((ICON, 3, 13))
    assert curve(await point_of(world, tmp_path), 3)[4] == 12.5  # (-2 + 18 + 14 + 20) / 4


async def test_two_models_short(temperature: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ICON-EU and AIFS missing: what is left did not do better, and what was served stays."""
    world = later.World(**FIVE)
    world.no_hour |= {(ICON, FIRST_DAY, 5), (AIFS, FIRST_DAY, 5)}
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_TEMPERATURE_MEAN", "0")
        before = two_days.shown(await point_of(world, tmp_path))
    assert two_days.shown(await point_of(world, tmp_path)) == before


async def test_every_source_but_the_french_models_at_once(temperature: SimClock, tmp_path: Path) -> None:
    world = later.World(**FIVE)
    world.no_hour |= {(model, 2, 3) for model in (IFS, GFS, ICON, AIFS, SERVED)}
    point = await point_of(world, tmp_path)
    assert curve(point, 2)[12] == 10.0 and None not in point.temp_hourly.temp_c[:100]


@pytest.mark.parametrize("model", WINDS)
async def test_one_model_short_the_direction_goes_on(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model: str
) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_WIND_DIRECTION_MEAN", "1")
    world = winds.World(french=winds.flat(20.0, 180.0), **{name: winds.flat(20.0, 240.0) for name in WINDS})
    world.no_hour.add((model, 3, 13))
    told = winds.directions(await winds.point_of(world, tmp_path))
    assert {told[h] for h in range(36, 60) if h in told} == {210}  # halfway between the two that are left


@pytest.mark.parametrize("model", WINDS)
async def test_one_model_short_the_gusts_go_on_and_a_strong_one_stays(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model: str
) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_GUST_MEAN", "1")
    for french, told in ((10.0, stretch(CURVES[0], 30.0)), (30.0, 60.0)):  # gusts of 20 and 40; then of 60 and 40
        world = gusts.World(french=winds.flat(french, 180.0), **{name: winds.flat(20.0, 180.0) for name in WINDS})
        world.no_gust.add((model, 2, 13))
        point = await winds.point_of(world, tmp_path)
        assert gusts.gusts_of(point)[36] == pytest.approx(told, abs=0.06)


@pytest.mark.parametrize("missing", ["none", *rain_mean.WORLD])
async def test_one_model_short_the_rain_goes_on(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    """0.3 mm of Météo-France's models alone, at 15:00, on every day: the mean of three or four says that it does not rain."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_RAIN_MEAN", "1")
    world = rain.World(served=rain.at(*((day, 15, 0.3) for day in (1, 2, 3))))
    world.holes = {(missing, day) for day in (1, 2, 3)}
    point = await world.service(tmp_path).build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
    kept = [day.rain_mm for day in point.daily[1:4]]
    assert kept == [0.3 if missing == ICON else 0.0, 0.0, 0.0]


def test_the_rain_needs_all_but_one() -> None:
    for n in (1, 2, 3):
        assert rain_mean.enough(n, [True] * 3) and not rain_mean.enough(n, [False, False, True])
    assert not rain_mean.enough(1, [True, True, False]) and rain_mean.enough(2, [True, True, False])
    assert rain_mean.enough(1, [False, True, True]) and not rain_mean.enough(4, [True, False]) and rain_mean.enough(5, [True, True])
