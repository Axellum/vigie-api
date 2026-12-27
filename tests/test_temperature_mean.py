"""The temperature of the next days as the mean of several models, worked out in shadow (ADR 0124): the mean, what is done without a model, the turns,
and that nothing of what is served moves.

No test touches the network. Météo-France, ECMWF, the American model and ICON are real answers of 2026-12-24 (``tests/fixtures/daily_minimum``), their four
days put end to end twice. The three others, which the instance does not copy yet, and ``best_match`` are **made up** from ECMWF's, some tenths apart.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.collectors.meteofrance_weather import HOURLY_ASKED_HOURS, MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CircuitState, DeviceType
from app.services import daily_minimum as dm
from app.services import temperature_mean as tm
from app.services import temperature_mean_shadow as shadow
from app.services.shadow_files import ShadowFiles
from tests.helpers import Provider, SimClock
from tests.test_france_later_temperatures import _service
from tests.test_meteofrance_weather import VANNES
from tests.test_point_hourly import BASE_UTC, _open_meteo_hourly_payload

ROOT = Path(__file__).resolve().parents[1]
RECORDED = ROOT / "tests" / "fixtures" / "daily_minimum"
MF, IFS, GFS, ICON, AIFS, GEM, UKMO = tm.MODELS
BEST = shadow.SERVED_LATER
SOURCES = (*tm.MODELS, BEST)
HOUR = 3600


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


MIDNIGHT = utc("2026-12-24T00:00")
TURN = utc("2026-12-24T11:00")


# ------------------------------------------------------------------------------------------------ the mean


def test_the_list_of_the_models_is_one_setting() -> None:
    assert tm.models_of({}) == tm.models_of({tm.ENV_MODELS: "  "}) == tm.MODELS and len(set(tm.MODELS)) == 7
    assert tm.models_of({tm.ENV_MODELS: "ecmwf_ifs, dwd_icon_eu,ncep_gfs013 ,gem_global"}) == (IFS, ICON, GFS, GEM)
    for wrong in ("ecmwf_ifs,dwd_icon_eu,ncep_gfs013", "a,b,c,c", "a,b,,c,d", "a,b,c,d&models=e", "A,b,c,d"):
        with pytest.raises(ValueError, match=tm.ENV_MODELS):
            tm.models_of({tm.ENV_MODELS: wrong})
    # Written once: no other file of the application lists the seven.
    assert [path.name for path in (ROOT / "app").rglob("*.py") if '"ukmo_global_deterministic_10km"' in path.read_text(encoding="utf-8")] == ["temperature_mean.py"]


def test_with_every_model_it_is_the_plain_mean() -> None:
    said = np.random.default_rng(0).normal(5, 3, (7, 3, 48))
    mean, count = tm.mean_of(said, np.ones(7))
    np.testing.assert_allclose(mean, said.mean(axis=0), atol=1e-12)
    assert (count == 7).all()


def test_a_model_fades_out_over_the_hours_before_its_end_and_around_a_hole() -> None:
    known = np.ones((1, 40), bool)
    known[0, 30:] = False
    known[0, 12] = False
    share = tm.near_the_end(known)[0]
    np.testing.assert_allclose(share[24:31], np.array([6, 5, 4, 3, 2, 1, 0]) / 6)
    np.testing.assert_allclose(share[6:19], np.abs(np.arange(-6, 7)) / 6)
    assert (share[:7] == 1).all() and (share[18:25] == 1).all()  # neither the first hour nor the last one asked is an end


def test_there_is_no_step_where_a_model_stops() -> None:
    """The worst case: one of seven models is 7 °C away from the six others, and ends. Without the passage the mean would jump by one degree."""
    said = np.zeros((7, 1, 60))
    said[0], said[0, 0, 40:] = 7.0, np.nan
    mean, count = tm.mean_of(said, np.ones(7))
    assert mean[0, 34] == pytest.approx(1.0) and mean[0, 40] == 0 and count[0, 39] == 7 and count[0, 40] == 6
    assert np.abs(np.diff(mean[0])).max() < 0.2


def test_under_four_models_there_is_no_mean() -> None:
    said = np.full((7, 1, 24), np.nan)
    said[:4] = 1.0
    assert (tm.mean_of(said, np.ones(7))[0] == 1.0).all()
    assert np.isnan(tm.mean_of(said, np.array([1, 1, 1, 0, 1, 1, 1.0]))[0]).all()  # the fourth is too old
    said[3, 0, 10:] = np.nan
    mean, count = tm.mean_of(said, np.ones(7))
    assert np.isfinite(mean[0, :10]).all() and np.isnan(mean[0, 10:]).all() and count[0, 12] == 3


def test_a_model_counts_for_less_as_it_gets_old_and_comes_back_at_the_same_pace() -> None:
    np.testing.assert_allclose(tm.weights_of(np.array([-1, 0, 12, 18, 24, 30, 48])), [0, 1, 1, 2 / 3, 1 / 3, 0, 0], atol=1e-6)
    weight = np.array([0.0])
    rise = []
    for _ in range(4):
        weight = tm.weights_of(np.array([0]), weight.astype(np.float32).astype(float), 6)
        rise.append(float(weight[0]))
    np.testing.assert_allclose(rise, [1 / 3, 2 / 3, 1, 1], atol=1e-6)
    assert rise[2] == 1  # to the last decimal: "every model whole" can be read in the file
    assert tm.weights_of(np.array([0]), np.array([0.0]), 24)[0] == 1  # after a day without a turn, there is no curve to spare


# ------------------------------------------------------------------------------------------------ the turns


def recorded() -> dict[str, list[dict[str, Any]]]:
    """Each source's answer at the two stations, eight days from ``MIDNIGHT``."""
    french, world = (json.loads((RECORDED / f"{name}.json").read_text(encoding="utf-8")) for name in ("french", "world"))
    real = {MF: (french, dm.VARIABLE), **{name: (world, f"{dm.VARIABLE}_{name}") for name in (IFS, GFS, ICON)}}
    assert french[0]["hourly"]["time"][0] == MIDNIGHT

    def answer(source: str) -> list[dict[str, Any]]:
        places, name = real.get(source, real[IFS])
        apart = {AIFS: -0.6, GEM: 0.7, UKMO: 0.3, BEST: 0.2}.get(source, 0.0)
        out = []
        for place in places:
            told = [None if c is None else round(c + apart, 1) for c in place["hourly"][name]] * 2
            hours = {"time": [MIDNIGHT + HOUR * h for h in range(len(told))], dm.VARIABLE: told}
            out.append({"elevation": place["elevation"], "hourly_units": {"time": "unixtime", dm.VARIABLE: "°C"}, "hourly": hours})
        return out

    return {source: answer(source) for source in SOURCES}


