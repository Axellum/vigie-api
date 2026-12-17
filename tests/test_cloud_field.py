"""The forecast cloud map (``GET /v1/cloud/field``, ADR 0062): AROME's low, medium and high cloud cover, one image an hour.

The GRIB2 fixtures are real ``GetCoverage`` answers of Météo-France's WCS (``tests/fixtures/meteofrance_cloud_field``) cut to a small
box; nothing here touches the network.
"""

from __future__ import annotations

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
from app.collectors import meteofrance_cloud_field as cf
from app.collectors.grib import DECODE_LOCK
from app.main import aggregator, app
from app.services import cloud_field
from tests.helpers import Provider, SimClock, decode_png_rgba, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "meteofrance_cloud_field"
SAMPLE_KEY = "C" * 40
RUN = datetime(2026, 11, 29, 15, tzinfo=timezone.utc)
VALID_FIXTURE = datetime(2026, 11, 29, 20, tzinfo=timezone.utc)
SHORT = {"low": "lcc", "medium": "mcc", "high": "hcc"}


def fixture(layer: str) -> bytes:
    return (FIXTURES / f"arome-{layer}-cloud-2026112915-05h.grib2").read_bytes()


def restamp(raw: bytes, run: datetime, valid: datetime) -> bytes:
    """A copy of a real GRIB2 fixture whose run and hour are the ones asked."""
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


def at(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


# ============================================================================
# Decoding and image
# ============================================================================


@pytest.mark.parametrize("layer", ["low", "medium", "high"])
def test_a_real_answer_of_each_layer_is_read_at_its_place_and_hour(layer: str) -> None:
    grid = cf.decode_cloud(fixture(layer), SHORT[layer])
    assert grid.short_name == SHORT[layer] and grid.run == RUN and grid.valid == VALID_FIXTURE
    assert grid.shape == (61, 101) and (grid.north, grid.west, grid.step_lat, grid.step_lon) == (49.0, -5.5, 0.025, 0.025)
    assert np.isfinite(grid.values).all()
    assert float(grid.values.min()) >= -0.01 and float(grid.values.max()) <= 100.01  # the model goes a hair outside 0-100


def test_what_is_not_the_asked_layer_or_not_one_file_is_refused() -> None:
    with pytest.raises(ValueError, match="not the cloud cover"):
        cf.decode_cloud(fixture("low"), "mcc")
    with pytest.raises(ValueError):
        cf.decode_cloud(b"<html>quota</html>", "lcc")
    with pytest.raises(ValueError, match="2 messages"):
        cf.decode_cloud(fixture("low") + fixture("low"), "lcc")


def test_the_three_layers_become_red_green_blue_and_the_alpha_is_the_domain() -> None:
    low = np.array([[0.0, 50.0], [100.0, np.nan]])
    medium = np.array([[100.0, 50.0], [0.0, 10.0]])
    high = np.array([[20.0, 100.004], [-0.003, 10.0]])  # values a hair outside 0-100 are clamped
    rgba = cf.colorize_cloud(low, medium, high)
    assert rgba.dtype == np.uint8 and rgba.shape == (2, 2, 4)
    assert rgba[0, 0].tolist() == [0, 255, 51, 255]
    assert rgba[0, 1].tolist() == [128, 128, 255, 255]
    assert rgba[1, 0].tolist() == [255, 0, 0, 255]
    assert rgba[1, 1].tolist() == [0, 0, 0, 0]  # no value for one layer: outside the domain


def test_an_image_gives_the_cloud_cover_of_the_grid_back() -> None:
    grids = [cf.decode_cloud(fixture(layer), SHORT[layer]) for layer in ("low", "medium", "high")]
    level = cf.LEVELS[0]
    image = cf.make_cloud_image(level, *grids)
    assert image.stamp == "2026112920-2026112915" and image.run == RUN and image.valid == VALID_FIXTURE
    pixels = decode_png_rgba(image.png)
    assert pixels.shape == (image.height, image.width, 4) and (pixels[:, :, 3] == 255).all()
    west, south, east, north = image.bounds
    assert west == -5.5 and east == -3.0 and 47.5 <= south < north <= 49.0
    # the middle of the image is the cloud cover of the grid at that place, in percent, within the byte
    mid = pixels[image.height // 2, image.width // 2]
    assert 0 <= int(mid[0]) <= 255
    for channel, grid in enumerate(grids):
        assert abs(pixels[:, :, channel].mean() / 255 * 100 - float(np.clip(grid.values, 0, 100).mean())) < 3.0  # the same field, resampled


def test_three_layers_of_different_grids_or_hours_are_refused() -> None:
    low, medium, high = (cf.decode_cloud(fixture(layer), SHORT[layer]) for layer in ("low", "medium", "high"))
    other = cf.decode_cloud(restamp(fixture("high"), RUN, VALID_FIXTURE + timedelta(hours=1)), "hcc")
    with pytest.raises(ValueError, match="same grid"):
        cf.make_cloud_image(cf.LEVELS[0], low, medium, other)
    with pytest.raises(ValueError, match="same grid"):
        cf.make_cloud_image(cf.LEVELS[0], medium, low, high)  # not in the order red, green, blue


def test_the_key_and_the_switch() -> None:
    assert cf.cloud_field_key_from_env({}) == (None, None)
    assert cf.cloud_field_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY}) == (SAMPLE_KEY, None)
    assert cf.cloud_field_key_from_env({"VIGIE_METEOFRANCE_CLOUD_API_KEY": "B" * 40, "VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY}) == ("B" * 40, None)
    assert cf.cloud_field_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY, "VIGIE_CLOUD_FIELD": "0"}) == (None, None)
    key, problem = cf.cloud_field_key_from_env({"VIGIE_METEOFRANCE_API_KEY": "short"})
    assert key is None and problem is not None and "short" not in problem


