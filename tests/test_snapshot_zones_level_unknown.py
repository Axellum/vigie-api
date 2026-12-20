"""The level of a watched zone of ``GET /v1/snapshot`` is unknown when no hazard source answered and no hazard listed is inside it.

``local_alert_level`` of each zone started at ``GREEN`` whatever the sources did: with every hazard source down, a zone said "nothing
here" from no answer at all. It now follows the rule of ``GET /v1/point`` and of the counts of ``global_status`` (#377):

- a hazard source answered fresh: as before (``GREEN`` when no hazard is inside the radius);
- none answered fresh: the highest hazard listed inside the radius, from the last answers of stale sources (``hazard_sources_stale``
  says they are old), else unknown (``null``), never an all-clear drawn from old lists or from no list.
"""

from __future__ import annotations

import pytest

from app.main import aggregator
from tests.conftest import World
from tests.test_snapshot_counts_stale_hazards import every_hazard_source_stale

ADAK = {"id": "z0", "name": "Adak, US", "lat": 51.88, "lon": -176.65, "utc_offset_s": -36000, "alert_radius_km": 500.0}  # 40 km from the volcano
PARIS = {"id": "z1", "name": "Paris, FR", "lat": 48.8566, "lon": 2.3522, "utc_offset_s": 3600, "alert_radius_km": 500.0}


def zone_levels(world: World, monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    monkeypatch.setattr(aggregator, "monitored_zones", [ADAK, PARIS])
    zones = world.client.get("/v1/snapshot?device_type=tab5").json()["zones"]
    return {zone["name"]: zone["local_alert_level"] for zone in zones}


def test_a_zone_with_a_stale_hazard_inside_has_its_level_the_others_are_unknown(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    every_hazard_source_stale(monkeypatch, volcano_listed=True)
    assert zone_levels(world, monkeypatch) == {"Adak, US": "ORANGE", "Paris, FR": None}


def test_with_no_source_and_nothing_listed_every_zone_is_unknown(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    every_hazard_source_stale(monkeypatch, volcano_listed=False)
    assert zone_levels(world, monkeypatch) == {"Adak, US": None, "Paris, FR": None}


def test_with_a_source_that_answered_the_levels_are_as_before(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    assert zone_levels(world, monkeypatch) == {"Adak, US": "GREEN", "Paris, FR": "GREEN"}


def test_the_dashboard_says_unknown_for_a_zone_of_unknown_level(world: World) -> None:
    page = world.client.get("/dashboard").text
    assert "z.local_alert_level === null ? 'unknown'" in page
