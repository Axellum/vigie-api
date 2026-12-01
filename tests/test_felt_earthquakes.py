"""The felt earthquakes around the Mediterranean (ADR 0076): a second EMSC request, magnitude 3 and above, last 24 hours, in a box.

The answers are real ones of SeismicPortal (``tests/fixtures/emsc``): one day (5 events, 2,780 bytes) and one week (43 events). Nothing
here reaches the network. The second half of the file is the parity of every consumer of the earthquake hazards: what an earthquake of
magnitude 3 to 4.5 does there, set against what a green earthquake of 4.5 to 5 already does.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from app.collectors.base import CircuitState
from app.collectors.seismic import (
    REGIONAL_BOX,
    REGIONAL_LIMIT,
    EMSCCollector,
    EMSCRegionalCollector,
    emsc_regional_enabled_from_env,
    emsc_regional_min_magnitude_from_env,
)
from app.models.schemas import HazardAlert, SeverityLevel
from app.services.earthquakes import FEEDS_MIN_MAGNITUDE, is_felt_only
from app.services.geodesy import deduplicate_hazards
from app.services.scheduler import detect_new_or_upgraded_hazards
from tests import samples
from tests.conftest import World
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "emsc"
DAY = json.loads((FIXTURES / "regional_day_2026-12-01.json").read_text(encoding="utf-8"))
WEEK = json.loads((FIXTURES / "regional_week_2026-11-24.json").read_text(encoding="utf-8"))
HOUR = 3600


def felt(*, mag: float = 3.2, unid: str = "20261201_0000999", lat: float = 38.0, lon: float = 24.0, age_s: int = 600, now: float | None = None) -> HazardAlert:
    """An earthquake of the regional request, as the collector builds it."""
    when = int((time.time() if now is None else now) - age_s)
    stamp = datetime.fromtimestamp(when, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.00Z")
    payload = {"features": [{"geometry": {"coordinates": [lon, lat, -10.0]}, "properties": {"unid": unid, "mag": mag, "magtype": "ml", "time": stamp, "flynn_region": "AEGEAN SEA"}}]}
    (hazard,) = EMSCCollector.parse_geojson(payload)
    return hazard


# ============================================================================
# 1. The request
# ============================================================================


@pytest.mark.asyncio
async def test_the_request_is_the_box_the_magnitude_the_last_day_newest_first(sim_clock: SimClock) -> None:
    provider = Provider(DAY)
    collector = EMSCRegionalCollector(http_client=provider.client())
    await collector.fetch()
    assert provider.count == 1
    request = provider.requests[0]
    assert request.url.host == "www.seismicportal.eu" and request.url.path == "/fdsnws/event/1/query"
    started = datetime.fromtimestamp(sim_clock.time() - 24 * HOUR, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    assert provider.query() == {
        "minlatitude": "27",
        "maxlatitude": "52",
        "minlongitude": "-12",
        "maxlongitude": "46",
        "minmagnitude": "3.0",
        "starttime": started,
        "orderby": "time",
        "limit": "200",
        "format": "json",
    }
    assert REGIONAL_LIMIT == 200 and REGIONAL_BOX["minlatitude"] == "27"


@pytest.mark.asyncio
async def test_the_window_moves_with_the_clock_and_the_answer_is_kept_five_minutes(sim_clock: SimClock) -> None:
    provider = Provider(DAY)
    collector = EMSCRegionalCollector(http_client=provider.client())
    assert collector.provider_id == "emsc_regional" and collector.ttl_seconds == 300
    await collector.fetch()
    sim_clock.advance(299.0)
    await collector.fetch()
    assert provider.count == 1  # a request every five minutes at most, whatever the load
    sim_clock.advance(2.0)
    await collector.fetch()
    assert provider.count == 2
    assert provider.query(1)["starttime"] > provider.query(0)["starttime"]


@pytest.mark.asyncio
async def test_a_smaller_magnitude_is_asked_as_given() -> None:
    provider = Provider(DAY)
    await EMSCRegionalCollector(http_client=provider.client(), min_magnitude=2.5).fetch()
    assert provider.query()["minmagnitude"] == "2.5"


# ============================================================================
# 2. The recorded answers
# ============================================================================


def test_one_recorded_day_is_five_green_earthquakes_with_the_sources_words() -> None:
    hazards = EMSCCollector.parse_geojson(DAY)
    assert len(hazards) == 5
    assert [h.value_primary for h in hazards] == [3.0, 3.3, 3.8, 3.2, 3.5]
    first = hazards[0]
    assert first.id == "emsc_20261201_0000002" and first.title == "M 3.0 - AEGEAN SEA" and first.sources == ["EMSC"]
    assert first.value_unit == "ml" and first.depth_km == 21.6 and first.tsunami_warning is False
    assert first.timestamp_utc == int(datetime(2026, 12, 1, 0, 27, 8, tzinfo=timezone.utc).timestamp())
    assert {h.severity for h in hazards} == {SeverityLevel.GREEN} and all(is_felt_only(h) for h in hazards)


def test_one_recorded_week_is_in_the_box_and_green() -> None:
    hazards = EMSCCollector.parse_geojson(WEEK)
    assert len(hazards) == WEEK["metadata"]["count"] == 43
    assert all(27 <= h.lat <= 52 and -12 <= h.lon <= 46 for h in hazards)
    assert all(3.0 <= (h.value_primary or 0) < 5.0 for h in hazards) and {h.severity for h in hazards} == {SeverityLevel.GREEN}
    assert len({h.id for h in hazards}) == 43
    assert sum(1 for h in hazards if not is_felt_only(h)) == 1  # the one of 4.6: the world request lists it too


def test_the_week_fits_the_limit_many_times_over() -> None:
    assert max(len([f for f in WEEK["features"] if f["properties"]["time"].startswith(day)]) for day in {f["properties"]["time"][:10] for f in WEEK["features"]}) * 20 < REGIONAL_LIMIT


# ============================================================================
# 3. One event, one hazard
# ============================================================================


def test_an_event_both_emsc_requests_list_is_one_hazard() -> None:
    world_list = [h for h in EMSCCollector.parse_geojson(WEEK) if (h.value_primary or 0) >= 4.5]  # what `minmag=4.5` returns of those days
    regional = EMSCCollector.parse_geojson(WEEK)
    assert [h.id for h in world_list] == ["emsc_20261124_0000213"]
    merged = deduplicate_hazards([*world_list, *regional])
    assert len(merged) == 43 and len({h.id for h in merged}) == 43
    assert [h for h in merged if h.id == "emsc_20261124_0000213"][0].sources == ["EMSC"]


def test_an_event_of_usgs_and_emsc_is_still_one_hazard_with_both_sources() -> None:
    (emsc,) = [h for h in EMSCCollector.parse_geojson(WEEK) if h.id == "emsc_20261124_0000213"]
    usgs = samples.earthquake("usgs_us7000zzzz", severity=SeverityLevel.GREEN, source="USGS", value=4.7, lat=emsc.lat + 0.02, lon=emsc.lon, timestamp=emsc.timestamp_utc + 20, tsunami=False)
    merged = deduplicate_hazards([usgs, emsc, *EMSCCollector.parse_geojson(WEEK)])
    assert len(merged) == 43
    (one,) = [h for h in merged if h.id == "usgs_us7000zzzz"]
    assert one.sources == ["USGS", "EMSC"] and one.value_primary == 4.7 and not any(h.id == "emsc_20261124_0000213" for h in merged)


def test_two_aftershocks_of_one_source_are_two_earthquakes_each_with_its_own_magnitude() -> None:
    now = 1_792_000_000.0
    a, b = felt(mag=3.0, unid="u1", now=now, age_s=100), felt(mag=3.6, unid="u2", lat=38.02, now=now, age_s=60)
    merged = deduplicate_hazards([a, b])
    assert sorted(h.value_primary for h in merged) == [3.0, 3.6] and {h.title for h in merged} == {"M 3.0 - AEGEAN SEA", "M 3.6 - AEGEAN SEA"}


def test_a_small_aftershock_does_not_change_the_earthquake_of_another_source() -> None:
    now = 1_792_000_000.0
    main = samples.earthquake("usgs_main", severity=SeverityLevel.YELLOW, source="USGS", value=5.2, lat=38.0, lon=24.0, timestamp=int(now) - 60, tsunami=False)
    after = felt(mag=3.1, unid="u9", now=now, age_s=50)
    (one,) = deduplicate_hazards([main, after])  # within two minutes and 100 km of another source: the same event, as before this request
    assert one.id == "usgs_main" and one.value_primary == 5.2 and one.severity == SeverityLevel.YELLOW


# ============================================================================
# 4. The setting
# ============================================================================


@pytest.mark.parametrize(("value", "enabled"), [(None, True), ("", True), ("1", True), ("yes", True), ("0", False), ("false", False), ("NO", False), (" off ", False)])
def test_the_switch(monkeypatch: pytest.MonkeyPatch, value: str | None, enabled: bool) -> None:
    if value is None:
        monkeypatch.delenv("VIGIE_ENABLE_EMSC_REGIONAL", raising=False)
    else:
        monkeypatch.setenv("VIGIE_ENABLE_EMSC_REGIONAL", value)
    assert emsc_regional_enabled_from_env() is enabled


@pytest.mark.parametrize(("value", "magnitude"), [(None, 3.0), ("", 3.0), ("3.5", 3.5), ("2", 2.0), ("4.5", 4.5), ("1.0", 3.0), ("6", 3.0), ("lots", 3.0), ("nan", 3.0)])
def test_the_minimum_magnitude(monkeypatch: pytest.MonkeyPatch, value: str | None, magnitude: float) -> None:
    if value is None:
        monkeypatch.delenv("VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE", raising=False)
    else:
        monkeypatch.setenv("VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE", value)
    assert emsc_regional_min_magnitude_from_env() == magnitude
    assert EMSCRegionalCollector(http_client=Provider(DAY).client()).min_magnitude == magnitude


def test_a_service_without_the_felt_earthquakes_neither_lists_nor_asks_them(tmp_path: Path) -> None:
    service = make_service(tmp_path / "off.db", emsc_regional_enabled=False)
    service.emsc_regional.fetch = AsyncMock(side_effect=AssertionError("EMSC regional must not be asked"))  # type: ignore[method-assign]
    assert service.emsc_regional not in service.hazard_collectors() and service.emsc_regional not in service.get_all_collectors()
    assert "emsc_regional" not in {p.provider_id for p in service.get_providers_health()}
    assert [d["provider_id"] for d in service.disabled_sources() if d["provider_id"] == "emsc_regional"] == ["emsc_regional"]
    assert [c.provider_id for c in service.hazard_collectors()][:2] == ["usgs_eq", "emsc_seismic"]


def test_the_felt_earthquakes_are_on_by_default_and_come_after_the_world_request(world: World) -> None:
    ids = [c.provider_id for c in world.aggregator.hazard_collectors()]
    assert ids[:3] == ["usgs_eq", "emsc_seismic", "emsc_regional"] and "emsc_regional" in {p.provider_id for p in world.aggregator.get_providers_health()}


# ============================================================================
# 5. The consumers: what a magnitude 3 does, against a green 4.5 to 5
# ============================================================================


GREEN_M47 = samples.earthquake("emsc_world_47", severity=SeverityLevel.GREEN, source="EMSC", value=4.7, lat=36.1, lon=5.6, timestamp=int(time.time()) - 900, tsunami=False)


def listed(world: World, monkeypatch: pytest.MonkeyPatch, regional: list[HazardAlert], usgs: list[HazardAlert] | None = None, emsc: list[HazardAlert] | None = None) -> None:
    for collector, hazards in ((world.aggregator.usgs, usgs), (world.aggregator.emsc, emsc), (world.aggregator.emsc_regional, regional)):
        monkeypatch.setattr(collector, "fetch", AsyncMock(return_value=hazards or []))
    for collector in world.aggregator.hazard_collectors():
        collector.consecutive_failures = 0
        collector.circuit_state = CircuitState.CLOSED


def test_the_alert_push_is_for_the_earthquakes_the_world_feeds_list_only() -> None:
    small, green = felt(mag=3.2, unid="s1"), GREEN_M47
    assert detect_new_or_upgraded_hazards({}, [small, green]) == [green]  # a green 4.7 is pushed as before, a 3.2 is shown and never pushed
    assert detect_new_or_upgraded_hazards({small.id: small}, [small.model_copy(update={"value_primary": 3.9})]) == []  # its magnitude is revised: no push
    grown = small.model_copy(update={"value_primary": 4.6})  # it grew past the world feeds: now it is an earthquake like the others
    assert detect_new_or_upgraded_hazards({small.id: small}, [grown]) == [grown]
    assert detect_new_or_upgraded_hazards({}, [samples.earthquake("usgs_x", severity=SeverityLevel.YELLOW, value=5.1, tsunami=False)]) != []


def test_the_cap_feed_keeps_to_the_world_feeds(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    listed(world, monkeypatch, [felt(mag=3.4, unid="c1")], emsc=[GREEN_M47])
    alerts = world.client.get("/v1/cap/alerts").json()["alerts"]
    assert any("4.7" in json.dumps(a) for a in alerts) and not any("3.4" in json.dumps(a) for a in alerts)


def test_the_map_and_the_events_show_them_as_green_and_light(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    listed(world, monkeypatch, [felt(mag=3.4, unid="m1", lat=38.0, lon=24.0)], emsc=[GREEN_M47])
    features = world.client.get("/v1/geojson/hazards").json()["features"]
    assert {f["id"] for f in features} >= {"emsc_m1", "emsc_world_47"}
    small = next(f for f in features if f["id"] == "emsc_m1")
    assert small["properties"]["severity"] == "GREEN" and small["properties"]["sources"] == ["EMSC"]
    events = world.client.get("/v1/events", params={"families": "earthquake"}).json()
    assert {e["level"] for e in events["events"]} == {"GREEN"} and {e["impact"] for e in events["events"]} == {5}  # the impact of any green earthquake
    assert world.client.get("/v1/events", params={"min_impact": 60}).json()["events"] == []  # not a world-view event, like a green 4.7


def test_a_felt_earthquake_changes_no_level_and_no_count(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    listed(world, monkeypatch, [felt(mag=3.4, unid="l1", lat=47.75, lon=-3.36, age_s=60)])
    snapshot = world.client.get("/v1/snapshot").json()
    status = snapshot["global_status"]
    assert status["max_severity"] == "GREEN" and status["active_red_count"] == status["active_orange_count"] == status["active_yellow_count"] == 0
    assert [h["id"] for h in snapshot["hazards"]] == ["emsc_l1"] and status["hazard_sources_ok"] == status["hazard_sources_total"] == 8
    point = world.client.get("/v1/point", params={"lat": 47.75, "lon": -3.36, "radius_km": 100}).json()
    assert [h["id"] for h in point["nearby_hazards"]] == ["emsc_l1"] and point["local_alert_level"] == "GREEN"


def test_the_snapshot_puts_the_felt_ones_after_the_world_ones(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    listed(world, monkeypatch, [felt(mag=3.9, unid="o1")], emsc=[GREEN_M47])
    ids = [h["id"] for h in world.client.get("/v1/snapshot").json()["hazards"]]
    assert ids == ["emsc_world_47", "emsc_o1"]


def test_earthquakes_near_a_position_asks_for_the_small_ones_by_name(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    listed(world, monkeypatch, [felt(mag=3.4, unid="e1", lat=38.0, lon=24.0)], emsc=[GREEN_M47.model_copy(update={"lat": 38.1, "lon": 24.1})])
    near = {"lat": 38.0, "lon": 24.0, "radius_km": 100}
    default = world.client.get("/v1/earthquakes", params=near).json()
    assert [q["id"] for q in default["earthquakes"]] == ["emsc_world_47"] and default["feeds_min_magnitude"] == FEEDS_MIN_MAGNITUDE == 4.5
    wanted = world.client.get("/v1/earthquakes", params={**near, "min_magnitude": 3.0}).json()
    assert [q["id"] for q in wanted["earthquakes"]] == ["emsc_world_47", "emsc_e1"] and wanted["earthquakes"][1]["sources"] == ["EMSC"]
    assert {s["provider_id"] for s in wanted["sources"]} == {"usgs_eq", "emsc_seismic", "emsc_regional"}
    assert "Credit: EMSC" in wanted["attribution"] or "EMSC" in wanted["attribution"]


def ha_constant(name: str) -> float:
    """A number of ``custom_components/vigie/const.py``, read as text: the root tests never import (nor install) Home Assistant."""
    import ast

    tree = ast.parse((Path(__file__).resolve().parent.parent / "custom_components" / "vigie" / "const.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name and node.value is not None:
            return float(ast.literal_eval(node.value))
    raise AssertionError(name)


def test_the_home_assistant_integration_never_asks_below_4_5_so_it_never_sees_them(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its sensor and its `new_earthquake` event read `/v1/earthquakes` with its own `min_magnitude`, never under 4.5: nothing changes there."""
    assert ha_constant("MIN_QUAKE_MIN_MAGNITUDE") == ha_constant("DEFAULT_QUAKE_MIN_MAGNITUDE") == FEEDS_MIN_MAGNITUDE
    listed(world, monkeypatch, [felt(mag=3.4, unid="h1", lat=43.4, lon=-1.56)], emsc=[])
    body = world.client.get("/v1/earthquakes", params={"lat": 43.4, "lon": -1.56, "radius_km": 300, "min_magnitude": ha_constant("MIN_QUAKE_MIN_MAGNITUDE"), "hours": 24}).json()
    assert body["earthquakes"] == [] and body["count"] == 0


