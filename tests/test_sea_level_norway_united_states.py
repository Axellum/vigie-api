"""The tide gauges of Norway (Kartverket) and the United States (NOAA CO-OPS) on ``GET /v1/stations/sea-level`` (ADR 0072), read
from recorded answers."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors import coops_sea_level as coops
from app.collectors import kartverket_sea_level as kartverket
from app.services import sea_level
from app.services.fires import parse_bbox

FIXTURES = Path(__file__).parent / "fixtures"
KARTVERKET = (FIXTURES / "kartverket_sea_level" / "stationdata.xml").read_bytes()
COOPS_LATEST = (FIXTURES / "coops_sea_level" / "latest.csv").read_bytes()
COOPS_STATIONS = json.loads((FIXTURES / "coops_sea_level" / "stations.json").read_text(encoding="utf-8"))
KV_MEASURED = int(datetime(2026, 11, 30, 16, 50, tzinfo=timezone.utc).timestamp())
US_MEASURED = int(datetime(2026, 11, 30, 16, 48, tzinfo=timezone.utc).timestamp())
NORWAY = "4,57,32,81"
NEW_YORK = "-74.1,40.6,-73.9,40.8"


class KartverketApi:
    """Kartverket's water level API as recorded, recording every request."""

    def __init__(self, content: bytes = KARTVERKET) -> None:
        self.content = content
        self.asked: list[httpx.Request] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        return httpx.Response(200, content=self.content)

    def collector(self) -> kartverket.KartverketSeaLevelCollector:
        return kartverket.KartverketSeaLevelCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


class CoopsApi:
    """CO-OPS' Sensor Observation Service and metadata API as recorded, recording every request."""

    def __init__(self) -> None:
        self.asked: Counter[str] = Counter()
        self.requests: list[httpx.Request] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        url = str(request.url).split("?")[0]
        if url == coops.STATIONS_URL:
            self.asked["stations"] += 1
            return httpx.Response(200, json=COOPS_STATIONS)
        if url == coops.SOS_URL:
            self.asked["latest"] += 1
            return httpx.Response(200, content=COOPS_LATEST)
        return httpx.Response(404)

    def collector(self) -> coops.CoopsSeaLevelCollector:
        return coops.CoopsSeaLevelCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


# ---------------------------------------------------------------------------- Kartverket


def test_kartverket_reads_every_permanent_gauge_with_its_prediction_of_the_same_time() -> None:
    readings = kartverket.parse_stationdata(KARTVERKET)
    assert len(readings) == 32 and all(r.measured_utc == KV_MEASURED for r in readings.values())
    andenes = readings["NO-ANX"]
    assert (andenes.name, andenes.level_m, andenes.predicted_m) == ("Andenes", 0.885, 0.826)
    assert (andenes.lat, andenes.lon) == (69.32607, 16.13485)
    assert (readings["NO-BGO"].level_m, readings["NO-BGO"].predicted_m) == (0.47, 0.205)
    assert all(r.predicted_m is not None for r in readings.values())
    # Kaupanger sent predictions only (its real-time data "may be delayed"): no measure, not listed
    assert "NO-KAZ" not in readings


def test_kartverket_a_prediction_of_another_time_is_not_the_prediction_of_the_measure() -> None:
    text = KARTVERKET.decode()
    # Andenes's prediction of 16:50 removed: its measure of 16:50 has no prediction, never the one of 16:40
    text = text.replace('<waterlevel value="82.6" time="2026-11-30T16:50:00+00:00" flag="pre"/>', "", 1)
    andenes = kartverket.parse_stationdata(text.encode())["NO-ANX"]
    assert andenes.level_m == 0.885 and andenes.predicted_m is None


def test_kartverket_a_value_not_observed_is_not_a_measure() -> None:
    text = KARTVERKET.decode().replace(
        '<waterlevel value="88.5" time="2026-11-30T16:50:00+00:00" flag="obs"/>',
        '<waterlevel value="88.5" time="2026-11-30T16:50:00+00:00" flag="est"/>',
        1,
    )
    andenes = kartverket.parse_stationdata(text.encode())["NO-ANX"]
    assert andenes.measured_utc == KV_MEASURED - 600 and andenes.level_m == 0.902 and andenes.predicted_m == 0.843


def test_kartverket_another_unit_or_reference_is_a_changed_format() -> None:
    with pytest.raises(ValueError, match="not cm against MSL"):
        kartverket.parse_stationdata(KARTVERKET.replace(b'reflevelcode="MSL"', b'reflevelcode="CD"', 1))
    with pytest.raises(ValueError, match="no stationdata"):
        kartverket.parse_stationdata(b"<tide><error>x</error></tide>")