# ============================================================================
# The collector
# ============================================================================


class CloudWcs:
    """The WCS of the portal for ``LOW/MEDIUM/HIGH_CLOUD_COVER__GROUND_OR_WATER_SURFACE___<run>``."""

    def __init__(self, missing_runs: Optional[set[str]] = None, failing: bool = False) -> None:
        self.missing_runs = missing_runs or set()
        self.failing = failing
        self.asked: list[tuple[str, str, str]] = []  # (layer, run, valid)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["apikey"] == SAMPLE_KEY and SAMPLE_KEY not in str(request.url)
        url = urlsplit(str(request.url))
        assert url.path.endswith("/GetCoverage") and "AROME-0025-FRANCE" in url.path
        query = parse_qs(url.query)
        coverage = query["coverageid"][0]
        layer = coverage.split("_CLOUD_COVER")[0].lower()
        run = coverage.split("___")[1]
        moment = next(s for s in query["subset"] if s.startswith("time("))[5:-1]
        self.asked.append((layer, run, moment))
        if self.failing:
            return httpx.Response(500, text="error")
        if run in self.missing_runs:
            return httpx.Response(404, text="no such coverage")
        run_dt = datetime.strptime(run, "%Y-%m-%dT%H.%M.%SZ").replace(tzinfo=timezone.utc)
        valid = datetime.strptime(moment, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return httpx.Response(200, content=restamp(fixture(layer), run_dt, valid))


def collector(server: CloudWcs) -> cf.MeteoFranceCloudFieldCollector:
    return cf.MeteoFranceCloudFieldCollector(SAMPLE_KEY, http_client=Provider(answer=server).client())


def at_1610(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T16:10:00") - SimClock.EPOCH


async def filled(c: cf.MeteoFranceCloudFieldCollector, sim_clock: SimClock):  # type: ignore[no-untyped-def]
    assert await c.field() is not None
    await c.settle()
    sim_clock.advance(61)
    got = await c.field()
    assert got is not None
    return got


async def test_every_hour_to_48_hours_is_made_from_one_run_with_three_requests_each(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    # AROME of 12 UTC is the newest published at 16:10 (every 3 h, 2 h late); 16 UTC (now) to 16 UTC on the 1st is 49 steps
    server = CloudWcs(missing_runs={"2026-11-29T12.00.00Z"})
    c = collector(server)
    first = await c.field()
    assert first is not None and not first.value.complete and len(first.value.levels[0].frames) == 1
    got = await filled(c, sim_clock)
    assert got.value.complete and got.value.base == datetime(2026, 11, 29, 16, tzinfo=timezone.utc)
    level = got.value.levels[0]
    assert level.run == datetime(2026, 11, 29, 9, tzinfo=timezone.utc)  # the run of 12 UTC was not there: the one before
    assert [f.valid for f in level.frames] == [datetime(2026, 11, 29, 16, tzinfo=timezone.utc) + timedelta(hours=h) for h in range(0, 45)]
    # 09 UTC + 51 h = 12 UTC on the 1st: the 48 hours are the 44 first; three layers for each step, once
    asked = [(layer, valid) for layer, run, valid in server.asked if run == "2026-11-29T09.00.00Z"]
    assert len(asked) == len(set(asked)) == 3 * len(level.frames)
    assert {layer for layer, _valid in asked} == {"low", "medium", "high"}
    for frame in level.frames:
        assert c.image("france", frame.stamp) == frame.png


async def test_the_answer_says_it_is_not_complete_while_the_frames_are_being_made(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    c = collector(CloudWcs(missing_runs={"2026-11-29T12.00.00Z"}))
    first = await cloud_field.cloud_field_map(c, clock.wall())
    assert first.status == "ok" and first.complete is False and len(first.levels[0].frames) == 1
    await filled(c, sim_clock)
    done = await cloud_field.cloud_field_map(c, clock.wall())
    assert done.complete is True and len(done.levels[0].frames) > 1


async def test_a_run_that_fails_leaves_nothing_and_says_so(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    assert await collector(CloudWcs(failing=True)).field() is None
    assert (await cloud_field.cloud_field_map(collector(CloudWcs(failing=True)), clock.wall())).status == "unavailable"


# ============================================================================
# The routes
# ============================================================================


def test_disabled_source_reported_in_health(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIGIE_METEOFRANCE_API_KEY", raising=False)
    monkeypatch.delenv("VIGIE_METEOFRANCE_CLOUD_API_KEY", raising=False)
    service = make_service(tmp_path / "cloud.db")
    off = {item["provider_id"]: item["reason"] for item in service.disabled_sources()}
    assert "meteofrance_cloud_field" in off and "VIGIE_CLOUD_FIELD" in off["meteofrance_cloud_field"]
    assert "meteofrance_rain_nowcast" in off


async def test_cloud_field_routes(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    at_1610(sim_clock)
    c = collector(CloudWcs())
    await filled(c, sim_clock)
    client = TestClient(app)

    monkeypatch.setattr(aggregator, "meteofrance_cloud_field", None)
    off = client.get("/v1/cloud/field").json()
    assert off["status"] == "not_configured" and off["levels"] == [] and "Licence Ouverte 2.0" in off["licence"]
    assert client.get("/v1/cloud/field/france/2026112916-2026112912.png").status_code == 404

    monkeypatch.setattr(aggregator, "meteofrance_cloud_field", c)
    resp = client.get("/v1/cloud/field")
    assert resp.status_code == 200 and resp.headers["cache-control"] == "public, max-age=300"
    body = resp.json()
    assert body["status"] == "ok" and body["stale"] is False and body["projection"] == "mercator"
    assert body["base_at"] == "2026-11-29T16:00:00Z"
    assert body["layers"] == {
        "red": "low", "green": "medium", "blue": "high", "alpha": "model_domain", "scale": "value_percent = byte / 255 * 100",
    }  # fmt: skip
    assert "AROME" in body["attribution"] and "Licence Ouverte 2.0" in body["attribution"] and "forecast" in body["note"]
    assert [lv["id"] for lv in body["levels"]] == ["france"]
    france = body["levels"][0]
    assert france["model"] == "AROME" and france["min_zoom"] == 5.0 and france["run_at"] == "2026-11-29T12:00:00Z"
    assert france["bounds"][0] == -5.5 and france["bounds"][2] == -3.0
    assert [f["lead_hours"] for f in france["frames"]] == list(range(0, 48))  # 12 UTC + 51 h = 15 UTC on the 1st
    first = france["frames"][0]
    assert first["valid_at"] == "2026-11-29T16:00:00Z" and first["url"] == "/v1/cloud/field/france/2026112916-2026112912.png"

    png = client.get(first["url"])
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert png.headers["cache-control"] == "public, max-age=86400, immutable" and len(png.content) == first["size_bytes"]
    pixels = decode_png_rgba(png.content)
    assert pixels.shape[:2] == (france["height"], france["width"]) and (pixels[:, :, 3] == 255).all()

    assert client.get("/v1/cloud/field/france/2026112999-2026112912.png").status_code == 404  # an image never made
    assert client.get("/v1/cloud/field/mars/2026112916-2026112912.png").status_code == 404
    assert client.get("/v1/cloud/field/france/latest.png").status_code == 404
