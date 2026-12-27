"""Tests for the internal Prometheus metrics endpoint (``GET /internal/metrics``)."""

from __future__ import annotations

import asyncio
import gc
import platform
import re
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from prometheus_client.parser import text_string_to_metric_families

from app import clock, metrics
from app.collectors.base import BaseCollector, CacheEntry, UseKeptAnswer
from app.collectors.budget import CallBudget, Limit, Quota
from app.collectors.open_meteo_hosts import get_open_meteo
from app.main import scheduler, ws_hub
from app.models.schemas import SELF_HOSTED_FALLBACK_REASONS, CircuitState
from tests.conftest import World
from tests.helpers import SimClock


def _parse_samples(payload: str) -> dict[str, list[tuple[dict[str, str], float]]]:
    parsed: dict[str, list[tuple[dict[str, str], float]]] = {}
    for family in text_string_to_metric_families(payload):
        for sample in family.samples:
            parsed.setdefault(sample.name, []).append((dict(sample.labels), float(sample.value)))
    return parsed


def _sample_value(samples: dict[str, list[tuple[dict[str, str], float]]], name: str, **labels: str) -> float:
    for sample_labels, value in samples.get(name, []):
        if all(sample_labels.get(k) == v for k, v in labels.items()):
            return value
    raise AssertionError(f"Metric sample {name}{labels} not found in {samples.get(name, [])}")


def _assert_no_place_in_exposition(payload: str, *places: str, values_of: tuple[str, ...] = ("",)) -> None:
    """No place in the exposition: not in a comment, not in a metric name or a label, and no sample is the value of one.

    A search for the digits over the whole text also reads the numbers, and a duration that merely begins with the digits of a
    longitude failed the test on a slow runner (``vigie_api_http_request_cpu_seconds_total{route="__unmatched__"} 2.3585...``).
    A place leaks as text of a comment, a name or a label, or as a value equal to it.

    The text is searched on every line. A value is compared with the places only on the series whose name begins with one of
    ``values_of`` (every series by default): the ones the code under test writes. The others hold measures of the run, and one
    of them can equal a place by chance: on Linux ``process_cpu_seconds_total`` moves in steps of 0.01 s, so it can read ``2.35``.
    """
    for line in payload.splitlines():
        if not line.strip():
            continue
        if line.startswith("#"):
            text, value = line, None
        else:
            text, _, raw = line.rpartition(" ")
            value = float(raw) if text.startswith(values_of) else None
        for place in places:
            assert place not in text, f"{place!r} is in the text of {line!r}"
            assert value is None or abs(value - float(place)) > 1e-9, f"{place!r} is the value of {line!r}"


@pytest.mark.parametrize(
    "leaking",
    [
        'vigie_api_http_requests_total{route="/v1/point/48.8566/2.3522"} 1.0',  # in a label
        "vigie_api_followed_48.8566_total 1.0",  # in a name
        "vigie_api_ws_followed_points 48.8566",  # as a value
        "# HELP vigie_api_ws_followed_points Points near 48.8566, 2.3522.",  # in a comment
    ],
)
def test_the_coordinates_guard_still_catches_a_place_in_the_exposition(leaking: str) -> None:
    with pytest.raises(AssertionError):
        _assert_no_place_in_exposition(f"# TYPE vigie_api_x gauge\nvigie_api_x 1.0\n{leaking}\n", "48.8566", "2.3522")


def test_the_coordinates_guard_does_not_read_a_duration_that_begins_with_the_digits_of_a_longitude() -> None:
    line = 'vigie_api_http_request_cpu_seconds_total{route="__unmatched__"} 2.3585438200001327'
    assert "2.35" in line  # what the old search for the digits took for a leak
    _assert_no_place_in_exposition(f"# TYPE vigie_api_x counter\n{line}\nvigie_api_y 48.0\n", "48.8566", "2.3522", "48.85", "2.35")


