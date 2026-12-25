"""The learned rain told of the three additions at once (ADR 0117): its two steps against scikit-learn, what it is fed with, and its switch.

No test touches the network. ``reference-together.npz`` holds what the learning's own library says (``tests/fixtures/rain_model/README.md``).
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np
import pytest

import app.main as main
from app.collectors.meteofrance_obs import MeteoFranceObsCollector
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.services import forecasts_ahead, gfs_ahead
from app.services import rain_forecasts as rf
from app.services import rain_model as rm
from app.services import rain_shadow as rs
from app.services import rain_together as rt
from tests.test_rain_aloft import Source as Sky
from tests.test_rain_aloft import aloft, told  # noqa: F401
from tests.test_rain_forecasts import Models, rainy
from tests.test_rain_shadow import EPOCH, FIXTURES, KEY, Scene, gateway_file, ground, points, reference, scene  # noqa: F401

ALOFT = 34  # the numbers of rain_aloft.py
NEW = {"chances_change", "chances_together", "seconds_together"}


@pytest.fixture(scope="module")
def together() -> dict[str, np.ndarray]:
    with np.load(FIXTURES / "rain_model" / "reference-together.npz", allow_pickle=False) as z:
        return {name: z[name] for name in z.files}


# ------------------------------------------------------------------------------------------------ the calculation


def test_the_two_steps_are_those_of_the_learning(together: dict[str, np.ndarray]) -> None:
    x = together["inputs"]
    assert x.shape == (400, rm.INPUTS + ALOFT + rt.CHANGES)
    first = rt.chances(x[:, : rm.INPUTS], x[:, rm.INPUTS : -rt.CHANGES], x[:, -rt.CHANGES :])
    np.testing.assert_allclose(first, together["expected_first"], atol=1e-6)
    models = together["french"], together["german"]
    assert np.isnan(models[1]).any()  # some of these gauges are outside the German model
    np.testing.assert_allclose(rt.corrected(together["expected_first"], together["age_s"], *models), together["expected"], atol=1e-6)
    np.testing.assert_allclose(rt.corrected(first, together["age_s"], *models), together["expected"], atol=1e-4)  # one after the other, as on the server
    assert together["expected"].max() > 0.8 > 0.05 > together["expected"].min()  # rain and no rain


def test_the_first_step_at_one_real_moment(
    together: dict[str, np.ndarray], reference: dict[str, np.ndarray], aloft: dict[str, np.ndarray]  # noqa: F811
) -> None:
    x = np.concatenate([reference["radar"], reference["expected_inputs"]], axis=1)
    np.testing.assert_allclose(rt.chances(x, aloft["expected_inputs"], together["moment_change"]), together["moment_chances"], atol=1e-6)
    # At the gauge, the change over 5.5 km is the 43rd of the 52 numbers of the gateway: the columns are where the trees look for them.
    np.testing.assert_allclose(together["moment_change"][:, 1], reference["radar"][:, 42], atol=1e-5)


def test_each_question_reads_the_change_on_its_own_way_only() -> None:
    change = rm.INPUTS + ALOFT
    places = {"now": (0, 1), "0-30": (0, 1), "30-60": (1, 2), "60-90": (2, 3)}  # in the order of the gateway: the gauge, then 15, 45 and 75 minutes away
    for target, trees in rm.load_model(rt.MODEL_FILE, rt.FIRST).items():
        read = set(trees.feature[trees.feature >= change].tolist())
        assert read and read <= {change + 3 * place + k for place in places[target.removeprefix("first/")] for k in range(3)}, target
        assert trees.feature.max() < change + rt.CHANGES


# ------------------------------------------------------------------------------------------------ the file of the gateway


def test_the_file_of_the_gateway_is_read_with_or_without_the_change(
    reference: dict[str, np.ndarray], together: dict[str, np.ndarray]  # noqa: F811
) -> None:
    change = together["moment_change"]
    read = rs.parse_radar_inputs(gateway_file(reference, EPOCH, change=change)).change
    assert read is not None and read.dtype == np.float32
    np.testing.assert_array_equal(read, change)
    assert rs.parse_radar_inputs(gateway_file(reference, EPOCH)).change is None  # a gateway of before
    holes = np.where(np.arange(rt.CHANGES) == 3, np.float32(np.nan), change)
    assert holes.dtype == np.float32
    for wrong in (change[:, :11], change[:-1], holes, change.astype(str)):
        found = rs.parse_radar_inputs(gateway_file(reference, EPOCH, change=wrong))
        assert found.change is None and found.inputs.shape == (265, rm.RADAR_INPUTS)  # the other calculations go on


# ------------------------------------------------------------------------------------------------ in shadow


RUN = EPOCH // 3600 * 3600 - 3600


async def play(
    scene: Scene, sky: Optional[np.ndarray], *kept: tuple[str, rf.Forecast], change: Optional[np.ndarray] = None  # noqa: F811
) -> dict[str, np.ndarray]:
    """The file of the image ``EPOCH``, with this air above and these runs in memory."""
    scene.pilot.together = True
    scene.more = {} if change is None else {"change": change}
    if sky is not None:
        scene.pilot.sky = gfs_ahead.GfsAhead(Sky(scene.clock, sky))  # type: ignore[arg-type]
        scene.pilot.sky._kept[gfs_ahead.hour_of(EPOCH)] = sky
    scene.pilot.forecasts = forecasts_ahead.ForecastsAhead(Models(scene.clock), Models(scene.clock))  # type: ignore[arg-type]
    scene.pilot.forecasts._kept.update({(model, forecast.run): forecast for model, forecast in kept})
    assert EPOCH in await scene.play(EPOCH - 1800, EPOCH + 330)
    with np.load(scene.files.path(EPOCH), allow_pickle=False) as z:
        return {name: z[name] for name in z.files}


async def test_the_last_chances_go_beside_the_others(  # noqa: F811
    scene: Scene, reference: dict[str, np.ndarray], aloft: dict[str, np.ndarray], together: dict[str, np.ndarray]  # noqa: F811
) -> None:
    runs = (forecasts_ahead.FRENCH, rainy(RUN, 0.4)), (forecasts_ahead.GERMAN, rainy(RUN, 0.2))
    stored = await play(scene, aloft["sky"], *runs, change=together["moment_change"])
    at = points(reference)
    x = rm.inputs(at, reference["radar"], scene.seen, ground(reference))
    assert x is not None
    first = rt.chances(x, told(reference, aloft["sky"]), together["moment_change"])
    around = rf.Around(at.lat, at.lon)
    expected = rt.corrected(first, EPOCH - RUN, *(rf.forecast_inputs(around, rainy(RUN, mm), EPOCH, len(at.lat)) for mm in (0.4, 0.2)))
    assert stored["chances_change"].shape == (265, 4) and stored["chances_together"].shape == (265, 3)
    assert stored["chances_change"].dtype == stored["chances_together"].dtype == np.uint8
    # The package of the scene rounds its measures: the chances worked out from them move a little (see test_rain_forecasts.py).
    np.testing.assert_allclose(stored["chances_change"] / rs.PROBABILITY_SCALE, first, atol=0.02)
    np.testing.assert_allclose(stored["chances_together"] / rs.PROBABILITY_SCALE, expected, atol=0.03)
    assert (stored["chances_change"] != stored["chances_aloft"]).any() and (stored["chances_together"] != stored["chances_forecasts"]).any()
    assert {"chances", "chances_aloft", "chances_forecasts", "forecast_run", "gfs_run"} <= set(stored)


async def test_the_second_step_is_told_the_age_of_the_forecasts(  # noqa: F811
    scene: Scene, aloft: dict[str, np.ndarray], together: dict[str, np.ndarray], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    ages: list[Any] = []

    def corrected(first: np.ndarray, age_s: Any, *models: np.ndarray) -> np.ndarray:
        ages.append(age_s)
        return first[:, 1:]

    monkeypatch.setattr(rt, "corrected", corrected)
    await play(scene, aloft["sky"], (forecasts_ahead.FRENCH, rainy(RUN, 0.4)), change=together["moment_change"])
    assert EPOCH - RUN in ages  # seconds: a wrong age moves the chances too little to be seen in them


async def test_nothing_is_added_and_nothing_changes_when_it_is_off(  # noqa: F811
    scene: Scene, aloft: dict[str, np.ndarray], together: dict[str, np.ndarray]  # noqa: F811
) -> None:
    run = (forecasts_ahead.FRENCH, rainy(RUN, 0.4))
    on = await play(scene, aloft["sky"], run, change=together["moment_change"])
    scene.files.path(EPOCH).unlink()
    scene.pilot._done, scene.pilot._inputs = 0, None
    scene.pilot.together = False
    assert EPOCH in await scene.play(EPOCH - 1800, EPOCH + 330)
    with np.load(scene.files.path(EPOCH), allow_pickle=False) as z:
        assert set(on) - set(z.files) == NEW
        for name in ("chances", "chances_aloft", "chances_forecasts"):
            np.testing.assert_array_equal(z[name], on[name])


async def test_an_older_gateway_costs_nothing_to_the_others(  # noqa: F811
    scene: Scene, aloft: dict[str, np.ndarray], caplog: pytest.LogCaptureFixture  # noqa: F811
) -> None:
    stored = await play(scene, aloft["sky"], (forecasts_ahead.FRENCH, rainy(RUN, 0.4)))
    assert {"chances", "chances_aloft", "chances_forecasts"} <= set(stored) and not NEW & set(stored)
    assert "the three additions at once were left out" in caplog.text and "does not say whether the showers grow or fade" in caplog.text


async def test_without_a_forecast_the_first_step_is_there_alone(  # noqa: F811
    scene: Scene, aloft: dict[str, np.ndarray], together: dict[str, np.ndarray]  # noqa: F811
) -> None:
    stored = await play(scene, aloft["sky"], change=together["moment_change"])
    assert "chances_change" in stored and "chances_together" not in stored


async def test_without_the_air_above_nothing_is_worked_out(  # noqa: F811
    scene: Scene, together: dict[str, np.ndarray], caplog: pytest.LogCaptureFixture  # noqa: F811
) -> None:
    stored = await play(scene, None, (forecasts_ahead.FRENCH, rainy(RUN, 0.4)), change=together["moment_change"])
    assert "chances_forecasts" in stored and not NEW & set(stored)
    assert "left out" not in caplog.text  # an hour of GFS that is late is no failure of this calculation


async def test_what_both_were_told_is_worked_out_once(  # noqa: F811
    scene: Scene, aloft: dict[str, np.ndarray], together: dict[str, np.ndarray], monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    calls = {"above": 0, "ahead": 0}

    def counted(name: str, work: Any) -> Any:
        def run(radar: rs.RadarInputs) -> Any:
            calls[name] += radar.epoch == EPOCH
            return work(radar)

        return run

    for name in calls:
        monkeypatch.setattr(scene.pilot, f"_{name}", counted(name, getattr(scene.pilot, f"_{name}")))
    stored = await play(scene, aloft["sky"], (forecasts_ahead.FRENCH, rainy(RUN, 0.4)), change=together["moment_change"])
    assert NEW <= set(stored) and calls == {"above": 1, "ahead": 1}


# ------------------------------------------------------------------------------------------------ the application


def test_it_needs_its_own_switch_and_the_two_others(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(main.aggregator, "_attached", list(main.aggregator._attached))
    monkeypatch.setattr(main.aggregator, "meteofrance_obs", MeteoFranceObsCollector(KEY))
    monkeypatch.setattr(main.aggregator, "meteofrance_radar", MeteoFranceRadarCollector("http://gateway.test"))

    def pilot(*on: str) -> Any:
        for flag in (rs.ENV_FLAG, rs.ALOFT_FLAG, rs.FORECASTS_FLAG, rs.TOGETHER_FLAG):
            monkeypatch.setenv(flag, str(int(flag in on)))
        return main._make_rain_shadow_pilot()

    both = (rs.ENV_FLAG, rs.ALOFT_FLAG, rs.FORECASTS_FLAG)
    assert pilot(rs.ALOFT_FLAG, rs.FORECASTS_FLAG, rs.TOGETHER_FLAG) is None  # nothing without the first one
    assert not pilot(*both).together  # off by default
    assert "does nothing without" not in caplog.text
    for missing in (rs.ALOFT_FLAG, rs.FORECASTS_FLAG):
        caplog.clear()
        assert not pilot(*(flag for flag in both if flag != missing), rs.TOGETHER_FLAG).together
        assert "VIGIE_RAIN_TOGETHER_SHADOW does nothing without" in caplog.text
    assert pilot(*both, rs.TOGETHER_FLAG).together
