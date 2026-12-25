"""The chance of rain of the next days learned on six models, worked out in shadow (ADR 0122): the formula, what is done without a model, the turns.

No test touches the network. The answers are real ones of 2026-12-25 (``tests/fixtures/rain_six``), and the control cases come from the learning
itself. How the stations are asked, turn after turn, is the same code as for the daily minimum, and is tested in ``tests/test_daily_minimum.py``.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CircuitState
from app.services import daily_minimum as dm
from app.services import rain_mean_shadow
from app.services import rain_six_models as six
from app.services import rain_six_shadow as shadow
from app.services.shadow_files import ShadowFiles
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "rain_six"
SAID: dict[str, Any] = json.loads((FIXTURES / "said.json").read_text(encoding="utf-8"))
STATIONS = ("67124001", "05007003")
MF, ICON, IFS, GFS, AIFS, GEM = six.SOURCES
HOUR = 3600


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


MIDNIGHT = utc("2026-12-25T00:00")
TURN = utc("2026-12-25T10:00")


# ------------------------------------------------------------------------------------------------ the formula


def cases() -> dict[str, np.ndarray]:
    with np.load(FIXTURES / "control.npz", allow_pickle=False) as z:
        return {name: z[name] for name in z.files}


@pytest.mark.parametrize("ahead", six.DAYS_AHEAD)
def test_the_chances_are_those_of_the_learning(ahead: int) -> None:
    """Real cases drawn by the learning, half of them with one or more models taken away: its own chances, to a millionth."""
    control, weights = cases(), six.load()[ahead]
    told = {name: control[f"{ahead}/{name}"] for name in ("rain", "before", "after", "day_before", "missing", "hour", "alt_m", "threshold", "chance")}
    assert len(told["chance"]) >= 100 and told["missing"].any() and (told["chance"] > 0.5).any() and (told["chance"] < 0.05).any()
    for i in range(len(told["chance"])):
        hole = np.where(told["missing"][i], np.nan, 1.0)[:, None]
        earlier = None if ahead == 5 else told["day_before"][i][:, None] * hole
        step = six.Step(*(told[name][i][:, None] * hole for name in ("rain", "before", "after")), earlier, int(told["hour"][i]))
        found = six.chances(six.inputs(step, told["alt_m"][i : i + 1].astype(float)), weights)
        assert found[told["threshold"][i], 0] == pytest.approx(told["chance"][i], abs=1e-6)


def step_of(rain: list[float], **others: Any) -> six.Step:
    column = np.array(rain, float)[:, None]
    return six.Step(**({"rain": column, "before": column, "after": column, "day_before": column, "hour": 0} | others))


def test_a_missing_model_counts_for_nothing_but_its_absence() -> None:
    named = dict(zip(six.names_of(1), six.inputs(step_of([4.0, np.nan, 1.0, 0.0, 0.0, 0.0]), np.array([500.0]))[0], strict=True))
    assert named[f"missing:{ICON}"] == 1 and named[f"missing:{MF}"] == 0
    assert named[f"rain:{MF}"] == 2 and named[f"rain:{ICON}"] == named["mean"] == 1  # the root of the mean of the five others, 1 mm
    assert named["agree:0.2"] == named["day_before:agree:1"] == pytest.approx(2 / 5) and named["agree:5"] == 0
    assert named["median"] == 0 and named["highest"] == 2 and named["height_km"] == 0.5


def test_what_is_not_known_beside_a_step_is_the_step_itself() -> None:
    rain, nothing = [4.0, 1.0, 1.0, 0.0, 0.0, 0.0], np.full((6, 1), np.nan)
    np.testing.assert_array_equal(six.inputs(step_of(rain, before=nothing, after=nothing, day_before=nothing), np.zeros(1)), six.inputs(step_of(rain), np.zeros(1)))


def test_there_is_no_chance_without_any_model() -> None:
    x = six.inputs(step_of([np.nan] * 6), np.zeros(1))
    assert np.isnan(six.chances(x, six.load()[1])).all()


def test_the_day_of_the_year_is_not_one_of_the_numbers() -> None:
    assert not any("day_of" in name or "year" in name or "month" in name for ahead in six.DAYS_AHEAD for name in six.names_of(ahead))


def test_a_file_learned_on_other_numbers_is_refused(tmp_path: Path) -> None:
    with np.load(six.MODEL_FILE, allow_pickle=False) as z:
        stored = {name: z[name] for name in z.files}
    stored["2/names"] = stored["2/names"][::-1]
    np.savez(tmp_path / "other.npz", **stored)
    with pytest.raises(ValueError, match="learned on other numbers"):
        six.load(tmp_path / "other.npz")


def test_an_hour_of_rain_is_the_one_that_ends_at_its_label() -> None:
    at = MIDNIGHT + HOUR * np.arange(168)
    steps = shadow.by_steps(at, np.arange(168.0)[None], MIDNIGHT)  # the value of an hour is its number
    assert steps.shape == (1, 49) and steps[0, 0] == 1 + 2 + 3 and steps[0, 8] == 25 + 26 + 27 and steps[0, -1] == 145 + 146 + 147
    late = shadow.by_steps(at + 86400, np.arange(168.0)[None], MIDNIGHT)  # an answer whose first day is tomorrow
    assert np.isnan(late[0, :8]).all() and late[0, 8] == 1 + 2 + 3


# ------------------------------------------------------------------------------------------------ the turns


def longer(places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The recorded week and its last three days once more: the turns of the days after have something to read."""
    out = copy.deepcopy(places)
    for place in out:
        hours = place["hourly"]
        hours["time"] += [at + 72 * HOUR for at in hours["time"][-72:]]
        hours["precipitation"] += hours["precipitation"][-72:]
    return out


