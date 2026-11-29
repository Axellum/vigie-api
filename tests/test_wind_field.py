"""The forecast wind of the map (``GET /v1/wind/field``, ADR 0038): AROME and ARPEGE read from the portal's WCS, served as images.

The GRIB2 files are real answers of the WCS cut to a small box (``tests/fixtures/meteofrance_wind_field``); nothing here reaches the
network.
"""

from __future__ import annotations

import struct
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlsplit

import eccodes
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import clock
from app.collectors import meteofrance_wind_field as wf
from app.collectors.base import Fetched
from app.collectors.grib import DECODE_LOCK, split_messages
from app.collectors.map_frames import cycle_runs
from app.main import aggregator, app
from app.services import wind_field
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "meteofrance_wind_field"
SAMPLE_KEY = "A" * 40
RUN = datetime(2026, 11, 21, 18, tzinfo=timezone.utc)
VALID = datetime(2026, 11, 22, 0, tzinfo=timezone.utc)
FILE_OF = {"france": "arome", "europe": "arpege-europe", "world": "arpege-globe"}


def fixture(level: str, component: str) -> bytes:
    return (FIXTURES / f"{FILE_OF[level]}-{component.lower()}-2026112118-06h.grib2").read_bytes()


def read_png(data: bytes) -> np.ndarray:
    """The pixels of an 8-bit RGB PNG of this API (filters 0 and 1 only), as (rows, columns, 3)."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    i, idat, size = 8, b"", None
    while i < len(data):
        length = struct.unpack(">I", data[i : i + 4])[0]
        kind, body = data[i + 4 : i + 8], data[i + 8 : i + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color = struct.unpack(">IIBB", body[:10])
            assert (depth, color) == (8, 2)
            size = (height, width)
        elif kind == b"IDAT":
            idat += body
        i += 12 + length
    assert size is not None
    rows = np.frombuffer(zlib.decompress(idat), np.uint8).reshape(size[0], 1 + size[1] * 3)
    out = np.zeros((size[0], size[1] * 3), np.int32)
    for r in range(size[0]):
        line = rows[r, 1:].astype(np.int32)
        if rows[r, 0] == 1:  # Sub: add the byte three to the left
            for x in range(3, line.size):
                line[x] = (line[x] + line[x - 3]) % 256
        else:
            assert rows[r, 0] == 0
        out[r] = line
    return out.reshape(size[0], size[1], 3)


# ============================================================================
# Files and grids
# ============================================================================


@pytest.mark.parametrize(
    ("level", "shape", "north", "west", "step"),
    [("france", (61, 101), 49.0, -5.5, 0.025), ("europe", (51, 61), 50.0, -6.0, 0.1), ("world", (33, 41), 48.0, 0.0, 0.25)],
)
def test_a_real_answer_of_each_service_is_read_at_its_place_and_hour(level: str, shape: tuple[int, int], north: float, west: float, step: float) -> None:
    u = wf.decode_component(fixture(level, "U"))
    v = wf.decode_component(fixture(level, "V"))
    assert (u.short_name, v.short_name) == ("10u", "10v")
    assert u.run == RUN and u.valid == VALID
    assert u.shape == shape and (u.north, u.west, u.step_lat, u.step_lon) == (north, west, step, step)
    assert np.isfinite(u.values).all() and not np.array_equal(u.values, v.values)
    assert -40 < float(u.values.min()) < float(u.values.max()) < 40


def test_what_is_not_one_component_of_the_wind_is_refused() -> None:
    with pytest.raises(ValueError):
        wf.decode_component(b"<html>quota</html>")
    with pytest.raises(ValueError):
        wf.decode_component(fixture("france", "U") + fixture("france", "V"))  # two messages
    assert len(split_messages(fixture("france", "U"))) == 1


def test_a_whole_world_grid_is_turned_to_begin_at_180_west() -> None:
    columns = np.tile(np.arange(1440, dtype=np.float64) * 0.25, (3, 1))  # the longitude of each column, 0 to 359.75
    rolled, west = wf._roll_to_dateline(columns, 0.0, 0.25)
    assert west == -180.0 and rolled[0, 0] == 180.0 and rolled[0, 719] == 359.75 and rolled[0, 720] == 0.0


def test_thinning_keeps_a_steady_wind_steady_and_no_value_where_there_was_none() -> None:
    steady = np.full((7, 9), 5.0, np.float32)
    steady[0, 0] = np.nan
    thin = wf.thin_grid(steady, 2, whole_world=False)
    assert thin.shape == (4, 5) and np.isnan(thin[0, 0]) and np.allclose(thin[np.isfinite(thin)], 5.0)
    assert wf.thin_grid(steady, 1, whole_world=False).shape == (7, 9)
    # around the world, the first column is smoothed with the last one
    ring = np.zeros((3, 8), np.float32)
    ring[:, -1] = 8.0
    assert wf.thin_grid(ring, 2, whole_world=True)[1, 0] == pytest.approx(2.0)
    assert wf.thin_grid(ring, 2, whole_world=False)[1, 0] == pytest.approx(0.0)


def test_an_image_gives_the_components_back_within_half_a_step() -> None:
    level = wf.LEVELS[2]  # france
    u, v = wf.decode_component(fixture("france", "U")), wf.decode_component(fixture("france", "V"))
    image = wf.make_image(level, u, v)
    assert (image.width, image.height) == (51, 31) and image.bbox == (-5.5, 47.5, -3.0, 49.0)
    assert image.step_lat == 0.05 and image.stamp == "2026112200-2026112118" and not image.whole_world
    pixels = read_png(image.png)
    for channel, grid in ((0, u), (1, v)):
        expected = wf.thin_grid(grid.values, 2, False)
        back = (pixels[:, :, channel] - 127.5) / 127.5 * image.scale_ms
        assert np.abs(back - expected).max() <= image.scale_ms / 255 + 1e-6
    assert (pixels[:, :, 2] == 255).all()  # a value everywhere in this box
    assert image.scale_ms == max(wf.SCALE_MIN_MS, np.ceil(np.abs(np.stack([wf.thin_grid(u.values, 2, False), wf.thin_grid(v.values, 2, False)])).max()))


def test_where_the_model_has_no_value_the_image_says_so() -> None:
    u = wf.decode_component(fixture("france", "U"))
    v = wf.decode_component(fixture("france", "V"))
    hole = u.values.copy()
    hole[:6, :6] = np.nan
    image = wf.make_image(wf.LEVELS[2], wf.Grid(**{**u.__dict__, "values": hole}), v)
    pixels = read_png(image.png)
    assert (pixels[:3, :3, 2] == 0).all() and (pixels[10:, 10:, 2] == 255).all()


def test_two_components_of_different_grids_or_hours_are_refused() -> None:
    u = wf.decode_component(fixture("france", "U"))
    other = wf.decode_component(fixture("europe", "V"))
    with pytest.raises(ValueError):
        wf.make_image(wf.LEVELS[2], u, other)
    with pytest.raises(ValueError):
        wf.make_image(wf.LEVELS[2], u, u)  # east twice


# ============================================================================
# Time
# ============================================================================


def at(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


def test_the_hour_is_the_nearest_one_and_changes_at_half_past() -> None:
    assert wf.nearest_hour(at("2026-11-22T01:29:59")) == datetime(2026, 11, 22, 1, tzinfo=timezone.utc)
    assert wf.nearest_hour(at("2026-11-22T01:30:00")) == datetime(2026, 11, 22, 2, tzinfo=timezone.utc)
    assert wf.seconds_to_next_hour_change(at("2026-11-22T00:40:00")) == 3000
    assert wf.seconds_to_next_hour_change(at("2026-11-22T01:29:30")) == 60  # never less than a minute


def test_the_runs_tried_are_the_newest_published_then_the_ones_before() -> None:
    now = at("2026-11-22T00:10:00")
    world, _, france = wf.LEVELS
    assert [r.hour for r in cycle_runs(france.cycle_h, france.delay_h, now)] == [21, 18, 15]  # AROME every 3 h, 2 h to publish
    assert [r.hour for r in cycle_runs(world.cycle_h, world.delay_h, now)] == [18, 12, 6]  # ARPEGE every 6 h, 3 h 30 to publish
    assert wf.run_stamp(RUN) == "2026-11-21T18.00.00Z" and wf.image_stamp(VALID, RUN) == "2026112200-2026112118"


def test_the_key_and_the_switch() -> None:
    assert wf.wind_field_key_from_env({}) == (None, None)
    assert wf.wind_field_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY}) == (SAMPLE_KEY, None)
    assert wf.wind_field_key_from_env({"VIGIE_METEOFRANCE_WIND_API_KEY": "B" * 40, "VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY}) == ("B" * 40, None)
    assert wf.wind_field_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY, "VIGIE_WIND_FIELD": "0"}) == (None, None)
    key, problem = wf.wind_field_key_from_env({"VIGIE_METEOFRANCE_API_KEY": "short"})
    assert key is None and problem is not None and "short" not in problem


def test_the_steps_of_a_level_are_every_hour_over_france_and_every_three_hours_elsewhere() -> None:
    now = at("2026-11-22T00:10:00")
    world, europe, france = wf.LEVELS
    c = wf.MeteoFranceWindFieldCollector(SAMPLE_KEY)
    hours_france = [t.strftime("%d %H") for t in c.targets(france, now)]
    assert hours_france[0] == "22 00" and hours_france[-1] == "24 00" and len(hours_france) == 49  # now to +48 h, every hour (the run in use may end before)
    steps_world = c.targets(world, now)
    assert [t.hour for t in steps_world[:3]] == [0, 3, 6] and steps_world[-1] == datetime(2026, 11, 24, 0, tzinfo=timezone.utc)
    assert c.targets(europe, now) == steps_world
    # at 00:40 the hour is 01:00: the steps start at the multiple of 3 h not after it (an earlier image is still the nearest one)
    later = c.targets(world, at("2026-11-22T00:40:00"))
    assert later[0] == datetime(2026, 11, 22, 0, tzinfo=timezone.utc)
    assert not c.can_hold(france, datetime(2026, 11, 21, 21, tzinfo=timezone.utc), datetime(2026, 11, 24, 1, tzinfo=timezone.utc))  # 52 h


# ============================================================================
# The collector
# ============================================================================


def restamp(raw: bytes, run: datetime, valid: datetime) -> bytes:
    """A copy of a real GRIB2 fixture whose run and hour are the ones asked (the portal's files are of the run and hour of the request)."""
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(raw)
        try:
            eccodes.codes_set(handle, "dataDate", int(run.strftime("%Y%m%d")))
            eccodes.codes_set(handle, "dataTime", int(run.strftime("%H%M")))
            step = int(round((valid - run).total_seconds() / 3600))
            eccodes.codes_set(handle, "startStep", step)
            eccodes.codes_set(handle, "endStep", step)
            return bytes(eccodes.codes_get_message(handle))
        finally:
            eccodes.codes_release(handle)


class Wcs:
    """The WCS of the portal: a GetCoverage per component, answered from the fixtures with the run and the hour asked; ``missing``
    runs answer 404, ``failing`` services 500, ``missing_hours`` hours (``(level, hour)``) 404, and ``hour_shift`` gives a file of
    another hour than the one asked."""

    def __init__(self, missing: Optional[set[tuple[str, str]]] = None, failing: Optional[set[str]] = None) -> None:
        self.missing = missing if missing is not None else {("france", "2026-11-21T21.00.00Z")}
        self.failing = failing or set()
        self.missing_hours: set[tuple[str, str]] = set()
        self.hour_shift = 0
        self.asked: list[tuple[str, str, str, str]] = []  # (level, component, run, time)
        self.when: list[tuple[str, float]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["apikey"] == SAMPLE_KEY and SAMPLE_KEY not in str(request.url)  # the key in the header only
        url = urlsplit(str(request.url))
        assert url.path.endswith("/GetCoverage")
        level = next(level.id for level in wf.LEVELS if level.service in url.path)
        query = parse_qs(url.query)
        coverage = query["coverageid"][0]
        component, run = coverage[0], coverage.split("___")[1]
        subsets = query["subset"]
        assert "height(10)" in subsets and query["format"] == ["application/wmo-grib"]
        moment = next(s for s in subsets if s.startswith("time("))
        self.asked.append((level, component, run, moment))
        self.when.append((level, clock.monotonic()))
        if level in self.failing:
            return httpx.Response(500, text="error")
        valid = datetime.strptime(moment[5:-1], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if (level, run) in self.missing or (level, valid.strftime("%Y-%m-%dT%H:%M:%SZ")) in self.missing_hours:
            return httpx.Response(404, text="no such coverage")
        run_dt = datetime.strptime(run, "%Y-%m-%dT%H.%M.%SZ").replace(tzinfo=timezone.utc)
        return httpx.Response(200, content=restamp(fixture(level, component), run_dt, valid + timedelta(hours=self.hour_shift)))


def collector(server: Wcs) -> wf.MeteoFranceWindFieldCollector:
    return wf.MeteoFranceWindFieldCollector(SAMPLE_KEY, http_client=Provider(answer=server).client())


def at_ten_past_midnight(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-22T00:10:00") - SimClock.EPOCH


async def filled(c: wf.MeteoFranceWindFieldCollector, sim_clock: SimClock) -> Fetched:
    """The answer once the background fill is over (the answer made while it ran is served for a minute)."""
    assert await c.field() is not None
    await c.settle()
    sim_clock.advance(61)
    got = await c.field()
    assert got is not None
    return got


async def test_the_first_read_gives_the_hour_and_the_fill_makes_the_whole_axis(sim_clock: SimClock) -> None:
    at_ten_past_midnight(sim_clock)
    server = Wcs()
    c = collector(server)
    first = await c.field()
    assert first is not None and not first.stale and first.value.base == VALID and not first.value.complete
    assert [len(level.frames) for level in first.value.levels] == [1, 1, 1]  # one step of each, two requests: a visitor waits for six
    assert len(server.asked) == 7  # AROME of 21 UTC lacks the hour (one request, the V is not asked), then 18 UTC; two components of each grid
    assert ("france", "U", "2026-11-21T21.00.00Z", "time(2026-11-22T00:00:00Z)") in server.asked
    got = await filled(c, sim_clock)
    assert got.value.complete
    by = {level.level.id: level for level in got.value.levels}
    assert {level.run for level in got.value.levels} == {RUN}
    assert len(by["france"].frames) == 46 and len(by["world"].frames) == 17 and len(by["europe"].frames) == 17
    assert [f.valid.hour for f in by["world"].frames][:4] == [0, 3, 6, 9]
    for level in got.value.levels:
        for frame in level.frames:
            assert c.image(level.level.id, frame.stamp) == frame.png
    # Two components for each frame, once; a pacer between the requests: at most 30 a minute to AROME, 12 to ARPEGE, 45 together.
    keys = [(a[0], a[1], a[3]) for a in server.asked]
    assert len(keys) == len(set(keys)) + 1  # the missing AROME run of 21 UTC
    filling = server.when[7:]
    arome = [t for level_id, t in filling if level_id == "france"]
    arpege = [t for level_id, t in filling if level_id != "france"]
    assert all(len([u for u in arome if t <= u < t + 60]) <= 30 for t in arome)
    assert all(len([u for u in arpege if t <= u < t + 60]) <= 12 for t in arpege)


async def test_the_next_hour_asks_for_what_is_new_only(sim_clock: SimClock) -> None:
    at_ten_past_midnight(sim_clock)
    server = Wcs()
    c = collector(server)
    await filled(c, sim_clock)
    asked = len(server.asked)
    sim_clock.advance(1800)  # 00:41: the hour is 01:00, the files of the portal are still of the runs of 18 UTC
    later = await c.field()
    assert later is not None and later.value.base == datetime(2026, 11, 22, 1, tzinfo=timezone.utc)
    await c.settle()
    sim_clock.advance(61)
    later = await c.field()
    assert later is not None
    france = next(level for level in later.value.levels if level.level.id == "france")
    assert france.frames[-1].valid == datetime(2026, 11, 23, 21, tzinfo=timezone.utc)  # 18 UTC + 51 h: the run in use ends there
    # nothing already made is asked again
    before = {(a[0], a[1], a[2], a[3]) for a in server.asked[:asked]}
    assert not [a for a in server.asked[asked:] if (a[0], a[1], a[2], a[3]) in before and a[2] == "2026-11-21T18.00.00Z"]


async def test_a_new_run_replaces_the_old_one_when_it_has_every_step(sim_clock: SimClock) -> None:
    at_ten_past_midnight(sim_clock)
    server = Wcs(missing=set())  # the AROME of 21 UTC is there
    c = collector(server)
    got = await filled(c, sim_clock)
    france = next(level for level in got.value.levels if level.level.id == "france")
    assert france.run == datetime(2026, 11, 21, 21, tzinfo=timezone.utc)
    # three hours later the run of 00 UTC is published: only a run with every step is served, the one of 21 UTC meanwhile
    sim_clock.advance(3 * 3600)
    now_france = await c.field()
    assert now_france is not None
    await c.settle()
    sim_clock.advance(61)
    got = await c.field()
    assert got is not None
    france = next(level for level in got.value.levels if level.level.id == "france")
    assert france.run == datetime(2026, 11, 22, 0, tzinfo=timezone.utc)


async def test_a_grid_that_fails_is_left_out_and_asked_again_later(sim_clock: SimClock) -> None:
    at_ten_past_midnight(sim_clock)
    server = Wcs(failing={"france"})
    c = collector(server)
    got = await filled(c, sim_clock)
    assert [level.level.id for level in got.value.levels] == ["world", "europe"]
    asked = len(server.asked)
    sim_clock.advance(601)
    server.failing = set()
    later = await filled(c, sim_clock)
    assert [level.level.id for level in later.value.levels] == ["world", "europe", "france"]
    assert {a[0] for a in server.asked[asked:]} == {"france"}  # the two other grids are kept, not asked again


async def test_a_file_of_another_hour_is_not_served_as_this_one(sim_clock: SimClock) -> None:
    at_ten_past_midnight(sim_clock)
    server = Wcs()
    server.hour_shift = 1
    assert await collector(server).field() is None


async def test_with_every_grid_failing_there_is_nothing(sim_clock: SimClock) -> None:
    at_ten_past_midnight(sim_clock)
    assert await collector(Wcs(failing={"france", "europe", "world"})).field() is None


# ============================================================================
# The routes
# ============================================================================


async def test_the_routes(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    at_ten_past_midnight(sim_clock)
    c = collector(Wcs())
    await filled(c, sim_clock)
    client = TestClient(app)

    monkeypatch.setattr(aggregator, "meteofrance_wind_field", None)
    off = client.get("/v1/wind/field").json()
    assert off["status"] == "not_configured" and off["levels"] == [] and "Licence Ouverte" in off["licence"]
    assert client.get("/v1/wind/field/france/2026112200-2026112118.png").status_code == 404

    monkeypatch.setattr(aggregator, "meteofrance_wind_field", c)
    on = client.get("/v1/wind/field")
    assert on.status_code == 200 and on.headers["cache-control"] == "public, max-age=300"
    body = on.json()
    assert body["status"] == "ok" and body["valid_at"] == "2026-11-22T00:00:00Z" and body["stale"] is False
    assert [lv["id"] for lv in body["levels"]] == ["world", "europe", "france"]
    france = body["levels"][2]
    # the shape of before is kept (the site, the application and the card read it): the step nearest to the hour, as one image
    assert france["model"] == "AROME" and france["run_at"] == "2026-11-21T18:00:00Z" and france["min_zoom"] == 5.0
    assert france["bbox"] == [-5.5, 47.5, -3.0, 49.0] and (france["width"], france["height"]) == (51, 31) and france["step_deg"] == 0.05
    assert france["image"] == "/v1/wind/field/france/2026112200-2026112118.png" and france["valid_at"] == "2026-11-22T00:00:00Z"
    assert "AROME" in body["attribution"] and "Licence Ouverte 2.0" in body["attribution"]
    # and the steps of the time axis, added
    assert [f["lead_hours"] for f in france["frames"]] == list(range(46))
    assert france["frames"][0] == {
        "valid_utc": int(VALID.timestamp()),
        "valid_at": "2026-11-22T00:00:00Z",
        "lead_hours": 0,
        "image": "/v1/wind/field/france/2026112200-2026112118.png",
        "scale_ms": france["scale_ms"],
        "size_bytes": france["size_bytes"],
    }
    assert [f["lead_hours"] for f in body["levels"][0]["frames"]][:4] == [0, 3, 6, 9]

    image = client.get(france["image"])
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    assert image.headers["cache-control"] == "public, max-age=86400, immutable" and len(image.content) == france["size_bytes"]
    last = client.get(france["frames"][-1]["image"])
    assert last.status_code == 200
    assert client.get("/v1/wind/field/france/2026112201-2026112100.png").status_code == 404  # an image never made
    assert client.get("/v1/wind/field/mars/2026112200-2026112118.png").status_code == 404
    assert client.get("/v1/wind/field/france/latest.png").status_code == 404


async def test_the_route_says_unavailable_when_nothing_could_be_read(sim_clock: SimClock) -> None:
    at_ten_past_midnight(sim_clock)
    answer = await wind_field.wind_field_map(collector(Wcs(failing={"france", "europe", "world"})), clock.wall())
    assert answer.status == "unavailable" and answer.levels == [] and answer.valid_at == "2026-11-22T00:00:00Z"