class Scene:
    """The pilot at the two stations of the recorded answers. ``said`` is what each source answers: its hours, a status, or an error."""

    def __init__(self, clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        self.said: dict[str, Any] = recorded()
        whole = dm.load()
        lat, lon = np.array([48.5495, 44.5657]), np.array([7.6403, 6.5023])  # vie-privee-ok: the stations of Strasbourg-Entzheim and Embrun
        places = dm.Places(np.array(["one", "two"]), lat, lon, np.array([150.0, 871.0]), whole.places.told[:2])
        self.model = dataclasses.replace(whole, places=places)
        monkeypatch.setattr(dm, "load", lambda: self.model)
        monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
        self.provider = Provider(answer=self.answer)
        self.files = ShadowFiles(tmp_path / "temperature-mean-shadow", shadow.KEEP_DAYS)
        client = self.provider.client()
        self.french, self.world = MeteoFranceWeatherCollector("http://gateway.test", http_client=client), OpenMeteoCollector(client)
        self.pilot = shadow.TemperatureMeanPilot(self.french, self.world, self.files)
        self.clock = clock

    def answer(self, asked: httpx.Request) -> httpx.Response:
        assert asked.url.host in {"gateway.test", "world.test"}  # the public API is not one of them
        source = asked.url.params["models"]
        assert (asked.url.host == "gateway.test") == (source in {MF, UKMO})  # beside the world's, best_match would serve the British one
        said = self.said[source]
        if isinstance(said, Exception):
            raise said
        if isinstance(said, int):
            return httpx.Response(said)
        if isinstance(said, list):
            first = (int(self.clock.now + SimClock.EPOCH) // 86400 * 86400 - MIDNIGHT) // HOUR
            said = [place | {"hourly": {name: hours[first : first + 168] for name, hours in place["hourly"].items()}} for place in said]
        return httpx.Response(200, json=said)

    def change(self, source: str, to: Callable[[int, Optional[float]], Optional[float]]) -> None:
        for place in self.said[source]:
            place["hourly"][dm.VARIABLE] = [to(h, c) for h, c in enumerate(place["hourly"][dm.VARIABLE])]

    def new_runs(self, but: tuple[str, ...] = ()) -> None:
        for source in SOURCES:
            if source not in but and isinstance(self.said[source], list):
                self.change(source, lambda _h, c: None if c is None else round(c + 0.1, 1))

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


def degrees(stored: dict[str, np.ndarray], name: str) -> np.ndarray:
    return shadow.unpacked(stored[name], 100 if name == "mean_hundredths" else 10)


async def test_a_turn_stores_the_mean_what_is_served_and_when(scene: Scene) -> None:
    stored = await scene.turn(after_s=75)
    assert stored["models"].tolist() == list(tm.MODELS) and stored["station"].tolist() == scene.model.places.station.tolist()
    assert stored["read_utc"] == TURN + 75 and stored["worked_out_utc"] >= stored["read_utc"] and stored["first_hour_utc"] == MIDNIGHT
    assert (stored["weight"] == 1).all() and (stored["age_h"] == 0).all() and not stored["from_before"].any()
    said = degrees(stored, "model_tenths")
    for i, source in enumerate(tm.MODELS):
        for place in range(2):
            told = [np.nan if c is None else c for c in scene.said[source][place]["hourly"][dm.VARIABLE][:168]]
            np.testing.assert_allclose(said[i, place], told, atol=1e-6)
    np.testing.assert_allclose(degrees(stored, "mean_hundredths"), said.mean(axis=0), atol=0.0051)  # none of them has a hole
    assert (stored["count"] == 7).all()
    served = degrees(stored, "served_tenths")
    assert np.isnan(served[:, :11]).all() and np.isfinite(served[:, 11:]).all()  # from the hour in progress on
    np.testing.assert_allclose(served[:, 11 : 11 + 49], said[0][:, 11 : 11 + 49], atol=1e-6)  # Météo-France up to 48 hours ahead


async def test_each_model_is_asked_alone_at_the_height_of_the_stations(scene: Scene) -> None:
    await scene.turn()
    asked = [request.url.params for request in scene.provider.requests]
    assert [params["models"] for params in asked] == list(SOURCES)
    heights = ",".join(f"{alt:.0f}" for alt in scene.model.places.alt_m)
    names = ("hourly", "elevation", "timezone", "timeformat", "forecast_days")
    assert {tuple(params[name] for name in names) for params in asked} == {("temperature_2m", heights, "GMT", "unixtime", "7")}


@pytest.mark.parametrize("height", [None, "missing", 0.0, 861.0])
async def test_a_model_that_is_not_at_the_height_of_the_station_is_not_averaged(scene: Scene, height: Any) -> None:
    if height == "missing":
        del scene.said[GEM][1]["elevation"]
    else:
        scene.said[GEM][1]["elevation"] = height
    stored = await scene.turn(after_s=shadow.PATIENCE_S)
    assert stored["weight"].tolist() == [source != GEM for source in tm.MODELS] and (stored["count"] == 6).all()


ABSENT: dict[str, Any] = {
    "down": 503,
    "refused": 400,
    "too slow": httpx.ReadTimeout("too slow"),
    "not a list of places": {"error": True},
    "empty": None,  # what Open-Meteo answers for a model it has no copy of: every hour, without a value
}


def silence(scene: Scene, source: str, how: str = "down") -> None:
    if ABSENT[how] is None:
        scene.change(source, lambda _h, _c: None)
    else:
        scene.said[source] = ABSENT[how]


@pytest.mark.parametrize("how", ABSENT)
@pytest.mark.parametrize("source", [MF, UKMO])
async def test_a_missing_model_is_waited_for_then_done_without_and_said(scene: Scene, source: str, how: str, caplog: pytest.LogCaptureFixture) -> None:
    silence(scene, source, how)
    await scene.too_soon(TURN, 60, source)
    with caplog.at_level(logging.WARNING):
        stored = await scene.turn(after_s=shadow.PATIENCE_S)
    i = tm.MODELS.index(source)
    assert f"{source} counts for 0.00" in caplog.text
    assert stored["age_h"][i] == -1 and stored["weight"].tolist() == [k != i for k in range(7)] and (stored["count"] == 6).all()
    said = degrees(stored, "model_tenths")
    np.testing.assert_allclose(degrees(stored, "mean_hundredths"), np.delete(said, i, axis=0).mean(axis=0), atol=0.0051)
    assert np.isnan(degrees(stored, "served_tenths")).all() == (source == MF)  # without the models of Météo-France something else is served


async def test_today_with_the_four_models_that_are_copied_there_is_a_mean_as_far_as_the_four_reach(scene: Scene) -> None:
    """Before the instance copies the three others: the mean of four, and nothing once ICON or Météo-France ends."""
    for source in (AIFS, GEM, UKMO):
        silence(scene, source, "empty")
    scene.change(MF, lambda h, c: c if h < 102 else None)
    stored = await scene.turn(after_s=shadow.PATIENCE_S)
    mean = degrees(stored, "mean_hundredths")
    assert np.isfinite(mean[:, :102]).all() and np.isnan(mean[:, 102:]).all() and stored["count"][0, 0] == 4 and stored["count"][0, 102] == 3
    scene.new_runs()
    await scene.turn(TURN + 6 * HOUR)  # those that were silent already are not waited for again


async def test_the_hours_a_model_does_not_reach_are_the_mean_of_the_others_without_a_step(scene: Scene) -> None:
    scene.change(MF, lambda h, c: (c or 0) + 7 if h < 102 else None)
    stored = await scene.turn()
    mean, said = degrees(stored, "mean_hundredths"), degrees(stored, "model_tenths")
    others = said[1:].mean(axis=0)
    np.testing.assert_allclose(mean[:, 102:], others[:, 102:], atol=0.0051)
    assert stored["count"][0, 101] == 7 and stored["count"][0, 102] == 6
    beside = np.abs(np.diff(mean - others, axis=1))[:, 96:103].max()  # how much more the mean moves in an hour than the six others
    assert beside < 0.55 * np.abs((mean - others)[:, 96]).min()  # the difference is spread, not dropped in an hour


async def test_a_model_that_stops_leaves_the_mean_little_by_little_then_comes_back(scene: Scene) -> None:
    await scene.turn()
    i, weights, ages = tm.MODELS.index(GEM), [], []
    answered = scene.said[GEM]
    scene.said[GEM] = 503
    for turns in range(1, 7):
        scene.new_runs()
        stored = await scene.turn(TURN + 6 * HOUR * turns, after_s=shadow.PATIENCE_S)
        assert stored["from_before"].tolist() == [source == GEM for source in tm.MODELS]
        weights.append(float(stored["weight"][i]))
        ages.append(int(stored["age_h"][i]))
        assert np.isfinite(degrees(stored, "mean_hundredths")[:, :144]).all()
        assert stored["count"][0, 60] == (7 if weights[-1] else 6)
        # By hand, at an hour far from any end.
        said = degrees(stored, "model_tenths")[:, :, 60]
        share = np.where(np.arange(7) == i, weights[-1], 1.0)[:, None]
        np.testing.assert_allclose(degrees(stored, "mean_hundredths")[:, 60], (share * np.nan_to_num(said)).sum(axis=0) / share.sum(), atol=0.0051)
    assert ages == [6, 12, 18, 24, 30, 36]
    np.testing.assert_allclose(weights, [1, 1, 2 / 3, 1 / 3, 0, 0], atol=1e-5)
    scene.said[GEM] = answered
    back = []
    for turns in range(7, 11):
        scene.new_runs()
        stored = await scene.turn(TURN + 6 * HOUR * turns)
        back.append(float(stored["weight"][i]))
        assert stored["age_h"][i] == 0 and not stored["from_before"].any()
    np.testing.assert_allclose(back, [1 / 3, 2 / 3, 1, 1], atol=1e-5)
    assert back[2] == 1


async def test_a_copy_that_has_stopped_ages_though_it_still_answers(scene: Scene) -> None:
    await scene.turn()
    ages, weights = [], []
    for turns in range(1, 6):
        scene.new_runs(but=(UKMO,))
        stored = await scene.turn(TURN + 6 * HOUR * turns)  # at once: the model did answer
        ages.append(int(stored["age_h"][-1]))
        weights.append(float(stored["weight"][-1]))
        assert not stored["from_before"].any() and (stored["age_h"][:-1] == 0).all()
    assert ages == [6, 12, 18, 24, 30]
    np.testing.assert_allclose(weights, [1, 1, 2 / 3, 1 / 3, 0], atol=1e-5)


async def test_after_midnight_a_silent_model_is_read_at_the_same_hours(scene: Scene) -> None:
    first = await scene.turn()
    scene.new_runs()
    silence(scene, GEM)
    later = await scene.turn(TURN + 18 * HOUR, after_s=shadow.PATIENCE_S)
    i = tm.MODELS.index(GEM)
    np.testing.assert_array_equal(later["model_tenths"][i][:, :144], first["model_tenths"][i][:, 24:])
    assert (later["model_tenths"][i][:, 144:] == shadow.UNKNOWN).all() and later["first_hour_utc"] == MIDNIGHT + 86400


async def test_only_what_is_missing_is_asked_again(scene: Scene) -> None:
    silence(scene, IFS)
    silence(scene, AIFS, "empty")
    for attempt in range(2):
        await scene.too_soon(TURN, 60 + 301 * attempt, f"{IFS}, {AIFS}")
    assert [request.url.params["models"] for request in scene.provider.requests] == [*SOURCES, IFS, AIFS]


async def test_without_any_model_there_is_no_file(scene: Scene) -> None:
    for source in SOURCES:
        silence(scene, source)
    await scene.too_soon(TURN, 60, MF)
    await scene.too_soon(TURN, shadow.PATIENCE_S + 400, MF)
    for collector in (scene.french, scene.world):  # nor does what serves the weather count these failures
        assert collector.circuit_state is CircuitState.CLOSED and collector.consecutive_failures == 0


MALFORMED: dict[str, Any] = {
    "no hours": {"time": None, dm.VARIABLE: None},
    "a word for a value": {"time": [MIDNIGHT], dm.VARIABLE: ["cold"]},
    "no temperature of this world": {"time": [MIDNIGHT], dm.VARIABLE: [9999.0]},
}


@pytest.mark.parametrize("how", MALFORMED)
async def test_an_answer_that_makes_no_sense_costs_its_own_model_only(scene: Scene, how: str) -> None:
    said = [place | {"hourly": MALFORMED[how]} for place in scene.said[GFS]]
    usual = scene.answer
    scene.provider.answer = lambda asked: httpx.Response(200, json=said) if asked.url.params["models"] == GFS else usual(asked)
    stored = await scene.turn(after_s=shadow.PATIENCE_S)
    assert stored["weight"].tolist() == [source != GFS for source in tm.MODELS]


@pytest.mark.parametrize("other", ["stations", "models", "cut short"])
async def test_a_file_of_another_list_or_cut_short_is_not_read(scene: Scene, other: str) -> None:
    stored = await scene.turn()
    if other == "cut short":
        scene.files.path(TURN).write_bytes(b"")
    else:
        name = {"stations": "station", "models": "models"}[other]
        scene.files.write(TURN, **(stored | {name: stored[name][::-1]}))
    silence(scene, GEM)
    later = await scene.turn(TURN + 6 * HOUR, after_s=shadow.PATIENCE_S)
    assert not later["from_before"].any() and later["weight"].tolist() == [source != GEM for source in tm.MODELS]


async def test_another_list_of_models_still_reads_what_is_served(scene: Scene) -> None:
    models = (IFS, GFS, ICON, AIFS)
    scene.pilot = shadow.TemperatureMeanPilot(scene.french, scene.world, scene.files, models)
    stored = await scene.turn()
    assert stored["models"].tolist() == list(models) and np.isfinite(degrees(stored, "served_tenths")[:, 11:]).all()
    assert [request.url.params["models"] for request in scene.provider.requests] == [*models, MF, BEST]


# ------------------------------------------------------------------------------------------------ what is served


@pytest.mark.parametrize("elevation", [20.0, 900.0])
async def test_the_served_value_is_the_one_of_the_point_route(sim_clock: SimClock, tmp_path: Path, elevation: float) -> None:
    """The same hours given to ``/v1/point`` and to the shadow: the same curve, below 500 m, where Open-Meteo takes over, and above."""
    service, _gateway, _public = _service(tmp_path, elevation)
    curve = (await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=False)).temp_hourly
    midnight = BASE_UTC // 86400 * 86400
    first = (BASE_UTC - midnight) // HOUR
    own = _open_meteo_hourly_payload(base_utc=BASE_UTC, past_hours=24, forecast_hours=HOURLY_ASKED_HOURS)["hourly"]["temperature_2m"][24:]
    french = np.full(shadow.HOURS_KEPT, np.nan)
    french[first : first + len(own)] = own
    served = shadow.served_of(french, np.full(shadow.HOURS_KEPT, 25.0), elevation, midnight, BASE_UTC)
    told = curve.temp_c[: shadow.HOURS_KEPT - first]
    np.testing.assert_allclose(served[first:], np.array(told, float), atol=1e-9)
    assert np.isnan(served[:first]).all() and len(set(told)) > 10


@pytest.mark.parametrize("known, served_h", [(50, range(0, 50)), (20, range(0, 20))])
def test_where_the_models_of_meteo_france_have_no_value_the_served_curve_has_none_before_open_meteo_is_alone(known: int, served_h: range) -> None:
    """As ``with_later_temperatures`` does: an hour of the passage that Météo-France does not know stays unknown, then Open-Meteo is alone."""
    french = np.where(np.arange(shadow.HOURS_KEPT) < known, 10.0, np.nan)
    served = shadow.served_of(french, np.full(shadow.HOURS_KEPT, 12.0), 100.0, MIDNIGHT, MIDNIGHT)
    assert np.isfinite(served[served_h]).all() and np.isnan(served[known:54]).all() and (served[54:] == 12.0).all()


async def test_what_a_turn_stores_as_served_goes_by_the_height_of_each_station(scene: Scene) -> None:
    """Below 500 m Open-Meteo takes over after 48 hours; at 871 m Météo-France goes on to 72."""
    scene.change(BEST, lambda _h, _c: 30.0)
    served = degrees(await scene.turn(), "served_tenths")
    assert (served[0, 11 + 54 : 11 + 72] == 30).all() and (served[1, 11 + 48 : 11 + 72] < 25).all()


@pytest.mark.parametrize("silent", [MF, BEST])
async def test_without_one_of_the_two_that_are_served_the_served_value_is_unknown(scene: Scene, silent: str) -> None:
    scene.said[silent] = 503
    stored = await scene.turn(after_s=shadow.PATIENCE_S)
    assert np.isnan(degrees(stored, "served_tenths")).all() and np.isfinite(degrees(stored, "mean_hundredths")[:, 11:80]).all()


async def test_a_model_comes_back_by_the_hours_that_passed_not_by_the_turns_that_ran(scene: Scene) -> None:
    i, answered = tm.MODELS.index(GEM), scene.said[GEM]
    scene.said[GEM] = 503
    assert (await scene.turn(after_s=shadow.PATIENCE_S))["weight"][i] == 0
    scene.said[GEM] = answered
    scene.new_runs()
    stored = await scene.turn(TURN + 12 * HOUR)  # the turn between the two did not run
    np.testing.assert_allclose(stored["weight"][i], 2 / 3, atol=1e-5)


async def test_a_turn_moves_nothing_of_what_is_served(scene: Scene, tmp_path: Path) -> None:
    """The whole answer of a point, to the last field, with a turn worked out through the very collectors that serve it, and without."""
    answers = []
    for name, with_a_turn in (("off", False), ("on", True)):
        (tmp_path / name).mkdir()
        scene.clock.now = 0.0
        service, _gateway, _public = _service(tmp_path / name, 20.0)
        if with_a_turn:
            gateway, public = service.meteofrance_weather, service.open_meteo
            assert gateway is not None and public.self_hosted
            pilot = shadow.TemperatureMeanPilot(gateway, public, scene.files)
            answers_of_the_stations = [(slice(0, 50), tuple(json.dumps(scene.said[source]).encode() for source in SOURCES))]
            pilot.store(TURN, TURN, scene.model, answers_of_the_stations, 0.0)
            scene.clock.now = TURN + 6 * HOUR + 60 - SimClock.EPOCH
            with pytest.raises(ValueError):  # its servers have nothing for the stations: a turn that fails
                await pilot.check()
            scene.clock.now = 0.0
        point = await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=False)
        answers.append(point.model_dump_json(exclude={"generated_at_utc", "server_utc"}))
    assert answers[0] == answers[1] and '"temp_hourly":{' in answers[0]


