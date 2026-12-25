"""The rain of the next days as the mean of several models, worked out in shadow (ADR 0121): the sums, what the mean is made of, the turns.

No test touches the network. The answers are real ones of 2026-12-25 (``tests/fixtures/rain_mean``). How the stations are asked, turn after turn,
is the same code as for the daily minimum, and is tested in ``tests/test_daily_minimum.py``.
"""

from __future__ import annotations

import copy
import dataclasses
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.services import daily_minimum as dm
from app.services import daily_minimum_shadow, station_turns
from app.services import rain_mean_shadow as shadow
from app.services.shadow_files import ShadowFiles
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "rain_mean"
FRENCH, WORLD, SHARE = (json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8")) for name in ("french", "world", "chance"))
STATIONS = ("67124001", "05007003")


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


TURN = utc("2026-12-25T16:00")
MIDNIGHT = utc("2026-12-25T00:00")


def series(place: int, model: str) -> list[float]:
    return FRENCH[place]["hourly"]["precipitation"] if model == dm.FRENCH else WORLD[place]["hourly"][f"precipitation_{model}"]


class Scene:
    """The pilot at the two stations of the recorded answers."""

    def __init__(self, clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        whole = dm.load()
        rows = [whole.places.station.tolist().index(station) for station in STATIONS]
        columns = {field.name: getattr(whole.places, field.name)[rows] for field in dataclasses.fields(dm.Places)}
        self.model = dataclasses.replace(whole, places=dm.Places(**columns))
        monkeypatch.setattr(dm, "load", lambda: self.model)
        monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
        self.french, self.world, self.share = (copy.deepcopy(said) for said in (FRENCH, WORLD, SHARE))
        self.provider = Provider(answer=self.answer)
        self.files = ShadowFiles(tmp_path / "rain-mean-shadow", shadow.KEEP_DAYS)
        client = self.provider.client()
        self.pilot = shadow.RainMeanPilot(MeteoFranceWeatherCollector("http://gateway.test", http_client=client), OpenMeteoCollector(client), self.files)
        self.clock = clock
        clock.now = TURN + 60 - SimClock.EPOCH

    def answer(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host in {"gateway.test", "world.test"}  # the public API is not one of them
        if request.url.host == "gateway.test":
            return httpx.Response(200, json=self.french)
        return httpx.Response(200, json=self.share if request.url.params["hourly"] == "precipitation_probability" else self.world)

    async def stored(self) -> dict[str, np.ndarray]:
        assert await self.pilot.check()
        with np.load(self.files.path(TURN), allow_pickle=False) as z:
            return {name: z[name] for name in z.files}


@pytest.fixture
def scene(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Scene:
    return Scene(sim_clock, monkeypatch, tmp_path)


# ------------------------------------------------------------------------------------------------ the numbers


def test_an_hour_of_rain_is_the_one_that_ends_at_its_label() -> None:
    at = MIDNIGHT + 3600 * np.arange(72)
    rain = np.arange(72.0)[None]  # the value of an hour is its number
    day = shadow.hours_of_day(at, rain, MIDNIGHT + 86400)
    assert day.shape == (1, 8, 3) and day[0, 0].tolist() == [25, 26, 27] and day[0, -1].tolist() == [46, 47, 48]
    assert np.isnan(shadow.hours_of_day(at, rain, MIDNIGHT + 2 * 86400)).all()  # its last hour, the midnight after, is not in the answer


@pytest.mark.parametrize(
    ("ahead", "models"),
    [
        (1, ["meteofrance_seamless", "ecmwf_ifs", "ncep_gfs013", "dwd_icon_eu"]),
        (3, ["meteofrance_seamless", "ecmwf_ifs", "ncep_gfs013", "dwd_icon_eu"]),
        (4, ["ecmwf_ifs", "ncep_gfs013"]),
        (5, ["ecmwf_ifs", "ncep_gfs013"]),
    ],
)
def test_what_the_mean_of_each_day_is_made_of(ahead: int, models: list[str]) -> None:
    rain = 10.0 ** np.arange(len(shadow.MODELS))[:, None]
    assert shadow.mean_of(rain, ahead)[0] == pytest.approx(sum(10.0 ** shadow.MODELS.index(model) for model in models) / len(models))
    for i, model in enumerate(shadow.MODELS):
        holed = rain.copy()
        holed[i] = np.nan
        assert np.isnan(shadow.mean_of(holed, ahead)[0]) == (model in models), model


# ------------------------------------------------------------------------------------------------ a turn


async def test_a_turn_stores_each_model_the_mean_and_the_share(scene: Scene) -> None:
    stored = await scene.stored()
    assert set(stored) == {"read_utc", "station", "day_utc", "models", "rain_mm", "mean_mm", "chance_pct", "seconds"}
    assert stored["read_utc"] == TURN + 60 and stored["station"].tolist() == list(STATIONS)
    assert stored["day_utc"].tolist() == [MIDNIGHT + 86400 * ahead for ahead in (1, 2, 3, 4, 5)]
    assert stored["models"].tolist() == ["meteofrance_seamless", "ecmwf_ifs", "ncep_gfs013", "dwd_icon_eu", "best_match"]
    assert stored["rain_mm"].shape == (5, 5, 2, 8) and stored["mean_mm"].shape == stored["chance_pct"].shape == (5, 2, 8)
    # Worked out again by hand, each three hours of each day under its own model and place.
    rained = 0
    for k, ahead in enumerate((1, 2, 3, 4, 5)):
        for place in range(2):
            for step in range(8):
                first = 24 * ahead + 3 * step + 1  # the hour that ends one hour after the start of the step
                said = {}
                for i, model in enumerate(stored["models"].tolist()):
                    hours = series(place, model)[first : first + 3]
                    said[model] = np.nan if None in hours else sum(hours)
                    np.testing.assert_allclose(stored["rain_mm"][i, k, place, step], said[model], atol=1e-4)
                of = ["ecmwf_ifs", "ncep_gfs013"] + (["meteofrance_seamless", "dwd_icon_eu"] if ahead <= 3 else [])
                np.testing.assert_allclose(stored["mean_mm"][k, place, step], np.mean([said[model] for model in of]), atol=1e-4)
                assert stored["chance_pct"][k, place, step] == SHARE[place]["hourly"]["precipitation_probability"][first + 2]
                rained += stored["mean_mm"][k, place, step] > 0.2
    assert rained > 5 and np.isfinite(stored["mean_mm"]).all()  # the recorded days are not dry


async def test_what_is_asked_of_the_two_servers(scene: Scene) -> None:
    await scene.stored()
    french, world, share = (request.url for request in scene.provider.requests)
    assert french.host == "gateway.test" and world.host == share.host == "world.test"
    assert [url.params["models"] for url in (french, world, share)] == ["meteofrance_seamless", "ecmwf_ifs,ncep_gfs013,dwd_icon_eu,best_match", "ecmwf_ifs025"]
    assert [url.params["hourly"] for url in (french, world, share)] == ["precipitation", "precipitation", "precipitation_probability"]
    assert {(url.params["timezone"], url.params["timeformat"], url.params["forecast_days"]) for url in (french, world, share)} == {("GMT", "unixtime", "7")}


async def test_a_model_missing_for_an_hour_leaves_those_three_hours_without_a_mean(scene: Scene) -> None:
    scene.world[1]["hourly"]["precipitation_dwd_icon_eu"][24 * 2 + 5] = None  # the second step of the second day
    scene.world[0]["hourly"]["precipitation_best_match"][24 + 1] = None  # not in the mean
    stored = await scene.stored()
    assert np.argwhere(np.isnan(stored["mean_mm"])).tolist() == [[1, 1, 1]]
    assert np.isnan(stored["rain_mm"][4, 0, 0, 0]) and np.isfinite(stored["chance_pct"]).all()


async def test_without_the_share_there_is_no_file(scene: Scene) -> None:
    for item in scene.share:
        item["hourly_units"]["precipitation_probability"] = "mm"
    with pytest.raises(ValueError, match="precipitation_probability is not in %"):
        await scene.pilot.check()
    assert not scene.files.directory.exists()


@pytest.mark.parametrize(
    ("answer", "series_name"),
    [
        ("french", "precipitation"),  # the mean of the last two days does without it
        ("world", "precipitation_dwd_icon_eu"),  # the same
        ("world", "precipitation_ecmwf_ifs"),
        ("world", "precipitation_ncep_gfs013"),
        ("world", "precipitation_best_match"),  # what the mean is compared with
        ("share", "precipitation_probability"),
    ],
)
async def test_a_model_that_says_nothing_leaves_no_file_and_is_asked_again(scene: Scene, answer: str, series_name: str) -> None:
    whole = copy.deepcopy(getattr(scene, answer))
    for item in getattr(scene, answer):
        item["hourly"][series_name] = [None] * 168
    with pytest.raises(ValueError, match="says nothing"):
        await scene.pilot.check()
    assert not scene.files.directory.exists()
    setattr(scene, answer, whole)
    scene.clock.now += 301
    assert np.isfinite((await scene.stored())["mean_mm"]).all()


async def test_a_turn_read_after_midnight_keeps_its_own_days(scene: Scene) -> None:
    turn = utc("2026-12-25T22:00")
    scene.clock.now = utc("2026-12-25T23:59:50") - SimClock.EPOCH
    ask = scene.pilot.ask

    async def slow(*args: object) -> tuple[bytes, ...]:
        scene.clock.now += 30
        return await ask(*args)  # type: ignore[arg-type]

    scene.pilot.ask = slow  # type: ignore[method-assign]
    assert await scene.pilot.check()
    with np.load(scene.files.path(turn), allow_pickle=False) as z:
        assert z["day_utc"].tolist() == [MIDNIGHT + 86400 * ahead for ahead in (1, 2, 3, 4, 5)] and np.isfinite(z["mean_mm"]).all()


def test_its_turns_are_not_those_of_the_daily_minimum() -> None:
    def turns(hours: tuple[int, ...]) -> list[int]:
        return [minute for minute in range(0, 24 * 60) if station_turns.turn_of(MIDNIGHT + 60 * minute, hours) == MIDNIGHT + 60 * minute]

    assert turns(shadow.TURNS_UTC) == [240, 600, 960, 1320]
    assert not set(turns(shadow.TURNS_UTC)) & set(turns(daily_minimum_shadow.TURNS_UTC))


async def test_the_files_are_kept_a_year(scene: Scene, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIGIE_DB_PATH", str(tmp_path / "vigie.db"))
    files = shadow.RainMeanPilot(scene.pilot.french, scene.pilot.world).files
    assert files.directory == tmp_path / "rain-mean-shadow" and files.keep_days >= 366


# ------------------------------------------------------------------------------------------------ the application


def test_it_is_off_by_default_and_needs_both_servers(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    assert main.rain_mean_pilot is None and main._make_rain_mean_pilot() is None
    monkeypatch.setenv(shadow.ENV_FLAG, "0")
    assert main._make_rain_mean_pilot() is None and "is missing" not in caplog.text
    monkeypatch.setenv(shadow.ENV_FLAG, "1")
    french = MeteoFranceWeatherCollector("http://gateway.test")
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    ours = OpenMeteoCollector()
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL")
    for gateway, world, there in ((None, ours, False), (french, OpenMeteoCollector(), False), (french, ours, True)):
        monkeypatch.setattr(main.aggregator, "meteofrance_weather", gateway)
        monkeypatch.setattr(main.aggregator, "open_meteo", world)
        caplog.clear()
        pilot = main._make_rain_mean_pilot()  # built, not started: nothing is read
        assert (pilot is not None) == there and ("is missing" in caplog.text) != there


async def test_the_application_starts_and_stops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []

    class Pilot:
        def start(self) -> None:
            said.append("start")

        async def stop(self) -> None:
            said.append("stop")

    monkeypatch.setattr(main, "rain_mean_pilot", Pilot())
    with TestClient(main.app):
        assert said == ["start"]
    assert said == ["start", "stop"]
