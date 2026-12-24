"""The learned rain told of the terrain and of the air above (ADR 0114): the numbers, NOAA's files, the hours read ahead, the second calculation.

No test touches the network. The files of NOAA are made here, with ecCodes, next to a real index.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.collectors import noaa_gfs as gfs
from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_obs import MeteoFranceObsCollector
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.services import gfs_ahead as ahead
from app.services import rain_aloft as ra
from app.services import rain_model as rm
from app.services import rain_shadow as rs
from app.services import read_ahead
from tests.helpers import Provider, SimClock
from tests.test_rain_shadow import EPOCH, KEY, Scene, ground, points, reference, scene  # noqa: F401 (fixtures)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
INDEX = (FIXTURES / "noaa_gfs" / "gfs.t18z.pgrb2.0p25.f004.idx").read_text(encoding="utf-8")


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


@pytest.fixture(scope="module")
def aloft() -> dict[str, np.ndarray]:
    """The same real moment as ``reference``: GFS over south-west France, and what scikit-learn says of it."""
    with np.load(FIXTURES / "rain_model" / "reference-aloft.npz", allow_pickle=False) as z:
        kept = {name: z[name] for name in z.files}
    sky = np.zeros((len(ra.FIELDS), *ra.GRID_SHAPE), np.float32)
    row, column = kept["corner"]
    sky[:, row : row + kept["gfs"].shape[1], column : column + kept["gfs"].shape[2]] = kept["gfs"]
    return {**kept, "sky": sky}


def told(reference: dict[str, np.ndarray], sky: np.ndarray) -> np.ndarray:  # noqa: F811
    motion = (reference["radar"][:, column].astype(np.float64) for column in (rm.NORTH_COLUMN, rm.EAST_COLUMN))
    return ra.inputs(reference["lat"], reference["lon"], *motion, sky, ra.load_terrain())


# ------------------------------------------------------------------------------------------------ the numbers


def test_the_inputs_and_the_chances_are_those_of_the_learning(reference: dict[str, np.ndarray], aloft: dict[str, np.ndarray]) -> None:  # noqa: F811
    more = told(reference, aloft["sky"])
    assert more.shape == (265, len(ra.NAMES)) == (265, 34)
    np.testing.assert_allclose(more, aloft["expected_inputs"], rtol=1e-4, atol=1e-4)  # NaN at the same places too
    x = np.concatenate([reference["radar"], reference["expected_inputs"], aloft["expected_inputs"]], axis=1).astype(np.float32)
    np.testing.assert_allclose(rm.probabilities(x, ra.MODEL_FILE), aloft["expected_chances"], atol=1e-6)
    assert np.abs(aloft["expected_chances"] - reference["expected_chances"]).max() > 0.05  # it is another calculation


def one(name: str, table: np.ndarray) -> np.ndarray:
    return table[:, ra.NAMES.index(name)]


#: A country of our own: the sea west of 1 W, then a plain at 100 m, and a ridge 1,000 m high between 2 E and 2.2 E.
@pytest.fixture(scope="module")
def land() -> ra.Terrain:
    lon = ra.WEST + (np.arange(1000) + 0.5) / ra.CELLS_PER_DEG
    height = np.where(lon < -1, 0, np.where((lon > 2) & (lon < 2.2), 1000, 100))
    return ra.build_terrain(np.tile(height, (650, 1)), np.tile(lon < -1, (650, 1)))


def at(land: ra.Terrain, lon: float, north: float, east: float, **fields: float) -> np.ndarray:
    """The numbers at 46.5 N, for showers that move by ``north`` and ``east`` cells in 5 minutes."""
    sky = np.zeros((len(ra.FIELDS), *ra.GRID_SHAPE))
    for k, (name, level, later) in enumerate(ra.FIELDS):
        sky[k] = fields.get(f"{name}_{level.split()[0]}_{later}", 0.0)
    return ra.inputs(np.array([46.5]), np.array([lon]), np.array([north]), np.array([east]), sky, land)


def test_the_terrain_upstream_is_where_the_showers_come_from(land: ra.Terrain) -> None:
    east_of_the_ridge = 2.6  # about 30 km behind its crest
    from_west, from_east = at(land, east_of_the_ridge, 0, 5), at(land, east_of_the_ridge, 0, -5)
    assert one("shelter", from_west)[0] > 600 and abs(one("shelter", from_east)[0]) < 5  # the ridge hides the west only
    assert one("climb_30km", from_west)[0] < -300 and abs(one("climb_30km", from_east)[0]) < 5
    np.testing.assert_allclose(one("height", from_west), 100, atol=5)
    near_the_coast = -0.9  # 8 km from it: of the eight places upstream, 5 to 60 km away, the first is still on land
    assert one("sea_upstream", at(land, near_the_coast, 0, 5))[0] == 7 / 8 and one("sea_upstream", at(land, near_the_coast, 0, -5))[0] == 0


def test_showers_that_do_not_move_have_no_upstream(land: ra.Terrain) -> None:
    still = at(land, 2.6, 0, 0.1)
    unknown = [name for name in ra.NAMES if np.isnan(one(name, still)[0])]
    assert unknown == ["climb_10km", "climb_30km", "shelter", "sea_upstream", "off_motion"]


def test_the_sea_is_as_far_as_it_is(land: ra.Terrain) -> None:
    km_per_degree = rm.KM_PER_DEG_EAST
    np.testing.assert_allclose(one("sea_km", at(land, 0.0, 0, 5)), km_per_degree, atol=2)  # 1 degree from the coast
    assert one("sea_km", at(land, -3.0, 0, 5))[0] == 0 and one("sea_km", at(land, 8.0, 0, 5))[0] == ra.FAR_FROM_SEA_KM
    # Around an islet of sea, the distance is that of a circle, not of a square.
    sea = np.zeros((650, 1000), bool)
    sea[300, 400] = True
    far = ra.build_terrain(np.zeros((650, 1000)), sea).sea_km
    np.testing.assert_allclose(far[330, 440], np.hypot(30 * rm.KM_PER_DEG / 50, 40 * km_per_degree / 50), rtol=1e-5)


def test_the_air_above_is_read_in_its_order_and_against_the_motion(land: ra.Terrain) -> None:
    #  10 cells of 0.01 degree eastward in 5 minutes are 25.5 m/s.
    x = at(land, 1.9, 0, 10, UGRD_700_0=30, VGRD_700_0=4, UGRD_925_0=10, LCDC_low_0=20, LCDC_low_2=90, HCDC_high_0=50, CAPE_surface_0=300, PWAT_entire_0=25)
    given = {"u700": 30, "v700": 4, "u925": 10, "v925": 0, "speed925": 10, "low": 20, "low_2h": 90, "low_change": 70, "high_change": -50, "cape": 300, "water": 25}
    for name, value in given.items():
        np.testing.assert_allclose(one(name, x), value, err_msg=name)
    speed = 10 * 0.01 * rm.KM_PER_DEG_EAST * 1000 / 300
    np.testing.assert_allclose(one("off_motion", x), np.hypot(30 - speed, 4), rtol=1e-5)
    assert one("lift925", x)[0] > 0.1  # a west wind climbs the west side of the ridge
    assert one("lift925", at(land, 1.9, 0, 10, UGRD_925_0=-10))[0] < -0.1


def test_a_table_of_another_shape_is_refused(land: ra.Terrain) -> None:
    with pytest.raises(ValueError, match="unexpected fields"):
        ra.inputs(np.array([46.5]), np.array([1.0]), np.zeros(1), np.zeros(1), np.zeros((11, *ra.GRID_SHAPE)), land)


def test_the_terrain_of_the_repository_is_that_of_france() -> None:
    real = ra.load_terrain()
    lat, lon = np.array([45.83, 48.85, 44.5, 41.92]), np.array([6.86, 2.35, -3.0, 8.74])  # Mont Blanc, Paris, the Bay of Biscay, Ajaccio
    height, sea_km = real.at(real.near, lat, lon), real.at(real.sea_km, lat, lon)
    assert height[0] > 3000 and 20 < height[1] < 80 and abs(height[2]) < 1
    assert sea_km[0] == ra.FAR_FROM_SEA_KM and 130 < sea_km[1] < 180 and sea_km[2] == 0 and sea_km[3] < 5


# ------------------------------------------------------------------------------------------------ NOAA's files


@pytest.mark.parametrize(
    ("image", "run", "valid"),
    [
        ("2026-12-23T10:25", "2026-12-23T00:00", "2026-12-23T10:00"),
        ("2026-12-23T10:30", "2026-12-23T06:00", "2026-12-23T10:00"),  # the run is four hours and a half old; half past goes to the even hour
        ("2026-12-23T10:35", "2026-12-23T06:00", "2026-12-23T11:00"),
        ("2026-12-23T11:30", "2026-12-23T06:00", "2026-12-23T12:00"),
        ("2026-12-24T00:10", "2026-12-23T18:00", "2026-12-24T00:00"),
        ("2026-12-24T04:25", "2026-12-23T18:00", "2026-12-24T04:00"),
    ],
)
def test_the_run_is_one_that_was_there(image: str, run: str, valid: str) -> None:
    assert gfs.hour_of(utc(image)) == gfs.Hour(utc(run), utc(valid))


def test_the_address_of_a_file() -> None:
    url = gfs.file_url(utc("2026-12-23T06:00"), 5)
    assert url == "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.20261223/06/atmos/gfs.t06z.pgrb2.0p25.f005"


def test_the_index_gives_each_field_at_the_hour_and_not_its_mean() -> None:
    now = [field[:2] for field in ra.FIELDS if field[2] == 0]
    ranges = gfs.field_ranges(INDEX, 4, now)
    assert len(ranges) == 11
    assert ranges[0] == (434781057, 435572922)  # low clouds at the hour; the mean over the four hours before comes next
    assert ranges[9] == (430626334, 431138776)  # CAPE of the surface, not of the layers above
    assert all(400_000 < last - first < gfs.MAX_FIELD_BYTES for first, last in ranges)
    with pytest.raises(ValueError, match="LCDC at low cloud layer is not in the index"):
        gfs.field_ranges(INDEX, 5, now)
    with pytest.raises(ValueError, match="is not in the index"):
        gfs.field_ranges("<html>an error page</html>", 4, now)


HOUR = gfs.Hour(utc("2026-12-23T06:00"), utc("2026-12-23T11:00"))


def message(values: Optional[np.ndarray] = None, constant: float = 0.0, lead_h: int = 5, hour: int = 600, **keys: Any) -> bytes:
    import eccodes

    handle = eccodes.codes_grib_new_from_samples("regular_ll_sfc_grib2")
    try:
        grid = {"Ni": 1440, "Nj": 721, "iDirectionIncrementInDegrees": 0.25, "jDirectionIncrementInDegrees": 0.25}
        corners = {"latitudeOfFirstGridPointInDegrees": 90.0, "latitudeOfLastGridPointInDegrees": -90.0}
        corners |= {"longitudeOfFirstGridPointInDegrees": 0.0, "longitudeOfLastGridPointInDegrees": 359.75}
        for key, value in {**grid, **corners, "dataDate": 20261223, "dataTime": hour, "endStep": lead_h, "bitsPerValue": 24, **keys}.items():
            eccodes.codes_set(handle, key, value)
        eccodes.codes_set_values(handle, np.full(721 * 1440, constant) if values is None else values.ravel())
        return bytes(eccodes.codes_get_message(handle))
    finally:
        eccodes.codes_release(handle)


def world() -> np.ndarray:
    """Each point says where it is: 1,000 times its latitude, plus its longitude from 0 to 360."""
    return 1000 * (90 - np.arange(721) / 4)[:, None] + (np.arange(1440) / 4)[None, :]


def test_a_field_is_cut_to_france_across_the_meridian() -> None:
    cut = gfs.decode_field(message(world()), HOUR, 5)
    assert cut.shape == ra.GRID_SHAPE and cut.dtype == np.float32
    np.testing.assert_allclose([cut[0, 0], cut[0, 28], cut[-1, -1]], [53353, 53000, 40011], atol=0.1)  # 53 N 7 W, 53 N 0, 40 N 11 E


def holes() -> bytes:
    values = world()
    values[160, 8] = 9999  # 50 N, 2 E
    return message(values, bitmapPresent=1, missingValue=9999)


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (lambda: message(lead_h=6), "not the run or the hour"),
        (lambda: message(hour=0), "not the run or the hour"),
        (lambda: message(stepType="avg"), "not the run or the hour"),
        (lambda: message(np.zeros((181, 360)), Ni=360, Nj=181), "unexpected grid"),
        (holes, "holes over France"),
    ],
)
def test_a_field_that_is_not_the_one_asked_for_is_refused(data: Callable[[], bytes], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        gfs.decode_field(data(), HOUR, 5)


class Archive:
    """NOAA's archive: at 5 and 7 hours, a file whose fields hold their own rank, each after a decoy that holds 99."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        for lead_h, first in ((5, 0), (7, 11)):
            body, index = b"", []
            for k, (name, level, _) in enumerate(ra.FIELDS[first:11] if lead_h == 5 else ra.FIELDS[11:]):
                for value, step in ((99, f"0-{lead_h} hour ave fcst"), (first + k, f"{lead_h} hour fcst")):
                    index.append(f"{len(index) + 1}:{len(body)}:d=2026122306:{name}:{level}:{step}:")
                    body += message(constant=value, lead_h=lead_h)
            index.append(f"{len(index) + 1}:{len(body)}:d=2026122306:ICETK:surface:{lead_h} hour fcst:")
            path = httpx.URL(gfs.file_url(HOUR.run, lead_h)).path
            self.files |= {path: body, f"{path}.idx": "\n".join(index).encode()}
        self.whole = False  # an answer that ignores the range asked for
        self.provider = Provider(answer=self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        body = self.files.get(request.url.path)
        if body is None:
            return httpx.Response(404)
        asked = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers.get("Range", ""))
        if asked is None or self.whole:
            return httpx.Response(200, content=body)
        first, last = int(asked[1]), int(asked[2])
        return httpx.Response(206, content=body[first : last + 1], headers={"Content-Range": f"bytes {first}-{last}/{len(body)}"})


