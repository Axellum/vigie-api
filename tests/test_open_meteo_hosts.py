"""A self-hosted Open-Meteo asked first, the public API as a fallback (ADR 0039, ``app/collectors/open_meteo_hosts.py``)."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.base import CacheEntry, UseKeptAnswer
from app.collectors.flood_air import (
    DEFAULT_OPEN_METEO_AIR_QUALITY_URL,
    OpenMeteoAirQualityCollector,
    open_meteo_air_quality_url,
)
from app.collectors.open_meteo_hosts import (
    KEPT_ANSWER_GRACE_S,
    SELF_HOSTED_LATE_BEFORE_PAUSE,
    SELF_HOSTED_PAUSE_S,
    get_open_meteo,
    has_values,
    missing_requested_variables,
    public_fallback_enabled,
)
from app.collectors.weather import DEFAULT_OPEN_METEO_FORECAST_URL, MetNorwayCollector, OpenMeteoCollector
from tests import samples
from tests.helpers import Provider, forecast_provider, make_service

OWN = "http://open-meteo.internal:8081/v1/forecast"
PARAMS = {"latitude": "40.0", "longitude": "-3.7", "current": "temperature_2m"}
WITH_VALUES = {"current": {"time": 1, "temperature_2m": 12.5}}
ALL_NULL = {"current": {"time": 1, "temperature_2m": None}}


class Upstream:
    """Answers the self-hosted host and the public one from Python, and records which host was asked."""

    def __init__(self, own: Any, public: Any = WITH_VALUES) -> None:
        self.own = own
        self.public = public
        self.hosts: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.hosts.append(request.url.host)
        answer = self.own if request.url.host == "open-meteo.internal" else self.public
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return answer
        return httpx.Response(200, json=answer)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


def test_has_values() -> None:
    assert has_values(WITH_VALUES)
    assert not has_values(ALL_NULL)
    assert has_values({"hourly": {"time": [1, 2], "wave_height": [None, 1.2]}})
    assert not has_values({"hourly": {"time": [1, 2], "wave_height": [None, None]}})
    assert has_values([ALL_NULL, WITH_VALUES])  # several places in one request
    assert not has_values({"error": True, "reason": "no data"})
    assert not has_values("text")


def test_public_fallback_switch() -> None:
    assert public_fallback_enabled({})
    assert public_fallback_enabled({"VIGIE_OPEN_METEO_PUBLIC_FALLBACK": "1"})
    for off in ("0", "false", "No", " off "):
        assert not public_fallback_enabled({"VIGIE_OPEN_METEO_PUBLIC_FALLBACK": off})


def test_air_quality_url_from_env() -> None:
    assert open_meteo_air_quality_url({}) == DEFAULT_OPEN_METEO_AIR_QUALITY_URL
    assert open_meteo_air_quality_url({"VIGIE_OPEN_METEO_AIR_QUALITY_URL": " http://x/v1/air-quality "}) == (
        "http://x/v1/air-quality"
    )


def test_air_quality_collector_reads_its_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_AIR_QUALITY_URL", "http://open-meteo.internal:8081/v1/air-quality")
    assert OpenMeteoAirQualityCollector().BASE_URL == "http://open-meteo.internal:8081/v1/air-quality"


async def _ask(collector: OpenMeteoCollector, upstream: Upstream, url: str = OWN) -> httpx.Response:
    async with upstream.client() as client:
        return await get_open_meteo(collector, client, url, DEFAULT_OPEN_METEO_FORECAST_URL, PARAMS)


async def test_self_hosted_answer_is_used_and_not_counted(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=WITH_VALUES, public={"current": {"time": 1, "temperature_2m": 99.0}})
    response = await _ask(collector, upstream)
    assert response.json() == WITH_VALUES
    assert upstream.hosts == ["open-meteo.internal"]
    assert collector.usage.calls(sim_clock.monotonic()) == 0  # outside the public quota
    assert (collector.self_hosted_calls, collector.public_fallbacks) == (1, 0)


async def test_public_url_alone_is_counted_as_before(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=WITH_VALUES)
    await _ask(collector, upstream, url=DEFAULT_OPEN_METEO_FORECAST_URL)
    assert upstream.hosts == ["api.open-meteo.com"]
    assert collector.usage.calls(sim_clock.monotonic()) == 1
    assert collector.self_hosted_calls == 0


@pytest.mark.parametrize(
    "own",
    [
        httpx.Response(503, text="down"),
        httpx.Response(400, json={"error": True, "reason": "Missing native ICON grid artifact"}),
        httpx.Response(200, text="<html>not json</html>"),
        ALL_NULL,
    ],
    ids=["5xx", "4xx", "not-json", "all-null"],
)
async def test_falls_back_to_the_public_api(sim_clock: Any, own: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=own)
    response = await _ask(collector, upstream)
    assert response.json() == WITH_VALUES
    assert upstream.hosts == ["open-meteo.internal", "api.open-meteo.com"]
    assert collector.usage.calls(sim_clock.monotonic()) == 1  # only the fallback is counted
    assert collector.public_fallbacks == 1


async def test_the_public_api_is_not_asked_for_what_is_ours_alone(sim_clock: Any) -> None:
    asked: list[tuple[str, str]] = []

    def answers(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.host, request.url.params["current"]))
        return httpx.Response(503) if request.url.host == "open-meteo.internal" else httpx.Response(200, json=WITH_VALUES)

    own = {**PARAMS, "current": "temperature_2m,more"}
    async with httpx.AsyncClient(transport=httpx.MockTransport(answers)) as client:
        await get_open_meteo(OpenMeteoCollector(), client, OWN, DEFAULT_OPEN_METEO_FORECAST_URL, PARAMS, own_params=own)
    assert asked == [("open-meteo.internal", "temperature_2m,more"), ("api.open-meteo.com", "temperature_2m")]


async def test_unreachable_instance_is_left_aside_for_a_while(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=httpx.ConnectError("refused"))
    await _ask(collector, upstream)
    await _ask(collector, upstream)  # left aside: straight to the public API
    assert upstream.hosts == ["open-meteo.internal", "api.open-meteo.com", "api.open-meteo.com"]
    sim_clock.advance(SELF_HOSTED_PAUSE_S + 1)
    upstream.own = WITH_VALUES
    await _ask(collector, upstream)  # tried again after the pause
    assert upstream.hosts[-1] == "open-meteo.internal"
    assert collector.public_fallbacks == 2


async def test_fallback_off_keeps_the_instance_answer(sim_clock: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_PUBLIC_FALLBACK", "0")
    collector = OpenMeteoCollector()
    upstream = Upstream(own=ALL_NULL)
    response = await _ask(collector, upstream)
    assert response.json() == ALL_NULL
    upstream.own = httpx.ConnectError("refused")
    with pytest.raises(httpx.ConnectError):
        await _ask(collector, upstream)
    assert upstream.hosts == ["open-meteo.internal", "open-meteo.internal"]
    assert collector.usage.calls(sim_clock.monotonic()) == 0


async def test_weather_collector_goes_to_the_instance_first(sim_clock: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """End to end through ``fetch``: the forecast collector asks the configured instance, not the public API."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN)
    upstream = Upstream(own=httpx.Response(503), public=httpx.Response(503))
    collector = OpenMeteoCollector(http_client=upstream.client())
    with contextlib.suppress(Exception):  # both down: the collector reports it, that is not the point here
        await collector.fetch(cache_key="t", lat=40.0, lon=-3.7)
    assert upstream.hosts[:2] == ["open-meteo.internal", "api.open-meteo.com"]


