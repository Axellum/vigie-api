"""A failing hourly part of Open-Meteo: kept a while per cell, and never served expired as fresh (ADR 0094).

Open-Meteo's hourly part (``OpenMeteoCollector.fetch_hourly``) is kept 6 hours per cell when it answers. These tests pin what happens
when it does not:

- a read of the part that fails is kept for the delay of the collector's circuit (``recovery_timeout_seconds``), per cell: the full
  points of that cell within the delay do not ask it again, and the part is read again at the first full point after it;
- a point that Open-Meteo serves whole (outside the boxes of the Météo-France models) is not completed with an expired series served
  as fresh, as ADR 0091 decided for the points the models serve; the answer held for a late instance of our own still stands in.

The answers are those recorded on 2026-12-18 at Paris (``tests/fixtures/point_hourly_blocks/README.md``). No test touches the network.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app import clock as app_clock
from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CircuitState, DeviceType
from tests.helpers import Provider, SimClock, make_service
from tests.test_point_elevation import gfs_freezing, is_freezing_request

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "point_hourly_blocks"
RECORDED_AT = datetime(2026, 12, 18, 12, 12, tzinfo=timezone.utc).timestamp()
PARIS = (48.85, 2.35)
MADRID = (40.42, -3.70)  # outside the boxes of the Météo-France models: Open-Meteo serves the whole point
FULL_POINTS = 10  # full points of one cell while its hourly part fails


def _recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _now_part() -> dict[str, Any]:
    """Open-Meteo's "now" part at the time of the request: the current conditions and four 15-minute amounts."""
    now = int(app_clock.wall())
    quarter = now // 900 * 900
    times = [datetime.fromtimestamp(quarter + 900 * k, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M") for k in range(4)]
    return {
        "utc_offset_seconds": 0,
        "current": {
            "temperature_2m": 9.4,
            "apparent_temperature": 7.1,
            "relative_humidity_2m": 81,
            "pressure_msl": 1021.0,
            "wind_speed_10m": 12.0,
            "wind_gusts_10m": 25.0,
            "wind_direction_10m": 230,
            "precipitation": 0.0,
            "weather_code": 3,
            "uv_index": 0.4,
        },
        "minutely_15": {"time": times, "precipitation": [0.0, 0.0, 0.0, 0.0]},
    }


def hourly_part(provider: Provider) -> list[httpx.Request]:
    """The requests of the hourly part, without those of the freezing level of GFS made with it (ADR 0103)."""
    return [r for r in provider.with_param("past_hours") if not is_freezing_request(r)]


class OpenMeteo(Provider):
    """Open-Meteo answering its three parts at any place (the recorded daily and hourly parts of Paris), and the freezing levels of
    GFS read with the hourly part; while ``fail_hourly`` is set, the hourly part answers 503."""

    def __init__(self) -> None:
        self.fail_hourly = False
        self.hourly, self.daily = _recorded("paris_open_meteo_hourly"), _recorded("paris_open_meteo_daily")
        super().__init__(answer=self.respond)

    def respond(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if is_freezing_request(request):
            return httpx.Response(200, json=gfs_freezing())
        if "past_hours" in params:
            return httpx.Response(503) if self.fail_hourly else httpx.Response(200, json=self.hourly)
        if "daily" in params:
            return httpx.Response(200, json=self.daily)
        return httpx.Response(200, json=_now_part())

    def hourly_asked(self, lat: float, lon: float) -> int:
        """Requests for the hourly part of the cell of ``lat, lon`` (the cell is snapped on the 0.05° grid of the forecast)."""
        cell = OpenMeteoCollector(grid_deg=0.05).hourly_cache_key_for(lat, lon).split(":", 1)[1]
        return sum(
            1
            for r in hourly_part(self)
            if f"{r.url.params['latitude']},{r.url.params['longitude']}" == cell
        )


def _gateway_of_paris() -> Provider:
    now, daily = _recorded("paris_gateway_now"), _recorded("paris_gateway_daily")
    return Provider(answer=lambda request: httpx.Response(200, json=now if "current" in request.url.params else daily))


def _france_service(tmp_path: Path, public: OpenMeteo, name: str = "france.db") -> Any:
    return make_service(
        tmp_path / name,
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=_gateway_of_paris().client()),
    )


def _whole_service(tmp_path: Path, public: Provider, name: str = "whole.db") -> Any:
    return make_service(tmp_path / name, open_meteo=OpenMeteoCollector(http_client=public.client()))


@pytest.fixture()
def recorded_clock(sim_clock: SimClock) -> SimClock:
    """The simulated clock at the instant of the recording: the hours of the answers are then the hours of the point."""
    sim_clock.EPOCH = RECORDED_AT
    return sim_clock


async def _full_point(service: Any, lat: float, lon: float) -> Any:
    return await service.build_point_response(lat, lon, device_type=DeviceType.WEB, compact=False)


# ------------------------------------------------------------------------------------------------ a failure kept per cell


@pytest.mark.asyncio
async def test_a_failing_hourly_part_is_asked_once_for_the_full_points_of_its_cell_while_others_answer(
    recorded_clock: SimClock, tmp_path: Path
) -> None:
    """Ten full points of Paris within a minute while its hourly part fails, each followed by a point of another cell that Open-Meteo
    answers (other visitors: their successes keep the circuit of the collector closed). The failing part used to be asked at each full
    point (10 requests); it is now asked once, its failure kept for the delay of the circuit (60 s)."""
    public = OpenMeteo()
    public.fail_hourly = True
    service = _france_service(tmp_path, public)
    start = recorded_clock.monotonic()
    for i in range(FULL_POINTS):
        point = await _full_point(service, *PARIS)
        assert point.weather_provider == "Météo-France (AROME, ARPEGE)"  # the point is served by the models all along
        assert point.hourly and all(h.uv_index is None for h in point.hourly)  # without what the part gives
        await service.build_point_response(47.0 + 0.2 * i, 2.35, compact=True)  # another cell: its daily part answers
    assert recorded_clock.monotonic() - start < service.open_meteo.recovery_timeout_seconds
    assert service.open_meteo.circuit_state == CircuitState.CLOSED
    assert public.hourly_asked(*PARIS) == 1


@pytest.mark.asyncio
async def test_a_failing_hourly_part_no_longer_opens_the_circuit_of_every_point(recorded_clock: SimClock, tmp_path: Path) -> None:
    """The same ten full points with nobody else asking: the failing part of one cell used to be asked three times and open the circuit
    of the whole collector for a minute, which also refused the "now" part of every point Open-Meteo serves whole. It is asked once,
    and the circuit stays closed."""
    public = OpenMeteo()
    public.fail_hourly = True
    service = _france_service(tmp_path, public)
    for _ in range(FULL_POINTS):
        await _full_point(service, *PARIS)
    assert public.hourly_asked(*PARIS) == 1
    assert service.open_meteo.circuit_state == CircuitState.CLOSED

    elsewhere = await service.build_point_response(*MADRID, compact=True)
    assert elsewhere.weather_provider == "Open-Meteo"


@pytest.mark.asyncio
async def test_a_failing_hourly_part_is_read_again_after_the_delay_and_its_values_come_back(recorded_clock: SimClock, tmp_path: Path) -> None:
    """No longer deprived than the delay: the part fails once, answers again at once, and the full points of the next minute still go
    without it (no request); the first full point after the delay reads it, and its values are back."""
    public = OpenMeteo()
    public.fail_hourly = True
    service = _france_service(tmp_path, public)
    delay = service.open_meteo.recovery_timeout_seconds
    assert delay == 60

    await _full_point(service, *PARIS)
    assert public.hourly_asked(*PARIS) == 1
    public.fail_hourly = False

    recorded_clock.advance(delay - 1)
    point = await _full_point(service, *PARIS)
    assert public.hourly_asked(*PARIS) == 1  # within the delay: not asked
    assert point.hourly and all(h.uv_index is None for h in point.hourly)

    recorded_clock.advance(1)
    point = await _full_point(service, *PARIS)
    assert public.hourly_asked(*PARIS) == 2  # the delay is over: read again
    assert point.hourly and all(h.uv_index is not None for h in point.hourly)
    assert len([r for r in public.requests if is_freezing_request(r)]) == 1  # with the freezing level of GFS, read with it


@pytest.mark.asyncio
async def test_the_failure_of_one_cell_keeps_no_other_cell_from_its_hourly_part(recorded_clock: SimClock, tmp_path: Path) -> None:
    """The failure is kept for the cell that failed, not for the collector: a full point of another cell reads its own part."""
    public = OpenMeteo()
    public.fail_hourly = True
    service = _france_service(tmp_path, public)
    await _full_point(service, *PARIS)
    public.fail_hourly = False

    lyon = (45.76, 4.84)
    point = await _full_point(service, *lyon)
    assert public.hourly_asked(*lyon) == 1
    assert point.hourly and all(h.uv_index is not None for h in point.hourly)


@pytest.mark.asyncio
async def test_a_failure_of_a_read_ahead_of_any_visitor_keeps_no_visitor_from_the_hourly_part(
    recorded_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cells of the main towns are read ahead of any visitor from our own instance only, never from the public API (``warm_point``,
    ADR 0087). A failure of such a read is not kept: a visitor's full point of the same cell, just after, still reads the part, from
    the public API when the instance fails."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://open-meteo.internal:8081/v1/forecast")
    recorded = OpenMeteo()

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "open-meteo.internal" and "past_hours" in request.url.params:
            return httpx.Response(503)
        return recorded.respond(request)

    provider = Provider(answer=answer)
    service = _whole_service(tmp_path, provider)
    assert await service.warm_point(*MADRID)  # the weather of the cell is read, its hourly part fails
    assert [r.url.host for r in hourly_part(provider)] == ["open-meteo.internal"]

    point = await _full_point(service, *MADRID)
    assert point.hourly
    assert [r.url.host for r in hourly_part(provider)] == ["open-meteo.internal", "open-meteo.internal", "api.open-meteo.com"]


@pytest.mark.asyncio
async def test_a_visitor_who_shares_a_failed_read_ahead_keeps_no_failure_for_the_visitors_after_him(
    recorded_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A visitor's full point that comes while the read ahead of the same cell is on its way shares that read (``BaseCollector`` joins
    the requests in flight), which cannot ask the public API. When our own instance fails it, that visitor goes without the hours, as
    before ADR 0094; but the failure is not kept for the visitors after him, since the public API was never asked: the next one, a
    second later, reads the part from it. Found by a review of #339, where the visitor kept the failure a minute in his own name."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://open-meteo.internal:8081/v1/forecast")
    recorded = OpenMeteo()
    started, release = asyncio.Event(), asyncio.Event()

    class HeldInstance(Provider):
        """Our own instance holds the read ahead of the hourly part until the test lets it answer 503."""

        async def __call__(self, request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if request.url.host == "open-meteo.internal" and "past_hours" in request.url.params:
                started.set()
                await release.wait()
                return httpx.Response(503)
            return recorded.respond(request)

    provider = HeldInstance()
    service = _whole_service(tmp_path, provider)
    warm = asyncio.create_task(service.warm_point(*MADRID))
    await asyncio.wait_for(started.wait(), 5)
    visitor = asyncio.create_task(_full_point(service, *MADRID))
    for _ in range(50):
        await asyncio.sleep(0)
    assert not visitor.done()  # waiting for the read ahead it joined
    release.set()
    assert await warm
    assert (await visitor).hourly is None  # it shared a read that could not ask the public API
    assert [r.url.host for r in hourly_part(provider)] == ["open-meteo.internal"]

    recorded_clock.advance(1)
    point = await _full_point(service, *MADRID)
    assert point.hourly
    assert [r.url.host for r in hourly_part(provider)] == ["open-meteo.internal", "open-meteo.internal", "api.open-meteo.com"]


@pytest.mark.asyncio
async def test_a_failure_is_kept_even_when_every_caller_of_the_read_was_cancelled(recorded_clock: SimClock, tmp_path: Path) -> None:
    """A read, once sent, goes on when its callers are gone (a client that hangs up: ``BaseCollector`` shares it in a task of its own).
    Its failure is kept by the read itself, not by a caller: the next call within the delay asks nothing. Found by a review of #339,
    where a read whose only caller was cancelled kept nothing, and the cell was asked again at once."""
    public = OpenMeteo()
    public.fail_hourly = True
    collector = OpenMeteoCollector(http_client=public.client())

    caller = asyncio.create_task(collector.fetch_hourly(*MADRID, expired_fallback=False))
    while not public.with_param("past_hours"):
        await asyncio.sleep(0)
    caller.cancel()
    await asyncio.gather(caller, return_exceptions=True)
    for _ in range(20):  # the read itself goes on, and fails
        await asyncio.sleep(0)
    assert collector.failures_total == 1

    recorded_clock.advance(collector.recovery_timeout_seconds - 1)
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch_hourly(*MADRID, expired_fallback=False)
    assert public.hourly_asked(*MADRID) == 1  # within the delay: not asked again

    recorded_clock.advance(1)
    public.fail_hourly = False
    assert (await collector.fetch_hourly(*MADRID, expired_fallback=False))["hourly_all"]
    assert public.hourly_asked(*MADRID) == 2


@pytest.mark.asyncio
async def test_a_point_open_meteo_serves_whole_asks_a_failing_hourly_part_once_too(recorded_clock: SimClock, tmp_path: Path) -> None:
    """The same rule for a point outside the boxes of the models: ten full points of Madrid while its hourly part fails, other cells
    answering between them. Before: one request a point."""
    public = OpenMeteo()
    public.fail_hourly = True
    service = _whole_service(tmp_path, public)
    for i in range(FULL_POINTS):
        point = await _full_point(service, *MADRID)
        assert point.weather_provider == "Open-Meteo"
        assert point.hourly is None
        await service.build_point_response(38.0 + 0.2 * i, -3.70, compact=True)
    assert public.hourly_asked(*MADRID) == 1


# ------------------------------------------------------------------------------------------------ a point Open-Meteo serves whole


@pytest.mark.asyncio
async def test_a_point_open_meteo_serves_whole_leaves_out_an_expired_hourly_part_that_cannot_be_read_again(
    recorded_clock: SimClock, tmp_path: Path
) -> None:
    """Outside the boxes of the models, the hourly part is the point's own hours. Past its 6 hours and failing, it used to be served
    from its expired entry, as fresh: the hours of a series 6 hours old (and of any age, as long as the cache holds it), with the
    provider "Open-Meteo" and ``fallback_used`` false, the current conditions and the days being read fresh. They are now left out, as
    when the part fails cold (``hourly`` null), the point itself served as before."""
    public = OpenMeteo()
    service = _whole_service(tmp_path, public)
    point = await _full_point(service, *MADRID)
    assert point.hourly and point.pressure_history  # read fresh

    recorded_clock.advance(OpenMeteoCollector.HOURLY_TTL_SECONDS + 1)
    public.fail_hourly = True
    point = await _full_point(service, *MADRID)
    assert point.weather_provider == "Open-Meteo" and point.fallback_used is False
    assert point.current is not None and point.current.temp_c == 9.4
    assert point.hourly is None
    assert point.pressure_history is None


@pytest.mark.asyncio
async def test_the_answer_held_for_a_late_instance_of_our_own_still_gives_a_whole_point_its_hours(
    recorded_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit of the rule above, as for the points the models serve: while our own instance is late, the hourly part it gave
    stands in up to ``KEPT_ANSWER_GRACE_S`` past its 6 hours (ADR 0039), and the public API is not asked."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://open-meteo.internal:8081/v1/forecast")
    recorded = OpenMeteo()
    late = {"now": False}

    def own_instance(request: httpx.Request) -> httpx.Response:
        if late["now"] and "past_hours" in request.url.params:
            raise httpx.ReadTimeout("slow", request=request)
        return recorded.respond(request)

    own = Provider(answer=own_instance)
    service = _whole_service(tmp_path, own)
    point = await _full_point(service, *MADRID)
    assert point.hourly

    recorded_clock.advance(OpenMeteoCollector.HOURLY_TTL_SECONDS + 1)
    late["now"] = True
    point = await _full_point(service, *MADRID)
    assert point.hourly and point.pressure_history
    assert {request.url.host for request in own.requests} == {"open-meteo.internal"}
