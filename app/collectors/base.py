"""Base class of the external collectors: circuit breaker, TTL cache, request coalescing and metrics.

Guarantees invariant 1 of ``AGENTS.md``: a collector that times out or fails
(USGS, EMSC, GDACS, NOAA, Open-Meteo, MET Norway...) never blocks the asyncio
event loop and never makes the API fail. It keeps the last valid value in cache
and reports its health through ``get_health()``.

Every request a collector sends goes through ``BaseCollector._get``, which counts it (and its weight)
and refuses it when the published quota of the provider is used up (see ``budget.py``). The one exception is a
self-hosted Open-Meteo instance, which is not a provider's quota (see ``open_meteo_hosts.py``).

A collector keeps one HTTP client for the life of the server (``_http_client``), so that a burst of requests reuses its
connections; how it connects is its ``ConnectionPolicy``.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import hashlib
import logging
import math
import os
from abc import ABC, abstractmethod
from collections import OrderedDict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import partial
from typing import Any, ClassVar, Generic, Optional, TypeVar, get_args, get_origin

import httpx

from app import clock, freshness, metrics
from app.callers import current_caller, note_refusal
from app.collectors.budget import (
    QUOTAS,
    BudgetExhaustedError,
    CallBudget,
    CallerRead,
    CallerShareError,
    UsageWindow,
    budget_fraction_from_env,
    caller_share_from_env,
)
from app.collectors.kept import TOUCH_EVERY_S, KeptAnswers, KeptCodec, KeptCopy, names_a_position
from app.models.schemas import SELF_HOSTED_FALLBACK_REASONS, CircuitState, ProviderHealth, SelfHostedUse
from app.public_errors import public_error

T = TypeVar("T")
log = logging.getLogger(__name__)


def build_user_agent() -> str:
    """Build the User-Agent sent to the providers.

    Some providers (MET Norway, NOAA NWS) require an identifying User-Agent with a
    way to contact the operator. Set ``VIGIE_CONTACT`` (an e-mail address or a URL).
    """
    contact = os.environ.get("VIGIE_CONTACT", "").strip()
    return f"vigie-api ({contact})" if contact else "vigie-api (personal project)"


def optional_float(value: Any) -> Optional[float]:
    """Return ``value`` as a finite float, or ``None`` when it is missing or not a number."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


TITLE_MAX = 96  # the longest title a hazard keeps; the embedded frame cuts its own, shorter (docs/embedded-frame.md)
# Keys whose last read a collector remembers as stale or not (``served_stale``): the hazards read one key each; a collector with one
# key per place forgets the oldest.
SERVED_KEYS_MAX = 256


def short_title(text: str, limit: int = TITLE_MAX) -> str:
    """``text`` as it is when it fits in ``limit`` characters; else cut at the end of a word, with "…" (never inside a word,
    unless one word fills more than half of the limit)."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    if space > limit // 2:
        cut = cut[:space]
    return cut.rstrip(" ,;:·-–(") + "…"


def parse_iso_utc(value: Any) -> Optional[int]:
    """Parse an ISO 8601 date-time to UTC epoch seconds (a value with no offset is taken as UTC); ``None`` if it is not one."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp())


def listed_features(payload: Any, what: str) -> list[Any]:
    """The ``features`` of a GeoJSON collection, possibly none. Raises ``ValueError`` when the answer has no such list (``{}``, an
    error in JSON): it says nothing of the hazards, and read as "none" it would replace the last answer that was read."""
    features = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(features, list):
        raise ValueError(f"{what}: the answer has no list of features")
    return features


def http_date_to_epoch(value: Optional[str]) -> Optional[float]:
    """Convert an HTTP date (``Expires``, ``Date``, ``Last-Modified``) to epoch seconds, or ``None``."""
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed is None:
        return None
    return parsed.timestamp() if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc).timestamp()


def response_lifetime_s(response: httpx.Response) -> Optional[float]:
    """How long the provider says the answer stays valid, from its ``Expires`` header.

    The lifetime is ``Expires - Date`` (both are the provider's own clock, so a wrong clock on this
    machine changes nothing); without a ``Date`` header it is ``Expires`` minus the local wall clock.
    ``None`` when there is no usable ``Expires`` or when it is already past.
    """
    expires = http_date_to_epoch(response.headers.get("Expires"))
    if expires is None:
        return None
    reference = http_date_to_epoch(response.headers.get("Date"))
    lifetime = expires - (reference if reference is not None else clock.wall())
    return lifetime if lifetime > 0 else None


class CollectorUnavailableError(RuntimeError):
    """Raised when a collector fails and no cached fallback value is available.

    Its message is the ``detail`` of a public 503: it is cleaned of any request, position or private host (``public_error``)."""

    def __init__(self, *args: Any) -> None:
        super().__init__(*(public_error(arg) if isinstance(arg, str) else arg for arg in args))


@dataclass(frozen=True)
class ConnectionPolicy:
    """How the HTTP client a collector keeps (``BaseCollector._http_client``) connects to its provider."""

    # Seconds to open a connection; ``None``: the timeout of the collector applies to the connection too.
    connect_timeout_s: Optional[float] = None
    # A new connection that fails or does not open in time is tried this many more times (no request was sent on it).
    connect_retries: int = 0
    # Seconds an idle connection is kept for the next request (5 s is the default of httpx).
    keepalive_s: float = 5.0


PUBLIC_CONNECTION = ConnectionPolicy()
# The vigie-meteo gateway answers in milliseconds from the same host. A new connection to it left without an answer (2 in 128
# from the container of this API, measured on 2026-11-24) is given up after 2 s and tried once more, rather than waiting the
# whole timeout. Idle connections are kept 30 s: the gateway keeps them 75 s (vigie-meteo#21), so this side always closes first.
SELF_HOSTED_CONNECTION = ConnectionPolicy(connect_timeout_s=2.0, connect_retries=1, keepalive_s=30.0)
# The Open-Meteo collectors ask a self-hosted instance first when there is one (``open_meteo_hosts.py`` gives that request its
# own 2 s to connect), the public API otherwise or as a fallback. A self-hosted instance kept an idle connection over 200 s
# (measured on 2026-11-24): kept 30 s here too.
OPEN_METEO_CONNECTION = ConnectionPolicy(connect_retries=1, keepalive_s=30.0)
# The portal of Météo-France (public-api.meteofrance.fr) turned away (a TCP reset) 2 to 13 of every 30 or 40 new connections
# from the server of this API, none of 120 from a home line, and the other hosts of Météo-France none (measured on
# 2026-12-10). Each one failed a read, and a few in a row opened the circuit of a source of France. A new connection that is
# turned away, or not open after 3 s (a few ms is the rule), is tried twice more: httpx waits 0 s, then 0.5 s. With a third of
# them turned away about 1 read in 27 still fails, with a tenth 1 in 1 000. A silent portal costs at most 3 x 3 s + 0.5 s.
METEO_FRANCE_PORTAL_CONNECTION = ConnectionPolicy(connect_timeout_s=3.0, connect_retries=2)
# Entries a collector keeps in its cache (``BaseCollector.cache_max_entries``). A collector with one entry per place grows with
# the places asked; the oldest refreshed go first. One place of the forecast is about 270 kB (the "now", "daily" and "hourly"
# parts and the freezing levels, measured on 2026-12-22 with made-up answers), so the forecast cache (a third more
# entries than this, ``OpenMeteoCollector``) stays under about 370 MB.
CACHE_MAX_ENTRIES = 4096
# How long an entry read ahead of any visitor (``reading_ahead``) is held against the cap of the cache after the last such read: a
# little over four passes of the read ahead of the main towns (``points_warm``, one every 14 minutes, whoever asked). After it, the entry
# goes as any other, so a read ahead that stopped (an instance late for an hour) gives its room back to what visitors ask.
READ_AHEAD_HOLD_S = 3600.0

