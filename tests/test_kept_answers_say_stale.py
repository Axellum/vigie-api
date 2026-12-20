"""An answer read back after a restart (ADR 0099) is served ``stale``, with its age (``fetched_age_s``), wherever it is shown."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.collectors.atmo_pollen import AtmoPollenCollector
from app.collectors.base import BaseCollector, CircuitState
from app.collectors.budget import CallBudget
from app.collectors.disasters import GDACSCollector
from app.collectors.kept import KEPT_MAX_AGE_S, KeptAnswers
from app.collectors.madininair_sargassum import MadininairSargassumCollector
from app.collectors.nhc import NHCCollector
from app.services.aggregator import HAZARD_STALE_MAX_AGE_DEFAULT_S
from tests.helpers import Provider, SimClock, make_service, unavailable_client
from tests.test_budget import tiny_quota
from tests.test_collectors import _gdacs_feature
from tests.test_nhc import Server as NHCServer
from tests.test_nhc import collector_for as nhc_for
from tests.test_pollen_index_soil_moisture import BIARRITZ, NOVEMBER_29_NOON, _wfs
from tests.test_sargassum_gases import BULLETIN, LE_ROBERT, NOVEMBER_29_MORNING, _api


@pytest.fixture(autouse=True)
def _kept_answers_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests turn the store off (they share one database, ``conftest.py``): these ones keep the answers in their own."""
    monkeypatch.setenv("VIGIE_KEPT_ANSWERS", "1")


def kept(collector: BaseCollector[Any], db: Path) -> BaseCollector[Any]:
    """``collector`` with its answers kept in ``db``, as the aggregator does for the sources of ``KEPT_MAX_AGE_S``."""
    collector.keep_answers(KeptAnswers(lambda: db), KEPT_MAX_AGE_S[collector.provider_id])
    return collector


def route(monkeypatch: pytest.MonkeyPatch, attribute: str, collector: BaseCollector[Any], path: str, lat: float, lon: float) -> Any:
    from app.main import aggregator, app

    monkeypatch.setattr(aggregator, attribute, collector)
    return TestClient(app).get(path, params={"lat": lat, "lon": lon})


@pytest.mark.parametrize(
    ("attribute", "path", "fresh", "down", "at", "where"),
    [
        (
            "atmo_pollen",
            "/v1/pollen-index",
            lambda: AtmoPollenCollector(http_client=_wfs().client()),
            lambda: AtmoPollenCollector(http_client=unavailable_client()),
            NOVEMBER_29_NOON,
            BIARRITZ,
        ),
        (
            "madininair_sargassum",
            "/v1/sargassum/gases",
            lambda: MadininairSargassumCollector(http_client=_api({"2026-11-28": BULLETIN}).client()),
            lambda: MadininairSargassumCollector(http_client=unavailable_client()),
            NOVEMBER_29_MORNING,
            LE_ROBERT,
        ),
    ],
)
def test_a_pollen_index_or_a_sargassum_bulletin_read_back_after_a_restart_says_stale_with_its_age(
    attribute: str, path: str, fresh: Any, down: Any, at: float, where: tuple[float, float], monkeypatch: pytest.MonkeyPatch,
    sim_clock: SimClock, tmp_path: Path,
) -> None:
    db = tmp_path / "vigie.db"
    sim_clock.now = at - SimClock.EPOCH
    before = route(monkeypatch, attribute, kept(fresh(), db), path, *where)
    assert before.json()["status"] == "available" and before.headers["cache-control"] == "public, max-age=1800"
    assert "stale" not in before.json() and "fetched_age_s" not in before.json()  # a fresh answer reads as it always did

    sim_clock.advance(2 * 3600)
    after = route(monkeypatch, attribute, kept(down(), db), path, *where)
    body = after.json()
    assert (body["status"], body.get("stale"), body.get("fetched_age_s")) == ("available", True, 2 * 3600)
    assert list(body)[-2:] == ["stale", "fetched_age_s"]  # after the fields of the answer
    assert after.headers["cache-control"] == "public, max-age=300"
    assert {k: v for k, v in body.items() if k not in ("stale", "fetched_age_s")} == before.json()


@pytest.mark.asyncio
async def test_the_forecast_of_a_storm_read_back_after_a_restart_says_stale_with_its_age(sim_clock: SimClock, tmp_path: Path) -> None:
    db = tmp_path / "vigie.db"
    first = make_service(db, nhc=nhc_for(NHCServer()))
    fresh = await first.build_hazard_forecast("nhc_al092026")
    assert fresh is not None and fresh.features
    before = fresh.model_dump(mode="json")
    assert "stale" not in before and "fetched_age_s" not in before

    sim_clock.advance(900)
    restarted = make_service(db, nhc=NHCCollector(http_client=unavailable_client()))
    forecast = await restarted.build_hazard_forecast("nhc_al092026")
    assert forecast is not None
    after = forecast.model_dump(mode="json")
    assert (after.get("stale"), after.get("fetched_age_s")) == (True, 900)
    assert after["features"] == before["features"] and list(after)[-2:] == ["stale", "fetched_age_s"]


@pytest.mark.asyncio
async def test_a_hazard_source_served_from_its_cache_because_its_budget_is_used_up_is_listed_stale_with_its_age(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    """Its circuit is closed and no request failed (the request was not sent): the read itself says the value is stale (R13)."""
    provider = Provider({"type": "FeatureCollection", "features": [_gdacs_feature("7", "true")]})
    gdacs = GDACSCollector(http_client=provider.client())
    gdacs.budget = CallBudget(tiny_quota(1.0), fraction=1.0)  # one call a day
    service = make_service(tmp_path / "vigie.db", gdacs=gdacs)
    first = await service.collect_hazards_reading()
    ids = [h.id for h in first.hazards]
    assert ids and first.stale == ()

    age = int(gdacs.ttl_seconds) + 60
    sim_clock.advance(age)  # the answer expired; the budget is used up, so its cache is served
    reading = await service.collect_hazards_reading()
    assert provider.count == 1 and (gdacs.consecutive_failures, gdacs.circuit_state) == (0, CircuitState.CLOSED)
    assert [(s.provider, s.fetched_age_s) for s in reading.stale] == [("gdacs_global", age)]
    assert [h.id for h in reading.hazards] == ids

    sim_clock.advance(HAZARD_STALE_MAX_AGE_DEFAULT_S)  # past the maximum age of a stale hazard source: it gives nothing
    later = await service.collect_hazards_reading()
    assert provider.count == 1 and later.hazards == [] and later.stale == ()
