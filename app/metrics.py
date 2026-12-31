"""Zero-PII Prometheus observability metrics for the Vigie API (`GET /internal/metrics`).

Exposes HTTP, WebSocket, event-loop lag, provider quota/cache/circuit/fallback,
scheduler job, and SQLite metrics using ``prometheus_client`` without any personal
data (no IP addresses, no GPS coordinates, no emails, no raw paths or query strings).

Each series says what it is in its own help text (``GET /internal/metrics``). Three groups were added to answer how big the weather
caches have to be: why a cache read missed (``vigie_api_provider_cache_misses_total``, from ``BaseCollector``), how many distinct
cells visitors ask for in an hour (``vigie_api_visitor_distinct_cells_*``, from ``app/visitor_cells.py``) and the CPU and memory of
the process (``process_*``, Linux only). ``vigie_api_rain_nowcast_frames_total`` counts the steps of the six-hour rain map read from the
gateway or from the portal: a step from the gateway sends no request to the portal, so ``vigie_api_provider_calls_total`` has nothing for it.
``vigie_api_points_cells_total`` counts the cells asked of ``GET /v1/points`` by whether the towns summary (``GET /v1/towns/weather``)
holds them (ADR 0089).
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import json
import sys
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional
from weakref import WeakKeyDictionary

import httpx
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, ProcessCollector, generate_latest
from starlette.routing import Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import clock, visitor_cells
from app.collectors.budget import BudgetExhaustedError
from app.models.schemas import SELF_HOSTED_FALLBACK_REASONS, CircuitState
from app.stream_limits import REFUSAL_REASONS

METRICS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
ARCHIVE_CACHE_TTL_S = 60.0
EVENT_LOOP_LAG_INTERVAL_S = 0.5

REGISTRY = CollectorRegistry(auto_describe=True)
# The CPU and the memory of the process itself (``process_cpu_seconds_total``, ``process_resident_memory_bytes``, open files...). The
# default registry of ``prometheus_client`` has this collector, this one is the application's own and does not. It reads ``/proc``: on
# a system that has none (Windows, macOS) it is registered and says nothing.
ProcessCollector(registry=REGISTRY)

# ---------------------------------------------------------------------------
# HTTP & WebSocket metrics
# ---------------------------------------------------------------------------

HTTP_REQUESTS_TOTAL = Counter(
    "vigie_api_http_requests_total",
    "Total HTTP requests handled by the Vigie API.",
    labelnames=("method", "route", "status"),
    registry=REGISTRY,
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "vigie_api_http_request_duration_seconds",
    "HTTP request duration in seconds.",
    labelnames=("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
    registry=REGISTRY,
)

HTTP_REQUEST_CPU_SECONDS_TOTAL = Counter(
    "vigie_api_http_request_cpu_seconds_total",
    "Total process CPU seconds consumed during HTTP request execution.",
    labelnames=("route",),
    registry=REGISTRY,
)

HTTP_IN_FLIGHT_REQUESTS = Gauge(
    "vigie_api_http_in_flight_requests",
    "Number of HTTP requests currently executing.",
    labelnames=("route",),
    registry=REGISTRY,
)

PYTHON_LIVE_BLOCKS = Gauge(
    "vigie_api_python_live_blocks",
    "Memory blocks Python holds now (sys.getallocatedblocks): a number of blocks, not of bytes, so a large buffer counts for one. Read "
    "it with vigie_api_malloc_bytes: the resident memory is kept by an allocator when this number and the used and mapped bytes all "
    "stay level while it grows.",
    registry=REGISTRY,
)

MALLOC_BYTES = Gauge(
    "vigie_api_malloc_bytes",
    "Memory of the C library's allocator (mallinfo2), by state: used and free (kept, not given back to the system) in its heaps, and "
    "mapped (large blocks, each given back when freed). Python's small objects are in none of them. No sample without glibc 2.33.",
    labelnames=("state",),
    registry=REGISTRY,
)

WS_CONNECTIONS_ACTIVE = Gauge(
    "vigie_api_ws_connections_active",
    "Number of active WebSocket connections.",
    registry=REGISTRY,
)

WS_REFUSED_TOTAL = Counter(
    "vigie_api_ws_refused_total",
    "WebSocket connections refused or closed by the API, by reason: connections (no room for one more), messages (the client sent "
    "too many), size (a message too long).",
    labelnames=("reason",),
    registry=REGISTRY,
)
for _reason in REFUSAL_REASONS:
    WS_REFUSED_TOTAL.labels(reason=_reason)

WS_FOLLOWED_POINTS = Gauge(
    "vigie_api_ws_followed_points",
    "Number of distinct positions currently followed over WebSocket (count only).",
    registry=REGISTRY,
)

# ---------------------------------------------------------------------------
# Event loop lag metrics
# ---------------------------------------------------------------------------

EVENT_LOOP_LAG_SECONDS = Gauge(
    "vigie_api_asyncio_event_loop_lag_seconds",
    "Latest measured asyncio event loop scheduling lag in seconds.",
    registry=REGISTRY,
)

EVENT_LOOP_LAG_HISTOGRAM_SECONDS = Histogram(
    "vigie_api_asyncio_event_loop_lag_histogram_seconds",
    "Distribution of asyncio event loop scheduling lag ticks in seconds.",
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.5, 1.0),
    registry=REGISTRY,
)

# ---------------------------------------------------------------------------
# Provider metrics
# ---------------------------------------------------------------------------

PROVIDER_QUOTA_RATIO = Gauge(
    "vigie_api_provider_quota_ratio",
    "Current provider quota usage ratio (used / effective limit).",
    labelnames=("provider", "quota_group", "window_s"),
    registry=REGISTRY,
)

PROVIDER_QUOTA_USED = Gauge(
    "vigie_api_provider_quota_used",
    "Weighted provider usage in the sliding quota window.",
    labelnames=("provider", "quota_group", "window_s"),
    registry=REGISTRY,
)

PROVIDER_QUOTA_LIMIT = Gauge(
    "vigie_api_provider_quota_limit",
    "Effective provider quota limit (published limit * budget fraction).",
    labelnames=("provider", "quota_group", "window_s"),
    registry=REGISTRY,
)

PROVIDER_CALLS_TOTAL = Counter(
    "vigie_api_provider_calls_total",
    "Total upstream HTTP requests attempted by provider collectors against the provider's own API, the ones held to its quota. "
    "Requests to a self-hosted Open-Meteo instance are not in it: see vigie_api_open_meteo_self_hosted_calls_total.",
    labelnames=("provider",),
    registry=REGISTRY,
)

PROVIDER_BUDGET_REFUSALS_TOTAL = Counter(
    "vigie_api_provider_budget_refusals_total",
    "Total upstream requests refused by CallBudget.",
    labelnames=("provider",),
    registry=REGISTRY,
)

PROVIDER_CALLER_REFUSALS_TOTAL = Counter(
    "vigie_api_provider_caller_refusals_total",
    "Total reads of a provider not started because their caller had used its share of the call budget (VIGIE_CALLER_SHARE).",
    labelnames=("provider",),
    registry=REGISTRY,
)

PROVIDER_ERRORS_TOTAL = Counter(
    "vigie_api_provider_errors_total",
    "Total upstream provider errors by error type.",
    labelnames=("provider", "error_type"),
    registry=REGISTRY,
)

PROVIDER_REQUEST_DURATION_SECONDS = Histogram(
    "vigie_api_provider_request_duration_seconds",
    "Duration of upstream collector _collect executions in seconds.",
    labelnames=("provider",),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
    registry=REGISTRY,
)

PROVIDER_CIRCUIT_STATE = Gauge(
    "vigie_api_provider_circuit_state",
    "Circuit breaker state per provider (0=CLOSED, 1=HALF_OPEN, 2=OPEN).",
    labelnames=("provider",),
    registry=REGISTRY,
)

PROVIDER_DATA_AGE_SECONDS = Gauge(
    "vigie_api_provider_data_age_seconds",
    "Age of the update time carried by the provider's own cached answer (the newest one held), per provider. "
    "No sample when the answer carries no time: absent is unknown, never fresh.",
    labelnames=("provider",),
    registry=REGISTRY,
)

PROVIDER_CACHE_REQUESTS_TOTAL = Counter(
    "vigie_api_provider_cache_requests_total",
    "Total collector cache lookups by outcome (hit, miss, stale, or behind: just expired, served at once while it is read again).",
    labelnames=("provider", "outcome"),
    registry=REGISTRY,
)

# Why a read that was neither a hit nor served stale found nothing fresh (``BaseCollector._miss_reason``). Bounded: a label of a series.
CACHE_MISS_REASONS = ("cold", "ttl_expired", "evicted_before_ttl", "forced")

PROVIDER_CACHE_MISSES_TOTAL = Counter(
    "vigie_api_provider_cache_misses_total",
    "Total collector cache reads counted as a miss, by reason: cold (not held, and not dropped while fresh), ttl_expired (held, "
    "lifetime over), evicted_before_ttl (dropped by the cap of the cache while fresh, then asked again), forced (the caller asked "
    "for a refresh). The reasons of a provider add up to its misses in vigie_api_provider_cache_requests_total.",
    labelnames=("provider", "reason"),
    registry=REGISTRY,
)

# What a source that says whether its data is there (``reports_availability`` on its collector) answered: bounded, and about no place.
# One outcome per answer of zones kept in the cache (VigiEau ``/api/zones/v2``, for a point or a commune), not one per HTTP request:
# VigiEau asks a point once more with a commune when the first answer has no zone and no date, and only the answer kept is counted
# (two requests, one outcome). When that second request is refused (400, 409), fails (503, a late request) or is not JSON, the first
# answer is the one kept and counted, and no failure is counted against the provider. A commune asked directly and refused (400, 409),
# a first request that fails, and the list of departments give none.
AVAILABILITY_STATUSES = ("available", "confirmed_none", "unavailable")

PROVIDER_AVAILABILITY_OUTCOMES_TOTAL = Counter(
    "vigie_api_provider_availability_outcomes_total",
    "What a provider that says whether its data is there said, by status: available (it has the data and some applies), "
    "confirmed_none (it checked and nothing applies), unavailable (it cannot say). One outcome per answer of zones kept in the cache, "
    "not per HTTP request (a point asked again with a commune counts once, for the answer kept: the first when the second request is "
    "refused or fails, which counts no failure) nor per request of a visitor; a commune asked directly and refused, a first request "
    "that fails and the list of departments give none (see vigie_api_provider_errors_total). No place in any label. A provider that answers "
    "200 and unavailable for most of its reads looks healthy in vigie_api_provider_circuit_state while giving nothing.",
    labelnames=("provider", "status"),
    registry=REGISTRY,
)

PROVIDER_CACHE_EVICTIONS_TOTAL = Counter(
    "vigie_api_provider_cache_evictions_total",
    "Total LRU cache evictions per provider collector.",
    labelnames=("provider",),
    registry=REGISTRY,
)

PROVIDER_CACHE_ENTRIES = Gauge(
    "vigie_api_provider_cache_entries",
    "Current number of entries in each collector cache.",
    labelnames=("provider",),
    registry=REGISTRY,
)

VISITOR_DISTINCT_CELLS_CURRENT_HOUR = Gauge(
    "vigie_api_visitor_distinct_cells_current_hour",
    "Distinct 0.05-degree forecast cells that visitors asked GET /v1/point or GET /v1/points for since the start of this UTC hour "
    "(count only, the read-ahead of the main towns and the watched points are not counted; bounded at 32768, so that value means "
    "'at least').",
    registry=REGISTRY,
)

FINE_FORECAST_NODE_OUTCOMES = ("held", "let_in", "refused", "given_back")

FINE_FORECAST_NODES_TOTAL = Counter(
    "vigie_api_fine_forecast_nodes_total",
    "Reads of the forecast at a 0.01-degree node that is not a 0.05-degree one (GET /v1/point with forecast_grid=0.01, ADR 0098), by "
    "what the hourly ceiling of new nodes said: held (the fine cache holds the node, read at the node), let_in (a new node, read at "
    "the node and counted in the hour) or refused (the ceiling of the hour was reached: answered with the forecast of the 0.05-degree "
    "cell, forecast_grid_deg 0.05, without an error); given_back counts the nodes let in whose two parts the gateway did not give "
    "(a failure): they take no place in the hour. A count only, no place and no visitor is kept.",
    labelnames=("outcome",),
    registry=REGISTRY,
)
for _outcome in FINE_FORECAST_NODE_OUTCOMES:
    FINE_FORECAST_NODES_TOTAL.labels(outcome=_outcome)  # all start at 0, so that the first refusal is seen

POINTS_CELLS_REASONS = ("in_summary", "not_in_summary")

POINTS_CELLS_TOTAL = Counter(
    "vigie_api_points_cells_total",
    "Cells (0.05-degree forecast nodes, each counted once per request) asked of GET /v1/points, by whether the cell is one of the nodes "
    "of the towns of GET /v1/towns/weather (grid_lat, grid_lon of its rows): in_summary or not_in_summary. A count only, no place and no "
    "visitor is kept. not_in_summary is an upper bound of the cells a map's pills ask for because the summary does not hold them, NOT "
    "the fallback rate of the site: every other client of GET /v1/points (the Home Assistant card, the app, a script) is counted too.",
    labelnames=("reason",),
    registry=REGISTRY,
)
for _reason in POINTS_CELLS_REASONS:
    POINTS_CELLS_TOTAL.labels(reason=_reason)  # both start at 0, so that the first 0 -> 1 is seen

VISITOR_DISTINCT_CELLS_LAST_HOUR = Gauge(
    "vigie_api_visitor_distinct_cells_last_hour",
    "Distinct 0.05-degree forecast cells visitors asked for during the previous UTC hour (0 when nobody asked in it).",
    registry=REGISTRY,
)

# ---------------------------------------------------------------------------
# Open-Meteo self-hosted & public fallback metrics
# ---------------------------------------------------------------------------

OPEN_METEO_SELF_HOSTED_CALLS_TOTAL = Counter(
    "vigie_api_open_meteo_self_hosted_calls_total",
    "Total calls sent to self-hosted Open-Meteo instances.",
    labelnames=("provider",),
    registry=REGISTRY,
)

OPEN_METEO_SELF_HOSTED_LATE_TOTAL = Counter(
    "vigie_api_open_meteo_self_hosted_late_total",
    "Total read timeouts on self-hosted Open-Meteo instances.",
    labelnames=("provider",),
    registry=REGISTRY,
)

OPEN_METEO_SELF_HOSTED_UNREACHABLE_TOTAL = Counter(
    "vigie_api_open_meteo_self_hosted_unreachable_total",
    "Total connect/network errors on self-hosted Open-Meteo instances.",
    labelnames=("provider",),
    registry=REGISTRY,
)

OPEN_METEO_KEPT_ANSWERS_TOTAL = Counter(
    "vigie_api_open_meteo_kept_answers_total",
    "Total stale kept answers served instead of public Open-Meteo fallback.",
    labelnames=("provider",),
    registry=REGISTRY,
)

OPEN_METEO_PUBLIC_FALLBACKS_TOTAL = Counter(
    "vigie_api_open_meteo_public_fallbacks_total",
    "Total public Open-Meteo API fallback calls by reason.",
    labelnames=("provider", "reason"),
    registry=REGISTRY,
)

ICON_CERTAINTY_RUN_SECONDS = Gauge(
    "vigie_api_icon_certainty_run_timestamp_seconds",
    "Start (epoch seconds) of the run of the scenarios whose file the API holds for icon_certainty (ADR 0151). 0: none was read since the "
    "start, or the setting is off. Past 36 hours nothing is told from it.",
    registry=REGISTRY,
)

MEANS_TOLD_TOTAL = Counter(
    "vigie_api_means_told_total",
    "Times a forecast that is the mean of several models was told since the start, by step: full (every model), short (one missing or "
    "replaced), kept (an old read, that could not be read again) or served (the mean was given up for the single model).",
    labelnames=("forecast", "step"),
    registry=REGISTRY,
)

# ---------------------------------------------------------------------------
# Rain forecast map (AROME-PI) read through the gateway
# ---------------------------------------------------------------------------

# Where a step of the map is read: the gateway first (no request to the Météo-France portal, so nothing in
# vigie_api_provider_calls_total), the portal when the gateway cannot give it. Bounded: a label of a series, about no place.
RAIN_NOWCAST_FRAME_SOURCES = ("gateway", "portal")

RAIN_NOWCAST_FRAMES_TOTAL = Counter(
    "vigie_api_rain_nowcast_frames_total",
    "Steps of the six-hour rain forecast map (AROME-PI) made since the start, by where they were read: gateway (the vigie-meteo "
    "gateway: no request to the Météo-France portal, so none in vigie_api_provider_calls_total) or portal (its WCS: each step is a "
    "request counted there and held to its quota).",
    labelnames=("source",),
    registry=REGISTRY,
)

# ---------------------------------------------------------------------------
# Scheduler metrics
# ---------------------------------------------------------------------------

SCHEDULER_JOB_DURATION_SECONDS = Histogram(
    "vigie_api_scheduler_job_duration_seconds",
    "Duration of background scheduler job executions in seconds.",
    labelnames=("job",),
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0),
    registry=REGISTRY,
)

SCHEDULER_JOB_LAST_DURATION_SECONDS = Gauge(
    "vigie_api_scheduler_job_last_duration_seconds",
    "Last execution duration of each scheduler job in seconds.",
    labelnames=("job",),
    registry=REGISTRY,
)

SCHEDULER_JOB_INTERVAL_SECONDS = Gauge(
    "vigie_api_scheduler_job_interval_seconds",
    "Configured execution period of each active scheduler job in seconds.",
    labelnames=("job",),
    registry=REGISTRY,
)

SCHEDULER_JOB_RUNS_TOTAL = Counter(
    "vigie_api_scheduler_job_runs_total",
    "Total scheduler job runs by job name and outcome status.",
    labelnames=("job", "status"),
    registry=REGISTRY,
)

# ---------------------------------------------------------------------------
# SQLite metrics
# ---------------------------------------------------------------------------

SQLITE_DATABASE_BYTES = Gauge(
    "vigie_api_sqlite_database_bytes",
    "SQLite database file size in bytes (db, wal, total).",
    labelnames=("file",),
    registry=REGISTRY,
)

SQLITE_MONITORED_ZONES = Gauge(
    "vigie_api_sqlite_monitored_zones",
    "Number of monitored zones configured in SQLite.",
    registry=REGISTRY,
)

SQLITE_WATCHED_POINTS = Gauge(
    "vigie_api_sqlite_watched_points",
    "Number of watched points stored in SQLite.",
    registry=REGISTRY,
)

SQLITE_VIGILANCE_ARCHIVE_ROWS = Gauge(
    "vigie_api_sqlite_vigilance_archive_rows",
    "Number of rows in the SQLite vigilance archive (cached 60s).",
    registry=REGISTRY,
)

# ---------------------------------------------------------------------------
# Internal state
# ---------------------------------------------------------------------------

_CIRCUIT_STATE_VALUES: dict[CircuitState, int] = {
    CircuitState.CLOSED: 0,
    CircuitState.HALF_OPEN: 1,
    CircuitState.OPEN: 2,
}

_OPEN_METEO_SYNCED: WeakKeyDictionary[Any, dict[str, int]] = WeakKeyDictionary()
_RAIN_NOWCAST_SYNCED: WeakKeyDictionary[Any, dict[str, int]] = WeakKeyDictionary()
_ARCHIVE_CACHE: Optional[tuple[Any, float, int]] = None
_LAG_TASK: Optional[asyncio.Task[None]] = None


def _resolve_route_path(scope: Scope) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    if isinstance(path, str) and path:
        return path
    return "__unmatched__"


def _predict_route_path(scope: Scope) -> str:
    app_obj = scope.get("app")
    router = getattr(app_obj, "router", None)
    routes = getattr(router, "routes", None)
    if routes:
        for route in routes:
            try:
                match, _ = route.matches(scope)
            except Exception:
                continue
            if match == Match.FULL:
                path = getattr(route, "path", None)
                if isinstance(path, str) and path:
                    return path
    return "__unmatched__"


class MetricsMiddleware:
    """Pure ASGI middleware recording zero-PII HTTP throughput, latency, CPU, and in-flight gauges."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        in_flight_route = _predict_route_path(scope)
        HTTP_IN_FLIGHT_REQUESTS.labels(route=in_flight_route).inc()

        start_wall = time.perf_counter()
        start_cpu = time.process_time()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            HTTP_IN_FLIGHT_REQUESTS.labels(route=in_flight_route).dec()
            elapsed = max(0.0, time.perf_counter() - start_wall)
            cpu_elapsed = max(0.0, time.process_time() - start_cpu)
            route_label = _resolve_route_path(scope)
            HTTP_REQUESTS_TOTAL.labels(method=method, route=route_label, status=str(status_code)).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(method=method, route=route_label).observe(elapsed)
            HTTP_REQUEST_CPU_SECONDS_TOTAL.labels(route=route_label).inc(cpu_elapsed)


