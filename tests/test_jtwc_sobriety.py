"""What the Joint Typhoon Warning Center costs in requests and bytes over one simulated day (``tests/simulation.py``, as ``test_storm_sobriety.py``).

The scheduler of the application runs with its period of 90 seconds, the clock is simulated, and every request the JTWC would receive is
counted. The answers are the recordings (``tests/fixtures/jtwc``): the feed with no storm (2,378 bytes, sent with an ETag, answered
``304`` with a head of 678 bytes to the request that sends it back) and the feed of 2026-10-28 with its two warning texts. The figures
in ``docs/data-sources.md`` are these.

The JTWC publishes no rate limit (its pages say nothing of one, read 2026-12-01: **not verified** that none exists), so there is no budget to
hold to: the proof is that the number of requests is bounded by the lifetime of the cache entry, whatever the number of clients, and that a
request that finds nothing new costs a ``304``.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from tests import storm_samples as S
from tests.helpers import SimClock
from tests.simulation import DAY_S, JTWC_304_HEAD_BYTES, SCHEDULER_PERIOD_S, Scenario, Simulation

JTWC_DIR = Path(__file__).resolve().parent / "fixtures" / "jtwc"
NO_CLIENT = Scenario(clients=0, points=50)
JTWC = "jtwc_storms"
WARNING_EVERY_S = 6 * 3600  # the JTWC issues a warning every six hours


def day_of(sim_clock: SimClock, start: float) -> Simulation:
    sim_clock.EPOCH = start
    return Simulation(sim_clock, NO_CLIENT)


def feed_at(warning: int) -> bytes:
    """The feed of 2026-10-28 with the warning of In-fa renumbered (the same real file, the number changed by hand)."""
    return re.sub(rb"(\(In-fa\) Warning #)\d+", rb"\g<1>" + str(warning).encode(), (JTWC_DIR / "jtwc_2026-10-28_nwpac_nio.rss").read_bytes())


def text_at(warning: int) -> bytes:
    return (JTWC_DIR / "wp3026web.txt").read_bytes().replace(b"WARNING NR 020", f"WARNING NR {warning:03d}".encode())


@pytest.mark.asyncio
async def test_a_quiet_day_costs_one_conditional_request_every_ten_minutes_and_a_half(sim_clock: SimClock) -> None:
    simulation = day_of(sim_clock, S.at("2026-12-01", "00:00"))
    result = await simulation.run()
    up = simulation.upstream
    assert result.failures == 0 and result.scheduler_cycles == DAY_S // SCHEDULER_PERIOD_S

    # 600 s of cache looked at every 90 s: a look every 630 s (the seventh look of the scheduler). The feed with no storm is 2,378 bytes.
    looks = up.calls[JTWC]
    assert looks == len(range(0, DAY_S, 630)) == 138
    assert up.not_modified[JTWC] == looks - 1
    feed = (JTWC_DIR / "jtwc_2026-12-01_no_storm.rss").read_bytes()
    assert up.bytes[JTWC] == len(feed) + (looks - 1) * JTWC_304_HEAD_BYTES  # the feed once, then heads of 678 bytes
    print(f"\na quiet day: jtwc {looks} requests ({up.not_modified[JTWC]} of them 304), {up.bytes[JTWC] / 1000:.0f} kB")
    assert up.bytes[JTWC] < 100_000
    assert simulation.aggregator.jtwc.last_state.storms == ()
    assert simulation.aggregator.jtwc.get_health().consecutive_failures == 0


@pytest.mark.asyncio
async def test_a_day_with_two_storms_reads_each_text_once_and_the_rest_is_304s(sim_clock: SimClock) -> None:
    """In-fa with a new warning every six hours (four changes after the one the day starts with), Arnab on its final warning."""
    simulation = day_of(sim_clock, S.at("2026-10-28", "00:00"))
    up = simulation.upstream
    up.record_urls = True
    up.bodies[JTWC] = feed_at(20)
    up.jtwc_texts["wp3026web.txt"] = text_at(20)

    def publish(warning: int) -> Callable[[], Awaitable[None]]:
        async def go() -> None:
            up.bodies[JTWC] = feed_at(warning)
            up.jtwc_texts["wp3026web.txt"] = text_at(warning)

        return go

    result = await simulation.run(extra={WARNING_EVERY_S * (k + 1) - 1: [publish(21 + k)] for k in range(3)})
    assert result.failures == 0

    texts = [url for source, url in up.requests if source == JTWC and url.endswith("web.txt")]
    assert sorted(texts) == sorted(
        ["https://www.metoc.navy.mil/jtwc/products/io0226web.txt"] + ["https://www.metoc.navy.mil/jtwc/products/wp3026web.txt"] * 4
    )  # Arnab's once, In-fa's once per warning (the day's first and three more), and not one of them twice
    assert not any("ep2226" in url for _, url in up.requests)  # the eastern Pacific storm of the feed is the NHC's: never asked for
    feeds = 4  # the feed itself is read in full when it changes: the first time, and at each warning
    looks = up.calls[JTWC] - len(texts)
    assert looks == 138 and up.not_modified[JTWC] == looks - feeds
    text_bytes = len((JTWC_DIR / "io0226web.txt").read_bytes()) + sum(len(text_at(n)) for n in (20, 21, 22, 23))
    feed_bytes = sum(len(feed_at(n)) for n in (20, 21, 22, 23))
    assert up.bytes[JTWC] == text_bytes + feed_bytes + up.not_modified[JTWC] * JTWC_304_HEAD_BYTES
    print(
        f"\na day with two storms (4 warnings of one): jtwc {up.calls[JTWC]} requests: {len(texts)} texts ({text_bytes / 1000:.0f} kB), "
        f"{feeds} readings of the feed ({feed_bytes / 1000:.0f} kB), {up.not_modified[JTWC]} 304s; {up.bytes[JTWC] / 1000:.0f} kB in all"
    )
    assert up.bytes[JTWC] < 200_000
    health = simulation.aggregator.jtwc.get_health()
    assert health.consecutive_failures == 0
    assert [s.warning for s in simulation.aggregator.jtwc.last_state.storms if s.name == "In-fa"] == ["023"]