async def test_no_field_is_asked_for_when_the_second_file_is_not_there() -> None:
    archive = Archive()
    archive.files = {path: body for path, body in archive.files.items() if "f007" not in path}
    with pytest.raises(CollectorUnavailableError):
        await gfs.NoaaGfsCollector(archive.provider.client()).hour(HOUR)
    assert [request.url.path[-8:] for request in archive.provider.requests] == ["f005.idx", "f007.idx"]


async def test_an_hour_is_fourteen_fields_in_the_order_of_the_table() -> None:
    archive = Archive()
    fields = await gfs.NoaaGfsCollector(archive.provider.client()).hour(HOUR)
    assert fields.shape == (14, *ra.GRID_SHAPE) and fields[:, 0, 0].tolist() == list(range(14))
    assert len(archive.provider.requests) == 16  # an index and the fields, twice


async def test_a_file_that_is_not_there_or_an_answer_that_is_not_the_part_asked_for_gives_nothing() -> None:
    archive = Archive()
    collector = gfs.NoaaGfsCollector(archive.provider.client())
    with pytest.raises(CollectorUnavailableError):
        await collector.hour(gfs.Hour(HOUR.run, HOUR.valid + 3600))
    archive.whole = True
    with pytest.raises(CollectorUnavailableError):
        await collector.hour(HOUR)


