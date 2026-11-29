"""The forecast wind and rain maps are made before their hour and kept on disk (``map_image_store.py``, ``scheduler._maps_loop``).

The portal is simulated with the recorded answers of ``test_wind_field.py`` and ``test_rain_field.py``; nothing here touches the
network. What is pinned: the images of the next hour are made before the half past and the half past asks nothing more (except a
run that may be published at that moment); a restart reads the images back and asks nothing; the files are only a copy (a file that
does not match is skipped, old files are removed); the scheduler makes a map ahead only when a visitor asked for it within a day.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.collectors import meteofrance_rain_field as rf
from app.collectors import meteofrance_wind_field as wf
from app.collectors.map_image_store import KEEP_S, MapImageStore, map_images_dir_from_env
from app.main import aggregator, app
from app.services import scheduler as scheduler_module
from app.services.scheduler import BackgroundAlertScheduler, seconds_to_hour_change
from tests.helpers import Provider, SimClock
from tests.test_rain_field import SAMPLE_KEY as RAIN_KEY
from tests.test_rain_field import RainWcs
from tests.test_wind_field import SAMPLE_KEY as WIND_KEY
from tests.test_wind_field import Wcs, at

VALID = datetime(2026, 11, 22, 0, tzinfo=timezone.utc)  # the hour of the recorded wind files (run 2026-11-21 18 UTC)


def wind(server: Wcs, store: Optional[MapImageStore] = None) -> wf.MeteoFranceWindFieldCollector:
    return wf.MeteoFranceWindFieldCollector(WIND_KEY, http_client=Provider(answer=server).client(), store=store)


def rain(server: RainWcs, store: Optional[MapImageStore] = None) -> rf.MeteoFranceRainFieldCollector:
    return rf.MeteoFranceRainFieldCollector(RAIN_KEY, http_client=Provider(answer=server).client(), store=store)


def set_time(sim_clock: SimClock, text: str) -> None:
    sim_clock.now = at(text) - SimClock.EPOCH


# ============================================================================
# The wind
# ============================================================================


async def test_the_wind_of_the_next_hour_is_made_before_the_half_past_and_the_half_past_asks_nothing(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-21T23:25:00")
    server = Wcs()
    c = wind(server)
    ready = await c.prepare(VALID, at("2026-11-21T23:30:00"))
    assert ready == 3 and c.last_prepare_error is None
    prepared = len(server.asked)
    # AROME of 21 UTC is not out at 23:25 (asked first, 404, and remembered as missing for 15 minutes), then 18 UTC; every step of the grids
    assert ("france", "U", "2026-11-21T21.00.00Z", "time(2026-11-22T00:00:00Z)") in server.asked
    assert c.image("france", "2026112200-2026112118") is not None  # made, and served as soon as an answer names it

    set_time(sim_clock, "2026-11-21T23:30:02")
    got = await c.field(asked=False)
    assert got is not None and not got.stale and got.value.base == VALID
    assert [level.level.id for level in got.value.levels] == ["world", "europe", "france"]
    assert all(level.frames[0].valid == VALID for level in got.value.levels)
    assert server.asked[prepared:] == []  # the missing run is asked again after 15 minutes, not at the half past
    assert c.last_asked_utc is None  # the scheduler's own read is not a visitor's


async def test_a_wind_grid_that_fails_ahead_is_made_at_the_half_past_as_before(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-21T23:25:00")
    server = Wcs(failing={"france"})
    c = wind(server)
    assert await c.prepare(VALID, at("2026-11-21T23:30:00")) == 2
    assert c.last_prepare_error is not None and "france" in c.last_prepare_error
    server.failing = set()
    set_time(sim_clock, "2026-11-21T23:30:02")
    got = await c.field()
    assert got is not None and [level.level.id for level in got.value.levels] == ["world", "europe", "france"]


async def test_the_wind_is_read_back_from_disk_after_a_restart_and_almost_nothing_is_asked(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, "2026-11-22T00:10:00")
    first = wind(Wcs(), MapImageStore(tmp_path, "wind"))
    assert await first.field() is not None
    await first.settle()
    sim_clock.advance(61)
    before = await first.field()
    assert before is not None and before.value.complete
    files = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    count = sum(len(level.frames) for level in before.value.levels)
    assert len(files) == 2 * count and "wind/france/2026112200-2026112118.png" in files and "wind/world/2026112200-2026112118.json" in files

    sim_clock.advance(300)  # the server restarts
    server = Wcs()
    second = wind(server, MapImageStore(tmp_path, "wind"))
    assert await second.restore() == count
    after = await second.field()
    assert after is not None
    await second.settle()
    # only the newer run of AROME (21 UTC, not out) is looked for: one request
    assert [a[:3] for a in server.asked] == [("france", "U", "2026-11-21T21.00.00Z")]
    assert [(f.level.id, f.stamp, f.bbox, f.scale_ms, f.png) for level in after.value.levels for f in level.frames] == [
        (f.level.id, f.stamp, f.bbox, f.scale_ms, f.png) for level in before.value.levels for f in level.frames
    ]


async def test_the_addresses_of_the_wind_images_stay_valid_across_a_restart(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    set_time(sim_clock, "2026-11-22T00:10:00")
    first = wind(Wcs(), MapImageStore(tmp_path, "wind"))
    client = TestClient(app)
    monkeypatch.setattr(aggregator, "meteofrance_wind_field", first)
    listed = client.get("/v1/wind/field").json()["levels"]
    await first.settle()
    sim_clock.advance(61)
    listed = client.get("/v1/wind/field").json()["levels"]
    assert len(listed[2]["frames"]) > 1
    second = wind(Wcs(), MapImageStore(tmp_path, "wind"))
    await second.restore()
    monkeypatch.setattr(aggregator, "meteofrance_wind_field", second)  # a map that loaded the answer just before the restart
    for level in listed:
        for frame in level["frames"]:
            image = client.get(frame["image"])
            assert image.status_code == 200 and len(image.content) == frame["size_bytes"]


async def test_a_wind_image_of_the_next_hour_kept_on_disk_is_served_at_its_hour(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, "2026-11-21T23:25:00")
    first = wind(Wcs(), MapImageStore(tmp_path, "wind"))
    assert await first.prepare(VALID, at("2026-11-21T23:30:00")) == 3
    set_time(sim_clock, "2026-11-21T23:28:00")  # restart before the half past
    server = Wcs(missing={("france", "2026-11-21T21.00.00Z")})
    second = wind(server, MapImageStore(tmp_path, "wind"))
    assert await second.restore() > 3
    set_time(sim_clock, "2026-11-21T23:30:02")
    got = await second.field()
    assert got is not None and len(got.value.levels) == 3 and all(level.frames[0].valid == VALID for level in got.value.levels)
    await second.settle()
    assert [a[2] for a in server.asked] == ["2026-11-21T21.00.00Z"]  # only the newer AROME run, missing


# ============================================================================
# The rain
# ============================================================================


async def test_the_rain_of_the_next_hour_is_made_before_the_half_past_and_the_half_past_asks_nothing(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-22T13:10:00")
    server = RainWcs()
    c = rain(server)
    assert (await c.field()) is not None
    await c.settle()
    # AROME of 12 UTC is out since 14:00: asked at 14:25 for the hour of 14:30, its steps are made before, while the run of 09 UTC is served
    set_time(sim_clock, "2026-11-22T14:25:00")
    asked = len(server.asked)
    assert await c.prepare(datetime(2026, 11, 22, 15, tzinfo=timezone.utc), at("2026-11-22T14:30:00")) == 3
    assert len(server.asked) > asked
    asked = len(server.asked)
    set_time(sim_clock, "2026-11-22T14:30:02")
    got = await c.field()
    assert got is not None and got.value.base == datetime(2026, 11, 22, 15, tzinfo=timezone.utc)
    assert len(server.asked) == asked  # every frame was made before
    france = next(level for level in got.value.levels if level.level.id == "france")
    assert france.run == datetime(2026, 11, 22, 12, tzinfo=timezone.utc) and france.frames[0].valid == datetime(2026, 11, 22, 16, tzinfo=timezone.utc)
    for level in got.value.levels:
        for frame in level.frames:
            assert c.image(level.level.id, frame.stamp) == frame.png


async def test_a_run_published_at_the_half_past_is_still_taken_then(sim_clock: SimClock) -> None:
    # ARPEGE of 12 UTC is published by 15:30 (delay 3.5 h): asked at 15:25 it is not out, at the half past it is.
    newest = {("world", "2026-11-22T12.00.00Z"), ("europe", "2026-11-22T12.00.00Z")}
    set_time(sim_clock, "2026-11-22T15:25:00")
    server = RainWcs(missing_runs=set(newest))
    c = rain(server)
    assert await c.prepare(datetime(2026, 11, 22, 16, tzinfo=timezone.utc), at("2026-11-22T15:30:00")) == 3
    assert not c._missing_runs  # a run asked before its time is not remembered as missing
    server.missing_runs = set()
    set_time(sim_clock, "2026-11-22T15:30:02")
    assert await c.field() is not None
    await c.settle()
    sim_clock.advance(61)
    got = await c.field()
    assert got is not None
    runs = {level.level.id: level.run for level in got.value.levels}
    assert runs["world"] == runs["europe"] == datetime(2026, 11, 22, 12, tzinfo=timezone.utc)


async def test_the_rain_is_read_back_from_disk_after_a_restart_and_nothing_is_asked(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, "2026-11-22T13:10:00")
    first = rain(RainWcs(), MapImageStore(tmp_path, "rain"))
    assert await first.field() is not None
    await first.settle()
    sim_clock.advance(61)
    before = await first.field()
    assert before is not None and before.value.complete
    sim_clock.advance(300)
    server = RainWcs()
    second = rain(server, MapImageStore(tmp_path, "rain"))
    count = sum(len(level.frames) for level in before.value.levels)
    assert await second.restore() == count
    after = await second.field()
    assert after is not None and server.asked == []
    shape = [[(f.stamp, f.valid, f.bounds, f.png) for f in level.frames] for level in before.value.levels]
    assert [[(f.stamp, f.valid, f.bounds, f.png) for f in level.frames] for level in after.value.levels] == shape
    for level in after.value.levels:
        for frame in level.frames:
            assert second.image(level.level.id, frame.stamp) == frame.png


async def test_the_frames_of_old_runs_and_long_past_steps_are_forgotten_and_their_files_removed(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, "2026-11-22T13:10:00")
    store = MapImageStore(tmp_path, "rain")
    c = rain(RainWcs(), store)
    assert await c.field() is not None
    await c.settle()
    before = len(list((tmp_path / "rain").rglob("*.png")))
    assert before > 0
    # a day and a half later: every frame of this run is long past; the new run's frames are made, the old files go
    set_time(sim_clock, "2026-11-24T13:10:00")
    assert await c.field() is not None
    await c.settle()
    stamps = {p.stem for p in (tmp_path / "rain").rglob("*.png")}
    assert stamps and all(int(stamp.split("-")[0]) >= 2026112409 for stamp in stamps)


# ============================================================================
# The files
# ============================================================================


def test_the_folder_of_the_images() -> None:
    assert map_images_dir_from_env({}) is None
    assert map_images_dir_from_env({"VIGIE_DB_PATH": "/data/vigie.db"}) == Path("/data/map-images")
    assert map_images_dir_from_env({"VIGIE_DB_PATH": "/data/vigie.db", "VIGIE_MAP_IMAGES_DIR": "/cache/maps"}) == Path("/cache/maps")
    assert map_images_dir_from_env({"VIGIE_DB_PATH": "/data/vigie.db", "VIGIE_MAP_IMAGES_DIR": "off"}) is None


def test_a_file_that_does_not_match_is_skipped_and_old_files_are_removed(tmp_path: Path) -> None:
    store = MapImageStore(tmp_path, "wind")
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 40
    now = 1_800_000_000.0
    assert store.save("world", "a", png, {"valid_utc": now})
    assert store.save("world", "old", png, {"valid_utc": now - KEEP_S - 1})
    assert store.save("world", "cut", png, {"valid_utc": now})
    (tmp_path / "wind" / "world" / "cut.png").write_bytes(png[:20])  # a PNG that is not the one its JSON names
    (tmp_path / "wind" / "world" / "bad.json").write_text("{", encoding="utf-8")
    assert store.save("world", "fake", b"GIF89a" + b"x" * 10, {"valid_utc": now})
    found = store.load(now)
    assert [(item.level_id, item.stamp) for item in found] == [("world", "a")]
    assert not (tmp_path / "wind" / "world" / "old.json").exists() and not (tmp_path / "wind" / "world" / "old.png").exists()
    assert not list((tmp_path / "wind").rglob("*.tmp"))


def test_a_folder_that_cannot_be_written_is_only_noted(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    store = MapImageStore(blocker, "wind")  # a folder under a file cannot be made
    assert store.save("world", "a", b"\x89PNG", {"valid_utc": 0}) is False
    assert store.write_errors == 1 and store.last_error is not None
    assert store.load(0.0) == []


def test_a_file_of_an_unknown_grid_or_another_stamp_is_not_read_as_an_image(tmp_path: Path) -> None:
    store = MapImageStore(tmp_path, "wind")
    meta = {
        "level": "world", "run_utc": int(datetime(2026, 11, 21, 18, tzinfo=timezone.utc).timestamp()),
        "valid_utc": int(VALID.timestamp()), "north": 90.0, "west": -180.0, "step_lat": 0.5, "step_lon": 0.5,
        "width": 720, "height": 361, "scale_ms": 20.0, "whole_world": True,
    }  # fmt: skip
    png = b"\x89PNG" + b"x" * 8
    store.save("world", "2026112200-2026112118", png, meta)
    store.save("world", "2026112201-2026112118", png, meta)  # its JSON says another hour
    store.save("mars", "2026112200-2026112118", png, dict(meta, level="mars"))
    stored = store.load(VALID.timestamp())
    assert len(stored) == 3
    images = [image for image in (wf.image_from_stored(item) for item in stored) if image is not None]
    assert [(image.level.id, image.stamp) for image in images] == [("world", "2026112200-2026112118")]
    assert json.loads((tmp_path / "wind" / "world" / "2026112200-2026112118.json").read_text(encoding="utf-8"))["size_bytes"] == len(png)


# ============================================================================
# The scheduler
# ============================================================================


def test_the_hour_changes_at_half_past() -> None:
    assert seconds_to_hour_change(at("2026-11-22T13:25:00")) == 300
    assert seconds_to_hour_change(at("2026-11-22T13:30:00")) == 3600
    assert seconds_to_hour_change(at("2026-11-22T13:31:00")) == 3540


class FakeMap:
    def __init__(self, name: str, asked: Optional[float]) -> None:
        self.provider_id = name
        self.last_asked_utc = asked
        self.last_prepare_error: Optional[str] = None
        self.prepared: list[tuple[datetime, float]] = []
        self.fields: list[bool] = []

    async def prepare(self, valid: datetime, at_unix: float) -> int:
        self.prepared.append((valid, at_unix))
        return 3

    async def field(self, asked: bool = True) -> Any:
        self.fields.append(asked)
        return None


async def test_the_scheduler_makes_ahead_only_the_maps_a_visitor_asked_for_within_a_day(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-22T13:25:00")
    now = clock.wall()
    wanted = FakeMap("meteofrance_wind_field", now - 3600)
    forgotten = FakeMap("meteofrance_rain_field", now - scheduler_module.MAPS_WANTED_S - 1)
    aggregator_stub = SimpleNamespace(meteofrance_wind_field=wanted, meteofrance_rain_field=forgotten)
    scheduler = BackgroundAlertScheduler(aggregator_stub, ws_hub=SimpleNamespace())  # type: ignore[arg-type]
    assert await scheduler.run_maps_prepare() == 3
    assert wanted.prepared == [(datetime(2026, 11, 22, 14, tzinfo=timezone.utc), at("2026-11-22T13:30:00"))]
    assert forgotten.prepared == []
    await scheduler.run_maps_switch()
    assert wanted.fields == [False] and forgotten.fields == []
    status = scheduler.get_status()
    assert status["last_maps_prepared"] == 3 and status["last_maps_error"] is None


async def test_the_scheduler_without_the_maps_does_nothing(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-22T13:25:00")
    scheduler = BackgroundAlertScheduler(SimpleNamespace(meteofrance_wind_field=None, meteofrance_rain_field=None), ws_hub=SimpleNamespace())  # type: ignore[arg-type]
    assert await scheduler.run_maps_prepare() == 0
    await scheduler.run_maps_switch()


async def test_the_scheduler_makes_ahead_the_clouds_and_the_quarter_hour_rain_too(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-22T13:25:00")
    now = clock.wall()
    cloud = FakeMap("meteofrance_cloud_field", now - 60)
    quarter = FakeMap("meteofrance_rain_nowcast", now - 60)
    idle = FakeMap("meteofrance_wind_field", None)  # nobody asked for the wind
    stub = SimpleNamespace(meteofrance_wind_field=idle, meteofrance_rain_field=None, meteofrance_cloud_field=cloud, meteofrance_rain_nowcast=quarter)
    scheduler = BackgroundAlertScheduler(stub, ws_hub=SimpleNamespace())  # type: ignore[arg-type]
    assert await scheduler.run_maps_prepare() == 6  # FakeMap says 3 levels are ready, for each of the two maps
    assert len(cloud.prepared) == 1 and len(quarter.prepared) == 1 and idle.prepared == []
    await scheduler.run_maps_switch()
    assert cloud.fields == [False] and quarter.fields == [False] and idle.fields == []
