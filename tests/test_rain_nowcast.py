"""The rain every 15 minutes up to 6 hours (``nowcast`` of ``GET /v1/rain/field``, AROME-PI, ADR 0062).

The GRIB2 fixture is a real ``GetCoverage`` answer of Météo-France's WCS (``tests/fixtures/meteofrance_rain_nowcast``) cut to a small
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
from app.collectors import meteofrance_rain_field as rf
from app.collectors import meteofrance_rain_nowcast as nc
from app.collectors.grib import DECODE_LOCK
from app.main import aggregator, app
from app.services import rain_field
from tests.helpers import Provider, SimClock, decode_png_rgba
from tests.test_rain_field import SAMPLE_KEY as RAIN_KEY
from tests.test_rain_field import RainWcs

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "meteofrance_rain_nowcast" / "aromepi-tp15-2026112921-90m.grib2"
SAMPLE_KEY = "N" * 40
RUN = datetime(2026, 11, 29, 21, tzinfo=timezone.utc)
VALID_FIXTURE = datetime(2026, 11, 29, 22, 30, tzinfo=timezone.utc)


def restamp(run: datetime, valid: datetime) -> bytes:
    """A copy of the real file whose run is ``run`` and whose 15 minutes end at ``valid``."""
    minutes = int(round((valid - run).total_seconds() / 60))
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(FIXTURE.read_bytes())
        try:
            eccodes.codes_set(handle, "dataDate", int(run.strftime("%Y%m%d")))
            eccodes.codes_set(handle, "dataTime", int(run.strftime("%H%M")))
            eccodes.codes_set(handle, "startStep", "0m")  # minutes spelt out (a bare number is read as hours); the start first, below the end
            eccodes.codes_set(handle, "endStep", f"{minutes}m")
            eccodes.codes_set(handle, "startStep", f"{minutes - 15}m")
            return bytes(eccodes.codes_get_message(handle))
        finally:
            eccodes.codes_release(handle)


def at(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


# ============================================================================
# Decoding and image
# ============================================================================


def test_a_real_answer_is_read_at_its_place_and_quarter_of_an_hour() -> None:
    grid = nc.decode_quarter_hour(FIXTURE.read_bytes())
    assert grid.short_name == "tp" and grid.run == RUN and grid.valid == VALID_FIXTURE
    assert grid.shape == (151, 251) and (grid.north, grid.west, grid.step_lat, grid.step_lon) == (49.0, -5.5, 0.01, 0.01)
    assert np.isfinite(grid.values).all() and float(grid.values.min()) >= 0.0 and float(grid.values.max()) > 0.0


def test_an_hourly_total_or_something_else_is_refused() -> None:
    with pytest.raises(ValueError):
        nc.decode_quarter_hour(b"<html>quota</html>")
    with pytest.raises(ValueError):
        nc.decode_quarter_hour(FIXTURE.read_bytes() * 2)
    hourly = Path(__file__).resolve().parent / "fixtures" / "meteofrance_rain_field" / "arome-tp-2026112209-05h.grib2"
    with pytest.raises(ValueError, match="15 minutes"):
        nc.decode_quarter_hour(hourly.read_bytes())  # a total over one hour is never shown as the rate of a quarter


def test_the_total_of_15_minutes_becomes_a_rate_per_hour_on_blocks_of_four_by_four() -> None:
    grid = nc.decode_quarter_hour(FIXTURE.read_bytes())
    rate = nc.pooled_rate(grid)
    assert rate.shape == (38, 63) and rate.step_lat == 0.04 and rate.step_lon == 0.04  # 151 and 251 points in blocks of 4 (edges repeated)
    block = grid.values[:4, :4].astype(np.float64)
    assert abs(float(rate.values[0, 0]) - float(block.mean()) * 4.0) < 1e-6  # a total of 15 minutes times 4 is mm an hour
    assert abs(rate.north - (49.0 - 0.015)) < 1e-9 and abs(rate.west - (-5.5 + 0.015)) < 1e-9  # the centre of the first block
    assert float(rate.values.max()) <= float(grid.values.max()) * 4.0 + 1e-6


def test_the_image_is_an_overlay_of_the_rain_colours_with_a_minute_in_its_stamp() -> None:
    image = nc.make_nowcast_image(nc.decode_quarter_hour(FIXTURE.read_bytes()))
    assert image.stamp == "202611292230-2026112921" and image.run == RUN and image.valid == VALID_FIXTURE
    pixels = decode_png_rgba(image.png)
    assert pixels.shape == (image.height, image.width, 4)
    legend = {entry.rgba for entry in rf.RAIN_LEGEND}
    drawn = {tuple(int(v) for v in px) for px in pixels.reshape(-1, 4) if px[3] > 0}
    assert drawn <= {tuple(int(v) for v in rgba) for rgba in legend}


def test_the_key_and_the_switches() -> None:
    assert nc.nowcast_key_from_env({}) == (None, None)
    assert nc.nowcast_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY}) == (SAMPLE_KEY, None)
    assert nc.nowcast_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY, "VIGIE_RAIN_NOWCAST": "0"}) == (None, None)
    assert nc.nowcast_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY, "VIGIE_RAIN_FIELD": "0"}) == (None, None)
    key, problem = nc.nowcast_key_from_env({"VIGIE_METEOFRANCE_API_KEY": "short"})
    assert key is None and problem is not None and "short" not in problem


# ============================================================================
# The collector
# ============================================================================


class PiWcs:
    """The WCS of the portal for ``aromepi``: ``..._PT15M`` with ``time(<seconds after the run>)`` and the box of France."""

    def __init__(self, missing_runs: Optional[set[str]] = None, failing: bool = False) -> None:
        self.missing_runs = missing_runs or set()
        self.failing = failing
        self.asked: list[tuple[str, int]] = []  # (run, seconds)
        self.when: list[float] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["apikey"] == SAMPLE_KEY and SAMPLE_KEY not in str(request.url)
        url = urlsplit(str(request.url))
        assert url.path.endswith("/GetCoverage") and "/aromepi/1.0/wcs/MF-NWP-HIGHRES-AROMEPI-001-FRANCE-WCS/" in url.path
        query = parse_qs(url.query)
        coverage = query["coverageid"][0]
        assert coverage.startswith("TOTAL_PRECIPITATION__GROUND_OR_WATER_SURFACE___") and coverage.endswith("_PT15M")
        assert "long(-6,10.5)" in query["subset"] and "lat(41,51.5)" in query["subset"]
        run = coverage.split("___")[1][: -len("_PT15M")]
        seconds = int(next(s for s in query["subset"] if s.startswith("time("))[5:-1])
        self.asked.append((run, seconds))
        self.when.append(clock.monotonic())
        if self.failing:
            return httpx.Response(500, text="error")
        if run in self.missing_runs:
            return httpx.Response(404, text="no such coverage")
        run_dt = datetime.strptime(run, "%Y-%m-%dT%H.%M.%SZ").replace(tzinfo=timezone.utc)
        return httpx.Response(200, content=restamp(run_dt, run_dt + timedelta(seconds=seconds)))


def collector(server: PiWcs) -> nc.MeteoFranceRainNowcastCollector:
    return nc.MeteoFranceRainNowcastCollector(SAMPLE_KEY, http_client=Provider(answer=server).client())


def at_2210(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T22:10:00") - SimClock.EPOCH


async def filled(c: nc.MeteoFranceRainNowcastCollector, sim_clock: SimClock):  # type: ignore[no-untyped-def]
    assert await c.field() is not None
    await c.settle()
    sim_clock.advance(61)
    got = await c.field()
    assert got is not None
    return got


async def test_the_quarters_of_the_next_six_hours_are_made_from_the_newest_run(sim_clock: SimClock) -> None:
    at_2210(sim_clock)
    # at 22:10 the newest published run (every hour, 20 minutes late) is 21 UTC; 22 UTC comes at 22:20
    server = PiWcs(missing_runs=set())
    c = collector(server)
    first = await c.field()
    assert first is not None and len(first.value.levels[0].frames) == 1 and not first.value.complete
    assert server.asked[0] == ("2026-11-29T21.00.00Z", 75 * 60)  # the quarter that ends at 22:15
    got = await filled(c, sim_clock)
    level = got.value.levels[0]
    assert got.value.complete and level.run == RUN
    valids = [f.valid for f in level.frames]
    assert valids[0] == datetime(2026, 11, 29, 22, 15, tzinfo=timezone.utc) and valids[-1] == datetime(2026, 11, 30, 3, 0, tzinfo=timezone.utc)
    assert all(b - a == timedelta(minutes=15) for a, b in zip(valids, valids[1:], strict=False))  # 6 h of the run end at 03:00: 20 quarters
    assert len(valids) == 20 and len(server.asked) == 20 and len(set(server.asked)) == 20
    assert [f.stamp for f in level.frames][:2] == ["202611292215-2026112921", "202611292230-2026112921"]
    for frame in level.frames:
        assert c.image("france_pi", frame.stamp) == frame.png
    # spaced: at most 12 requests a minute
    assert all(len([u for u in server.when[1:] if t <= u < t + 60]) <= 12 for t in server.when[1:])


async def test_a_new_run_is_taken_when_it_is_out_and_the_old_one_serves_until_then(sim_clock: SimClock) -> None:
    at_2210(sim_clock)
    server = PiWcs()
    c = collector(server)
    await filled(c, sim_clock)
    sim_clock.advance(15 * 60)  # 22:25: the run of 22 UTC is out
    assert await c.field() is not None
    await c.settle()
    sim_clock.advance(61)
    got = await c.field()
    assert got is not None
    level = got.value.levels[0]
    assert level.run == datetime(2026, 11, 29, 22, tzinfo=timezone.utc)
    now_s = clock.wall()  # the simulated clock moved with the requests: the first quarter is the one that ends first from now
    assert level.frames[0].valid.timestamp() == -(-now_s // 900) * 900 and level.frames[0].valid >= datetime(2026, 11, 29, 22, 30, tzinfo=timezone.utc)
    assert level.frames[-1].valid == datetime(2026, 11, 30, 4, 0, tzinfo=timezone.utc)


async def test_a_failing_portal_gives_nothing(sim_clock: SimClock) -> None:
    at_2210(sim_clock)
    assert await collector(PiWcs(failing=True)).field() is None


# ============================================================================
# The route
# ============================================================================


async def test_the_nowcast_is_in_the_rain_answer_and_its_images_have_their_address(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    at_2210(sim_clock)
    hourly = rf.MeteoFranceRainFieldCollector(RAIN_KEY, http_client=Provider(answer=RainWcs()).client())
    quarter = collector(PiWcs())
    await filled(hourly, sim_clock)
    await filled(quarter, sim_clock)
    client = TestClient(app)
    monkeypatch.setattr(aggregator, "meteofrance_rain_field", hourly)

    monkeypatch.setattr(aggregator, "meteofrance_rain_nowcast", None)
    assert client.get("/v1/rain/field").json()["nowcast"] is None  # without the AROME-PI collector the answer is the one of before

    monkeypatch.setattr(aggregator, "meteofrance_rain_nowcast", quarter)
    body = client.get("/v1/rain/field").json()
    now = body["nowcast"]
    assert now is not None and now["run_at"] == "2026-11-29T21:00:00Z" and now["min_zoom"] == 5.0
    assert -5.5 < now["bounds"][0] < -5.4 and -3.1 < now["bounds"][2] < -3.0 and "not a radar" in now["note"].lower()
    assert 18 <= len(now["frames"]) <= 20  # the quarters that end after now, to 03:00 (6 h of the run of 21 UTC)
    first = now["frames"][0]
    assert first["valid_at"] in ("2026-11-29T22:15:00Z", "2026-11-29T22:30:00Z") and first["stamp"].endswith("-2026112921")
    assert first["url"] == f"/v1/rain/field/france_pi/{first['stamp']}.png"
    png = client.get(first["url"])
    assert png.status_code == 200 and png.headers["content-type"] == "image/png"
    assert png.headers["cache-control"] == "public, max-age=86400, immutable" and len(png.content) == first["size_bytes"]
    assert decode_png_rgba(png.content).shape[:2] == (now["height"], now["width"])
    # the hourly levels are untouched by the quarters
    assert [lv["id"] for lv in body["levels"]] == ["world", "europe", "france"]

    assert client.get("/v1/rain/field/france_pi/202611292216-2026112921.png").status_code == 404  # an image never made
    assert client.get("/v1/rain/field/france_pi/2026112922-2026112921.png").status_code == 404  # an hour stamp is not a quarter stamp
    assert client.get("/v1/rain/field/france_pi/latest.png").status_code == 404
    # a rain answer with the quarter-hour part missing is still an answer
    answer = await rain_field.rain_field_map(hourly, clock.wall(), collector(PiWcs(failing=True)))
    assert answer.status == "ok" and answer.nowcast is None
