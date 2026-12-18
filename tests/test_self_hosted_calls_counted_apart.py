"""What ``calls_24h`` counts, and where a request to the self-hosted Open-Meteo instance is counted instead.

``calls_24h`` (``GET /v1/health``, ``GET /v1/providers``) and ``vigie_api_provider_calls_total`` count the requests that go through
``BaseCollector._spend``: the ones sent to the provider's own API, which are held to its published quota. A request to the self-hosted
instance is ours, outside that quota (``app/collectors/open_meteo_hosts.py``, ADR 0039), and is counted apart: ``self_hosted.calls``
of the health and ``vigie_api_open_meteo_self_hosted_calls_total``.

It stays so on purpose. Counted in ``calls_24h`` the self-hosted reads of a day (about 57,000 on 2026-12-18) would be several times the
daily budget of the public API (9,000 of its 10,000), shared by the four Open-Meteo APIs: ``VigieApiQuotaHigh`` would fire for good and
``_spend`` would refuse every request the public API is asked for as a fallback. These tests pin that, and the words that say it (an
audit read ``calls_24h: 0`` for a source that had answered 55,000 visitors' reads as "the counter is broken").

Nothing touches the network: both hosts are an ``httpx.MockTransport``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from app import metrics
from app.collectors.open_meteo_hosts import get_open_meteo
from app.collectors.weather import DEFAULT_OPEN_METEO_FORECAST_URL, OpenMeteoCollector
from app.models.schemas import ProviderHealth

OWN = "http://open-meteo.internal:8081/v1/forecast"
PARAMS = {"latitude": "40.0", "longitude": "-3.7", "current": "temperature_2m"}
ANSWER = {"current": {"time": 1, "temperature_2m": 12.5}}
ROOT = Path(__file__).resolve().parent.parent


def sample(name: str, **labels: str) -> float:
    return metrics.REGISTRY.get_sample_value(name, labels) or 0.0


async def test_the_reads_of_the_self_hosted_instance_are_counted_apart_and_never_in_the_quota(sim_clock: Any) -> None:
    hosts: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(200, json=ANSWER)

    collector = OpenMeteoCollector()
    provider = collector.provider_id
    calls_before = sample("vigie_api_provider_calls_total", provider=provider)
    self_hosted_before = sample("vigie_api_open_meteo_self_hosted_calls_total", provider=provider)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        for _ in range(5):
            await get_open_meteo(collector, client, OWN, DEFAULT_OPEN_METEO_FORECAST_URL, PARAMS)
    assert hosts == ["open-meteo.internal"] * 5  # the public API was not asked

    health = collector.get_health()
    assert health.calls_24h == 0 and health.weight_24h == 0.0  # nothing for the public API
    assert health.budget_refusals == 0
    assert health.quota is not None and all(limit.used == 0 for limit in health.quota.limits)  # and its quota is untouched
    assert health.self_hosted is not None and health.self_hosted.calls == 5  # the reads are here

    metrics._sync_collectors([collector])
    assert sample("vigie_api_provider_calls_total", provider=provider) == calls_before
    assert sample("vigie_api_open_meteo_self_hosted_calls_total", provider=provider) == self_hosted_before + 5


def test_the_words_of_the_counters_say_where_the_self_hosted_reads_are() -> None:
    health_field = ProviderHealth.model_fields["calls_24h"].description or ""
    assert "self_hosted" in health_field and "quota" in health_field
    help_text = metrics.PROVIDER_CALLS_TOTAL._documentation
    assert "vigie_api_open_meteo_self_hosted_calls_total" in help_text and "quota" in help_text


def test_the_documentation_does_not_say_that_every_request_is_in_calls_24h() -> None:
    for name in ("data-sources.md", "data-sources.fr.md"):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        assert "self_hosted.calls" in text, name
        assert "vigie_api_open_meteo_self_hosted_calls_total" in text, name