def test_a_felt_earthquake_near_a_watched_point_is_an_event_like_a_green_one(world: World, watched_points_write_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    world.client.post("/v1/watched-points", json={"name": "Camp", "kind": "place", "lat": 38.0, "lon": 24.0, "radius_km": 50.0})
    listed(world, monkeypatch, [felt(mag=3.4, unid="w1", lat=38.1, lon=24.1)])
    reads = world.aggregator.source_reads()
    reads.runs = {c.provider_id: (int(time.time()) - 10 * 86400, int(time.time()) - 30) for c in world.aggregator.hazard_collectors()}
    [camp] = world.client.get("/v1/watched-points/status").json()["points"]
    assert camp["state"] == "events" and [e["id"] for e in camp["events"]] == ["emsc_w1"] and camp["events"][0]["severity"] == "GREEN"


def test_the_felt_request_down_makes_the_point_unknown_and_names_it(world: World, watched_points_write_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """A felt earthquake could be missing: "nothing happened" is not said (the rule of ``SourceReads``)."""
    world.client.post("/v1/watched-points", json={"name": "Camp", "kind": "place", "lat": 38.0, "lon": 24.0, "radius_km": 50.0})
    reads = world.aggregator.source_reads()
    reads.runs = {c.provider_id: (int(time.time()) - 10 * 86400, int(time.time()) - 30) for c in world.aggregator.hazard_collectors()}
    monkeypatch.setattr(world.aggregator.emsc_regional, "fetch", AsyncMock(side_effect=httpx.ConnectError("down")))
    status = world.client.get("/v1/watched-points/status").json()
    [camp] = status["points"]
    assert camp["state"] == "unknown" and camp["unreachable_sources"] == ["emsc_regional"] and camp["quiet_since_utc"] is None
    assert world.client.get("/v1/snapshot").json()["global_status"]["hazard_sources_ok"] == 7  # the other seven still answer


def test_the_credit_of_a_felt_earthquake_is_the_one_of_emsc(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.attribution import credit_text

    listed(world, monkeypatch, [felt(mag=3.4, unid="a1")])
    feature = next(f for f in world.client.get("/v1/geojson/hazards").json()["features"] if f["id"] == "emsc_a1")
    assert credit_text("emsc") in (feature["properties"].get("attribution") or "")
