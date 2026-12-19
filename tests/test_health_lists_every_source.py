"""Every collector the instance runs is a source of ``GET /v1/health``, ``GET /v1/providers`` and the metrics.

Two were left out of ``AggregatorService.get_all_collectors``: the fresh snow of the ski areas (``ski_snowfall``, ADR 0074, built
outside the aggregator) and the pre-alert pilot's ECMWF reader (``ecmwf_opendata``, ADR 0011, when ``VIGIE_PREALERT_TR`` is on).
Their failures, circuit breaker and quota were seen nowhere. ``AggregatorService.attach`` lists them with the others.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import main
from app.main import aggregator, app
from app.services import ski_snowfall as ss
from tests.helpers import make_service


def _ids(providers: list[dict[str, Any]]) -> list[str]:
    return [p["provider_id"] for p in providers]


def _configured_snowfall() -> ss.SkiSnowfallService:
    """The fresh snow of the ski areas as an instance with the gateway and a self-hosted Open-Meteo builds it (nothing is read)."""
    return ss.SkiSnowfallService(ss.load_areas(), 0.05, "http://gateway.test:8000", "http://open-meteo.test:8081")


def test_the_fresh_snow_of_the_ski_areas_is_a_source_from_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    snowfall = _configured_snowfall()
    assert snowfall.collector is not None
    monkeypatch.setattr(ss, "_shared", snowfall)

    with TestClient(app) as client:  # the start of the application, before any request of /v1/ski/snowfall
        health = client.get("/v1/health").json()
        providers = client.get("/v1/providers").json()
        metrics = client.get("/internal/metrics").text

    assert _ids(health["providers"]).count("ski_snowfall") == 1
    assert health["providers_summary"]["total"] == len(health["providers"])
    [entry] = [p for p in providers if p["provider_id"] == "ski_snowfall"]
    assert entry["circuit_state"] == "CLOSED" and entry["calls_24h"] == 0  # listed, and nothing was asked of a provider for it
    assert 'vigie_api_provider_circuit_state{provider="ski_snowfall"}' in metrics
    assert snowfall.collector in aggregator.get_all_collectors()


def test_an_instance_without_an_instance_of_its_own_lists_no_fresh_snow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ss, "_shared", ss.SkiSnowfallService(ss.load_areas(), 0.05, None, None))

    with TestClient(app) as client:
        health = client.get("/v1/health").json()

    assert "ski_snowfall" not in _ids(health["providers"])  # nothing to read, nothing to count


def test_the_pre_alert_pilots_reader_is_a_source_when_the_pilot_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_PREALERT_TR", "1")
    pilot = main._make_prealert_pilot()  # built, not started: nothing is downloaded
    assert pilot is not None

    providers = TestClient(app).get("/v1/providers").json()

    assert _ids(providers).count("ecmwf_opendata") == 1
    assert pilot.collector in aggregator.get_all_collectors()


def test_the_pre_alert_pilot_turned_off_lists_no_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIGIE_PREALERT_TR", raising=False)

    assert main._make_prealert_pilot() is None
    assert "ecmwf_opendata" not in {c.provider_id for c in aggregator.get_all_collectors()}


def test_attach_keeps_one_entry_a_provider_and_ignores_none(tmp_path: Path) -> None:
    service = make_service(tmp_path / "attach.db")
    before = len(service.get_all_collectors())
    first, second = _configured_snowfall().collector, _configured_snowfall().collector

    service.attach(None)
    service.attach(first)
    service.attach(first)
    service.attach(second)  # a service built again (a test, a new configuration) replaces the one before

    listed = service.get_all_collectors()
    assert len(listed) == before + 1
    assert second in listed and first not in listed
