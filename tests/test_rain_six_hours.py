"""The learned rain from 90 minutes to 6 hours (ADR 0118): its trees against scikit-learn, what they are told, the hours of AROME, the rest of the runs, its switch.

No test touches the network. ``reference-six-hours.npz`` holds what the learning's own library says (``tests/fixtures/rain_model/README.md``).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
import numpy as np
import pytest

import app.main as main
from app.collectors import dwd_rain_forecast as dwd
from app.collectors import meteofrance_rain_field as field
from app.collectors.base import CircuitState, CollectorUnavailableError
from app.collectors.budget import BudgetExhaustedError
from app.collectors.map_frames import RunMissingError
from app.collectors.meteofrance_obs import MeteoFranceObsCollector
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.services import forecasts_ahead as ahead
from app.services import hourly_ahead as ha
from app.services import rain_forecasts as rf
from app.services import rain_model as rm
from app.services import rain_shadow as rs
from app.services import rain_six_hours as r6
from app.services import read_ahead
from tests.helpers import SimClock
from tests.test_rain_field import RainWcs, at_1310, collector
from tests.test_rain_forecasts import RUN, Models, even, message, models, server, totals, utc  # noqa: F401 (fixtures)
from tests.test_rain_shadow import EPOCH, FIXTURES, KEY, Scene, ground, points, reference, scene  # noqa: F401 (fixtures)

HOUR = EPOCH // 3600 * 3600
NOON = utc("2026-12-24T12:00")  # AROME has a run every three hours, 0, 3, 6... UTC
NEW = {"chances_six_hours", "forecast_six_hours", "six_hours_run", "six_hours_german", "six_hours_hourly_run", "seconds_six_hours"}


# ------------------------------------------------------------------------------------------------ the calculation


def test_the_chances_are_those_of_the_learning() -> None:
    trees = rm.load_model(r6.MODEL_FILE, r6.ANSWERS)
    with np.load(FIXTURES / "rain_model" / "reference-six-hours.npz", allow_pickle=False) as z:
        for answer in r6.ANSWERS:
            x, expected = z[f"inputs_{answer}"], z[f"expected_{answer}"]
            assert x.shape[1] == {"90-120": 122, "300-360": 56}.get(answer, 123) and np.isnan(x).any() and trees[answer].feature.max() < x.shape[1]
            np.testing.assert_allclose(trees[answer].probability(x), expected, atol=1e-6)
            assert expected.max() > 0.6 > 0.05 > expected.min(), answer  # rain and no rain


def test_the_inputs_are_in_their_order() -> None:
    """Every number tells where it comes from: 1,000 for the first calculation, 2,000 and 3,000 for the two models close by, 4,000 and more for the windows."""
    x = 1000 + np.arange(rm.INPUTS, dtype=np.float32)[None]
    near = [base + np.arange(16, dtype=np.float32)[None] for base in (2000, 3000)]
    far = np.stack([4000 + 1000 * model + 10 * np.arange(6)[:, None] + np.arange(4) for model in range(3)])[None].astype(np.float32)
    for window in range(5):
        got = r6.inputs(x, np.array([[0.5, 0.9, 0.1, 0.0]]), 5400, near, far, window)[0]
        assert got[:6].tolist() == [1047, 1048, 1049, 1050, 1056, 90]  # the hour, the day of the year, the altitude, the age in minutes
        here = [[4000 + 1000 * model + 10 * window + k for k in range(4)] for model in range(3)]
        assert got[6:18].tolist() == sum(here, [])
        before = [2009, 3009] if window == 0 else [4000 + 1000 * model + 10 * (window - 1) + 1 for model in range(3)]  # the mean over 10 km each time
        end = 18 + len(before)
        assert got[18:end].tolist() == before
        assert got[end : end + 3].tolist() == [4000 + 1000 * model + 10 * (window + 1) + 1 for model in range(3)]
        assert got[end + 3 : end + 35].tolist() == [*range(2000, 2016), *range(3000, 3016)]
        assert got[end + 35 : -4].tolist() == [1000 + k for k in range(rm.INPUTS) if k not in (47, 48, 49, 50, 56)]
        np.testing.assert_allclose(got[-4:], [0, np.log(9), -np.log(9), np.log(0.001 / 0.999)], rtol=1e-5)


def test_the_mean_before_the_first_window_is_the_one_from_60_to_90_minutes() -> None:
    around = rf.Around(np.array([46.5]), np.array([2.0]))
    near = rf.forecast_inputs(around, rf.Forecast(RUN, np.stack([even(k + 1) for k in range(16)])), RUN + 3600, 1)
    assert near[0, r6.LAST_HALF_HOUR] == 9 + 10  # the quarters of an hour that start 60 and 75 minutes after the image


def test_a_window_its_run_does_not_hold_whole_is_left_empty() -> None:
    around = rf.Around(np.array([46.5]), np.array([2.0]))
    rain = r6.read(around, rf.Forecast(RUN, np.stack([even(k + 1) for k in range(24)])), RUN + 3600, 1)
    assert rain.shape == (1, 6, 4) and rain.dtype == np.float32
    assert rain[0, :, 0].tolist()[:4] == [11 + 12, 13 + 14 + 15 + 16, 17 + 18 + 19 + 20, 21 + 22 + 23 + 24]  # AROME-PI stops 5 hours after this image
    assert np.isnan(rain[0, 4:]).all()
    assert np.isnan(r6.read(around, None, RUN, 1)).all()
    by_hour = r6.read(around, rf.Forecast(RUN, np.stack([even(k + 1) for k in range(9)]), 3600), RUN + 5400, 1)
    np.testing.assert_allclose(by_hour[0, :, 1], [4 / 2, 4 / 2 + 5 / 2, 5 / 2 + 6 / 2, 6 / 2 + 7 / 2, 7 / 2 + 8 / 2, 8 / 2 + 9 / 2])


def test_the_forecast_to_compare_with_goes_on_with_the_hours() -> None:
    far = np.full((1, 3, 6, 4), np.nan)
    far[0, 0, :3, 0], far[0, 1, :, 0], far[0, 2, :, 0] = 1.0, 2.0, 3.0
    assert r6.forecast_shown(far).tolist() == [[1, 1, 1, 3, 3]]
    assert rs._as_tenths(np.array([0.0, 0.26, 25.4, 90.0, np.nan])).tolist() == [0, 3, 254, 254, 255]


# ------------------------------------------------------------------------------------------------ the hours of AROME


def arome(run: int, hour: int, mm: float | np.ndarray = 1.0) -> field.RainGrid:
    """The rain of the ``hour``-th hour of a run on the grid of the forecast rain map."""
    start = datetime.fromtimestamp(run, tz=timezone.utc)
    values = np.broadcast_to(np.asarray(mm, np.float64), (717, 1121))
    return field.make_grid(start, start + timedelta(hours=hour), "tp", values, 55.4, 37.5, -12.0, 16.0)


def test_an_hour_of_arome_is_brought_to_the_blocks() -> None:
    np.testing.assert_allclose(ha.blocks_of_arome(arome(RUN, 5, 2.5)), 2.5, rtol=1e-6)
    wet = np.zeros((717, 1121))
    wet[round((55.4 - 48.85) / 0.025), round((2.35 + 12) / 0.025)] = 8.0  # one point of the grid, in Paris; the first row is the northern one
    blocks = ha.blocks_of_arome(arome(RUN, 5, wet))
    row, column = np.unravel_index(blocks.argmax(), blocks.shape)
    assert abs(rf.SOUTH + 0.04 * row - 48.85) <= 0.02 and abs(rf.WEST + 0.04 * column - 2.35) <= 0.02
    np.testing.assert_allclose(blocks.sum() * 0.04**2, 8.0 * 0.025**2, rtol=1e-5)  # not a drop is lost
    wet[:, : round((2.0 + 12) / 0.025)] = np.nan  # nothing west of 2 degrees east
    known = np.isfinite(ha.blocks_of_arome(arome(RUN, 5, wet)))
    east = rf.WEST + 0.04 * np.arange(rf.SHAPE[1])
    assert not known[:, east < 1.96].any() and known[:, east > 2.02].all()


def test_a_grid_that_does_not_cover_the_blocks_says_nothing_there() -> None:
    start = datetime.fromtimestamp(RUN, tz=timezone.utc)
    small = field.make_grid(start, start + timedelta(hours=1), "tp", np.ones((81, 81)), 47.0, 45.0, 1.0, 3.0)
    known = np.isfinite(ha.blocks_of_arome(small))
    assert 0.9 * 2 * 2 < known.sum() * 0.04**2 < 1.1 * 2 * 2


class RainMap:
    """The hours over France of the collector of the map; the rain of an hour is its rank, and a run may be late, whole or not."""

    def __init__(self, clock: SimClock) -> None:
        self.clock = clock
        self.after: dict[int, float] = {}  # run -> seconds after which its hours are there (3 h 40 by default)
        self.up_to: dict[int, int] = {}  # run -> the last hour published
        self.failure: Optional[Exception] = None
        self.asked: list[tuple[float, int, int]] = []  # when, the run, the hour

    def redact(self, text: str) -> str:
        return text

    async def hour_over_france(self, run: datetime, valid: datetime) -> field.RainGrid:
        start = int(run.timestamp())
        hour = (int(valid.timestamp()) - start) // 3600
        self.asked.append((self.clock.time(), start, hour))
        if self.failure is not None:
            raise self.failure
        if self.clock.time() < start + self.after.get(start, 13200) or hour > self.up_to.get(start, 99):
            raise RunMissingError(f"run {start} lacks {hour}")
        return arome(start, hour, hour)


async def turned_hours(hours: ha.HourlyAhead, clock: SimClock, start: float, end: float, step: float = read_ahead.CHECK_EVERY_S) -> list[str]:
    """Every turn from ``start`` to ``end``; what was raised."""
    clock.now, raised = start - SimClock.EPOCH, []
    while clock.time() < end:
        try:
            await hours.check()
        except Exception as error:
            raised.append(f"{type(error).__name__}: {error}")
        clock.advance(step)
    return raised


async def test_only_the_hours_the_images_need_are_asked_and_once(sim_clock: SimClock) -> None:
    rain_map = RainMap(sim_clock)
    hours = ha.HourlyAhead(rain_map)  # type: ignore[arg-type]
    day = utc("2026-12-24T00:00")
    await turned_hours(hours, sim_clock, day, day + 6 * 3600)  # after a start, an older run serves until the first one of the day
    rain_map.asked.clear()
    images = []
    clock_at = day + 6 * 3600
    while clock_at < day + 30 * 3600:
        assert not [error for error in await turned_hours(hours, sim_clock, clock_at, clock_at + 300) if "lacks" not in error]
        found = hours.at(int(clock_at) - 300)
        assert found is not None  # no image without its hours, whatever the time of the day
        images.append((clock_at - 300 - found[0]) / 3600)
        clock_at += 300
    assert 3.5 < min(images) < 3.8 and 6.4 < max(images) < 6.8  # the age of the run at the image, in hours
    served = [(run, hour) for at, run, hour in rain_map.asked if at >= run + 13200]
    assert len(served) == len(set(served)) and 85 <= len(served) <= 95  # about eleven hours a run, none twice
    early = [run for at, run, _ in rain_map.asked if at < run + 13200]
    assert max(early.count(run) for run in set(early)) == 1  # from three hours and a half on, every ten minutes
    assert len(rain_map.asked) <= 105
    assert len(hours._kept) <= 18


async def test_an_image_has_the_hours_of_one_run(sim_clock: SimClock) -> None:
    rain_map = RainMap(sim_clock)
    hours = ha.HourlyAhead(rain_map)  # type: ignore[arg-type]
    assert hours.at(NOON) is None
    image = NOON + 4 * 3600 + 300
    await turned_hours(hours, sim_clock, image, image + 30)
    found = hours.at(image)
    assert found is not None
    run, forecast = found
    assert (run, forecast.run, forecast.step_s) == (NOON, NOON + 5 * 3600, 3600)
    assert forecast.quarters[:, 0, 0].tolist() == [6, 7, 8, 9, 10, 11, 12]
    assert all(forecast.between(image + a, image + b) is not None for a, b in r6.READ)
    assert hours.at(image + 3 * 3600) is None


async def test_the_run_before_serves_until_the_next_one_is_whole(sim_clock: SimClock) -> None:
    rain_map = RainMap(sim_clock)
    hours = ha.HourlyAhead(rain_map)  # type: ignore[arg-type]
    newer = NOON + 3 * 3600
    rain_map.up_to[newer] = 8  # its first hours only
    assert await turned_hours(hours, sim_clock, NOON + 4 * 3600, newer + 4 * 3600) == []  # said by nobody: an older run serves
    image = newer + 4 * 3600 - 300
    assert (newer, newer + 8 * 3600) in hours._kept and hours.at(image) is not None and hours.at(image)[0] == NOON  # type: ignore[index]
    del rain_map.up_to[newer]
    rain_map.asked.clear()
    await turned_hours(hours, sim_clock, newer + 4 * 3600, newer + 4 * 3600 + 330)
    assert hours.at(image)[0] == newer and {run for run, _ in hours._kept} == {newer}  # type: ignore[index]
    assert [hour for _, run, hour in rain_map.asked if run == newer] == [9, 10, 11, 12]  # what was read before is not asked again


async def test_a_portal_that_fails_is_asked_every_ten_minutes(sim_clock: SimClock) -> None:
    rain_map = RainMap(sim_clock)
    rain_map.failure = httpx.ConnectTimeout("")
    hours = ha.HourlyAhead(rain_map)  # type: ignore[arg-type]
    start = NOON + 4 * 3600
    raised = await turned_hours(hours, sim_clock, start, start + 2 * 3600)
    assert len(raised) == len(rain_map.asked) and {hours.at(start), hours.at(start + 3600)} == {None}
    tries = [round((at - start) / 60) for at, run, _ in rain_map.asked if run == NOON]
    assert len(tries) == 12 and set(np.diff(tries).tolist()) == {10}  # as the map does: read again soon after the portal is back
    rain_map.failure = BudgetExhaustedError("full")
    rain_map.asked.clear()
    hours._failed.clear()
    await turned_hours(hours, sim_clock, start + 7200, start + 7200 + 90)
    assert len(rain_map.asked) == 3 and not hours._failed  # nothing was sent: no failure of the portal


async def test_an_hour_goes_through_the_collector_of_the_map_without_touching_it(sim_clock: SimClock) -> None:
    at_1310(sim_clock)
    wcs = RainWcs(missing_runs={("france", "2026-11-22T12.00.00Z")})
    rain_map = collector(wcs)
    run = datetime(2026, 11, 22, 9, tzinfo=timezone.utc)
    grid = await rain_map.hour_over_france(run, run + timedelta(hours=6))
    assert (grid.run, grid.valid) == (run, run + timedelta(hours=6)) and wcs.asked == [("france", "2026-11-22T09.00.00Z", "2026-11-22T15:00:00Z")]
    assert np.isfinite(ha.blocks_of_arome(grid)).any()
    with pytest.raises(RunMissingError):
        await rain_map.hour_over_france(run + timedelta(hours=3), run + timedelta(hours=6))
    assert not rain_map._frames and not rain_map._missing_runs and rain_map.last_asked_utc is None
    assert (rain_map.reads_total, rain_map.failures_total) == (2, 0)
    wcs.failing_levels = {"france"}
    for _ in range(5):
        with pytest.raises(httpx.HTTPStatusError):
            await rain_map.hour_over_france(run, run + timedelta(hours=6))
    assert (rain_map.failures_total, rain_map.consecutive_failures, rain_map.circuit_state) == (5, 0, CircuitState.CLOSED)
    for _ in range(rain_map.failure_threshold):  # the map found the portal down
        rain_map._note_failure("HTTP 500", "field")
    wcs.asked.clear()
    with pytest.raises(CollectorUnavailableError):
        await rain_map.hour_over_france(run, run + timedelta(hours=6))
    assert wcs.asked == []
    sim_clock.advance(rain_map.recovery_timeout_seconds + 1)
    with pytest.raises(httpx.HTTPStatusError):  # the try the circuit waited for
        await rain_map.hour_over_france(run, run + timedelta(hours=6))
    assert rain_map.circuit_state == CircuitState.OPEN and len(wcs.asked) == 1  # a portal still down is still said to be


# ------------------------------------------------------------------------------------------------ the rest of the runs


async def test_the_rest_of_a_german_run_goes_on_from_its_first_hours(totals: dict[str, bytes]) -> None:  # noqa: F811
    provider = server(totals)
    german = dwd.DwdRainForecastCollector(provider.client())
    whole = await german.run(RUN, 16)
    provider.requests.clear()
    rest = await german.run(RUN, 16, after=10)
    assert [str(request.url) for request in provider.requests] == [dwd.file_url(RUN, 15 * k) for k in range(10, 17)]  # what had fallen by then, then the rest
    assert rest.run == RUN + 10 * 900
    np.testing.assert_array_equal(rest.quarters, whole.quarters[10:])


async def test_the_rest_needs_room_in_the_quota_for_all_its_files(sim_clock: SimClock) -> None:
    provider = server({})
    german = dwd.DwdRainForecastCollector(provider.client())
    (limit,) = german.budget.status(sim_clock.now).limits  # type: ignore[union-attr]
    assert german.budget.try_spend(limit.budget - 22, sim_clock.now)
    with pytest.raises(CollectorUnavailableError, match="does not fit"):
        await german.run(RUN, 38, after=16)  # 22 quarters of an hour are 23 files
    assert provider.requests == []


class Further(Models):
    """The two models with the rest of their runs; the rain of a quarter of an hour is its rank, and the rest may be late."""

    def __init__(self, clock: SimClock) -> None:
        super().__init__(clock)
        self.rest_after = {ahead.FRENCH: 0, ahead.GERMAN: 0}  # seconds from the start of the run
        self.reads: list[tuple[float, str, int, int]] = []  # when, the model, the run, the first quarter of an hour asked

    def _held(self, model: str, run: int, first: int) -> bool:
        return first == 1 or self.clock.time() >= run + self.rest_after[model]

    async def forecast_step(self, run: int, step: int) -> Any:
        if step in (1, ahead.QUARTERS + 1):
            self.reads.append((self.clock.time(), ahead.FRENCH, run, step))
        if not self._held(ahead.FRENCH, run, 1 if step <= ahead.QUARTERS else step):
            raise httpx.HTTPError("404")
        return await super().forecast_step(run, step)

    async def run(self, run: int, quarters: int, after: int = 0) -> rf.Forecast:
        self.reads.append((self.clock.time(), ahead.GERMAN, run, after + 1))
        if not self._held(ahead.GERMAN, run, after + 1):
            self.requests_total += 2
            raise CollectorUnavailableError("404")
        if not after:
            return await super().run(run, quarters)
        self.requests_total += quarters - after + 1
        return rf.Forecast(run + 900 * after, np.stack([even(k) for k in range(after + 1, quarters + 1)]).astype(np.float32))


async def turned(forecasts: ahead.ForecastsAhead, clock: SimClock, start: str, end: str) -> None:
    clock.now = utc(start) - SimClock.EPOCH
    while clock.time() < utc(end):
        try:
            await forecasts.check()
        except (httpx.HTTPError, CollectorUnavailableError):
            pass
        clock.advance(read_ahead.CHECK_EVERY_S)


async def test_the_rest_is_read_once_after_the_first_hours(sim_clock: SimClock) -> None:
    source = Further(sim_clock)
    forecasts = ahead.ForecastsAhead(source, source, further=True)  # type: ignore[arg-type]
    await turned(forecasts, sim_clock, "2026-12-24T12:39", "2026-12-24T14:39")
    of_13 = [(at - RUN, model, first) for at, model, run, first in source.reads if run == RUN]
    assert [(model, first) for _, model, first in of_13] == [(ahead.FRENCH, 1), (ahead.GERMAN, 1), (ahead.FRENCH, 17), (ahead.GERMAN, 17)]
    assert of_13[0][0] == ahead.READY_S and of_13[-1][0] - of_13[0][0] == 3 * read_ahead.CHECK_EVERY_S
    runs = forecasts.at(RUN + 5400, further=True)
    assert runs is not None and runs.german is not None and (runs.french.run, runs.german.run) == (RUN, RUN)
    assert runs.french.quarters.shape == (24, *rf.SHAPE) and runs.german.quarters.shape == (38, *rf.SHAPE)
    np.testing.assert_allclose(runs.french.quarters[:, 5, 5], np.arange(1, 25) / 10, atol=1e-3)  # one after the other, none twice
    assert runs.german.quarters[16:, 5, 5].tolist() == list(range(17, 39))
    # The oldest image a run serves still has its last window in the German one.
    assert runs.german.between(RUN + ahead.OLDEST_S + r6.READ[-1][0], RUN + ahead.OLDEST_S + r6.HORIZON_S) is not None


async def test_a_rest_that_does_not_come_takes_nothing_from_the_first_hours(sim_clock: SimClock) -> None:
    source = Further(sim_clock)
    source.rest_after = {ahead.FRENCH: 0, ahead.GERMAN: 55 * 60}
    forecasts = ahead.ForecastsAhead(source, source, further=True)  # type: ignore[arg-type]
    await turned(forecasts, sim_clock, "2026-12-24T12:39", "2026-12-24T13:52")
    image = RUN + 45 * 60
    now, further = forecasts.at(image), forecasts.at(image, further=True)
    assert now is not None and now.run == RUN and now.german is not None and len(now.german.quarters) == 16
    assert further is not None and further.run == RUN - 3600 and further.german is not None  # the run before, which has all of it
    await turned(forecasts, sim_clock, "2026-12-24T13:52", "2026-12-24T14:00")
    further = forecasts.at(image, further=True)
    assert further is not None and further.run == RUN and further.german is not None
    tries = [(at - RUN) / 60 for at, model, run, first in source.reads if (model, run, first) == (ahead.GERMAN, RUN, 17)]
    assert np.diff(tries).tolist() == [5] * (len(tries) - 1) and len(tries) >= 3  # the file before the rest is no reason to wait longer


async def test_nothing_of_the_rest_is_read_when_it_is_off(sim_clock: SimClock) -> None:
    source = Further(sim_clock)
    forecasts = ahead.ForecastsAhead(source, source)  # type: ignore[arg-type]
    await turned(forecasts, sim_clock, "2026-12-24T12:39", "2026-12-24T14:39")
    assert {first for *_, first in source.reads} == {1}
    assert forecasts.at(RUN + 5400) is not None and forecasts.at(RUN + 5400, further=True) is None


# ------------------------------------------------------------------------------------------------ in shadow


def long(run: int, model: str, mm: float) -> tuple[str, rf.Forecast]:
    return model, rf.Forecast(run, np.full((ahead.FURTHER[model], *rf.SHAPE), mm, np.float32))


def hourly(run: int, mm: float) -> ha.HourlyAhead:
    hours = ha.HourlyAhead(None)  # type: ignore[arg-type]
    hours._kept = {(run, run + 3600 * hour): even(mm) for hour in range(1, 15)}
    return hours


async def play(scene: Scene, hours: Optional[ha.HourlyAhead], *kept: tuple[str, rf.Forecast]) -> dict[str, np.ndarray]:  # noqa: F811
    """The file of the image ``EPOCH``, with these runs in memory."""
    scene.pilot.hourly = hours
    scene.pilot.forecasts = ahead.ForecastsAhead(Models(scene.clock), Models(scene.clock))  # type: ignore[arg-type]
    scene.pilot.forecasts._kept.update({(model, forecast.run): forecast for model, forecast in kept})
    scene.pilot._done, scene.pilot._inputs = 0, None
    scene.files.path(EPOCH).unlink(missing_ok=True)
    assert EPOCH in await scene.play(EPOCH - 1800, EPOCH + 330)
    with np.load(scene.files.path(EPOCH), allow_pickle=False) as z:
        return {name: z[name] for name in z.files}


async def test_the_six_hours_go_beside_the_others(scene: Scene, reference: dict[str, np.ndarray]) -> None:  # noqa: F811
    run, slow = HOUR - 3600, HOUR - 4 * 3600
    stored = await play(scene, hourly(slow, 1.2), long(run, ahead.FRENCH, 0.4), long(run, ahead.GERMAN, 0.2))
    assert NEW <= set(stored) and {"chances", "chances_forecasts"} <= set(stored)
    at = points(reference)
    x = rm.inputs(at, reference["radar"], scene.seen, ground(reference))
    assert x is not None
    around, n = rf.Around(at.lat, at.lon), len(at.lat)
    given = [long(run, model, mm)[1] for model, mm in ((ahead.FRENCH, 0.4), (ahead.GERMAN, 0.2))]
    near = [rf.forecast_inputs(around, forecast, EPOCH, n) for forecast in given]
    by_hour = rf.Forecast(slow, np.full((14, *rf.SHAPE), 1.2), 3600)
    far = np.stack([r6.read(around, forecast, EPOCH, n) for forecast in (*given, by_hour)], axis=1)
    expected = r6.probabilities(x, rm.probabilities(x), EPOCH - run, near, far)
    assert stored["chances_six_hours"].shape == (265, 5) and stored["chances_six_hours"].dtype == np.uint8
    # The package of the scene rounds its measures: the chances worked out from them move a little (see test_rain_forecasts.py).
    np.testing.assert_allclose(stored["chances_six_hours"] / rs.PROBABILITY_SCALE, expected, atol=0.03)
    assert (int(stored["six_hours_run"]), bool(stored["six_hours_german"]), int(stored["six_hours_hourly_run"])) == (run, True, slow)
    # AROME-PI until 6 hours after its run, 5 hours or less after the image; AROME after it: 1.2 mm in the last hour.
    shown = [0.8, 1.6, 1.6, 1.6, 1.2] if EPOCH == HOUR else [0.8, 1.6, 1.6, 1.2, 1.2]
    np.testing.assert_allclose(stored["forecast_six_hours"].max(axis=0), np.array(shown) * 10, atol=1)


async def test_what_the_models_forecast_changes_the_chances(scene: Scene) -> None:  # noqa: F811
    run = HOUR - 3600
    wet = await play(scene, hourly(HOUR - 4 * 3600, 2.0), long(run, ahead.FRENCH, 0.5), long(run, ahead.GERMAN, 0.5))
    dry = await play(scene, hourly(HOUR - 4 * 3600, 0.0), long(run, ahead.FRENCH, 0.0), long(run, ahead.GERMAN, 0.0))
    assert (wet["chances"] == dry["chances"]).all()
    assert (wet["chances_six_hours"].mean(axis=0) > dry["chances_six_hours"].mean(axis=0) + 40).all()  # twenty points of chance at each window


async def test_what_is_missing_is_said_in_the_file(scene: Scene) -> None:  # noqa: F811
    run = HOUR - 3600
    alone = await play(scene, ha.HourlyAhead(None), long(run, ahead.FRENCH, 0.5))  # after a start, outside the German model
    assert int(alone["six_hours_hourly_run"]) == 0 and not alone["six_hours_german"]
    assert (alone["forecast_six_hours"][:, -1] == 255).all() and (alone["forecast_six_hours"][:, 0] == 10).all()
    first_hours = await play(scene, hourly(HOUR - 4 * 3600, 2.0), (ahead.FRENCH, rf.Forecast(run, np.full((16, *rf.SHAPE), 0.5, np.float32))))
    assert "chances_forecasts" in first_hours and not NEW & set(first_hours)  # its rest was not read: nothing stands in for it


async def test_nothing_is_added_and_nothing_changes_when_it_is_off(scene: Scene) -> None:  # noqa: F811
    run = HOUR - 3600
    runs = long(run, ahead.FRENCH, 0.5), long(run, ahead.GERMAN, 0.2)
    on, off = await play(scene, hourly(HOUR - 4 * 3600, 2.0), *runs), await play(scene, None, *runs)
    assert set(on) - set(off) == NEW and not set(off) - set(on)
    for name in ("chances", "chances_forecasts"):
        np.testing.assert_array_equal(on[name], off[name])


async def test_a_failure_costs_nothing_to_the_others(  # noqa: F811
    scene: Scene, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture  # noqa: F811
) -> None:
    def broken(*_: Any) -> np.ndarray:
        raise ValueError("no trees")

    monkeypatch.setattr(r6, "probabilities", broken)
    stored = await play(scene, hourly(HOUR - 4 * 3600, 2.0), long(HOUR - 3600, ahead.FRENCH, 0.5))
    assert "chances_forecasts" in stored and not NEW & set(stored) and "the six hours were left out" in caplog.text


# ------------------------------------------------------------------------------------------------ the application


def test_it_needs_its_own_switch_the_forecasts_and_the_rain_map(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(main.aggregator, "_attached", list(main.aggregator._attached))
    monkeypatch.setattr(main.aggregator, "meteofrance_obs", MeteoFranceObsCollector(KEY))
    monkeypatch.setattr(main.aggregator, "meteofrance_radar", MeteoFranceRadarCollector("http://gateway.test"))
    rain_map = field.MeteoFranceRainFieldCollector("R" * 40)
    monkeypatch.setattr(main.aggregator, "meteofrance_rain_field", rain_map)

    def pilot(*on: str) -> Any:
        for flag in (rs.ENV_FLAG, rs.ALOFT_FLAG, rs.FORECASTS_FLAG, rs.TOGETHER_FLAG, rs.SIX_HOURS_FLAG):
            monkeypatch.setenv(flag, str(int(flag in on)))
        return main._make_rain_shadow_pilot()

    assert pilot(rs.FORECASTS_FLAG, rs.SIX_HOURS_FLAG) is None  # nothing without the first one
    off = pilot(rs.ENV_FLAG, rs.FORECASTS_FLAG)
    assert off.hourly is None and not off.forecasts.further  # off by default
    assert pilot(rs.ENV_FLAG, rs.SIX_HOURS_FLAG).hourly is None
    assert "VIGIE_RAIN_SIX_HOURS_SHADOW does nothing without" in caplog.text
    on = pilot(rs.ENV_FLAG, rs.FORECASTS_FLAG, rs.SIX_HOURS_FLAG)
    assert on.forecasts.further and on.hourly is not None and on.hourly.rain_map is rain_map
    monkeypatch.setattr(main.aggregator, "meteofrance_rain_field", None)
    without_map = pilot(rs.ENV_FLAG, rs.FORECASTS_FLAG, rs.SIX_HOURS_FLAG)
    assert without_map.hourly is None and not without_map.forecasts.further
