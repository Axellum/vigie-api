"""What the integration does when the instance turns it down: it waits as long as asked (``Retry-After``), a failing part of the
weather is asked less and less often, and the installations do not all come back at the same moment."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from time import sleep
from typing import Any

import aiohttp
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.vigie import api, stream, weather_data
from custom_components.vigie.api import (
    VigieClient,
    VigieConnectionError,
    VigieError,
    VigieRateLimitedError,
    update_wait_s,
)
from custom_components.vigie.const import RETRY_AFTER_MAX_S, RETRY_AFTER_MIN_S, SLOW_RETRY_MAX_S
from custom_components.vigie.coordinator import VigieCoordinator
from custom_components.vigie.stream import VigieStream

from .conftest import setup_entry
from .payloads import URL, response, vigilance
from .test_parallel_start import with_prealert


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.now + 1_790_000_000


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """A clock turned by hand for the client and the parts, and no chance: the wait is the longest, a quarter more."""
    found = Clock()
    for module in (api, weather_data):
        monkeypatch.setattr(module, "time", found)
    monkeypatch.setattr(api.random, "random", lambda: 1.0)
    return found


@pytest.mark.parametrize(("status", "kind"), [(429, VigieRateLimitedError), (503, VigieConnectionError)])
async def test_a_route_is_left_alone_as_long_as_the_instance_asked(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, clock: Clock, status: int, kind: type[VigieError]
) -> None:
    client = VigieClient(async_get_clientsession(hass), URL)
    aioclient_mock.get(f"{URL}/v1/rain/soon", status=status, headers={"Retry-After": "400"})
    aioclient_mock.get(f"{URL}/v1/vigilances", json={})
    with pytest.raises(kind) as refused:
        await client.rain_soon(45.0, 5.0)
    assert refused.value.retry_after_s == 500
    assert aioclient_mock.call_count == 1
    clock.now += 499
    with pytest.raises(kind) as held:  # not sent
        await client.rain_soon(45.0, 5.0)
    assert held.value.retry_after_s == 1
    assert aioclient_mock.call_count == 1
    await client.vigilances(45.0, 5.0, 5.0)  # another route is asked as usual
    assert aioclient_mock.call_count == 2
    clock.now += 2
    with pytest.raises(kind):
        await client.rain_soon(45.0, 5.0)
    assert aioclient_mock.call_count == 3


async def test_a_503_without_a_delay_is_a_failure_like_another_and_a_long_delay_is_bounded(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, clock: Clock
) -> None:
    client = VigieClient(async_get_clientsession(hass), URL)
    aioclient_mock.get(f"{URL}/v1/rain/soon", status=503)
    for _ in range(2):
        with pytest.raises(VigieConnectionError) as failed:
            await client.rain_soon(45.0, 5.0)
        assert failed.value.retry_after_s is None
    assert aioclient_mock.call_count == 2
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/v1/rain/soon", status=429, headers={"Retry-After": "999999"})
    with pytest.raises(VigieRateLimitedError) as refused:
        await client.rain_soon(45.0, 5.0)
    assert refused.value.retry_after_s == RETRY_AFTER_MAX_S * 1.25


def test_the_next_read_of_a_coordinator_comes_once_the_wait_is_over() -> None:
    assert update_wait_s(VigieRateLimitedError("", 60)) == 61  # sooner than its interval: a warning may have been pushed meanwhile
    assert update_wait_s(VigieConnectionError("")) is None
    assert update_wait_s(VigieRateLimitedError("", 0)) == RETRY_AFTER_MIN_S


async def test_a_warning_pushed_during_the_wait_is_read_as_soon_as_it_is_over(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    clock: Clock,
    freezer: FrozenDateTimeFactory,
) -> None:
    mock_instance(response([]))
    await setup_entry(hass, mock_entry)
    coordinator = mock_entry.runtime_data.coordinator
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/v1/vigilances", status=429, headers={"Retry-After": "20"})
    await coordinator.async_refresh()
    assert not coordinator.last_update_success
    mock_instance(response([vigilance(level="RED")]))
    clock.now += 5
    await coordinator.async_refresh()  # the push: held back, as asked
    assert aioclient_mock.call_count == 0 and not coordinator.last_update_success
    clock.now += 22
    freezer.tick(23)  # not the five minutes of the interval
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.vigie_test_maximum_level").state == "red"


async def until(hass: HomeAssistant, condition: Callable[[], bool]) -> None:
    """Home Assistant reads again in a background task, which ``async_block_till_done`` does not wait for (and the stream never ends)."""
    for _ in range(300):
        if condition():
            return
        await hass.async_add_executor_job(sleep, 0.01)  # the clock of the loop is frozen
    pytest.fail("still not there after 3 s")


@pytest.mark.parametrize(
    ("path", "reads"), [("vigilances", "coordinator"), ("earthquakes", "quakes"), ("experimental/prealert", "prealert"), ("point", "weather")]
)
async def test_a_short_cut_does_not_leave_the_entities_unavailable_for_a_whole_round(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    path: str,
    reads: str,
) -> None:
    """The server restarts while an installation reads it: read again about a minute later, not 5 or 10 minutes later. And the next
    cut, once an answer came, starts again from the shortest wait."""
    mock_instance(response([]))
    entry = with_prealert(mock_entry)
    await setup_entry(hass, entry)
    coordinator = getattr(entry.runtime_data, reads)
    for _ in range(2):
        aioclient_mock.clear_requests()
        aioclient_mock.get(f"{URL}/v1/{path}", exc=aiohttp.ServerDisconnectedError())
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        assert not coordinator.last_update_success and 60 <= coordinator.last_exception.retry_after <= 75
        mock_instance(response([]))
        freezer.tick(100)
        async_fire_time_changed(hass)
        await until(hass, lambda: coordinator.last_update_success)


def test_a_cut_that_lasts_is_asked_less_and_less_often_then_at_the_interval(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api.random, "random", lambda: 0.5)
    retry, cut = api.CutRetry(), VigieConnectionError("away")
    ten = timedelta(minutes=10)
    assert [retry.wait_s(cut, ten) for _ in range(5)] == [67.5, 135, 270, 540, None]
    retry.answered()
    assert retry.wait_s(cut, ten) == 67.5
    assert api.CutRetry().wait_s(cut, timedelta(minutes=1)) is None  # an interval already as short
    assert api.CutRetry().wait_s(VigieRateLimitedError("", 60), ten) == 61  # what the instance asked, as before
    assert api.CutRetry().wait_s(api.VigieResponseError("not a Vigie API"), ten) is None


async def test_the_setup_of_an_entry_keeps_the_quicker_retry_of_home_assistant(
    hass: HomeAssistant,
    mock_instance: Callable[..., None],
    mock_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    refused: list[UpdateFailed] = []
    read = VigieCoordinator._async_update_data

    async def noted(self: VigieCoordinator) -> Any:
        try:
            return await read(self)
        except UpdateFailed as err:
            refused.append(err)
            raise

    monkeypatch.setattr(VigieCoordinator, "_async_update_data", noted)
    mock_instance(status=500)
    await setup_entry(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY
    # Home Assistant 2026.11 and later waits as long as this error says; none said, it tries again after 5 s.
    assert refused[-1].retry_after is None
    mock_instance(response([]))
    freezer.tick(10)
    async_fire_time_changed(hass)
    await until(hass, lambda: mock_entry.state is ConfigEntryState.LOADED)


async def test_an_image_is_left_alone_too_and_a_tile_that_failed_does_not_pause_the_radar(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, clock: Clock
) -> None:
    client = VigieClient(async_get_clientsession(hass), URL)
    aioclient_mock.get(f"{URL}/v1/radar/france/tiles/1/2/3/1.png", status=503, headers={"Retry-After": "600"})
    for _ in range(2):  # the 503, then the wait kept: neither is the 429 that pauses every tile (`MapRadar.tile`)
        with pytest.raises(VigieConnectionError):
            await client.radar_tile("france", 1, 2, 3, 1)
    assert aioclient_mock.call_count == 1


async def test_a_part_that_fails_keeps_its_value_and_is_asked_less_and_less_often(clock: Clock) -> None:
    slow, asked = weather_data._Slow(timedelta(seconds=10)), []
    answer: Any = "tides"

    async def fetch() -> Any:
        asked.append(clock.now)
        if isinstance(answer, VigieError):
            raise answer
        return answer

    assert await slow.get(fetch) == "tides"
    answer = VigieConnectionError("away")
    asked.clear()
    start = clock.now = clock.now + 10
    for _ in range(1200):
        assert await slow.get(fetch) == "tides"
        clock.now += 1
    gaps = [round(b - a) for a, b in zip(asked, asked[1:], strict=False)]
    assert asked[0] == start and gaps[:3] == [57, 113, 225] and set(gaps[3:]) == {SLOW_RETRY_MAX_S * 1.25}
    answer = "back"
    clock.now += SLOW_RETRY_MAX_S * 1.25
    assert await slow.get(fetch) == "back"
    answer = VigieRateLimitedError("later", 1000)  # what the instance asked, when it is longer
    asked.clear()
    clock.now += 10
    await slow.get(fetch)
    clock.now += 999
    await slow.get(fetch)
    assert len(asked) == 1
    clock.now += 2
    await slow.get(fetch)
    assert len(asked) == 2


async def test_the_stream_waits_as_long_as_the_instance_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    class Full:
        base_url = URL

        async def health(self) -> dict[str, Any]:
            return {"version": "1", "scheduler": {"running": True}}

        def connect_stream(self) -> Any:
            info = aiohttp.RequestInfo(URL, "GET", {}, URL)  # type: ignore[arg-type]
            raise aiohttp.WSServerHandshakeError(info, (), status=503, headers={"Retry-After": "120"})  # type: ignore[arg-type]

    class Enough(Exception):
        pass

    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        raise Enough

    monkeypatch.setattr(stream, "later", lambda seconds: seconds)
    followed = VigieStream(Full(), 45.0, 5.0, None)  # type: ignore[arg-type]
    monkeypatch.setattr(followed, "_sleep", sleep)
    with pytest.raises(Enough):
        await followed.run()
    assert slept == [120]


async def test_each_installation_reads_the_rain_at_its_own_second(monkeypatch: pytest.MonkeyPatch) -> None:
    seconds = []
    monkeypatch.setattr(weather_data, "async_track_utc_time_change", lambda hass, job, minute, second: seconds.append(second))
    owner = type("Owner", (), {"hass": None, "_rain_now_due": None})()
    for _ in range(200):
        weather_data.VigieWeatherCoordinator.async_track_rain_now(owner)
    assert min(seconds) >= 30 and max(seconds) <= 55 and len(set(seconds)) > 10