_READING_AHEAD: contextvars.ContextVar[bool] = contextvars.ContextVar("vigie_reading_ahead", default=False)
# In the task of an upstream request: the read of the caller that started it (``BaseCollector._start_upstream``), ``None`` for everyone's.
_CALLER_READ: contextvars.ContextVar[Optional[CallerRead]] = contextvars.ContextVar("vigie_caller_read", default=None)


@contextlib.contextmanager
def reading_ahead() -> Iterator[None]:
    """For the reads made inside (and in the tasks they start): the cache entries they read are held, for ``READ_AHEAD_HOLD_S``, against
    the cap of their collector's cache (``BaseCollector._hold``). What a flow of visitors asks, however many places, then pushes out
    what other visitors asked, never what was read ahead for everyone."""
    token = _READING_AHEAD.set(True)
    try:
        yield
    finally:
        _READING_AHEAD.reset(token)


@dataclass
class CacheEntry(Generic[T]):
    """One cached answer."""

    stored_at: float  # monotonic time of the last refresh (its age is reported in the health)
    value: T
    fresh_until: float  # monotonic time until which the value is served without a new request
    validators: Optional[dict[str, str]] = None  # HTTP validators for a conditional request (``Last-Modified``)
    # Monotonic time of the last read of this key that failed or was refused (a budget), ``None`` when none did since this answer.
    read_failed_at: Optional[float] = None


@dataclass(frozen=True)
class Collected(Generic[T]):
    """What ``_collect`` returns when the provider says more than the value.

    ``fresh_for_s`` is the lifetime the provider announced (``response_lifetime_s``): the cache keeps
    the value that long instead of the TTL of the collector. ``validators`` are kept to make the next
    request conditional.
    """

    value: T
    fresh_for_s: Optional[float] = None
    validators: Optional[dict[str, str]] = None


@dataclass(frozen=True)
class Fetched(Generic[T]):
    """A value and whether it is **stale**: served from an expired cache entry because the provider
    failed or its call budget is used up. The callers whose response can say so mark it.

    ``kept``: the stale value stands in for a self-hosted Open-Meteo instance that did not answer in time (or is left aside),
    instead of a request to the public API (``UseKeptAnswer``, ADR 0039 amended on 2026-11-30). Always ``stale`` too.

    ``restored``: the stale value is the copy kept in the database before a restart (ADR 0099), read back because the provider failed
    with nothing in memory. Always ``stale`` too.

    ``age_s``: when stale, seconds since the provider gave the value (``cached_age_s``), set by ``fetch_ex``; ``None`` when fresh."""

    value: T
    stale: bool = False
    kept: bool = False
    restored: bool = False
    age_s: Optional[int] = None


class UseKeptAnswer(Exception):
    """Raised inside ``_collect`` when the answer the collector already holds for the request stands in for a new one.

    ``open_meteo_hosts.get_open_meteo`` raises it when the self-hosted Open-Meteo instance did not answer in time or is left
    aside and the entry is recent enough: the public API is not asked. It is not a failure of the provider (the circuit
    breaker does not see it, the instance is ours) and the entry is served stale, whatever ``allow_stale_on_error`` says,
    like an expired entry when the budget is used up. The entry travels with the exception: it is served even if the cache
    dropped it meanwhile.
    """

    def __init__(self, entry: "CacheEntry[Any]") -> None:
        super().__init__("the kept answer stands in for the self-hosted Open-Meteo instance")
        self.entry = entry


def kept_value_type(cls: type) -> Any:
    """The type of the values a collector class holds (the ``T`` of ``BaseCollector[T]`` it or a parent names), or ``None``."""
    for klass in cls.__mro__:
        for base in getattr(klass, "__orig_bases__", ()):
            origin = get_origin(base)
            if isinstance(origin, type) and issubclass(origin, BaseCollector):
                args = get_args(base)
                if args and not isinstance(args[0], TypeVar):
                    return args[0]
    return None