def test_nothing_that_serves_reads_it() -> None:
    """Only ``app/main.py`` names the shadow, to start it, and no route does. The calculation has one reader more, which asks the models itself
    (ADR 0129), and the range reads the models with it (ADR 0135): what the shadow stores is read by nothing that serves."""

    def readers(pattern: str) -> set[str]:
        files = {path.relative_to(ROOT / "app").as_posix(): path.read_text(encoding="utf-8") for path in (ROOT / "app").rglob("*.py")}
        return {name for name, text in files.items() if re.search(pattern, text)}

    calculation, in_shadow, served = (f"services/temperature_mean{part}.py" for part in ("", "_shadow", "_served"))
    assert readers(r"temperature_mean_shadow|temperature-mean") == {"main.py", calculation, in_shadow}
    assert readers(r"import temperature_mean\b|services\.temperature_mean\b") == {"main.py", in_shadow, served}
    assert readers(r"temperature_mean_served") == {"services/aggregator.py", "services/temperature_range.py"}
    source = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    assert not re.search(r"temperature_mean", source.split("app = FastAPI(", 1)[1])  # where the routes are


def test_an_instance_that_never_heard_of_it_does_not_load_it_and_the_routes_are_the_same() -> None:
    code = (
        "import sys, json, hashlib, app.main as m; print(json.dumps([[n for n in sys.modules if 'temperature_mean_shadow' in n], "
        "m.temperature_mean_pilot is None, hashlib.sha256(json.dumps(m.app.openapi(), sort_keys=True).encode()).hexdigest()]))"
    )
    env = {name: value for name, value in os.environ.items() if name != shadow.ENV_FLAG}
    turned_on = env | {shadow.ENV_FLAG: "1", "VIGIE_METEO_GATEWAY_URL": "http://gateway.test", "VIGIE_OPEN_METEO_FORECAST_URL": "http://world.test/v1/forecast"}
    running = [subprocess.Popen([sys.executable, "-c", code], env=each, stdout=subprocess.PIPE, text=True) for each in (env, turned_on)]
    off, on = (json.loads(each.communicate(timeout=120)[0].strip().splitlines()[-1]) for each in running)
    assert off[:2] == [[], True] and on[0] and on[1] is False
    assert off[2] == on[2]