async def test_the_fields_of_another_hour_are_not_an_answer() -> None:
    archive = Archive()
    collector = gfs.NoaaGfsCollector(archive.provider.client())
    await collector.hour(HOUR)
    with pytest.raises(CollectorUnavailableError):  # the collector still has the hour before in its cache
        await collector.hour(gfs.Hour(HOUR.run, HOUR.valid + 3600))


# ------------------------------------------------------------------------------------------------ the hours read ahead


class Source:
    """Stands for the collector: the hours asked for, and those it does not have."""

    def __init__(self, clock: SimClock, sky: Optional[np.ndarray] = None) -> None:
        self.clock, self.sky = clock, sky
        self.asked: list[tuple[float, gfs.Hour]] = []
        self.requests_total = 0
        self.cost = 1  # requests of a read
        self.missing: Callable[[gfs.Hour], bool] = lambda hour: False

    async def hour(self, hour: gfs.Hour) -> np.ndarray:
        self.asked.append((self.clock.time(), hour))
        self.requests_total += self.cost
        if self.missing(hour):
            raise CollectorUnavailableError("404")
        return np.full((1,), hour.valid) if self.sky is None else self.sky

    def redact(self, text: str) -> str:
        return text


async def turn(hours: ahead.GfsAhead) -> None:
    try:
        await hours.check()
    except CollectorUnavailableError:
        pass