# ---------------------------------------------------------------------------
# Event loop lag background task
# ---------------------------------------------------------------------------


async def _event_loop_lag_loop(interval: float = EVENT_LOOP_LAG_INTERVAL_S) -> None:
    try:
        while True:
            expected = time.monotonic() + interval
            await asyncio.sleep(interval)
            lag = max(0.0, time.monotonic() - expected)
            EVENT_LOOP_LAG_SECONDS.set(lag)
            EVENT_LOOP_LAG_HISTOGRAM_SECONDS.observe(lag)
    except asyncio.CancelledError:
        return


def start_event_loop_lag_monitor(interval: float = EVENT_LOOP_LAG_INTERVAL_S) -> asyncio.Task[None]:
    """Start the periodic asyncio event loop lag sampler."""
    global _LAG_TASK
    if _LAG_TASK is not None and not _LAG_TASK.done():
        return _LAG_TASK
    _LAG_TASK = asyncio.create_task(_event_loop_lag_loop(interval))
    return _LAG_TASK


async def stop_event_loop_lag_monitor() -> None:
    """Stop the asyncio event loop lag sampler cleanly."""
    global _LAG_TASK
    task = _LAG_TASK
    _LAG_TASK = None
    if task is not None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


# ---------------------------------------------------------------------------
# Collector & scheduler instrumentation hooks
# ---------------------------------------------------------------------------