# ------------------------------------------------------------------------------------------------ a late instance (amendment of 2026-11-30)


def _kept(sim_clock: Any, lifetime_s: float = 900.0) -> CacheEntry[Any]:
    """An answer held by the collector, stored now and fresh for ``lifetime_s``."""
    now = sim_clock.monotonic()
    return CacheEntry(stored_at=now, value={"temp": 12.5}, fresh_until=now + lifetime_s)


async def _ask_kept(collector: OpenMeteoCollector, upstream: Upstream, kept: Any) -> httpx.Response:
    async with upstream.client() as client:
        return await get_open_meteo(collector, client, OWN, DEFAULT_OPEN_METEO_FORECAST_URL, PARAMS, kept=kept)


async def test_a_late_instance_hands_back_the_kept_answer_and_the_public_api_is_not_asked(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=httpx.ReadTimeout("slow"))
    kept = _kept(sim_clock)
    sim_clock.advance(900.0 + KEPT_ANSWER_GRACE_S - 1)  # expired, but within the grace
    with pytest.raises(UseKeptAnswer) as raised:
        await _ask_kept(collector, upstream, kept)
    assert raised.value.entry is kept
    assert upstream.hosts == ["open-meteo.internal"]
    assert (collector.self_hosted_late, collector.kept_answers, collector.public_fallbacks) == (1, 1, 0)
    assert collector.usage.calls(sim_clock.monotonic()) == 0
    assert collector.self_hosted_paused_until == {}  # a single slow read does not set the instance aside


