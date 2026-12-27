"""The automations ready to import (`custom_components/vigie/blueprints/automation`), run in Home Assistant as a person sets them up."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import quote

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint import models
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util import yaml as yaml_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from .conftest import setup_entry
from .payloads import response, vigilance

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "custom_components" / "vigie" / "blueprints" / "automation"
NAMES = ("awning_before_gusts", "laundry_before_rain", "orange_or_red_warning", "watering_unless_rain")
NOW = datetime(2026, 11, 22, 13, 12, tzinfo=UTC)


def note(text: str) -> list[dict[str, Any]]:
    return [{"action": "test.note", "data": {"text": text}}]


@pytest.fixture(autouse=True)
def _blueprints(freezer: FrozenDateTimeFactory) -> Iterator[None]:
    """The files of the repository, as if they had been imported."""
    freezer.move_to(NOW)

    def load(self: models.DomainBlueprints, path: str) -> models.Blueprint:
        data = yaml_util.load_yaml_dict(FOLDER / Path(path).name)
        return models.Blueprint(data, expected_domain="automation", path=path, schema=AUTOMATION_BLUEPRINT_SCHEMA)

    with patch.object(models.DomainBlueprints, "_load_blueprint", load):
        yield


@pytest.fixture
def expected_lingering_timers() -> bool:
    """An automation that waits for a time or reads the clock keeps its timer until Home Assistant stops."""
    return True


async def set_up(hass: HomeAssistant, name: str, **inputs: Any) -> list[ServiceCall]:
    calls = async_mock_service(hass, "test", "note")
    automation = {"alias": name, "use_blueprint": {"path": f"vigie/{name}.yaml", "input": inputs}}
    assert await async_setup_component(hass, "automation", {"automation": automation})
    await hass.async_block_till_done()
    assert hass.states.get(f"automation.{name}").state == "on"  # its inputs and its templates are accepted
    return calls


async def later(hass: HomeAssistant, freezer: FrozenDateTimeFactory, **delay: int) -> None:
    freezer.tick(timedelta(**delay))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def show(hass: HomeAssistant, entity: str, state: str) -> None:
    hass.states.async_set(entity, state)
    await hass.async_block_till_done()


def test_the_four_files_are_there_and_the_documentation_imports_each() -> None:
    assert tuple(sorted(path.stem for path in FOLDER.glob("*.yaml"))) == NAMES
    for name in NAMES:
        source = f"https://github.com/Axellum/vigie-api/blob/main/custom_components/vigie/blueprints/automation/{name}.yaml"
        blueprint = yaml_util.load_yaml_dict(FOLDER / f"{name}.yaml")["blueprint"]
        assert blueprint["source_url"] == source
        assert ("default" in blueprint["input"].get("only_if", {"default": []})) is (name != "awning_before_gusts")  # it acts again and again without
        assert blueprint["homeassistant"]["min_version"] == "2026.10.0"
        for page in ("home-assistant.md", "home-assistant.fr.md"):
            assert f"blueprint_import/?blueprint_url={quote(source, safe='')}" in (ROOT / "docs" / page).read_text(encoding="utf-8"), (name, page)


async def test_the_laundry_is_said_once_before_the_rain(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    sensor = "sensor.rain"
    await show(hass, sensor, "unknown")
    calls = await set_up(hass, "laundry_before_rain", next_rain=sensor, minutes=20, actions=note("{{ minutes_left }}"))
    await show(hass, sensor, (NOW + timedelta(minutes=45)).isoformat())
    assert calls == []  # too early
    await later(hass, freezer, minutes=26)
    assert [call.data["text"] for call in calls] == [19]
    await show(hass, sensor, "unknown")
    await show(hass, sensor, (NOW + timedelta(minutes=40)).isoformat())
    assert len(calls) == 1  # the same rain, forecast again
    await show(hass, sensor, "unavailable")
    await later(hass, freezer, hours=3)
    await show(hass, sensor, (NOW + timedelta(hours=3)).isoformat())
    assert [call.data["text"] for call in calls] == [19, 0]  # another one, already here


async def test_the_laundry_waits_for_its_condition(hass: HomeAssistant) -> None:
    await show(hass, "input_boolean.laundry", "off")
    await show(hass, "sensor.rain", "unknown")
    outside = [{"condition": "state", "entity_id": "input_boolean.laundry", "state": "on"}]
    calls = await set_up(hass, "laundry_before_rain", next_rain="sensor.rain", only_if=outside, actions=note("rain"))
    await show(hass, "sensor.rain", (NOW + timedelta(minutes=5)).isoformat())
    assert calls == []
    await show(hass, "input_boolean.laundry", "on")
    await show(hass, "sensor.rain", "unknown")
    await show(hass, "sensor.rain", (NOW + timedelta(minutes=5)).isoformat())
    assert len(calls) == 1


async def test_the_awning_goes_in_when_the_gust_reaches_the_limit(hass: HomeAssistant) -> None:
    await show(hass, "sensor.gust", "unavailable")
    await show(hass, "cover.awning", "open")
    out = [{"condition": "state", "entity_id": "cover.awning", "state": "open"}]
    calls = await set_up(hass, "awning_before_gusts", gust="sensor.gust", limit=50, only_if=out, actions=note("{{ gust_speed }}"))
    for state in ("49.9", "unknown", "unavailable"):
        await show(hass, "sensor.gust", state)
    assert calls == []
    await show(hass, "sensor.gust", "50.0")
    await show(hass, "sensor.gust", "64.0")
    assert [call.data["text"] for call in calls] == [50]  # said when it goes over, not at each read
    await show(hass, "sensor.gust", "unavailable")
    await show(hass, "sensor.gust", "64.0")
    assert len(calls) == 1  # nor after a cut


async def test_an_awning_put_out_under_a_gust_already_forecast_is_seen(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await show(hass, "cover.awning", "closed")
    await show(hass, "sensor.gust", "20")
    out = [{"condition": "state", "entity_id": "cover.awning", "state": "open"}]
    calls = await set_up(hass, "awning_before_gusts", gust="sensor.gust", limit=50, only_if=out, actions=note("in"))
    await show(hass, "sensor.gust", "80")
    await later(hass, freezer, minutes=10)
    assert calls == []
    await show(hass, "cover.awning", "open")
    await later(hass, freezer, minutes=10)
    assert len(calls) == 1
    await later(hass, freezer, minutes=10)
    assert len(calls) == 1  # an hour between two
    await later(hass, freezer, minutes=60)
    assert len(calls) == 2
    await show(hass, "sensor.gust", "20")
    await later(hass, freezer, minutes=70)
    assert len(calls) == 2


async def test_laundry_put_out_when_the_rain_is_near_is_seen_and_not_once_it_rains(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await show(hass, "input_boolean.laundry", "off")
    await show(hass, "sensor.rain", "unknown")
    outside = [{"condition": "state", "entity_id": "input_boolean.laundry", "state": "on"}]
    calls = await set_up(hass, "laundry_before_rain", next_rain="sensor.rain", only_if=outside, actions=note("rain"))
    await show(hass, "sensor.rain", (NOW + timedelta(minutes=25)).isoformat())
    await show(hass, "input_boolean.laundry", "on")
    await later(hass, freezer, minutes=5)
    assert len(calls) == 1
    await later(hass, freezer, hours=3)  # it has been raining for a while
    assert len(calls) == 1


async def test_the_warning_is_said_when_it_comes_or_goes_up_and_not_again_after_a_cut(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None, freezer: FrozenDateTimeFactory
) -> None:
    mock_instance(response([]))
    await setup_entry(hass, mock_entry)
    calls = await set_up(hass, "orange_or_red_warning", vigilance="event.vigie_test_vigilance", actions=note("{{ level }}, {{ headline }}, {{ area }}"))

    async def read(*warnings: dict, status: int = 200) -> None:
        mock_instance(response(list(warnings)), status=status)
        await mock_entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

    await read(vigilance("a", level="YELLOW"))
    assert calls == []
    await read(vigilance("b", level="ORANGE"))
    assert [call.data["text"] for call in calls] == ["orange, Orange wind warning, Haute-Corse"]
    freezer.tick(timedelta(minutes=10))
    await read(status=503)
    assert hass.states.get("event.vigie_test_vigilance").state == "unavailable"
    await read(vigilance("b", level="ORANGE"))
    assert len(calls) == 1  # the event is back as it was: nothing new
    await hass.config_entries.async_reload(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert len(calls) == 1
    await read()
    assert len(calls) == 1  # ended


@pytest.mark.parametrize(
    ("hours", "done"),
    [
        ([0.5] * 48, "skipped 12.0"),
        ([0.1] * 48, "watered"),
        ([1.0] * 10, "skipped 10.0"),  # the forecast stops before, but enough rain is already sure
        ([0.4] * 10, "watered"),
        ([0.3, None] * 24, "watered"),  # a hole adds no rain
        (None, "watered"),  # the read fails
    ],
)
async def test_the_watering_is_skipped_only_for_a_rain_that_is_known(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, hours: list[float | None] | None, done: str
) -> None:
    async def forecasts(call: ServiceCall) -> dict[str, Any]:
        if hours is None:
            raise HomeAssistantError("no answer")
        assert call.data["type"] == "hourly"
        return {"weather.place": {"forecast": [{"precipitation": mm} for mm in hours]}}

    calls = await set_up(
        hass, "watering_unless_rain", weather="weather.place", at="14:00:00", hours=24, enough=5, water=note("watered"), skipped=note("skipped {{ rain }}")
    )
    hass.services.async_register("weather", "get_forecasts", forecasts, supports_response=SupportsResponse.ONLY)
    local = datetime.now(tz=UTC).astimezone(dt_util.get_default_time_zone())
    freezer.move_to(local.replace(hour=14, minute=0, second=0) + timedelta(days=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [call.data["text"] for call in calls] == [done]


async def test_the_watering_counts_in_millimetres_when_the_weather_is_in_inches(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    async def forecasts(call: ServiceCall) -> dict[str, Any]:
        return {"weather.place": {"forecast": [{"precipitation": 0.04}] * 24}}

    hass.states.async_set("weather.place", "rainy", {"precipitation_unit": "in"})
    calls = await set_up(hass, "watering_unless_rain", weather="weather.place", at="14:00:00", water=note("watered"), skipped=note("skipped {{ rain }}"))
    hass.services.async_register("weather", "get_forecasts", forecasts, supports_response=SupportsResponse.ONLY)
    freezer.move_to(dt_util.now().replace(hour=14, minute=0, second=0) + timedelta(days=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [call.data["text"] for call in calls] == ["skipped 24.4"]
