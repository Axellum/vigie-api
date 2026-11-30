"""FMI (``fmi_stations``): the latest 10-minute wind of the stations of Finland, read from a recorded answer (ADR 0065)."""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors import fmi_stations as fmi
from app.services import station_wind
from app.services.fires import parse_bbox
from tests.helpers import SimClock

COVERAGE = (Path(__file__).parent / "fixtures" / "fmi_stations" / "multipointcoverage.xml").read_bytes()
LATEST = int(datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc).timestamp())


def test_the_coverage_gives_the_latest_wind_of_each_station() -> None:
    readings = fmi.parse_coverage(COVERAGE)
    assert sorted(readings) == ["FI-100683", "FI-100907", "FI-100908"]
    porvoo = readings["FI-100683"]
    assert (porvoo.name, porvoo.lat, porvoo.lon, porvoo.measured_utc) == ("Porvoo Kilpilahti satama", 60.30373, 25.54916, LATEST)
    assert (porvoo.wind_speed_kmh, porvoo.wind_gust_kmh, porvoo.wind_from_deg) == (25.9, 39.2, 204)  # 7.2 and 10.9 m/s
    assert porvoo.alt_m is None  # not in the answer
    # Utö sent nothing at 09:30 (NaN): its 09:20 values are its latest
    uto = readings["FI-100908"]
    assert (uto.measured_utc, uto.wind_speed_kmh, uto.wind_gust_kmh) == (LATEST - 600, 49.7, 61.9)


def test_an_answer_with_other_fields_or_no_coverage_is_refused() -> None:
    with pytest.raises(ValueError, match="fields"):
        fmi.parse_coverage(COVERAGE.replace(b'name="ws_10min"', b'name="t2m"'))
    with pytest.raises(ValueError, match="coverage"):
        fmi.parse_coverage(COVERAGE.replace(b"1796031000", b""))


def test_a_day_of_the_map_costs_one_request_every_10_minutes(sim_clock: SimClock) -> None:
    asked: Counter[str] = Counter()

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        assert params["storedquery_id"] == "fmi::observations::weather::multipointcoverage" and params["bbox"] == fmi.BBOX
        asked[params["parameters"]] += 1
        return httpx.Response(200, content=COVERAGE)

    collector = fmi.FmiStationsCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    networks = [station_wind.Network(fmi.NETWORK, collector)]
    world = parse_bbox("-180,-90,180,90")

    async def day() -> None:
        for _ in range(24 * 20):
            await station_wind.wind_map(networks, world, sim_clock.time())
            sim_clock.advance(180)

    asyncio.run(day())
    assert list(asked) == ["ws_10min,wg_10min,wd_10min"] and 100 <= asked["ws_10min,wg_10min,wd_10min"] <= 145
    assert sum(asked.values()) <= 145  # far under the 20,000 a day of app/collectors/budget.py


def test_the_map_shows_the_finnish_stations_with_their_credit(sim_clock: SimClock) -> None:
    collector = fmi.FmiStationsCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=COVERAGE))))
    networks = [station_wind.meteofrance(None), station_wind.Network(fmi.NETWORK, collector)]
    sim_clock.advance(LATEST + 600 - sim_clock.time())
    answer = asyncio.run(station_wind.wind_map(networks, parse_bbox("19,59,32,71"), sim_clock.time()))
    assert [s.id for s in answer.stations] == ["FI-100908", "FI-100683", "FI-100907"]
    assert answer.stations[0].age_minutes == 20 and answer.stations[0].source == "fmi_stations"
    assert answer.licence == "CC BY 4.0" and answer.attribution.startswith("Source: Finnish Meteorological Institute")
