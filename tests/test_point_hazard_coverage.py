"""Explicit hazard source coverage and unknown-level semantics on ``GET /v1/point``."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.attribution import AIR_QUALITY, credit_text
from app.collectors.base import CollectorUnavailableError
from app.main import aggregator
from app.models.schemas import AirQualityStatus, SeverityLevel
from tests import samples
from tests.conftest import World


def _fail_all_hazard_collectors(monkeypatch: pytest.MonkeyPatch) -> None:
    for collector in aggregator.hazard_collectors():
        monkeypatch.setattr(collector, "fetch", AsyncMock(side_effect=CollectorUnavailableError("down")))


@pytest.mark.parametrize("compact", [True, False])
def test_point_all_hazard_sources_down_reports_unavailable_and_null_level(
    world: World, monkeypatch: pytest.MonkeyPatch, compact: bool
) -> None:
    _fail_all_hazard_collectors(monkeypatch)
    # Default world air_quality has ash_or_dust_warning=False and marine=false.
    resp = world.client.get(f"/v1/point?lat=47.75&lon=-3.36&compact={str(compact).lower()}")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["hazards_coverage"] == "unavailable"
    assert payload["hazards_sources_ok"] == 0
    assert payload["hazards_sources_total"] == 9
    assert payload["local_alert_level"] is None
    assert payload["nearby_hazards"] == []


def test_point_zero_sources_with_marine_warning_raises_local_level_to_orange(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail_all_hazard_collectors(monkeypatch)
    resp = world.client.get("/v1/point?lat=47.75&lon=-3.36&marine=true")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["marine"]["navigation_warning"] is True
    assert payload["hazards_coverage"] == "unavailable"
    assert payload["hazards_sources_ok"] == 0
    assert payload["hazards_sources_total"] == 9
    assert payload["local_alert_level"] == "ORANGE"


def test_point_zero_sources_with_air_quality_warning_raises_local_level_to_orange(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail_all_hazard_collectors(monkeypatch)
    monkeypatch.setattr(
        aggregator.air_quality,
        "fetch_air_quality",
        AsyncMock(
            return_value=AirQualityStatus(
                european_aqi=120,
                dust_ugm3=150.0,
                ash_or_dust_warning=True,
                attribution=credit_text(*AIR_QUALITY),
            )
        ),
    )
    resp = world.client.get("/v1/point?lat=47.75&lon=-3.36")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["air_quality"]["ash_or_dust_warning"] is True
    assert payload["hazards_coverage"] == "unavailable"
    assert payload["hazards_sources_ok"] == 0
    assert payload["hazards_sources_total"] == 9
    assert payload["local_alert_level"] == "ORANGE"


def test_point_partial_hazard_coverage_returns_green_and_reflects_in_radius_severity(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(aggregator.usgs, "fetch", AsyncMock(side_effect=CollectorUnavailableError("down")))

    quiet = world.client.get("/v1/point?lat=47.75&lon=-3.36").json()
    assert quiet["hazards_coverage"] == "partial"
    assert quiet["hazards_sources_ok"] == 8
    assert quiet["hazards_sources_total"] == 9
    assert quiet["local_alert_level"] == "GREEN"

    local_quake = samples.earthquake(
        hazard_id="emsc_local",
        severity=SeverityLevel.ORANGE,
        source="EMSC",
        lat=47.80,
        lon=-3.30,
    )
    monkeypatch.setattr(aggregator.emsc, "fetch", AsyncMock(return_value=[local_quake]))
    alerted = world.client.get("/v1/point?lat=47.75&lon=-3.36&radius_km=500").json()
    assert alerted["hazards_coverage"] == "partial"
    assert alerted["hazards_sources_ok"] == 8
    assert alerted["hazards_sources_total"] == 9
    assert alerted["local_alert_level"] == "ORANGE"
    assert [h["id"] for h in alerted["nearby_hazards"]] == ["emsc_local"]


@pytest.mark.parametrize("compact", [True, False])
def test_point_complete_hazard_coverage_returns_complete_and_green(
    world: World, compact: bool
) -> None:
    payload = world.client.get(f"/v1/point?lat=47.75&lon=-3.36&compact={str(compact).lower()}").json()
    assert payload["hazards_coverage"] == "complete"
    assert payload["hazards_sources_ok"] == 9
    assert payload["hazards_sources_total"] == 9
    assert payload["local_alert_level"] == "GREEN"


def test_point_complete_hazard_coverage_with_local_hazard_sets_max_severity(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    local_quake = samples.earthquake(
        hazard_id="usgs_local",
        severity=SeverityLevel.ORANGE,
        source="USGS",
        lat=47.75,
        lon=-3.36,
    )
    monkeypatch.setattr(aggregator.usgs, "fetch", AsyncMock(return_value=[local_quake]))
    payload = world.client.get("/v1/point?lat=47.75&lon=-3.36&radius_km=500").json()
    assert payload["hazards_coverage"] == "complete"
    assert payload["hazards_sources_ok"] == 9
    assert payload["hazards_sources_total"] == 9
    assert payload["local_alert_level"] == "ORANGE"


def test_point_zero_polled_hazard_collectors_is_unavailable(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(aggregator, "hazard_collectors", lambda: [])
    payload = world.client.get("/v1/point?lat=47.75&lon=-3.36").json()
    assert payload["hazards_coverage"] == "unavailable"
    assert payload["hazards_sources_ok"] == 0
    assert payload["hazards_sources_total"] == 0
    assert payload["local_alert_level"] is None


def test_point_active_simulation_when_zero_live_sources_respond_matches_snapshot(
    world: World, simulation_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fail_all_hazard_collectors(monkeypatch)
    sim = world.client.post("/v1/simulate", json={"scenario": "mega_tsunami_japan"})
    assert sim.status_code == 200 and sim.json()["simulation_active"] is True

    snap = world.client.get("/v1/snapshot").json()
    assert snap["global_status"]["hazard_sources_ok"] == 0
    assert snap["global_status"]["hazard_sources_total"] == 9
    assert snap["global_status"]["max_severity"] == "RED"

    near = world.client.get("/v1/point?lat=35.6762&lon=139.6503&radius_km=500").json()
    assert near["hazards_coverage"] == "unavailable"
    assert near["hazards_sources_ok"] == 0
    assert near["hazards_sources_total"] == 9
    assert near["local_alert_level"] == "RED"

    far = world.client.get("/v1/point?lat=47.75&lon=-3.36&radius_km=500").json()
    assert far["hazards_coverage"] == "unavailable"
    assert far["hazards_sources_ok"] == 0
    assert far["hazards_sources_total"] == 9
    assert far["local_alert_level"] == "GREEN"
    assert any(h["severity"] == "RED" for h in far["nearby_hazards"])
