"""No public answer repeats the request, the position or the private host of an error (``app/public_errors.py``).

A source behind the gateway fails on ``http://meteo-france-api:8000/v1/probabilities?lat=48.8566&lon=2.3522``: the exception of
``httpx`` carries that URL. Every public answer that can say how a source failed is read: ``GET /v1/health``, ``GET /v1/providers``,
the hours and the month of the source, ``GET /v1/scheduler/status``, and the ``detail`` a 503 would give. None says the position,
the query or the host; each still says the type of the error and the HTTP status.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_ensemble import MeteoFranceEnsembleCollector
from app.main import scheduler
from app.models.schemas import CircuitState
from app.public_errors import INTERNAL_HOST, public_error
from tests.conftest import World
from tests.helpers import Provider

GATEWAY = "http://meteo-france-api:8000"
LEAKY_URL = f"{GATEWAY}/v1/probabilities?lat=48.8566&lon=2.3522"
# What must never be read in a public answer: the query, the position, the host and its port, the path.
FORBIDDEN = ("lat=", "lon=", "48.8566", "2.3522", "meteo-france-api", ":8000", "/v1/probabilities")
PUBLISHED = f"HTTPStatusError: Server error '503 Service Unavailable' for url '{INTERNAL_HOST}'"


def leaky_error() -> httpx.HTTPStatusError:
    """The very exception ``httpx`` raises when the gateway answers 503 to a request for a point."""
    response = httpx.Response(503, request=httpx.Request("GET", LEAKY_URL))
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        return exc
    raise AssertionError("a 503 raises")


def leaks(text: str) -> list[str]:
    return [fragment for fragment in FORBIDDEN if fragment in text]


def public_answers(world: World) -> dict[str, str]:
    client = world.client
    return {
        route: client.get(route).text
        for route in (
            "/v1/health",
            "/v1/providers",
            "/v1/providers/meteofrance_ensemble/history",
            "/v1/providers/month",
            "/v1/scheduler/status",
        )
    }


def gateway_down(world: World, monkeypatch: pytest.MonkeyPatch) -> tuple[MeteoFranceEnsembleCollector, Provider]:
    """The ensemble probabilities read from a gateway on a private network, which answers 503 to everything.

    The history forgets what it wrote for the collectors of the tests before: it knows a collector by its address (``id``), which
    Python gives again to a new object, and a collector of a test before, at that address, with the same counts and its failure in
    the same second, would make this one look written already (no row, as seen once in CI).
    """
    gateway = Provider(answer=lambda request: httpx.Response(503, text="busy"))
    ensemble = MeteoFranceEnsembleCollector(GATEWAY, http_client=gateway.client())
    monkeypatch.setattr(world.aggregator, "meteofrance_ensemble", ensemble)
    monkeypatch.setattr(world.aggregator.provider_history, "_written", {})
    return ensemble, gateway


async def read_until_open(ensemble: MeteoFranceEnsembleCollector) -> list[str]:
    """Read a point until the circuit is open, once more past it; the messages of the errors raised (a 503's ``detail``)."""
    details: list[str] = []
    for _ in range(ensemble.failure_threshold + 1):
        try:
            await ensemble.fetch("ensemble:48.8566,2.3522", force_refresh=True, allow_stale_on_error=False, lat=48.8566, lon=2.3522)
        except CollectorUnavailableError as exc:
            details.append(str(exc))
    return details


def test_a_source_failing_on_a_request_with_a_position_and_a_private_host_publishes_neither(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ensemble, gateway = gateway_down(world, monkeypatch)

    async def fail() -> list[str]:
        details = await read_until_open(ensemble)
        await world.aggregator.provider_history.flush()  # the hour of the source, with its last error, is written
        return details

    details = asyncio.run(fail())
    assert "lat=48.8566&lon=2.3522" in str(gateway.requests[0].url)  # the request did carry the position
    assert ensemble.circuit_state == CircuitState.OPEN and len(details) == ensemble.failure_threshold + 1

    # The scheduler's cycle and the towns' read fail on the same request.
    async def cycle_fails(**_: Any) -> None:
        raise leaky_error()

    monkeypatch.setattr(world.aggregator, "snapshot_answer", cycle_fails)
    assert world.client.post("/v1/scheduler/trigger").json()["status"] == "error"
    towns = world.aggregator.towns_weather

    async def towns_fail() -> bool:
        raise leaky_error()

    monkeypatch.setattr(towns, "refresh", towns_fail)
    asyncio.run(towns._refresh_quietly())

    answers = {"the detail of a 503": "\n".join(details), **public_answers(world)}
    assert {where: leaks(text) for where, text in answers.items() if leaks(text)} == {}

    # What tells what happened stays: the type of the error and the HTTP status.
    provider = next(p for p in world.client.get("/v1/providers").json() if p["provider_id"] == "meteofrance_ensemble")
    assert provider["last_error"] == PUBLISHED
    hours = world.client.get("/v1/providers/meteofrance_ensemble/history").json()["hours"]
    assert hours[-1]["last_error"] == PUBLISHED
    assert scheduler.get_status()["last_error"] == PUBLISHED
    assert towns.status()["last_error"] == PUBLISHED
    assert details[0] == f"Collector {ensemble.name} failed: {PUBLISHED}"


def test_an_hour_written_before_the_cleaning_is_served_clean(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """The hours already in the database (written with the whole URL) are cleaned when they are served."""
    ensemble, _ = gateway_down(world, monkeypatch)

    async def write_raw() -> None:
        await read_until_open(ensemble)
        ensemble.last_failure_error = f"HTTPStatusError: Server error '503 Service Unavailable' for url '{LEAKY_URL}'"
        await world.aggregator.provider_history.flush()

    asyncio.run(write_raw())
    month = world.client.get("/v1/providers/month").json()
    totals = next(p for p in month["providers"] if p["provider_id"] == "meteofrance_ensemble")
    hours = world.client.get("/v1/providers/meteofrance_ensemble/history").json()["hours"]
    assert (totals["last_error"], hours[-1]["last_error"]) == (PUBLISHED, PUBLISHED)


@pytest.mark.parametrize(
    ("message", "published"),
    [
        (str(leaky_error()), f"Server error '503 Service Unavailable' for url '{INTERNAL_HOST}'"),  # its line of documentation too
        (
            "HTTPStatusError: Client error '429 Too Many Requests' for url 'https://api.open-meteo.com/v1/forecast?latitude=48.8566&longitude=2.3522'",
            "HTTPStatusError: Client error '429 Too Many Requests' for url 'https://api.open-meteo.com'",
        ),
        ("ReadTimeout: timed out reading http://192.168.1.20:8080/v1/forecast", f"ReadTimeout: timed out reading {INTERNAL_HOST}"),
        ("ConnectError: open-meteo.lan:8080, [fd00::5]:8080 and 10.0.0.4 refused", f"ConnectError: {INTERNAL_HOST}, [address] and [address] refused"),
        ("No cached entry for Open-Meteo (ensemble:48.8566,2.3522)", "No cached entry for Open-Meteo (ensemble:[position])"),
        ("the cell lat=48.8566 lon: 2.3522 has no value", "the cell [position] [position] has no value"),
        ("ConnectError: All connection attempts failed", "ConnectError: All connection attempts failed"),
        ("JSONDecodeError: Expecting value: line 1 column 1 (char 0)", "JSONDecodeError: Expecting value: line 1 column 1 (char 0)"),
        (None, None),
        ("", ""),
    ],
)
def test_what_a_public_error_keeps_and_leaves_out(message: Any, published: Any) -> None:
    assert public_error(message) == published


def test_a_public_name_given_to_the_api_is_not_published(monkeypatch: pytest.MonkeyPatch) -> None:
    """The host of an address given to the API (a self-hosted Open-Meteo under a name of its own) is left out like a private one."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "https://meteo.example.org:8443")
    assert public_error("ReadTimeout for url 'https://meteo.example.org/v1/forecast?latitude=1'") == f"ReadTimeout for url '{INTERNAL_HOST}'"
    assert public_error("ReadTimeout for url 'https://api.open-meteo.com/v1/forecast'") == "ReadTimeout for url 'https://api.open-meteo.com'"


def test_the_message_of_a_collector_unavailable_is_cleaned() -> None:
    """Its message is the ``detail`` of a 503, whoever raises it (a service that adds the error of its source, too)."""
    error = CollectorUnavailableError(f"Météo-France BRA is unavailable: {leaky_error()}")
    assert str(error) == f"Météo-France BRA is unavailable: Server error '503 Service Unavailable' for url '{INTERNAL_HOST}'"