def test_the_coordinates_guard_compares_values_only_on_the_series_it_is_given() -> None:
    page = "# TYPE process_cpu_seconds_total counter\nprocess_cpu_seconds_total 2.35\n"
    with pytest.raises(AssertionError):  # every series by default
        _assert_no_place_in_exposition(page, "48.85", "2.35")
    _assert_no_place_in_exposition(page, "48.85", "2.35", values_of=("vigie_api_ws_",))  # the CPU time of the run is not a place
    with pytest.raises(AssertionError):  # a series it is given is still read
        _assert_no_place_in_exposition(f"{page}vigie_api_ws_followed_points 48.85\n", "48.85", "2.35", values_of=("vigie_api_ws_",))
    with pytest.raises(AssertionError):  # and the text of every line is still searched
        _assert_no_place_in_exposition(f'{page}process_x{{place="2.35"}} 1.0\n', "48.85", "2.35", values_of=("vigie_api_ws_",))


class _DummyCollector(BaseCollector[dict[str, Any]]):
    def __init__(self, provider_id: str = "dummy_metrics_provider", quota: Quota | None = None) -> None:
        super().__init__(
            provider_id=provider_id,
            name="Dummy Metrics Provider",
            domain="weather",
            ttl_seconds=60,
            failure_threshold=2,
            recovery_timeout_seconds=30,
        )
        if quota is not None:
            self.budget = CallBudget(quota, 0.9)
        self.handler: Any = None

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> dict[str, Any]:
        if self.handler is not None:
            res = self.handler(client, kwargs)
            if asyncio.iscoroutine(res):
                return await res
            return res
        return {"ok": True}


