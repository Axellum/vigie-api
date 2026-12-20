"""Each test starts with an hourly history of the sources that has written nothing (``tests/conftest.py``, ADR 0069).

The first test writes the hour of a failing source into its own database. The second one, which pytest runs after it, must find
a history that never wrote: no time of a last write, nothing remembered of a collector. Run alone, the second test proves
nothing; run after the first, it says whether the next test remembers what an earlier one wrote. It did: in a whole run, a
collector of ``tests/test_public_errors.py`` was taken for the one of the test before, freed at the same address, and its hour
was never written.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_ensemble import MeteoFranceEnsembleCollector
from tests.conftest import World
from tests.helpers import Provider


def test_a_test_writes_the_hour_of_a_failing_source(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    gateway = Provider(answer=lambda request: httpx.Response(503, text="busy"))
    ensemble = MeteoFranceEnsembleCollector("http://gateway.test", http_client=gateway.client())
    monkeypatch.setattr(world.aggregator, "meteofrance_ensemble", ensemble)

    async def fail_and_write() -> int:
        try:
            await ensemble.fetch("ensemble:48.8566,2.3522", force_refresh=True, allow_stale_on_error=False, lat=48.8566, lon=2.3522)
        except CollectorUnavailableError:
            pass
        return await world.aggregator.provider_history.flush()

    assert asyncio.run(fail_and_write()) >= 1
    assert world.client.get("/v1/health").json()["provider_history"]["last_write_utc"] is not None


def test_the_next_test_starts_with_a_history_that_wrote_nothing(world: World) -> None:
    written = world.client.get("/v1/health").json()["provider_history"]
    assert (written["last_write_utc"], written["last_rows"]) == (None, None)
    assert world.aggregator.provider_history._written == {}
