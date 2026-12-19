"""Why a collector cache read missed (``vigie_api_provider_cache_misses_total{provider, reason}``).

``vigie_api_provider_cache_requests_total{outcome="miss"}`` counts every read that was neither a hit nor a stale answer, and
says nothing of the cause. The reason is one of ``cold`` (the key was not held and was not dropped while it was fresh),
``ttl_expired`` (held, but its lifetime is over), ``evicted_before_ttl`` (dropped by the cap of the cache while it was still fresh,
then asked again) and ``forced`` (the caller asked for a refresh whatever the cache held). Each miss counts one reason, so the
reasons add up to the misses.

The cache keys of the collectors are places: none of them may reach the exposition.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from prometheus_client.parser import text_string_to_metric_families

from app import metrics
from app.collectors.base import BaseCollector, CollectorUnavailableError
from tests.helpers import SimClock

REASONS = ("cold", "ttl_expired", "evicted_before_ttl", "forced")
TTL_S = 60


class _Collector(BaseCollector[dict[str, Any]]):
    def __init__(self, provider_id: str, max_entries: int = 4096) -> None:
        super().__init__(provider_id=provider_id, name="Miss reason test", domain="weather", ttl_seconds=TTL_S)
        self.cache_max_entries = max_entries
        self.fails = False
        self.reads = 0

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> dict[str, Any]:
        self.reads += 1
        await asyncio.sleep(0)  # an answer takes a turn of the event loop, so that concurrent reads overlap
        if self.fails:
            raise RuntimeError("provider down")
        return {"ok": True}


def _sample(name: str, **labels: str) -> float:
    return metrics.REGISTRY.get_sample_value(name, labels) or 0.0


def _misses(provider: str) -> dict[str, int]:
    """The misses of one provider by reason (a reason never counted reads 0)."""
    return {reason: int(_sample("vigie_api_provider_cache_misses_total", provider=provider, reason=reason)) for reason in REASONS}


def _outcome(provider: str, outcome: str) -> int:
    return int(_sample("vigie_api_provider_cache_requests_total", provider=provider, outcome=outcome))


def _only(counts: dict[str, int], **expected: int) -> None:
    """``counts`` is ``expected`` for the reasons named and zero for the others."""
    assert counts == {reason: expected.get(reason, 0) for reason in REASONS}


async def test_a_key_never_seen_is_a_cold_miss(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_cold")
    await collector.fetch("a")
    _only(_misses("miss_reason_cold"), cold=1)
    assert _outcome("miss_reason_cold", "miss") == 1  # the counter that was there keeps its meaning


async def test_a_key_held_past_its_lifetime_is_a_ttl_expired_miss(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_ttl")
    await collector.fetch("a")
    sim_clock.advance(TTL_S - 1)
    await collector.fetch("a")  # still fresh: a hit, no reason
    sim_clock.advance(2)
    await collector.fetch("a")  # now past its lifetime
    _only(_misses("miss_reason_ttl"), cold=1, ttl_expired=1)
    assert _outcome("miss_reason_ttl", "hit") == 1
    assert _outcome("miss_reason_ttl", "miss") == 2


async def test_a_key_dropped_by_the_cap_while_fresh_and_asked_again_is_an_evicted_before_ttl_miss(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_evicted", max_entries=2)
    for key in ("a", "b", "c"):  # the third read drops "a" while it has about a minute of lifetime left
        await collector.fetch(key)
        sim_clock.advance(1)
    assert "a" not in collector._cache
    await collector.fetch("a")
    _only(_misses("miss_reason_evicted"), cold=3, evicted_before_ttl=1)
    assert _outcome("miss_reason_evicted", "miss") == 4


async def test_a_key_dropped_while_fresh_and_asked_after_its_lifetime_is_cold_not_evicted(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_late", max_entries=2)
    for key in ("a", "b", "c"):
        await collector.fetch(key)
    sim_clock.advance(TTL_S + 1)  # "a" would have expired by now: the cap cost nothing
    await collector.fetch("a")
    _only(_misses("miss_reason_late"), cold=4)


async def test_a_key_dropped_after_its_lifetime_is_not_remembered(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_expired_drop", max_entries=2)
    await collector.fetch("a")
    sim_clock.advance(TTL_S + 1)  # "a" is expired, and the oldest refreshed: it is the one dropped
    await collector.fetch("b")
    await collector.fetch("c")
    assert "a" not in collector._cache
    assert "a" not in collector._evicted_fresh
    await collector.fetch("a")
    _only(_misses("miss_reason_expired_drop"), cold=4)


async def test_a_key_refreshed_after_its_drop_is_forgotten_by_the_ring(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_refreshed", max_entries=2)
    for key in ("a", "b", "c"):
        await collector.fetch(key)
    assert "a" in collector._evicted_fresh
    await collector.fetch("a")  # read again and stored again: nothing is owed to the eviction any more
    assert "a" not in collector._evicted_fresh
    sim_clock.advance(TTL_S + 1)
    await collector.fetch("a")
    _only(_misses("miss_reason_refreshed"), cold=3, evicted_before_ttl=1, ttl_expired=1)


async def test_a_refresh_the_caller_asked_for_is_a_forced_miss(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_forced")
    await collector.fetch("a")
    await collector.fetch("a", force_refresh=True)  # the entry is fresh: the cache was not what decided
    _only(_misses("miss_reason_forced"), cold=1, forced=1)
    assert _outcome("miss_reason_forced", "miss") == 2


async def test_readers_that_wait_for_the_same_request_each_count_the_reason_it_had_when_they_came(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_crowd", max_entries=2)
    for key in ("a", "b", "c"):
        await collector.fetch(key)
    reads_before = collector.reads
    await asyncio.gather(*(collector.fetch("a") for _ in range(3)))
    assert collector.reads == reads_before + 1  # one request for the three readers (coalesced)
    _only(_misses("miss_reason_crowd"), cold=3, evicted_before_ttl=3)
    assert _outcome("miss_reason_crowd", "miss") == 6


async def test_the_reasons_add_up_to_the_misses_on_every_path_that_counts_one(sim_clock: SimClock) -> None:
    provider = "miss_reason_paths"
    collector = _Collector(provider, max_entries=2)
    # A miss answered by a request, one answered by the stale copy (counted stale, no reason), one that fails with nothing to serve
    await collector.fetch("a")
    sim_clock.advance(TTL_S + 1)
    collector.fails = True
    assert (await collector.fetch_ex("a")).stale is True
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch("never-held")
    collector.fails = False
    # ``cache_only``: nothing held, and a held copy past its lifetime that may not be served stale
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch("not-here", cache_only=True)
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch("a", cache_only=True, allow_stale_on_error=False)
    # Circuit open, nothing to serve
    collector.fails = True
    collector.consecutive_failures = collector.failure_threshold
    collector._record_failure("provider down")
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch("other-never-held")
    assert (await collector.fetch_ex("a")).stale is True
    assert sum(_misses(provider).values()) == _outcome(provider, "miss")
    assert _outcome(provider, "stale") == 2  # a copy past its lifetime that stands in for the provider is stale, it has no reason
    # cold: "a", "never-held", "not-here", "other-never-held"; ttl_expired: the ``cache_only`` read of "a" that may not be served stale
    _only(_misses(provider), cold=4, ttl_expired=1)


async def test_the_ring_of_dropped_keys_stays_within_the_cap_of_the_cache(sim_clock: SimClock) -> None:
    collector = _Collector("miss_reason_bound", max_entries=3)
    for index in range(60):
        await collector.fetch(f"key-{index}")  # each read drops one fresh key
    assert len(collector._cache) == 3
    assert len(collector._evicted_fresh) <= 3
    sim_clock.advance(TTL_S + 1)  # everything the ring holds is past its lifetime: a read purges it
    await collector.fetch("one-more")
    assert len(collector._evicted_fresh) <= 1


def _exposition_texts(payload: str) -> list[str]:
    """Every piece of text of an exposition: the name and help of each family, and the name, label names and label values of
    each sample. The values of the samples are left out: they are numbers, and a cache key is text."""
    texts: list[str] = []
    for family in text_string_to_metric_families(payload):
        texts += [family.name, family.documentation]
        for sample in family.samples:
            texts += [sample.name, *sample.labels.keys(), *sample.labels.values()]
    return texts


async def test_no_cache_key_reaches_the_exposition(sim_clock: SimClock) -> None:
    """A key can only reach the exposition as text (a name, a help line, a label), so that is all that is searched.

    A search for its digits over the whole page also read the values of every other series in the registry, and failed by
    chance on a runner whose ``process_cpu_seconds_total`` was ``32.35``.
    """
    provider = "miss_reason_zero_pii"
    keys = ("48.85,2.35", "45.76,4.84")
    collector = _Collector(provider, max_entries=1)
    for key in keys:
        await collector.fetch(key)
    await collector.fetch(keys[0])  # dropped by the cap while fresh, then asked again: the ring of dropped keys held it
    payload = metrics.generate_latest(metrics.REGISTRY).decode("utf-8")
    written = {
        sample.labels["reason"]: sample.value
        for family in text_string_to_metric_families(payload)
        for sample in family.samples
        if sample.name == "vigie_api_provider_cache_misses_total" and sample.labels.get("provider") == provider
    }
    assert (written.get("cold"), written.get("evicted_before_ttl")) == (2.0, 1.0)  # the page that is searched holds them
    places = {part for key in keys for part in (key, *key.split(","))}
    for text in _exposition_texts(payload):
        for place in places:
            assert place not in text, f"the cache key part {place!r} reached the exposition in {text!r}"


def test_the_counter_exists_for_every_reason_of_a_collector_before_it_misses() -> None:
    """A series that does not exist yet reads as absent, not as zero: the scrape makes each one appear."""
    collector = _Collector("miss_reason_preinitialised")
    metrics._sync_collectors([collector])
    payload = metrics.generate_latest(metrics.REGISTRY).decode("utf-8")
    for reason in REASONS:
        assert f'vigie_api_provider_cache_misses_total{{provider="miss_reason_preinitialised",reason="{reason}"}} 0.0' in payload


def test_the_exposition_names_a_reason_for_the_collectors_of_the_application(world: Any) -> None:
    payload = world.client.get("/internal/metrics").text
    assert 'vigie_api_provider_cache_misses_total{provider="open_meteo_hd",reason="evicted_before_ttl"}' in payload
