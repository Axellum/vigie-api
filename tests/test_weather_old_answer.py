"""An answer of two days ago, replayed by a server or a proxy, is not the weather of now: the current weather is served without its time."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import MetNorwayCollector, OpenMeteoCollector
from tests import samples
from tests.helpers import Provider, SimClock

READ_AT = 1_792_334_640  # 2026-10-18T14:44:00Z, the time of the sample
HOUR = 3600


def _open_meteo() -> dict[str, Any]:
    payload = samples.open_meteo_payload()
    payload["current"]["time"] = "2026-10-18T16:30"  # local, UTC + 2
    return payload


def _met_norway() -> dict[str, Any]:
    payload = copy.deepcopy(samples.metno_payload())
    payload["properties"]["timeseries"][0]["time"] = "2026-10-18T14:00:00Z"
    return payload


async def _current(source: str) -> Any:
    if source == "met_norway":
        return (await MetNorwayCollector(http_client=Provider(_met_norway()).client()).fetch_point(48.85, 2.35))["current"]
    client = Provider(_open_meteo()).client()
    if source == "open_meteo":
        return (await OpenMeteoCollector(http_client=client).fetch_point(48.85, 2.35))["current"]
    return (await MeteoFranceWeatherCollector("http://gateway.test", http_client=client).fetch_point(48.85, 2.35))["current"]


@pytest.mark.parametrize("source", ["open_meteo", "gateway", "met_norway"])
async def test_the_current_weather_of_a_recent_answer_is_served(source: str, sim_clock: SimClock) -> None:
    sim_clock.now = READ_AT + HOUR - SimClock.EPOCH
    assert (await _current(source)).temp_c is not None


@pytest.mark.parametrize("source", ["open_meteo", "gateway", "met_norway"])
@pytest.mark.parametrize("age_h", [7, 48])
async def test_the_current_weather_of_an_old_answer_is_refused(source: str, age_h: int, sim_clock: SimClock) -> None:
    sim_clock.now = READ_AT + age_h * HOUR - SimClock.EPOCH
    with pytest.raises(CollectorUnavailableError, match="too old"):
        await _current(source)
