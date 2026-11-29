"""The engine of the forecast maps (``app/collectors/map_frames.py``, ADR 0062): steps, runs, stamps, the pacing of the portal requests."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import clock
from app.collectors import map_frames as mf
from app.collectors.meteofrance_lightning import SERVICE as LIGHTNING_SERVICE
from tests.helpers import SimClock, make_service


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def test_steps_are_multiples_of_the_step_from_the_epoch() -> None:
    three_hours = 3 * 3600
    assert mf.floor_to_step(utc("2026-11-22T01:00:00"), three_hours) == utc("2026-11-22T00:00:00")
    assert mf.floor_to_step(utc("2026-11-22T03:00:00"), three_hours) == utc("2026-11-22T03:00:00")
    assert mf.ceil_to_step(utc("2026-11-22T03:00:01"), three_hours) == utc("2026-11-22T06:00:00")
    assert mf.ceil_to_step(utc("2026-11-22T22:10:00"), 900) == utc("2026-11-22T22:15:00")
    steps = mf.steps_between(utc("2026-11-22T00:00:00"), utc("2026-11-22T10:00:00"), three_hours)
    assert [step.hour for step in steps] == [0, 3, 6, 9]
    window = mf.hours_of_window(utc("2026-11-22T00:00:00"), utc("2026-11-22T00:00:00"), 3600)
    assert len(window) == 49 and window[-1] == utc("2026-11-24T00:00:00")  # now to +48 h, both included


def test_the_hour_is_the_nearest_one_and_changes_at_half_past() -> None:
    assert mf.nearest_hour(utc("2026-11-22T01:29:59").timestamp()) == utc("2026-11-22T01:00:00")
    assert mf.nearest_hour(utc("2026-11-22T01:30:00").timestamp()) == utc("2026-11-22T02:00:00")
    assert mf.seconds_to_next_hour_change(utc("2026-11-22T00:40:00").timestamp()) == 3000
    assert mf.seconds_to_next_hour_change(utc("2026-11-22T01:29:30").timestamp()) == 60  # never less than a minute


def test_the_runs_tried_are_the_newest_published_then_the_ones_before() -> None:
    now = utc("2026-11-22T13:10:00").timestamp()
    assert [run.hour for run in mf.cycle_runs(3, 2.0, now)] == [9, 6, 3]  # AROME: every 3 h, published 2 h late
    assert [run.hour for run in mf.cycle_runs(6, 3.5, now)] == [6, 0, 18]  # ARPEGE: every 6 h, 3 h 30 late
    assert [run.hour for run in mf.cycle_runs(1, 20 / 60, utc("2026-11-22T22:10:00").timestamp())] == [21, 20, 19]  # AROME-PI: every hour
    assert [run.hour for run in mf.cycle_runs(1, 20 / 60, utc("2026-11-22T22:25:00").timestamp())] == [22, 21, 20]


def test_an_image_stamp_names_its_step_and_its_run_and_never_serves_two_images() -> None:
    assert mf.image_stamp(utc("2026-11-22T14:00:00"), utc("2026-11-22T09:00:00")) == "2026112214-2026112209"
    assert mf.image_stamp(utc("2026-11-29T22:15:00"), utc("2026-11-29T21:00:00"), minutes=True) == "202611292215-2026112921"
    assert mf.image_stamp(utc("2026-11-22T14:00:00"), utc("2026-11-22T06:00:00")) != mf.image_stamp(utc("2026-11-22T14:00:00"), utc("2026-11-22T09:00:00"))


def test_the_rates_to_the_portal_stay_under_its_plan_and_the_budget() -> None:
    rates = mf.PORTAL_REQUESTS_PER_MINUTE
    assert all(rate <= 50 for rate in rates.values())  # the portal's plan for each API
    assert rates["arome"] + rates["arpege"] <= 45  # the budget of the two APIs together (``budget.py``)
    assert mf.pacer_for("arome/1.0/wcs/MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS") is mf.PACERS["arome"]
    assert mf.pacer_for("arpege/1.0/wcs/MF-NWP-GLOBAL-ARPEGE-025-GLOBE-WCS") is mf.PACERS["arpege"]
    assert mf.pacer_for("aromepi/1.0/wcs/MF-NWP-HIGHRES-AROMEPI-001-FRANCE-WCS") is mf.PACERS["aromepi"]
    assert mf.pacer_for(LIGHTNING_SERVICE) is mf.PACERS["arome"]  # the lightning of ADR 0055 shares the AROME pacing


async def test_each_reader_takes_the_next_slot_of_the_api(sim_clock: SimClock) -> None:
    pacer = mf.Pacer(30.0)  # one request every two seconds
    start = clock.monotonic()
    stamps: list[float] = []

    async def reader() -> None:
        await pacer.wait()
        stamps.append(clock.monotonic() - start)

    await asyncio.gather(*(reader() for _ in range(5)))
    assert sorted(stamps) == [0.0, 2.0, 4.0, 6.0, 8.0]  # five readers at once, two seconds apart
    sim_clock.advance(100)
    await pacer.wait()
    assert clock.monotonic() - start == 108.0  # a long idle time keeps no credit: the next one goes at once, then the pace


async def test_no_pacing_without_an_interval() -> None:
    pacer = mf.Pacer(60.0)
    pacer.interval_s = 0.0
    await asyncio.wait_for(asyncio.gather(*(pacer.wait() for _ in range(50))), 1.0)


def test_the_four_map_collectors_of_a_service_share_their_budgets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_METEOFRANCE_API_KEY", "K" * 40)
    for name in ("VIGIE_METEOFRANCE_WIND_API_KEY", "VIGIE_METEOFRANCE_RAIN_API_KEY", "VIGIE_METEOFRANCE_CLOUD_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    service = make_service(tmp_path / "maps.db")
    assert service.meteofrance_wind_field is not None and service.meteofrance_rain_field is not None
    assert service.meteofrance_cloud_field is not None and service.meteofrance_rain_nowcast is not None
    shared = service.meteofrance_wind_field.budget
    assert service.meteofrance_rain_field.budget is shared and service.meteofrance_cloud_field.budget is shared
    assert service.meteofrance_rain_nowcast.budget is not shared  # AROME-PI is another API, with its own 50 a minute
    assert not [item for item in service.disabled_sources() if item["provider_id"] in ("meteofrance_cloud_field", "meteofrance_rain_nowcast")]


def test_the_fresh_time_of_an_answer_is_short_while_a_run_is_being_read(sim_clock: SimClock) -> None:
    from app.collectors.meteofrance_cloud_field import MeteoFranceCloudFieldCollector
    from app.collectors.meteofrance_rain_nowcast import MeteoFranceRainNowcastCollector

    cloud = MeteoFranceCloudFieldCollector("C" * 40)
    now = utc("2026-11-22T13:10:00").timestamp()
    assert cloud.fresh_for(now, False) == mf.INCOMPLETE_FRESH_S == 60
    assert cloud.fresh_for(now, True) == mf.COMPLETE_FRESH_S  # 15 minutes, 20 minutes before the half past
    assert cloud.fresh_for(utc("2026-11-22T13:25:00").timestamp(), True) == 300  # not past the hour change
    quarter = MeteoFranceRainNowcastCollector("N" * 40)
    assert quarter.fresh_for(utc("2026-11-22T13:07:30").timestamp(), True) == 450  # until the next quarter of an hour
    assert quarter.fresh_for(utc("2026-11-22T13:07:30").timestamp(), False) == 60.0
