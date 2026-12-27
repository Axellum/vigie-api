"""A damaged answer of Open-Meteo Marine is not a calm sea: an impossible value is unknown, never 0 m."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
import pytest

from app import clock
from app.collectors.base import CollectorUnavailableError
from app.collectors.marine import NoMarineValueError, OpenMeteoMarineCollector
from tests import samples
from tests.helpers import Provider

FIELDS = {
    "wave_height": "wave_height_m",
    "wave_direction": "wave_direction_deg",
    "wave_period": "wave_period_s",
    "swell_wave_height": "swell_wave_height_m",
    "swell_wave_direction": "swell_wave_direction_deg",
    "swell_wave_period": "swell_wave_period_s",
    "ocean_current_velocity": "ocean_current_velocity_kmh",
    "ocean_current_direction": "ocean_current_direction_deg",
}


def answer(units: dict[str, str] | None = None, **current: Any) -> dict[str, Any]:
    payload = samples.marine_payload()
    payload["current"].update(current)
    return payload if units is None else {**payload, "current_units": units}


@pytest.mark.parametrize("value", [-9999.0, -0.5, 1e6])
@pytest.mark.parametrize("variable", FIELDS)
def test_an_impossible_value_is_unknown_and_leaves_the_others(variable: str, value: float) -> None:
    whole = samples.parsed_marine().model_dump()
    read = OpenMeteoMarineCollector.parse_response(answer(**{variable: value})).model_dump()
    assert read[FIELDS[variable]] is None
    changed = {name for name in whole if read[name] != whole[name]}
    assert changed <= {FIELDS[variable], "sea_state_label"}


@pytest.mark.parametrize("value", [-9999.0, 1e6])
def test_an_impossible_wave_gives_no_state_of_the_sea(value: float) -> None:
    read = OpenMeteoMarineCollector.parse_response(answer(wave_height=value))
    assert read.sea_state_label is None
    assert read.navigation_warning is True  # the swell of 3.8 m is still known


def test_the_highest_seas_and_the_strongest_currents_are_kept() -> None:
    read = OpenMeteoMarineCollector.parse_response(answer(wave_height=19.0, wave_period=25.0, ocean_current_velocity=20.0, wave_direction=360))
    assert (read.wave_height_m, read.wave_period_s, read.ocean_current_velocity_kmh, read.wave_direction_deg) == (19.0, 25.0, 20.0, 0)


def test_a_value_in_another_unit_is_unknown() -> None:
    read = OpenMeteoMarineCollector.parse_response(answer({"wave_height": "ft", "swell_wave_height": "m", "ocean_current_velocity": "kn"}))
    assert (read.wave_height_m, read.sea_state_label, read.ocean_current_velocity_kmh) == (None, None, None)
    assert read.swell_wave_height_m == 3.8


def test_an_answer_whose_every_value_is_impossible_is_a_failure_and_not_an_inland_place() -> None:
    with pytest.raises(ValueError) as caught:
        OpenMeteoMarineCollector.parse_response({"current": {"wave_height": -9999, "swell_wave_height": -9999, "sea_surface_temperature": None}})
    assert not isinstance(caught.value, NoMarineValueError)


def test_an_impossible_temperature_alone_is_still_an_inland_place() -> None:
    """A failure would count towards the circuit breaker, which every point shares."""
    with pytest.raises(NoMarineValueError):
        OpenMeteoMarineCollector.parse_response({"current": {"wave_height": None, "swell_wave_height": None, "sea_surface_temperature": -100}})


def test_a_hair_under_zero_is_a_flat_sea() -> None:
    assert OpenMeteoMarineCollector.parse_response(answer(wave_height=-0.02)).wave_height_m == 0.0


@pytest.mark.parametrize(("age_h", "read"), [(0, True), (5, True), (48, False)])
def test_the_now_of_an_old_answer_is_refused(age_h: int, read: bool) -> None:
    payload = answer(time=datetime.fromtimestamp(clock.wall() - age_h * 3600, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M"))
    if read:
        assert OpenMeteoMarineCollector.parse_response(payload).wave_height_m == 4.2
    else:
        with pytest.raises(ValueError, match="old"):
            OpenMeteoMarineCollector.parse_response(payload)


async def test_the_collector_gives_no_sea_state_for_a_damaged_answer() -> None:
    damaged = {"current": dict.fromkeys(samples.marine_payload()["current"], -9999)}
    collector = OpenMeteoMarineCollector(http_client=Provider(answer=lambda request: httpx.Response(200, json=damaged)).client(), grid_deg=0.1)
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch_marine(45.5, -2.0)
