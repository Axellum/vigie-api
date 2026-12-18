"""The CPU and the memory of the process the API runs in (``process_*``), on ``GET /internal/metrics``."""

from __future__ import annotations

import sys

from prometheus_client import ProcessCollector

from app import metrics
from tests.conftest import World


def _sample(name: str, **labels: str) -> float | None:
    return metrics.REGISTRY.get_sample_value(name, labels)


def test_the_registry_of_the_application_carries_a_process_collector() -> None:
    """The registry is the application's own (it does not hold the default collectors of ``prometheus_client``)."""
    assert any(isinstance(collector, ProcessCollector) for collector in metrics.REGISTRY._collector_to_names)


def test_the_exposition_carries_the_cpu_and_the_memory_of_the_process(world: World) -> None:
    payload = world.client.get("/internal/metrics").text
    if not sys.platform.startswith("linux"):
        # The collector reads /proc: on another system it has nothing to read, says nothing and does not stop the exposition
        assert "vigie_api_http_requests_total" in payload
        return
    assert "\nprocess_cpu_seconds_total " in payload
    assert "\nprocess_resident_memory_bytes " in payload
    cpu = _sample("process_cpu_seconds_total")
    resident = _sample("process_resident_memory_bytes")
    assert cpu is not None and cpu > 0.0
    assert resident is not None and resident > 1_000_000.0
