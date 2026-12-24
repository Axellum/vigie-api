"""The learned rain told of two rain forecasts (ADR 0115): the numbers, the DWD's files, the runs read ahead, the third calculation.

No test touches the network. The files of the DWD are a real one (``tests/fixtures/dwd_rain_forecast``) given other steps and other values.
"""

from __future__ import annotations

import base64
import gzip
import zlib
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.collectors import dwd_rain_forecast as dwd
from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_obs import MeteoFranceObsCollector
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.services import forecasts_ahead as ahead
from app.services import gfs_ahead, read_ahead
from app.services import rain_forecasts as rf
from app.services import rain_model as rm
from app.services import rain_shadow as rs
from tests.helpers import Provider, SimClock
from tests.test_rain_aloft import Source as Sky
from tests.test_rain_aloft import aloft  # noqa: F401 (fixture)
from tests.test_rain_shadow import EPOCH, KEY, Scene, ground, points, reference, scene  # noqa: F401 (fixtures)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REAL_FILE = gzip.decompress((FIXTURES / "dwd_rain_forecast" / "20261224T13-PT000H00M.grib2.gz").read_bytes())


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


RUN = utc("2026-12-24T13:00")


# ------------------------------------------------------------------------------------------------ the numbers


def test_the_chances_are_those_of_the_learning() -> None:
    with np.load(FIXTURES / "rain_model" / "reference-forecasts.npz", allow_pickle=False) as z:
        x, expected = z["inputs"], z["expected_chances"]
    assert x.shape[1] == len(rf.NAMES) == 37 and np.isnan(x).any()
    np.testing.assert_allclose(rm.probabilities(x, rf.MODEL_FILE, rf.ANSWERS), expected, atol=1e-6)


def even(mm: float) -> np.ndarray:
    return np.full(rf.SHAPE, mm)


def test_the_rain_between_two_moments_cuts_the_quarters_of_an_hour() -> None:
    forecast = rf.Forecast(RUN, np.stack([even(mm) for mm in (1, 2, 4, 8)]))
    for first, last, mm in ((0, 60, 15), (15, 45, 6), (5, 20, 2 / 3 + 2 / 3), (52, 60, 8 * 8 / 15), (10, 12, 2 / 15)):
        rain = forecast.between(RUN + 60 * first, RUN + 60 * last)
        assert rain is not None
        np.testing.assert_allclose(rain, mm, err_msg=f"{first} to {last}")
    assert forecast.between(RUN - 60, RUN + 60) is None and forecast.between(RUN + 1800, RUN + 3660) is None  # not all in the run
    drizzle = rf.Forecast(RUN, np.stack([even(0.049), even(0.05)])).between(RUN, RUN + 1800)
    assert drizzle is not None and np.allclose(drizzle, 0.05)
    with pytest.raises(ValueError, match="unexpected blocks"):
        rf.Forecast(RUN, np.zeros((4, 10, 10)))


def test_the_rain_is_read_around_the_point_and_nowhere_else() -> None:
    lat, lon = np.array([rf.SOUTH + 100 * 0.04, rf.SOUTH + 100 * 0.04]), np.array([rf.WEST + 200 * 0.04, rf.WEST + 206 * 0.04])
    around = rf.Around(lat, lon)
    blocks = even(0.0)
    blocks[100, 200] = 9.0  # the block the first point is in; the second one is 18 km east of it
    here, beside = around.read(blocks)
    km = np.hypot(0.04 * rm.KM_PER_DEG * np.arange(-8, 9)[:, None], 0.04 * rm.KM_PER_DEG_EAST * np.arange(-12, 13)[None, :])
    assert (km <= 3).sum() == 1 and (km <= 10).sum() > 10
    np.testing.assert_allclose(here, [9, 9 / (km <= 10).sum(), 9 / (km <= 30).sum(), 9])
    np.testing.assert_allclose(beside, [0, 0, 9 / (km <= 30).sum(), 0])


