"""The rivers and the groundwater near a place (``GET /v1/water/levels``, ADR 0057), from Hub'Eau answers recorded near Nîmes on 2026-11-29
(``tests/fixtures/hubeau``)."""

from __future__ import annotations

import gzip
import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from app.collectors.hubeau import (
    HubEauHydrometryCollector,
    HubEauPiezometryCollector,
    StationReadings,
    parse_daily_levels,
    parse_readings,
    season_rank,
)
from app.models.water_levels import WaterLevelsResponse
from app.services.water_levels import hourly, query_water_levels
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "hubeau"
NIMES = (43.8367, 4.3601)
NOON = datetime(2026, 11, 29, 12, 0, tzinfo=UTC).timestamp()


def _load(name: str) -> object:
    if name.endswith(".gz"):
        return json.loads(gzip.decompress((FIXTURES / name).read_bytes()))
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _at_noon(sim_clock: SimClock) -> None:
    sim_clock.now = NOON - SimClock.EPOCH


def _hubeau(fail_rivers: bool = False, fail_wells: bool = False) -> Provider:
    """Hub'Eau as recorded: the answer by the path, and for the readings by the length of the window asked."""

    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if (fail_rivers and "hydrometrie" in path) or (fail_wells and "niveaux_nappes" in path):
            return httpx.Response(500, text="Internal Server Error")
        if path.endswith("referentiel/stations"):
            return httpx.Response(200, json=_load("hydro_stations_nimes.json"))
        if path.endswith("observations_tr"):
            series = {"V718401501": "hydro_obs_gard_48h.json", "Y351402001": "hydro_obs_bernis_48h.json"}
            code = request.url.params["code_entite"]
            return httpx.Response(206 if code in series else 200, json=_load(series.get(code, "hydro_obs_nearby_6h.json")))
        if path.endswith("obs_elab"):
            name = {"Y351402001": "hydro_qmm_bernis.json"}.get(request.url.params["code_entite"])
            return httpx.Response(200, json=_load(name) if name else {"count": 0, "data": []})
        if path.endswith("niveaux_nappes/stations"):
            return httpx.Response(200, json=_load("piezo_stations_nimes.json"))
        if path.endswith("chroniques_tr"):
            code = request.url.params["code_bss"]
            return httpx.Response(200, json=_load("piezo_tr_courbessac.json") if code == "09652X0199/COURB2" else {"count": 0, "data": []})
        if path.endswith("chroniques"):
            code = request.url.params["code_bss"]
            return httpx.Response(200, json=_load("piezo_chroniques_courbessac.json.gz") if code == "09652X0199/COURB2" else {"count": 0, "data": []})
        return httpx.Response(404, json={"message": "unknown"})

    return Provider(answer=answer)


def test_the_readings_are_in_metres_and_cubic_metres_a_second() -> None:
    readings = parse_readings(_load("hydro_obs_gard_48h.json"))["V718401501"]
    assert readings.height[-1].value == pytest.approx(1.293) and readings.flow[-1].value == pytest.approx(28.2)
    assert readings.height[0].t < readings.height[-1].t  # oldest first


def test_one_point_an_hour() -> None:
    points = hourly(parse_readings(_load("hydro_obs_gard_48h.json"))["V718401501"])
    assert 45 <= len(points) <= 49
    assert all(b.t - a.t == 3600 for a, b in zip(points, points[1:], strict=False))
    assert hourly(StationReadings([], [])) == []


def test_the_level_of_the_season_needs_ten_years() -> None:
    history = parse_daily_levels(_load("piezo_chroniques_courbessac.json.gz"))
    rank = season_rank(history, date(2026, 11, 3), 46.808)
    assert rank is not None
    share, _values, years, first, last = rank
    assert share > 0.9 and years >= 40 and first == "1981" and last == "2025"
    assert season_rank(history[-3000:], date(2026, 11, 3), 46.8) is None  # eight years only
    # The season wraps around the new year: early January compares with late December too.
    assert season_rank([(f"{y}-12-28", 1.0) for y in range(2000, 2012)], date(2026, 1, 5), 2.0) is not None