async def test_a_kept_answer_too_old_or_missing_leaves_the_public_api_as_before(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=httpx.ReadTimeout("slow"))
    kept = _kept(sim_clock)
    sim_clock.advance(900.0 + KEPT_ANSWER_GRACE_S + 1)
    assert (await _ask_kept(collector, upstream, kept)).json() == WITH_VALUES
    assert (await _ask_kept(collector, upstream, None)).json() == WITH_VALUES
    assert upstream.hosts == ["open-meteo.internal", "api.open-meteo.com"] * 2
    assert collector.public_fallback_reasons == {"late": 2}
    assert collector.kept_answers == 0


async def test_the_instance_is_left_aside_after_three_late_reads_in_a_row(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=httpx.ReadTimeout("slow"))
    for _ in range(SELF_HOSTED_LATE_BEFORE_PAUSE - 1):
        await _ask(collector, upstream)
    assert collector.self_hosted_paused_until == {}
    await _ask(collector, upstream)  # the third in a row
    assert collector.self_hosted_paused_until[OWN] == sim_clock.monotonic() + SELF_HOSTED_PAUSE_S
    await _ask(collector, upstream)  # left aside: not asked, straight to the public API (nothing kept)
    assert upstream.hosts.count("open-meteo.internal") == 3
    assert collector.public_fallback_reasons == {"late": 3, "set_aside": 1}
    # It answers again after the pause: the run of late reads starts again from zero.
    sim_clock.advance(SELF_HOSTED_PAUSE_S + 1)
    upstream.own = WITH_VALUES
    await _ask(collector, upstream)
    assert collector.self_hosted_late_in_a_row == {}


async def test_one_answer_between_late_reads_keeps_the_instance_in_use(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=httpx.ReadTimeout("slow"))
    for own in (httpx.ReadTimeout("slow"), httpx.ReadTimeout("slow"), WITH_VALUES, httpx.ReadTimeout("slow")):
        upstream.own = own
        await _ask(collector, upstream)
    assert collector.self_hosted_paused_until == {} and collector.self_hosted_late_in_a_row == {OWN: 1}


async def test_an_unreachable_instance_hands_back_the_kept_answer_while_it_is_left_aside(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=httpx.ConnectError("refused"))
    kept = _kept(sim_clock)
    for _ in range(2):  # the failed connection, then a request while the instance is left aside: neither goes public
        with pytest.raises(UseKeptAnswer):
            await _ask_kept(collector, upstream, kept)
    assert upstream.hosts == ["open-meteo.internal"]
    assert (collector.self_hosted_unreachable, collector.kept_answers, collector.public_fallbacks) == (1, 2, 0)


@pytest.mark.parametrize(
    ("own", "reason"),
    [(httpx.Response(503, text="down"), "error"), (httpx.Response(200, text="not json"), "error"), (ALL_NULL, "no_data")],
    ids=["5xx", "not-json", "all-null"],
)
async def test_an_answer_without_data_still_goes_public_even_with_a_kept_answer(sim_clock: Any, own: Any, reason: str) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=own)
    assert (await _ask_kept(collector, upstream, _kept(sim_clock))).json() == WITH_VALUES
    assert collector.public_fallback_reasons == {reason: 1} and collector.kept_answers == 0


