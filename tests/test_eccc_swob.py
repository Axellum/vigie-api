"""ECCC SWOB (``eccc_swob``): the 10-minute wind of the Canadian surface weather stations, read from a recorded answer (ADR 0065)."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors import eccc_swob as swob
from app.services import station_wind
from app.services.fires import parse_bbox
from tests.helpers import SimClock

ANSWER = json.loads((Path(__file__).parent / "fixtures" / "eccc_swob" / "swob-20261130T1000Z.json").read_text(encoding="utf-8"))
AT = int(datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc).timestamp())


def test_the_records_of_an_instant_are_one_reading_per_station() -> None:
    readings = swob.parse_records(ANSWER)
    assert sorted(readings) == ["CA-1018611", "CA-1108291", "CA-2401199", "CA-7041312", "CA-8503249"]
    victoria = readings["CA-1018611"]  # sent twice (minute and hourly files): read once
    assert (victoria.name, victoria.wind_speed_kmh, victoria.wind_gust_kmh, victoria.wind_from_deg) == ("VICTORIA GONZALES CS", 23.3, 35.9, 20)
    assert (victoria.lat, victoria.lon, victoria.alt_m, victoria.measured_utc) == (48.4133, -123.32478, 65, AT)
    assert readings["CA-1108291"].wind_speed_kmh == 13.0  # the minute record has no wind, the hourly one has
    assert readings["CA-8503249"].wind_gust_kmh is None  # Saglek sent no maximum
    calm = readings["CA-7041312"]
    assert calm.wind_speed_kmh == 0.0 and calm.wind_from_deg is None  # calm: no direction


def test_a_wind_in_another_unit_is_refused() -> None:
    changed = json.loads(json.dumps(ANSWER))
    for feature in changed["features"]:
        feature["properties"]["avg_wnd_spd_10m_pst10mts-uom"] = "m/s"
    with pytest.raises(ValueError, match="km/h"):
        swob.parse_records(changed)
    with pytest.raises(ValueError, match="FeatureCollection"):
        swob.parse_records({"error": "maintenance"})


def test_the_instant_asked_is_the_last_10_minutes_two_minutes_old() -> None:
    assert swob.instant(AT + 130) == AT
    assert swob.instant(AT + 90) == AT - 600


def test_a_day_of_the_map_asks_one_instant_every_10_minutes(sim_clock: SimClock) -> None:
    asked: Counter[str] = Counter()

    def answer(request: httpx.Request) -> httpx.Response:
        asked[request.url.params["datetime"]] += 1
        assert "avg_wnd_spd_10m_pst10mts" in request.url.params["properties"]
        return httpx.Response(200, json=ANSWER)

    collector = swob.EcccSwobCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    networks = [station_wind.Network(swob.NETWORK, collector)]
    world = parse_bbox("-180,-90,180,90")

    async def day() -> None:
        for _ in range(24 * 20):
            await station_wind.wind_map(networks, world, sim_clock.time())
            sim_clock.advance(180)

    asyncio.run(day())
    assert max(asked.values()) == 1  # each instant once
    assert 143 <= sum(asked.values()) <= 145 and sum(asked.values()) <= 400 * 0.9  # the ceiling of app/collectors/budget.py


def test_the_map_shows_the_canadian_stations_with_their_credit(sim_clock: SimClock) -> None:
    collector = swob.EcccSwobCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=ANSWER))))
    networks = [station_wind.meteofrance(None), station_wind.Network(swob.NETWORK, collector)]
    sim_clock.advance(AT + 300 - sim_clock.time())
    answer = asyncio.run(station_wind.wind_map(networks, parse_bbox("-141,41,-52,84"), sim_clock.time()))
    assert [s.id for s in answer.stations][:2] == ["CA-8503249", "CA-1018611"] and answer.stations[0].name == "SAGLEK"
    assert answer.licence == "ECCC Data Servers End-use Licence"
    assert answer.attribution.startswith("Data Source: Environment and Climate Change Canada")
