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


async def test_the_wind_of_the_next_hour_is_made_before_the_half_past_and_the_half_past_asks_almost_nothing(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-21T23:25:00")
    server = Wcs()
    c = wind(server)
    ready = await c.prepare(VALID, at("2026-11-21T23:30:00"))
    assert ready == 3 and c.last_prepare_error is None
    prepared = len(server.asked)
    # AROME of 21 UTC lacks the hour: asked, then 18 UTC; the two ARPEGE grids of 18 UTC: 1 + 3 x 2 requests
    assert prepared == 7
    assert c.image("france", "2026112200-2026112118") is None  # not served before its hour

    set_time(sim_clock, "2026-11-21T23:30:02")
    got = await c.field(asked=False)
    assert got is not None and not got.stale and got.value.valid == VALID
    assert [i.level.id for i in got.value.images] == ["world", "europe", "france"]
    # Only the run of AROME that a visitor of the half past would have asked first (it was not remembered as missing)
    assert server.asked[prepared:] == [("france", "U", "2026-11-21T21.00.00Z", "time(2026-11-22T00:00:00Z)")]
    for image in got.value.images:
        assert c.image(image.level.id, image.stamp) == image.png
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
    assert got is not None and [i.level.id for i in got.value.images] == ["world", "europe", "france"]


async def test_the_wind_is_read_back_from_disk_after_a_restart_and_nothing_is_asked(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, "2026-11-22T00:10:00")
    first = wind(Wcs(), MapImageStore(tmp_path, "wind"))
    before = await first.field()
    assert before is not None
    files = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert files == [f"wind/{level}/2026112200-2026112118.{ext}" for level in ("europe", "france", "world") for ext in ("json", "png")]

    sim_clock.advance(300)  # the server restarts
    server = Wcs()
    second = wind(server, MapImageStore(tmp_path, "wind"))
    assert await second.restore() == 3
    after = await second.field()
    assert after is not None and server.asked == []
    assert [(i.level.id, i.stamp, i.bbox, i.scale_ms, i.png) for i in after.value.images] == [
        (i.level.id, i.stamp, i.bbox, i.scale_ms, i.png) for i in before.value.images
    ]


async def test_the_addresses_of_the_wind_images_stay_valid_across_a_restart(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    set_time(sim_clock, "2026-11-22T00:10:00")
    first = wind(Wcs(), MapImageStore(tmp_path, "wind"))
    client = TestClient(app)
    monkeypatch.setattr(aggregator, "meteofrance_wind_field", first)
    listed = client.get("/v1/wind/field").json()["levels"]
    second = wind(Wcs(), MapImageStore(tmp_path, "wind"))
    await second.restore()
    monkeypatch.setattr(aggregator, "meteofrance_wind_field", second)  # a map that loaded the answer just before the restart
    for level in listed:
        image = client.get(level["image"])
        assert image.status_code == 200 and len(image.content) == level["size_bytes"]


async def test_a_wind_image_of_the_next_hour_kept_on_disk_is_served_at_its_hour(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, "2026-11-21T23:25:00")
    first = wind(Wcs(), MapImageStore(tmp_path, "wind"))
    assert await first.prepare(VALID, at("2026-11-21T23:30:00")) == 3
    set_time(sim_clock, "2026-11-21T23:28:00")  # restart before the half past
    server = Wcs(missing={("france", "2026-11-21T21.00.00Z")})
    second = wind(server, MapImageStore(tmp_path, "wind"))
    assert await second.restore() == 3
    set_time(sim_clock, "2026-11-21T23:30:02")
    got = await second.field()
    assert got is not None and len(got.value.images) == 3 and {i.valid for i in got.value.images} == {VALID}
    assert [a[2] for a in server.asked] == ["2026-11-21T21.00.00Z"]  # only the newer AROME run, missing


# ============================================================================
# The rain
# ============================================================================


async def test_the_rain_of_the_next_hour_is_made_before_the_half_past_and_the_half_past_asks_nothing(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-11-22T13:10:00")
    server = RainWcs()
    c = rain(server)
    assert (await c.field()) is not None
    set_time(sim_clock, "2026-11-22T13:25:00")
    asked = len(server.asked)
    assert await c.prepare(datetime(2026, 11, 22, 14, tzinfo=timezone.utc), at("2026-11-22T13:30:00")) == 3
    assert len(server.asked) > asked
    asked = len(server.asked)
    set_time(sim_clock, "2026-11-22T13:30:02")
    got = await c.field()
    assert got is not None and got.value.base == datetime(2026, 11, 22, 14, tzinfo=timezone.utc)
    assert len(server.asked) == asked  # every frame was made before
    assert all(len(level.frames) == len(rf.LEAD_HOURS) for level in got.value.levels)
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
    assert not c._missing  # a run asked before its time is not remembered as missing
    server.missing_runs = set()
    set_time(sim_clock, "2026-11-22T15:30:02")
    got = await c.field()
    assert got is not None
    runs = {level.level.id: level.run for level in got.value.levels}
    assert runs["world"] == runs["europe"] == datetime(2026, 11, 22, 12, tzinfo=timezone.utc)


async def test_the_rain_is_read_back_from_disk_after_a_restart_and_nothing_is_asked(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, "2026-11-22T13:10:00")
    first = rain(RainWcs(), MapImageStore(tmp_path, "rain"))
    before = await first.field()
    assert before is not None
    sim_clock.advance(300)
    server = RainWcs()
    second = rain(server, MapImageStore(tmp_path, "rain"))
    assert await second.restore() == 18
    after = await second.field()
    assert after is not None and server.asked == []
    shape = [[(f.stamp, f.lead_hours, f.bounds, f.png) for f in level.frames] for level in before.value.levels]
    assert [[(f.stamp, f.lead_hours, f.bounds, f.png) for f in level.frames] for level in after.value.levels] == shape
    for level in after.value.levels:
        for frame in level.frames:
            assert second.image(level.level.id, frame.stamp) == frame.png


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