async def test_with_the_fallback_off_a_late_instance_serves_kept_within_grace_and_raises_without(
    sim_clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_PUBLIC_FALLBACK", "0")
    collector = OpenMeteoCollector()
    kept = _kept(sim_clock)
    with pytest.raises(UseKeptAnswer) as raised:
        await _ask_kept(collector, Upstream(own=httpx.ReadTimeout("slow")), kept)
    assert raised.value.entry is kept
    assert collector.kept_answers == 1 and collector.public_fallbacks == 0
    # Once the kept answer is past grace (or missing), the error still propagates and the public API is never asked.
    sim_clock.advance(900.0 + KEPT_ANSWER_GRACE_S + 1)
    with pytest.raises(httpx.ReadTimeout):
        await _ask_kept(collector, Upstream(own=httpx.ReadTimeout("slow")), kept)
    with pytest.raises(httpx.ReadTimeout):
        await _ask_kept(collector, Upstream(own=httpx.ReadTimeout("slow")), None)
    assert collector.kept_answers == 1 and collector.public_fallbacks == 0


async def test_pause_state_is_shared_by_host_across_open_meteo_collectors(sim_clock: Any) -> None:
    """Two collectors targeting different paths on the same self-hosted host share its pause state."""
    forecast = OpenMeteoCollector()
    air = OpenMeteoAirQualityCollector()
    air_url = "http://open-meteo.internal:8081/v1/air-quality"
    upstream = Upstream(own=httpx.ReadTimeout("slow"))

    for _ in range(SELF_HOSTED_LATE_BEFORE_PAUSE - 1):
        await _ask(forecast, upstream)
    async with upstream.client() as client:
        await get_open_meteo(air, client, air_url, DEFAULT_OPEN_METEO_AIR_QUALITY_URL, PARAMS)
    # The third timeout on the shared host pauses the origin for every collector.
    await _ask(forecast, upstream)
    assert upstream.hosts.count("open-meteo.internal") == SELF_HOSTED_LATE_BEFORE_PAUSE
    assert forecast.public_fallback_reasons.get("set_aside") == 1


async def test_self_hosted_concurrency_is_capped_per_host(sim_clock: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_LOCAL_CONCURRENCY", "2")
    in_flight = 0
    peak = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.02)
        in_flight -= 1
        return httpx.Response(200, json=WITH_VALUES)

    forecast = OpenMeteoCollector()
    air = OpenMeteoAirQualityCollector()
    air_url = "http://open-meteo.internal:8081/v1/air-quality"
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await asyncio.gather(
            get_open_meteo(forecast, client, OWN, DEFAULT_OPEN_METEO_FORECAST_URL, PARAMS),
            get_open_meteo(forecast, client, OWN, DEFAULT_OPEN_METEO_FORECAST_URL, PARAMS),
            get_open_meteo(air, client, air_url, DEFAULT_OPEN_METEO_AIR_QUALITY_URL, PARAMS),
            get_open_meteo(air, client, air_url, DEFAULT_OPEN_METEO_AIR_QUALITY_URL, PARAMS),
        )
    assert peak == 2


async def test_missing_requested_variables_tracks_partial_nulls_per_place(sim_clock: Any) -> None:
    params = {
        "latitude": "48.8,51.5",
        "longitude": "2.3,-0.1",
        "current": "temperature_2m,wind_speed_10m",
        "hourly": "precipitation,cloud_cover",
    }
    batch_payload = [
        {
            "current": {"time": 1, "temperature_2m": 11.0, "wind_speed_10m": None},
            "hourly": {"time": [1, 2], "precipitation": [0.0, 0.2], "cloud_cover": [None, None]},
        },
        {
            "current": {"time": 1, "temperature_2m": 9.5, "wind_speed_10m": None},
            "hourly": {"time": [1, 2], "precipitation": [0.1, None], "cloud_cover": [40, None]},
        },
    ]
    assert has_values(batch_payload)
    assert missing_requested_variables(batch_payload, params) == {
        "current.wind_speed_10m": 2,
        "hourly.cloud_cover": 1,
    }
    collector = OpenMeteoCollector()
    upstream = Upstream(own=batch_payload)
    async with upstream.client() as client:
        resp = await get_open_meteo(collector, client, OWN, DEFAULT_OPEN_METEO_FORECAST_URL, params)
    assert resp.status_code == 200
    assert collector.public_fallbacks == 0
    assert collector.self_hosted_missing_vars == {"current.wind_speed_10m": 2, "hourly.cloud_cover": 1}
    use = collector.get_health().self_hosted
    assert use is not None and use.missing_vars == {"current.wind_speed_10m": 2, "hourly.cloud_cover": 1}


async def test_the_collector_serves_its_kept_entry_stale_and_does_not_count_a_failure(
    sim_clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end through ``fetch_ex``: the entry is served even when the caller refuses stale values, the circuit stays closed."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN)
    full = samples.open_meteo_payload()
    upstream = Upstream(own=full, public=full)
    collector = OpenMeteoCollector(http_client=upstream.client())
    first = await collector.fetch_ex("t", lat=48.85, lon=2.35, allow_stale_on_error=False)
    sim_clock.advance(901.0)
    upstream.own = httpx.ReadTimeout("slow")
    for _ in range(4):  # left aside after three: the fourth is served without a request
        again = await collector.fetch_ex("t", lat=48.85, lon=2.35, allow_stale_on_error=False)
        assert (again.value, again.stale, again.kept) == (first.value, True, True)
    assert upstream.hosts == ["open-meteo.internal"] * 4
    assert collector.consecutive_failures == 0 and collector.last_error is None and collector.kept_answers == 4


async def test_the_weather_of_a_point_keeps_the_kept_answer_and_does_not_ask_met_norway(
    sim_clock: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN)
    forecast = forecast_provider()
    late = {"now": False}

    def own_or_public(request: httpx.Request) -> httpx.Response:
        if request.url.host == "open-meteo.internal" and late["now"]:
            raise httpx.ReadTimeout("slow", request=request)
        assert forecast.answer is not None
        return forecast.answer(request)

    provider = Provider(answer=own_or_public)
    met_norway = Provider(payload={})
    service = make_service(
        tmp_path / "kept.db",
        open_meteo=OpenMeteoCollector(http_client=provider.client()),
        met_norway=MetNorwayCollector(http_client=met_norway.client()),
    )
    first, first_fallback = await service._fetch_weather_sources(59.91, 10.75)
    assert first is not None and first_fallback is False
    sim_clock.advance(901.0)  # the "now" part has to be read again; the instance is late
    late["now"] = True
    bundle, fallback = await service._fetch_weather_sources(59.91, 10.75)
    assert bundle is not None and fallback is True
    assert bundle["stale"] is True and bundle["kept"] is True and bundle["provider_name"] == "Open-Meteo (stale cache)"
    assert bundle["current"] == first["current"]
    assert met_norway.requests == []
    assert {request.url.host for request in provider.requests} == {"open-meteo.internal"}


# ------------------------------------------------------------------------------------------------ the counters in the health


def test_a_collector_that_asked_no_instance_reports_none() -> None:
    assert OpenMeteoCollector().get_health().self_hosted is None


async def test_the_counters_are_in_the_provider_health(sim_clock: Any) -> None:
    collector = OpenMeteoCollector()
    upstream = Upstream(own=httpx.ReadTimeout("slow"))
    with pytest.raises(UseKeptAnswer):
        await _ask_kept(collector, upstream, _kept(sim_clock))
    upstream.own = ALL_NULL
    await _ask(collector, upstream)
    use = collector.get_health().self_hosted
    assert use is not None
    assert use.model_dump() == {
        "calls": 2,
        "late": 1,
        "unreachable": 0,
        "kept_answers": 1,
        "public_fallbacks": 1,
        "public_fallback_reasons": {"late": 0, "unreachable": 0, "set_aside": 0, "error": 0, "no_data": 1},
        "missing_vars": {},
    }


def test_the_health_answer_carries_the_counters_and_their_sum(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    collectors = (world.aggregator.open_meteo, world.aggregator.marine)
    for index, collector in enumerate(collectors, start=1):
        monkeypatch.setattr(collector, "self_hosted_asked", True)
        monkeypatch.setattr(collector, "self_hosted_calls", 10 * index)
        monkeypatch.setattr(collector, "kept_answers", index)
        monkeypatch.setattr(collector, "public_fallbacks", 1)
        monkeypatch.setattr(collector, "public_fallback_reasons", {"no_data": 1})
    health = world.client.get("/v1/health").json()
    by_id = {p["provider_id"]: p for p in health["providers"]}
    assert by_id["open_meteo_hd"]["self_hosted"]["calls"] == 10
    assert by_id["usgs_eq"]["self_hosted"] is None
    summary = health["providers_summary"]["self_hosted_open_meteo"]
    assert summary["calls"] >= 30 and summary["kept_answers"] >= 3 and summary["public_fallback_reasons"]["no_data"] >= 2
