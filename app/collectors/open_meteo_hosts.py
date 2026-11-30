"""Open-Meteo asked to a self-hosted instance first, the public API as a fallback (ADR 0039 and its amendment of 2026-11-30).

When an Open-Meteo URL (``VIGIE_OPEN_METEO_FORECAST_URL``, ``VIGIE_OPEN_METEO_MARINE_URL``,
``VIGIE_OPEN_METEO_AIR_QUALITY_URL``) points to a self-hosted instance, a collector sends its request there first. That
request is not counted in the quota of the public API: the instance is ours, the data and the code are the same
(the public Open-Meteo bucket, CC BY 4.0; the Open-Meteo server, AGPLv3).

When the instance does not answer in time, cannot be reached, or is left aside, the answer the collector already holds for
the same request is served instead (stale, ``UseKeptAnswer``), as long as it expired less than ``KEPT_ANSWER_GRACE_S`` ago.
The public API is asked only when no such answer is held. The instance is slow, not down, in the minutes after it rewrites a
large model (ECMWF IFS, about 45 GB a run, measured on 2026-11-30): the public API used to take every request of those
minutes.

The same request goes to the public API, counted in its quota as before, when the instance:

- does not answer in time or cannot be reached, and no answer recent enough is held. An instance that cannot be reached
  (no connection) is then left aside for ``SELF_HOSTED_PAUSE_S`` seconds, so that a stopped instance does not add its wait to
  every request; one that lets ``SELF_HOSTED_LATE_BEFORE_PAUSE`` requests in a row time out too (a single slow read does not);
- answers an error (4xx or 5xx), or something that is not JSON;
- answers without a single value (every series null): the model the instance syncs does not cover the place, or its
  data is not there yet.

``VIGIE_OPEN_METEO_PUBLIC_FALLBACK=0`` turns the fallback off: the answer of the instance is used as it is.

The counters of each collector (``BaseCollector.self_hosted_use``, in ``GET /v1/health``) say how often each case happens.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Optional

import httpx

from app import clock
from app.collectors.base import CacheEntry, UseKeptAnswer

if TYPE_CHECKING:
    from app.collectors.base import BaseCollector

log = logging.getLogger(__name__)

PUBLIC_FALLBACK_ENV = "VIGIE_OPEN_METEO_PUBLIC_FALLBACK"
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


def public_fallback_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """``False`` only when ``VIGIE_OPEN_METEO_PUBLIC_FALLBACK`` says so (``0``, ``false``, ``no``, ``off``)."""
    raw = ((env if env is not None else os.environ).get(PUBLIC_FALLBACK_ENV) or "").strip().lower()
    return raw not in ("0", "false", "no", "off")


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
            if isinstance(value, list):
                if any(v is not None for v in value):
                    return True
            elif value is not None:
                return True
    return False


def _unusable_reason(response: httpx.Response) -> Optional[str]:
    """Why an answer of the instance cannot be used (``error`` or ``no_data``), or ``None`` when it can."""
    if response.status_code >= 400:
        return "error"
    try:
        payload = response.json()
    except ValueError:
        return "error"
    return None if has_values(payload) else "no_data"


def _is_late(exc: httpx.HTTPError) -> bool:
    """A read that timed out once the connection was open (the instance is there, but slow); a failed connection is not late."""
    return isinstance(exc, httpx.TimeoutException) and not isinstance(exc, httpx.ConnectTimeout)


def kept_answer_usable(kept: Optional[CacheEntry[Any]], now: float) -> bool:
    """Whether a held answer may stand in for a late instance: it expired less than ``KEPT_ANSWER_GRACE_S`` ago, or not yet."""
    return kept is not None and now <= kept.fresh_until + KEPT_ANSWER_GRACE_S


async def get_open_meteo(
    collector: "BaseCollector[Any]",
    client: httpx.AsyncClient,
    url: str,
    public_url: str,
    params: Mapping[str, str],
    kept: Optional[CacheEntry[Any]] = None,
) -> httpx.Response:
    """GET an Open-Meteo endpoint: ``url`` first when it is a self-hosted instance, ``public_url`` as a fallback.

    ``kept`` is the answer the collector already holds for this request (the ``previous`` entry of ``_collect``): when the
    instance is late, unreachable or left aside and ``kept`` is recent enough, ``UseKeptAnswer`` is raised instead of asking
    the public API, and the collector serves it.

    When ``url`` is the public endpoint this is ``collector._get`` (counted in the quota, as before).
    """
    if url.rstrip("/") == public_url.rstrip("/"):
        return await collector._get(client, public_url, params=params)

    collector.self_hosted_asked = True
    fallback = public_fallback_enabled()
    paused_until = collector.self_hosted_paused_until.get(url, 0.0)
    if fallback and clock.monotonic() < paused_until:
        reason = "set_aside"
    else:
        collector.self_hosted_calls += 1
        try:
            try:
                response = await client.get(url, params=params, timeout=SELF_HOSTED_TIMEOUTS)
            except httpx.RemoteProtocolError:
                # A kept connection the instance closed just as the request left: asked once more, on a new connection.
                response = await client.get(url, params=params, timeout=SELF_HOSTED_TIMEOUTS)
        except httpx.HTTPError as exc:
            if _is_late(exc):
                collector.self_hosted_late += 1
                in_a_row = collector.self_hosted_late_in_a_row.get(url, 0) + 1
                collector.self_hosted_late_in_a_row[url] = in_a_row
                reason = "late"
                set_aside = in_a_row >= SELF_HOSTED_LATE_BEFORE_PAUSE
            else:
                collector.self_hosted_unreachable += 1
                reason = "unreachable"
                set_aside = True
            if not fallback:
                raise
            if set_aside:
                collector.self_hosted_paused_until[url] = clock.monotonic() + SELF_HOSTED_PAUSE_S
            log.warning("%s: self-hosted Open-Meteo %s (%s)", collector.provider_id,
                        "did not answer in time" if reason == "late" else "unreachable", type(exc).__name__)
        else:
            collector.self_hosted_late_in_a_row.pop(url, None)
            unusable = _unusable_reason(response) if fallback else None
            if unusable is None:
                return response
            reason = unusable
            log.info("%s: self-hosted Open-Meteo answered %s without data, public API used",
                     collector.provider_id, response.status_code)
    if reason in ("late", "unreachable", "set_aside") and kept is not None and kept_answer_usable(kept, clock.monotonic()):
        collector.kept_answers += 1
        raise UseKeptAnswer(kept)
    collector.public_fallbacks += 1
    collector.public_fallback_reasons[reason] = collector.public_fallback_reasons.get(reason, 0) + 1
    return await collector._get(client, public_url, params=params)
