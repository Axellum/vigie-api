"""DMI (``dmi_stations``): the latest 10-minute wind of the stations of Denmark, Greenland and the Faroe Islands, read from recorded
answers (ADR 0065)."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors import dmi_stations as dmi
from app.services import station_wind
from app.services.fires import parse_bbox
from tests.helpers import SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "dmi_stations"
ANSWERS = {name: json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8")) for name in dmi.PARAMETERS}
STATIONS = json.loads((FIXTURES / "stations.json").read_text(encoding="utf-8"))
MEASURED = int(datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc).timestamp())


class Api:
    """DMI's metObs API as recorded, recording every request."""

    def __init__(self) -> None:
        self.asked: Counter[str] = Counter()

    def answer(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        if url == dmi.STATIONS_URL:
            self.asked["stations"] += 1
            assert request.url.params["status"] == "Active" and request.url.params["datetime"].endswith("Z")
            return httpx.Response(200, json=STATIONS)
        if url == dmi.OBSERVATIONS_URL:
            parameter = request.url.params["parameterId"]
            self.asked[parameter] += 1
            assert request.url.params["period"] == "latest-10-minutes"
            return httpx.Response(200, json=ANSWERS[parameter])
        return httpx.Response(404)

    def collector(self) -> dmi.DmiStationsCollector:
        return dmi.DmiStationsCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


def test_the_list_keeps_the_version_of_each_station_valid_now() -> None:
    places = dmi.parse_stations(STATIONS)
    assert sorted(places) == ["04234", "06011", "06041", "06180"]
    # two versions of Copenhagen airport: the one from 2024-11-14 (12.6454) is kept, not the one of 2019 (12.6455)
    assert places["06180"] == dmi.Place("Københavns Lufthavn", 55.614, 12.6454, 5, 10.0)
    assert places["06041"].anemometer_m == 11.0 and places["04234"].anemometer_m is None
    with pytest.raises(ValueError, match="no station"):
        dmi.parse_stations({"type": "FeatureCollection", "features": []})


def test_the_three_parameters_are_one_reading_per_station() -> None:
    readings = dmi.parse_observations(ANSWERS, dmi.parse_stations(STATIONS))
    assert sorted(readings) == ["DK-04234", "DK-06011", "DK-06041", "DK-06180", "DK-06193"]
    skagen = readings["DK-06041"]
    assert (skagen.wind_speed_kmh, skagen.wind_gust_kmh, skagen.wind_from_deg) == (30.1, 35.7, 199)  # 8.36 and 9.92 m/s
    assert (skagen.name, skagen.alt_m, skagen.anemometer_m, skagen.measured_utc) == ("Skagen Fyr", 3, 11.0, MEASURED)
    assert readings["DK-06011"].wind_gust_kmh is None  # Tórshavn sent no wind_max
    unlisted = readings["DK-06193"]  # not in the list: placed where its observation says, with no name
    assert unlisted.name is None and unlisted.alt_m is None and unlisted.lat is not None


def test_a_calm_direction_is_none_and_a_value_of_another_time_is_not_mixed() -> None:
    answers = json.loads(json.dumps(ANSWERS))
    answers["wind_dir"]["features"][0]["properties"]["value"] = 0  # "0 means calm"
    first = answers["wind_dir"]["features"][0]["properties"]["stationId"]
    answers["wind_max"]["features"][0]["properties"]["observed"] = "2026-11-30T09:50:00Z"
    gust_of = answers["wind_max"]["features"][0]["properties"]["stationId"]
    readings = dmi.parse_observations(answers, dmi.parse_stations(STATIONS))
    assert readings[f"DK-{first}"].wind_from_deg is None
    assert readings[f"DK-{gust_of}"].wind_gust_kmh is None


def test_an_answer_that_is_not_geojson_is_refused() -> None:
    with pytest.raises(ValueError, match="FeatureCollection"):
        dmi.parse_observations({**ANSWERS, "wind_speed": {"error": "maintenance"}}, {})


def test_the_cache_lasts_until_the_observations_of_the_next_10_minutes_are_in() -> None:
    assert dmi.seconds_to_next_observation(MEASURED + 120) == 540  # 10:02 -> 10:11
    assert dmi.seconds_to_next_observation(MEASURED + 30) == 60  # at least a minute


def test_a_day_of_the_map_costs_three_requests_every_10_minutes_and_the_list_once(sim_clock: SimClock) -> None:
    api = Api()
    networks = [station_wind.Network(dmi.NETWORK, api.collector())]
    world = parse_bbox("-180,-90,180,90")
    sim_clock.advance(MEASURED + 60 - sim_clock.time())

    async def day() -> None:
        for _ in range(24 * 20):
            await station_wind.wind_map(networks, world, sim_clock.time())
            sim_clock.advance(180)

    asyncio.run(day())
    assert api.asked["stations"] == 1
    assert {api.asked[p] for p in dmi.PARAMETERS} == {api.asked["wind_speed"]} and 143 <= api.asked["wind_speed"] <= 145
    assert sum(api.asked.values()) <= 600 * 0.9  # the ceiling of app/collectors/budget.py


def test_the_map_shows_the_danish_stations_with_their_credit(sim_clock: SimClock) -> None:
    api = Api()
    networks = [station_wind.meteofrance(None), station_wind.Network(dmi.NETWORK, api.collector())]
    sim_clock.advance(MEASURED + 300 - sim_clock.time())
    answer = asyncio.run(station_wind.wind_map(networks, parse_bbox("8,54,16,58"), sim_clock.time()))
    assert answer.status == "ok" and [s.id for s in answer.stations][:1] == ["DK-06041"]
    assert answer.stations[0].anemometer_m == 11.0 and answer.stations[0].age_minutes == 5
    assert answer.licence == "CC BY 4.0" and answer.attribution.startswith("Source: DMI")