def classify_provider_error(exc: BaseException) -> str:
    """Map an upstream collector exception to a bounded Prometheus error_type label."""
    if isinstance(exc, BudgetExhaustedError):
        return "budget"
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, (httpx.ConnectError, httpx.NetworkError, httpx.TransportError)):
        return "connect"
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if 400 <= code < 500:
            return "http_4xx"
        if code >= 500:
            return "http_5xx"
        return "other"
    status = getattr(exc, "status", None)
    if isinstance(status, int):
        if 400 <= status < 500:
            return "http_4xx"
        if status >= 500:
            return "http_5xx"
    transport = getattr(exc, "transport", None)
    if isinstance(transport, BaseException):
        if isinstance(transport, httpx.TimeoutException):
            return "timeout"
        if isinstance(transport, (httpx.ConnectError, httpx.NetworkError, httpx.TransportError)):
            return "connect"
    if isinstance(
        exc,
        (
            ValueError,
            KeyError,
            TypeError,
            LookupError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            ET.ParseError,
        ),
    ):
        return "parse"
    return "other"


def record_stream_refusal(reason: str) -> None:
    """Count a connection of ``/v1/stream`` refused or closed by the API (``app/stream_limits.py``)."""
    WS_REFUSED_TOTAL.labels(reason=reason).inc()