async def test_the_hour_of_each_image_is_there_before_it_and_read_once(sim_clock: SimClock) -> None:
    source = Source(sim_clock)
    hours = ahead.GfsAhead(source)  # type: ignore[arg-type]
    start, end = utc("2026-12-23T08:02"), utc("2026-12-23T14:02")
    sim_clock.now = start - SimClock.EPOCH
    while sim_clock.time() < end:
        await turn(hours)
        image = int(sim_clock.time()) // 300 * 300
        if sim_clock.time() > start + 120:
            found = hours.at(image)
            assert found is not None and found[0] == gfs.hour_of(image) and found[1][0] == found[0].valid
        assert len(hours._kept) <= 4
        sim_clock.advance(read_ahead.CHECK_EVERY_S)
    asked = [hour for _, hour in source.asked]
    assert len(asked) == len(set(asked)) == 8  # 8 to 14 h, and 10 h a second time in the new run
    assert all(at >= hour.run + 4.25 * 3600 for at, hour in source.asked)  # ten minutes before the first image that needs it


@pytest.mark.parametrize(("cost", "tries"), [(2, [300 * k for k in range(8)]), (3, [0, 300, 900, 2100])])
async def test_an_hour_that_does_not_come_is_asked_again_and_nothing_stands_in(sim_clock: SimClock, cost: int, tries: list[int]) -> None:
    """Every five minutes when only its indexes were asked for, less and less often when fields were."""
    source = Source(sim_clock)
    source.cost = cost
    late = utc("2026-12-23T12:00")
    source.missing = lambda hour: hour.valid == late and sim_clock.time() < utc("2026-12-23T11:52")
    hours = ahead.GfsAhead(source)  # type: ignore[arg-type]
    sim_clock.now = utc("2026-12-23T11:10") - SimClock.EPOCH
    while sim_clock.time() < utc("2026-12-23T12:00"):
        await turn(hours)
        assert (hours.at(utc("2026-12-23T11:40")) is None) == (sim_clock.time() < utc("2026-12-23T11:55"))
        assert hours.at(utc("2026-12-23T11:25")) is not None or sim_clock.time() > utc("2026-12-23T11:40")  # the other hour is not touched
        sim_clock.advance(read_ahead.CHECK_EVERY_S)
    assert [at - utc("2026-12-23T11:20") for at, hour in source.asked if hour.valid == late] == tries


