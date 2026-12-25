"""The lowest temperature of the next days, worked out in shadow (ADR 0116): the numbers, the turns, and that nobody sees it.

No test touches the network. The answers are real ones of 2026-12-24 (``tests/fixtures/daily_minimum``).
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.collectors import open_meteo_hosts
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import DEFAULT_OPEN_METEO_FORECAST_URL, OpenMeteoCollector
from app.services import daily_minimum as dm
from app.services import daily_minimum_shadow as shadow
from app.services import read_ahead, station_turns
from app.services.shadow_files import ShadowFiles
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "daily_minimum"
FRENCH = json.loads((FIXTURES / "french.json").read_text(encoding="utf-8"))
WORLD = json.loads((FIXTURES / "world.json").read_text(encoding="utf-8"))
WORLD_NAMES = [f"temperature_2m_{model}" for model in dm.WORLD]


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


TURN = utc("2026-12-24T21:00")


# ------------------------------------------------------------------------------------------------ the numbers


def test_the_minima_are_those_of_the_learning() -> None:
    with np.load(FIXTURES / "reference.npz", allow_pickle=False) as z:
        x, expected = z["inputs"], z["expected"]
    model = dm.load()
    assert x.shape[::2] == (len(dm.DAYS_AHEAD), len(dm.NAMES)) and expected.shape == x.shape[:2]
    for k, ahead in enumerate(dm.DAYS_AHEAD):
        np.testing.assert_allclose(dm.minima(x[k], ahead, model)[1], expected[k], atol=2e-3)


def test_one_number_missing_and_there_is_no_minimum() -> None:
    model = dm.load()
    with np.load(FIXTURES / "reference.npz", allow_pickle=False) as z:
        x = z["inputs"][0][: len(dm.NAMES)].copy()
    np.fill_diagonal(x[1:], np.nan)
    for minimum in dm.minima(x, 1, model):
        assert np.isfinite(minimum[0]) and np.isnan(minimum[1:]).all()


def test_the_places_are_the_ones_of_the_file() -> None:
    places = dm.load().places
    count = len(places.station)
    assert count > 200 and len(set(places.station.tolist())) == count and places.told.shape == (count, len(dm.PLACE))
    assert ((places.lat > 41) & (places.lat < 51.5) & (places.lon > -5.5) & (places.lon < 10)).all()
    assert np.isfinite(places.told).all() and (places.told[:, 0] == places.alt_m / 1000).all()


def test_the_place_is_told_as_in_the_learning(tmp_path: Path) -> None:
    told = dm.tell(*(np.array([value]) for value in (1250.0, np.e - 1, 40.0, -300.0, 220.0)))
    np.testing.assert_allclose(told, [[1.25, 1.0, 0.4, -3.0, 2.2]])  # kilometres, log(1 + kilometres), hundreds of metres
    with np.load(dm.MODEL_FILE, allow_pickle=False) as z:
        columns = {name: z[name] for name in z.files}
    for i, name in enumerate(("alt_m", "sea_km", "above_2km_m", "above_10km_m", "rough_10km_m")):  # each column read for itself
        other = tmp_path / f"{name}.npz"
        np.savez(other, **{**columns, name: columns[name] + 100})
        moved = dm.load.__wrapped__(other).places.told != dm.load().places.told
        assert moved[:, i].all() and moved.sum() == len(moved), name


def test_each_number_of_the_models_goes_in_its_own_column() -> None:
    places = dataclasses.replace(dm.load().places, told=np.zeros((1, len(dm.PLACE))))
    by_model = [np.array([[100.0 * m + q] for q in range(len(dm.QUANTITIES))]) for m in range(len(dm.MODELS))]
    x = dm.inputs(by_model, places)[0]
    assert dm.NAMES[1] == "highest:ecmwf_ifs" and dm.NAMES[4] == "lowest:meteofrance_seamless" and dm.NAMES[8] == "height_km"
    for m, model in enumerate(dm.MODELS):
        for q, what in enumerate(dm.QUANTITIES):
            assert x[dm.NAMES.index(f"{what}:{model}")] == 100 * m + q


def test_a_file_learned_on_other_numbers_is_refused(tmp_path: Path) -> None:
    np.savez(tmp_path / "other.npz", names=np.array([*dm.NAMES[1:], dm.NAMES[0]]))
    with pytest.raises(ValueError, match="other numbers"):
        dm.load.__wrapped__(tmp_path / "other.npz")


@pytest.mark.parametrize(
    ("now", "ahead", "first", "hours"),
    [
        ("2026-12-24T21:00", 1, "2026-12-24T23:00", 24),
        ("2026-12-24T23:30", 1, "2026-12-25T23:00", 24),  # already the 25th in Paris
        ("2027-07-14T03:00", 3, "2027-07-16T22:00", 24),
        ("2027-03-26T09:00", 2, "2027-03-27T23:00", 23),
        ("2026-10-24T09:00", 1, "2026-10-24T22:00", 25),
    ],
)
def test_the_day_is_the_one_of_paris(now: str, ahead: int, first: str, hours: int) -> None:
    assert dm.day_of(utc(now), ahead) == (utc(first), utc(first) + 3600 * hours)


def test_the_hours_of_a_day_are_read_from_a_real_answer() -> None:
    at, hours = dm.hours_of(WORLD, 2, WORLD_NAMES)
    assert hours.shape == (3, 2, 96) and at[0] == utc("2026-12-24T00:00")
    first, last = dm.day_of(TURN, 1)
    told = dm.quantities(at, hours[0], first, last)
    hourly = WORLD[1]["hourly"]["temperature_2m_ecmwf_ifs"][23:47]  # the second place, on 25 December: from 23 UTC to 22 UTC
    assert told[0, 1] == max(hourly) and told[1, 1] == min(hourly)


def test_an_hour_without_a_value_leaves_the_day_empty() -> None:
    at = utc("2026-12-24T00:00") + 3600 * np.arange(72)
    first, last = utc("2026-12-24T23:00"), utc("2026-12-25T23:00")
    temperature = np.ones((4, 72))
    for place, hour in enumerate((22, 23, 46, 47)):  # the hour before the day, its first, its last, the one after
        temperature[place, hour] = np.nan
    told = dm.quantities(at, temperature, first, last)
    np.testing.assert_array_equal(np.isnan(told), [[False, True, True, False]] * 2)
    assert np.isnan(dm.quantities(at[:46], temperature[:, :46], first, last)).all()  # the day is not whole in the answer


@pytest.mark.parametrize(
    "change",
    [
        lambda items: items.pop(),
        lambda items: items[1].pop("hourly"),
        lambda items: items[1]["hourly"]["time"].pop(),
        lambda items: [item["hourly"]["time"].__setitem__(5, 0) for item in items],
        lambda items: items[1]["hourly"].pop("temperature_2m"),
        lambda items: items[0]["hourly"]["temperature_2m"].pop(),
        lambda items: items[0]["hourly"].update(temperature_2m=[1.0]),
        lambda items: items[0]["hourly_units"].update(temperature_2m="°F"),
    ],
)
def test_an_answer_that_is_not_what_was_asked_is_refused(change: Callable[[list[Any]], Any]) -> None:
    items = copy.deepcopy(FRENCH)
    change(items)
    with pytest.raises(ValueError):
        dm.hours_of(items, 2, ["temperature_2m"])


# ------------------------------------------------------------------------------------------------ the turns


def at_clock(clock: SimClock, epoch: float) -> None:
    clock.now = epoch - SimClock.EPOCH


class Scene:
    """The pilot at the two places of the recorded answers, with the real trees."""

    def __init__(self, clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        whole = dm.load()
        count, self.told = len(FRENCH), whole.places.told[:2]
        lat, lon = np.array([48.5495, 44.5657]), np.array([7.6403, 6.5023])  # vie-privee-ok: the stations of Strasbourg-Entzheim and Embrun
        places = dm.Places(np.array(["one", "two"]), lat, lon, np.array([150.0, 871.0]), self.told)
        assert count == len(places.lat)
        self.model = dataclasses.replace(whole, places=places)
        monkeypatch.setattr(dm, "load", lambda: self.model)
        monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
        self.answers: dict[str, Any] = {"gateway.test": FRENCH, "world.test": WORLD}
        self.provider = Provider(answer=lambda request: self.answer(request))
        self.files = ShadowFiles(tmp_path / "daily-minimum-shadow", shadow.KEEP_DAYS)
        self.pilot = self.another()
        self.clock = clock
        at_clock(clock, TURN + 60)

    def another(self) -> shadow.DailyMinimumPilot:
        client = self.provider.client()
        return shadow.DailyMinimumPilot(MeteoFranceWeatherCollector("http://gateway.test", http_client=client), OpenMeteoCollector(client), self.files)

    def answer(self, request: httpx.Request) -> httpx.Response:
        said = self.answers[request.url.host]  # the public API is not one of them
        return said if isinstance(said, httpx.Response) else httpx.Response(200, json=said)

    def stored(self, turn: int = TURN) -> dict[str, np.ndarray]:
        with np.load(self.files.path(turn), allow_pickle=False) as z:
            return {name: z[name] for name in z.files}


@pytest.fixture
def scene(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Scene:
    return Scene(sim_clock, monkeypatch, tmp_path)


async def test_a_turn_stores_what_the_models_say_and_the_minimum(scene: Scene) -> None:
    assert await scene.pilot.check()
    stored = scene.stored()
    assert set(stored) == {"read_utc", "station", "day_utc", "weather", "line", "minimum", "seconds"}
    assert stored["read_utc"] == TURN + 60 and stored["station"].tolist() == ["one", "two"]
    assert stored["day_utc"].tolist() == [list(dm.day_of(TURN, ahead)) for ahead in (1, 2, 3)]
    assert stored["weather"].shape == (3, 2, len(dm.WEATHER)) and stored["line"].shape == stored["minimum"].shape == (3, 2)
    # Each number under its own name: those of each model on 26 December at the first place.
    for model in dm.MODELS:
        hourly = FRENCH[0]["hourly"]["temperature_2m"] if model == dm.FRENCH else WORLD[0]["hourly"][f"temperature_2m_{model}"]
        for what, value in (("highest", max(hourly[47:71])), ("lowest", min(hourly[47:71]))):
            assert stored["weather"][1, 0, dm.NAMES.index(f"{what}:{model}")] == pytest.approx(value, abs=1e-3), (what, model)
    for k, ahead in enumerate(dm.DAYS_AHEAD):
        x = np.concatenate([np.round(stored["weather"][k].astype(np.float64), 2), scene.told], axis=1)
        line, minimum = dm.minima(x, ahead, scene.model)
        np.testing.assert_allclose(stored["line"][k], line, atol=1e-4)
        np.testing.assert_allclose(stored["minimum"][k], minimum, atol=1e-4)
    assert np.isfinite(stored["minimum"]).all()


async def test_the_two_servers_are_asked_for_the_places_at_their_height(scene: Scene) -> None:
    await scene.pilot.check()
    french, world = scene.provider.requests
    assert french.url.host == "gateway.test" and french.url.path == "/v1/forecast" and french.url.params["models"] == "meteofrance_seamless"
    assert world.url.host == "world.test" and world.url.params["models"] == "ecmwf_ifs,ncep_gfs013,dwd_icon_eu"
    for request in (french, world):
        asked = request.url.params
        assert asked["elevation"] == "150,871"
        assert (asked["latitude"], asked["longitude"]) == ("48.5495,44.5657", "7.6403,6.5023")  # vie-privee-ok: the same two stations
        assert (asked["hourly"], asked["timezone"], asked["timeformat"], asked["forecast_days"]) == ("temperature_2m", "GMT", "unixtime", "4")


async def test_the_places_are_asked_by_parts(scene: Scene, monkeypatch: pytest.MonkeyPatch) -> None:
    await scene.pilot.check()
    whole = scene.stored()
    scene.files.path(TURN).unlink()
    monkeypatch.setattr(station_turns, "PLACES_A_REQUEST", 1)

    def one(request: httpx.Request) -> httpx.Response:
        said = scene.answers[request.url.host]
        return httpx.Response(200, json=said[["48.5495", "44.5657"].index(request.url.params["latitude"])])  # an object, not a list

    monkeypatch.setattr(scene, "answer", one)
    assert await scene.another().check()
    assert scene.provider.count == 2 + 4
    for name in ("weather", "line", "minimum"):
        np.testing.assert_array_equal(scene.stored()[name], whole[name])


async def test_four_turns_a_day_each_once(scene: Scene) -> None:
    done = []
    for minute in range(0, 24 * 60, 10):
        at_clock(scene.clock, utc("2026-12-24T00:00") + 60 * minute)
        if station_turns.turn_of(scene.clock.time(), shadow.TURNS_UTC) is not None and await scene.pilot.check():
            done.append(minute / 60)
    assert done == [3, 9, 15, 21]
    assert len(list(scene.files.directory.rglob("*.npz"))) == 4


async def test_a_turn_read_late_keeps_its_own_days(scene: Scene) -> None:
    turn = utc("2027-07-14T21:00")
    for host, answer in (("gateway.test", FRENCH), ("world.test", WORLD)):
        scene.answers[host] = copy.deepcopy(answer)
        for item in scene.answers[host]:
            item["hourly"]["time"] = [utc("2027-07-14T00:00") + 3600 * hour for hour in range(96)]
    at_clock(scene.clock, turn + 5400)  # already the 15th in Paris
    assert await scene.pilot.check()
    stored = scene.stored(turn)
    assert stored["day_utc"][0].tolist() == [utc("2027-07-14T22:00"), utc("2027-07-15T22:00")] and np.isfinite(stored["minimum"]).all()


async def test_the_files_are_kept_a_season(scene: Scene, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIGIE_DB_PATH", str(tmp_path / "vigie.db"))
    files = shadow.DailyMinimumPilot(scene.pilot.french, scene.pilot.world).files
    assert files.directory == tmp_path / "daily-minimum-shadow" and files.keep_days == 120


async def test_it_changes_nothing_for_the_visitors(scene: Scene) -> None:
    """The shadow reads through the visitors' own collector: after its failures, their next read still goes to the instance."""
    world = scene.pilot.world

    async def visitor() -> str:
        said = await open_meteo_hosts.get_open_meteo(world, scene.provider.client(), world.BASE_URL, DEFAULT_OPEN_METEO_FORECAST_URL, {"visitor": "1"})
        return said.request.url.host

    await scene.pilot.check()
    use = world.self_hosted_use()
    assert use is not None and use.calls == 1 and use.missing_vars == {} and use.public_fallbacks == 0
    scene.files.path(TURN).unlink()

    ask = scene.answer
    for failure in (httpx.ReadTimeout, httpx.ConnectError) * 3:

        def fail(request: httpx.Request, failure: type[httpx.TransportError] = failure) -> httpx.Response:
            if request.url.host == "world.test":
                raise failure("no answer", request=request)
            return ask(request)

        scene.answer = fail  # type: ignore[method-assign]
        with pytest.raises(failure):
            await shadow.DailyMinimumPilot(scene.pilot.french, world, scene.files).check()
        assert not open_meteo_hosts._HOST_PAUSED_UNTIL and not open_meteo_hosts._HOST_LATE_IN_A_ROW and not world.self_hosted_late_in_a_row
        scene.answer = ask  # type: ignore[method-assign]
        assert await visitor() == "world.test"