def record_provider_call(provider_id: str) -> None:
    """Record one upstream HTTP request attempted through _spend."""
    PROVIDER_CALLS_TOTAL.labels(provider=provider_id).inc()


def record_provider_budget_refusal(provider_id: str) -> None:
    """Record one upstream request refused by CallBudget."""
    PROVIDER_BUDGET_REFUSALS_TOTAL.labels(provider=provider_id).inc()


def record_provider_caller_refusal(provider_id: str) -> None:
    """Record one read not started because its caller had used its share of the budget (no caller in the label)."""
    PROVIDER_CALLER_REFUSALS_TOTAL.labels(provider=provider_id).inc()


def record_provider_error(provider_id: str, error_type: str) -> None:
    """Record one upstream provider error with bounded error_type."""
    PROVIDER_ERRORS_TOTAL.labels(provider=provider_id, error_type=error_type).inc()


def record_provider_duration(provider_id: str, duration_s: float) -> None:
    """Record upstream _collect execution duration in seconds."""
    PROVIDER_REQUEST_DURATION_SECONDS.labels(provider=provider_id).observe(max(0.0, duration_s))


def record_provider_cache_outcome(provider_id: str, outcome: str) -> None:
    """Record collector cache lookup outcome ('hit', 'miss', 'stale' or 'behind')."""
    PROVIDER_CACHE_REQUESTS_TOTAL.labels(provider=provider_id, outcome=outcome).inc()


