"""Every collector the instance runs is a source of ``GET /v1/health``, ``GET /v1/providers`` and the metrics.

Two were left out of ``AggregatorService.get_all_collectors``: the fresh snow of the ski areas (``ski_snowfall``, ADR 0074, built
outside the aggregator) and the pre-alert pilot's ECMWF reader (``ecmwf_opendata``, ADR 0011, when ``VIGIE_PREALERT_TR`` is on).
Their failures, circuit breaker and quota were seen nowhere. ``AggregatorService.attach`` lists them with the others. The reader of
the pilot is counted in the metrics only, out of the public lists (ADR 0011, amendment 5: for testers, not for the public).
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
    # Two sources, one a source of France: the gateway in the box of France, the self-hosted Open-Meteo elsewhere.
    snowfall = _configured_snowfall()
    assert [c.provider_id for c in snowfall.collectors] == ["meteofrance_ski_snowfall", "ski_snowfall"]
    monkeypatch.setattr(ss, "_shared", snowfall)

    with TestClient(app) as client:  # the start of the application, before any request of /v1/ski/snowfall
        health = client.get("/v1/health").json()
        providers = client.get("/v1/providers").json()
        metrics = client.get("/internal/metrics").text

    assert health["providers_summary"]["total"] == len(health["providers"])
    for provider_id in ("meteofrance_ski_snowfall", "ski_snowfall"):
        assert _ids(health["providers"]).count(provider_id) == 1
        [entry] = [p for p in providers if p["provider_id"] == provider_id]
        assert entry["circuit_state"] == "CLOSED" and entry["calls_24h"] == 0  # listed, and nothing was asked of a provider for it
        assert f'vigie_api_provider_circuit_state{{provider="{provider_id}"}}' in metrics
    assert all(collector in aggregator.get_all_collectors() for collector in snowfall.collectors)
    assert main.french_source("meteofrance_ski_snowfall") and not main.french_source("ski_snowfall")


def test_an_instance_without_an_instance_of_its_own_lists_no_fresh_snow_and_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ss, "_shared", ss.SkiSnowfallService(ss.load_areas(), 0.05, None, None))

    with TestClient(app) as client:
        health = client.get("/v1/health").json()

    assert {"ski_snowfall", "meteofrance_ski_snowfall"}.isdisjoint(_ids(health["providers"]))  # nothing to read, nothing to count
    off = {entry["provider_id"]: entry["reason"] for entry in health["disabled_sources"]}
    assert "VIGIE_METEO_GATEWAY_URL" in off["meteofrance_ski_snowfall"]
    assert "VIGIE_OPEN_METEO_FORECAST_URL" in off["ski_snowfall"]


def test_an_instance_with_the_gateway_only_reads_france_and_says_why_not_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ss, "_shared", ss.SkiSnowfallService(ss.load_areas(), 0.05, "http://gateway.test:8000", None))

    with TestClient(app) as client:
        health = client.get("/v1/health").json()

    assert "meteofrance_ski_snowfall" in _ids(health["providers"]) and "ski_snowfall" not in _ids(health["providers"])
    assert [entry["provider_id"] for entry in health["disabled_sources"] if "ski_snowfall" in entry["provider_id"]] == ["ski_snowfall"]


def test_the_pre_alert_pilots_reader_is_counted_in_the_metrics_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # The pilot is for testers who are told what it is, not for the public (ADR 0011, amendment 5): the site lists the providers
    # of /v1/providers on its public page of sources (review of #359). Its failures, breaker and quota are in the metrics, which the
    # public server refuses and the alerts read.
    monkeypatch.setenv("VIGIE_PREALERT_TR", "1")
    pilot = main._make_prealert_pilot()  # built, not started: nothing is downloaded
    assert pilot is not None
    client = TestClient(app)

    providers = client.get("/v1/providers").json()
    health = client.get("/v1/health").json()
    metrics = client.get("/internal/metrics").text

    assert "ecmwf_opendata" not in _ids(providers) and "ecmwf_opendata" not in _ids(health["providers"])
    assert "ecmwf_opendata" not in {entry["provider_id"] for entry in health["disabled_sources"]}
    assert client.get("/v1/providers/ecmwf_opendata/history").status_code == 404
    assert 'vigie_api_provider_circuit_state{provider="ecmwf_opendata"}' in metrics
    assert pilot.collector in aggregator.get_all_collectors()


def test_the_pre_alert_pilot_turned_off_lists_no_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIGIE_PREALERT_TR", raising=False)

    assert main._make_prealert_pilot() is None
    assert "ecmwf_opendata" not in {c.provider_id for c in aggregator.get_all_collectors()}


def test_attach_keeps_one_entry_a_provider_and_ignores_none(tmp_path: Path) -> None:
    service = make_service(tmp_path / "attach.db")
    before = len(service.get_all_collectors())
    first, second = _configured_snowfall().collectors[0], _configured_snowfall().collectors[0]

    service.attach(None)
    service.attach(first)
    service.attach(first)
    service.attach(second)  # a service built again (a test, a new configuration) replaces the one before

    listed = service.get_all_collectors()
    assert len(listed) == before + 1
    assert second in listed and first not in listed
