"""A hazard source or the Kp of NOAA SWPC served stale is said so, with its age, and is served only up to a ceiling.

When a hazard source fails after a good read, its last answer is still served (its hazards stay listed), but the source is not
counted among those that answered: ``hazards_coverage`` of ``GET /v1/point`` is ``partial``, and ``hazards_sources_stale`` (point) and
``hazard_sources_stale`` (``global_status`` of ``GET /v1/snapshot``) list it with the age of its answer. The Kp is marked ``stale``
with ``fetched_age_s``. Past the ceiling (24 h for the volcanoes, 6 h for the other hazard sources, 3 h for the Kp) the source gives
nothing, as when it never answered. While every source answers, the answers read as they always did, byte for byte.

``tests/test_world_hazards_outage.py`` drives the real collectors through an outage; here the state of a failed source is set.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.attribution import SPACE_WEATHER, credit_text
from app.main import aggregator
from app.models.schemas import (
    CircuitState,
    GlobalStatus,
    HazardAlert,
    HazardCategory,
    PointResponse,
    SeverityLevel,
    SpaceWeatherStatus,
)
from app.services.aggregator import (
    HAZARD_STALE_MAX_AGE_DEFAULT_S,
    HAZARD_STALE_MAX_AGE_S,
    SPACE_WEATHER_STALE_MAX_AGE_S,
)
from tests.conftest import World
from tests.helpers import make_service

GREAT_SITKIN = (52.0765, -176.1109)
POINT_NEAR_GREAT_SITKIN = "/v1/point?lat=52.08&lon=-176.11"


def volcano_alert() -> HazardAlert:
    return HazardAlert(
        id="usgs_volcano_311120",
        category=HazardCategory.VOLCANO,
        severity=SeverityLevel.ORANGE,
        title="Great Sitkin (alert WATCH, aviation code ORANGE)",
        source="USGS",
        sources=["USGS"],
        timestamp_utc=1792334000,
        lat=GREAT_SITKIN[0],
        lon=GREAT_SITKIN[1],
    )


class Failed:
    """A hazard source that failed after a good read: ``fetch`` hands back its last answer, whose age is ``age_s``."""

    def __init__(self, provider_id: str, age_s: int) -> None:
        self.provider_id = provider_id
        self.age_s = age_s
        self.consecutive_failures = 3
        self.circuit_state = CircuitState.OPEN

    async def fetch(self) -> list[HazardAlert]:
        return [volcano_alert()]

    def cached_age_s(self, cache_key: str = "global") -> int:
        return self.age_s


def failed_after_a_good_read(collector: Any, age_s: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """Put a collector of the application in the state of one that failed ``age_s`` seconds after its last good read."""
    monkeypatch.setattr(collector, "consecutive_failures", 1)
    monkeypatch.setattr(collector, "cached_age_s", lambda cache_key="global": age_s)


# ------------------------------------------------------------------------------------------------------ the ceilings


def test_the_ceilings_are_those_said() -> None:
    assert HAZARD_STALE_MAX_AGE_S == {"usgs_volcano_gvp": 24 * 3600}
    assert HAZARD_STALE_MAX_AGE_DEFAULT_S == 6 * 3600 and SPACE_WEATHER_STALE_MAX_AGE_S == 3 * 3600


@pytest.mark.parametrize(
    ("provider", "age_s", "served"),
    [
        ("usgs_volcano_gvp", 24 * 3600, True),
        ("usgs_volcano_gvp", 24 * 3600 + 1, False),
        ("usgs_eq", 6 * 3600, True),
        ("usgs_eq", 6 * 3600 + 1, False),
        ("tsunami_warning_centers", 6 * 3600 + 1, False),
    ],
)
def test_a_stale_hazard_source_is_served_up_to_its_ceiling_and_never_counted(
    provider: str, age_s: int, served: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = make_service(tmp_path / "hazards.db")
    monkeypatch.setattr(api, "hazard_collectors", lambda: [Failed(provider, age_s)])
    reading = asyncio.run(api.collect_hazards_reading())
    assert (reading.sources_ok, reading.sources_total) == (0, 1)
    if served:
        assert [h.id for h in reading.hazards] == ["usgs_volcano_311120"]
        assert [(s.provider, s.fetched_age_s) for s in reading.stale] == [(provider, age_s)]
    else:  # too old: nothing, as when the source never answered
        assert reading.hazards == [] and reading.stale == ()


@pytest.mark.parametrize(("age_s", "kp"), [(SPACE_WEATHER_STALE_MAX_AGE_S, 2.3), (SPACE_WEATHER_STALE_MAX_AGE_S + 1, None)])
def test_a_stale_kp_is_served_up_to_one_kp_interval(age_s: int, kp: Any, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    failed_after_a_good_read(aggregator.swpc, age_s, monkeypatch)
    status = asyncio.run(aggregator.get_space_weather_safe())
    assert status.solar_kp == kp
    if kp is None:
        assert status == SpaceWeatherStatus()  # every value unknown, as when SWPC never answered
    else:
        assert status.stale is True and status.fetched_age_s == age_s


# ------------------------------------------------------------------------------------------------- what the API answers


def test_while_every_source_answers_the_answers_read_as_before(world: World) -> None:
    point = world.client.get(POINT_NEAR_GREAT_SITKIN).json()
    new_point_fields = {"hazards_sources_stale", "current_age_s", "daily_age_s", "compared_with_yesterday"}
    assert list(point) == [name for name in PointResponse.model_fields if name not in new_point_fields]
    assert list(point["space_weather"]) == ["solar_kp", "solar_storm_level", "gps_degraded", "hf_radio_blackout_risk", "attribution"]
    assert point["hazards_coverage"] == "complete" and point["hazards_sources_ok"] == point["hazards_sources_total"] == 9

    status = world.client.get("/v1/snapshot?device_type=tab5").json()["global_status"]
    new_status_fields = {"hazard_sources_stale", "space_weather_stale", "space_weather_fetched_age_s"}
    assert list(status) == [name for name in GlobalStatus.model_fields if name not in new_status_fields]


def test_a_fresh_space_weather_is_the_same_bytes_as_before() -> None:
    credit = credit_text(*SPACE_WEATHER)
    status = SpaceWeatherStatus(solar_kp=2.3, solar_storm_level="G0", gps_degraded=False, hf_radio_blackout_risk=False, attribution=credit)
    before = '{"solar_kp":2.3,"solar_storm_level":"G0","gps_degraded":false,"hf_radio_blackout_risk":false,"attribution":' + json.dumps(
        credit, ensure_ascii=False
    ) + "}"
    assert status.model_dump_json() == before
    assert GlobalStatus().model_dump_json() == (
        '{"max_severity":null,"active_red_count":null,"active_orange_count":null,"active_yellow_count":null,"hazard_sources_ok":0,'
        '"hazard_sources_total":0,"solar_kp":null,"solar_storm_level":null,"gps_degraded":null,"hf_radio_blackout_risk":null,'
        '"space_weather_attribution":null,"weather_fallback_active":false,"zones_without_weather":0}'
    )


def test_a_stale_volcano_source_makes_the_coverage_partial_and_is_listed_with_its_age(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aggregator.volcano, "fetch", lambda: _answer([volcano_alert()]))
    failed_after_a_good_read(aggregator.volcano, 601, monkeypatch)

    point = world.client.get(POINT_NEAR_GREAT_SITKIN).json()
    assert point["hazards_coverage"] == "partial" and (point["hazards_sources_ok"], point["hazards_sources_total"]) == (8, 9)
    assert point["hazards_sources_stale"] == [{"provider": "usgs_volcano_gvp", "fetched_age_s": 601}]
    assert [h["id"] for h in point["nearby_hazards"]] == ["usgs_volcano_311120"]  # still listed

    status = world.client.get("/v1/snapshot?device_type=tab5").json()["global_status"]
    assert status["hazard_sources_ok"] == 8 and status["hazard_sources_stale"] == [{"provider": "usgs_volcano_gvp", "fetched_age_s": 601}]


def test_a_stale_kp_is_marked_in_the_point_and_in_the_global_status(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    failed_after_a_good_read(aggregator.swpc, 301, monkeypatch)

    space = world.client.get(POINT_NEAR_GREAT_SITKIN).json()["space_weather"]
    assert space["solar_kp"] == 2.3 and space["stale"] is True and space["fetched_age_s"] == 301

    status = world.client.get("/v1/snapshot?device_type=tab5").json()["global_status"]
    assert status["solar_kp"] == 2.3 and status["space_weather_stale"] is True and status["space_weather_fetched_age_s"] == 301


async def _answer(value: Any) -> Any:
    return value
