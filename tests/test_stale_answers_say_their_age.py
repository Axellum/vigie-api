"""The avalanche bulletins and the nuclear notices served stale say how old they are (``fetched_age_s``), as the other sources do.

They always carried ``stale`` (false when fresh): the age comes right after it, and only when it is true, so a fresh answer reads as
it always did. The case that matters most is the copy kept before a restart (ADR 0099), served up to 48 hours.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.asnr_nuclear import AsnrNuclearNoticesCollector
from app.collectors.avalanches import SLFAvalancheCollector
from app.models.avalanches import AvalancheCellRegion
from tests.helpers import SimClock, make_service, unavailable_client
from tests.test_kept_answers_say_stale import kept, route
from tests.test_nuclear_notices import AFTER_THE_FEED, AsnrHost
from tests.test_nuclear_notices import collector as asnr_collector

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "avalanches"
SLF_VALID_NOW = datetime(2026, 11, 15, 18, 30, 0, tzinfo=timezone.utc)
ZERMATT = (46.0207, 7.7491)
HOUR = 3600


@pytest.fixture(autouse=True)
def _kept_answers_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_KEPT_ANSWERS", "1")


def slf_server() -> httpx.AsyncClient:
    body = (FIXTURES / "slf_caaml_en.geojson").read_bytes()
    return httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body, headers={"ETag": '"e"'})))


def keys_after(body: dict[str, Any], key: str) -> list[str]:
    names = list(body)
    return names[names.index(key) :]


def test_a_slf_bulletin_read_back_after_a_restart_says_its_age_on_the_route_and_at_the_point(
    monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock, tmp_path: Path
) -> None:
    db = tmp_path / "vigie.db"
    sim_clock.now = SLF_VALID_NOW.timestamp() - SimClock.EPOCH
    fresh = route(monkeypatch, "slf_avalanche", kept(SLFAvalancheCollector(http_client=slf_server()), db), "/v1/avalanches", *ZERMATT)
    assert fresh.json()["status"] == "active" and fresh.json()["stale"] is False and "fetched_age_s" not in fresh.json()

    sim_clock.advance(2 * HOUR)
    down = kept(SLFAvalancheCollector(http_client=unavailable_client()), db)
    after = route(monkeypatch, "slf_avalanche", down, "/v1/avalanches", *ZERMATT).json()
    assert (after["status"], after["stale"], after["fetched_age_s"]) == ("active", True, 2 * HOUR)
    assert keys_after(after, "stale")[:2] == ["stale", "fetched_age_s"]  # the age right after the flag
    assert after["bulletins"] == fresh.json()["bulletins"]


@pytest.mark.asyncio
async def test_the_avalanche_summary_of_a_point_says_its_age_when_stale(sim_clock: SimClock, tmp_path: Path) -> None:
    db = tmp_path / "vigie.db"
    sim_clock.now = SLF_VALID_NOW.timestamp() - SimClock.EPOCH
    fresh = await make_service(db, slf_avalanche=kept(SLFAvalancheCollector(http_client=slf_server()), db)).get_avalanche_safe(*ZERMATT)
    assert fresh is not None and fresh.stale is False and "fetched_age_s" not in fresh.model_dump()
    sim_clock.advance(3 * HOUR)
    restarted = make_service(db, slf_avalanche=kept(SLFAvalancheCollector(http_client=unavailable_client()), db))
    summary = await restarted.get_avalanche_safe(*ZERMATT)
    assert summary is not None and (summary.stale, summary.fetched_age_s) == (True, 3 * HOUR)
    assert summary.model_dump()["fetched_age_s"] == 3 * HOUR


def test_the_nuclear_notices_read_back_after_a_restart_say_their_age(
    monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock, tmp_path: Path
) -> None:
    db = tmp_path / "vigie.db"
    sim_clock.now = AFTER_THE_FEED
    fresh = route(monkeypatch, "asnr_nuclear", kept(asnr_collector(AsnrHost()), db), "/v1/nuclear/notices", 49.416, 6.2183).json()
    assert fresh["status"] == "available" and fresh["stale"] is False and "fetched_age_s" not in fresh

    sim_clock.advance(5 * HOUR)
    down = kept(AsnrNuclearNoticesCollector(http_client=unavailable_client()), db)
    after = route(monkeypatch, "asnr_nuclear", down, "/v1/nuclear/notices", 49.416, 6.2183).json()
    assert (after["status"], after["stale"], after["fetched_age_s"]) == ("available", True, 5 * HOUR)
    assert keys_after(after, "stale")[:2] == ["stale", "fetched_age_s"]
    assert after["notices"] == fresh["notices"]


def test_a_cell_region_says_its_age_only_when_stale() -> None:
    region = {"region_id": "FR-BRA-1", "covered_by": "meteofrance_bra", "status": "active"}
    assert "fetched_age_s" not in AvalancheCellRegion(**region, fetched_age_s=60).model_dump()  # not stale: no age, whatever is held
    stale = AvalancheCellRegion(**region, stale=True, fetched_age_s=60).model_dump()
    assert keys_after(stale, "stale")[:2] == ["stale", "fetched_age_s"] and stale["fetched_age_s"] == 60


def test_every_source_whose_answers_are_kept_is_served_in_answers_that_say_their_age() -> None:
    """A source of ``KEPT_MAX_AGE_S`` (ADR 0099) can be served from a copy up to 48 hours old: each answer that carries it says so
    with its age. A source added to the kept ones must be listed here, with the answers it reaches."""
    from app.collectors.kept import KEPT_MAX_AGE_S
    from app.models.avalanches import AvalancheResponse, AvalancheStatus
    from app.models.forecast import HazardForecast
    from app.models.nuclear import NuclearNotices
    from app.models.pollen_index import PollenIndexResponse
    from app.models.sargassum import SargassumGasesResponse
    from app.models.schemas import StaleSource
    from app.models.vigilance import VigilanceCoverage

    warnings = (VigilanceCoverage,)
    avalanches = (AvalancheResponse, AvalancheStatus, AvalancheCellRegion)
    hazards = (StaleSource, HazardForecast)
    answers: dict[str, tuple[type, ...]] = {
        **dict.fromkeys(
            (
                "meteofrance_vigilance", "meteofrance_vigilance_overseas", "vigicrues_flow", "meteoalarm_atom", "dwd_cap",
                "knmi_warnings", "smhi_warnings", "geosphere_warnings", "eccc_alerts", "noaa_nws", "metservice_cap",
            ),
            warnings,
        ),
        **dict.fromkeys(("meteofrance_bra", "slf_avalanche", "euregio_avalanche", "nve_avalanche"), avalanches),
        **dict.fromkeys(("nhc_storms", "jtwc_storms", "tsunami_warning_centers", "gdacs_global"), hazards),
        "atmo_pollen": (PollenIndexResponse,),
        "madininair_sargassum": (SargassumGasesResponse,),
        "asnr_nuclear_notices": (NuclearNotices,),
    }
    assert sorted(answers) == sorted(KEPT_MAX_AGE_S)
    without_age = sorted({model.__name__ for models in answers.values() for model in models if "fetched_age_s" not in model.model_fields})
    assert without_age == []
