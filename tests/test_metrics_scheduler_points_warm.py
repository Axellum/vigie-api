"""The scheduler jobs the alert rules read (``vigie_api_scheduler_job_*``): the read-ahead of the main towns is one of them."""

from __future__ import annotations

import pytest

from app import metrics
from app.main import scheduler
from app.services import points_warm
from tests.conftest import World

OWN_INSTANCE = "https://open-meteo.internal.example/v1/forecast"


def _sample(name: str, **labels: str) -> float | None:
    return metrics.REGISTRY.get_sample_value(name, labels)


def test_the_job_of_the_read_ahead_has_an_interval_when_this_instance_runs_it(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """``AlertLoopSlow`` divides the last duration of a job by its interval, label for label: a job without an interval is not watched."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN_INSTANCE)
    monkeypatch.setattr(scheduler, "running", True)
    metrics.record_scheduler_job("points_warm", 40.0, ok=True)
    assert world.client.get("/internal/metrics").status_code == 200
    interval = _sample("vigie_api_scheduler_job_interval_seconds", job="points_warm")
    last = _sample("vigie_api_scheduler_job_last_duration_seconds", job="points_warm")
    assert interval == points_warm.POINTS_WARM_INTERVAL_S == 840.0
    assert last == 40.0
    assert last / interval < 0.5  # a pass of 40 s is no alert; the rule fires on a pass of more than 420 s


def test_the_job_of_the_read_ahead_has_no_interval_on_an_instance_that_does_not_run_it(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL", raising=False)
    monkeypatch.setattr(scheduler, "running", True)
    assert world.client.get("/internal/metrics").status_code == 200
    assert _sample("vigie_api_scheduler_job_interval_seconds", job="points_warm") is None
    assert _sample("vigie_api_scheduler_job_interval_seconds", job="main") == 90.0  # the other jobs are as they were


def test_the_interval_of_the_read_ahead_goes_with_the_scheduler(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", OWN_INSTANCE)
    monkeypatch.setattr(scheduler, "running", True)
    world.client.get("/internal/metrics")
    assert _sample("vigie_api_scheduler_job_interval_seconds", job="points_warm") == 840.0
    monkeypatch.setattr(scheduler, "running", False)  # a stopped scheduler has no job: every interval is cleared
    world.client.get("/internal/metrics")
    assert _sample("vigie_api_scheduler_job_interval_seconds", job="points_warm") is None
