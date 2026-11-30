"""The sea level measured by the tide gauges of other countries' national services (``GET /v1/stations/sea-level``, ADR 0072), read
from recorded answers: DMI (Denmark) and FMI (Finland)."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import clock
from app.collectors import dmi_sea_level as dmi
from app.collectors import fmi_sea_level as fmi
from app.collectors import sea_level_registry
from app.main import aggregator, app
from app.services import sea_level
from app.services.fires import parse_bbox

FIXTURES = Path(__file__).parent / "fixtures"
DMI_ANSWERS = {p: json.loads((FIXTURES / "dmi_sea_level" / f"{p}.json").read_text(encoding="utf-8")) for p in dmi.PARAMETERS}
DMI_STATIONS = json.loads((FIXTURES / "dmi_sea_level" / "stations.json").read_text(encoding="utf-8"))
FMI_COVERAGE = (FIXTURES / "fmi_sea_level" / "multipointcoverage.xml").read_bytes()
MEASURED = int(datetime(2026, 11, 30, 16, 40, tzinfo=timezone.utc).timestamp())
NOW = MEASURED + 7 * 60
NORDIC = "3,53,32,71"


class DmiApi:
    """DMI's oceanObs API as recorded, recording every request."""

    def __init__(self) -> None:
        self.asked: Counter[str] = Counter()

    def answer(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        if url == dmi.STATIONS_URL:
            self.asked["stations"] += 1
            assert request.url.params["status"] == "Active" and request.url.params["datetime"].endswith("Z")
            return httpx.Response(200, json=DMI_STATIONS)
        if url == dmi.OBSERVATIONS_URL:
            parameter = request.url.params["parameterId"]
            self.asked[parameter] += 1
            assert request.url.params["datetime"].endswith("Z/..")
            return httpx.Response(200, json=DMI_ANSWERS[parameter])
        return httpx.Response(404)

    def collector(self) -> dmi.DmiSeaLevelCollector:
        return dmi.DmiSeaLevelCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


class FmiApi:
    """FMI's WFS as recorded, recording every request."""

    def __init__(self) -> None:
        self.asked: list[httpx.Request] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        return httpx.Response(200, content=FMI_COVERAGE)

    def collector(self) -> fmi.FmiSeaLevelCollector:
        return fmi.FmiSeaLevelCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


# ---------------------------------------------------------------------------- DMI


def test_dmi_list_keeps_the_version_of_each_gauge_valid_now() -> None:
    gauges = dmi.parse_stations(DMI_STATIONS)
    assert sorted(gauges) == ["20302", "30017", "30333", "30336", "9007101"]
    # two versions of Copenhagen harbour: the one valid since 2023-12-19 (55.6894) is kept, not the one of 2011 (55.7043)
    assert gauges["30336"] == dmi.Gauge("Københavns Havn", 55.6894, 12.5997, "DMI")
    assert gauges["9007101"].owner == "Kystdirektoratet / Coastal Authority"
    with pytest.raises(ValueError, match="no gauge"):
        dmi.parse_stations({"type": "FeatureCollection", "features": []})


def test_dmi_reads_sealev_dvr_first_then_sea_reg_of_dmi_and_the_coastal_authority() -> None:
    readings = dmi.parse_observations(DMI_ANSWERS, dmi.parse_stations(DMI_STATIONS))
    assert sorted(readings) == ["DK-26457", "DK-30017", "DK-30333", "DK-30336", "DK-9007101"]
    assert {gid: r.level_m for gid, r in readings.items()} == {
        "DK-30017": 0.03,  # Hornbæk: sealev_dvr 3 cm, not its sea_reg of 2 cm
        "DK-30336": 0.09,
        "DK-30333": 0.08,  # Kastrup II, a DMI gauge with sea_reg only
        "DK-9007101": 0.71,  # Mandø I, the Coastal Authority's
        "DK-26457": 0.15,
    }
    assert all(r.measured_utc == MEASURED and r.predicted_m is None for r in readings.values())
    # Ålborg Øst I (harbours and municipalities) sent sea_reg, whose reference DMI does not state: left out
    assert "DK-20302" not in readings
    # Fynshav I is not in the list: placed where its observation says, without a name, from its sealev_dvr only
    unlisted = readings["DK-26457"]
    assert unlisted.name is None and (unlisted.lat, unlisted.lon) == (54.9944, 9.9856)


def test_dmi_a_value_missing_or_unlisted_is_skipped_never_guessed() -> None:
    answers = json.loads(json.dumps(DMI_ANSWERS))
    for feature in answers["sealev_dvr"]["features"]:
        if feature["properties"]["stationId"] == "30336":
            feature["properties"]["value"] = None
    answers["sea_reg"]["features"] = [f for f in answers["sea_reg"]["features"] if f["properties"]["stationId"] != "30336"]
    readings = dmi.parse_observations(answers, dmi.parse_stations(DMI_STATIONS))
    assert "DK-30336" not in readings
    with pytest.raises(ValueError, match="FeatureCollection"):
        dmi.parse_observations({"sealev_dvr": {"error": "x"}, "sea_reg": DMI_ANSWERS["sea_reg"]}, {})


@pytest.mark.asyncio
async def test_dmi_asks_two_parameters_every_10_minutes_and_the_list_once_a_day(sim_clock) -> None:  # type: ignore[no-untyped-def]
    api = DmiApi()
    collector = api.collector()
    latest = await collector.fetch_latest()
    assert len(latest.readings) == 5 and latest.stale is False
    await collector.fetch_latest()  # within the 10 minutes: nothing asked
    assert api.asked == Counter({"stations": 1, "sealev_dvr": 1, "sea_reg": 1})
    sim_clock.advance(dmi.TEN_MINUTES_S + 60)
    await collector.fetch_latest()
    assert api.asked == Counter({"stations": 1, "sealev_dvr": 2, "sea_reg": 2})


def test_dmi_next_read_waits_for_the_next_publication() -> None:
    assert dmi.seconds_to_next_observation(MEASURED + 30) == 60.0  # xx:40:30 -> at least a minute
    assert dmi.seconds_to_next_observation(MEASURED + 120) == 540.0  # xx:42 -> xx:51


# ---------------------------------------------------------------------------- FMI


def test_fmi_reads_the_14_gauges_with_their_names_in_metres() -> None:
    readings = fmi.parse_coverage(FMI_COVERAGE)
    assert len(readings) == 14
    assert readings["FI-132310"].name == "Helsinki Kaivopuisto" and readings["FI-132310"].level_m == 0.004  # 4 mm
    assert readings["FI-100539"].name == "Kemi Ajos" and readings["FI-100539"].level_m == 0.401
    assert readings["FI-134225"].level_m == -0.068  # Turku: below the theoretical mean water
    assert all(r.measured_utc == MEASURED for r in readings.values())


def test_fmi_a_nan_is_a_value_not_sent_and_the_latest_time_is_kept() -> None:
    text = FMI_COVERAGE.decode()
    open_tag, close_tag = "<gml:doubleOrNilReasonTupleList>", "</gml:doubleOrNilReasonTupleList>"
    head, rest = text.split(open_tag)
    values, tail = rest.split(close_tag)
    numbers = values.split()
    # the values of Kemi Ajos are the first three of the list (16:20, 16:30, 16:40): its last one becomes NaN
    assert fmi.parse_coverage(FMI_COVERAGE)["FI-100539"].level_m == float(numbers[2]) / 1000
    numbers[2] = "NaN"
    kemi = fmi.parse_coverage(f"{head}{open_tag}{' '.join(numbers)}{close_tag}{tail}".encode())["FI-100539"]
    assert kemi.measured_utc == MEASURED - 600 and kemi.level_m == float(numbers[1]) / 1000


def test_fmi_another_field_is_a_changed_format() -> None:
    with pytest.raises(ValueError, match="fields"):
        fmi.parse_coverage(FMI_COVERAGE.replace(b'name="WATLEV"', b'name="WLEVN2K_PT1S_INSTANT"'))


@pytest.mark.asyncio
async def test_fmi_asks_one_coverage_with_an_end_time(sim_clock) -> None:  # type: ignore[no-untyped-def]
    api = FmiApi()
    latest = await api.collector().fetch_latest()
    assert len(latest.readings) == 14
    params = api.asked[0].url.params
    assert params["storedquery_id"] == fmi.STORED_QUERY and params["parameters"] == "WATLEV" and params["timestep"] == "10"
    assert params["starttime"] < params["endtime"]


# ---------------------------------------------------------------------------- the registry and the route


def test_the_networks_are_chosen_by_the_environment() -> None:
    assert sea_level_registry.chosen_from_env({}) == ["dmi_sea_level", "fmi_sea_level", "kartverket_sea_level", "coops_sea_level"]
    assert sea_level_registry.chosen_from_env({"VIGIE_SEA_LEVEL_NETWORKS": "none"}) == []
    assert sea_level_registry.chosen_from_env({"VIGIE_SEA_LEVEL_NETWORKS": "fmi_sea_level, nowhere"}) == ["fmi_sea_level"]
    assert "VIGIE_SEA_LEVEL_NETWORKS" in sea_level_registry.off_reason("dmi_sea_level")


def test_the_map_lists_the_gauges_of_the_box_and_says_how_each_network_answered() -> None:
    networks = [
        sea_level.Network(dmi.NETWORK, DmiApi().collector()),
        sea_level.Network(fmi.NETWORK, FmiApi().collector()),
    ]
    clock_now = NOW
    answer = asyncio.run(sea_level.sea_level_map(networks, parse_bbox(NORDIC), clock_now))
    assert answer.status == "ok" and answer.count == 19 and answer.measured_utc == MEASURED
    assert [n.count for n in answer.networks] == [5, 14]
    first = answer.gauges[0]
    assert (first.id, first.source, first.datum, first.age_minutes) == ("DK-26457", "dmi_sea_level", "DVR90", 7)
    assert {g.datum for g in answer.gauges if g.source == "fmi_sea_level"} == {"theoretical mean water (FMI)"}
    assert answer.licence == "CC BY 4.0" and "DMI" in answer.attribution and "Finnish Meteorological Institute" in answer.attribution
    assert answer.derived == ["age_minutes", "measured_utc", "surge_m"]

    helsinki = asyncio.run(sea_level.sea_level_map(networks, parse_bbox("24.8,60.1,25.1,60.2"), clock_now))
    assert [g.id for g in helsinki.gauges] == ["FI-132310"] and "DMI" not in helsinki.attribution

    late = asyncio.run(sea_level.sea_level_map(networks, parse_bbox(NORDIC), MEASURED + 2 * 3600))
    assert late.status == "ok" and late.gauges == []  # every measure is older than max_age_hours


def test_sea_level_route(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "_wall", lambda: NOW)
    client = TestClient(app)

    monkeypatch.setattr(aggregator, "sea_level_networks", {})
    off = client.get("/v1/stations/sea-level", params={"bbox": NORDIC}).json()
    assert off["status"] == "not_configured" and off["gauges"] == []
    assert {n["source"]: n["status"] for n in off["networks"]} == {key: "not_configured" for key in sea_level_registry.FACTORIES}

    from app.collectors.fmi_sea_level import FmiSeaLevelCollector  # unreachable: the tests refuse the network

    monkeypatch.setattr(aggregator, "sea_level_networks", {"dmi_sea_level": DmiApi().collector(), "fmi_sea_level": FmiSeaLevelCollector()})
    on = client.get("/v1/stations/sea-level", params={"bbox": NORDIC})
    assert on.status_code == 200 and on.headers["cache-control"] == "public, max-age=180"
    body = on.json()
    assert body["status"] == "ok" and body["count"] == 5 and body["bbox"] == [3.0, 53.0, 32.0, 71.0]
    assert {n["source"]: n["status"] for n in body["networks"]} == {
        "dmi_sea_level": "ok",
        "fmi_sea_level": "unavailable",
        "kartverket_sea_level": "not_configured",
        "coops_sea_level": "not_configured",
    }
    mando = next(g for g in body["gauges"] if g["id"] == "DK-9007101")
    assert mando == {
        "id": "DK-9007101",
        "source": "dmi_sea_level",
        "name": "Mandø I",
        "lat": 55.2764,
        "lon": 8.5739,
        "measured_utc": MEASURED,
        "age_minutes": 7,
        "level_m": 0.71,
        "datum": "DVR90",
        "predicted_m": None,
        "surge_m": None,
    }
    assert "Finnish" not in body["attribution"]

    assert client.get("/v1/stations/sea-level", params={"bbox": "1,2,3"}).status_code == 422
    assert client.get("/v1/stations/sea-level").status_code == 422


def test_a_network_not_read_is_in_the_disabled_sources_of_health(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aggregator, "sea_level_networks", {"fmi_sea_level": FmiApi().collector()})
    off = {entry["provider_id"]: entry for entry in aggregator.disabled_sources()}
    assert off["dmi_sea_level"]["domain"] == "tides" and "VIGIE_SEA_LEVEL_NETWORKS" in off["dmi_sea_level"]["reason"]
    assert "fmi_sea_level" not in off
