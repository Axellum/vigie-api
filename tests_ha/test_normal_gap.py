"""The "gap to the normal" sensor: today's forecast maximum against the normal maximum of the month, and a record beaten.

The entity is read with the answers recorded at Biarritz on 2026-11-22 (forecast 18.1 / 13.3 °C, normals of November 15.4 /
7.9 °C, records 27.8 °C on 2020-11-01 and -5.7 °C on 1988-11-23). The judgement itself is tried on days BUILT for the test.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vigie.normal_gap import VERDICTS, normal_gap

from .conftest import NORMALS, POINT, recorded, setup_entry

GAP = "sensor.vigie_test_gap_to_the_normal"


@pytest.fixture(autouse=True)
def _frozen(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-22T13:12:00+00:00")  # just after the recorded answers


def day(tmax: float | None, tmin: float | None, date: str = "2026-11-22") -> dict[str, Any]:
    return {"daily": [{"date": date, "tmax": tmax, "tmin": tmin}]}


def judge(tmax: float | None, tmin: float | None, date: str = "2026-11-22", **station: Any) -> tuple[float | None, dict[str, Any]]:
    normals = copy.deepcopy(recorded(NORMALS))
    normals["station"] |= station
    gap = normal_gap(day(tmax, tmin, date), normals)
    assert gap is not None
    return gap.gap_c, gap.attributes


async def test_the_sensor_says_the_gap_of_the_forecast_maximum_with_the_normals_and_records(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance()
    await setup_entry(hass, mock_entry)
    state = hass.states.get(GAP)
    assert state is not None
    assert float(state.state) == pytest.approx(2.7)  # 18.1 - 15.4
    a = state.attributes
    assert a["unit_of_measurement"] == "°C" and a["device_class"] == "temperature_delta"
    assert a["verdict"] == "above_normal" and a["month"] == 11
    assert a["forecast_max_c"] == 18.1 and a["forecast_min_c"] == 13.3 and a["normal_max_c"] == 15.4 and a["normal_min_c"] == 7.9
    assert a["min_gap_c"] == 5.4 and a["mean_gap_c"] == 4.1  # (2.7 + 5.4) / 2, to the tenth
    assert a["heat_record_c"] == 27.8 and a["heat_record_date"] == "2020-11-01"
    assert a["cold_record_c"] == -5.7 and a["cold_record_date"] == "1988-11-23"
    assert a["forecast_rain_mm"] == 28.9 and a["rain_record_mm"] == 74.6 and a["rain_record_date"] == "1967-11-05"
    assert a["station"] == "BIARRITZ-PAYS-BASQUE (64)" and a["station_distance_km"] == 2.4 and a["station_altitude_m"] == 71
    assert a["station_active"] is True and a["sheet_edited"] == "2026-11-06"
    assert a["attribution"].startswith("Source: Météo-France, Fiches climatologiques")


async def test_outside_france_the_sensor_is_unknown_with_no_attributes(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance(point=recorded("point_tokyo_2026-11-22.json"), normals=recorded("normals_tokyo_2026-11-22.json"))
    await setup_entry(hass, mock_entry)
    state = hass.states.get(GAP)
    assert state is not None and state.state == STATE_UNKNOWN
    assert "verdict" not in state.attributes


async def test_the_day_the_month_changes_the_normals_of_the_month_before_say_nothing(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    point = copy.deepcopy(recorded(POINT))
    point["daily"][0]["date"] = "2026-12-01"
    mock_instance(point=point)
    await setup_entry(hass, mock_entry)
    state = hass.states.get(GAP)
    assert state.state == STATE_UNKNOWN and state.attributes["verdict"] is None
    assert state.attributes["forecast_max_c"] is None and state.attributes["normal_max_c"] == 15.4


@pytest.mark.parametrize(
    ("tmax", "tmin", "gap", "verdict"),
    [
        (15.9, 8.0, 0.5, "near_normal"),
        (14.5, 8.0, -0.9, "near_normal"),
        (16.4, 8.0, 1.0, "above_normal"),  # 1 °C is past "near" (strictly under 1 °C, as on the Meridien screen)
        (11.2, 3.0, -4.2, "below_normal"),
        (28.0, 15.0, 12.6, "heat_record"),  # above 27.8 °C, the heat record of November
        (12.0, -6.0, -3.4, "cold_record"),  # below -5.7 °C, the cold record of November
        (27.8, 8.0, 12.4, "above_normal"),  # equal to the record is not beating it
    ],
)
def test_the_verdict_records_first_then_the_gap_of_the_maximum(tmax: float, tmin: float, gap: float, verdict: str) -> None:
    got, attributes = judge(tmax, tmin)
    assert got == pytest.approx(gap) and attributes["verdict"] == verdict and verdict in VERDICTS


def test_a_station_that_stopped_measuring_beats_no_record() -> None:
    got, attributes = judge(30.0, 8.0, active=False)
    assert got == pytest.approx(14.6) and attributes["verdict"] == "above_normal" and attributes["station_active"] is False


def test_a_missing_or_absurd_value_is_unknown_never_zero() -> None:
    got, attributes = judge(None, 8.0)
    assert got is None and attributes["verdict"] is None and attributes["min_gap_c"] == pytest.approx(0.1)
    got, attributes = judge(99.0, 8.0)
    assert got is None and attributes["forecast_max_c"] is None
    got, attributes = judge(True, 8.0)  # type: ignore[arg-type]
    assert got is None
    # A cold record beaten is still said when only the minimum is known.
    got, attributes = judge(None, -7.0)
    assert got is None and attributes["verdict"] == "cold_record"


def test_no_normals_no_gap() -> None:
    assert normal_gap(day(15.0, 8.0), None) is None
    assert normal_gap(day(15.0, 8.0), recorded("normals_tokyo_2026-11-22.json")) is None
    assert normal_gap(None, recorded(NORMALS)).gap_c is None  # type: ignore[union-attr]