def test_internal_metrics_endpoint_headers_schema_and_admin_token(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_ADMIN_TOKEN", "test-admin-token-value")
    resp = world.client.get("/internal/metrics")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain; version=0.0.4")
    schema = world.client.get("/openapi.json").json()
    assert "/internal/metrics" not in schema["paths"]


def test_http_middleware_route_normalization_and_zero_pii(world: World) -> None:
    resp = world.client.get("/v1/point", params={"lat": 48.8566, "lon": 2.3522})
    assert resp.status_code == 200

    missing = world.client.get("/nonexistent/secret-path?lat=48.8566&lon=2.3522&email=alice@example.org")
    assert missing.status_code == 404

    zone_resp = world.client.delete("/v1/zones/does-not-exist")
    assert zone_resp.status_code == 404

    payload = world.client.get("/internal/metrics").text
    samples = _parse_samples(payload)

    assert _sample_value(samples, "vigie_api_http_requests_total", method="GET", route="/v1/point", status="200") >= 1.0
    assert _sample_value(samples, "vigie_api_http_requests_total", method="GET", route="__unmatched__", status="404") >= 1.0
    assert _sample_value(samples, "vigie_api_http_requests_total", method="DELETE", route="/v1/zones/{zone_id}", status="404") >= 1.0
    assert _sample_value(samples, "vigie_api_http_request_duration_seconds_count", method="GET", route="/v1/point") >= 1.0
    assert _sample_value(samples, "vigie_api_http_request_cpu_seconds_total", route="/v1/point") >= 0.0
    assert _sample_value(samples, "vigie_api_http_in_flight_requests", route="/v1/point") == 0.0
    assert _sample_value(samples, "vigie_api_http_in_flight_requests", route="__unmatched__") == 0.0

    # Zero PII in exposition output
    _assert_no_place_in_exposition(payload, "48.8566", "2.3522")
    assert "alice@example.org" not in payload
    assert "secret-path" not in payload
    assert "does-not-exist" not in payload
    assert re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", payload) is None


def test_websocket_gauges_count_without_coordinates(world: World) -> None:
    with world.client.websocket_connect("/v1/stream") as socket:
        assert socket.receive_json()["event"] == "initial_snapshot"
        socket.send_json({"action": "follow", "lat": 48.8566, "lon": 2.3522})
        assert socket.receive_json()["event"] == "vigilance_state"

        payload = world.client.get("/internal/metrics").text
        samples = _parse_samples(payload)
        assert _sample_value(samples, "vigie_api_ws_connections_active") >= 1.0
        assert _sample_value(samples, "vigie_api_ws_followed_points") >= 1.0
        # Following a point writes the gauges of the WebSocket: their values are the ones that could hold a place
        _assert_no_place_in_exposition(payload, "48.8566", "2.3522", "48.85", "2.35", values_of=("vigie_api_ws_",))

    after_payload = world.client.get("/internal/metrics").text
    after_samples = _parse_samples(after_payload)
    assert _sample_value(after_samples, "vigie_api_ws_connections_active") == 0.0
    assert _sample_value(after_samples, "vigie_api_ws_followed_points") == 0.0


async def test_event_loop_lag_monitor_ticks_and_stops() -> None:
    before = _parse_samples(metrics.generate_latest(metrics.REGISTRY).decode("utf-8"))
    before_count = _sample_value(before, "vigie_api_asyncio_event_loop_lag_histogram_seconds_count")

    task = metrics.start_event_loop_lag_monitor(interval=0.01)
    assert not task.done()
    await asyncio.sleep(0.05)
    await metrics.stop_event_loop_lag_monitor()
    assert task.done()

    after = _parse_samples(metrics.generate_latest(metrics.REGISTRY).decode("utf-8"))
    after_count = _sample_value(after, "vigie_api_asyncio_event_loop_lag_histogram_seconds_count")
    assert after_count > before_count
    assert _sample_value(after, "vigie_api_asyncio_event_loop_lag_seconds") >= 0.0


async def test_provider_cache_eviction_errors_budget_and_quota(sim_clock: SimClock) -> None:
    quota = Quota(group="dummy-group", limits=(Limit(window_s=60, calls=10),), source_url="https://example.org")
    collector = _DummyCollector(provider_id="dummy_provider_test", quota=quota)
    collector.cache_max_entries = 2

    # 1. Cache miss + _spend call + eviction
    async def ok_collect(client: httpx.AsyncClient, kwargs: dict[str, Any]) -> dict[str, Any]:
        collector._spend({})
        return {"k": kwargs.get("k")}

    collector.handler = ok_collect
    assert (await collector.fetch_ex("k1", k=1)).stale is False
    assert (await collector.fetch_ex("k1", k=1)).stale is False  # hit
    assert (await collector.fetch_ex("k2", k=2)).stale is False  # miss
    assert (await collector.fetch_ex("k3", k=3)).stale is False  # miss -> evicts k1

    # 2. Stale serve on error and error classification
    req = httpx.Request("GET", "https://example.org/data?api_key=secret")
    error_sequence: list[Exception] = [
        httpx.ReadTimeout("timed out", request=req),
        httpx.ConnectError("connection refused", request=req),
        httpx.HTTPStatusError("404", request=req, response=httpx.Response(404, request=req)),
        httpx.HTTPStatusError("503", request=req, response=httpx.Response(503, request=req)),
        ValueError("bad json"),
        RuntimeError("unexpected"),
    ]

    for idx, exc in enumerate(error_sequence):
        def _raise_exc(client: httpx.AsyncClient, kwargs: dict[str, Any], _exc: Exception = exc) -> dict[str, Any]:
            raise _exc

        collector.handler = _raise_exc
        if idx < 2:
            # First two failures keep circuit CLOSED (failure_threshold=2 opens on 2nd failure)
            fetched = await collector.fetch_ex("k2", force_refresh=True)
            assert fetched.stale is True
        else:
            # Reset circuit to CLOSED so each error class hits _collect
            collector.circuit_state = CircuitState.CLOSED
            collector.consecutive_failures = 0
            fetched = await collector.fetch_ex("k2", force_refresh=True)
            assert fetched.stale is True

    # Verify circuit open gauge = 2 when OPEN
    collector.circuit_state = CircuitState.OPEN
    collector.opened_at_monotonic = sim_clock.monotonic()

    # 3. Budget exhaustion
    collector.circuit_state = CircuitState.CLOSED
    collector.consecutive_failures = 0
    # 3 calls already spent out of effective limit 9 (10 * 0.9). Spend 6 more -> 9.
    for _ in range(6):
        collector._spend({})

    def _spend_and_fail(client: httpx.AsyncClient, kwargs: dict[str, Any]) -> dict[str, Any]:
        collector._spend({})
        return {"ok": True}

    collector.handler = _spend_and_fail
    fetched = await collector.fetch_ex("k2", force_refresh=True)
    assert fetched.stale is True

    # Sync collector metrics and inspect
    metrics._sync_collectors([collector])
    payload = metrics.generate_latest(metrics.REGISTRY).decode("utf-8")
    samples = _parse_samples(payload)

    pid = "dummy_provider_test"
    assert _sample_value(samples, "vigie_api_provider_cache_requests_total", provider=pid, outcome="hit") == 1.0
    assert _sample_value(samples, "vigie_api_provider_cache_requests_total", provider=pid, outcome="miss") == 3.0
    assert _sample_value(samples, "vigie_api_provider_cache_requests_total", provider=pid, outcome="stale") == 7.0
    assert _sample_value(samples, "vigie_api_provider_cache_evictions_total", provider=pid) == 1.0
    assert _sample_value(samples, "vigie_api_provider_cache_entries", provider=pid) == 2.0
    assert _sample_value(samples, "vigie_api_provider_calls_total", provider=pid) == 9.0
    assert _sample_value(samples, "vigie_api_provider_budget_refusals_total", provider=pid) == 1.0
    assert _sample_value(samples, "vigie_api_provider_request_duration_seconds_count", provider=pid) == 10.0

    for err_type in ("timeout", "connect", "http_4xx", "http_5xx", "parse", "other", "budget"):
        assert _sample_value(samples, "vigie_api_provider_errors_total", provider=pid, error_type=err_type) == 1.0

    assert _sample_value(samples, "vigie_api_provider_quota_used", provider=pid, quota_group="dummy-group", window_s="60") == 9.0
    assert _sample_value(samples, "vigie_api_provider_quota_limit", provider=pid, quota_group="dummy-group", window_s="60") == 9.0
    assert _sample_value(samples, "vigie_api_provider_quota_ratio", provider=pid, quota_group="dummy-group", window_s="60") == pytest.approx(1.0)
    assert _sample_value(samples, "vigie_api_provider_circuit_state", provider=pid) == 0.0

    collector.circuit_state = CircuitState.HALF_OPEN
    metrics._sync_collectors([collector])
    samples_half = _parse_samples(metrics.generate_latest(metrics.REGISTRY).decode("utf-8"))
    assert _sample_value(samples_half, "vigie_api_provider_circuit_state", provider=pid) == 1.0

    collector.circuit_state = CircuitState.OPEN
    metrics._sync_collectors([collector])
    samples_open = _parse_samples(metrics.generate_latest(metrics.REGISTRY).decode("utf-8"))
    assert _sample_value(samples_open, "vigie_api_provider_circuit_state", provider=pid) == 2.0


class _DatedAnswer:
    """An answer that carries the time its provider says it was updated, as the warnings feeds' answers do."""

    def __init__(self, updated_utc: Any) -> None:
        self.updated_utc = updated_utc


async def test_provider_data_age_is_the_age_of_the_answer_itself_and_absent_when_it_has_no_time(sim_clock: SimClock) -> None:
    pid = "dummy_data_age_provider"
    collector = _DummyCollector(provider_id=pid)
    now = int(clock.wall())
    answer: Any = _DatedAnswer(now - 4 * 86400)  # read a second ago, but the list is 4 days old: the radar's case of 2026-12-14
    collector.handler = lambda client, kwargs: answer
    await collector.fetch_ex("k")

    health = collector.get_health()
    assert health.cache_age_s is not None and health.cache_age_s < 60  # our read is recent...
    assert health.data_updated_utc == now - 4 * 86400
    assert health.data_age_s is not None and 4 * 86400 <= health.data_age_s < 4 * 86400 + 60  # ...the provider's answer is not

    metrics._sync_collectors([collector])
    samples = _parse_samples(metrics.generate_latest(metrics.REGISTRY).decode("utf-8"))
    assert 4 * 86400 <= _sample_value(samples, "vigie_api_provider_data_age_seconds", provider=pid) < 4 * 86400 + 60

    # An answer with no time (or a time that is not a number) is unknown: no sample, no value, never "fresh"
    for undated in (None, "2026-12-14", True):
        answer = _DatedAnswer(undated)
        await collector.fetch_ex("k", force_refresh=True)
        assert collector.data_updated_utc() is None and collector.data_age_s() is None
        assert collector.get_health().data_age_s is None
        metrics._sync_collectors([collector])
        samples = _parse_samples(metrics.generate_latest(metrics.REGISTRY).decode("utf-8"))
        assert not [labels for labels, _ in samples.get("vigie_api_provider_data_age_seconds", []) if labels.get("provider") == pid]


async def test_provider_data_age_takes_the_newest_answer_and_is_never_negative(sim_clock: SimClock) -> None:
    collector = _DummyCollector(provider_id="dummy_data_age_newest")
    now = int(clock.wall())
    answers: dict[str, Any] = {"old": _DatedAnswer(now - 7200), "new": _DatedAnswer(now - 600), "future": _DatedAnswer(now + 3600)}
    collector.handler = lambda client, kwargs: answers[kwargs["which"]]
    await collector.fetch_ex("old", which="old")
    await collector.fetch_ex("new", which="new")
    assert collector.data_updated_utc() == now - 600
    assert collector.data_age_s() is not None and 600 <= collector.data_age_s() < 660  # type: ignore[operator]

    await collector.fetch_ex("future", which="future")  # a provider's clock ahead of ours: age 0, not a negative number
    assert collector.data_age_s() == 0


async def test_open_meteo_fallback_preinitialized_and_zero_to_one(world: World, sim_clock: SimClock) -> None:
    payload_initial = world.client.get("/internal/metrics").text
    samples_initial = _parse_samples(payload_initial)

    expected_om_providers = (
        "open_meteo_hd",
        "open_meteo_marine",
        "open_meteo_surf",
        "open_meteo_flood",
        "open_meteo_aqi",
        "open_meteo_eclipse_clouds",
    )
    for pid in expected_om_providers:
        for reason in SELF_HOSTED_FALLBACK_REASONS:
            assert _sample_value(
                samples_initial, "vigie_api_open_meteo_public_fallbacks_total", provider=pid, reason=reason
            ) == 0.0

    # Exercise get_open_meteo self-hosted timeout -> public fallback (0 -> 1)
    collector = _DummyCollector(provider_id="open_meteo_hd")

    def _transport(request: httpx.Request) -> httpx.Response:
        if request.url.host == "self-hosted.internal":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"current": {"temperature_2m": 15.0}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport)) as client:
        resp = await get_open_meteo(
            collector,
            client,
            "http://self-hosted.internal/v1/forecast",
            "https://api.open-meteo.com/v1/forecast",
            {"latitude": "48.85", "longitude": "2.35"},
        )
        assert resp.status_code == 200

    # Also test UseKeptAnswer path incrementing kept_answers
    kept_entry = CacheEntry(stored_at=sim_clock.monotonic(), value={"ok": True}, fresh_until=sim_clock.monotonic() + 10.0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(_transport)) as client:
        with pytest.raises(UseKeptAnswer):
            await get_open_meteo(
                collector,
                client,
                "http://self-hosted.internal/v1/forecast",
                "https://api.open-meteo.com/v1/forecast",
                {"latitude": "48.85", "longitude": "2.35"},
                kept=kept_entry,
            )

    metrics._sync_open_meteo_counters([collector])
    after_samples = _parse_samples(metrics.generate_latest(metrics.REGISTRY).decode("utf-8"))
    assert _sample_value(after_samples, "vigie_api_open_meteo_self_hosted_calls_total", provider="open_meteo_hd") >= 2.0
    assert _sample_value(after_samples, "vigie_api_open_meteo_self_hosted_late_total", provider="open_meteo_hd") >= 2.0
    assert _sample_value(after_samples, "vigie_api_open_meteo_kept_answers_total", provider="open_meteo_hd") >= 1.0
    assert _sample_value(
        after_samples, "vigie_api_open_meteo_public_fallbacks_total", provider="open_meteo_hd", reason="late"
    ) >= 1.0


