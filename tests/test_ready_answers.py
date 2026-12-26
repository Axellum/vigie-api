"""``GET /v1/snapshot``, ``GET /v1/geojson/hazards`` and ``GET /v1/events`` served from bytes kept ready, with an entity tag and a 304.

USGS answers through its real cache (its ``_collect`` is simulated), so the freshness witness that decides whether an answer still
holds is the real one; the other sources are those of the ``world`` fixture. Nothing reaches the network.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.collectors.base import CollectorUnavailableError
from app.models.schemas import CircuitState, SeverityLevel
from app.services import aggregator as aggregator_module
from app.services.events_cache import EventsAnswers
from app.services.scheduler import BackgroundAlertScheduler
from tests import samples as hazard_samples
from tests.conftest import World
from tests.helpers import SimClock


class Usgs:
    """What the simulated USGS answers, and how often it was asked."""

    def __init__(self) -> None:
        self.asked = 0
        self.magnitude = 5.1


@pytest.fixture()
def usgs(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> Iterator[Usgs]:
    collector = world.aggregator.usgs
    state = Usgs()

    def reset() -> None:
        collector._cache.clear()
        collector.consecutive_failures = 0
        collector.circuit_state = CircuitState.CLOSED
        collector.opened_at_monotonic = None

    async def collect(client: Any, **kwargs: Any) -> list[Any]:
        state.asked += 1
        return [hazard_samples.earthquake("usgs_ca1", SeverityLevel.YELLOW, value=state.magnitude, lat=36.0, lon=-120.0, tsunami=False)]

    reset()
    monkeypatch.delattr(collector, "fetch")  # the real one: the world fixture mocks it
    monkeypatch.setattr(collector, "_collect", collect)
    monkeypatch.setattr(world.aggregator, "ready_answers", EventsAnswers())
    monkeypatch.setattr(world.aggregator, "events_answers", EventsAnswers())
    monkeypatch.setattr(world.aggregator, "_snapshots", {})
    yield state
    reset()


def count_calls(monkeypatch: pytest.MonkeyPatch, owner: Any, name: str) -> list[int]:
    calls: list[int] = []
    original = getattr(owner, name)

    async def counting(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return await original(*args, **kwargs)

    monkeypatch.setattr(owner, name, counting)
    return calls


# ============================================================================
# The snapshot
# ============================================================================


def test_the_snapshot_is_served_again_without_being_made_again(world: World, usgs: Usgs, monkeypatch: pytest.MonkeyPatch) -> None:
    built = count_calls(monkeypatch, world.aggregator, "build_snapshot")
    first = world.client.get("/v1/snapshot")
    assert first.status_code == 200 and first.headers["content-type"] == "application/json"
    assert first.headers["cache-control"] == "public, max-age=60, stale-while-revalidate=120"  # as before
    again = world.client.get("/v1/snapshot")
    assert again.content == first.content and again.headers["etag"] == first.headers["etag"]
    assert built == [1] and usgs.asked == 1
    assert "usgs_ca1" in first.text


def test_the_bytes_are_those_the_model_gave_before(world: World, usgs: Usgs) -> None:
    """The route used to return the model (FastAPI serialized it with its aliases): the bytes say the same thing."""
    body = world.client.get("/v1/snapshot", params={"device_type": "tab5", "compact": "false"}).json()
    from app.models.schemas import DeviceType

    snapshot = world.aggregator.ready_snapshot(DeviceType.TAB5, None, False)
    assert snapshot is not None
    assert body == snapshot.model_dump(mode="json", by_alias=True)


def test_an_etag_sent_back_gets_a_304_without_the_body(world: World, usgs: Usgs) -> None:
    first = world.client.get("/v1/snapshot")
    etag = first.headers["etag"]
    assert etag.startswith('"') and etag.endswith('"') and len(etag) == 34
    not_modified = world.client.get("/v1/snapshot", headers={"If-None-Match": etag})
    assert not_modified.status_code == 304 and not_modified.content == b""
    assert not_modified.headers["etag"] == etag and not_modified.headers["cache-control"] == first.headers["cache-control"]
    assert world.client.get("/v1/snapshot", headers={"If-None-Match": f'"other", W/{etag}'}).status_code == 304  # weak comparison
    assert world.client.get("/v1/snapshot", headers={"If-None-Match": '"other"'}).status_code == 200


def test_a_kept_snapshot_is_made_again_after_its_time_or_a_new_reading(
    world: World, usgs: Usgs, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(aggregator_module, "SNAPSHOT_MAX_AGE_S", 10.0)  # shorter than the cache of USGS
    built = count_calls(monkeypatch, world.aggregator, "build_snapshot")
    world.client.get("/v1/snapshot")
    sim_clock.advance(11)  # its server_utc is too old, although USGS is still fresh
    world.client.get("/v1/snapshot")
    assert len(built) == 2 and usgs.asked == 1
    assert world.aggregator.ready_answers.dropped_by["the server time is old"] == 1
    sim_clock.advance(world.aggregator.usgs.ttl_seconds + 1)
    usgs.magnitude = 6.4
    changed = world.client.get("/v1/snapshot")
    assert len(built) == 3 and usgs.asked == 2 and "6.4" in changed.text


def test_every_set_of_parameters_has_its_own_answer(world: World, usgs: Usgs) -> None:
    compact = world.client.get("/v1/snapshot")
    full = world.client.get("/v1/snapshot", params={"compact": "false"})
    assert compact.headers["etag"] != full.headers["etag"]
    assert len(compact.content) < 16 * 1024


def test_a_request_never_writes_the_snapshot_to_sqlite(world: World, usgs: Usgs, monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[Any] = []
    monkeypatch.setattr(world.aggregator.storage, "save_snapshot", lambda snapshot: saved.append(snapshot))
    world.client.get("/v1/snapshot")
    world.client.get("/v1/snapshot", params={"compact": "false"})
    assert saved == []


async def test_the_scheduler_makes_the_snapshot_and_saves_it_once_per_new_one(
    world: World, usgs: Usgs, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved: list[Any] = []
    monkeypatch.setattr(world.aggregator.storage, "save_snapshot", lambda snapshot: saved.append(snapshot))
    monkeypatch.setattr(world.aggregator.vigilances, "watch", AsyncMock(return_value=[]), raising=False)
    scheduler = BackgroundAlertScheduler(world.aggregator, ws_hub=AsyncMock())
    monkeypatch.setattr(scheduler, "run_vigilance_cycle", AsyncMock(return_value=0))
    result = await scheduler.run_single_cycle()
    assert result["status"] == "ok" and result["total_hazards"] == 1
    assert len(saved) == 1
    await scheduler.run_single_cycle()  # the same answer, still held: not written again
    assert len(saved) == 1
    sim_clock.advance(world.aggregator.usgs.ttl_seconds + 1)
    await scheduler.run_single_cycle()
    assert len(saved) == 2
    built = count_calls(monkeypatch, world.aggregator, "build_snapshot")
    world.client.get("/v1/snapshot")  # the visitor gets the scheduler's bytes
    assert built == []


# ============================================================================
# The GeoJSON and the events
# ============================================================================


def test_the_geojson_is_kept_ready_with_an_etag(world: World, usgs: Usgs, monkeypatch: pytest.MonkeyPatch) -> None:
    built = count_calls(monkeypatch, world.aggregator, "build_geojson_feature_collection")
    first = world.client.get("/v1/geojson/hazards")
    assert first.status_code == 200 and first.headers["cache-control"] == "public, max-age=60, stale-while-revalidate=120"
    body = first.json()
    assert body["type"] == "FeatureCollection" and [f["id"] for f in body["features"]] == ["usgs_ca1"]
    assert world.client.get("/v1/geojson/hazards").content == first.content and built == [1]
    assert world.client.get("/v1/geojson/hazards", headers={"If-None-Match": first.headers["etag"]}).status_code == 304


async def test_the_geojson_matches_its_model(world: World, usgs: Usgs, monkeypatch: pytest.MonkeyPatch) -> None:
    # The answer and the model are built a moment apart, each with its `generated_utc`: the aggregator's clock is held, so that a
    # second turning between the two builds (seen once in the CI, 1797664672 against 1797664673) does not make them differ.
    monkeypatch.setattr(aggregator_module, "time", SimpleNamespace(time=lambda: 1_797_664_672.0))
    body = json.loads(world.client.get("/v1/geojson/hazards").content)
    model = await world.aggregator.build_geojson_feature_collection()
    assert body == model.model_dump(mode="json", by_alias=True)


def test_the_events_have_an_etag_and_a_304(world: World, usgs: Usgs, monkeypatch: pytest.MonkeyPatch) -> None:
    # The sources the world does not simulate fail in the same words at each read. Unreachable here, what they say depends on the
    # failures the earlier tests left: a breaker that opens between the two reads changes the answer, and its tag with it.
    down = AsyncMock(side_effect=CollectorUnavailableError("not in this test"))
    sources = world.aggregator
    for source, read in (
        (sources.dwd, "fetch_status"),
        (sources.eccc, "fetch_alerts"),
        (sources.metservice, "fetch_feed"),
        (sources.vigicrues, "fetch_flow"),
        (sources.swic, "fetch_source"),
        (sources.smhi, "fetch_warnings"),
        (sources.geosphere, "fetch_warnings"),
    ):
        monkeypatch.setattr(source, read, down)
    monkeypatch.setattr(sources.vigilances, "swic_registry", None)
    first = world.client.get("/v1/events")
    assert first.status_code == 200 and "etag" in first.headers
    assert world.client.get("/v1/events", headers={"If-None-Match": first.headers["etag"]}).status_code == 304
    assert "cache-control" not in first.headers  # unchanged: the events set none


# ============================================================================
# Kept ready by the scheduler
# ============================================================================


async def test_the_answers_asked_within_a_day_are_worked_out_again_before_the_next_visitor(
    world: World, usgs: Usgs, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.client.get("/v1/geojson/hazards")
    world.client.get("/v1/snapshot", params={"device_type": "tab5"})
    assert await world.aggregator.warm_ready_answers() == 0  # both still hold: nothing to do
    sim_clock.advance(world.aggregator.usgs.ttl_seconds + 1)
    usgs.magnitude = 6.4
    assert await world.aggregator.warm_ready_answers() == 2
    assert usgs.asked == 2  # one read of the source for both answers
    built = count_calls(monkeypatch, world.aggregator, "build_geojson_feature_collection")
    assert "6.4" in world.client.get("/v1/geojson/hazards").text and built == []  # the visitor waits for nothing
    sim_clock.advance(86400)
    assert await world.aggregator.warm_ready_answers() == 0  # nobody asked for a day: not made any more


async def test_an_answer_that_fails_to_be_worked_out_is_left_to_the_next_visitor(
    world: World, usgs: Usgs, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.client.get("/v1/geojson/hazards")
    sim_clock.advance(world.aggregator.usgs.ttl_seconds + 1)
    monkeypatch.setattr(world.aggregator, "build_geojson_feature_collection", AsyncMock(side_effect=RuntimeError("broken")))
    assert await world.aggregator.ready_answers.warm() == 0


def test_health_counts_the_ready_answers(world: World, usgs: Usgs) -> None:
    world.client.get("/v1/snapshot")
    world.client.get("/v1/snapshot")
    health = world.client.get("/v1/health").json()["ready_answers"]
    assert health["kept"] == 1 and health["hits"] == 1 and health["misses"] == 1 and health["warmed"] == 0
