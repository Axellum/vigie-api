"""A filler (-9999) in an answer of Open-Meteo is not an excellent air, nor a dry river: it is unknown."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from app.collectors.flood_air import NullDischargeError, OpenMeteoAirQualityCollector, OpenMeteoFloodCollector

FLOOD = json.loads((Path(__file__).parent / "fixtures" / "open_meteo_flood" / "discharge_paris.json").read_text(encoding="utf-8"))
CURRENT = {
    "european_aqi": ("european_aqi", 31),
    "us_aqi": ("us_aqi", 42),
    "pm2_5": ("pm2_5_ugm3", 8.0),
    "pm10": ("pm10_ugm3", 14.0),
    "uv_index": ("uv_index", 3.0),
    "dust": ("dust_ugm3", 1.0),
}
HOURLY = {"pm2_5": 8.0, "pm10": 14.0, "ozone": 60.0, "nitrogen_dioxide": 12.0, "dust": 1.0, "european_aqi": 31}


def _air() -> dict[str, Any]:
    return {
        "utc_offset_seconds": 0,
        "current": {"time": "2026-12-27T10:00", **{name: good for name, (_, good) in CURRENT.items()}},
        "hourly": {"time": ["2026-12-27T10:00", "2026-12-27T11:00"], **{name: [good] * 2 for name, good in HOURLY.items()}},
    }


@pytest.mark.parametrize("name", CURRENT)
@pytest.mark.parametrize("bad", [-9999.0, 9999999.0])
def test_an_impossible_value_of_the_air_is_unknown(name: str, bad: float) -> None:
    payload = _air()
    payload["current"][name] = bad
    if name in payload["hourly"]:  # the hour stands in for a missing current value
        payload["hourly"][name] = [bad] * 2
    status = OpenMeteoAirQualityCollector.parse_response(payload)
    assert getattr(status, CURRENT[name][0]) is None
    assert status.ash_or_dust_warning is False


@pytest.mark.parametrize("name", HOURLY)
@pytest.mark.parametrize("bad", [-9999.0, 9999999.0])
def test_an_impossible_hour_of_the_air_is_unknown(name: str, bad: float) -> None:
    payload = _air()
    payload["hourly"][name][1] = bad
    hours = OpenMeteoAirQualityCollector.parse_hourly(payload)
    assert hours is not None and getattr(hours[0], name) == HOURLY[name] and getattr(hours[1], name) is None


def test_the_worst_dust_storms_and_a_rounding_under_zero_are_kept() -> None:
    payload = _air()
    payload["current"].update(pm10=15_000.0, european_aqi=1500, dust=-0.01)
    status = OpenMeteoAirQualityCollector.parse_response(payload)
    assert (status.pm10_ugm3, status.european_aqi, status.dust_ugm3) == (15_000.0, 1500, 0.0)


@pytest.mark.parametrize(("name", "day"), [("river_discharge", 0), ("river_discharge_max", 3)])
@pytest.mark.parametrize("bad", [-9999.0, 1e9])
def test_an_impossible_discharge_is_unavailable_and_not_a_dry_river(name: str, day: int, bad: float) -> None:
    payload = copy.deepcopy(FLOOD)
    payload["daily"][name][day] = bad
    with pytest.raises(NullDischargeError):
        OpenMeteoFloodCollector.parse_response(payload)


def test_an_impossible_mean_leaves_the_mean_and_the_ratio_unknown() -> None:
    payload = copy.deepcopy(FLOOD)
    payload["daily"]["river_discharge_mean"][2] = -9999.0
    status = OpenMeteoFloodCollector.parse_response(payload)
    assert status.river_discharge_mean_m3s is None and status.anomaly_ratio is None and status.river_discharge_m3s is not None