async def test_scheduler_metrics_all_jobs_and_interval_visibility(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    # When scheduler is stopped, interval gauge must be omitted
    assert scheduler.running is False
    payload_stopped = world.client.get("/internal/metrics").text
    samples_stopped = _parse_samples(payload_stopped)
    assert samples_stopped.get("vigie_api_scheduler_job_interval_seconds", []) == []

    # Run all 7 jobs once (mocking heavy sub-services)
    monkeypatch.setattr(world.aggregator.vigilances, "refresh", AsyncMock(return_value=None))
    monkeypatch.setattr(world.aggregator.vigilances, "poll_changes", AsyncMock(return_value=[]))
    monkeypatch.setattr(world.aggregator.travel, "refresh", AsyncMock(return_value=None))
    monkeypatch.setattr("app.services.scheduler.surf_service.warm_overview", AsyncMock(return_value=False))
    monkeypatch.setattr("app.services.scheduler.activities_overview_service.warm_overview", AsyncMock(return_value=None))
    monkeypatch.setattr(scheduler, "_map_collectors", lambda: [])

    await scheduler.run_single_cycle()
    await scheduler.run_travel_cycle()
    await scheduler.run_warm_cycle()
    await scheduler.run_maps_prepare()
    await scheduler.run_maps_switch()

    # Towns job when configured and wanted
    monkeypatch.setattr(world.aggregator.towns_weather, "configured", True, raising=False)
    monkeypatch.setattr(world.aggregator.towns_weather, "wanted", lambda _now: True)
    monkeypatch.setattr(world.aggregator.towns_weather, "refresh", AsyncMock(return_value=True))
    monkeypatch.setattr(world.aggregator.towns_weather, "last_error", None)
    await scheduler.run_towns_cycle()

    # Simulate an error run on travel
    monkeypatch.setattr(world.aggregator.travel, "refresh", AsyncMock(side_effect=RuntimeError("boom")))
    await scheduler.run_travel_cycle()

    # Simulate scheduler running = True to verify intervals
    monkeypatch.setattr(scheduler, "running", True)
    payload_running = world.client.get("/internal/metrics").text
    samples_running = _parse_samples(payload_running)

    for job in ("main", "vigilance", "travel", "warm", "maps_prepare", "maps_switch", "towns"):
        assert _sample_value(samples_running, "vigie_api_scheduler_job_duration_seconds_count", job=job) >= 1.0
        assert _sample_value(samples_running, "vigie_api_scheduler_job_last_duration_seconds", job=job) >= 0.0
        assert _sample_value(samples_running, "vigie_api_scheduler_job_runs_total", job=job, status="ok") >= 1.0

    assert _sample_value(samples_running, "vigie_api_scheduler_job_runs_total", job="travel", status="error") >= 1.0
    assert _sample_value(samples_running, "vigie_api_scheduler_job_interval_seconds", job="main") == 90.0
    assert _sample_value(samples_running, "vigie_api_scheduler_job_interval_seconds", job="travel") == 600.0
    assert _sample_value(samples_running, "vigie_api_scheduler_job_interval_seconds", job="towns") == 1800.0  # two reads an hour

    # Ensure running=False clears interval gauges again
    monkeypatch.setattr(scheduler, "running", False)
    samples_cleared = _parse_samples(world.client.get("/internal/metrics").text)
    assert samples_cleared.get("vigie_api_scheduler_job_interval_seconds", []) == []


async def test_sqlite_metrics_and_archive_ttl_cache(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    metrics.reset_archive_cache()
    calls = 0
    orig_summary = world.aggregator.storage.vigilance_archive_summary

    def _counting_summary() -> tuple[int, Any, Any]:
        nonlocal calls
        calls += 1
        return orig_summary()

    monkeypatch.setattr(world.aggregator.storage, "vigilance_archive_summary", _counting_summary)

    blocking_calls = 0
    orig_run_blocking = clock.run_blocking

    async def _spy_run_blocking(fn: Any, *args: Any) -> Any:
        nonlocal blocking_calls
        if fn is not metrics._mallinfo2:  # the allocator, read in a thread too, where the C library is glibc
            blocking_calls += 1
        return await orig_run_blocking(fn, *args)

    monkeypatch.setattr(clock, "run_blocking", _spy_run_blocking)

    await metrics.sync_and_render_metrics(world.aggregator, ws_hub, scheduler)
    assert calls == 1
    assert blocking_calls == 1

    # Within 60s TTL: vigilance_archive_summary must NOT be re-queried
    sim_clock.advance(30.0)
    await metrics.sync_and_render_metrics(world.aggregator, ws_hub, scheduler)
    assert calls == 1
    assert blocking_calls == 2

    # After 60s TTL expires: vigilance_archive_summary refreshes
    sim_clock.advance(31.0)
    payload = (await metrics.sync_and_render_metrics(world.aggregator, ws_hub, scheduler)).decode("utf-8")
    assert calls == 2

    samples = _parse_samples(payload)
    assert _sample_value(samples, "vigie_api_sqlite_database_bytes", file="db") > 0.0
    assert _sample_value(samples, "vigie_api_sqlite_database_bytes", file="total") >= _sample_value(
        samples, "vigie_api_sqlite_database_bytes", file="db"
    )
    assert _sample_value(samples, "vigie_api_sqlite_monitored_zones") == float(len(world.aggregator.monitored_zones))
    assert _sample_value(samples, "vigie_api_sqlite_watched_points") == float(len(world.aggregator.watched_points))
    assert _sample_value(samples, "vigie_api_sqlite_vigilance_archive_rows") == 0.0


@pytest.fixture
def no_garbage_collected() -> Iterator[None]:
    """What the tests before left in cycles is freed now, and nothing of it during the test: 10 MB freed between two readings of
    the memory would be taken off what the test itself keeps."""
    gc.collect()
    gc.disable()
    yield
    gc.enable()


def test_the_memory_gauges_tell_live_blocks_and_the_allocator(world: World, no_garbage_collected: None) -> None:
    samples = _parse_samples(world.client.get("/internal/metrics").text)
    assert _sample_value(samples, "vigie_api_python_live_blocks") > 100_000
    if platform.libc_ver()[0] == "glibc":
        assert metrics._mallinfo2 is not None  # never the branch below by mistake where the figures exist
    if metrics._mallinfo2 is None:  # Windows, musl: no sample, never a zero that would read as "nothing kept"
        assert "vigie_api_malloc_bytes" not in samples
        return
    # A large block is mapped on its own, unless the heap has as much free from the tests before it: it is then taken there, and counted as
    # used. The two together tell it either way.
    kept = bytearray(64 * 1024 * 1024)
    after = _parse_samples(world.client.get("/internal/metrics").text)
    grown = sum(
        _sample_value(after, "vigie_api_malloc_bytes", state=state) - _sample_value(samples, "vigie_api_malloc_bytes", state=state)
        for state in ("mapped", "used")
    )
    assert grown >= 0.9 * len(kept)  # the page itself gives back a little between the two readings
    for state in ("used", "free"):
        assert _sample_value(samples, "vigie_api_malloc_bytes", state=state) > 0