@pytest.mark.asyncio
async def test_the_answer_near_nimes(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    provider = _hubeau()
    answer = await query_water_levels(
        HubEauHydrometryCollector(http_client=provider.client()), HubEauPiezometryCollector(http_client=provider.client()), lat=NIMES[0], lon=NIMES[1]
    )
    assert answer.status == "available"
    # The main station is the nearest that measures a flow: the Vieux Vistre at Bernis (9 km), before the Gard (11 km).
    main = answer.rivers[0]
    assert main.code == "Y351402001" and main.river == "Le Vieux Vistre" and main.distance_km == pytest.approx(9.3, abs=0.2)
    assert main.flow_m3s == pytest.approx(8.95) and main.trend is not None
    assert len(answer.rivers) == 4 and [r.distance_km for r in answer.rivers[1:]] == sorted(r.distance_km for r in answer.rivers[1:])
    assert answer.rivers[1].code == "Y351402101" and answer.rivers[1].trend == "steady"  # 3.10 to 2.96 dm: under 2 cm
    assert answer.main is not None and answer.main.code == "Y351402001" and answer.main.month == 11 and len(answer.main.series) >= 45
    assert answer.main.month_mean_flow_m3s == pytest.approx(2.34, abs=0.02) and answer.main.month_years == 45
    well = answer.groundwater
    assert well is not None and well.code_bss == "09652X0199/COURB2" and well.season_class == "very_high"
    assert well.depth_m == pytest.approx(6.93) and well.observed_utc == int(datetime(2026, 11, 3, 14, tzinfo=UTC).timestamp())
    assert well.season_low_m is not None and well.season_high_m is not None and well.season_low_m < well.season_median_m < well.season_high_m  # type: ignore[operator]
    assert set(answer.derived) == {"rivers.trend", "main.month_mean_flow_m3s", "groundwater.season_class"}
    assert "Hub'Eau" in answer.attribution and {r.url.host for r in provider.requests} == {"hubeau.eaufrance.fr"}


@pytest.mark.asyncio
async def test_a_second_question_within_ten_minutes_sends_nothing(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    provider = _hubeau()
    hydro, piezo = HubEauHydrometryCollector(http_client=provider.client()), HubEauPiezometryCollector(http_client=provider.client())
    await query_water_levels(hydro, piezo, lat=NIMES[0], lon=NIMES[1])
    sent = provider.count
    sim_clock.now += 300
    await query_water_levels(hydro, piezo, lat=NIMES[0], lon=NIMES[1])
    assert provider.count == sent


@pytest.mark.asyncio
async def test_a_part_that_fails_is_left_out_and_said(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    provider = _hubeau(fail_wells=True)
    answer = await query_water_levels(
        HubEauHydrometryCollector(http_client=provider.client()), HubEauPiezometryCollector(http_client=provider.client()), lat=NIMES[0], lon=NIMES[1]
    )
    assert answer.status == "available" and answer.rivers and answer.groundwater is None
    assert answer.note is not None and "groundwater could not be read" in answer.note
    both = _hubeau(fail_rivers=True, fail_wells=True)
    answer = await query_water_levels(
        HubEauHydrometryCollector(http_client=both.client()), HubEauPiezometryCollector(http_client=both.client()), lat=NIMES[0], lon=NIMES[1]
    )
    assert answer.status == "unavailable" and answer.rivers == []


@pytest.mark.asyncio
async def test_old_readings_are_not_given_as_now(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    sim_clock.now += 2 * 86400  # two days later, the recorded readings are too old
    provider = _hubeau()
    answer = await query_water_levels(
        HubEauHydrometryCollector(http_client=provider.client()), HubEauPiezometryCollector(http_client=provider.client()), lat=NIMES[0], lon=NIMES[1]
    )
    assert answer.rivers == [] and answer.main is None


@pytest.mark.asyncio
async def test_outside_france_no_request_is_sent(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    provider = _hubeau()
    answer = await query_water_levels(
        HubEauHydrometryCollector(http_client=provider.client()), HubEauPiezometryCollector(http_client=provider.client()), lat=51.5, lon=-0.12
    )
    assert answer.status == "outside_coverage" and provider.count == 0


def _failing(end: str, code: str | None = None) -> Provider:
    """Hub'Eau as recorded, but the requests whose path ends with ``end`` (for the well ``code``, when given) fail."""
    recorded = _hubeau().answer
    assert recorded is not None

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(end) and (code is None or request.url.params["code_bss"] == code):
            return httpx.Response(500, text="Internal Server Error")
        return recorded(request)

    return Provider(answer=answer)


async def _near_nimes(provider: Provider) -> WaterLevelsResponse:
    return await query_water_levels(
        HubEauHydrometryCollector(http_client=provider.client()), HubEauPiezometryCollector(http_client=provider.client()), lat=NIMES[0], lon=NIMES[1]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [None, "09652X0199/COURB2"])
async def test_wells_whose_levels_cannot_be_read_are_said_not_read(sim_clock: SimClock, code: str | None) -> None:
    """The list of the wells was read, and not the levels of one that may have some: not the same as a place with no well."""
    _at_noon(sim_clock)
    answer = await _near_nimes(_failing("/chroniques", code))
    assert answer.status == "available" and answer.rivers and answer.groundwater is None
    assert answer.note is not None and "groundwater could not be read" in answer.note


@pytest.mark.asyncio
async def test_a_place_with_no_well_is_not_said_unread(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    recorded = _hubeau().answer
    assert recorded is not None

    def no_well(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 0, "data": []}) if request.url.path.endswith("niveaux_nappes/stations") else recorded(request)

    answer = await _near_nimes(Provider(answer=no_well))
    assert answer.status == "available" and answer.groundwater is None
    assert answer.note is not None and "could not be read" not in answer.note


@pytest.mark.asyncio
async def test_the_month_of_the_main_station_not_read_is_said(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    answer = await _near_nimes(_failing("/obs_elab"))
    assert answer.main is not None and answer.main.series and answer.main.month_mean_flow_m3s is None
    assert answer.note is not None and "mean flow of the month could not be read" in answer.note


@pytest.mark.asyncio
async def test_the_48_hours_of_the_main_station_not_read_are_said(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    recorded = _hubeau().answer
    assert recorded is not None

    def no_series(request: httpx.Request) -> httpx.Response:
        alone = request.url.path.endswith("observations_tr") and "," not in request.url.params["code_entite"]
        return httpx.Response(500) if alone else recorded(request)

    answer = await _near_nimes(Provider(answer=no_series))
    assert answer.main is not None and answer.main.series == [] and answer.main.month_mean_flow_m3s is not None
    assert answer.note is not None and "last 48 hours of the main station could not be read" in answer.note


@pytest.mark.asyncio
async def test_a_well_with_no_daily_level_and_its_hourly_ones_not_read_is_said_not_read(sim_clock: SimClock) -> None:
    _at_noon(sim_clock)
    hourly_down = _failing("/chroniques_tr").answer
    assert hourly_down is not None

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"count": 0, "data": []}) if request.url.path.endswith("/chroniques") else hourly_down(request)

    said = await _near_nimes(Provider(answer=answer))
    assert said.groundwater is None and said.note is not None and "groundwater could not be read" in said.note