def record_provider_cache_miss(provider_id: str, reason: str) -> None:
    """Record why a cache read counted as a miss (one of ``CACHE_MISS_REASONS``)."""
    PROVIDER_CACHE_MISSES_TOTAL.labels(provider=provider_id, reason=reason).inc()


def record_provider_availability_outcome(provider_id: str, status: str) -> None:
    """Record what a provider said about its data in the answer one collection keeps (one of ``AVAILABILITY_STATUSES``)."""
    if status in AVAILABILITY_STATUSES:
        PROVIDER_AVAILABILITY_OUTCOMES_TOTAL.labels(provider=provider_id, status=status).inc()


def record_provider_cache_eviction(provider_id: str, count: int = 1) -> None:
    """Record LRU cache evictions."""
    if count > 0:
        PROVIDER_CACHE_EVICTIONS_TOTAL.labels(provider=provider_id).inc(count)


def record_fine_forecast_node(outcome: str) -> None:
    """Record one read of the forecast at a 0.01° node (``forecast_grid=0.01``): ``held``, ``let_in`` or ``refused``; or a node let in
    whose place in the hour is ``given_back`` (the gateway gave neither of its parts)."""
    FINE_FORECAST_NODES_TOTAL.labels(outcome=outcome).inc()


def record_points_cells(in_summary: int, not_in_summary: int) -> None:
    """Record the cells of one ``GET /v1/points`` request: how many are among the nodes of the towns of the summary and how many are not."""
    if in_summary > 0:
        POINTS_CELLS_TOTAL.labels(reason="in_summary").inc(in_summary)
    if not_in_summary > 0:
        POINTS_CELLS_TOTAL.labels(reason="not_in_summary").inc(not_in_summary)