class BaseCollector(ABC, Generic[T]):
    """Resilient base for all asynchronous HTTP collectors."""

    # For a restart (ADR 0099), a collector whose values pydantic cannot write as they are (an index built on them) names the type
    # it writes instead (``kept_type``) and converts both ways (``_to_kept``, ``_from_kept``); ``None``: the values as they are.
    kept_type: ClassVar[Any] = None
    # What the collector holds outside its cache and must keep with its answer for a restart: the type of ``_kept_state()``, given
    # back by ``_restore_kept_state`` with a copy read back. ``None``: the answer is all there is.
    kept_state_type: ClassVar[Any] = None
    # ``False``: a collector counted in the metrics only (``/internal/metrics``, which the public server refuses, and the alerts),
    # never in the public lists: ``GET /v1/providers``, ``GET /v1/health`` and the hourly history. The reader of the pre-alert
    # pilot, which is for testers who are told what it is, not for the public (ADR 0011, amendment 5).
    listed: ClassVar[bool] = True
    # For how long after the end of its lifetime an answer is still served at once while it is read again behind the caller (ADR 0112).
    # 0: the caller waits for the provider, the rule for everything a delay could matter to (the warnings, the hazards, the weather).
    refresh_behind_s: ClassVar[float] = 0.0
    # ``True``: this collector reads the place a caller asks for (the weather of a position), and each caller has a share of the budget of
    # the provider (``CallerShares``). ``False``: what it reads is a list or a map that serves everyone.
    reads_a_place: ClassVar[bool] = False
    # What one read of such a collector is expected to weigh, reserved in the share of its caller until its requests are counted.
    read_weight: ClassVar[float] = 1.5

    def __init__(
        self,
        provider_id: str,
        name: str,
        domain: str,
        ttl_seconds: int = 120,
        failure_threshold: int = 3,
        recovery_timeout_seconds: int = 60,
        timeout_seconds: float | httpx.Timeout = 6.0,
        is_fallback: bool = False,
        http_client: Optional[httpx.AsyncClient] = None,
        connection: ConnectionPolicy = PUBLIC_CONNECTION,
    ) -> None:
        self.provider_id = provider_id
        self.name = name
        self.domain = domain
        self.ttl_seconds = ttl_seconds
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self.timeout_seconds = timeout_seconds
        self.is_fallback = is_fallback
        self._external_client = http_client
        self.connection = connection
        # The client this collector keeps, and the event loop it belongs to (see ``_http_client``)
        self._client: Optional[httpx.AsyncClient] = None
        self._client_loop: Optional[asyncio.AbstractEventLoop] = None
        self.cache_max_entries = CACHE_MAX_ENTRIES

        # Circuit breaker state
        self.circuit_state: CircuitState = CircuitState.CLOSED
        self.consecutive_failures: int = 0
        self.opened_at_monotonic: Optional[float] = None
        self.last_success_utc: Optional[int] = None
        self.last_error: Optional[str] = None
        self.latency_ms: float = 0.0

        # In-memory cache keyed by an arbitrary string (e.g. "global" or "48.86,2.35")
        self._cache: dict[str, CacheEntry[T]] = {}
        # The keys the cap of the cache dropped while their lifetime was not over, with the monotonic time it ends (see
        # ``_remember_eviction``). Kept only to tell, when one of them is read again, that the cap cost an answer: it holds at most
        # ``cache_max_entries`` keys, in the order they were dropped, and never leaves this process (a key can be a place).
        self._evicted_fresh: OrderedDict[str, float] = OrderedDict()
        # The keys read ahead of any visitor (``reading_ahead``) and the monotonic time until which the cap of the cache does not drop
        # them (``_hold``, ``_oldest_droppable``). At most half of ``cache_max_entries``: the other half is always the visitors'.
        self._held_until: dict[str, float] = {}
        # The upstream request being sent for each cache key (see ``_coalesced_upstream``)
        self._inflight: dict[str, asyncio.Task[T]] = {}
        # The last answers written to the database for a restart, and read back (ADR 0099, ``keep_answers``): off unless the
        # aggregator turns it on for the source. A copy read back is held here, never in ``_cache``: ``get_health`` does not see it.
        self.kept: Optional[KeptAnswers] = None
        self.kept_max_age_s: int = 0
        self._kept_codec: Optional[KeptCodec] = None
        self._kept_read: dict[str, KeptCopy] = {}
        self._kept_absent: set[str] = set()  # keys with no copy that can be served (none, unreadable): not read again
        self._state_before_kept: dict[str, Any] = {}  # per key read back: what the collector held apart before (``_kept_copy``)
        self._kept_written: dict[str, tuple[bytes, int]] = {}  # per key: the digest of the copy written, and its ``read_utc``
        # Per key, whether the last value handed out was stale (``served_stale``); the oldest keys are forgotten past the bound.
        self._served_stale: OrderedDict[str, bool] = OrderedDict()

        # Secrets that must never appear in a message, a log line or ``last_error`` (a provider that wants its key in
        # the URL puts it here: the exceptions of ``httpx`` carry the URL). See ``redact``.
        self.secrets: tuple[str, ...] = ()

        # Requests really sent over the last 24 hours, and the budget (shared with the providers that
        # share the same published quota, see ``share_budgets``)
        self.usage = UsageWindow()
        self.budget = CallBudget(QUOTAS.get(provider_id), budget_fraction_from_env(), caller_share_from_env())
        self.budget_refusals: int = 0
        # A self-hosted Open-Meteo asked first (``open_meteo_hosts.py``), counted since the start: requests sent to it, those it
        # did not answer in time (``late``) or that found no connection (``unreachable``), the kept answers served instead of a
        # public request, the requests that went to the public API instead (and why), until when (monotonic) the instance is
        # left aside, and how many requests in a row it let time out. ``self_hosted_asked``: whether one was asked at all.
        self.self_hosted_asked: bool = False
        self.self_hosted_calls: int = 0
        self.self_hosted_late: int = 0
        self.self_hosted_unreachable: int = 0
        self.kept_answers: int = 0
        self.public_fallbacks: int = 0
        self.public_fallback_reasons: dict[str, int] = {}
        self.self_hosted_missing_vars: dict[str, int] = {}
        self.self_hosted_paused_until: dict[str, float] = {}
        self.self_hosted_late_in_a_row: dict[str, int] = {}
        # Counted since the start for the hourly history of each source (``app/services/provider_history.py``, ADR 0069): the
        # reads of the provider (each ``_collect``), those that failed, the outages (the circuit opening after a success: a new
        # spell, not each failed retry), the requests counted in the budget, and the last failure (when, and its redacted text).
        self.reads_total: int = 0
        self.failures_total: int = 0
        self.outages_total: int = 0
        self.requests_total: int = 0
        self.last_failure_utc: Optional[int] = None
        self.last_failure_error: Optional[str] = None

    def redact(self, text: str) -> str:
        """``text`` with every secret of this collector replaced by ``REDACTED`` (it is applied to everything that is recorded)."""
        for secret in self.secrets:
            if secret:
                text = text.replace(secret, "REDACTED")
        return text

    def public_error(self, text: str) -> str:
        """``text`` as ``last_error`` publishes it (``GET /v1/health``, ``GET /v1/providers``, the hours of a source): its secrets
        replaced (``redact``), then no request, position or private host (``app.public_errors``); at most 240 characters."""
        return (public_error(self.redact(text)) or "")[:240]

    def _get_cached_if_fresh(self, cache_key: str) -> Optional[T]:
        """Return the cached entry if its TTL has not expired."""
        entry = self._cache.get(cache_key)
        if entry is None:
            return None
        if clock.monotonic() <= entry.fresh_until:
            return entry.value
        return None

    def _miss_reason(self, cache_key: str, forced: bool) -> str:
        """Why a read of ``cache_key`` that is not a hit finds nothing fresh (one of ``metrics.CACHE_MISS_REASONS``).

        ``forced``: the caller asked for a refresh, whatever the cache holds. Else ``ttl_expired`` when the key is held and its
        lifetime is over, ``evicted_before_ttl`` when the cap of the cache dropped it while it was still fresh, ``cold`` for the
        rest (never seen, or dropped after its lifetime was over: a bigger cache would have missed it too). Constant time.
        """
        if forced:
            return "forced"
        if cache_key in self._cache:
            return "ttl_expired"
        until = self._evicted_fresh.get(cache_key)
        if until is not None and clock.monotonic() <= until:
            return "evicted_before_ttl"
        return "cold"

    def _count_miss(self, reason: str) -> None:
        """Count a read that was neither a hit nor served stale: as a ``miss`` (the counter that was always there), and its reason."""
        metrics.record_provider_cache_outcome(self.provider_id, "miss")
        metrics.record_provider_cache_miss(self.provider_id, reason)

    def _hold(self, cache_key: str) -> None:
        """Hold ``cache_key`` against the cap of the cache for ``READ_AHEAD_HOLD_S`` (a read made inside ``reading_ahead``). At most
        half the cache is held: past that a key is held only in the place of one whose hold is over."""
        now = clock.monotonic()
        held = self._held_until
        room = self.cache_max_entries // 2
        if cache_key not in held and len(held) >= room:
            for key in [key for key, until in held.items() if until <= now]:
                del held[key]
            if len(held) >= room:
                return
        held[cache_key] = now + READ_AHEAD_HOLD_S

    def _oldest_droppable(self, keys: Iterable[str], now: float) -> str:
        """The first of ``keys`` (the oldest refreshed first) the cap of the cache may drop: one that is not held (``_hold``), or
        the first of all when every one is held."""
        first: Optional[str] = None
        for key in keys:
            if self._held_until.get(key, 0.0) <= now:
                return key
            if first is None:
                first = key
        assert first is not None, "nothing to drop"
        return first

    def _remember_eviction(self, cache_key: str, fresh_until: float, now: float) -> None:
        """Note that the cap of the cache dropped ``cache_key`` (its entry ended at ``fresh_until``).

        Only a key dropped while fresh is kept (a bigger cache would have answered for it), the ones whose lifetime is over are
        let go of first, and the ring never holds more than ``cache_max_entries`` keys, the oldest dropped going first.
        """
        ring = self._evicted_fresh
        while ring and next(iter(ring.values())) <= now:
            ring.popitem(last=False)
        if fresh_until <= now:
            return
        ring.pop(cache_key, None)
        ring[cache_key] = fresh_until
        while len(ring) > self.cache_max_entries:
            ring.popitem(last=False)

    def _get_stale_cache(self, cache_key: str) -> Optional[T]:
        """Return the last known value even if its TTL has expired (degraded mode)."""
        entry = self._cache.get(cache_key)
        return entry.value if entry is not None else None

    def cached_age_s(self, cache_key: str = "global") -> Optional[int]:
        """Seconds since the provider gave the value held for ``cache_key`` (its last refresh), or that of the copy read back after a
        restart (from the wall-clock time of its read); ``None`` when none is held."""
        entry = self._cache.get(cache_key)
        if entry is not None:
            return max(0, int(clock.monotonic() - entry.stored_at))
        copy = self._kept_read.get(cache_key)
        return None if copy is None else max(0, int(clock.wall() - copy.read_utc))

    # ------------------------------------------------------------------------------------------- answers kept for a restart

    def keep_answers(self, store: KeptAnswers, max_age_s: int) -> None:
        """Write the last answer of each key to ``store`` after a fresh read, and serve it stale, up to ``max_age_s`` old, when the
        provider fails with nothing in memory for the key (after a restart). See ``app/collectors/kept.py`` (ADR 0099)."""
        value_type = self.kept_type if self.kept_type is not None else kept_value_type(type(self))
        if value_type is None:
            raise TypeError(f"{type(self).__name__} names no value type: its answers cannot be kept")
        self._kept_codec = KeptCodec.of(value_type, self.kept_state_type)
        self.kept = store
        self.kept_max_age_s = max_age_s

    def _to_kept(self, value: T) -> Any:
        """The value as it is written for a restart (of type ``kept_type`` when the collector names one)."""
        return value

    def _from_kept(self, kept: Any) -> T:
        """The value ``_to_kept`` wrote, as the collector holds it."""
        return kept  # type: ignore[no-any-return]

    def _kept_state(self) -> Any:
        """What the collector holds outside its cache, written with its answer (``kept_state_type``)."""
        return None

    def _restore_kept_state(self, state: Any) -> None:
        """Take back what ``_kept_state`` gave, with a copy read back (nothing was read since the start for this key)."""

    async def _keep(self, cache_key: str, value: T) -> None:
        """Write the answer just read for a restart (in a thread, later if the database is locked). It never fails the read: a failure
        is logged."""
        if self.kept is None or names_a_position(cache_key):
            return
        try:
            write = partial(self._write_kept, cache_key, value, self._kept_state(), int(clock.wall()))
            await self.kept.keep(self.provider_id, cache_key, write)
        except Exception:
            log.warning("the answer of %s (%s) could not be kept for a restart", self.provider_id, cache_key, exc_info=True)

    def _write_kept(self, cache_key: str, value: T, state: Any, read_utc: int) -> None:
        assert self.kept is not None and self._kept_codec is not None
        blob = self._kept_codec.encode(self._to_kept(value), state)
        digest = hashlib.sha256(blob).digest()
        before = self._kept_written.get(cache_key)
        if before is not None and before[0] == digest:
            if read_utc - before[1] >= TOUCH_EVERY_S:
                self.kept.touch(self.provider_id, cache_key, read_utc)
                self._kept_written[cache_key] = (digest, read_utc)
            return
        outcome = self.kept.write(self.provider_id, cache_key, read_utc, self._kept_codec.schema, blob)
        if outcome != "written":
            log.warning("the answer of %s (%s) is not kept for a restart: %s (%d bytes compressed)", self.provider_id, cache_key, outcome, len(blob))
            return
        if before is None:
            log.info("the answer of %s (%s) is kept for a restart: %d bytes compressed", self.provider_id, cache_key, len(blob))
        self._kept_written[cache_key] = (digest, read_utc)

    async def _kept_copy(self, cache_key: str) -> Optional[KeptCopy]:
        """The copy kept before the restart, if there is one this collector can read and it is not past ``kept_max_age_s``."""
        if self.kept is None or names_a_position(cache_key):
            return None
        copy = self._kept_read.get(cache_key)
        if copy is None:
            if cache_key in self._kept_absent:
                return None
            try:
                copy = await clock.run_blocking(self._read_kept, cache_key)
            except Exception:
                log.warning("the copy of %s (%s) kept for a restart could not be read", self.provider_id, cache_key, exc_info=True)
                copy = None
            if copy is None or clock.wall() - copy.read_utc > self.kept_max_age_s:
                self._kept_absent.add(cache_key)  # only this process writes the row again, and then it is in memory
                return None
            self._kept_read[cache_key] = copy
            self._state_before_kept[cache_key] = self._kept_state()
            self._restore_kept_state(copy.state)
            log.info(
                "%s (%s) failed with nothing in memory: its copy kept before the restart is served stale, read %d s ago",
                self.provider_id,
                cache_key,
                int(clock.wall()) - copy.read_utc,
            )
        elif clock.wall() - copy.read_utc > self.kept_max_age_s:
            # Past its maximum age: no longer served, and what it gave back beside the answer goes too (the storms and forecasts of
            # the NHC): nothing was read since the restart for this key (a fresh answer replaces the copy), so the collector holds
            # again what it held before the copy was read.
            del self._kept_read[cache_key]
            self._kept_absent.add(cache_key)
            if cache_key in self._state_before_kept:
                self._restore_kept_state(self._state_before_kept.pop(cache_key))
            return None
        return copy

    def _read_kept(self, cache_key: str) -> Optional[KeptCopy]:
        assert self.kept is not None and self._kept_codec is not None
        row = self.kept.read(self.provider_id, cache_key)
        if row is None:
            return None
        if row.schema != self._kept_codec.schema:
            log.info("the copy of %s (%s) was written for %s, not %s: left aside", self.provider_id, cache_key, row.schema, self._kept_codec.schema)
            return None
        try:
            value, state = self._kept_codec.decode(row.blob)
        except Exception as exc:
            log.warning("the copy of %s (%s) cannot be read whole: left aside (%s)", self.provider_id, cache_key, type(exc).__name__)
            return None
        return KeptCopy(self._from_kept(value), state, row.read_utc)

    async def _stale_fetched(self, cache_key: str) -> Optional[Fetched[T]]:
        """What to serve stale when the provider cannot answer: the expired entry, else the copy kept before the restart."""
        stale = self._get_stale_cache(cache_key)
        if stale is not None:
            return Fetched(stale, stale=True)
        copy = await self._kept_copy(cache_key)
        return None if copy is None else Fetched(copy.value, stale=True, restored=True)

    def _record_success(
        self,
        elapsed_ms: float,
        cache_key: str,
        data: T,
        ttl_seconds: Optional[float] = None,
        validators: Optional[dict[str, str]] = None,
    ) -> None:
        """Record a network success, close the circuit and refresh the cache."""
        now_mono = clock.monotonic()
        self.circuit_state = CircuitState.CLOSED
        self.consecutive_failures = 0
        self.opened_at_monotonic = None
        self.last_success_utc = int(clock.wall())
        self.last_error = None
        if self.latency_ms == 0.0:
            self.latency_ms = round(elapsed_ms, 2)
        else:
            self.latency_ms = round(0.7 * self.latency_ms + 0.3 * elapsed_ms, 2)
        lifetime = self.ttl_seconds if ttl_seconds is None else ttl_seconds
        # Stored again at the end, so the cache is in the order of the refreshes and the oldest refreshed go first.
        self._cache.pop(cache_key, None)
        self._cache[cache_key] = CacheEntry(
            stored_at=now_mono, value=data, fresh_until=now_mono + lifetime, validators=validators
        )
        self._evicted_fresh.pop(cache_key, None)  # held again: nothing is owed to the drop that was noted
        self._kept_read.pop(cache_key, None)  # the provider answered: a copy read back after a restart is no longer served
        self._state_before_kept.pop(cache_key, None)
        self._kept_absent.discard(cache_key)
        evictions = 0
        while len(self._cache) > self.cache_max_entries:
            dropped = self._oldest_droppable(self._cache, now_mono)
            self._remember_eviction(dropped, self._cache.pop(dropped).fresh_until, now_mono)
            evictions += 1
        if evictions:
            metrics.record_provider_cache_eviction(self.provider_id, evictions)

    def _note_failure(self, error_msg: str, cache_key: str = "global") -> None:
        """A read of the provider failed: count it for the history (and an outage when the circuit opens after a success), then
        ``_record_failure``. A collector that reads outside ``_upstream`` calls this one, not ``_record_failure``."""
        closed_before = self.circuit_state == CircuitState.CLOSED
        self.failures_total += 1
        self.last_failure_utc = int(clock.wall())
        self.last_failure_error = self.public_error(error_msg)
        self._record_failure(error_msg, cache_key)
        if closed_before and self.circuit_state == CircuitState.OPEN:
            self.outages_total += 1

    def _record_failure(self, error_msg: str, cache_key: str = "global") -> None:
        """Count a failure and open the circuit once the threshold is reached (``cache_key``: for a collector with a circuit per key)."""
        self.consecutive_failures += 1
        self.last_error = self.public_error(error_msg)
        if self.consecutive_failures >= self.failure_threshold:
            self.circuit_state = CircuitState.OPEN
            self.opened_at_monotonic = clock.monotonic()

    def _can_attempt_network(self, cache_key: str = "global") -> bool:
        """Tell whether the circuit breaker allows a network call (``cache_key``: for a collector with a circuit per key)."""
        if self.circuit_state == CircuitState.CLOSED:
            return True
        if self.circuit_state == CircuitState.OPEN:
            if (
                self.opened_at_monotonic is not None
                and (clock.monotonic() - self.opened_at_monotonic) >= self.recovery_timeout_seconds
            ):
                self.circuit_state = CircuitState.HALF_OPEN
                return True
            return False
        # HALF_OPEN
        return True

    async def fetch(self, cache_key: str = "global", force_refresh: bool = False, **kwargs: Any) -> T:
        """Return the value of ``cache_key``: ``fetch_ex`` without the stale flag."""
        return (await self.fetch_ex(cache_key, force_refresh, **kwargs)).value

    async def fetch_ex(self, cache_key: str = "global", force_refresh: bool = False, **kwargs: Any) -> Fetched[T]:
        """``_fetch_ex``, noting what it served in the ``freshness.watching()`` block it runs in, if any (see ``app/freshness.py``),
        and whether it was stale (``served_stale``)."""
        witness = freshness.current()
        if witness is None:
            fetched = self._aged(cache_key, await self._fetch_ex(cache_key, force_refresh, **kwargs))
            self._note_served(cache_key, fetched.stale)
            return fetched
        try:
            fetched = self._aged(cache_key, await self._fetch_ex(cache_key, force_refresh, **kwargs))
        except BaseException:
            self._note_unrepeatable(witness, cache_key)
            raise
        self._note_served(cache_key, fetched.stale)
        entry = self._cache.get(cache_key)
        if fetched.stale or entry is None or entry.value is not fetched.value:
            self._note_unrepeatable(witness, cache_key)
        else:
            witness.note(self, cache_key, entry, entry.fresh_until)
        return fetched

    def _aged(self, cache_key: str, fetched: Fetched[T]) -> Fetched[T]:
        """``fetched`` with the age of its value when it is stale (``Fetched.age_s``)."""
        if not fetched.stale or fetched.age_s is not None:
            return fetched
        return replace(fetched, age_s=self.cached_age_s(cache_key))

    def served_stale(self, cache_key: str = "global") -> bool:
        """Whether the value ``fetch`` (or ``fetch_ex``) last handed out for ``cache_key`` was stale: served after a failure, while the
        circuit is open, because the call budget is used up, or the copy kept before a restart (``Fetched.stale``). For a caller that
        reads with ``fetch``, which hands out the value alone."""
        return self._served_stale.get(cache_key, False)

    def _note_served(self, cache_key: str, stale: bool) -> None:
        self._served_stale[cache_key] = stale
        self._served_stale.move_to_end(cache_key)
        while len(self._served_stale) > SERVED_KEYS_MAX:
            self._served_stale.popitem(last=False)

    def _note_unrepeatable(self, witness: freshness.Witness, cache_key: str) -> None:
        """A read that failed or served a stale copy repeats only while the circuit stays open (no request is sent then); else it is tried again."""
        until = self._quiet_until(cache_key)
        if until is not None:
            witness.note(self, cache_key, self._cache.get(cache_key), until, circuit=self._circuit_token(cache_key))
            return
        witness.taint(f"failed or stale read: {self.provider_id}")

    def _quiet_until(self, cache_key: str) -> Optional[float]:
        """The monotonic time until which no request is sent for ``cache_key`` (its circuit is open), or ``None`` when one may be.

        A collector with a circuit per key (``SwicCollector``) says it for the key; this one for the collector.
        """
        if self.circuit_state == CircuitState.OPEN and self.opened_at_monotonic is not None:
            until = self.opened_at_monotonic + self.recovery_timeout_seconds
            if clock.monotonic() <= until:
                return until
        return None

    def _circuit_open_message(self, cache_key: str) -> str:
        """What a caller is told when the circuit keeps the provider from being asked (a collector with a circuit per key says more)."""
        return f"Circuit breaker OPEN for {self.name} ({self.last_error})"

    def _circuit_token(self, cache_key: str) -> Any:
        """An object that is replaced whenever the circuit of ``cache_key`` changes (compared by identity, see ``freshness``)."""
        return self.circuit_state

    async def _fetch_ex(self, cache_key: str, force_refresh: bool, **kwargs: Any) -> Fetched[T]:
        """Run the collection behind the TTL cache, the request coalescing, the circuit breaker and the budget.

        Concurrent calls for the same ``cache_key`` share one upstream request: the first one starts
        it, the others wait for its answer (or its error). Each caller then applies its own policy:
        with ``allow_stale_on_error=True`` (default) and a cached value, the cached value is returned
        on failure. Otherwise ``CollectorUnavailableError`` is raised so that the orchestrator can
        switch to its fallback.

        When the call budget of the provider is used up the request is not sent: the cached value is
        returned, even expired and whatever ``allow_stale_on_error`` says, and flagged stale; with no
        cached value ``CollectorUnavailableError`` is raised. A refused request is not a failure of the
        provider: the circuit breaker does not see it. The same goes for a caller that used its share of that budget
        (``CallerShareError``), whose read is not started; one another caller already started is waited for, as always.

        ``ttl_seconds`` (optional) replaces the TTL of the collector for the entry this call stores;
        a ``_collect`` that returns ``Collected(fresh_for_s=...)`` replaces it with what the provider said.

        A ``_collect`` that raises ``UseKeptAnswer`` (a self-hosted Open-Meteo instance that did not answer in time) gets the
        entry it named, flagged stale and ``kept``, whatever ``allow_stale_on_error`` says; the entry is not refreshed, so the
        next read asks again.
        """
        allow_stale: bool = bool(kwargs.pop("allow_stale_on_error", True))
        cache_only: bool = bool(kwargs.pop("cache_only", False))
        ttl = kwargs.pop("ttl_seconds", None)
        ttl_seconds: float = self.ttl_seconds if ttl is None else float(ttl)
        if _READING_AHEAD.get():
            self._hold(cache_key)

        if not force_refresh:
            fresh = self._get_cached_if_fresh(cache_key)
            if fresh is not None:
                metrics.record_provider_cache_outcome(self.provider_id, "hit")
                return Fetched(fresh)

        # Worked out now, before the request: when it answers the entry is there, fresh, and the reason is gone
        miss_reason = self._miss_reason(cache_key, force_refresh)

        if cache_only:
            stale = self._get_stale_cache(cache_key) if allow_stale else None
            if stale is not None:
                metrics.record_provider_cache_outcome(self.provider_id, "stale")
                return Fetched(stale, stale=True)
            self._count_miss(miss_reason)
            raise CollectorUnavailableError(f"No cached entry for {self.name} ({cache_key})")

        if not self._can_attempt_network(cache_key):
            served = await self._stale_fetched(cache_key) if allow_stale else None
            if served is not None:
                metrics.record_provider_cache_outcome(self.provider_id, "stale")
                return served
            self._count_miss(miss_reason)
            raise CollectorUnavailableError(self._circuit_open_message(cache_key))

        if allow_stale and not force_refresh:
            expired = self._servable_while_read_again(cache_key)
            if expired is not None:
                failing = expired.read_failed_at is not None
                try:
                    self._start_upstream(cache_key, ttl_seconds, kwargs)
                except CallerShareError:
                    failing = True  # not being read again: said stale
                metrics.record_provider_cache_outcome(self.provider_id, "stale" if failing else "behind")
                return Fetched(expired.value, stale=failing)

        try:
            value = await self._coalesced_upstream(cache_key, ttl_seconds, kwargs)
            self._count_miss(miss_reason)
            return Fetched(value)
        except BudgetExhaustedError as exc:
            served = await self._stale_fetched(cache_key)
            if served is not None:
                metrics.record_provider_cache_outcome(self.provider_id, "stale")
                return served
            self._count_miss(miss_reason)
            raise CollectorUnavailableError(f"Call budget of {self.name} exhausted: {self.redact(str(exc))}") from exc
        except UseKeptAnswer as kept:
            metrics.record_provider_cache_outcome(self.provider_id, "stale")
            return Fetched(kept.entry.value, stale=True, kept=True)
        except Exception as exc:
            served = await self._stale_fetched(cache_key) if allow_stale else None
            if served is not None:
                metrics.record_provider_cache_outcome(self.provider_id, "stale")
                return served
            self._count_miss(miss_reason)
            raise CollectorUnavailableError(
                self.redact(f"Collector {self.name} failed: {type(exc).__name__}: {exc}")
            ) from exc

    def _servable_while_read_again(self, cache_key: str) -> Optional[CacheEntry[T]]:
        """The expired entry a caller gets at once while the provider is read again (``refresh_behind_s``, ADR 0112), or ``None`` when
        the caller waits: nothing held, or its lifetime ended too long ago.

        While the reads of this key keep failing (the last failure is recent), the entry is served at once too, whatever its age,
        flagged stale by the caller: waiting for one more failure would end with the same entry. The failures are those of the key:
        a network of stations reads its list and its measures apart, and the success of one says nothing of the other.
        """
        if self.refresh_behind_s <= 0:
            return None
        entry = self._cache.get(cache_key)
        if entry is None:
            return None
        now = clock.monotonic()
        if now <= entry.fresh_until + self.refresh_behind_s:
            return entry
        if entry.read_failed_at is not None and now - entry.read_failed_at <= self.refresh_behind_s:
            return entry
        return None

    async def _coalesced_upstream(self, cache_key: str, ttl_seconds: float, kwargs: dict[str, Any]) -> T:
        """Return the answer of the upstream request for ``cache_key``, starting it only if none is running.

        One that ends for want of a share was that of the caller that started it: who joined it asks again, in its own name, if it has
        a share left (our own instance, which a caller without one may still ask, has just given no answer).

        The request runs in its own task, shared by every caller: a caller that is cancelled (a client
        that hangs up) leaves the others waiting for the answer, and the answer is cached even when
        nobody waits for it any more.
        """
        again = False
        while True:
            joined = self._running(cache_key) is not None
            task = self._start_upstream(cache_key, ttl_seconds, kwargs, again)
            try:
                return await asyncio.shield(task)
            except CallerShareError:
                if not joined:
                    raise
                again = True

    def _running(self, cache_key: str) -> Optional["asyncio.Task[T]"]:
        """The upstream request running for ``cache_key``, if any."""
        task = self._inflight.get(cache_key)
        if task is not None and (task.done() or task.get_loop() is not asyncio.get_running_loop()):
            # A leftover of a closed event loop (a test client, a restarted server): never wait for it.
            self._inflight.pop(cache_key, None)
            return None
        return task

    def _start_upstream(self, cache_key: str, ttl_seconds: float, kwargs: dict[str, Any], again: bool = False) -> "asyncio.Task[T]":
        """The task of the upstream request for ``cache_key``: the one running, else a new one.

        A new one counts in the share of the caller it is started for (``reads_a_place``), and ``CallerShareError`` is raised when that
        share is used up. Checked here, before the read and in the context of the caller, so that a refusal is only its own: it is not
        noted on the entry, held for the place or shared with who joins, as the failure of a read is. With an instance of our own
        (``asks_own_instance``) the read starts all the same: the refusal comes only if it is about to ask the public API (``_spend``);
        not ``again``, after a read that met that refusal."""
        loop = asyncio.get_running_loop()
        task = self._running(cache_key)
        if task is None:
            read = self._caller_read(own_instance=self.asks_own_instance and not again)
            context = contextvars.copy_context()
            context.run(_CALLER_READ.set, read)
            task = loop.create_task(self._upstream(cache_key, ttl_seconds, kwargs), context=context)
            if read is not None:
                task.add_done_callback(lambda _done, ended=read: ended.end())
            self._inflight[cache_key] = task
            task.add_done_callback(lambda done, key=cache_key: self._upstream_done(key, done))
        return task

    def _caller_read(self, own_instance: bool) -> Optional[CallerRead]:
        """The read about to start, in the share of its caller; ``None`` when it has none (a read for everyone, or ahead of any
        visitor, or a provider with no budget). ``CallerShareError`` when the share is used up, unless ``own_instance`` may answer."""
        caller = current_caller()
        shares = self.budget.callers
        if not self.reads_a_place or caller is None or shares is None or _READING_AHEAD.get():
            return None
        try:
            return shares.start(caller, self.read_weight, clock.monotonic())
        except CallerShareError:
            if own_instance:
                return shares.start_free_only(caller)
            self._note_caller_refusal()
            raise

    @property
    def asks_own_instance(self) -> bool:
        """Whether a read asks an instance of our own first, outside the budget of the provider (``open_meteo_hosts.py``)."""
        return False

    def _note_caller_refusal(self) -> None:
        metrics.record_provider_caller_refusal(self.provider_id)
        note_refusal()

    def _upstream_done(self, cache_key: str, task: "asyncio.Task[T]") -> None:
        """Forget a finished upstream request, mark its error as retrieved (every waiter may be gone) and note it on the entry held."""
        if self._inflight.get(cache_key) is task:
            del self._inflight[cache_key]
        if not task.cancelled() and task.exception() is not None and not isinstance(task.exception(), CallerShareError):
            entry = self._cache.get(cache_key)
            if entry is not None:
                entry.read_failed_at = clock.monotonic()

    async def _upstream(self, cache_key: str, ttl_seconds: float, kwargs: dict[str, Any]) -> T:
        """Send the upstream request once, record its outcome in the circuit breaker and the cache.

        ``_collect`` receives the entry already cached under this key (``previous``, possibly expired)
        so that a provider that supports it can be asked whether anything changed.
        """
        start_mono = clock.monotonic()
        previous = self._cache.get(cache_key)
        self.reads_total += 1
        try:
            result = await self._collect(self._http_client(), previous=previous, **kwargs)
        except CallerShareError:  # nor a refusal of the budget: it has room for the others
            raise
        except BudgetExhaustedError as exc:
            self.budget_refusals += 1
            if not getattr(exc, "_counted_by_spend", False):
                metrics.record_provider_budget_refusal(self.provider_id)
                metrics.record_provider_error(self.provider_id, "budget")
            raise
        except UseKeptAnswer:  # our own instance was late: not a failure of the provider
            raise
        except Exception as exc:
            self._note_failure(f"{type(exc).__name__}: {exc}", cache_key)
            metrics.record_provider_error(self.provider_id, metrics.classify_provider_error(exc))
            raise
        finally:
            metrics.record_provider_duration(self.provider_id, clock.monotonic() - start_mono)

        elapsed_ms = (clock.monotonic() - start_mono) * 1000.0
        if isinstance(result, Collected):
            lifetime = ttl_seconds if result.fresh_for_s is None else result.fresh_for_s
            self._record_success(elapsed_ms, cache_key, result.value, lifetime, result.validators)
            value = result.value
        else:
            self._record_success(elapsed_ms, cache_key, result, ttl_seconds)
            value = result
        if self.kept is not None:
            await self._keep(cache_key, value)
        return value

    def _http_client(self) -> httpx.AsyncClient:
        """The client of this collector: the one it was given, else one it keeps (``self.connection`` says how it connects).

        Kept so that a burst of requests (the parts of a place, the feeds of a service) reuses its connections, and the client is
        built once: a new client for every request took 11.8 ms against 2.7 ms for a kept one, to the vigie-meteo gateway from
        the container of this API (median of 60 requests, measured on 2026-11-24). A client belongs to the event loop that made
        it: under another loop (a test, a restarted server) a new one is made.
        """
        if self._external_client is not None:
            return self._external_client
        loop = asyncio.get_running_loop()
        if self._client is None or self._client.is_closed or self._client_loop is not loop:
            policy = self.connection
            timeout = self.timeout_seconds
            if policy.connect_timeout_s is not None and not isinstance(timeout, httpx.Timeout):
                timeout = httpx.Timeout(timeout, connect=policy.connect_timeout_s)
            self._client = httpx.AsyncClient(
                timeout=timeout,
                headers={"User-Agent": build_user_agent(), "Accept": "application/json"},
                follow_redirects=True,
                # The limits go to the transport: a client given a transport ignores its own. No limit on the connections open
                # at once, as when every request had a client of its own.
                transport=httpx.AsyncHTTPTransport(
                    retries=policy.connect_retries,
                    limits=httpx.Limits(max_connections=None, max_keepalive_connections=20, keepalive_expiry=policy.keepalive_s),
                ),
            )
            self._client_loop = loop
        return self._client

    async def aclose(self) -> None:
        """Close the client this collector keeps (when the server stops). The next request makes a new one."""
        client, loop = self._client, self._client_loop
        self._client = None
        self._client_loop = None
        if client is not None and loop is asyncio.get_running_loop():
            await client.aclose()

    async def _get(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        params: Optional[Mapping[str, str]] = None,
        headers: Optional[Mapping[str, str]] = None,
        weight: Optional[float] = None,
        follow_redirects: Optional[bool] = None,
        budget: Optional[CallBudget] = None,
    ) -> httpx.Response:
        """Send a GET request to the provider: the only way a collector reaches it.

        The request is counted (calls and weight over 24 hours) when it is sent, whatever its outcome.
        When the call budget is used up it is not sent and ``BudgetExhaustedError`` is raised. ``weight`` is the
        weight of this request in the provider's quota when the provider says it (NASA FIRMS counts a world read as
        several transactions); otherwise ``call_weight`` of the collector gives it from the query parameters.

        A kept connection the provider closed just as the request left (``httpx.RemoteProtocolError``: it read nothing of it)
        is asked once more, on a new connection, and counted again. ``follow_redirects`` replaces the client's for this request, and
        ``budget`` the provider's: for requests that must never use up what the others need.
        """
        counted: Mapping[str, str] = {} if params is None else params
        redirects: Any = httpx.USE_CLIENT_DEFAULT if follow_redirects is None else follow_redirects
        self._spend(counted, weight, budget)
        try:
            return await client.get(url, params=params, headers=headers, follow_redirects=redirects)
        except httpx.RemoteProtocolError:
            self._spend(counted, weight, budget)
            return await client.get(url, params=params, headers=headers, follow_redirects=redirects)

    async def _get_capped(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        max_bytes: int,
        headers: Optional[Mapping[str, str]] = None,
    ) -> httpx.Response:
        """Send a GET request to a host the provider's own feed named, and refuse an answer over ``max_bytes``.

        For the providers that follow addresses taken from a feed (the WMO registry, the CAP documents): the body is read in
        pieces and the read stops at ``max_bytes``, so a host that sends an endless or a huge answer costs no more than that
        in memory, and the body of an error answer (4xx, 5xx) is not read at all. Counted, and asked once more on a closed kept
        connection, like ``_get``. ``ValueError`` when the answer is larger. The returned response holds the decoded body; what
        really came over the network (compressed) is in ``response.extensions["wire_bytes"]``.
        """
        self._spend({})
        try:
            return await self._read_capped(client, url, max_bytes=max_bytes, headers=headers)
        except httpx.RemoteProtocolError:
            self._spend({})
            return await self._read_capped(client, url, max_bytes=max_bytes, headers=headers)

    @staticmethod
    async def _read_capped(
        client: httpx.AsyncClient, url: str, *, max_bytes: int, headers: Optional[Mapping[str, str]]
    ) -> httpx.Response:
        """The request of ``_get_capped``, sent once."""
        async with client.stream("GET", url, headers=headers) as response:
            gone = {n: v for n, v in response.headers.items() if n.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
            if response.status_code >= 400:  # an error page is not read (a feed of the registry answers 404 with 251 KB of HTML)
                return httpx.Response(response.status_code, headers=gone, request=response.request, extensions={"wire_bytes": 0})
            declared = response.headers.get("Content-Length", "")
            if declared.isdigit() and int(declared) > max_bytes and not response.headers.get("Content-Encoding"):
                raise ValueError(f"the answer is {int(declared)} bytes, more than the {max_bytes} allowed")
            chunks: list[bytes] = []
            size = 0
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError(f"the answer is larger than the {max_bytes} bytes allowed")
                chunks.append(chunk)
            kept = {
                name: value
                for name, value in response.headers.items()
                if name.lower() not in ("content-encoding", "content-length", "transfer-encoding")
            }
            return httpx.Response(
                response.status_code,
                headers=kept,
                content=b"".join(chunks),
                request=response.request,
                extensions={"wire_bytes": response.num_bytes_downloaded},
            )

    async def _head(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        headers: Optional[Mapping[str, str]] = None,
    ) -> httpx.Response:
        """Send a HEAD request to the provider: only its headers come back, but it is counted like a GET (and asked once more on
        a closed kept connection, like a GET)."""
        self._spend({})
        try:
            return await client.head(url, headers=headers)
        except httpx.RemoteProtocolError:
            self._spend({})
            return await client.head(url, headers=headers)

    def _spend(self, params: Mapping[str, str], weight: Optional[float] = None, budget: Optional[CallBudget] = None) -> None:
        """Count one request in the usage and the budget of the provider (or in ``budget``), or raise ``BudgetExhaustedError``."""
        if weight is None:
            weight = self.call_weight(params)
        now = clock.monotonic()
        spent = self.budget if budget is None else budget
        read = _CALLER_READ.get()
        if read is not None and read.shares is not spent.callers:
            read = None  # a request in a budget of its own
        if read is not None and read.free_only:
            self._note_caller_refusal()
            raise CallerShareError("the share of one caller (VIGIE_CALLER_SHARE) is used up")
        if not spent.try_spend(weight, now):
            metrics.record_provider_budget_refusal(self.provider_id)
            metrics.record_provider_error(self.provider_id, "budget")
            exc = BudgetExhaustedError(f"{self.provider_id}: a request of weight {weight:g} does not fit in the budget")
            exc._counted_by_spend = True  # type: ignore[attr-defined]
            raise exc
        if read is not None:
            read.charge(weight, now)
        self.usage.add(now, weight)
        self.requests_total += 1
        metrics.record_provider_call(self.provider_id)

    def call_weight(self, params: Mapping[str, str]) -> float:
        """Weight of one upstream request in the quota of the provider: 1.0 unless the provider weights its calls."""
        return 1.0

    @abstractmethod
    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> T | Collected[T]:
        """Provider-specific collection implemented by each concrete collector.

        Returns the value, or ``Collected`` when the provider also tells how long the value stays valid
        or gives validators. ``previous`` (a ``CacheEntry`` or ``None``) is always among the keyword
        arguments.
        """

    def data_updated_utc(self) -> Optional[int]:
        """The newest update time that the answers held in the cache carry themselves (their ``updated_utc``), or ``None``.

        ``cache_age_s`` and ``last_success_utc`` say when **we** last read the provider; this says how old the provider's own
        answer is. A provider that keeps answering ``200`` with a list it stopped updating shows there and nowhere else.
        ``None`` when no cached answer carries such a time (many providers date nothing): it is not "fresh", it is unknown.
        """
        newest: Optional[int] = None
        for entry in self._cache.values():
            stamp = getattr(entry.value, "updated_utc", None)
            if isinstance(stamp, int) and not isinstance(stamp, bool) and (newest is None or stamp > newest):
                newest = stamp
        return newest

    def data_age_s(self) -> Optional[int]:
        """Seconds since ``data_updated_utc`` (never negative), or ``None`` when the held answers carry no time."""
        stamp = self.data_updated_utc()
        return None if stamp is None else max(0, int(clock.wall()) - stamp)

    def get_health(self) -> ProviderHealth:
        """Return the instantaneous health of the collector."""
        newest_age_s: Optional[int] = None
        if self._cache:
            now_mono = clock.monotonic()
            min_age = min(now_mono - entry.stored_at for entry in self._cache.values())
            newest_age_s = max(0, int(min_age))

        healthy = self.circuit_state != CircuitState.OPEN or newest_age_s is not None
        return ProviderHealth(
            provider_id=self.provider_id,
            name=self.name,
            domain=self.domain,
            is_fallback=self.is_fallback,
            healthy=healthy,
            circuit_state=self.circuit_state,
            latency_ms=self.latency_ms,
            consecutive_failures=self.consecutive_failures,
            last_success_utc=self.last_success_utc,
            cache_age_s=newest_age_s,
            data_updated_utc=self.data_updated_utc(),
            data_age_s=self.data_age_s(),
            last_error=self.last_error,
            calls_24h=self.usage.calls(clock.monotonic()),
            weight_24h=self.usage.weight(clock.monotonic()),
            quota=self.budget.status(clock.monotonic()),
            budget_refusals=self.budget_refusals,
            self_hosted=self.self_hosted_use(),
        )

    def self_hosted_use(self) -> Optional[SelfHostedUse]:
        """The counters of the self-hosted Open-Meteo instance since the start, or ``None`` when none was asked."""
        if not self.self_hosted_asked:
            return None
        return SelfHostedUse(
            calls=self.self_hosted_calls,
            late=self.self_hosted_late,
            unreachable=self.self_hosted_unreachable,
            kept_answers=self.kept_answers,
            public_fallbacks=self.public_fallbacks,
            public_fallback_reasons={reason: self.public_fallback_reasons.get(reason, 0) for reason in SELF_HOSTED_FALLBACK_REASONS},
            missing_vars=dict(self.self_hosted_missing_vars),
        )
