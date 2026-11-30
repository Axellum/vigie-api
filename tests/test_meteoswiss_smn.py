"""MeteoSwiss SwissMetNet (``meteoswiss_smn``): the latest 10-minute wind of the Swiss stations, read from recorded answers (ADR 0065)."""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors import meteoswiss_smn as smn
from app.services import station_wind
from app.services.fires import parse_bbox
from tests.helpers import SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "meteoswiss_smn"
CURRENT = (FIXTURES / "current.csv").read_bytes()
STATIONS = (FIXTURES / "stations.csv").read_bytes()
MEASURED = int(datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc).timestamp())


def transport(counts: Counter[str]) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        counts[url] += 1
        if url == smn.CURRENT_URL:
            return httpx.Response(200, content=CURRENT)
        if url == smn.STATIONS_URL:
            return httpx.Response(200, content=STATIONS)
        return httpx.Response(404)

    return httpx.MockTransport(answer)


def test_the_list_of_stations_is_read_with_its_accents_and_altitudes() -> None:
    places = smn.parse_stations(smn._text(STATIONS))
    assert len(places) == 10 and "MRP" not in places
    assert places["SMA"] == smn.Place("Zürich / Fluntern", 47.381, 8.56719, 604)
    assert places["GVE"].name == "Genève / Cointrin" and places["JUN"].alt_m == 3571


def test_the_file_of_every_station_gives_the_wind_as_measured() -> None:
    readings = smn.parse_current(smn._text(CURRENT), smn.parse_stations(smn._text(STATIONS)))
    # BAN is a tower station without a 10 m wind, MRP measured nothing and is not in the list
    assert sorted(readings) == ["CH-ABO", "CH-COM", "CH-DEM", "CH-GSB", "CH-GVE", "CH-JUN", "CH-LUG", "CH-SMA", "CH-TAE"]
    gsb = readings["CH-GSB"]
    assert (gsb.wind_speed_kmh, gsb.wind_gust_kmh, gsb.wind_from_deg) == (11.2, 15.1, 104)
    assert (gsb.air_temp_c, gsb.humidity_pct, gsb.pressure_hpa) == (-2.7, 81, None)  # no QFF at the pass: "-"
    assert (gsb.name, gsb.alt_m, gsb.lat, gsb.lon) == ("Col du Grand St-Bernard", 2472, 45.86909, 7.17068)
    assert gsb.measured_utc == MEASURED and gsb.precip_6m_mm is None
    calm = readings["CH-DEM"]
    assert calm.wind_speed_kmh == 0.0 and calm.wind_from_deg is None  # calm: no direction
    assert readings["CH-GVE"].pressure_hpa == 1030.7


def test_a_file_without_the_wind_column_is_refused() -> None:
    with pytest.raises(ValueError, match="fu3010z0"):
        smn.parse_current("Station/Location;Date;tre200s0\nGVE;202611300930;5.3\n", {})
    with pytest.raises(ValueError, match="no station"):
        smn.parse_stations("station_abbr;station_name\nGVE;Genève\n")


def test_the_cache_lasts_until_the_next_file() -> None:
    at = datetime(2026, 11, 30, 9, 35, tzinfo=timezone.utc).timestamp()
    assert smn.seconds_to_next_file(at) == 270  # 09:39:30
    assert smn.seconds_to_next_file(at + 300) == 570  # 09:40:00 -> 09:49:30
    assert smn.seconds_to_next_file(at + 270) == 60  # just published: not asked again before a minute


def test_a_day_of_the_map_asks_the_file_once_per_publication_and_the_list_once(sim_clock: SimClock) -> None:
    """The site asks the whole world every 3 minutes: SwissMetNet is asked 145 times a day, never once per station."""
    counts: Counter[str] = Counter()
    collector = smn.MeteoSwissSmnCollector(http_client=httpx.AsyncClient(transport=transport(counts)))
    networks = [station_wind.Network(smn.NETWORK, collector)]
    world = parse_bbox("-180,-90,180,90")

    async def day() -> None:
        for _ in range(24 * 20):
            await station_wind.wind_map(networks, world, sim_clock.time())
            sim_clock.advance(180)

    asyncio.run(day())
    assert counts[smn.STATIONS_URL] == 1
    assert 143 <= counts[smn.CURRENT_URL] <= 145
    assert sum(counts.values()) <= 400 * 0.9  # the ceiling of app/collectors/budget.py


def test_the_map_shows_the_swiss_stations_beside_the_french_ones_and_credits_both() -> None:
    counts: Counter[str] = Counter()
    swiss = smn.MeteoSwissSmnCollector(http_client=httpx.AsyncClient(transport=transport(counts)))
    networks = [station_wind.meteofrance(None), station_wind.Network(smn.NETWORK, swiss)]
    alps = parse_bbox("5,45,11,48")
    answer = asyncio.run(station_wind.wind_map(networks, alps, MEASURED + 600))
    assert answer.status == "ok" and answer.count == 9
    first = answer.stations[0]
    assert (first.id, first.source, first.name, first.alt_m, first.age_minutes) == ("CH-GSB", "meteoswiss_smn", "Col du Grand St-Bernard", 2472, 10)
    assert [n.status for n in answer.networks] == ["not_configured", "ok"] and answer.networks[1].count == 9
    assert answer.licence == "CC BY 4.0" and answer.attribution.startswith("Source: MeteoSwiss")
    assert "Météo-France" not in answer.attribution  # no French station in the answer: no French credit

    too_late = asyncio.run(station_wind.wind_map(networks, alps, MEASURED + 2 * 3600))
    assert too_late.count == 0 and too_late.status == "ok"  # observations older than an hour are not shown