def test_a_point_where_the_model_says_little_is_left_empty() -> None:
    blocks = even(1.0)
    blocks[:, 200:] = np.nan
    lat = np.full(3, rf.SOUTH + 100 * 0.04)
    inside, edge, outside = rf.Around(lat, rf.WEST + 0.04 * np.array([180, 199, 202])).read(blocks)
    assert (inside == 1).all() and (edge == 1).all()  # more than half of the blocks around the second one are known
    assert np.isnan(outside).all()
    corner = rf.Around(np.array([rf.SOUTH]), np.array([rf.WEST])).read(even(1.0))[0]
    assert corner[0] == 1 and np.isnan(corner[1:]).all()  # beyond the grid, nothing is known: three quarters of the blocks around


def one(x: np.ndarray, name: str) -> float:
    return float(x[0, rf.NAMES.index(name)])


def test_the_inputs_are_in_their_order() -> None:
    around = rf.Around(np.array([46.5]), np.array([2.0]))
    image = RUN + 65 * 60  # 5 minutes after a quarter of an hour
    french = rf.forecast_inputs(around, rf.Forecast(RUN, np.stack([even(k + 1) for k in range(16)])), image, 1)
    german = rf.forecast_inputs(around, None, image, 1)
    x = rf.inputs(np.array([[0.5, 0.9, 0.1, 0.0]]), 65 * 60.0, french, german)
    assert x.shape == (1, len(rf.NAMES)) and x.dtype == np.float32
    np.testing.assert_allclose(x[0, :5], [0, np.log(9), -np.log(9), np.log(0.001 / 0.999), 65], rtol=1e-5)
    # Quarter k holds k + 1 mm: 5 minutes into the fifth, two thirds of it, the whole sixth, a third of the seventh.
    for when, mm in (("0-30", 5 * 2 / 3 + 6 + 7 / 3), ("30-60", 7 * 2 / 3 + 8 + 9 / 3), ("60-90", 9 * 2 / 3 + 10 + 11 / 3), ("past", 3 * 2 / 3 + 4 + 5 / 3)):
        for what in ("mean3", "mean10", "mean30", "highest10"):
            assert one(x, f"arome_{what}_{when}") == pytest.approx(mm), when
            assert np.isnan(one(x, f"icon_{what}_{when}"))


def test_the_blocks_of_icon_cover_what_the_model_covers() -> None:
    blocks = rf.blocks_of_icon(np.ones(dwd.CELLS))
    inside = {"Strasbourg": (48.58, 7.75), "Paris": (48.86, 2.35), "Lyon": (45.76, 4.84), "Toulouse": (43.6, 1.44), "Nice": (43.7, 7.26)}
    outside = {"Dax": (43.71, -1.05), "Rennes": (48.11, -1.68), "Nantes": (47.2, -1.55), "Marseille": (43.3, 5.4), "Ajaccio": (41.92, 8.74)}
    for places, known in ((inside, True), (outside, False)):
        for name, (lat, lon) in places.items():
            assert np.isfinite(blocks[round((lat - rf.SOUTH) / 0.04), round((lon - rf.WEST) / 0.04)]) == known, name
    cells, paris = np.zeros(dwd.CELLS), 196 * rf.SHAPE[1] + 208
    cells[rf._cells_of_blocks()[0, paris]] = 3.0
    assert rf.blocks_of_icon(cells).ravel()[paris] == 1.0  # one of its three cells
    with pytest.raises(ValueError, match="unexpected cells"):
        rf.blocks_of_icon(np.ones(1000))


# ------------------------------------------------------------------------------------------------ the DWD's files


def message(mm: float | np.ndarray, minutes: int, **keys: Any) -> bytes:
    """The real file with another total and another step; its edge stays empty."""
    import eccodes

    handle = eccodes.codes_new_from_message(REAL_FILE)
    try:
        for key, value in {"lengthOfTimeRange": minutes, **keys}.items():
            eccodes.codes_set(handle, key, value)
        if np.any(mm):
            values = eccodes.codes_get_values(handle)
            eccodes.codes_set_values(handle, np.where(values == 9999, 9999, mm))
        return bytes(eccodes.codes_get_message(handle))
    finally:
        eccodes.codes_release(handle)


def test_the_address_of_a_file() -> None:
    assert dwd.file_url(RUN, 135) == f"{dwd.URL}/r/2026-12-24T13%3A00/s/PT002H15M.grib2"


