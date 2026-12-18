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

from app import clock, metrics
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


# ============================================================================
# The gateway's grid (``GET /v1/shortterm/grid`` of vigie-meteo)
# ============================================================================

GATEWAY = "http://gateway.test:8000"
G_ROWS, G_COLS = 263, 413  # the gateway's blocks of 0.04 degree over France and Corsica (1051 x 1651 points of 0.01 degree)
G_SOUTH, G_WEST, G_STEP = 41.015, -5.985, 0.04
SPOT = (46.16, -1.15)  # where the fake gateway puts 2 mm in 15 minutes (8 mm/h)


def gateway_body(run_at: datetime, step: int, **changes: object) -> dict[str, object]:
    """An answer of the gateway's ``/v1/shortterm/grid``, as its route writes it (rows from the south)."""
    import base64
    import zlib

    values = np.zeros((G_ROWS, G_COLS), dtype="<f2")
    j, i = round((SPOT[0] - G_SOUTH) / G_STEP), round((SPOT[1] - G_WEST) / G_STEP)
    values[j - 2 : j + 3, i - 2 : i + 3] = 2.0
    body: dict[str, object] = {
        "source_model": "meteofrance-arome-pi",
        "attribution": "Source : Météo-France, modèle AROME-PI",
        "run": run_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "step": step,
        "valid": (run_at + timedelta(minutes=15 * step)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "interval_minutes": 15,
        "quantity": "rain_mm",
        "pool": 4,
        "south": G_SOUTH,
        "west": G_WEST,
        "dlat": G_STEP,
        "dlon": G_STEP,
        "rows": G_ROWS,
        "cols": G_COLS,
        "dtype": "<f2",
        "row_order": "south_to_north",
        "encoding": "zlib+base64",
        "data": base64.b64encode(zlib.compress(values.tobytes())).decode("ascii"),
    }
    body.update(changes)
    return body


class Gateway:
    """The gateway in front of the portal: ``held`` = the runs it keeps; ``mode`` = how it fails when it does."""

    def __init__(self, held: set[datetime], mode: str = "ok") -> None:
        self.held = held
        self.mode = mode
        self.asked: list[tuple[int, int]] = []
        self.portal = PiWcs()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = urlsplit(str(request.url))
        if url.netloc != "gateway.test:8000":
            return self.portal(request)
        assert url.path == "/v1/shortterm/grid" and "apikey" not in request.headers  # the portal's key never goes to the gateway
        query = parse_qs(url.query)
        run_s, step = int(query["run"][0]), int(query["step"][0])
        self.asked.append((run_s, step))
        if self.mode == "down":
            raise httpx.ConnectError("refused", request=request)
        if self.mode == "old":  # a gateway without the route: FastAPI's own 404
            return httpx.Response(404, json={"detail": "Not Found"})
        if self.mode == "error":
            return httpx.Response(500, text="error")
        held = ",".join(str(int(r.timestamp())) for r in sorted(self.held))
        run = datetime.fromtimestamp(run_s, tz=timezone.utc)
        if run not in self.held:
            return httpx.Response(404, json={"detail": "not held"}, headers={"X-Aromepi-Runs": held})
        if self.mode == "garbled":
            return httpx.Response(200, json=gateway_body(run, step, rows=G_ROWS + 1), headers={"X-Aromepi-Runs": held})
        return httpx.Response(200, json=gateway_body(run, step), headers={"X-Aromepi-Runs": held})


def gateway_collector(server: Gateway) -> nc.MeteoFranceRainNowcastCollector:
    return nc.MeteoFranceRainNowcastCollector(SAMPLE_KEY, http_client=Provider(answer=server).client(), gateway_url=GATEWAY + "/")


def test_the_gateways_grid_is_read_as_an_hourly_rate_north_first_at_its_place() -> None:
    valid = RUN + timedelta(minutes=90)
    grid = nc.grid_from_gateway(gateway_body(RUN, 6), RUN, valid)
    assert grid.shape == (G_ROWS, G_COLS) and grid.run == RUN and grid.valid == valid and not grid.whole_world
    assert grid.south == G_SOUTH and grid.west == G_WEST and grid.step_lat == grid.step_lon == G_STEP
    assert grid.north == pytest.approx(G_SOUTH + (G_ROWS - 1) * G_STEP) and grid.east == pytest.approx(G_WEST + (G_COLS - 1) * G_STEP)
    assert float(grid.values.max()) == 8.0 and float(grid.values.sum()) == 25 * 8.0  # 2 mm in 15 minutes = 8 mm/h
    rows, cols = np.nonzero(grid.values)
    lat = grid.north - rows.mean() * grid.step_lat  # first row the northern one
    lon = grid.west + cols.mean() * grid.step_lon
    assert abs(lat - SPOT[0]) < 0.03 and abs(lon - SPOT[1]) < 0.03
    # the same box as the overlay made from the portal's map (blocks of 4 x 4 points of 0.01 degree)
    image = nc.make_rain_image(nc.LEVEL, grid)
    assert image.bounds[0] == pytest.approx(-6.0, abs=0.03) and image.bounds[1] == pytest.approx(41.0, abs=0.03)
    assert image.bounds[2] == pytest.approx(10.5, abs=0.03) and image.bounds[3] == pytest.approx(51.5, abs=0.03)
    assert decode_png_rgba(image.png)[..., 3].any()


@pytest.mark.parametrize(
    "changes",
    [
        {"run": "2026-11-29T20:00:00Z"},
        {"valid": "2026-11-29T22:45:00Z"},
        {"rows": G_ROWS + 1},
        {"rows": 1},
        {"dtype": "<f4"},
        {"row_order": "north_to_south"},
        {"quantity": "gust_kmh"},
        {"data": "not base64 at all"},
        {"dlat": 0.0},
    ],
)
def test_an_answer_of_the_gateway_that_is_not_the_grid_asked_is_refused(changes: dict[str, object]) -> None:
    with pytest.raises(nc.GatewayGridError):
        nc.grid_from_gateway(gateway_body(RUN, 6, **changes), RUN, RUN + timedelta(minutes=90))


def test_negative_or_missing_values_are_refused() -> None:
    import base64
    import zlib

    for bad in (-1.0, float("nan")):
        values = np.full((G_ROWS, G_COLS), bad, dtype="<f2")
        body = gateway_body(RUN, 6, data=base64.b64encode(zlib.compress(values.tobytes())).decode("ascii"))
        with pytest.raises(nc.GatewayGridError):
            nc.grid_from_gateway(body, RUN, RUN + timedelta(minutes=90))


async def test_with_a_gateway_the_quarters_come_from_it_and_the_portal_is_not_asked(sim_clock: SimClock) -> None:
    at_2210(sim_clock)
    server = Gateway(held={RUN})
    c = gateway_collector(server)
    got = await filled(c, sim_clock)
    level = got.value.levels[0]
    assert got.value.complete and level.run == RUN and len(level.frames) == 20
    assert server.portal.asked == [] and c.portal_frames == 0 and c.gateway_frames == 20 and c.last_gateway_error is None
    assert server.asked[0] == (int(RUN.timestamp()), 5)  # the quarter that ends at 22:15 is the 5th step of the run of 21 UTC
    assert len(set(server.asked)) == 20
    assert [f.stamp for f in level.frames][:2] == ["202611292215-2026112921", "202611292230-2026112921"]
    assert all(c.image("france_pi", f.stamp) == f.png for f in level.frames)


async def test_a_run_the_gateway_does_not_hold_yet_waits_and_the_older_one_serves(sim_clock: SimClock) -> None:
    at_2210(sim_clock)
    server = Gateway(held={RUN})
    c = gateway_collector(server)
    await filled(c, sim_clock)
    sim_clock.advance(15 * 60)  # 22:25: the run of 22 UTC is out at the portal, the gateway is still reading it
    assert await c.field() is not None
    await c.settle()
    sim_clock.advance(61)
    got = await c.field()
    assert got is not None and got.value.levels[0].run == RUN  # the run of 21 UTC still serves
    newer = int(datetime(2026, 11, 29, 22, tzinfo=timezone.utc).timestamp())
    assert any(run_s == newer for run_s, _ in server.asked)  # it was asked of the gateway
    assert server.portal.asked == [] and c.portal_frames == 0  # and not of the portal


@pytest.mark.parametrize("mode", ["down", "old", "error", "garbled"])
async def test_when_the_gateway_cannot_give_the_grid_the_portal_is_asked(sim_clock: SimClock, mode: str) -> None:
    at_2210(sim_clock)
    server = Gateway(held={RUN}, mode=mode)
    c = gateway_collector(server)
    got = await filled(c, sim_clock)
    assert got.value.complete and len(got.value.levels[0].frames) == 20
    assert c.gateway_frames == 0 and c.portal_frames == 20 and len(server.portal.asked) == 20
    assert c.last_gateway_error is not None and SAMPLE_KEY not in c.last_gateway_error


def frames_made(source: str) -> float:
    """``vigie_api_rain_nowcast_frames_total{source}`` of the metrics since the start of the process (0 when the series does not exist)."""
    return metrics.REGISTRY.get_sample_value("vigie_api_rain_nowcast_frames_total", {"source": source}) or 0.0


def requests_counted() -> float:
    """``vigie_api_provider_calls_total`` of the collector: the requests it sent to the portal, held to its quota."""
    return metrics.REGISTRY.get_sample_value("vigie_api_provider_calls_total", {"provider": "meteofrance_rain_nowcast"}) or 0.0


async def test_the_steps_read_from_the_gateway_are_counted_as_such_and_are_no_request_to_the_portal(sim_clock: SimClock) -> None:
    """Same reason as the self-hosted Open-Meteo: a step from the gateway sends nothing to the portal, so ``calls_24h`` says 0; this says how many."""
    at_2210(sim_clock)
    c = gateway_collector(Gateway(held={RUN}))
    gateway_before, portal_before, calls_before = frames_made("gateway"), frames_made("portal"), requests_counted()
    await filled(c, sim_clock)
    assert (c.gateway_frames, c.portal_frames) == (20, 0)

    metrics._sync_collectors([c])
    assert frames_made("gateway") == gateway_before + 20
    assert frames_made("portal") == portal_before
    assert requests_counted() == calls_before  # nothing was sent to the portal, so nothing is counted there

    metrics._sync_collectors([c])  # a second scrape counts the same steps once
    assert frames_made("gateway") == gateway_before + 20


async def test_the_steps_read_from_the_portal_are_counted_as_such_and_their_requests_are_too(sim_clock: SimClock) -> None:
    at_2210(sim_clock)
    c = gateway_collector(Gateway(held={RUN}, mode="down"))
    gateway_before, portal_before, calls_before = frames_made("gateway"), frames_made("portal"), requests_counted()
    await filled(c, sim_clock)
    assert (c.gateway_frames, c.portal_frames) == (0, 20)

    metrics._sync_collectors([c])
    assert frames_made("gateway") == gateway_before
    assert frames_made("portal") == portal_before + 20
    assert requests_counted() >= calls_before + 20  # one request to the portal for each step, counted in the quota


async def test_both_series_exist_at_zero_before_any_step_is_made() -> None:
    c = gateway_collector(Gateway(held={RUN}))
    metrics._sync_collectors([c])
    text = metrics.generate_latest(metrics.REGISTRY).decode("utf-8")
    assert 'vigie_api_rain_nowcast_frames_total{source="gateway"}' in text
    assert 'vigie_api_rain_nowcast_frames_total{source="portal"}' in text
