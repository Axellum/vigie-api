"""An impossible number in the answer of a wave buoy is not a measure: it is left out, and the other values stay."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from app.collectors import candhis, meteofrance_buoys, ndbc

FIXTURES = Path(__file__).parent / "fixtures"
CANDHIS = json.loads((FIXTURES / "candhis" / "list-type0-2026-11-09.json").read_text(encoding="utf-8"))
MF_BUOYS = json.loads((FIXTURES / "meteofrance_buoys" / "bouees-2026-11-16.json").read_text(encoding="utf-8"))
NDBC = (FIXTURES / "ndbc" / "latest_obs-2026-11-15.txt").read_text(encoding="utf-8")


def candhis_with(column: str, value: str) -> candhis.Readings:
    damaged = copy.deepcopy(CANDHIS)
    at = damaged["entete"].index(column)
    for row in damaged["results"]:
        row[at] = value
    return candhis.parse_latest(damaged)


@pytest.mark.parametrize("value", ["-9999", "99.99", "998"])
def test_a_candhis_record_with_an_impossible_height_is_left_out(value: str) -> None:
    assert candhis.parse_latest(CANDHIS)
    assert candhis_with("H1/3 (m)", value) == {}


@pytest.mark.parametrize(("column", "name"), [("Hmax (m)", "hmax_m"), ("TH1/3 (s)", "period_s"), ("T. au pic (s)", "peak_period_s"), ("Temp. mer (°C)", "sea_temp_c")])
@pytest.mark.parametrize("value", ["-9999", "998"])
def test_another_impossible_value_of_candhis_is_unknown(column: str, name: str, value: str) -> None:
    whole, read = candhis.parse_latest(CANDHIS), candhis_with(column, value)
    assert read.keys() == whole.keys()
    assert all(getattr(r, name) is None for r in read.values())
    assert {k: r.height_m for k, r in read.items()} == {k: r.height_m for k, r in whole.items()}


@pytest.mark.parametrize(
    ("field", "name"),
    [("haut_vag", "wave_height_m"), ("per_moy_vag", "wave_period_s"), ("ff", "wind_speed_kmh"), ("rafper", "wind_gust_kmh"), ("t", "air_temp_c"), ("pmer", "pressure_hpa")],
)
def test_an_impossible_value_of_a_meteo_france_buoy_is_unknown(field: str, name: str) -> None:
    whole = meteofrance_buoys.parse_buoys(MF_BUOYS)
    assert any(getattr(r, name) is not None for r in whole.values())
    read = meteofrance_buoys.parse_buoys([{**row, field: 1e6} for row in MF_BUOYS])
    assert read.keys() == whole.keys()
    assert all(getattr(r, name) is None for r in read.values())


def ndbc_with(column: str, value: str) -> dict[str, Any]:
    head, units, *rows = NDBC.splitlines()
    at = head.lstrip("#").split().index(column)
    cells = [row.split() for row in rows]
    damaged = [" ".join([*c[:at], value if c[at] != "MM" else "MM", *c[at + 1 :]]) for c in cells]
    return dict(ndbc.parse_latest_obs("\n".join([head, units, *damaged])).readings)


@pytest.mark.parametrize("value", ["99.0", "99.00", "999.0"])
def test_the_99_of_ndbc_is_a_gap_and_not_a_wave(value: str) -> None:
    """NDBC writes a missing height or period as a row of 9 in its other files."""
    assert ndbc_with("WVHT", value) == {}
    read = ndbc_with("DPD", value)
    assert read and all(r.peak_period_s is None for r in read.values())


def test_every_recorded_value_is_still_read() -> None:
    assert len(candhis.parse_latest(CANDHIS)) == len({row[0] for row in CANDHIS["results"] if float(row[2]) < 999})
    assert max(r.height_m for r in ndbc.parse_latest_obs(NDBC).readings.values()) < 30