def test_a_total_is_read_with_its_empty_edge() -> None:
    total = dwd.decode_total(REAL_FILE, RUN, 0)
    assert total.shape == (dwd.CELLS,) and np.isnan(total).sum() == 16968 and np.nanmax(total) == 0
    np.testing.assert_allclose(np.nanmean(dwd.decode_total(message(2.5, 45), RUN, 45)), 2.5, atol=1e-3)


@pytest.mark.parametrize(
    ("keys", "said"),
    [
        ({}, "lengthOfTimeRange is 30, not 15"),
        ({"dataTime": 1200}, "dataTime is 1200, not 1300"),
        ({"dataDate": 20261223}, "dataDate is 20261223"),
        ({"parameterNumber": 8}, "parameterNumber is 8, not 52"),
        ({"forecastTime": 15}, "forecastTime is 15, not 0"),
        ({"uuidOfHGrid": "00000000000000000000000000000000"}, "uuidOfHGrid is"),
    ],
)
def test_a_file_that_is_not_the_one_asked_for_is_refused(keys: dict[str, Any], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        dwd.decode_total(message(0.0, 15 if keys else 30, **keys), RUN, 15)


@pytest.fixture(scope="module")
def totals() -> dict[str, bytes]:
    """Sixteen files where the rain of quarter ``k`` is ``k / 10`` mm (0.1, 0.2, 0.3...) everywhere."""
    return {httpx.URL(dwd.file_url(RUN, 15 * k)).path: message(k * (k + 1) / 20, 15 * k) for k in range(1, 17)}


def server(files: dict[str, bytes]) -> Provider:
    return Provider(answer=lambda request: httpx.Response(200, content=files[request.url.path]) if request.url.path in files else httpx.Response(404))


async def test_a_run_is_the_rain_of_each_quarter_of_an_hour(totals: dict[str, bytes]) -> None:
    provider = server(totals)
    forecast = await dwd.DwdRainForecastCollector(provider.client()).run(RUN, 16)
    assert forecast.run == RUN and forecast.quarters.shape == (16, *rf.SHAPE) and forecast.quarters.dtype == np.float32
    assert [str(request.url) for request in provider.requests] == [dwd.file_url(RUN, 15 * k) for k in range(1, 17)]
    known = np.isfinite(forecast.quarters)
    assert (known == known[0]).all() and 0.5 < known[0].mean() < 0.6
    for k, rain in enumerate(forecast.quarters, 1):
        np.testing.assert_allclose(rain[known[0]], k / 10, atol=1e-6)  # to the tenth, as in the archive


async def test_a_total_that_goes_down_is_not_believed(totals: dict[str, bytes]) -> None:
    files = {**totals, httpx.URL(dwd.file_url(RUN, 60)).path: message(0.3, 60)}  # 0.6 mm had fallen before it
    collector = dwd.DwdRainForecastCollector(server(files).client())
    with pytest.raises(CollectorUnavailableError):
        await collector.run(RUN, 16)
    assert "goes down before +60 min" in (collector.last_error or "")


async def test_a_run_that_is_cut_short_or_another_run_gives_nothing(totals: dict[str, bytes]) -> None:
    provider = server({path: body for path, body in totals.items() if "PT002H00M" not in path})
    collector = dwd.DwdRainForecastCollector(provider.client())
    with pytest.raises(CollectorUnavailableError):
        await collector.run(RUN, 16)
    assert len(provider.requests) == 8  # nothing is asked after the file that is missing
    assert (await collector.run(RUN, 4)).run == RUN
    with pytest.raises(CollectorUnavailableError):  # the collector still has the run before in its cache
        await collector.run(RUN + 3600, 4)


async def test_a_quota_too_short_for_a_whole_run_sends_nothing(sim_clock: SimClock) -> None:
    provider = server({})
    collector = dwd.DwdRainForecastCollector(provider.client())
    (limit,) = collector.budget.status(sim_clock.now).limits  # type: ignore[union-attr]
    assert collector.budget.try_spend(limit.budget - 15, sim_clock.now)
    with pytest.raises(CollectorUnavailableError, match="does not fit"):
        await collector.run(RUN, 16)
    assert provider.requests == []


# ------------------------------------------------------------------------------------------------ AROME-PI, from the gateway


def gateway_step(run: int, step: int, mm: Optional[np.ndarray] = None, **changed: Any) -> dict[str, Any]:
    """The gateway's answer for one step: ``step`` tenths of a millimetre everywhere, unless said otherwise."""
    values = even(step / 10) if mm is None else mm
    south_west = {"south": rf.SOUTH, "west": rf.WEST, "dlat": rf.STEP_DEG, "dlon": rf.STEP_DEG}
    form = {"quantity": "rain_mm", "dtype": "<f2", "row_order": "south_to_north", "encoding": "zlib+base64"}
    run_at, valid = (datetime.fromtimestamp(t, tz=timezone.utc).isoformat().replace("+00:00", "Z") for t in (run, run + 900 * step))
    data = base64.b64encode(zlib.compress(values.astype("<f2").tobytes())).decode()
    return {"run": run_at, "valid": valid, "rows": rf.SHAPE[0], "cols": rf.SHAPE[1], **south_west, **form, "data": data, **changed}


def test_a_step_of_the_gateway_is_in_millimetres_from_the_south() -> None:
    mm = even(0.0)
    mm[10, 20] = 1.5
    blocks = ahead.blocks_of_gateway(gateway_step(RUN, 3, mm), RUN, 3)
    assert blocks.shape == rf.SHAPE and blocks[10, 20] == 1.5 and blocks.sum() == 1.5
    for body, said in (
        (gateway_step(RUN, 3, south=41.025), "unexpected blocks of the gateway"),
        (gateway_step(RUN, 2), "not the one asked"),
        ([], "not an object"),
    ):
        with pytest.raises(ValueError, match=said):
            ahead.blocks_of_gateway(body, RUN, 3)


# ------------------------------------------------------------------------------------------------ the runs read ahead


class Models:
    """Stands for the gateway and for the DWD's collector: when each run comes, and what was asked."""

    def __init__(self, clock: SimClock) -> None:
        self.clock = clock
        self.after = {ahead.FRENCH: 37 * 60, ahead.GERMAN: 33 * 60}  # seconds from the start of the run
        self.missing: Callable[[str, int], bool] = lambda model, run: False
        self.cost = 1  # requests of the German read that fails
        self.asked: list[tuple[float, str, int]] = []
        self.requests_total = 0
        self.most = 0  # runs in memory at once, 7 MB each

    def _there(self, model: str, run: int) -> bool:
        return self.clock.time() >= run + self.after[model] and not self.missing(model, run)

    async def forecast_step(self, run: int, step: int) -> Any:
        if step == 1:
            self.asked.append((self.clock.time(), ahead.FRENCH, run))
        if not self._there(ahead.FRENCH, run):
            raise httpx.HTTPError("404")
        return gateway_step(run, step)

    async def run(self, run: int, quarters: int) -> rf.Forecast:
        self.asked.append((self.clock.time(), ahead.GERMAN, run))
        if not self._there(ahead.GERMAN, run):
            self.requests_total += self.cost
            raise CollectorUnavailableError("404")
        self.requests_total += quarters
        return rf.Forecast(run, np.zeros((quarters, *rf.SHAPE), np.float32))

    def redact(self, text: str) -> str:
        return text

    def tries(self, model: str, run: int) -> list[float]:
        """The minutes from the start of the run at which it was asked."""
        return [(at - run) / 60 for at, asked, of in self.asked if (asked, of) == (model, run)]


@pytest.fixture
def models(sim_clock: SimClock) -> Models:
    return Models(sim_clock)


async def played(models: Models, start: str, end: str) -> dict[int, tuple[Optional[int], bool]]:
    """Between two moments: for each image, worked out seven minutes after its hour, the age of its run (minutes) and whether ICON was in it."""
    forecasts = ahead.ForecastsAhead(models, models)  # type: ignore[arg-type]
    models.clock.now = utc(start) - SimClock.EPOCH
    out: dict[int, tuple[Optional[int], bool]] = {}
    while models.clock.time() < utc(end):
        try:
            await forecasts.check()
        except (httpx.HTTPError, CollectorUnavailableError):
            pass
        models.most = max(models.most, len(forecasts._kept))
        image = int(models.clock.time() - 420) // 300 * 300
        if image not in out:
            runs = forecasts.at(image)
            out[image] = (None, False) if runs is None else ((image - runs.run) // 60, runs.german is not None)
            if runs is not None:
                assert runs.french.run == runs.run and (runs.german is None or runs.german.run == runs.run)
                # The three half hours to come and the one just past are all in the run.
                assert all(runs.french.between(image + a, image + b) is not None for a, b in rf.HALF_HOURS)
        models.clock.advance(read_ahead.CHECK_EVERY_S)
    return out


async def test_each_image_has_the_latest_run_and_each_run_is_read_once(models: Models) -> None:
    images = await played(models, "2026-12-24T10:20", "2026-12-24T16:20")
    settled = {image: told for image, told in images.items() if image >= utc("2026-12-24T10:20")}
    ages = [age for age, _ in settled.values() if age is not None]
    assert len(ages) == len(settled) and all(german for _, german in settled.values())
    assert min(ages) == 35 and max(ages) == 90
    asked = [(model, run) for _, model, run in models.asked]
    assert len(asked) == len(set(asked)) == 14  # the runs of 9 to 15 h, once each
    assert models.most == 4


async def test_a_run_that_is_late_is_asked_again_every_five_minutes(models: Models) -> None:
    models.after = {ahead.FRENCH: 57 * 60, ahead.GERMAN: 49 * 60}
    images = await played(models, "2026-12-24T10:20", "2026-12-24T13:20")
    assert models.tries(ahead.FRENCH, utc("2026-12-24T11:00")) == [40, 45, 50, 55, 60]
    assert models.tries(ahead.GERMAN, utc("2026-12-24T11:00")) == [40, 45, 50]
    assert max(age for age, _ in images.values() if age is not None) == 110  # the run before serves until then


async def test_a_read_cut_short_waits_longer_each_time(models: Models) -> None:
    late = utc("2026-12-24T11:00")
    models.missing = lambda model, run: model == ahead.GERMAN and run == late
    models.cost = 9
    await played(models, "2026-12-24T11:30", "2026-12-24T13:20")
    assert np.diff(models.tries(ahead.GERMAN, late)).tolist() == [5, 10, 20]  # five minutes, then twice as long


async def test_without_the_german_model_the_french_one_goes_on(models: Models) -> None:
    models.missing = lambda model, run: model == ahead.GERMAN and run >= utc("2026-12-24T11:00")
    images = await played(models, "2026-12-24T10:20", "2026-12-24T14:20")
    last_whole = utc("2026-12-24T10:00")
    for image, told in images.items():
        if utc("2026-12-24T11:00") <= image:  # both of 10 h while they hold the half hours to come, then AROME-PI alone, of the latest run
            alone = image > last_whole + ahead.OLDEST_S
            assert told == ((image - last_whole) // 60, True) if not alone else (told[1] is False and told[0] is not None and told[0] <= 95), image


async def test_without_the_french_model_there_is_nothing(models: Models) -> None:
    models.missing = lambda model, run: model == ahead.FRENCH and run >= utc("2026-12-24T11:00")
    images = await played(models, "2026-12-24T10:20", "2026-12-24T14:20")
    assert images[utc("2026-12-24T12:30")] == (150, True) and images[utc("2026-12-24T12:35")] == (None, False)
    assert models.most <= 6


async def test_when_both_are_down_the_french_failure_is_the_one_said(models: Models) -> None:
    models.missing = lambda model, run: True
    models.clock.now = utc("2026-12-24T11:45") - SimClock.EPOCH
    with pytest.raises(httpx.HTTPError):  # the German one raises CollectorUnavailableError
        await ahead.ForecastsAhead(models, models).check()  # type: ignore[arg-type]
    assert {model for _, model, _ in models.asked} == {ahead.FRENCH, ahead.GERMAN}


async def test_a_collector_that_was_not_asked_does_not_put_the_run_off(models: Models) -> None:
    """The circuit of the collector is open after another run: nothing is sent, and the run is read as soon as it closes."""
    models.missing = lambda model, run: model == ahead.GERMAN and models.clock.time() < utc("2026-12-24T11:42")
    models.cost = 0
    await played(models, "2026-12-24T11:30", "2026-12-24T11:50")
    assert max(models.tries(ahead.GERMAN, utc("2026-12-24T11:00"))) == 42


async def test_the_gateway_is_asked_for_each_step_of_a_run(sim_clock: SimClock) -> None:
    provider = Provider(answer=lambda r: httpx.Response(200, json=gateway_step(int(r.url.params["run"]), int(r.url.params["step"]))))
    forecasts = ahead.ForecastsAhead(MeteoFranceRadarCollector("http://gateway.test", provider.client()), Models(sim_clock))  # type: ignore[arg-type]
    sim_clock.now = RUN + 2500 - SimClock.EPOCH
    assert await forecasts.check() and await forecasts.check() and not await forecasts.check()
    runs = forecasts.at(RUN + 2100)
    assert runs is not None and runs.french.quarters.shape == (16, *rf.SHAPE) and runs.german is not None
    np.testing.assert_allclose(runs.french.quarters[:, 0, 0], np.arange(1, 17) / 10, atol=1e-3)
    assert {request.url.path for request in provider.requests} == {"/v1/shortterm/grid"}
    assert [(r.url.params["run"], r.url.params["step"]) for r in provider.requests] == [(str(RUN), str(step)) for step in range(1, 17)]


async def test_a_gateway_that_does_not_hold_the_run_is_a_failure_and_no_client_sees_it(sim_clock: SimClock) -> None:
    provider = Provider(answer=lambda r: httpx.Response(404, headers={"X-Aromepi-Runs": ""}))
    forecasts = ahead.ForecastsAhead(MeteoFranceRadarCollector("http://gateway.test", provider.client()), Models(sim_clock))  # type: ignore[arg-type]
    sim_clock.now = RUN + 2500 - SimClock.EPOCH
    for _ in range(2):  # ICON-D2-RUC did not wait for it: its runs of 13 and 12 h
        assert await forecasts.check()
        sim_clock.advance(read_ahead.RETRY_S)
    with pytest.raises(httpx.HTTPStatusError):
        await forecasts.check()
    assert forecasts.at(RUN + 2400) is None and len(provider.requests) == 5  # the first step of the run of 13 h three times, of 12 h twice


# ------------------------------------------------------------------------------------------------ the third calculation


def rainy(run: int, mm: float) -> rf.Forecast:
    return rf.Forecast(run, np.full((16, *rf.SHAPE), mm, np.float32))


async def play(scene: Scene, *kept: tuple[str, rf.Forecast], sky: Optional[np.ndarray] = None) -> dict[str, np.ndarray]:  # noqa: F811
    """The file of the image ``EPOCH``, with these runs in memory."""
    scene.pilot.forecasts = ahead.ForecastsAhead(Models(scene.clock), Models(scene.clock))  # type: ignore[arg-type]
    scene.pilot.forecasts._kept.update({(model, forecast.run): forecast for model, forecast in kept})
    if sky is not None:
        scene.pilot.sky = gfs_ahead.GfsAhead(Sky(scene.clock, sky))  # type: ignore[arg-type]
        scene.pilot.sky._kept[gfs_ahead.hour_of(EPOCH)] = sky
    assert EPOCH in await scene.play(EPOCH - 1800, EPOCH + 330)
    with np.load(scene.files.path(EPOCH), allow_pickle=False) as z:
        return {name: z[name] for name in z.files}


HOUR = EPOCH // 3600 * 3600
NEW = {"chances_forecasts", "forecast_run", "forecast_german", "seconds_forecasts"}


async def test_the_chances_told_of_forecasts_go_beside_the_others(  # noqa: F811
    scene: Scene, reference: dict[str, np.ndarray], aloft: dict[str, np.ndarray]  # noqa: F811
) -> None:
    run = HOUR - 3600
    stored = await play(scene, (ahead.FRENCH, rainy(run, 0.4)), (ahead.GERMAN, rainy(run, 0.2)), sky=aloft["sky"])
    at = points(reference)
    first = rm.inputs(at, reference["radar"], scene.seen, ground(reference))
    assert first is not None
    chances = rm.probabilities(first)
    np.testing.assert_allclose(stored["chances"] / rs.PROBABILITY_SCALE, chances, atol=0.01)
    around = rf.Around(at.lat, at.lon)
    told = [rf.forecast_inputs(around, rainy(run, mm), EPOCH, len(at.lat)) for mm in (0.4, 0.2)]
    expected = rm.probabilities(rf.inputs(chances, EPOCH - run, *told), rf.MODEL_FILE, rf.ANSWERS)
    assert stored["chances_forecasts"].shape == (265, 3) and stored["chances_forecasts"].dtype == np.uint8
    # The package of the scene rounds its measures: the first chances move by up to 0.004, and these, worked out from them, by up to 0.013.
    np.testing.assert_allclose(stored["chances_forecasts"] / rs.PROBABILITY_SCALE, expected, atol=0.02)
    assert (int(stored["forecast_run"]), bool(stored["forecast_german"])) == (run, True)
    assert "chances_aloft" in stored  # the second calculation is still in the file


async def test_what_the_models_forecast_changes_the_chances(scene: Scene) -> None:  # noqa: F811
    run = HOUR - 3600
    wet = await play(scene, (ahead.FRENCH, rainy(run, 0.5)))
    assert not wet["forecast_german"]
    scene.files.path(EPOCH).unlink()
    scene.pilot._done, scene.pilot._inputs = 0, None
    dry = await play(scene, (ahead.FRENCH, rainy(run, 0.0)))
    assert (wet["chances"] == dry["chances"]).all()
    assert (wet["chances_forecasts"].mean(axis=0) > dry["chances_forecasts"].mean(axis=0) + 10).all()  # five points of chance


async def test_without_the_french_run_the_others_are_there_alone(scene: Scene) -> None:  # noqa: F811
    stored = await play(scene, (ahead.GERMAN, rainy(HOUR - 3600, 0.5)))
    assert "chances" in stored and not NEW & set(stored)


async def test_a_failure_costs_nothing_to_the_others(  # noqa: F811
    scene: Scene, aloft: dict[str, np.ndarray], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture  # noqa: F811
) -> None:
    def broken(*_: Any) -> np.ndarray:
        raise ValueError("no blocks")

    monkeypatch.setattr(rf, "forecast_inputs", broken)
    stored = await play(scene, (ahead.FRENCH, rainy(HOUR - 3600, 0.5)), sky=aloft["sky"])
    assert {"chances", "chances_aloft"} <= set(stored) and not NEW & set(stored)
    assert "the rain forecasts were left out" in caplog.text


# ------------------------------------------------------------------------------------------------ the application


def test_it_needs_its_own_switch_and_is_in_no_public_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main.aggregator, "_attached", list(main.aggregator._attached))
    monkeypatch.setattr(main.aggregator, "meteofrance_obs", MeteoFranceObsCollector(KEY))
    monkeypatch.setattr(main.aggregator, "meteofrance_radar", MeteoFranceRadarCollector("http://gateway.test"))
    monkeypatch.setenv(rs.FORECASTS_FLAG, "1")
    assert main._make_rain_shadow_pilot() is None  # nothing without the first one
    monkeypatch.setenv(rs.ENV_FLAG, "1")
    monkeypatch.setenv(rs.FORECASTS_FLAG, "0")
    alone = main._make_rain_shadow_pilot()
    assert isinstance(alone, rs.RainShadowPilot) and alone.forecasts is None
    assert "dwd_rain_forecast" not in {collector.provider_id for collector in main.aggregator.get_all_collectors()}

    monkeypatch.setenv(rs.FORECASTS_FLAG, "1")
    pilot = main._make_rain_shadow_pilot()  # built, not started: nothing is read
    assert isinstance(pilot, rs.RainShadowPilot) and pilot.sky is None and pilot.forecasts is not None
    assert pilot.forecasts.gateway is main.aggregator.meteofrance_radar and pilot.forecasts.german in main.aggregator.get_all_collectors()
    client = TestClient(main.app)
    for path in ("/v1/health", "/v1/providers", "/openapi.json"):
        answer = client.get(path)
        assert answer.status_code == 200 and "dwd_rain_forecast" not in answer.text, path
    assert 'provider="dwd_rain_forecast"' in client.get("/internal/metrics").text


async def test_the_pilot_starts_and_stops_the_reads(scene: Scene) -> None:  # noqa: F811
    said: list[str] = []

    class Runs:
        def start(self) -> None:
            said.append("start")

        async def stop(self) -> None:
            said.append("stop")

    scene.pilot.forecasts = Runs()  # type: ignore[assignment]
    scene.pilot.start()
    await scene.pilot.stop()
    assert said == ["start", "stop"]
