"""When no hazard source answered fresh, ``global_status`` of ``GET /v1/snapshot`` counts the hazards it lists from stale answers.

#365 keeps listing the hazards of a source served stale, and no longer counts that source among those that answered. When every source
was stale, the snapshot listed an ORANGE hazard while ``global_status`` said ``max_severity: null`` and ``active_orange_count: null``
("no hazard source answered"), and the frame left ``HEAD`` fields 6 to 9 empty. The counts now describe the hazards listed, as the
level of a ``GET /v1/point`` already did (a listed hazard raises it, ``GREEN`` is said only when a source answered fresh):

- a source answered fresh: as before (``GREEN`` with zero counts when nothing is listed);
- no source answered fresh, hazards listed from stale answers: the highest of them, and their counts (``hazard_sources_stale`` says
  the answers are old);
- nothing fresh and nothing listed: unknown (``null``), never an all-clear drawn from old lists.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.main import aggregator
from tests.conftest import World
from tests.test_stale_hazards_and_kp_answers import POINT_NEAR_GREAT_SITKIN, failed_after_a_good_read, volcano_alert


async def _answer(value: Any) -> Any:
    return value


def every_hazard_source_stale(monkeypatch: pytest.MonkeyPatch, volcano_listed: bool) -> None:
    """Every hazard source failed 10 minutes after its last good read; the USGS volcanoes listed Great Sitkin (ORANGE) or nothing."""
    monkeypatch.setattr(aggregator.volcano, "fetch", lambda: _answer([volcano_alert()] if volcano_listed else []))
    for collector in aggregator.hazard_collectors():
        failed_after_a_good_read(collector, 600, monkeypatch)


def head_counts(world: World) -> list[str]:
    head = world.client.get("/v1/embedded/frame?device_type=tab5").text.split("\n")[0].split("|")
    return head[6:10]


def test_the_counts_describe_the_hazards_listed_from_stale_answers(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    every_hazard_source_stale(monkeypatch, volcano_listed=True)
    snapshot = world.client.get("/v1/snapshot?device_type=tab5").json()
    status = snapshot["global_status"]
    assert status["hazard_sources_ok"] == 0 and len(status["hazard_sources_stale"]) == status["hazard_sources_total"] == 9
    assert [h["id"] for h in snapshot["hazards"]] == ["usgs_volcano_311120"]  # listed, from the stale answer
    assert (status["max_severity"], status["active_red_count"], status["active_orange_count"], status["active_yellow_count"]) == (
        "ORANGE",
        0,
        1,
        0,
    )
    assert head_counts(world) == ["ORANGE", "0", "1", "0"]
    assert world.client.get(POINT_NEAR_GREAT_SITKIN).json()["local_alert_level"] == "ORANGE"  # as the point already said


def test_nothing_fresh_and_nothing_listed_is_unknown_not_an_all_clear(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    every_hazard_source_stale(monkeypatch, volcano_listed=False)
    status = world.client.get("/v1/snapshot?device_type=tab5").json()["global_status"]
    assert status["hazard_sources_ok"] == 0 and status["max_severity"] is None
    assert (status["active_red_count"], status["active_orange_count"], status["active_yellow_count"]) == (None, None, None)
    assert head_counts(world) == ["", "", "", ""]
    assert world.client.get(POINT_NEAR_GREAT_SITKIN).json()["local_alert_level"] is None


def test_with_a_source_that_answered_the_counts_are_as_before(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    status = world.client.get("/v1/snapshot?device_type=tab5").json()["global_status"]
    assert status["hazard_sources_ok"] == 9
    assert (status["max_severity"], status["active_red_count"], status["active_orange_count"], status["active_yellow_count"]) == ("GREEN", 0, 0, 0)
    assert head_counts(world) == ["GREEN", "0", "0", "0"]
