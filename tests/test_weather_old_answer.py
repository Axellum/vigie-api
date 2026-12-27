"""An answer of two days ago, replayed by a server or a proxy, is not the weather of now: the current weather is served without its time."""

from __future__ import annotations

import copy
from typing import Any

import httpx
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


async def test_a_file_of_met_norway_that_has_stopped_is_not_fresh_because_it_is_not_modified(sim_clock: SimClock) -> None:
    sim_clock.now = READ_AT - SimClock.EPOCH
    headers = {"Last-Modified": "Sun, 18 Oct 2026 14:30:00 GMT"}
    provider = Provider(answer=lambda r: httpx.Response(304) if "If-Modified-Since" in r.headers else httpx.Response(200, json=_met_norway(), headers=headers))
    collector = MetNorwayCollector(http_client=provider.client())
    assert not (await collector.fetch_point(48.85, 2.35)).get("stale")
    sim_clock.advance(4 * HOUR)
    assert not (await collector.fetch_point(48.85, 2.35, allow_stale_on_error=True)).get("stale")
    sim_clock.advance(4 * HOUR)
    held = await collector.fetch_point(48.85, 2.35, allow_stale_on_error=True)
    assert held["stale"] is True