class Scene:
    """The pilot at the two stations of the recorded answers. ``said`` is what each model answers: its hours (a request gives the week that starts on
    its day), a status, or an error."""

    def __init__(self, clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        whole = dm.load()
        rows = [whole.places.station.tolist().index(station) for station in STATIONS]
        columns = {field.name: getattr(whole.places, field.name)[rows] for field in dataclasses.fields(dm.Places)}
        self.model = dataclasses.replace(whole, places=dm.Places(**columns))
        monkeypatch.setattr(dm, "load", lambda: self.model)
        monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
        self.said: dict[str, Any] = {source: longer(SAID[source]) for source in six.SOURCES}
        self.provider = Provider(answer=self.answer)
        self.files = ShadowFiles(tmp_path / "rain-six-shadow", shadow.KEEP_DAYS)
        client = self.provider.client()
        self.french, self.world = MeteoFranceWeatherCollector("http://gateway.test", http_client=client), OpenMeteoCollector(client)
        self.pilot = shadow.RainSixPilot(self.french, self.world, self.files)
        self.clock = clock

    def answer(self, asked: httpx.Request) -> httpx.Response:
        assert asked.url.host in {"gateway.test", "world.test"}  # the public API is not one of them
        source = asked.url.params["models"]
        assert (asked.url.host == "gateway.test") == (source == MF)
        said = self.said[source]
        if isinstance(said, Exception):
            raise said
        if isinstance(said, int):
            return httpx.Response(said)
        if isinstance(said, list):
            first = (int(self.clock.now + SimClock.EPOCH) // 86400 * 86400 - MIDNIGHT) // HOUR
            said = [place | {"hourly": {name: hours[first : first + 168] for name, hours in place["hourly"].items()}} for place in said]
        return httpx.Response(200, json=said)

    def rains(self, source: str, more: float) -> None:
        """``source`` has a new run: some rain more in every hour."""
        for place in self.said[source]:
            place["hourly"]["precipitation"] = [None if mm is None else mm + more for mm in place["hourly"]["precipitation"]]

    async def turn(self, turn: int = TURN, after_s: int = 60) -> dict[str, np.ndarray]:
        self.clock.now = turn + after_s - SimClock.EPOCH
        assert await self.pilot.check()
        with np.load(self.files.path(turn), allow_pickle=False) as z:
            return {name: z[name] for name in z.files}

    async def too_soon(self, turn: int, after_s: int, silent: str) -> None:
        """The turn has no file yet: a model says nothing, and is waited for."""
        self.clock.now = turn + after_s - SimClock.EPOCH
        with pytest.raises(ValueError, match=f"nothing from {silent}"):
            await self.pilot.check()
        assert not self.files.path(turn).exists()


@pytest.fixture
def scene(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Scene:
    return Scene(sim_clock, monkeypatch, tmp_path)


async def test_a_turn_stores_the_chances_and_what_each_model_said(scene: Scene) -> None:
    stored = await scene.turn()
    assert stored["station"].tolist() == list(STATIONS) and stored["models"].tolist() == list(six.SOURCES)
    assert stored["day_utc"].tolist() == [MIDNIGHT + 86400 * ahead for ahead in (1, 2, 3, 4, 5)] and stored["thresholds_mm"].tolist() == [0.2, 1.0]
    assert stored["used"].all() and stored["age_h"].tolist() == [0] * 6 and not stored["from_before"].any()
    rained = 0
    for i, source in enumerate(six.SOURCES):  # worked out again by hand
        for place in range(2):
            hours = SAID[source][place]["hourly"]["precipitation"]
            for step in range(49):
                three = hours[3 * step + 1 : 3 * step + 4]
                np.testing.assert_allclose(stored["rain_mm"][i, place, step], np.nan if None in three else sum(three), atol=1e-4)
                rained += None not in three and sum(three) > 0.2
    assert rained > 30  # the recorded days are not dry
    chance = stored["chance"]
    assert chance.shape == (2, 5, 2, 8) and np.isfinite(chance).all() and chance.min() >= 0 and chance.max() <= 1 and np.ptp(chance[0]) > 0.3
    # One chance by hand, from the numbers named by the calculation: the second day, from 6 h to 9 h, at the second station.
    at = 8 * 2 + 2
    rain = stored["rain_mm"].astype(float)[:, 1:2]
    x = six.inputs(six.Step(rain[..., at], rain[..., at - 1], rain[..., at + 1], None if 2 == 5 else rain[..., at], 6), scene.model.places.alt_m[1:2])
    np.testing.assert_allclose(chance[:, 1, 1, 2], six.chances(x, six.load()[2])[:, 0], atol=1e-6)


async def test_it_reads_the_stations_and_the_hours_of_the_mean(scene: Scene) -> None:
    await scene.turn()
    assert [asked.url.params["models"] for asked in scene.provider.requests] == list(six.SOURCES)  # each alone
    told = {tuple(asked.url.params[name] for name in ("hourly", "timezone", "timeformat", "forecast_days")) for asked in scene.provider.requests}
    assert told == {("precipitation", "GMT", "unixtime", "7")}
    assert shadow.TURNS_UTC == rain_mean_shadow.TURNS_UTC and scene.pilot.turns_utc == rain_mean_shadow.RainMeanPilot.turns_utc
    assert scene.pilot.folder != rain_mean_shadow.RainMeanPilot.folder and scene.pilot.keep_days == rain_mean_shadow.KEEP_DAYS


ABSENT: dict[str, Any] = {
    "refused": 400,
    "down": 503,
    "too slow": httpx.ReadTimeout("too slow"),
    "not a list of places": {"error": True},
    "empty": None,  # what Open-Meteo answers for a model it has no copy of: every hour, without a value
}


def silence(scene: Scene, source: str, how: str) -> None:
    if ABSENT[how] is None:
        for place in scene.said[source]:
            place["hourly"]["precipitation"] = [None] * len(place["hourly"]["time"])
    else:
        scene.said[source] = ABSENT[how]


@pytest.mark.parametrize("how", ABSENT)
@pytest.mark.parametrize("source", six.SOURCES)
async def test_a_missing_model_is_waited_for_then_done_without(scene: Scene, source: str, how: str, caplog: pytest.LogCaptureFixture) -> None:
    whole = (await scene.turn())["chance"]
    scene.files.path(TURN).unlink()
    scene.pilot._done = None
    silence(scene, source, how)
    await scene.too_soon(TURN, 60, source)
    await scene.too_soon(TURN, 60 + 301, source)
    with caplog.at_level(logging.WARNING):
        stored = await scene.turn(after_s=shadow.PATIENCE_S)
    i = six.SOURCES.index(source)
    assert f"worked out without {source}" in caplog.text
    assert stored["used"].tolist() == [k != i for k in range(6)] and stored["age_h"].tolist() == [-1 if k == i else 0 for k in range(6)]
    assert np.isnan(stored["rain_mm"][i]).all() and np.isfinite(stored["chance"]).all()
    reads = [ahead for ahead in six.DAYS_AHEAD if source in six.SOURCES_OF[ahead]]
    changed = [ahead for k, ahead in enumerate(six.DAYS_AHEAD) if (stored["chance"][:, k] != whole[:, k]).any()]
    assert changed == reads  # the days that never read it are the same


async def test_a_model_that_comes_back_within_the_half_hour_is_read(scene: Scene) -> None:
    scene.said[AIFS] = 503
    await scene.too_soon(TURN, 60, AIFS)
    scene.said[AIFS] = longer(SAID[AIFS])
    assert (await scene.turn(after_s=60 + 301))["used"].all()


@pytest.mark.parametrize("left", six.SOURCES)
async def test_one_model_is_enough_where_it_reaches(scene: Scene, left: str) -> None:
    for source in six.SOURCES:
        if source != left:
            silence(scene, source, "down")
    stored = await scene.turn(after_s=shadow.PATIENCE_S)
    there = np.isfinite(stored["chance"]).all(axis=(0, 2, 3)).tolist()
    assert there == [left in six.SOURCES_OF[ahead] for ahead in six.DAYS_AHEAD]
    assert np.isfinite(stored["chance"]).any(axis=(0, 2, 3)).tolist() == there  # the others are empty, not invented


async def test_without_any_model_there_is_no_file(scene: Scene) -> None:
    for source in six.SOURCES:
        silence(scene, source, "down")
    await scene.too_soon(TURN, 60, MF)
    await scene.too_soon(TURN, shadow.PATIENCE_S + 400, MF)
    scene.clock.now = TURN + 7200 - SimClock.EPOCH
    assert not await scene.pilot.check() and not scene.files.directory.exists()  # two hours: left


def new_runs(scene: Scene, but: tuple[str, ...], more: float = 0.05) -> None:
    for source in six.SOURCES:
        if source not in but:
            scene.rains(source, more)


async def test_two_missing_models_are_taken_from_the_last_turn_with_their_age(scene: Scene) -> None:
    first = await scene.turn()
    new_runs(scene, but=())
    silence(scene, IFS, "down")
    silence(scene, AIFS, "empty")
    stored = await scene.turn(TURN + 6 * HOUR, after_s=shadow.PATIENCE_S)
    assert stored["age_h"].tolist() == [0, 0, 6, 0, 6, 0] and stored["from_before"].tolist() == [False, False, True, False, True, False]
    assert stored["used"].all() and stored["first_read_utc"].tolist() == [TURN + (0 if source in (IFS, AIFS) else 6 * HOUR) for source in six.SOURCES]
    for i, source in enumerate(six.SOURCES):
        assert np.array_equal(stored["rain_mm"][i], first["rain_mm"][i], equal_nan=True) == (source in (IFS, AIFS))


async def test_past_a_day_a_missing_model_is_left_out_and_its_age_goes_on(scene: Scene) -> None:
    first = await scene.turn()
    i, ages, used = six.SOURCES.index(GEM), [], []
    for turns in range(1, 7):
        new_runs(scene, but=(GEM,))
        scene.said[GEM] = 503
        stored = await scene.turn(TURN + 6 * HOUR * turns, after_s=shadow.PATIENCE_S)
        ages.append(int(stored["age_h"][i]))
        used.append(bool(stored["used"][i]))
        assert np.isfinite(stored["chance"]).all() and stored["used"].sum() == 5 + used[-1]
    assert ages == [6, 12, 18, 24, 30, 36] and used == [True, True, True, True, False, False]
    # From the next midnight, the same hours are eight steps earlier.
    np.testing.assert_array_equal(stored["rain_mm"][i][:, :41], first["rain_mm"][i][:, 8:])
    assert np.isnan(stored["rain_mm"][i][:, 41:]).all()
    scene.said[GEM] = longer(SAID[GEM])
    scene.rains(GEM, 0.3)
    back = await scene.turn(TURN + 42 * HOUR)
    assert back["used"].all() and back["age_h"][i] == 0 and not back["from_before"][i]


async def test_a_copy_that_has_stopped_ages_though_it_still_answers(scene: Scene) -> None:
    """Open-Meteo goes on answering with the last run it has: the values do not change, and nothing says that they are old."""
    await scene.turn()
    i, ages, used = six.SOURCES.index(AIFS), [], []
    for turns in range(1, 7):
        new_runs(scene, but=(AIFS,))
        stored = await scene.turn(TURN + 6 * HOUR * turns)  # at once: the model did answer
        assert not stored["from_before"].any()
        ages.append(int(stored["age_h"][i]))
        used.append(bool(stored["used"][i]))
    assert ages == [6, 12, 18, 24, 30, 36] and used == [True, True, True, True, False, False]
    scene.rains(AIFS, 0.05)
    assert (await scene.turn(TURN + 42 * HOUR))["age_h"][i] == 0


async def test_what_was_said_a_day_earlier_is_read_from_its_own_file(scene: Scene) -> None:
    alone = await scene.turn()
    assert alone["used"].all()
    for turns in (1, 2, 3):
        new_runs(scene, but=())
        await scene.turn(TURN + 6 * HOUR * turns)
    new_runs(scene, but=())
    stored = await scene.turn(TURN + 24 * HOUR)
    now, before = stored["rain_mm"].astype(float)[:, :1], alone["rain_mm"].astype(float)[:, :1]
    at = 8 * 3 + 5  # the third day ahead, from 15 h: eight steps later a day earlier
    step = six.Step(now[..., at], now[..., at - 1], now[..., at + 1], before[..., at + 8], 15)
    np.testing.assert_allclose(stored["chance"][:, 2, 0, 5], six.chances(six.inputs(step, scene.model.places.alt_m[:1]), six.load()[3])[:, 0], atol=1e-6)


async def test_a_turn_that_fails_leaves_the_weather_that_is_served_alone(scene: Scene) -> None:
    """Its reads go through the two collectors that serve the weather: however many fail, neither their circuit nor their count of failures moves."""
    for source in six.SOURCES:
        silence(scene, source, "down")
    for attempt in range(12):
        await scene.too_soon(TURN, 60 + 301 * attempt, MF)
    for collector in (scene.french, scene.world):
        assert collector.circuit_state is CircuitState.CLOSED and collector.consecutive_failures == 0


async def test_a_file_of_other_models_is_not_read(scene: Scene) -> None:
    stored = await scene.turn()
    scene.files.write(TURN, **(stored | {"models": stored["models"][::-1]}))
    scene.said[GEM] = 503
    later = await scene.turn(TURN + 6 * HOUR, after_s=shadow.PATIENCE_S)
    assert not later["used"][six.SOURCES.index(GEM)] and later["age_h"].tolist()[0] == 0


# ------------------------------------------------------------------------------------------------ the application


def test_it_is_off_by_default_and_needs_both_servers(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    assert main.rain_six_pilot is None and main._make_rain_six_pilot() is None
    monkeypatch.setenv(shadow.ENV_FLAG, "0")
    assert main._make_rain_six_pilot() is None and "is missing" not in caplog.text
    monkeypatch.setenv(shadow.ENV_FLAG, "1")
    french = MeteoFranceWeatherCollector("http://gateway.test")
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    ours = OpenMeteoCollector()
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL")
    for gateway, world, there in ((None, ours, False), (french, OpenMeteoCollector(), False), (french, ours, True)):
        monkeypatch.setattr(main.aggregator, "meteofrance_weather", gateway)
        monkeypatch.setattr(main.aggregator, "open_meteo", world)
        caplog.clear()
        pilot = main._make_rain_six_pilot()  # built, not started: nothing is read
        assert (pilot is not None) == there and ("is missing" in caplog.text) != there


async def test_the_application_starts_and_stops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []

    class Pilot:
        def start(self) -> None:
            said.append("start")

        async def stop(self) -> None:
            said.append("stop")

    monkeypatch.setattr(main, "rain_six_pilot", Pilot())
    with TestClient(main.app):
        assert said == ["start"]
    assert said == ["start", "stop"]
