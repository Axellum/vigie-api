"""A tsunami message of ``GET /v1/vigilances`` (``source=tsunami``) ends when its hazard ends, also when its answer is served stale.

A threat message of the Pacific centre (PTWC) carries no CAP ``expires``: the centre says, in the text of each one, that the next
message will be issued in one hour, or sooner if the situation warrants, and nothing says when one is over. This API counts each one
for three hours after it was sent (``ACTIVE_FOR_S``, ours, docs/data-sources.md), unless a newer message replaces it or a final one
ends the event. The hazard (``/v1/point``,
``/v1/snapshot``...) already ended there, fresh or stale (#372). The vigilance did not: the rule of the vigilances (``is_active``) ends a
warning at its ``expires`` or ``ends``, and a message with neither stayed listed for as long as the answer was served stale (6 hours).

The vigilance keeps ``expires_utc: null``, the centre's own word: the three hours are not written as if the centre had said them.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from app.collectors.tsunami import ACTIVE_FOR_S, TsunamiCollector, vigilances_of
from tests import storm_samples as S
from tests.helpers import SimClock, make_service
from tests.test_hazards_end_with_their_notice import DownableTsunamiServer
from tests.test_tsunami import PANAMA


def listed(api) -> tuple[list[tuple[str, object]], str]:  # type: ignore[no-untyped-def]
    """The tsunami messages ``source=tsunami`` lists (id, ``expires_utc``), and the status of the source."""
    answer = asyncio.run(api.vigilances.for_tsunami())
    return [(v.id, v.expires_utc) for v in answer.vigilances], answer.coverage[0].status


def test_a_ptwc_message_served_stale_ends_three_hours_after_it_was_sent(tmp_path: Path, sim_clock: SimClock) -> None:
    sim_clock.EPOCH = S.at(PANAMA, "17:00")
    server = DownableTsunamiServer(sim_clock)
    collector = TsunamiCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(server)))
    api = make_service(tmp_path / "tsunami.db", tsunami=collector)

    sim_clock.now = S.at(PANAMA, "18:55") - sim_clock.EPOCH
    fresh, status = listed(api)
    assert status == "ok" and len(fresh) == 1
    message_id, expires = fresh[0]
    assert message_id.startswith("tsunami:PHEB-") and expires is None  # a PTWC threat message: no expiry of its own
    latest_sent = max(a.message.sent_utc or 0 for a in collector.last_state.events[0].alerts)

    server.up = False
    sim_clock.now = latest_sent + ACTIVE_FOR_S - sim_clock.EPOCH
    assert listed(api) == (fresh, "stale")  # its last second, from the stale answer
    sim_clock.advance(1)
    assert listed(api) == ([], "stale")  # over, as its hazard, though the answer is under its 6 h ceiling
    assert asyncio.run(api.collect_hazards_reading()).hazards == []


def test_a_fresh_answer_lists_the_same_messages(tmp_path: Path, sim_clock: SimClock) -> None:
    """While the centres answer, the list is the one the collector read (the messages it kept are all in force)."""
    sim_clock.EPOCH = S.at(PANAMA, "17:00")
    collector = TsunamiCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(DownableTsunamiServer(sim_clock))))
    api = make_service(tmp_path / "tsunami.db", tsunami=collector)
    for label in ("18:03", "18:35", "18:55"):
        sim_clock.now = S.at(PANAMA, label) - sim_clock.EPOCH
        answer = asyncio.run(api.vigilances.for_tsunami())
        read = [v for event in collector.last_state.events for v in vigilances_of(event)]
        assert read and sorted(v.model_dump_json() for v in answer.vigilances) == sorted(v.model_dump_json() for v in read)
