"""The first reads of an entry go out together, not one after the other (the setup of the entry, and the weather coordinator).

A barrier in front of each read that has to be in flight with the others: a read that waits for another to be over never meets
it, and the test fails on the timeout. Their errors are the ones of before: only the warnings can hold the entry back."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from typing import Any
from unittest.mock import patch

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.vigie.api import VigieClient
from custom_components.vigie.const import CONF_EXPERIMENTAL_PREALERT
from custom_components.vigie.weather_data import WeatherData

from .conftest import setup_entry
from .payloads import URL


@contextmanager
def meeting(*groups: tuple[str, ...]) -> Iterator[None]:
    """Each group of client methods has to be called at the same time: the first call of one waits for the others of its group."""
    with ExitStack() as stack:
        for names in groups:
            barrier = asyncio.Barrier(len(names))
            for name in names:
                original = getattr(VigieClient, name)

                async def wrapper(self: VigieClient, *args: Any, _original: Any = original, _barrier: asyncio.Barrier = barrier, **kwargs: Any) -> Any:
                    await asyncio.wait_for(_barrier.wait(), 3)  # sequential reads never meet: a TimeoutError, the entry does not load
                    return await _original(self, *args, **kwargs)

                stack.enter_context(patch.object(VigieClient, name, wrapper))
        yield


def with_prealert(entry: MockConfigEntry) -> MockConfigEntry:
    return MockConfigEntry(domain=entry.domain, title=entry.title, unique_id=entry.unique_id, data=dict(entry.data), options={CONF_EXPERIMENTAL_PREALERT: True})


async def test_the_four_first_reads_of_an_entry_go_out_together(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance()
    with meeting(("vigilances", "earthquakes", "prealert", "point")):
        await setup_entry(hass, with_prealert(mock_entry))
    entry = hass.config_entries.async_entries("vigie")[0]
    assert entry.state is ConfigEntryState.LOADED
    runtime = entry.runtime_data
    assert runtime.quakes is not None and runtime.prealert is not None and runtime.weather is not None
    assert all(c.last_update_success for c in (runtime.coordinator, runtime.quakes, runtime.prealert, runtime.weather))


async def test_the_weather_reads_what_does_not_depend_on_the_rest_together(
    hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, no_stream: None
) -> None:
    """The point, the tide, the normals and the eclipses together; then, where the normals say the place is covered, the forest fire danger and
    the measured wind together (they are not asked at all for a place the normals do not cover)."""
    mock_instance()
    with meeting(("point", "tides", "climate_normals", "eclipses"), ("forest_fire", "pollen_index", "soil_moisture", "climate_recent", "sargassum_gases", "station_wind")):
        await setup_entry(hass, biarritz_entry)
    assert biarritz_entry.state is ConfigEntryState.LOADED
    data = biarritz_entry.runtime_data.weather.data
    assert isinstance(data, WeatherData)
    assert data.tides is not None and data.normals is not None and data.forest_fire is not None and data.station_wind is not None
    paths = [call[1].path for call in aioclient_mock.mock_calls]
    assert paths.count("/v1/forest-fire") == 1 and paths.count("/v1/stations/wind") == 1
    assert paths.count("/v1/pollen-index") == 1 and paths.count("/v1/soil-moisture") == 1
    assert data.pollen_index is not None and data.soil_moisture is not None
    assert paths.count("/v1/climate/recent") == 1 and data.climate_recent is not None
    assert paths.count("/v1/sargassum/gases") == 1 and data.sargassum_gases is not None
    assert paths.count("/v1/sky/eclipses") == 1


async def test_a_place_the_normals_do_not_cover_asks_neither_the_fire_danger_nor_the_stations(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, no_stream: None
) -> None:
    mock_instance(normals={"status": "outside_coverage"})
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.LOADED
    paths = [call[1].path for call in aioclient_mock.mock_calls]
    assert "/v1/forest-fire" not in paths and "/v1/stations/wind" not in paths
    assert mock_entry.runtime_data.weather.data.normals == {"status": "outside_coverage"}


async def test_only_the_warnings_hold_the_entry_back(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    """The earthquakes, the pre-alert and the weather failing: the entry loads, their entities have no data."""
    mock_instance(quakes_status=500, prealert_status=500, point_status=500)
    await setup_entry(hass, with_prealert(mock_entry))
    entry = hass.config_entries.async_entries("vigie")[0]
    assert entry.state is ConfigEntryState.LOADED
    runtime = entry.runtime_data
    assert runtime.coordinator.last_update_success is True
    assert not runtime.quakes.last_update_success and not runtime.prealert.last_update_success and not runtime.weather.last_update_success


async def test_the_warnings_failing_makes_the_entry_retry_whatever_the_others_do(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, no_stream: None
) -> None:
    """The warnings' error is the one raised, and the other reads are over (none is left running) when the setup gives up."""
    mock_instance(status=500, quakes_status=500)
    await setup_entry(hass, with_prealert(mock_entry))
    entry = hass.config_entries.async_entries("vigie")[0]
    assert entry.state is ConfigEntryState.SETUP_RETRY
    paths = {call[1].path for call in aioclient_mock.mock_calls}
    assert {"/v1/vigilances", "/v1/earthquakes", "/v1/experimental/prealert", "/v1/point"} <= paths


async def test_an_unreachable_instance_makes_the_entry_retry(
    hass: HomeAssistant, mock_entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, no_stream: None
) -> None:
    for path in ("vigilances", "earthquakes", "point", "tides", "climate/normals"):
        aioclient_mock.get(f"{URL}/v1/{path}", exc=aiohttp.ClientConnectionError("down"))
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


async def test_the_point_failing_is_the_error_of_the_weather_even_when_the_others_answered(
    hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance(point_status=500)
    await setup_entry(hass, biarritz_entry)
    assert biarritz_entry.state is ConfigEntryState.LOADED
    assert biarritz_entry.runtime_data.weather.last_update_success is False
    assert biarritz_entry.runtime_data.coordinator.last_update_success is True


@pytest.mark.parametrize("answer", [{}, {"daily": "no"}])
async def test_an_answer_that_is_not_a_point_is_an_error_of_the_weather(
    hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None, answer: dict[str, Any]
) -> None:
    mock_instance(point=answer)
    await setup_entry(hass, biarritz_entry)
    assert biarritz_entry.runtime_data.weather.last_update_success is False
