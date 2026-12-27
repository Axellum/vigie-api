"""A damaged answer of NOAA SWPC makes neither a storm nor a calm, and no night without aurora."""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from app import clock
from app.collectors.aurora import SWPCKpForecastCollector, SWPCOvationCollector, SWPCSolarWindCollector
from app.collectors.space_weather import NOAASWPCCollector
from tests.helpers import Provider

FIXTURES = Path(__file__).parent / "fixtures" / "swpc"
OVATION = json.loads(gzip.decompress((FIXTURES / "ovation_aurora_latest.json.gz").read_bytes()))
FORECAST = json.loads((FIXTURES / "noaa-planetary-k-index-forecast.json").read_text(encoding="utf-8"))
WIND = json.loads((FIXTURES / "propagated-solar-wind-1-hour.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("value", [99, 9.5, -1, -9999])
def test_a_number_that_is_no_kp_is_not_a_storm_nor_a_calm(value: float) -> None:
    rows = [{"time_tag": "2026-12-27T03:00:00", "Kp": 2.33}, {"time_tag": "2026-12-27T06:00:00", "Kp": value}]
    status = NOAASWPCCollector.parse_kp_json(rows)
    assert status.solar_kp == 2.3 and status.measured_utc == int(datetime(2026, 12, 27, 3, tzinfo=timezone.utc).timestamp())
    with pytest.raises(ValueError):
        NOAASWPCCollector.parse_kp_json(rows[1:])


@pytest.mark.parametrize(("age_h", "kp"), [(1, 6.3), (6, 6.3), (48, None)])
async def test_a_kp_of_two_days_ago_is_not_the_kp_now(age_h: int, kp: Any) -> None:
    start = datetime.fromtimestamp(clock.wall() - age_h * 3600, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    collector = NOAASWPCCollector(Provider([{"time_tag": start, "Kp": 6.33}]).client())
    status = await collector.fetch()
    assert status.solar_kp == kp and (status.solar_storm_level is None) == (kp is None)
    assert collector.consecutive_failures == 0


def test_an_interval_of_the_forecast_that_is_no_kp_is_left_out() -> None:
    whole = SWPCKpForecastCollector.parse(FORECAST)
    read = SWPCKpForecastCollector.parse([{**FORECAST[0], "kp": 99}, {**FORECAST[1], "kp": -1}, *FORECAST[2:]])
    assert read == whole[2:]


def test_the_top_and_the_bottom_of_the_scale_are_kept() -> None:
    assert [i.kp for i in SWPCKpForecastCollector.parse([{**FORECAST[0], "kp": 9.0}, {**FORECAST[1], "kp": 0.0}])] == [9.0, 0.0]


def test_a_grid_without_the_north_is_refused_and_not_a_night_without_aurora() -> None:
    whole = SWPCOvationCollector.parse(OVATION)
    assert max(whole.value_at(65, lon) for lon in range(360)) > 0
    with pytest.raises(ValueError, match="readable cells"):
        SWPCOvationCollector.parse({**OVATION, "coordinates": [row for row in OVATION["coordinates"] if row[1] < 30]})


@pytest.mark.parametrize("gone", [lambda row: row[1] == 65, lambda row: (row[0], row[1]) == (10, 65)])
def test_a_grid_with_any_cell_missing_is_refused(gone: Any) -> None:
    with pytest.raises(ValueError, match="readable cells"):
        SWPCOvationCollector.parse({**OVATION, "coordinates": [row for row in OVATION["coordinates"] if not gone(row)]})


def test_a_grid_that_repeats_its_south_is_not_whole() -> None:
    south = [row for row in OVATION["coordinates"] if row[1] < 30]
    with pytest.raises(ValueError, match="readable cells"):
        SWPCOvationCollector.parse({**OVATION, "coordinates": south * 2})


@pytest.mark.parametrize("value", [256, 1e6, -9999])
def test_an_intensity_no_cell_can_hold_is_refused(value: float) -> None:
    with pytest.raises(ValueError, match="readable cells"):
        SWPCOvationCollector.parse({**OVATION, "coordinates": [[lon, lat, value] for lon, lat, _ in OVATION["coordinates"]]})


@pytest.mark.parametrize("value", [-9999.0, 99999.0])
def test_an_impossible_solar_wind_is_unknown(value: float) -> None:
    def read(column: str) -> Any:
        at = WIND[0].index(column)
        return SWPCSolarWindCollector.parse([WIND[0], *([*row[:at], value, *row[at + 1 :]] for row in WIND[1:])])

    with pytest.raises(ValueError):
        read("speed")
    whole = SWPCSolarWindCollector.parse(WIND)
    for column, name in (("density", "density_cm3"), ("bt", "bt_nt"), ("bz", "bz_nt")):
        damaged = read(column)
        assert getattr(whole, name) is not None and getattr(damaged, name) is None and damaged.speed_km_s == whole.speed_km_s