def record_scheduler_job(job: str, duration_s: float, *, ok: bool) -> None:
    """Record execution duration and outcome status for a scheduler job."""
    duration = max(0.0, duration_s)
    SCHEDULER_JOB_DURATION_SECONDS.labels(job=job).observe(duration)
    SCHEDULER_JOB_LAST_DURATION_SECONDS.labels(job=job).set(duration)
    SCHEDULER_JOB_RUNS_TOTAL.labels(job=job, status="ok" if ok else "error").inc()


# ---------------------------------------------------------------------------
# Scrape-time synchronization
# ---------------------------------------------------------------------------


def is_open_meteo_collector(collector: Any) -> bool:
    """True for Open-Meteo collectors whose self-hosted/public fallback metrics are tracked."""
    return str(getattr(collector, "provider_id", "")).startswith("open_meteo_")


def preinitialize_open_meteo_metrics(collectors: list[Any]) -> None:
    """Pre-initialize Open-Meteo fallback counters to 0 across all reasons so 0->1 transitions are observable."""
    for collector in collectors:
        if not is_open_meteo_collector(collector):
            continue
        provider_id = collector.provider_id
        OPEN_METEO_SELF_HOSTED_CALLS_TOTAL.labels(provider=provider_id)
        OPEN_METEO_SELF_HOSTED_LATE_TOTAL.labels(provider=provider_id)
        OPEN_METEO_SELF_HOSTED_UNREACHABLE_TOTAL.labels(provider=provider_id)
        OPEN_METEO_KEPT_ANSWERS_TOTAL.labels(provider=provider_id)
        for reason in SELF_HOSTED_FALLBACK_REASONS:
            OPEN_METEO_PUBLIC_FALLBACKS_TOTAL.labels(provider=provider_id, reason=reason)


def _sync_counter_delta(
    cache: dict[str, int],
    key: str,
    current: int,
    counter_child: Any,
) -> None:
    previous = cache.get(key, 0)
    if current > previous:
        counter_child.inc(current - previous)
    cache[key] = current


def _sync_open_meteo_counters(collectors: list[Any]) -> None:
    preinitialize_open_meteo_metrics(collectors)
    for collector in collectors:
        if not (is_open_meteo_collector(collector) or getattr(collector, "self_hosted_asked", False)):
            continue
        provider_id = collector.provider_id
        synced = _OPEN_METEO_SYNCED.setdefault(collector, {})
        _sync_counter_delta(
            synced,
            "calls",
            int(getattr(collector, "self_hosted_calls", 0)),
            OPEN_METEO_SELF_HOSTED_CALLS_TOTAL.labels(provider=provider_id),
        )
        _sync_counter_delta(
            synced,
            "late",
            int(getattr(collector, "self_hosted_late", 0)),
            OPEN_METEO_SELF_HOSTED_LATE_TOTAL.labels(provider=provider_id),
        )
        _sync_counter_delta(
            synced,
            "unreachable",
            int(getattr(collector, "self_hosted_unreachable", 0)),
            OPEN_METEO_SELF_HOSTED_UNREACHABLE_TOTAL.labels(provider=provider_id),
        )
        _sync_counter_delta(
            synced,
            "kept",
            int(getattr(collector, "kept_answers", 0)),
            OPEN_METEO_KEPT_ANSWERS_TOTAL.labels(provider=provider_id),
        )
        reasons = getattr(collector, "public_fallback_reasons", None) or {}
        for reason, count in reasons.items():
            _sync_counter_delta(
                synced,
                f"reason:{reason}",
                int(count),
                OPEN_METEO_PUBLIC_FALLBACKS_TOTAL.labels(provider=provider_id, reason=reason),
            )