@pytest.mark.asyncio
async def test_kartverket_asks_every_gauge_once_every_10_minutes(sim_clock) -> None:  # type: ignore[no-untyped-def]
    api = KartverketApi()
    collector = api.collector()
    latest = await collector.fetch_latest()
    assert len(latest.readings) == 32 and latest.stale is False
    await collector.fetch_latest()  # within the 10 minutes: nothing asked
    assert len(api.asked) == 1
    params = api.asked[0].url.params
    assert (params["tide_request"], params["datatype"], params["refcode"], params["interval"], params["tzone"]) == (
        "stationdata",
        "all",
        "msl",
        "10",
        "0",
    )
    assert "stationcode" not in params  # every permanent gauge in one request
    assert len(params["fromtime"]) == 16 and params["fromtime"] < params["totime"]
    sim_clock.advance(kartverket.TEN_MINUTES_S + 1)
    await collector.fetch_latest()
    assert len(api.asked) == 2


def test_the_surge_is_the_measure_minus_the_prediction_calculated_by_vigie() -> None:
    networks = [sea_level.Network(kartverket.NETWORK, KartverketApi().collector())]
    answer = asyncio.run(sea_level.sea_level_map(networks, parse_bbox(NORWAY), KV_MEASURED + 7 * 60))
    assert answer.status == "ok" and answer.count == 32
    gauges = {g.id: g for g in answer.gauges}
    assert (gauges["NO-ANX"].predicted_m, gauges["NO-ANX"].surge_m) == (0.826, 0.059)
    assert gauges["NO-BGO"].surge_m == 0.265
    assert gauges["NO-NYA"].surge_m == -0.15  # Ny-Ålesund, below its prediction
    assert {g.datum for g in answer.gauges} == {"mean sea level (Kartverket)"}
    assert "surge_m" in answer.derived
    assert "Norwegian Mapping Authority, Hydrographic Service" in answer.attribution and answer.licence == "CC BY 4.0"


# ---------------------------------------------------------------------------- NOAA CO-OPS


def test_coops_reads_every_active_gauge_named_by_the_list() -> None:
    names = coops.parse_stations(COOPS_STATIONS)
    assert len(names) == 303 and names["8518750"] == "The Battery"
    readings = coops.parse_latest(COOPS_LATEST, names)
    assert len(readings) == 239 and all(r.name for r in readings.values())
    battery = readings["US-8518750"]
    assert (battery.level_m, battery.measured_utc, battery.lat, battery.lon) == (0.866, US_MEASURED, 40.7006, -74.0142)
    assert readings["US-8443970"].level_m == -0.074  # Boston, below mean sea level
    assert all(r.predicted_m is None for r in readings.values())
    assert Counter(r.measured_utc for r in readings.values()) == Counter({US_MEASURED: 180, US_MEASURED - 360: 59})


def test_coops_a_gauge_the_list_does_not_hold_has_no_name_and_another_datum_is_left_out() -> None:
    readings = coops.parse_latest(COOPS_LATEST, {})
    assert len(readings) == 239 and all(r.name is None for r in readings.values())
    text = COOPS_LATEST.decode()
    line = next(row for row in text.splitlines() if ":8518750," in row)
    other = text.replace(line, line.replace("urn:ioos:def:datum:noaa::MSL", "urn:ioos:def:datum:noaa::MLLW"))
    assert "US-8518750" not in coops.parse_latest(other.encode(), {})


def test_coops_an_answer_that_is_not_the_csv_is_a_changed_format() -> None:
    exception = b'<?xml version="1.0"?><ows:ExceptionReport><ows:Exception exceptionCode="x"/></ows:ExceptionReport>'
    with pytest.raises(ValueError, match="columns"):
        coops.parse_latest(exception, {})
    with pytest.raises(ValueError, match="no stations"):
        coops.parse_stations({"error": {"message": "x"}})


@pytest.mark.asyncio
async def test_coops_asks_the_latest_every_6_minutes_and_the_names_once_a_day(sim_clock) -> None:  # type: ignore[no-untyped-def]
    api = CoopsApi()
    collector = api.collector()
    latest = await collector.fetch_latest()
    assert len(latest.readings) == 239
    await collector.fetch_latest()
    assert api.asked == Counter({"stations": 1, "latest": 1})
    sos = next(r for r in api.requests if str(r.url).startswith(coops.SOS_URL))
    assert sos.url.params["result"] == "VerticalDatum==urn:ioos:def:datum:noaa::MSL" and "eventTime" not in sos.url.params
    assert sos.url.params["offering"] == "urn:ioos:network:NOAA.NOS.CO-OPS:WaterLevelActive" and sos.url.params["unit"] == "Meters"
    sim_clock.advance(coops.SIX_MINUTES_S + 1)
    await collector.fetch_latest()
    assert api.asked == Counter({"stations": 1, "latest": 2})


def test_coops_on_the_map_has_no_prediction_and_so_no_surge() -> None:
    networks = [sea_level.Network(coops.NETWORK, CoopsApi().collector())]
    answer = asyncio.run(sea_level.sea_level_map(networks, parse_bbox(NEW_YORK), US_MEASURED + 5 * 60))
    battery = next(g for g in answer.gauges if g.id == "US-8518750")
    assert (battery.name, battery.level_m, battery.predicted_m, battery.surge_m, battery.age_minutes) == ("The Battery", 0.866, None, None, 5)
    assert battery.datum == "mean sea level (NOAA CO-OPS)"
    assert "CO-OPS" in answer.attribution and "preliminary" in answer.attribution and answer.licence == "Public domain (U.S. Government)"
