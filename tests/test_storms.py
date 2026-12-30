"""The lightning AROME forecasts around a point (``storms`` of ``GET /v1/point``, ADR 0055).

The GRIB2 fixture is a real ``GetCoverage`` answer of Météo-France's WCS (``LIGHTNING_STRIKE_DENSITY_CUMULATED__..._PT1H``) cut to a small
box (``tests/fixtures/meteofrance_lightning``); the fake WCS below answers it with the run and the hour asked. Nothing touches the network.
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

from app.collectors import meteofrance_lightning as ml
from app.collectors.grib import DECODE_LOCK
from app.models.storms import StormHour
from tests.helpers import Provider, SimClock, make_service

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "meteofrance_lightning" / "arome-lightning-2026112906-12h.grib2"
RAIN_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "meteofrance_rain_field" / "arome-tp-2026112209-05h.grib2"
SAMPLE_KEY = "L" * 40
PEAK = (43.975, 0.075)  # the point of the largest value of the fixture


def at(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


def restamp(raw: bytes, run: datetime, valid: datetime, scale: float = 1.0) -> bytes:
    """The fixture with its run and its hour set to ``(run, valid)``, its values times ``scale`` (a storm the late-November file lacks)."""
    end_step = int(round((valid - run).total_seconds() / 3600))
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(raw)
        try:
            eccodes.codes_set(handle, "dataDate", int(run.strftime("%Y%m%d")))
            eccodes.codes_set(handle, "dataTime", int(run.strftime("%H%M")))
            eccodes.codes_set(handle, "startStep", end_step - 1)
            eccodes.codes_set(handle, "endStep", end_step)
            if scale != 1.0:
                values = eccodes.codes_get_values(handle)
                missing = eccodes.codes_get(handle, "missingValue")
                eccodes.codes_set_values(handle, np.where(values == missing, missing, values * scale))
            return bytes(eccodes.codes_get_message(handle))
        finally:
            eccodes.codes_release(handle)


# ============================================================================
# The file and its blocks
# ============================================================================


def test_real_wcs_file_decodes_to_blocks() -> None:
    grid = ml.decode_lightning(FIXTURE.read_bytes())
    assert grid.run == datetime(2026, 11, 29, 6, tzinfo=timezone.utc)
    assert grid.valid == datetime(2026, 11, 29, 18, tzinfo=timezone.utc)
    assert (grid.rows, grid.cols) == (41, 61)
    assert (grid.north, grid.west, grid.step_lat, grid.step_lon) == (44.475, -0.675, 0.025, 0.025)
    assert grid.block == 4 and grid.blocks.shape == (11, 16)
    assert grid.value_at(*PEAK) == pytest.approx(0.0007935, rel=1e-4)
    assert grid.value_at(43.6, -0.5) == 0.0  # read, nothing forecast there
    assert grid.value_at(48.85, 2.35) is None  # outside the box of the file
    assert np.nanmax(grid.blocks) == pytest.approx(0.0007935, rel=1e-4)


def test_another_parameter_or_two_messages_are_refused() -> None:
    with pytest.raises(ValueError, match="not the lightning"):
        ml.decode_lightning(RAIN_FIXTURE.read_bytes())
    with pytest.raises(ValueError, match="2 messages"):
        ml.decode_lightning(FIXTURE.read_bytes() * 2)


def test_blocks_keep_the_largest_value_and_nan_only_where_nothing_was_read() -> None:
    values = np.array([[0.0, 1.0, np.nan], [2.0, 0.5, np.nan], [np.nan, np.nan, np.nan]], dtype=np.float32)
    blocks = ml.reduce_to_blocks(values, 2)
    assert blocks.shape == (2, 2)
    assert blocks[0, 0] == 2.0
    assert np.isnan(blocks[0, 1]) and np.isnan(blocks[1, 0]) and np.isnan(blocks[1, 1])


def test_levels_are_ours_and_said_so() -> None:
    assert [ml.level_of(v) for v in (0.0, 0.09, 0.1, 0.99, 1.0, 4.9, 5.0, 40.0)] == [
        "none", "none", "possible", "possible", "likely", "likely", "strong", "strong",
    ]  # fmt: skip
    assert "our thresholds" in StormHour.model_fields["level"].description


def test_key_and_switch() -> None:
    assert ml.storms_key_from_env({}) == (None, None)
    assert ml.storms_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY}) == (SAMPLE_KEY, None)
    assert ml.storms_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY, "VIGIE_STORMS": "off"}) == (None, None)
    key, problem = ml.storms_key_from_env({"VIGIE_METEOFRANCE_API_KEY": "short"})
    assert key is None and problem is not None and "short" not in problem


def test_runs_and_hours_asked() -> None:
    now = at("2026-11-29T11:31:00")
    runs = ml.candidate_runs(now)
    assert runs == [datetime(2026, 11, 29, h, tzinfo=timezone.utc) for h in (9, 6, 3)]
    hours = ml.wanted_hours(runs[1], now)
    assert hours[0] == datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
    # 48 hours wanted, the run of 06 UTC stops at +51 h (2026-12-01 09 UTC)
    assert hours[-1] == datetime(2026, 12, 1, 9, tzinfo=timezone.utc) and len(hours) == 46
    assert ml.in_arome_domain(*PEAK) and not ml.in_arome_domain(35.7, 139.7)


# ============================================================================
# The block of a point
# ============================================================================


def field_of(values_by_hour: dict[str, float], run: str = "2026-11-29T06:00:00") -> ml.LightningField:
    """A field whose every block holds the value of its hour (per km2)."""
    run_dt = datetime.fromisoformat(run).replace(tzinfo=timezone.utc)
    grids = {}
    for hour, value in values_by_hour.items():
        valid = datetime.fromisoformat(hour).replace(tzinfo=timezone.utc)
        grids[int(valid.timestamp())] = ml.BlockGrid(
            run=run_dt, valid=valid, north=55.4, west=-12.0, step_lat=0.025, step_lon=0.025, block=4, rows=717, cols=1121,
            blocks=np.full((180, 281), value, dtype=np.float32),
        )  # fmt: skip
    return ml.LightningField(run=run_dt, grids=grids)


def test_point_hours_levels_and_span_of_the_next_24_hours() -> None:
    field = field_of(
        {
            "2026-11-29T12:00:00": 0.0,  # past at 12:10
            "2026-11-29T13:00:00": 0.0,
            "2026-11-29T14:00:00": 0.002,  # 0.2 per 100 km2: possible
            "2026-11-29T15:00:00": 0.06,  # 6: strong
            "2026-11-29T16:00:00": 0.0005,  # 0.05: none, inside the span
            "2026-11-29T17:00:00": 0.02,  # 2: likely
            "2026-11-30T14:00:00": 0.5,  # beyond the next 24 hours
        }
    )
    storms = ml.storms_at(field, *PEAK, at("2026-11-29T12:10:00"), "credit")
    assert storms is not None
    assert [h.to_utc for h in storms.hours][0] == at("2026-11-29T13:00:00")
    assert [h.level for h in storms.hours] == ["none", "possible", "strong", "none", "likely", "strong"]
    assert storms.hours[2].lightning_per_100km2 == 6.0
    span = storms.next_24h
    assert span is not None
    assert (span.from_utc, span.to_utc) == (at("2026-11-29T13:00:00"), at("2026-11-29T17:00:00"))
    assert (span.peak_to_utc, span.peak_per_100km2, span.level) == (at("2026-11-29T15:00:00"), 6.0, "strong")
    assert storms.run_utc == at("2026-11-29T06:00:00") and storms.area_km == ml.AREA_KM
    assert storms.attribution == "credit" and "not a warning" in storms.note
    assert ml.compact(storms).hours == [] and ml.compact(storms).next_24h == span


def test_no_lightning_is_zero_and_no_span_and_outside_is_none() -> None:
    field = field_of({"2026-11-29T13:00:00": 0.0, "2026-11-29T14:00:00": 0.0})
    storms = ml.storms_at(field, *PEAK, at("2026-11-29T12:10:00"), "credit")
    assert storms is not None and storms.next_24h is None
    assert [h.lightning_per_100km2 for h in storms.hours] == [0.0, 0.0]
    assert ml.storms_at(field, 35.7, 139.7, at("2026-11-29T12:10:00"), "credit") is None


# ============================================================================
# The collector
# ============================================================================


class LightningWcs:
    """Fake Météo-France WCS answering ``LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___<run>_PT1H``."""

    def __init__(self, missing_runs: Optional[set[str]] = None, failing_hours: Optional[set[str]] = None, scale: float = 1.0) -> None:
        self.missing_runs = missing_runs or set()
        self.failing_hours = failing_hours or set()
        self.scale = scale
        self.published_until: dict[str, str] = {}  # a run being published: its last hour out
        self.failing_runs: set[str] = set()
        self.asked: list[tuple[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["apikey"] == SAMPLE_KEY and SAMPLE_KEY not in str(request.url)
        url = urlsplit(str(request.url))
        assert url.path.endswith(f"/{ml.SERVICE}/GetCoverage")
        query = parse_qs(url.query)
        coverage = query["coverageid"][0]
        assert coverage.startswith("LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___") and coverage.endswith("_PT1H")
        assert query["format"] == ["application/wmo-grib"]
        run_str = coverage.split("___", 1)[1][:-5]
        valid_iso = next(s for s in query["subset"] if s.startswith("time("))[5:-1]
        self.asked.append((run_str, valid_iso))
        if run_str in self.missing_runs:
            return httpx.Response(404, text="not available")
        if valid_iso > self.published_until.get(run_str, "9"):
            return httpx.Response(404, text="not available yet")
        if valid_iso in self.failing_hours or run_str in self.failing_runs:
            return httpx.Response(500, text="upstream error")
        run_dt = datetime.strptime(run_str, "%Y-%m-%dT%H.%M.%SZ").replace(tzinfo=timezone.utc)
        valid_dt = datetime.strptime(valid_iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return httpx.Response(200, content=restamp(FIXTURE.read_bytes(), run_dt, valid_dt, self.scale))


def collector(server: LightningWcs, sim_clock: SimClock) -> ml.MeteoFranceLightningCollector:
    """The collector, its requests spaced on the simulated clock as they are on the real one (the budget of the portal sees them so)."""

    async def sleep(seconds: float) -> None:
        sim_clock.advance(seconds)

    return ml.MeteoFranceLightningCollector(SAMPLE_KEY, http_client=Provider(answer=server).client(), wait_s=30.0, sleep=sleep)


async def test_reads_the_newest_served_run_once_then_only_looks_for_the_next(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T11:31:00") - SimClock.EPOCH
    server = LightningWcs(missing_runs={"2026-11-29T09.00.00Z"}, scale=100.0)  # a storm: 0.079 per km2 at the peak
    c = collector(server, sim_clock)
    storms = await c.storms(*PEAK)
    assert storms is not None and storms.run_utc == at("2026-11-29T06:00:00")
    assert len(storms.hours) == 46 and storms.hours[0].to_utc == at("2026-11-29T12:00:00")
    assert storms.hours[0].lightning_per_100km2 == pytest.approx(7.93, abs=0.02) and storms.hours[0].level == "strong"
    assert storms.next_24h is not None and storms.next_24h.from_utc == at("2026-11-29T11:00:00")
    assert len(server.asked) == 1 + 46  # the 09 UTC run missing, then every hour of the 06 UTC one

    # Another point, a few minutes later: from memory.
    sim_clock.advance(300)
    assert await c.storms(43.6, -0.5) is not None and len(server.asked) == 47

    # Half an hour later the 09 UTC run is still missing (asked again after 15 minutes): one request, the hours are kept.
    sim_clock.advance(ml.FRESH_S)
    again = await c.storms(*PEAK)
    assert again is not None and again.run_utc == at("2026-11-29T06:00:00")
    assert server.asked[47:] == [("2026-11-29T09.00.00Z", "2026-11-30T13:00:00Z")]  # the hour that ends the next 24


async def test_a_new_run_is_read_whole_and_a_failing_hour_is_left_out(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T12:10:00") - SimClock.EPOCH
    server = LightningWcs(failing_hours={"2026-11-29T20:00:00Z"})
    c = collector(server, sim_clock)
    storms = await c.storms(*PEAK)
    assert storms is not None and storms.run_utc == at("2026-11-29T09:00:00")
    assert at("2026-11-29T20:00:00") not in [h.to_utc for h in storms.hours]
    assert len(storms.hours) == 47 and storms.next_24h is None  # the real late-November file: under 0.1 per 100 km2


async def test_a_run_being_published_waits_for_the_next_24_hours(sim_clock: SimClock) -> None:
    """2026-12-30, 15:13 UTC: the run of 12 UTC stopped at 18 UTC, and a strong storm forecast for the night was gone from the answer."""
    sim_clock.now = at("2026-11-29T12:10:00") - SimClock.EPOCH
    server = LightningWcs(missing_runs={"2026-11-29T09.00.00Z"}, scale=100.0)
    c = collector(server, sim_clock)
    before = await c.storms(*PEAK)
    assert before is not None and before.run_utc == at("2026-11-29T06:00:00") and before.next_24h is not None

    server.missing_runs.clear()
    server.published_until["2026-11-29T09.00.00Z"] = "2026-11-29T18:00:00Z"
    sim_clock.advance(ml.FRESH_S + 60)
    asked = len(server.asked)
    during = await c.storms(*PEAK)
    assert server.asked[asked:] == [("2026-11-29T09.00.00Z", "2026-11-30T13:00:00Z")]  # looked for, and not out yet
    assert during is not None and during.run_utc == at("2026-11-29T06:00:00")
    assert during.next_24h == before.next_24h and during.next_24h_until_utc is None

    server.published_until.clear()
    sim_clock.advance(ml.FRESH_S + 60)
    after = await c.storms(*PEAK)
    assert after is not None and after.run_utc == at("2026-11-29T09:00:00") and after.next_24h_until_utc is None


async def test_a_start_while_a_run_is_published_reads_the_run_before(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T12:10:00") - SimClock.EPOCH
    server = LightningWcs(scale=100.0)
    server.published_until["2026-11-29T09.00.00Z"] = "2026-11-29T18:00:00Z"
    storms = await collector(server, sim_clock).storms(*PEAK)
    assert storms is not None and storms.run_utc == at("2026-11-29T06:00:00")
    assert storms.next_24h is not None and storms.next_24h_until_utc is None


async def test_a_start_while_the_last_run_fails_reads_the_run_before_and_soon_asks_again(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T12:10:00") - SimClock.EPOCH
    server = LightningWcs(scale=100.0)
    server.failing_runs.add("2026-11-29T09.00.00Z")
    c = collector(server, sim_clock)
    storms = await c.storms(*PEAK)
    assert storms is not None and storms.run_utc == at("2026-11-29T06:00:00") and storms.next_24h is not None

    # Ten minutes later it fails again: what is held answers, and the failure is counted.
    sim_clock.advance(ml.RETRY_INCOMPLETE_S + 60)
    again = await c.storms(*PEAK)
    assert again is not None and again.run_utc == at("2026-11-29T06:00:00") and c.consecutive_failures == 1

    server.failing_runs.clear()
    sim_clock.advance(ml.RETRY_INCOMPLETE_S + 60)
    last = await c.storms(*PEAK)
    assert last is not None and last.run_utc == at("2026-11-29T09:00:00")


async def test_the_probed_hour_is_the_last_one_of_the_next_24(sim_clock: SimClock) -> None:
    """One hour short, the run waits; with that hour, it is taken and nothing of the next 24 hours is missing."""
    for last, run in (("2026-11-30T12:00:00Z", "06"), ("2026-11-30T13:00:00Z", "09")):
        sim_clock.now = at("2026-11-29T12:10:00") - SimClock.EPOCH
        server = LightningWcs(scale=100.0)
        server.published_until["2026-11-29T09.00.00Z"] = last
        storms = await collector(server, sim_clock).storms(*PEAK)
        assert storms is not None and storms.run_utc == at(f"2026-11-29T{run}:00:00") and storms.next_24h_until_utc is None


async def test_an_hour_the_new_run_cannot_give_is_kept_from_the_run_before(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T12:10:00") - SimClock.EPOCH
    server = LightningWcs(missing_runs={"2026-11-29T09.00.00Z"}, scale=100.0)
    c = collector(server, sim_clock)
    assert await c.storms(*PEAK) is not None

    server.missing_runs.clear()
    server.failing_hours.add("2026-11-29T20:00:00Z")
    server.scale = 1.0  # the new run forecasts next to none: under 0.1 per 100 km2
    sim_clock.advance(ml.FRESH_S + 60)
    mixed = await c.storms(*PEAK)
    assert mixed is not None and mixed.run_utc == at("2026-11-29T06:00:00")  # the older of the two runs told
    assert [h.to_utc for h in mixed.hours if h.level != "none"] == [at("2026-11-29T20:00:00")]
    assert mixed.next_24h is not None and mixed.next_24h.level == "strong" and mixed.next_24h_until_utc is None

    # Asked again ten minutes later, alone: the new run is then whole.
    server.failing_hours.clear()
    asked = len(server.asked)
    sim_clock.advance(ml.RETRY_INCOMPLETE_S + 60)
    whole = await c.storms(*PEAK)
    assert whole is not None and whole.run_utc == at("2026-11-29T09:00:00") and whole.next_24h is None
    assert server.asked[asked:] == [("2026-11-29T09.00.00Z", "2026-11-29T20:00:00Z")]


async def test_nothing_read_is_none_and_the_key_never_leaks(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T12:10:00") - SimClock.EPOCH
    server = LightningWcs(missing_runs={"2026-11-29T09.00.00Z", "2026-11-29T06.00.00Z", "2026-11-29T03.00.00Z"})
    c = collector(server, sim_clock)
    assert await c.storms(*PEAK) is None
    assert SAMPLE_KEY not in (c.last_error or "")
    assert await c.storms(35.7, 139.7) is None


async def test_point_answer_carries_storms_full_and_compact(sim_clock: SimClock, tmp_path: Path) -> None:
    sim_clock.now = at("2026-11-29T12:10:00") - SimClock.EPOCH
    service = make_service(tmp_path / "storms.db", meteofrance_lightning=collector(LightningWcs(scale=100.0), sim_clock))
    full = await service.build_point_response(*PEAK, compact=False)
    assert full.storms is not None and len(full.storms.hours) == 48 and full.storms.next_24h is not None
    compact = await service.build_point_response(*PEAK, compact=True)
    assert compact.storms is not None and compact.storms.hours == [] and compact.storms.next_24h == full.storms.next_24h
    far = await service.build_point_response(35.7, 139.7, compact=False)
    assert far.storms is None


def test_disabled_source_reported_in_health(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIGIE_METEOFRANCE_API_KEY", raising=False)
    service = make_service(tmp_path / "storms-off.db")
    off = {item["provider_id"]: item["reason"] for item in service.disabled_sources()}
    assert "meteofrance_lightning" in off and "VIGIE_STORMS" in off["meteofrance_lightning"]


def test_hours_wanted_stay_inside_the_run() -> None:
    run = datetime(2026, 11, 29, 6, tzinfo=timezone.utc)
    late = (run + timedelta(hours=50, minutes=10)).timestamp()
    assert ml.wanted_hours(run, late) == [run + timedelta(hours=51)]
    assert ml.wanted_hours(run, (run + timedelta(hours=52)).timestamp()) == []