def _sync_rain_nowcast_frames(collectors: list[Any]) -> None:
    """Add to ``vigie_api_rain_nowcast_frames_total`` the steps the map collector made since the last scrape (it counts them in memory)."""
    for collector in collectors:
        counts = {source: getattr(collector, f"{source}_frames", None) for source in RAIN_NOWCAST_FRAME_SOURCES}
        if not all(isinstance(count, int) and not isinstance(count, bool) for count in counts.values()):
            continue  # not the collector of that map
        synced = _RAIN_NOWCAST_SYNCED.setdefault(collector, {})
        for source, count in counts.items():
            _sync_counter_delta(synced, source, int(count), RAIN_NOWCAST_FRAMES_TOTAL.labels(source=source))


def _sync_collectors(collectors: list[Any]) -> None:
    now = clock.monotonic()
    for collector in collectors:
        provider_id = collector.provider_id
        PROVIDER_CACHE_ENTRIES.labels(provider=provider_id).set(len(collector._cache))
        for reason in CACHE_MISS_REASONS:  # a series that does not exist yet reads as absent, not as zero
            PROVIDER_CACHE_MISSES_TOTAL.labels(provider=provider_id, reason=reason)
        if getattr(collector, "reports_availability", False):
            for status in AVAILABILITY_STATUSES:
                PROVIDER_AVAILABILITY_OUTCOMES_TOTAL.labels(provider=provider_id, status=status)
        PROVIDER_CIRCUIT_STATE.labels(provider=provider_id).set(
            _CIRCUIT_STATE_VALUES.get(collector.circuit_state, 0)
        )
        data_age = collector.data_age_s() if hasattr(collector, "data_age_s") else None
        if data_age is not None:
            PROVIDER_DATA_AGE_SECONDS.labels(provider=provider_id).set(data_age)
        else:
            # A sample left from an earlier answer would read as a date the provider no longer gives.
            try:
                PROVIDER_DATA_AGE_SECONDS.remove(provider_id)
            except KeyError:
                pass
        budget = getattr(collector, "budget", None)
        if budget is not None and budget.quota is not None:
            quota = budget.quota
            fraction = budget.fraction
            for limit, window in budget._windows:
                cap = limit.calls * fraction
                used = window.weight(now)
                ratio = (used / cap) if cap > 0 else 0.0
                labels = {
                    "provider": provider_id,
                    "quota_group": quota.group,
                    "window_s": str(limit.window_s),
                }
                PROVIDER_QUOTA_USED.labels(**labels).set(used)
                PROVIDER_QUOTA_LIMIT.labels(**labels).set(cap)
                PROVIDER_QUOTA_RATIO.labels(**labels).set(ratio)
    _sync_open_meteo_counters(collectors)
    _sync_rain_nowcast_frames(collectors)


def _sync_scheduler(scheduler: Any, aggregator: Any) -> None:
    from app.services import points_warm
    from app.services.scheduler import TRAVEL_INTERVAL_S
    from app.services.towns_weather import REFRESH_S as TOWNS_REFRESH_S

    if scheduler is None or not getattr(scheduler, "running", False):
        SCHEDULER_JOB_INTERVAL_SECONDS.clear()
        return

    interval = float(getattr(scheduler, "interval_seconds", 90))
    SCHEDULER_JOB_INTERVAL_SECONDS.labels(job="main").set(interval)
    SCHEDULER_JOB_INTERVAL_SECONDS.labels(job="vigilance").set(interval)
    SCHEDULER_JOB_INTERVAL_SECONDS.labels(job="travel").set(float(TRAVEL_INTERVAL_S))
    SCHEDULER_JOB_INTERVAL_SECONDS.labels(job="warm").set(interval)
    SCHEDULER_JOB_INTERVAL_SECONDS.labels(job="maps_prepare").set(3600.0)
    SCHEDULER_JOB_INTERVAL_SECONDS.labels(job="maps_switch").set(3600.0)

    # The read-ahead of the main towns (ADR 0087) runs only on an instance with an Open-Meteo of its own. Its interval is the pause
    # after a pass, not the period: a pass of 40 s comes back 880 s later. ``AlertLoopSlow`` divides the last duration of the
    # job by this number, so it fires on a pass of more than half of it (420 s).
    if points_warm.configured():
        SCHEDULER_JOB_INTERVAL_SECONDS.labels(job="points_warm").set(points_warm.POINTS_WARM_INTERVAL_S)
    else:
        with contextlib.suppress(KeyError):
            SCHEDULER_JOB_INTERVAL_SECONDS.remove("points_warm")

    # The towns are read at 7 and 47 past (ADR 0089): the interval is their mean period, 1,800 s, so ``AlertLoopSlow`` fires on a read of
    # more than 15 minutes, under the 20 minutes between the read of 47 past and the next one.
    towns = getattr(aggregator, "towns_weather", None)
    if towns is not None and getattr(towns, "configured", False):
        SCHEDULER_JOB_INTERVAL_SECONDS.labels(job="towns").set(TOWNS_REFRESH_S)
    else:
        with contextlib.suppress(KeyError):
            SCHEDULER_JOB_INTERVAL_SECONDS.remove("towns")