def test_it_is_off_by_default_and_needs_both_servers(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    assert main.temperature_mean_pilot is None and main._make_temperature_mean_pilot() is None
    monkeypatch.setenv(shadow.ENV_FLAG, "0")
    assert main._make_temperature_mean_pilot() is None and "is missing" not in caplog.text
    monkeypatch.setenv(shadow.ENV_FLAG, "1")
    french = MeteoFranceWeatherCollector("http://gateway.test")
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    ours = OpenMeteoCollector()
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL")
    for gateway, world, there in ((None, ours, False), (french, OpenMeteoCollector(), False), (french, ours, True)):
        monkeypatch.setattr(main.aggregator, "meteofrance_weather", gateway)
        monkeypatch.setattr(main.aggregator, "open_meteo", world)
        caplog.clear()
        pilot = main._make_temperature_mean_pilot()  # built, not started: nothing is read
        assert (pilot is not None) == there and ("is missing" in caplog.text) != there
    monkeypatch.setenv(tm.ENV_MODELS, "ecmwf_ifs")
    assert main._make_temperature_mean_pilot() is None and "names 1 models" in caplog.text  # the application starts all the same


async def test_the_application_starts_and_stops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []

    class Pilot:
        def start(self) -> None:
            said.append("start")

        async def stop(self) -> None:
            said.append("stop")

    monkeypatch.setattr(main, "temperature_mean_pilot", Pilot())
    with TestClient(main.app):
        assert said == ["start"]
    assert said == ["start", "stop"]