@pytest.mark.parametrize("by", ["this collector", "another one"])
async def test_nothing_is_asked_while_the_visitors_leave_the_instance_aside(scene: Scene, by: str) -> None:
    world, until = scene.pilot.world, scene.clock.monotonic() + 15
    if by == "this collector":
        world.self_hosted_paused_until[world.BASE_URL] = until
    else:
        open_meteo_hosts._HOST_PAUSED_UNTIL["http://world.test"] = until
    with pytest.raises(ConnectionError, match="left aside"):
        await scene.pilot.check()
    assert [request.url.host for request in scene.provider.requests] == ["gateway.test"]


async def test_it_waits_for_its_turn_among_the_reads_of_the_instance(scene: Scene, monkeypatch: pytest.MonkeyPatch) -> None:
    guarded, guard = [], open_meteo_hosts._host_concurrency_guard

    def seen(host: str) -> Any:
        guarded.append(host)
        return guard(host)

    monkeypatch.setattr(open_meteo_hosts, "_host_concurrency_guard", seen)
    assert await scene.pilot.check() and guarded == ["http://world.test"]


async def test_a_turn_already_written_is_not_worked_out_again_after_a_restart(scene: Scene) -> None:
    await scene.pilot.check()
    calls = scene.provider.count
    again = scene.another()
    assert not await again.check() and not await again.check() and scene.provider.count == calls