def _file_size(path: Path) -> int:
    try:
        return int(path.stat().st_size)
    except OSError:
        return 0


def _read_sqlite_snapshot(aggregator: Any, cached_archive_rows: Optional[int]) -> tuple[int, int, int, int, int, int]:
    storage = aggregator.storage
    db_path = Path(storage.db_path)
    db_bytes = _file_size(db_path)
    wal_bytes = _file_size(Path(f"{db_path}-wal"))
    total_bytes = db_bytes + wal_bytes
    zones_count = len(aggregator.monitored_zones)
    watched_count = len(aggregator.watched_points)
    if cached_archive_rows is not None:
        archive_rows = cached_archive_rows
    else:
        archive_rows = int(storage.vigilance_archive_summary()[0])
    return db_bytes, wal_bytes, total_bytes, zones_count, watched_count, archive_rows


async def _sync_sqlite(aggregator: Any) -> None:
    global _ARCHIVE_CACHE
    now = clock.monotonic()
    storage = aggregator.storage
    cached = _ARCHIVE_CACHE
    cached_rows: Optional[int] = None
    if cached is not None and cached[0] is storage and 0.0 <= (now - cached[1]) < ARCHIVE_CACHE_TTL_S:
        cached_rows = cached[2]

    db_bytes, wal_bytes, total_bytes, zones_count, watched_count, archive_rows = await clock.run_blocking(
        _read_sqlite_snapshot, aggregator, cached_rows
    )
    if cached_rows is None:
        _ARCHIVE_CACHE = (storage, now, archive_rows)

    SQLITE_DATABASE_BYTES.labels(file="db").set(db_bytes)
    SQLITE_DATABASE_BYTES.labels(file="wal").set(wal_bytes)
    SQLITE_DATABASE_BYTES.labels(file="total").set(total_bytes)
    SQLITE_MONITORED_ZONES.set(zones_count)
    SQLITE_WATCHED_POINTS.set(watched_count)
    SQLITE_VIGILANCE_ARCHIVE_ROWS.set(archive_rows)


def _sync_visitor_cells() -> None:
    current, last = visitor_cells.counts()
    VISITOR_DISTINCT_CELLS_CURRENT_HOUR.set(current)
    VISITOR_DISTINCT_CELLS_LAST_HOUR.set(last)


class _Mallinfo2(ctypes.Structure):
    """``struct mallinfo2`` of glibc: ten ``size_t`` (man 3 mallinfo)."""

    _fields_ = [
        (name, ctypes.c_size_t)
        for name in ("arena", "ordblks", "smblks", "hblks", "hblkhd", "usmblks", "fsmblks", "uordblks", "fordblks", "keepcost")
    ]


def _load_mallinfo2() -> Optional[Callable[[], Any]]:
    """glibc's ``mallinfo2``; ``None`` where the C library has none (Windows, musl, glibc before 2.33)."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        function = ctypes.CDLL(None).mallinfo2
    except (AttributeError, OSError):
        return None
    function.argtypes = []
    function.restype = _Mallinfo2
    return function  # type: ignore[no-any-return]


_mallinfo2 = _load_mallinfo2()


async def _sync_memory() -> None:
    """In a thread for ``mallinfo2``: it walks every free chunk of the heaps, however many, and the event loop does not wait for it."""
    PYTHON_LIVE_BLOCKS.set(sys.getallocatedblocks())
    if _mallinfo2 is None:
        return
    info = await clock.run_blocking(_mallinfo2)
    MALLOC_BYTES.labels(state="used").set(info.uordblks)
    MALLOC_BYTES.labels(state="free").set(info.fordblks)
    MALLOC_BYTES.labels(state="mapped").set(info.hblkhd)


def _sync_ws(ws_hub: Any) -> None:
    if ws_hub is None:
        return
    WS_CONNECTIONS_ACTIVE.set(len(ws_hub.active_connections))
    WS_FOLLOWED_POINTS.set(len(ws_hub.followed_points()))


def reset_archive_cache() -> None:
    """Clear the cached vigilance archive row count (for tests)."""
    global _ARCHIVE_CACHE
    _ARCHIVE_CACHE = None


async def sync_and_render_metrics(aggregator: Any, ws_hub: Any, scheduler: Any) -> bytes:
    """Synchronize scrape-time gauges/counters and render the Prometheus exposition payload."""
    _sync_ws(ws_hub)
    await _sync_memory()
    _sync_visitor_cells()
    _sync_collectors(aggregator.get_all_collectors())
    _sync_scheduler(scheduler, aggregator)
    await _sync_sqlite(aggregator)
    return generate_latest(REGISTRY)