async def test_a_quota_too_short_for_a_whole_hour_sends_nothing(sim_clock: SimClock) -> None:
    archive = Archive()
    collector = gfs.NoaaGfsCollector(archive.provider.client())
    hours = ahead.GfsAhead(collector)
    sim_clock.now = utc("2026-12-23T10:45") - SimClock.EPOCH
    (limit,) = collector.budget.status(sim_clock.now).limits  # type: ignore[union-attr]
    assert collector.budget.try_spend(limit.budget - gfs.REQUESTS + 1, sim_clock.now)
    for _ in range(20):
        with pytest.raises(CollectorUnavailableError, match="does not fit"):
            await hours.check()
        sim_clock.advance(read_ahead.CHECK_EVERY_S)
    assert archive.provider.requests == [] and not hours._failed


async def test_after_a_long_failure_the_hours_come_back(sim_clock: SimClock) -> None:
    """The real collector, with its budget and its circuit: eight hours where each read fails at its last request, then a day."""
    collector = gfs.NoaaGfsCollector(Archive().provider.client())
    start, repaired = utc("2026-12-23T08:00"), utc("2026-12-23T16:00")

    async def collect(client: httpx.AsyncClient, **kwargs: Any) -> np.ndarray:
        for _ in range(gfs.REQUESTS):
            collector._spend({})
        if sim_clock.time() < repaired:
            raise ValueError("cut short")
        return np.zeros(1, np.float32)

    collector._collect = collect  # type: ignore[method-assign]
    hours = ahead.GfsAhead(collector)
    sim_clock.now = start - SimClock.EPOCH
    without: set[int] = set()
    while sim_clock.time() < repaired + 86400:
        image = int(sim_clock.time()) // 300 * 300
        if sim_clock.time() > repaired + 120 and hours.at(image) is None:
            without.add(image)
        await turn(hours)
        sim_clock.advance(read_ahead.CHECK_EVERY_S)
    assert len(without) <= 8  # the end of the last wait, not the whole day