async def test_a_failure_is_tried_again_for_two_hours_then_left(scene: Scene) -> None:
    scene.answers["world.test"] = httpx.Response(503)
    with pytest.raises(httpx.HTTPStatusError):
        await scene.pilot.check()
    calls = scene.provider.count
    assert not await scene.pilot.check() and scene.provider.count == calls  # not before five minutes
    scene.clock.advance(read_ahead.RETRY_S)
    with pytest.raises(httpx.HTTPStatusError):
        await scene.pilot.check()
    at_clock(scene.clock, TURN + station_turns.LATE_S)
    assert not await scene.pilot.check() and not scene.files.directory.exists()  # no file: nothing is known
    at_clock(scene.clock, TURN + station_turns.LATE_S - 1)
    scene.answers["world.test"] = WORLD
    assert await scene.pilot.check() and scene.files.path(TURN).exists()


async def test_the_public_api_is_never_asked(scene: Scene, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = copy.deepcopy(WORLD)
    for item in empty:
        for name in WORLD_NAMES:
            item["hourly"][name] = [None] * 96
    elsewhere = httpx.Response(302, headers={"Location": DEFAULT_OPEN_METEO_FORECAST_URL})
    for said in (httpx.Response(503), elsewhere, empty):
        scene.answers["world.test"] = said
        with pytest.raises((httpx.HTTPStatusError, ValueError)):
            await scene.another().check()
    assert {request.url.host for request in scene.provider.requests} == {"gateway.test", "world.test"}
    calls = scene.provider.count
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", DEFAULT_OPEN_METEO_FORECAST_URL)
    with pytest.raises(ValueError, match="no Open-Meteo of our own"):
        await OpenMeteoCollector(scene.provider.client()).hours_of_places({})
    assert scene.provider.count == calls and not scene.files.directory.exists()


async def test_an_answer_of_yesterday_is_refused(scene: Scene) -> None:
    scene.answers["gateway.test"] = httpx.Response(200, json=FRENCH, headers={"X-Cache-Status": "stale"})
    with pytest.raises(ValueError, match="expired cache"):
        await scene.pilot.check()
    assert not scene.files.directory.exists()


async def test_a_model_missing_at_one_place_leaves_that_place_empty(scene: Scene) -> None:
    holed = copy.deepcopy(WORLD)
    holed[0]["hourly"]["temperature_2m_dwd_icon_eu"][50] = None  # 26 December
    scene.answers["world.test"] = holed
    assert await scene.pilot.check()
    stored = scene.stored()
    np.testing.assert_array_equal(np.isnan(stored["minimum"]), [[False, False], [True, False], [False, False]])
    assert np.isnan(stored["weather"][1, 0, dm.NAMES.index("lowest:dwd_icon_eu")]) and stored["weather"][1, 0, 0] == max(
        np.float32(FRENCH[0]["hourly"]["temperature_2m"][47:71])
    )


async def test_an_error_is_said_once_under_its_own_name(scene: Scene, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    scene.answers["world.test"] = httpx.Response(503)
    turns, sleep = [], asyncio.sleep

    async def pause(seconds: float) -> None:
        if seconds != read_ahead.CHECK_EVERY_S:  # the simulated servers take their time
            return await sleep(seconds)
        turns.append(scene.clock.time())
        scene.clock.advance(read_ahead.RETRY_S)
        if len(turns) == 3:
            raise EOFError

    monkeypatch.setattr(asyncio, "sleep", pause)
    with pytest.raises(EOFError):
        await scene.pilot._loop()
    said = [record.getMessage() for record in caplog.records if "in shadow" in record.getMessage()]
    assert scene.provider.count == 6 and len(said) == 1 and said[0].startswith("daily minimum, in shadow: the forecast of the four models was not read (")


# ------------------------------------------------------------------------------------------------ the application


def test_it_is_off_by_default_and_needs_both_servers(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    assert main.daily_minimum_pilot is None and main._make_daily_minimum_pilot() is None
    monkeypatch.setenv(shadow.ENV_FLAG, "0")
    assert main._make_daily_minimum_pilot() is None and "is missing" not in caplog.text
    monkeypatch.setenv(shadow.ENV_FLAG, "1")
    french = MeteoFranceWeatherCollector("http://gateway.test")
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    ours = OpenMeteoCollector()
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL")
    for gateway, world, there in ((None, ours, False), (french, OpenMeteoCollector(), False), (french, ours, True)):
        monkeypatch.setattr(main.aggregator, "meteofrance_weather", gateway)
        monkeypatch.setattr(main.aggregator, "open_meteo", world)
        caplog.clear()
        pilot = main._make_daily_minimum_pilot()  # built, not started: nothing is read
        assert (pilot is not None) == there and ("is missing" in caplog.text) != there


async def test_the_application_starts_and_stops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []

    class Pilot:
        def start(self) -> None:
            said.append("start")

        async def stop(self) -> None:
            said.append("stop")

    monkeypatch.setattr(main, "daily_minimum_pilot", Pilot())
    with TestClient(main.app):
        assert said == ["start"]
    assert said == ["start", "stop"]
