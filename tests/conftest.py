"""Shared test configuration.

- No test may reach the network: every ``httpx.AsyncClient`` request is refused (only an
  ``httpx.MockTransport``, which answers from Python, is let through), so a collector that is
  not mocked behaves like an unavailable provider.
- The application database is a temporary file, never the developer's ``vigie.db``.
- ``world`` gives a ready-to-use application with every provider mocked by sample data.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

# Must be set before ``app.main`` is imported: it builds the aggregator at import time.
_TEST_DIR = Path(tempfile.mkdtemp(prefix="vigie-tests-"))
os.environ["VIGIE_DB_PATH"] = str(_TEST_DIR / "vigie-tests.db")
for _name in (
    "VIGIE_SCHEDULER",
    "VIGIE_CAP_SENDER",
    "VIGIE_CONTACT",
    "VIGIE_ENABLE_SIMULATION",
    "VIGIE_ENABLE_WATCHED_POINTS_WRITE",
    "VIGIE_ENABLE_SMARTRAVELLER",
    "VIGIE_ADMIN_TOKEN",
    "VIGIE_FIRMS_MAP_KEY",
    "VIGIE_KNMI_API_KEY",
    "VIGIE_METEO_GATEWAY_URL",
):
    os.environ.pop(_name, None)
# The application of the tests does not read NASA FIRMS (it is on by default, 20 MB an hour): the tests of the fires build their own collector.
os.environ["VIGIE_ENABLE_FIRMS"] = "0"
# The tests share one database: an answer kept for a restart by one test would be served to another (ADR 0099). The tests of the
# kept answers turn it on for their own service.
os.environ["VIGIE_KEPT_ANSWERS"] = "0"

from app import clock as app_clock  # noqa: E402
from app.attribution import AIR_QUALITY, FLOOD, SPACE_WEATHER, credit_text  # noqa: E402
from app.collectors.base import BaseCollector, Fetched  # noqa: E402
from app.collectors.meteoalarm import MeteoAlarmFeed  # noqa: E402
from app.collectors.vigieau import parse_zones_v2_payload  # noqa: E402
from app.main import aggregator, app  # noqa: E402
from app.models.schemas import (  # noqa: E402
    AirQualityStatus,
    FloodRiskStatus,
    SimulationRequest,
    SimulationScenario,
    SpaceWeatherStatus,
)
from app.services.aggregator import AggregatorService  # noqa: E402
from app.services.storage_wal import SQLiteWALStorage  # noqa: E402
from tests import samples  # noqa: E402
from tests.helpers import SimClock  # noqa: E402

_REAL_SEND = httpx.AsyncClient.send


@pytest.fixture(autouse=True)
def _no_portal_pacing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The portal pacers (``app/collectors/map_frames.py``) wait for real: no test waits, the tests of the pacer set their own."""
    from app.collectors import map_frames, open_meteo_hosts

    open_meteo_hosts.reset_host_state()
    for pacer in map_frames.PACERS.values():
        monkeypatch.setattr(pacer, "interval_s", 0.0)
        monkeypatch.setattr(pacer, "_next", 0.0)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Refuse every outgoing HTTP request made with httpx, except those answered by ``httpx.MockTransport``.

    A ``MockTransport`` answers from Python and never opens a socket, so a test can simulate a provider
    with it. Any other client, including the ones the collectors create themselves, is refused.
    """

    async def _guard(self: httpx.AsyncClient, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        if isinstance(self._transport, httpx.MockTransport):
            return await _REAL_SEND(self, request, **kwargs)
        raise httpx.ConnectError("network access is disabled in tests", request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", _guard)


@pytest.fixture(autouse=True)
def _answers_kept_whole(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every answer a source of ``KEPT_MAX_AGE_S`` reads in a test is also written and read back as it would be for a restart
    (ADR 0099): the copy must be the same answer, its private attributes and what the collector holds apart included. So each test
    of one of these sources checks that its answers can be kept, with the answers it records."""
    from app.collectors.base import BaseCollector
    from app.collectors.kept import KEPT_MAX_AGE_S
    from tests.helpers import kept_round_trip_problem

    problems: list[str] = []
    record_success = BaseCollector._record_success

    def checked(self: Any, elapsed_ms: float, cache_key: str, data: Any, ttl_seconds: Any = None, validators: Any = None) -> None:
        record_success(self, elapsed_ms, cache_key, data, ttl_seconds, validators)
        if self.provider_id in KEPT_MAX_AGE_S:
            problem = kept_round_trip_problem(self, data)
            if problem is not None:
                problems.append(f"{self.provider_id} ({cache_key}): {problem}")

    monkeypatch.setattr(BaseCollector, "_record_success", checked)
    yield
    assert not problems, "an answer cannot be kept for a restart: " + "; ".join(problems[:3])