async def test_an_hour_that_is_missing_does_not_hold_back_the_next_one(sim_clock: SimClock) -> None:
    """The real collector, with its circuit: 11 h is never there, 12 h is."""
    archive = Archive()
    collector = gfs.NoaaGfsCollector(archive.provider.client())
    collect = collector._collect

    async def one_missing(client: httpx.AsyncClient, **kwargs: Any) -> np.ndarray:
        if kwargs["hour"].valid == HOUR.valid:
            return await collect(client, hour=gfs.Hour(HOUR.run, HOUR.valid + 36000))  # files the archive does not have
        collector._spend({})
        return np.zeros(1, np.float32)

    collector._collect = one_missing  # type: ignore[method-assign]
    hours = ahead.GfsAhead(collector)
    for start in range(0, 300, 30):  # whatever the second the application started at
        hours._kept.clear()
        hours._failed.clear()
        sim_clock.now = utc("2026-12-23T10:26") + start - SimClock.EPOCH
        while sim_clock.time() < utc("2026-12-23T11:30"):
            await turn(hours)
            sim_clock.advance(read_ahead.CHECK_EVERY_S)
        assert hours.at(utc("2026-12-23T11:30")) is not None and hours.at(utc("2026-12-23T11:25")) is None


async def test_the_loop_survives_a_failure_and_stops(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    import asyncio

    source = Source(sim_clock)
    source.missing = lambda hour: True
    monkeypatch.setattr(read_ahead, "CHECK_EVERY_S", 0.0)
    monkeypatch.setattr(read_ahead, "RETRY_S", 0.0)
    hours = ahead.GfsAhead(source)  # type: ignore[arg-type]
    hours.start()
    while len(source.asked) < 3:
        await asyncio.sleep(0)
    await hours.stop()
    assert caplog.text.count("an hour of GFS was not read") == 1  # said once


# ------------------------------------------------------------------------------------------------ the second calculation


async def play(scene: Scene, sky: Optional[np.ndarray]) -> dict[str, np.ndarray]:  # noqa: F811
    """The file of the image ``EPOCH``, with or without the air above."""
    if sky is not None:
        hours = ahead.GfsAhead(Source(scene.clock, sky))  # type: ignore[arg-type]
        hours._kept[gfs.hour_of(EPOCH)] = sky
        scene.pilot.sky = hours
    assert EPOCH in await scene.play(EPOCH - 1800, EPOCH + 330)
    with np.load(scene.files.path(EPOCH), allow_pickle=False) as z:
        return {name: z[name] for name in z.files}


async def test_the_second_chances_go_beside_the_first(scene: Scene, reference: dict[str, np.ndarray], aloft: dict[str, np.ndarray]) -> None:  # noqa: F811
    stored = await play(scene, aloft["sky"])
    x = rm.inputs(points(reference), reference["radar"], scene.seen, ground(reference))
    assert x is not None
    np.testing.assert_allclose(stored["chances"] / rs.PROBABILITY_SCALE, rm.probabilities(x), atol=0.01)
    both = np.concatenate([x, told(reference, aloft["sky"])], axis=1)
    np.testing.assert_allclose(stored["chances_aloft"] / rs.PROBABILITY_SCALE, rm.probabilities(both, ra.MODEL_FILE), atol=0.01)
    assert stored["chances_aloft"].dtype == np.uint8 and (stored["chances_aloft"] != stored["chances"]).any()
    assert (int(stored["gfs_run"]), int(stored["gfs_hour"])) == gfs.hour_of(EPOCH)


async def test_without_the_air_above_the_first_chances_are_there_alone(scene: Scene) -> None:  # noqa: F811
    scene.pilot.sky = ahead.GfsAhead(Source(scene.clock))  # type: ignore[arg-type]  # nothing read yet
    stored = await play(scene, None)
    assert "chances" in stored and not {"chances_aloft", "gfs_run", "gfs_hour", "seconds_aloft"} & set(stored)


async def test_a_disk_that_fills_up_between_the_two_leaves_the_first(  # noqa: F811
    scene: Scene, aloft: dict[str, np.ndarray], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture  # noqa: F811
) -> None:
    write = scene.files.write

    def full(epoch: int, **arrays: Any) -> None:
        if "chances_aloft" in arrays:
            raise OSError("disk full")
        write(epoch, **arrays)

    monkeypatch.setattr(scene.files, "write", full)
    stored = await play(scene, aloft["sky"])
    assert "chances" in stored and "chances_aloft" not in stored
    assert "the terrain and the air above were left out" in caplog.text


async def test_a_failure_of_the_second_calculation_costs_nothing_to_the_first(scene: Scene, caplog: pytest.LogCaptureFixture) -> None:  # noqa: F811
    stored = await play(scene, np.zeros((3, 3)))
    assert "chances" in stored and "chances_aloft" not in stored
    assert "the terrain and the air above were left out" in caplog.text


# ------------------------------------------------------------------------------------------------ the application


def test_it_needs_its_own_switch_and_is_in_no_public_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main.aggregator, "_attached", list(main.aggregator._attached))
    monkeypatch.setattr(main.aggregator, "meteofrance_obs", MeteoFranceObsCollector(KEY))
    monkeypatch.setattr(main.aggregator, "meteofrance_radar", MeteoFranceRadarCollector("http://gateway.test"))
    monkeypatch.setenv(rs.ALOFT_FLAG, "1")
    assert main._make_rain_shadow_pilot() is None  # nothing without the first one
    monkeypatch.setenv(rs.ENV_FLAG, "1")
    monkeypatch.setenv(rs.ALOFT_FLAG, "0")
    alone = main._make_rain_shadow_pilot()
    assert isinstance(alone, rs.RainShadowPilot) and alone.sky is None
    assert "noaa_gfs" not in {collector.provider_id for collector in main.aggregator.get_all_collectors()}

    monkeypatch.setenv(rs.ALOFT_FLAG, "1")
    pilot = main._make_rain_shadow_pilot()  # built, not started: nothing is read
    assert isinstance(pilot, rs.RainShadowPilot) and pilot.sky is not None and pilot.sky.collector in main.aggregator.get_all_collectors()
    client = TestClient(main.app)
    for path in ("/v1/health", "/v1/providers", "/openapi.json"):
        answer = client.get(path)
        assert answer.status_code == 200 and "noaa_gfs" not in answer.text, path
    assert 'provider="noaa_gfs"' in client.get("/internal/metrics").text


async def test_the_pilot_starts_and_stops_the_reads(scene: Scene) -> None:  # noqa: F811
    said: list[str] = []

    class Sky:
        def start(self) -> None:
            said.append("start")

        async def stop(self) -> None:
            said.append("stop")

    scene.pilot.sky = Sky()  # type: ignore[assignment]
    scene.pilot.start()
    await scene.pilot.stop()
    assert said == ["start", "stop"]
