"""How the means were told over the last hour, and an honest status in /v1/health (ADR 0148)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.main import CORE_SOURCES, health_status
from app.metrics import MEANS_TOLD_TOTAL
from app.models.schemas import CircuitState, ProviderHealth
from app.services.means_told import FEWEST, WINDOW_S, MeansTold, means_told
from app.services.temperature_mean_served import AIFS, GFS, ICON, IFS
from tests import test_temperature_mean_later as later
from tests import test_wind_direction_mean as winds
from tests.helpers import SimClock
from tests.test_temperature_mean_served import point_of


def test_the_last_hour_and_no_more(sim_clock: SimClock) -> None:
    told = MeansTold()
    for _ in range(FEWEST - 1):
        told.note("rain", "served")
    assert told.on_backup() == [] and told.last_hour() == {"rain": {"full": 0, "short": 0, "served": FEWEST - 1}}
    told.note("rain", "short")
    assert told.on_backup() == ["rain"]
    for _ in range(FEWEST):
        told.note("rain", "full")
    assert told.on_backup() == []  # half of them are whole
    sim_clock.advance(WINDOW_S + 300)
    assert told.last_hour() == {} and told.on_backup() == []


@pytest.fixture()
def all_on(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    for flag in ("RAIN_MEAN", "TEMPERATURE_MEAN", "TEMPERATURE_MEAN_LATER", "WIND_DIRECTION_MEAN", "GUST_MEAN"):
        monkeypatch.setenv(f"VIGIE_{flag}", "1")
    means_told.clear()
    return sim_clock


def steps() -> dict[str, str]:
    """The only step of each forecast told once."""
    out = {}
    for name, counts in means_told.last_hour().items():
        (out[name],) = [step for step, n in counts.items() if n]
    return out


@pytest.mark.parametrize(
    ("missing", "temperature", "beyond"),
    [((), "full", "full"), ((IFS,), "short", "short"), ((GFS,), "short", "full"), ((AIFS,), "full", "served"), ((ICON, AIFS), "served", "served")],
)
async def test_the_steps_of_the_temperature(all_on: SimClock, tmp_path: Path, missing: tuple[str, ...], temperature: str, beyond: str) -> None:
    world = later.World()
    world.no_hour |= {(model, day, 13) for model in missing for day in (2, 5)}
    before = MEANS_TOLD_TOTAL.labels(forecast="temperature", step=temperature)._value.get()
    await point_of(world, tmp_path)
    told = steps()
    assert (told["temperature"], told["temperature_later"]) == (temperature, beyond)
    assert MEANS_TOLD_TOTAL.labels(forecast="temperature", step=temperature)._value.get() == before + 1


@pytest.mark.parametrize(("missing", "step"), [((), "full"), (winds.WORLD[:1], "short"), (winds.WORLD, "served")])
async def test_the_steps_of_the_wind(all_on: SimClock, tmp_path: Path, missing: tuple[str, ...], step: str) -> None:
    world = winds.World()
    world.no_hour |= {(model, 2, 13) for model in missing}
    await winds.point_of(world, tmp_path)
    assert steps()["wind_direction"] == step


async def test_an_instance_that_does_not_answer(all_on: SimClock, tmp_path: Path) -> None:
    world = winds.World()
    world.refuse_wind = world.refuse_mean = True
    await winds.point_of(world, tmp_path)
    assert steps() == dict.fromkeys(("rain", "temperature", "temperature_later", "wind_direction", "gusts"), "served")


def provider(name: str, state: CircuitState) -> ProviderHealth:
    fields: dict[str, Any] = {"provider_id": name, "healthy": True, "circuit_state": state}
    return ProviderHealth.model_construct(**fields)


@pytest.mark.parametrize(
    ("out", "status"),
    [
        ((), "ok"),
        (("other_1",), "ok"),
        *(((name,), "degraded") for name in CORE_SOURCES),
        (("other_1", "other_2", "other_3"), "degraded"),
        (("meteofrance_weather", "open_meteo_hd"), "down"),
        (tuple(f"other_{n}" for n in range(6)), "down"),
    ],
)
def test_the_status_says_it(out: tuple[str, ...], status: str) -> None:
    names = [*CORE_SOURCES, *(f"other_{n}" for n in range(9))]
    assert health_status([provider(name, CircuitState.OPEN if name in out else CircuitState.CLOSED) for name in names]) == status


def test_no_source_at_all() -> None:
    assert health_status([]) == "down"
