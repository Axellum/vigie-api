"""What the card is told of the official warnings while the instance does not answer: the last answer says nothing for long.

Home Assistant keeps the last answer of a read that fails. The entities turn unavailable; the card draws that answer, whose empty list
would tell that nothing is in force for as long as the instance is down."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from .conftest import setup_entry
from .payloads import coverage, response, vigilance


@pytest.fixture
def after(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory, no_stream: None,
) -> Callable[..., Any]:
    """The warnings the card is given `hours` after the instance answered `items` (read from `sources`) and stopped answering."""

    async def told(items: list[dict[str, Any]], hours: float, sources: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        now = int(dt_util.utcnow().timestamp())
        mock_instance(response(items, sources, server_utc=now))
        await setup_entry(hass, biarritz_entry)
        await hass.async_block_till_done()
        client = await hass_ws_client(hass)  # before the clock moves, which ends its token
        mock_instance(status=503)
        freezer.tick(timedelta(hours=hours))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()
        await client.send_json_auto_id({"type": "vigie/card/data"})
        return (await client.receive_json())["result"]["warnings"]

    return told


async def test_nothing_is_told_absent_once_the_last_answer_is_three_hours_old(after: Callable[..., Any]) -> None:
    warnings = await after([], 3.1)
    assert (warnings["max_level"], warnings["warnings_read"]) == (None, False)


async def test_an_answer_of_a_moment_ago_still_tells_that_nothing_is_in_force(after: Callable[..., Any]) -> None:
    warnings = await after([], 0.5)
    assert (warnings["max_level"], warnings["warnings_read"]) == ("none", True)


async def test_a_copy_the_instance_already_held_ages_from_its_own_reading(after: Callable[..., Any]) -> None:
    warnings = await after([], 1.5, [coverage(status="stale", age_s=2 * 3600)])  # 3 h 30 in all
    assert (warnings["max_level"], warnings["warnings_read"]) == (None, False)


async def test_a_warning_in_force_stays_until_its_end(after: Callable[..., Any]) -> None:
    now = int(dt_util.utcnow().timestamp())
    warnings = await after([vigilance(level="ORANGE", expires=now + 6 * 3600)], 5)
    assert warnings["max_level"] == "orange" and len(warnings["vigilances"]) == 1


async def test_a_warning_that_ended_meanwhile_is_not_told_in_force(after: Callable[..., Any]) -> None:
    now = int(dt_util.utcnow().timestamp())
    warnings = await after([vigilance(level="ORANGE", expires=now + 3600)], 5)
    assert (warnings["max_level"], warnings["vigilances"]) == (None, [])


async def test_a_warning_that_ended_a_moment_ago_follows_the_rule_of_an_empty_list(after: Callable[..., Any]) -> None:
    now = int(dt_util.utcnow().timestamp())
    warnings = await after([vigilance(level="ORANGE", expires=now + 3600)], 1.5)
    assert (warnings["max_level"], warnings["warnings_read"], warnings["vigilances"]) == ("none", True, [])


async def test_the_answer_read_while_the_card_waits_is_the_one_it_is_given(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory, no_stream: None, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The instance is back with a red warning, read while the card's ask waits for the surf spots: the empty list of before is not
    given with the age of the new answer."""
    mock_instance(response(server_utc=int(dt_util.utcnow().timestamp())))
    await setup_entry(hass, biarritz_entry)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    mock_instance(status=503)
    freezer.tick(timedelta(hours=5))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    now = int(dt_util.utcnow().timestamp())
    mock_instance(response([vigilance(level="RED", expires=now + 6 * 3600)], server_utc=now))
    runtime = biarritz_entry.runtime_data

    async def read_meanwhile() -> list[dict[str, Any]]:
        await runtime.coordinator.async_refresh()
        return []

    monkeypatch.setattr(runtime.weather, "async_spots", read_meanwhile)
    await client.send_json_auto_id({"type": "vigie/card/data", "spot": "auto"})
    warnings = (await client.receive_json())["result"]["warnings"]
    assert (warnings["max_level"], len(warnings["vigilances"])) == ("red", 1)


async def test_neither_is_nothing_told_absent_for_another_point(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory, no_stream: None,
) -> None:
    mock_instance(response())
    await setup_entry(hass, biarritz_entry)
    client = await hass_ws_client(hass)

    async def told() -> tuple[Any, Any]:
        await client.send_json_auto_id({"type": "vigie/card/data_at", "lat": 43.71, "lon": -1.05})
        warnings = (await client.receive_json())["result"]["warnings"]
        return warnings["max_level"], warnings["warnings_read"]

    assert await told() == ("none", True)
    mock_instance(status=503)
    freezer.tick(timedelta(hours=3, minutes=10))
    assert await told() == (None, False)
