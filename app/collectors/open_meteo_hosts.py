"""Open-Meteo asked to a self-hosted instance first, the public API as a fallback (ADR 0039 and its amendment of 2026-11-30).

When an Open-Meteo URL (``VIGIE_OPEN_METEO_FORECAST_URL``, ``VIGIE_OPEN_METEO_MARINE_URL``,
``VIGIE_OPEN_METEO_AIR_QUALITY_URL``) points to a self-hosted instance, a collector sends its request there first. That
request is not counted in the quota of the public API: the instance is ours, the data and the code are the same
(the public Open-Meteo bucket, CC BY 4.0; the Open-Meteo server, AGPLv3).

When the instance does not answer in time, cannot be reached, or is left aside, the answer the collector already holds for
the same request is served instead (stale, ``UseKeptAnswer``), as long as it expired less than ``KEPT_ANSWER_GRACE_S`` ago.
This also applies when ``VIGIE_OPEN_METEO_PUBLIC_FALLBACK=0`` so a slow model refresh serves the kept answer instead of
failing the request. The public API is asked only when fallback is enabled and no such answer is held. The instance is slow,
not down, in the minutes after it rewrites a large model (ECMWF IFS, about 45 GB a run, measured on 2026-11-30): the public
API used to take every request of those minutes.

Pause state and in-flight concurrency are shared **by host origin** (``scheme://netloc``) across all Open-Meteo collectors
(forecast, marine, surf, air quality) so a slow refresh on one host does not trigger independent timeout bursts per collector.

The same request goes to the public API, counted in its quota as before, when fallback is enabled and the instance:

- does not answer in time or cannot be reached, and no answer recent enough is held. An instance that cannot be reached
  (no connection) is then left aside for ``SELF_HOSTED_PAUSE_S`` seconds, so that a stopped instance does not add its wait to
  every request; one that lets ``SELF_HOSTED_LATE_BEFORE_PAUSE`` requests in a row time out too (a single slow read does not);
- answers an error (4xx or 5xx), or something that is not JSON;
- answers without a single value (every series null): the model the instance syncs does not cover the place, or its
  data is not there yet.

``VIGIE_OPEN_METEO_PUBLIC_FALLBACK=0`` turns the public fallback off: kept answers are still served within grace when the
instance is slow or unreachable, and otherwise the answer or error of the instance is used as it is.

The counters of each collector (``BaseCollector.self_hosted_use``, in ``GET /v1/health``) say how often each case happens,
including requested variables returned entirely null in accepted self-hosted answers (``missing_vars``).
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
import os
from collections.abc import AsyncIterator, Iterator, Mapping
from typing import TYPE_CHECKING, Any, Optional
from urllib.parse import urlsplit
from weakref import WeakKeyDictionary

import httpx

from app import clock
from app.collectors.base import CacheEntry, UseKeptAnswer

if TYPE_CHECKING:
    from app.collectors.base import BaseCollector

log = logging.getLogger(__name__)

PUBLIC_FALLBACK_ENV = "VIGIE_OPEN_METEO_PUBLIC_FALLBACK"
LOCAL_CONCURRENCY_ENV = "VIGIE_OPEN_METEO_LOCAL_CONCURRENCY"
# Max concurrent in-flight requests to a single self-hosted Open-Meteo host across all collectors (0 = uncapped).
DEFAULT_LOCAL_CONCURRENCY = 6
# A self-hosted read takes well under a second (a few hundred milliseconds when the data is not in memory yet,
# measured on 2026-11-22); past this delay the public API answers sooner.
SELF_HOSTED_TIMEOUT_S = 5.0
# A new connection to the instance opens in milliseconds; one left without an answer is given up after 2 s (and tried once more
# by the transport of the collector, ``OPEN_METEO_CONNECTION``) rather than taking the whole 5 s.
SELF_HOSTED_CONNECT_TIMEOUT_S = 2.0
SELF_HOSTED_TIMEOUTS = httpx.Timeout(SELF_HOSTED_TIMEOUT_S, connect=SELF_HOSTED_CONNECT_TIMEOUT_S)
# After a failed connection the instance is left aside this long before it is tried again: long enough that a stopped instance
# does not add its wait to every request, short enough that the public quota is not spent for a whole minute after a restart.
SELF_HOSTED_PAUSE_S = 15.0
# A read that times out is a slow instance, not a stopped one: it is left aside only once this many requests in a row timed out
# (then again at each timeout, until it answers). On 2026-11-30 six reads timed out within 3 s after a run of ECMWF IFS was
# rewritten, and the 15 s pause that followed each sent every request to the public API.
SELF_HOSTED_LATE_BEFORE_PAUSE = 3
# How long after the end of its lifetime a held answer may still stand in for an instance that is late. Chosen, not measured:
# long enough for the slow minutes after a sync of a large model, short enough that the current conditions served are at most
# 45 minutes old (their lifetime is 15). ``public_fallback_reasons["late"]`` in the health says when it falls short.
KEPT_ANSWER_GRACE_S = 1800.0
# The blocks of an Open-Meteo answer that hold series (``time`` aside).
DATA_BLOCKS = ("current", "minutely_15", "hourly", "daily")

# Set while a read is made ahead of any visitor (``without_public_fallback``): such a read may use the self-hosted instance and the
# answer already held, never the public API, whose daily quota is kept for the points visitors ask.
_NO_PUBLIC_FALLBACK: contextvars.ContextVar[bool] = contextvars.ContextVar("open_meteo_no_public_fallback", default=False)

# Shared per-host state across all Open-Meteo collectors in the process.
_HOST_PAUSED_UNTIL: dict[str, float] = {}
_HOST_LATE_IN_A_ROW: dict[str, int] = {}
_HOST_SEMAPHORES: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, tuple[int, asyncio.Semaphore]]] = WeakKeyDictionary()


def reset_host_state() -> None:
    """Clear shared per-host pause and concurrency state (used between tests)."""
    _HOST_PAUSED_UNTIL.clear()
    _HOST_LATE_IN_A_ROW.clear()
    _HOST_SEMAPHORES.clear()


def host_key(url: str) -> str:
    """Origin key (``scheme://netloc``) shared by every endpoint served by the same self-hosted Open-Meteo instance."""
    parts = urlsplit(url)
    if parts.scheme and parts.netloc:
        return f"{parts.scheme}://{parts.netloc}".lower()
    return url.rstrip("/")


@contextlib.contextmanager
def without_public_fallback() -> Iterator[None]:
    """For the reads made inside (and in the tasks they start): the public API is not asked when the instance is late, unreachable or
    answers without data. A kept answer is still served; without one the read fails, and the caller goes on."""
    token = _NO_PUBLIC_FALLBACK.set(True)
    try:
        yield
    finally:
        _NO_PUBLIC_FALLBACK.reset(token)


def public_fallback_withheld() -> bool:
    """Whether the read in progress is made inside ``without_public_fallback`` (ahead of any visitor): the public API is not asked."""
    return _NO_PUBLIC_FALLBACK.get()


def public_fallback_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """``False`` only when ``VIGIE_OPEN_METEO_PUBLIC_FALLBACK`` says so (``0``, ``false``, ``no``, ``off``)."""
    raw = ((env if env is not None else os.environ).get(PUBLIC_FALLBACK_ENV) or "").strip().lower()
    return raw not in ("0", "false", "no", "off")


def local_concurrency_limit(env: Optional[Mapping[str, str]] = None) -> int:
    """Max concurrent requests per self-hosted Open-Meteo host (``VIGIE_OPEN_METEO_LOCAL_CONCURRENCY``, ``0`` = uncapped)."""
    raw = ((env if env is not None else os.environ).get(LOCAL_CONCURRENCY_ENV) or "").strip()
    if not raw:
        return DEFAULT_LOCAL_CONCURRENCY
    try:
        parsed = int(raw)
    except ValueError:
        return DEFAULT_LOCAL_CONCURRENCY
    return max(0, parsed)


@contextlib.asynccontextmanager
async def _host_concurrency_guard(host: str) -> AsyncIterator[None]:
    limit = local_concurrency_limit()
    if limit <= 0:
        yield
        return
    loop = asyncio.get_running_loop()
    per_loop = _HOST_SEMAPHORES.get(loop)
    if per_loop is None:
        per_loop = {}
        _HOST_SEMAPHORES[loop] = per_loop
    entry = per_loop.get(host)
    if entry is None or entry[0] != limit:
        sem = asyncio.Semaphore(limit)
        per_loop[host] = (limit, sem)
    else:
        sem = entry[1]
    async with sem:
        yield


def _value_present(value: Any) -> bool:
    if isinstance(value, list):
        return any(v is not None for v in value)
    return value is not None


def has_values(payload: Any) -> bool:
    """``True`` when an Open-Meteo answer (one place, or a list for several) holds at least one non-null value."""
    if isinstance(payload, list):
        return any(has_values(item) for item in payload)
    if not isinstance(payload, dict):
        return False
    for block_name in DATA_BLOCKS:
        block = payload.get(block_name)
        if not isinstance(block, dict):
            continue
        for key, value in block.items():
            if key == "time":
                continue
            if _value_present(value):
                return True
    return False


def missing_requested_variables(payload: Any, params: Mapping[str, str]) -> dict[str, int]:
    """Count per requested variable how many places in ``payload`` returned no non-null value.

    Keys are formatted as ``"<block>.<variable>"`` (e.g. ``"current.wind_speed_10m"``). Only blocks requested in
    ``params`` (``current``, ``minutely_15``, ``hourly``, ``daily``) are checked, so partial coverage on a single
    variable (such as missing wind while temperature is present) is surfaced without altering ``has_values()``.
    """
    if isinstance(payload, dict):
        items = [payload]
    elif isinstance(payload, list):
        items = [item for item in payload if isinstance(item, dict)]
    else:
        return {}
    if not items:
        return {}

    missing: dict[str, int] = {}
    for block_name in DATA_BLOCKS:
        raw_vars = params.get(block_name)
        if not raw_vars:
            continue
        variables = [var.strip() for var in raw_vars.split(",") if var.strip()]
        if not variables:
            continue
        for var in variables:
            absent = 0
            for item in items:
                block = item.get(block_name)
                if not isinstance(block, dict) or not _value_present(block.get(var)):
                    absent += 1
            if absent:
                missing[f"{block_name}.{var}"] = absent
    return missing


def _inspect_response(response: httpx.Response) -> tuple[Optional[str], Any]:
    """Return ``(unusable_reason, parsed_json)`` for a self-hosted response."""
    if response.status_code >= 400:
        return "error", None
    try:
        payload = response.json()
    except ValueError:
        return "error", None
    return (None if has_values(payload) else "no_data"), payload


def _record_missing_vars(collector: "BaseCollector[Any]", payload: Any, params: Mapping[str, str]) -> None:
    missing = missing_requested_variables(payload, params)
    if not missing:
        return
    for key, count in missing.items():
        collector.self_hosted_missing_vars[key] = collector.self_hosted_missing_vars.get(key, 0) + count
    log.debug(
        "%s: self-hosted Open-Meteo returned null for requested variables: %s",
        collector.provider_id,
        ", ".join(sorted(missing)),
    )


def _is_late(exc: httpx.HTTPError) -> bool:
    """A read that timed out once the connection was open (the instance is there, but slow); a failed connection is not late."""
    return isinstance(exc, httpx.TimeoutException) and not isinstance(exc, httpx.ConnectTimeout)


def kept_answer_usable(kept: Optional[CacheEntry[Any]], now: float) -> bool:
    """Whether a held answer may stand in for a late instance: it expired less than ``KEPT_ANSWER_GRACE_S`` ago, or not yet."""
    return kept is not None and now <= kept.fresh_until + KEPT_ANSWER_GRACE_S


async def get_for_a_shadow(
    collector: "BaseCollector[Any]",
    client: httpx.AsyncClient,
    url: str,
    params: Mapping[str, str],
    timeouts: httpx.Timeout = SELF_HOSTED_TIMEOUTS,
) -> httpx.Response:
    """GET our own instance for what is worked out in shadow and served to nobody (ADR 0116), or for a value the answer can do without (the
    European chance of rain, ADR 0119).

    The reads of the visitors come first: nothing is sent while they leave the instance aside, and a late or failed answer here does not leave
    it aside for them. It takes one of the places of the visitors on the instance, though: a caller that sends many holds back the number it
    sends at once, and gives short ``timeouts``. The public API is never asked, and the variables an answer lacks are the caller's to see."""
    host = host_key(url)
    if clock.monotonic() < max(collector.self_hosted_paused_until.get(url, 0.0), _HOST_PAUSED_UNTIL.get(host, 0.0)):
        raise ConnectionError("the self-hosted Open-Meteo is left aside")
    collector.self_hosted_asked = True
    collector.self_hosted_calls += 1
    async with _host_concurrency_guard(host):
        response = await client.get(url, params=params, timeout=timeouts, follow_redirects=False)
    response.raise_for_status()
    return response


async def get_open_meteo(
    collector: "BaseCollector[Any]",
    client: httpx.AsyncClient,
    url: str,
    public_url: str,
    params: Mapping[str, str],
    kept: Optional[CacheEntry[Any]] = None,
    own_params: Optional[Mapping[str, str]] = None,
) -> httpx.Response:
    """GET an Open-Meteo endpoint: ``url`` first when it is a self-hosted instance, ``public_url`` as a fallback.

    ``own_params``: what is asked of the self-hosted instance in the place of ``params``, the public API never being asked for more than these.
    An instance that refuses them (400: a version that does not know a variable) is asked for ``params``.

    ``kept`` is the answer the collector already holds for this request (the ``previous`` entry of ``_collect``): when the
    instance is late, unreachable or left aside and ``kept`` is recent enough, ``UseKeptAnswer`` is raised instead of asking
    the public API (or failing when public fallback is disabled), and the collector serves it.

    When ``url`` is the public endpoint this is ``collector._get`` (counted in the quota, as before).
    """
    if url.rstrip("/") == public_url.rstrip("/"):
        return await collector._get(client, public_url, params=params)

    collector.self_hosted_asked = True
    fallback = public_fallback_enabled() and not _NO_PUBLIC_FALLBACK.get()
    host = host_key(url)
    now = clock.monotonic()
    paused_until = max(collector.self_hosted_paused_until.get(url, 0.0), _HOST_PAUSED_UNTIL.get(host, 0.0))
    reason: Optional[str] = None
    last_exc: Optional[httpx.HTTPError] = None

    if now < paused_until and (fallback or kept_answer_usable(kept, now)):
        reason = "set_aside"
    else:
        collector.self_hosted_calls += 1
        try:
            async with _host_concurrency_guard(host):
                try:
                    response = await client.get(url, params=own_params or params, timeout=SELF_HOSTED_TIMEOUTS)
                except httpx.RemoteProtocolError:
                    # A kept connection the instance closed just as the request left: asked once more, on a new connection.
                    response = await client.get(url, params=own_params or params, timeout=SELF_HOSTED_TIMEOUTS)
                if own_params and response.status_code == 400:
                    response = await client.get(url, params=params, timeout=SELF_HOSTED_TIMEOUTS)
        except httpx.HTTPError as exc:
            last_exc = exc
            now = clock.monotonic()
            if _is_late(exc):
                collector.self_hosted_late += 1
                in_a_row = max(collector.self_hosted_late_in_a_row.get(url, 0), _HOST_LATE_IN_A_ROW.get(host, 0)) + 1
                collector.self_hosted_late_in_a_row[url] = in_a_row
                _HOST_LATE_IN_A_ROW[host] = in_a_row
                reason = "late"
                set_aside = in_a_row >= SELF_HOSTED_LATE_BEFORE_PAUSE
            else:
                collector.self_hosted_unreachable += 1
                reason = "unreachable"
                set_aside = True
            if set_aside:
                until = now + SELF_HOSTED_PAUSE_S
                collector.self_hosted_paused_until[url] = until
                _HOST_PAUSED_UNTIL[host] = until
            log.warning(
                "%s: self-hosted Open-Meteo %s (%s)",
                collector.provider_id,
                "did not answer in time" if reason == "late" else "unreachable",
                type(exc).__name__,
            )
        else:
            collector.self_hosted_late_in_a_row.pop(url, None)
            collector.self_hosted_paused_until.pop(url, None)
            _HOST_LATE_IN_A_ROW.pop(host, None)
            _HOST_PAUSED_UNTIL.pop(host, None)
            unusable, payload = _inspect_response(response)
            if not fallback or unusable is None:
                if payload is not None:
                    _record_missing_vars(collector, payload, params)
                return response
            reason = unusable
            log.info(
                "%s: self-hosted Open-Meteo answered %s without data, public API used",
                collector.provider_id,
                response.status_code,
            )

    if reason in ("late", "unreachable", "set_aside") and kept is not None and kept_answer_usable(kept, clock.monotonic()):
        collector.kept_answers += 1
        raise UseKeptAnswer(kept)
    if not fallback:
        assert last_exc is not None
        raise last_exc
    assert reason is not None
    collector.public_fallbacks += 1
    collector.public_fallback_reasons[reason] = collector.public_fallback_reasons.get(reason, 0) + 1
    return await collector._get(client, public_url, params=params)