# The code that reads a source whose answers are kept with ``fetch()`` and asks right after whether the value was stale
# (``served_stale``, through ``aggregator._served_stale``): the hazards, which list a stale source with its age.
READERS_THAT_ASK_IF_STALE = frozenset({"collect_hazards_reading"})


@pytest.fixture(autouse=True)
def _kept_answers_read_with_their_stale_flag(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A source whose answers are kept for a restart (``KEPT_MAX_AGE_S``, ADR 0099) is read by the code with ``fetch_ex()``, whose
    ``stale`` the answer carries, never with ``fetch()``, which hands out the value alone: a copy read back after a restart would be
    shown as a fresh answer (the pollen index and the sargassum bulletin were, R12). The readers of ``READERS_THAT_ASK_IF_STALE``
    ask the read afterwards. Any other ``fetch()`` of such a source by ``app/`` fails the test that runs it, stale or not."""
    import sys

    from app.collectors.base import BaseCollector
    from app.collectors.kept import KEPT_MAX_AGE_S

    problems: list[str] = []
    fetch = BaseCollector.fetch
    app_dir = str(Path(__file__).resolve().parent.parent / "app")

    def checked(self: Any, *args: Any, **kwargs: Any) -> Any:
        if self.provider_id in KEPT_MAX_AGE_S:
            frame = sys._getframe(1)
            while frame is not None and frame.f_code.co_name.startswith("<"):  # a generator expression or a lambda: its function
                frame = frame.f_back
            if frame is not None and frame.f_code.co_filename.startswith(app_dir):
                if frame.f_code.co_name not in READERS_THAT_ASK_IF_STALE:
                    problems.append(f"{self.provider_id} read with fetch() by {frame.f_code.co_name} ({Path(frame.f_code.co_filename).name})")
        return fetch(self, *args, **kwargs)

    monkeypatch.setattr(BaseCollector, "fetch", checked)
    yield
    assert not problems, "a source whose answers are kept loses its stale flag: " + "; ".join(sorted(set(problems))[:3])


@pytest.fixture(autouse=True)
def _attached_collectors_restored(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test whose application starts (``with TestClient(app)``) attaches the fresh snow of the ski areas it installed to the
    aggregator of the application (``AggregatorService.attach``): the next test finds the list as it was before. The service of the
    fresh snow is built again from the environment of each test (``ski_snowfall.shared`` keeps the one built first)."""
    from app.services import ski_snowfall

    monkeypatch.setattr(aggregator, "_attached", list(aggregator._attached))
    monkeypatch.setattr(aggregator, "_attached_off", list(aggregator._attached_off))
    monkeypatch.setattr(ski_snowfall, "_shared", None)


@pytest.fixture(autouse=True)
def _source_history_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test gets an hourly history of the sources (``aggregator.provider_history``, ADR 0069) that has written nothing yet, as
    it gets a database of its own (``world``). The history remembers what it wrote for each collector, by provider id and ``id()``
    of the object: a collector a test makes after an earlier one was freed can be given its address, and was taken for it. With
    the same counts and a failure in the same second, its hour was not written into the new database at all."""
    from app.services.provider_history import ProviderHistory

    monkeypatch.setattr(aggregator, "provider_history", ProviderHistory(lambda: aggregator.storage, aggregator.get_listed_collectors))


def _sources_of_the_application() -> dict[str, Any]:
    """The sources plugged into the shared aggregator, each under the name of its attribute, and the places left empty (a source that is off)."""
    return {
        name: value
        for name, value in vars(aggregator).items()
        if isinstance(value, BaseCollector) or (value is None and not name.startswith("_"))
    }


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown() -> Iterator[None]:
    """Every test uses the one aggregator of the application: a source a test puts there (or takes away) must be gone once the test
    is over, or the next test of the process reads it. A fixture could not see that, as ``monkeypatch`` may undo its work after it."""
    try:
        yield
    except BaseException as error:
        if left := _put_the_sources_back():
            error.add_note(left)
        raise
    left = _put_the_sources_back()
    assert not left, left


def _put_the_sources_back() -> str:
    """Undo what the test left on the shared aggregator, so that the next one does not pay for it, and say what it was."""
    now = vars(aggregator)
    changed = sorted(name for name, source in _SOURCES.items() if now.get(name) is not source)
    changed += sorted(name for name, value in now.items() if name not in _SOURCES and isinstance(value, BaseCollector))
    for name in changed:
        setattr(aggregator, name, _SOURCES.get(name))
    return f"the test left the shared aggregator with other sources (use monkeypatch.setattr): {', '.join(changed)}" if changed else ""


_SOURCES = _sources_of_the_application()


@pytest.fixture()
def day_of(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Sets the wall clock of the collectors to the time (ISO 8601) at which a recorded answer was read: an old one is refused."""

    def set_wall(stamp: str) -> None:
        monkeypatch.setattr(app_clock, "_wall", lambda: datetime.fromisoformat(stamp).timestamp())

    return set_wall


@pytest.fixture()
def sim_clock(monkeypatch: pytest.MonkeyPatch) -> SimClock:
    """A simulated clock installed as the time source of the collectors (cache lifetimes, HTTP dates)."""
    clock = SimClock()
    monkeypatch.setattr(app_clock, "_monotonic", clock.monotonic)
    monkeypatch.setattr(app_clock, "_wall", clock.time)

    async def in_place(function: Any, *args: Any) -> Any:
        """A thread takes real time that a simulated day does not wait for: the work is done in place."""
        return function(*args)

    monkeypatch.setattr(app_clock, "_blocking", in_place)

    async def pass_time(seconds: float) -> None:
        """A wait of the pacing of the portal requests moves the simulated clock (so that the budgets see the real spacing)."""
        target = clock.now + seconds  # several waiters sleep in parallel: the clock goes to the latest wake-up, it does not add them up
        await asyncio.sleep(0)
        clock.now = max(clock.now, target)

    monkeypatch.setattr(app_clock, "_sleep", pass_time)
    from app.collectors import map_frames

    for service, pacer in map_frames.PACERS.items():  # the real spacing, on the simulated clock
        monkeypatch.setattr(pacer, "interval_s", 60.0 / map_frames.PORTAL_REQUESTS_PER_MINUTE[service])
    return clock


@pytest.fixture()
def simulation_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable ``POST /v1/simulate`` for the test (it is off unless ``VIGIE_ENABLE_SIMULATION`` is set)."""
    monkeypatch.setenv("VIGIE_ENABLE_SIMULATION", "1")


@pytest.fixture()
def watched_points_write_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable ``POST`` / ``DELETE`` of ``/v1/watched-points`` for the test (off unless ``VIGIE_ENABLE_WATCHED_POINTS_WRITE`` is set)."""
    monkeypatch.setenv("VIGIE_ENABLE_WATCHED_POINTS_WRITE", "1")


@dataclass
class World:
    """The application under test with every provider mocked."""

    aggregator: AggregatorService
    client: TestClient
    weather: dict[str, Any]


@pytest.fixture()
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    """Application with an isolated database and sample data for every provider."""
    store = SQLiteWALStorage(db_path=tmp_path / "api.db")
    monkeypatch.setattr(aggregator, "storage", store)
    aggregator.refresh_zones_from_storage()
    aggregator.trigger_simulation(SimulationRequest(scenario=SimulationScenario.CLEAR))

    weather = samples.parsed_open_meteo()
    monkeypatch.setattr(aggregator.usgs, "fetch", AsyncMock(return_value=[]))
    monkeypatch.setattr(aggregator.emsc, "fetch", AsyncMock(return_value=[]))
    monkeypatch.setattr(aggregator.emsc_regional, "fetch", AsyncMock(return_value=[]))
    monkeypatch.setattr(aggregator.gdacs, "fetch", AsyncMock(return_value=[]))
    monkeypatch.setattr(aggregator.noaa_nws, "fetch", AsyncMock(return_value=[]))
    monkeypatch.setattr(aggregator.volcano, "fetch", AsyncMock(return_value=[]))
    monkeypatch.setattr(aggregator.nhc, "fetch", AsyncMock(return_value=[]))
    monkeypatch.setattr(aggregator.jtwc, "fetch", AsyncMock(return_value=[]))
    monkeypatch.setattr(aggregator.tsunami, "fetch", AsyncMock(return_value=[]))
    # No official warnings unless a test puts some (the sources of the vigilances are the same providers).
    monkeypatch.setattr(aggregator.noaa_nws, "fetch_vigilances", AsyncMock(return_value=Fetched([])))
    monkeypatch.setattr(aggregator.tsunami, "fetch_vigilances", AsyncMock(return_value=Fetched([])))
    monkeypatch.setattr(
        aggregator.meteoalarm,
        "fetch_country",
        AsyncMock(side_effect=lambda country, **_: Fetched(MeteoAlarmFeed(country=country, updated_utc=None, vigilances=()))),
    )
    monkeypatch.setattr(aggregator.open_meteo, "fetch_point", AsyncMock(return_value=weather))
    monkeypatch.setattr(aggregator.met_norway, "fetch_point", AsyncMock(side_effect=RuntimeError("down")))
    monkeypatch.setattr(
        aggregator.air_quality,
        "fetch_air_quality",
        AsyncMock(
            return_value=AirQualityStatus(
                european_aqi=31,
                us_aqi=42,
                pm2_5_ugm3=8.0,
                pm10_ugm3=14.0,
                uv_index=3.0,
                dust_ugm3=1.0,
                attribution=credit_text(*AIR_QUALITY),  # what the collector's parser sets
            )
        ),
    )
    monkeypatch.setattr(
        aggregator.flood,
        "fetch_flood_risk",
        AsyncMock(
            return_value=FloodRiskStatus(
                river_discharge_m3s=42.0,
                river_discharge_mean_m3s=40.0,
                river_discharge_max_m3s=46.0,
                anomaly_ratio=1.15,
                flood_alert_level=None,
                attribution=credit_text(*FLOOD),
            )
        ),
    )
    monkeypatch.setattr(aggregator.marine, "fetch_marine", AsyncMock(return_value=samples.parsed_marine()))
    monkeypatch.setattr(
        aggregator.swpc,
        "fetch",
        AsyncMock(
            return_value=SpaceWeatherStatus(
                solar_kp=2.3,
                solar_storm_level="G0",
                gps_degraded=False,
                hf_radio_blackout_risk=False,
                attribution=credit_text(*SPACE_WEATHER),
            )
        ),
    )
    monkeypatch.setattr(
        aggregator.rainviewer,
        "fetch",
        AsyncMock(
            return_value={
                "radar_timestamp_utc": 1792334400,
                "radar_tile_url_template": "https://tilecache.rainviewer.com/v2/radar/1792334400/256/{z}/{x}/{y}/2/1_1.png",
            }
        ),
    )
    import json as _json
    from datetime import datetime as _datetime
    from datetime import timezone as _timezone

    from app.collectors.avalanches import (
        parse_euregio_json as _parse_euregio_json,
    )
    from app.collectors.avalanches import (
        parse_slf_geojson as _parse_slf_geojson,
    )
    from app.collectors.vigieau import to_point_status as _to_point_status

    _now_utc = _datetime.fromtimestamp(app_clock.wall(), tz=_timezone.utc)
    _slf_feed = Fetched(
        _parse_slf_geojson(
            _json.loads((Path(__file__).resolve().parent / "fixtures" / "avalanches" / "slf_caaml_en.geojson").read_text(encoding="utf-8")),
            _now_utc,
        )
    )
    _eur_feed = Fetched(
        _parse_euregio_json(
            _json.loads((Path(__file__).resolve().parent / "fixtures" / "avalanches" / "euregio_caaml_en.json").read_text(encoding="utf-8")),
            _now_utc,
            aggregator.euregio_avalanche.region_index,
        )
    )
    monkeypatch.setattr(aggregator.slf_avalanche, "fetch_feed", AsyncMock(return_value=_slf_feed))
    monkeypatch.setattr(aggregator.euregio_avalanche, "fetch_feed", AsyncMock(return_value=_eur_feed))
    import gzip as _gzip

    from app.collectors.nve_avalanche import parse_nve_warnings as _parse_nve_warnings

    _nve_feed = Fetched(
        _parse_nve_warnings(
            _json.loads(
                _gzip.decompress((Path(__file__).resolve().parent / "fixtures" / "avalanches" / "nve_warnings_en_2026-11-30.json.gz").read_bytes())
            ),
            _now_utc,
        )
    )
    monkeypatch.setattr(aggregator.nve_avalanche, "fetch_feed", AsyncMock(return_value=_nve_feed))

    _vigieau_paris = Fetched(
        parse_zones_v2_payload(
            _json.loads((Path(__file__).resolve().parent / "fixtures" / "vigieau" / "zones_v2_paris.json").read_text(encoding="utf-8")),
            snapped_lat=48.86,
            snapped_lon=2.36,
        )
    )
    monkeypatch.setattr(aggregator.vigieau, "fetch_point", AsyncMock(return_value=_vigieau_paris))
    monkeypatch.setattr(
        aggregator.vigieau,
        "fetch_point_status",
        AsyncMock(return_value=_to_point_status(_vigieau_paris.value)),
    )

    yield World(aggregator=aggregator, client=TestClient(app), weather=weather)
    aggregator.trigger_simulation(SimulationRequest(scenario=SimulationScenario.CLEAR))
    store.close()
