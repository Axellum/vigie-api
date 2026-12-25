"""The temperature of the next hours corrected by the stations around, worked out in shadow (ADR 0126): the same numbers as the trial, what is done without a
measure or a forecast, the memory of the files, and that nothing of what is served moves.

No test touches the network. ``tests/fixtures/near_stations/trial.npz`` holds two moments of the trial of 2026-12-25 at six places, in one of which a neighbour
is silent: the errors that were read (measures of Météo-France, forecasts of AROME), and what the programme of the trial made of them. The turns are played on
made-up measures and forecasts.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import numpy as np
import pytest

import app.main as main
from app.collectors.meteofrance_obs import MeteoFranceObsCollector
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.services import daily_minimum as dm
from app.services import near_stations as ns
from app.services import near_stations_shadow as shadow
from app.services.shadow_files import ShadowFiles
from app.services.temperature_mean_shadow import HOURS_KEPT, served_of
from tests.helpers import Provider, SimClock

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "tests" / "fixtures" / "near_stations" / "trial.npz"
HOUR = 3600
TURN = int(datetime(2026, 12, 25, 9, tzinfo=timezone.utc).timestamp())
KEY = "a-made-up-key-for-the-tests"


# --------------------------------------------------------------------------------------------- the calculation


def test_the_same_numbers_as_the_trial_and_the_same_neighbours() -> None:
    recipe = ns.load()
    with np.load(TRIAL) as z:
        rows = {int(number): row for row, number in enumerate(recipe.station)}
        places = [recipe.judged.tolist().index(rows[int(number)]) for number in z["judged"]]
        for moment in range(2):
            errors = np.full((len(recipe.station), ns.HOURS_BACK), np.nan)
            errors[[rows[int(number)] for number in z["station"]]] = z["errors"][moment]
            signals = ns.signals_of(errors, recipe.neighbour[places], recipe.weight[places])
            np.testing.assert_allclose(signals, z["signals"][moment], atol=2e-5)
            told = ns.corrected(z["served"][moment], signals, recipe.coefficients)
            np.testing.assert_allclose(told, z["corrected"][moment], atol=2e-5)
        assert np.isnan(z["errors"][1][:, -3:]).any() and not np.isnan(z["errors"][0][:, -3:]).any()


def test_the_file_of_the_recipe() -> None:
    recipe = ns.load()
    kinds, counts = np.unique(recipe.kind, return_counts=True)
    assert len(recipe.station) == 1015 and dict(zip(kinds.tolist(), counts.tolist(), strict=True)) == {"coast": 50, "mountain": 40, "plain": 60}
    # A place where it is judged is never read to correct a place, itself included.
    assert not np.isin(recipe.neighbour[recipe.weight > 0], recipe.judged).any() and (recipe.weight > 0).all()
    np.testing.assert_allclose(recipe.coefficients[0], [1.29, -0.45, 0.01, 0.02, -0.02, 0.05], atol=0.005)


def test_a_neighbour_counts_for_less_as_it_is_farther_higher_or_not_as_near_the_sea() -> None:
    here = (np.array([45.0]), np.array([0.0]), np.array([100.0]), np.array([2.0]))
    #                       itself  near   far    high   inland  out of reach
    stations = (np.array([45.0, 45.1, 45.8, 45.1, 45.1, 47.0]), np.zeros(6), np.array([100.0, 100, 100, 900, 100, 100]), np.array([2.0, 2, 2, 2, 60, 2]))
    allowed = np.array([[False, True, True, True, True, True]])
    row, weight = ns.neighbours_of(here, stations, allowed)
    assert row[0, 0] == 1 and set(row[0, :4]) == {1, 2, 3, 4} and (weight[0, :4] > 0).all() and (weight[0, 4:] == 0).all()
    km = 0.1 * np.pi / 180 * ns.EARTH_KM
    assert weight[0, 0] == pytest.approx(np.exp(-km / 50), rel=1e-6)
    alone = ns.neighbours_of(here, stations, np.zeros((1, 6), bool))[1]
    assert (alone == 0).all()


def flat(error: float = 1.0, stations: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """Measures that move from hour to hour, and a forecast that is ``error`` too low."""
    measured = np.tile(np.arange(ns.HOURS_BACK) % 24 / 10, (stations, 1))
    return measured, measured - error


def test_a_measure_that_is_impossible_or_frozen_is_set_aside() -> None:
    measured, forecast = flat(stations=4)
    measured[0, 5], measured[1, 7] = 60.0, forecast[1, 7] + 15.1
    measured[2, 40 : 40 + ns.FROZEN_HOURS] = 0.4
    measured[3, 40 : 40 + ns.FROZEN_HOURS - 1] = 0.4
    measured[3, [39, 40 + ns.FROZEN_HOURS - 1]] = 3.0
    errors, aside = ns.errors_of(measured, forecast)
    assert aside[0].nonzero()[0].tolist() == [5] and aside[1].nonzero()[0].tolist() == [7] and not aside[3].any()
    assert set(range(40, 40 + ns.FROZEN_HOURS)) <= set(aside[2].nonzero()[0].tolist())
    assert np.isnan(errors[aside]).all() and np.isfinite(errors[~aside]).all()
    measured[3, 45] = np.nan  # a silent station is not a frozen one, nor set aside
    errors, aside = ns.errors_of(measured, forecast)
    assert np.isnan(errors[3, 45]) and not aside[3].any()


def test_too_few_measures_make_no_number_rather_than_a_wrong_one() -> None:
    measured, forecast = flat(stations=1)
    one, whole = np.zeros((1, 1), np.int64), np.ones((1, 1))
    signals = lambda: ns.signals_of(ns.errors_of(measured, forecast)[0], one, whole)[0]  # noqa: E731
    np.testing.assert_allclose(signals(), 1.0)
    measured[:, : ns.HOURS_BACK - 24 * (ns.OF_TWO_WEEKS - 1)] = np.nan
    assert np.isnan(signals()[:, 4]).all() and np.isfinite(signals()[:, :4]).all()
    measured, forecast = flat(stations=1)
    measured[:, -1] = np.nan
    assert np.isnan(signals()[:, 0]).all() and np.isfinite(signals()[:, 1]).all()
    measured[:, -2] = np.nan
    assert np.isnan(signals()[:, 1]).all() and np.isfinite(signals()[:, 2]).all()
    measured[:, -7:] = np.nan
    assert np.isnan(signals()[:, 2]).all()


# --------------------------------------------------------------------------------------------- the turns


def said_by_both(hours: list[int], arome: list[float], served: list[float], unit: str = "°C") -> dict[str, Any]:
    names = [f"{dm.VARIABLE}_{model}" for model in ("meteofrance_arome_france_hd", "meteofrance_seamless")]
    return {"hourly_units": dict.fromkeys(names, unit), "hourly": {"time": hours, names[0]: arome, names[1]: served}}


class Scene:
    """The pilot at three places and their neighbours. AROME is ``low`` degrees under what is measured, and what is served ``apart`` degrees above AROME; a station
    of ``silent`` measures nothing."""

    def __init__(self, clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        whole = ns.load()
        places = [int(np.flatnonzero(whole.kind == kind)[0]) for kind in ("coast", "mountain", "plain")]
        rows = np.unique(np.concatenate([whole.neighbour[places].ravel(), whole.judged[places]]))
        self.recipe = ns.Recipe(
            *(column[rows] for column in (whole.station, whole.lat, whole.lon, whole.alt_m, whole.sea_km)),
            np.searchsorted(rows, whole.judged[places]),
            whole.kind[places],
            whole.coefficients,
            np.searchsorted(rows, whole.neighbour[places]),
            whole.weight[places],
        )
        monkeypatch.setattr(ns, "load", lambda: self.recipe)
        self.clock = clock
        self.low, self.apart = 2.0, 0.5
        self.silent: set[int] = set()
        self.wrong: dict[tuple[int, int], float] = {}  # what a thermometer adds, by hour and row
        self.measures: dict[int, Any] = {}  # what a package answers instead of the measures, by hour
        self.forecast: Any = None  # what the gateway answers instead of the forecast
        self.shift: Callable[[int], float] = lambda at: 0.0  # so that two forecasts are not the same
        self.provider = Provider(answer=self.answer)
        self.files = ShadowFiles(tmp_path / "near-stations-shadow", shadow.KEEP_DAYS)
        self.pilot = self.start()

    def start(self) -> shadow.NearStationsPilot:
        client = self.provider.client()
        return shadow.NearStationsPilot(MeteoFranceWeatherCollector("http://gateway.test", http_client=client), MeteoFranceObsCollector(KEY, client), self.files)

    @property
    def now(self) -> int:
        return int(self.clock.now + SimClock.EPOCH)

    @staticmethod
    def real(at: int, row: int) -> float:
        """What a thermometer says: a day's curve, another one at each station and on each day."""
        return round(8 + 5 * np.sin(at / 86400 * 2 * np.pi) + row % 7 + at // 86400 % 5 / 10, 1)

    def answer(self, asked: httpx.Request) -> httpx.Response:
        params = asked.url.params
        rows = {int(number): row for row, number in enumerate(self.recipe.station)}
        if asked.url.host == "public-api.meteofrance.fr":
            hour = int(datetime.fromisoformat(params["date"]).timestamp())
            assert 0 <= self.now - hour < 86400 and hour % HOUR == 0
            said = self.measures.get(hour)
            if isinstance(said, Exception):
                raise said
            if isinstance(said, int):
                return httpx.Response(said)
            at = params["date"]
            return httpx.Response(
                200,
                json=[
                    {"geo_id_insee": f"{number:08d}", "lat": 45.0, "lon": 1.0, "validity_time": at, "t": round(self.real(hour, row) + self.wrong.get((hour, row), 0) + 273.15, 2)}
                    for number, row in rows.items()
                    if number not in self.silent
                ],
            )
        assert asked.url.host == "gateway.test" and params["models"] == "meteofrance_arome_france_hd,meteofrance_seamless"  # nothing else is asked, the public API least of all
        if isinstance(self.forecast, Exception):
            raise self.forecast
        if isinstance(self.forecast, int):
            return httpx.Response(self.forecast)
        first = self.now // 86400 * 86400 - 86400 * int(params["past_days"])
        hours = [first + HOUR * k for k in range(24 * (int(params["past_days"]) + int(params["forecast_days"])))]
        near = {(round(float(lat), 4), round(float(lon), 4)): row for row, (lat, lon) in enumerate(zip(self.recipe.lat, self.recipe.lon, strict=True))}
        places = []
        for lat, lon, alt in zip(*(params[name].split(",") for name in ("latitude", "longitude", "elevation")), strict=True):
            row = near[(round(float(lat), 4), round(float(lon), 4))]
            told = [round(self.real(at, row) - self.low + (self.shift(at) if at > self.now else 0), 1) for at in hours]
            places.append({"elevation": float(alt), **said_by_both(hours, told, [round(value + self.apart, 1) for value in told])})
        return httpx.Response(200, json=places)

    async def turn(self, turn: int, after_s: int = shadow.AFTER_S + 5) -> dict[str, np.ndarray]:
        self.clock.now = turn + after_s - SimClock.EPOCH
        assert await self.pilot.check()
        with np.load(self.files.path(turn), allow_pickle=False) as z:
            return {name: z[name] for name in z.files}

    async def days(self, days: int, until: int = TURN) -> dict[str, np.ndarray]:
        """Every turn of ``days`` days up to ``until`` that has no file yet, each with a new forecast."""
        stored: dict[str, np.ndarray] = {}
        for turn in range(until - 86400 * days, until + 1, 3 * HOUR):
            if self.files.path(turn).exists():
                continue
            self.shift = lambda _at, turn=turn: turn // (3 * HOUR) % 3 / 10
            stored = await self.turn(turn)
        return stored


@pytest.fixture
def scene(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Scene:
    return Scene(sim_clock, monkeypatch, tmp_path)


def why(stored: dict[str, np.ndarray]) -> set[str]:
    return {str(stored["reasons"][code]) for code in np.unique(stored["reason"])}


async def test_no_correction_before_eight_days_then_one_everywhere(scene: Scene) -> None:
    stored = await scene.turn(TURN)
    assert why(stored) == {"too few measures before"} and (stored["corrected_hundredths"] == shadow.UNKNOWN).all()
    assert (stored["served_tenths"] != shadow.UNKNOWN).all()  # what is served is stored all the same
    stored = await scene.days(8, TURN + 86400 * 8)
    assert why(stored) == {"corrected"}
    arome, corrected = shadow.unpacked(stored["arome_tenths"], 10), shadow.unpacked(stored["corrected_hundredths"], 100)
    np.testing.assert_allclose(shadow.unpacked(stored["signals_hundredths"], 100), 2.0, atol=1e-6)
    line = scene.recipe.coefficients
    np.testing.assert_allclose(corrected - arome, np.tile(2.0 * line[:, :-1].sum(axis=1) + line[:, -1], (3, 1)), atol=0.0051)


async def test_what_a_turn_stores(scene: Scene) -> None:
    stored = await scene.turn(TURN)
    recipe = scene.recipe
    assert stored["read_utc"] == TURN + shadow.AFTER_S + 5 and stored["station"].tolist() == recipe.station.tolist()
    for row in (0, 5):
        assert stored["measured_tenths"][row].tolist() == [round(scene.real(TURN - HOUR * back, row) * 10) for back in range(23, -1, -1)]
    np.testing.assert_array_equal(stored["measured_tenths"] - stored["forecast_tenths"], 20)
    row = int(recipe.judged[1])
    assert stored["arome_tenths"][1].tolist() == [round(scene.real(TURN + HOUR * ahead, row) * 10) - 20 for ahead in range(1, 25)]
    np.testing.assert_array_equal(stored["served_tenths"] - stored["arome_tenths"], 5)
    assert stored["kind"].tolist() == ["coast", "mountain", "plain"] and stored["judged"].tolist() == recipe.station[recipe.judged].tolist()
    assert stored["used"].all() and not np.isin(stored["neighbour"], stored["judged"]).any()


async def test_the_requests_of_a_day(scene: Scene) -> None:
    await scene.days(1)
    scene.provider.requests.clear()
    await scene.days(1, TURN + 86400 + 3 * HOUR)  # nine turns more
    hosts = [asked.url.host for asked in scene.provider.requests]
    parts = -(-len(scene.recipe.station) // shadow.PLACES_A_REQUEST)
    assert hosts.count("public-api.meteofrance.fr") == 9 * 3 and hosts.count("gateway.test") == 9 * parts
    assert -(-len(np.load(ns.RECIPE_FILE)["station"]) // shadow.PLACES_A_REQUEST) * 8 == 168


async def test_the_measure_of_the_place_never_changes_its_correction(scene: Scene) -> None:
    await scene.days(8)
    first = await scene.turn(TURN + 3 * HOUR)
    scene.files.path(TURN + 3 * HOUR).unlink()
    scene.silent = {int(number) for number in first["judged"]}
    scene.pilot = scene.start()
    again = await scene.turn(TURN + 3 * HOUR)
    np.testing.assert_array_equal(first["corrected_hundredths"], again["corrected_hundredths"])
    assert (again["measured_tenths"][scene.recipe.judged, -1] == shadow.UNKNOWN).all() and why(again) == {"corrected"}


async def test_a_silent_neighbour_is_left_out_and_a_place_whose_neighbours_are_all_silent_is_not_corrected(scene: Scene) -> None:
    await scene.days(8)
    around = scene.recipe.station[scene.recipe.neighbour]
    scene.silent = {int(around[0, 0]), *(int(number) for number in around[1])} - {int(number) for number in around[2]}
    stored = await scene.turn(TURN + 3 * HOUR)
    assert not stored["used"][0, 0] and stored["used"][0, 1:].any() and (stored["reason"][0] == shadow.CORRECTED).all()
    assert not stored["used"][1].any() and (stored["reason"][1] == shadow.NO_MEASURE).all()
    assert (stored["corrected_hundredths"][1] == shadow.UNKNOWN).all() and (stored["reason"][2] == shadow.CORRECTED).all()


async def test_an_impossible_measure_is_left_out(scene: Scene) -> None:
    await scene.days(8)
    turn, broken = TURN + 3 * HOUR, int(scene.recipe.neighbour[0, 0])
    stored = await scene.turn(turn)  # the forecast of that hour is what it was: only the thermometer goes wrong
    np.testing.assert_allclose(shadow.unpacked(stored["signals_hundredths"], 100)[0, :, 0], 2.0)
    scene.files.path(turn).unlink()
    scene.pilot = scene.start()
    scene.wrong = {(turn, broken): 16.0}
    stored = await scene.turn(turn)
    assert stored["aside"][broken].nonzero()[0].tolist() == [23] and stored["aside"].sum() == 1 and not stored["used"][0, 0]
    np.testing.assert_allclose(shadow.unpacked(stored["signals_hundredths"], 100)[0, :, 0], 2.0)


async def test_a_place_without_a_station_near_is_said(scene: Scene) -> None:
    await scene.days(8)
    scene.recipe.weight[2] = 0
    stored = await scene.turn(TURN + 3 * HOUR)
    assert (stored["reason"][2] == shadow.NO_STATION).all() and (stored["neighbour"][2] == 0).all() and (stored["reason"][:2] == shadow.CORRECTED).all()


@pytest.mark.parametrize("how", [503, httpx.ReadTimeout("too slow")])
async def test_a_forecast_that_is_missing_is_waited_for_then_said(scene: Scene, how: Any, caplog: pytest.LogCaptureFixture) -> None:
    await scene.days(8)
    turn, scene.forecast = TURN + 3 * HOUR, how
    scene.clock.now = turn + shadow.AFTER_S + 5 - SimClock.EPOCH
    with pytest.raises(ValueError, match="the forecast"):
        await scene.pilot.check()
    assert not scene.files.path(turn).exists() and not await scene.pilot.check()  # not asked again at once
    with caplog.at_level(logging.WARNING):
        stored = await scene.turn(turn, shadow.AFTER_S + shadow.PATIENCE_S)
    assert why(stored) == {"no forecast"} and stored["read_utc"] == 0 and "written without" in caplog.text and KEY not in caplog.text
    assert (stored["measured_tenths"][:, -1] != shadow.UNKNOWN).all()  # what was measured is kept for the turns to come
    scene.forecast = None
    assert why(await scene.turn(turn + 3 * HOUR)) == {"corrected"}


async def test_a_package_that_is_missing_is_waited_for_then_said_and_read_later(scene: Scene) -> None:
    await scene.days(8)
    turn = TURN + 3 * HOUR
    scene.measures[turn] = 503
    scene.clock.now = turn + shadow.AFTER_S + 5 - SimClock.EPOCH
    with pytest.raises(ValueError, match="the measures of 0 h ago"):
        await scene.pilot.check()
    stored = await scene.turn(turn, shadow.AFTER_S + shadow.PATIENCE_S)
    assert why(stored) == {"no measure around at this hour"} and (stored["served_tenths"] != shadow.UNKNOWN).all()
    del scene.measures[turn]
    stored = await scene.turn(turn + 3 * HOUR)
    assert why(stored) == {"corrected"} and (stored["measured_tenths"][:, -4] != shadow.UNKNOWN).all()


async def test_a_turn_waits_twenty_minutes_for_the_measures(scene: Scene) -> None:
    scene.clock.now = TURN + shadow.AFTER_S - 1 - SimClock.EPOCH
    await scene.pilot.check()
    assert not scene.files.path(TURN).exists()
    assert (await scene.turn(TURN))["read_utc"] == TURN + shadow.AFTER_S + 5


async def test_a_portal_that_is_down_is_not_asked_for_every_hour_nor_the_forecast_again(scene: Scene) -> None:
    scene.measures = {TURN - HOUR * back: 503 for back in range(24)}
    parts = -(-len(scene.recipe.station) // shadow.PLACES_A_REQUEST)
    for late, portal in ((5, 1), (305, 2)):  # the hour of the turn is asked first, and the others are left alone when it does not answer
        scene.clock.now = TURN + shadow.AFTER_S + late - SimClock.EPOCH
        with pytest.raises(ValueError, match="the measures of 0 h ago"):
            await scene.pilot.check()
        hosts = [asked.url.host for asked in scene.provider.requests]
        assert hosts.count("public-api.meteofrance.fr") == portal and hosts.count("gateway.test") == parts
    del scene.measures[TURN]  # the hour of the turn comes back, not the older ones: two of them are tried, no more
    scene.provider.requests.clear()
    assert (await scene.turn(TURN, shadow.AFTER_S + 610))["read_utc"] == TURN + shadow.AFTER_S + 5
    assert [asked.url.host for asked in scene.provider.requests] == ["public-api.meteofrance.fr"] * 3


async def test_a_file_that_cannot_be_written_is_tried_again_every_five_minutes(scene: Scene, monkeypatch: pytest.MonkeyPatch) -> None:
    tried: list[int] = []

    def full(turn: int, **_: Any) -> None:
        tried.append(turn)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(scene.files, "write", full)
    for second in range(0, 600, 30):
        scene.clock.now = TURN + shadow.AFTER_S + second - SimClock.EPOCH
        if second in (0, 300):
            with pytest.raises(OSError):
                await scene.pilot.check()
        else:
            assert not await scene.pilot.check()
    assert len(tried) == 2


async def test_a_package_that_is_almost_empty_is_not_a_package(scene: Scene) -> None:
    scene.silent = {int(number) for number in scene.recipe.station[2:]}
    scene.clock.now = TURN + shadow.AFTER_S + 5 - SimClock.EPOCH
    with pytest.raises(ValueError, match="only 2 of our"):
        await scene.pilot.check()


async def test_an_older_hour_that_cannot_be_read_does_not_hold_the_turn(scene: Scene) -> None:
    await scene.days(8)
    scene.measures[TURN + 2 * HOUR] = 400
    stored = await scene.turn(TURN + 3 * HOUR)
    assert (stored["measured_tenths"][:, -2] == shadow.UNKNOWN).all() and not stored["reason"][:, :-2].any()
    # 23 hours ahead has the same hour of the day as the one that was not read: that one alone is left without a correction.
    assert (stored["reason"][:, 22] == shadow.TOO_FEW).all() and not stored["reason"][:, 23].any()


async def test_a_forecast_that_has_stopped_is_not_corrected(scene: Scene) -> None:
    await scene.days(8)
    told = []
    for turns in range(1, 6):  # the shift does not change any more: the copy says the same
        stored = await scene.turn(TURN + 3 * HOUR * turns)
        told.append((why(stored), (TURN + 3 * HOUR * turns - int(stored["same_since_utc"])) // HOUR))
    assert told == [({"corrected"}, 3), ({"corrected"}, 6), ({"corrected"}, 9), ({"old forecast"}, 12), ({"old forecast"}, 15)]
    scene.shift = lambda at: 0.7
    assert why(await scene.turn(TURN + 18 * HOUR)) == {"corrected"}


async def test_what_is_served_never_enters_the_correction(scene: Scene) -> None:
    """The recipe was learned on the errors of AROME HD: what is served is only what it is judged against."""
    await scene.days(8)
    first = await scene.turn(TURN + 3 * HOUR)
    scene.files.path(TURN + 3 * HOUR).unlink()
    scene.pilot, scene.apart = scene.start(), 3.0
    again = await scene.turn(TURN + 3 * HOUR)
    np.testing.assert_array_equal(first["corrected_hundredths"], again["corrected_hundredths"])
    assert why(again) == {"corrected"} and (again["served_tenths"] - first["served_tenths"] == 25).all()


async def test_a_restart_loses_nothing_and_a_file_cut_short_stops_nothing(scene: Scene, caplog: pytest.LogCaptureFixture) -> None:
    await scene.days(9)
    scene.pilot = scene.start()
    assert not await scene.pilot.check()  # already written
    scene.files.path(TURN - 6 * HOUR).write_bytes(b"PK")
    assert why(await scene.turn(TURN + 3 * HOUR)) == {"corrected"} and "cannot be read" in caplog.text


async def test_the_last_reading_of_an_hour_is_the_one_kept(scene: Scene) -> None:
    """What was forecast of a past hour is told again by each run: the errors of two weeks are those of the last one read."""
    await scene.turn(TURN)
    scene.low = 3.0
    await scene.turn(TURN + 3 * HOUR)
    measured, forecast, last = scene.pilot.recall(TURN + 6 * HOUR, scene.recipe)
    errors = (measured - forecast)[0]
    np.testing.assert_allclose(errors[-30:-27], 2.0, atol=1e-9)
    np.testing.assert_allclose(errors[-27:-3], 3.0, atol=1e-9)
    assert np.isnan(errors[-3:]).all() and np.isnan(errors[:-30]).all() and last is not None and last[0] == TURN + 3 * HOUR


@pytest.mark.parametrize("wrong", ["height", "unit", "impossible"])
def test_an_answer_that_is_not_a_temperature_at_this_height_is_refused(wrong: str) -> None:
    hours = [TURN + HOUR * k for k in range(-30, 30)]
    said = [80.0 if wrong == "impossible" else 8.0] * 60
    place = {"elevation": 861.0 if wrong == "height" else 120.0, **said_by_both(hours, said, said, "°F" if wrong == "unit" else "°C")}
    with pytest.raises(ValueError):
        shadow.forecast_of([place], np.array([120.0]), TURN)


# --------------------------------------------------------------------------------------------- what is served


def test_what_is_stored_as_served_is_what_the_point_says_for_24_hours() -> None:
    """Over these hours ``temp_hourly`` of ``/v1/point`` is the gateway's alone: the temperatures that come from elsewhere begin after 48 hours."""
    midnight, now = TURN // 86400 * 86400, TURN + shadow.AFTER_S
    french = np.round(np.random.default_rng(0).normal(5, 3, HOURS_KEPT), 1)
    ahead = slice((TURN - midnight) // HOUR + 1, (TURN - midnight) // HOUR + 25)
    for alt_m in (50.0, 900.0):
        np.testing.assert_allclose(served_of(french, french + 9, alt_m, midnight, now)[ahead], french[ahead])


def test_off_by_default_and_nothing_imported() -> None:
    assert not shadow.enabled({}) and not shadow.enabled({shadow.ENV_FLAG: "0"}) and shadow.enabled({shadow.ENV_FLAG: "on"})
    asked = "import sys, app.main as m; assert m.near_stations_pilot is None; assert not [n for n in sys.modules if n.startswith('app.services.near_stations')]"
    subprocess.run([sys.executable, "-c", asked], check=True, cwd=ROOT, timeout=120)


def test_it_starts_only_with_the_gateway_and_the_stations(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(shadow.ENV_FLAG, "1")
    client = Provider(payload={}).client()
    french: Optional[Any] = MeteoFranceWeatherCollector("http://gateway.test", http_client=client)
    stations: Optional[Any] = MeteoFranceObsCollector(KEY, client)
    for gateway, network, starts in ((french, stations, True), (None, stations, False), (french, None, False)):
        monkeypatch.setattr(main.aggregator, "meteofrance_weather", gateway)
        monkeypatch.setattr(main.aggregator, "meteofrance_obs", network)
        assert (main._make_near_stations_pilot() is not None) == starts


async def test_reading_a_package_changes_nothing_of_the_stations_that_are_served() -> None:
    row = {"geo_id_insee": "01014002", "lat": 46.2, "lon": 5.6, "validity_time": "2026-12-25T09:00:00Z", "t": 271.85, "ff": 0.7}
    late = {**row, "geo_id_insee": "01027003", "validity_time": "2026-12-25T08:54:00Z"}
    stations = MeteoFranceObsCollector(KEY, Provider(payload=[row, late]).client())
    heard: list[Any] = []
    stations.on_ground = heard.append
    readings = await stations.ground_at(TURN)
    assert [(reading.station, round(reading.temp_c, 1)) for reading in readings] == [(1014002, -1.3)]
    assert not heard and not stations._cache and json.dumps(stations.held_visibility()) == "[]"
