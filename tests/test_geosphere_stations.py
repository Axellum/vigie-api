"""GeoSphere Austria (``geosphere_tawes``): the latest 10-minute wind of the TAWES stations, read from recorded answers (ADR 0065)."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors import geosphere_stations as tawes
from app.services import station_wind
from app.services.fires import parse_bbox
from tests.helpers import SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "geosphere_tawes"
METADATA = json.loads((FIXTURES / "metadata.json").read_text(encoding="utf-8"))
CURRENT = json.loads((FIXTURES / "current.json").read_text(encoding="utf-8"))
LATEST = int(datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc).timestamp())


def test_the_metadata_gives_the_active_stations_with_their_altitude() -> None:
    places = tawes.parse_metadata(METADATA)
    assert sorted(places) == ["11001", "11046", "11318", "11343", "8989083"]  # HIRSCHENKOGEL (11384) is not active
    assert places["11343"] == tawes.Place("SONNBLICK - AUTOM.", 47.05417, 12.9575, 3109)
    with pytest.raises(ValueError, match="parameters"):
        tawes.parse_metadata({**METADATA, "parameters": [p for p in METADATA["parameters"] if p["name"] != "FFX"]})


def test_each_station_gives_its_values_at_its_own_latest_time() -> None:
    readings = tawes.parse_current(CURRENT, tawes.parse_metadata(METADATA))
    # BAD DEUTSCH-ALTENBURG (11046) sent no wind at any time: left out
    assert sorted(readings) == ["AT-11001", "AT-11318", "AT-11343", "AT-8989083"]
    sonnblick = readings["AT-11343"]
    assert (sonnblick.wind_speed_kmh, sonnblick.wind_gust_kmh, sonnblick.wind_from_deg) == (31.7, 35.6, 12)  # 8.8 and 9.9 m/s
    assert (sonnblick.name, sonnblick.alt_m, sonnblick.measured_utc) == ("SONNBLICK - AUTOM.", 3109, LATEST)
    assert readings["AT-11318"].wind_from_deg == 0  # 360 degrees: from the north
    late = readings["AT-8989083"]  # its latest values are of 09:10
    assert (late.measured_utc, late.wind_speed_kmh, late.wind_from_deg) == (LATEST - 1200, 0.7, 50)


def test_an_answer_without_timestamps_is_refused() -> None:
    with pytest.raises(ValueError, match="timestamps"):
        tawes.parse_current({"type": "FeatureCollection", "features": []}, {})


def test_a_day_of_the_map_stays_far_under_240_requests_an_hour(sim_clock: SimClock) -> None:
    asked: Counter[str] = Counter()

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/metadata"):
            asked["metadata"] += 1
            return httpx.Response(200, json=METADATA)
        asked["current"] += 1
        assert request.url.params["parameters"] == "FF,FFX,DD"
        assert request.url.params["station_ids"] == "11001,11046,11318,11343,8989083"  # every active station, in one request
        return httpx.Response(200, json=CURRENT)

    collector = tawes.GeoSphereTawesCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    networks = [station_wind.Network(tawes.NETWORK, collector)]
    world = parse_bbox("-180,-90,180,90")

    async def day() -> None:
        for _ in range(24 * 20):
            await station_wind.wind_map(networks, world, sim_clock.time())
            sim_clock.advance(180)

    asyncio.run(day())
    assert asked["metadata"] == 1 and 100 <= asked["current"] <= 145
    assert sum(asked.values()) <= 24 * 240 * 0.9 and asked["current"] / 24 <= 7  # at most 6 or 7 an hour, under 240


def test_the_map_shows_the_austrian_stations_with_their_credit(sim_clock: SimClock) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=METADATA if request.url.path.endswith("/metadata") else CURRENT)

    collector = tawes.GeoSphereTawesCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    networks = [station_wind.meteofrance(None), station_wind.Network(tawes.NETWORK, collector)]
    sim_clock.advance(LATEST + 600 - sim_clock.time())
    answer_ = asyncio.run(station_wind.wind_map(networks, parse_bbox("9,46,18,49.5"), sim_clock.time()))
    assert [s.id for s in answer_.stations][:1] == ["AT-11343"] and answer_.stations[0].alt_m == 3109
    assert answer_.licence == "CC BY 4.0" and answer_.attribution.startswith("Source: GeoSphere Austria")
