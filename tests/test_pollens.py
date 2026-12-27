"""Offline recorded-fixture and API tests for CAMS European pollens via Open-Meteo Air Quality."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.attribution import AIR_QUALITY, credit_text
from app.collectors.flood_air import OpenMeteoAirQualityCollector, is_in_cams_europe
from app.models.pollens import POLLEN_API_VARIABLES, POLLEN_SPECIES
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "pollens"


def _load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_cams_europe_domain_bounds() -> None:
    assert is_in_cams_europe(30.0, -25.0) is True
    assert is_in_cams_europe(71.9, 45.0) is True
    assert is_in_cams_europe(48.85, 2.35) is True
    assert is_in_cams_europe(29.9, 0.0) is False
    assert is_in_cams_europe(72.0, 0.0) is False
    assert is_in_cams_europe(48.85, -25.1) is False
    assert is_in_cams_europe(48.85, 45.1) is False


def test_parse_pollens_malaga_recorded_fixture() -> None:
    payload = _load_fixture("malaga_2026-11-15.json")
    status = OpenMeteoAirQualityCollector.parse_response(payload)

    assert status.european_aqi is not None
    assert status.pollens is not None
    pollens = status.pollens
    assert pollens.observed_time == "2026-11-15T18:00"
    assert pollens.current is not None
    assert pollens.current.mugwort_grains_m3 == 2.5
    assert pollens.current.alder_grains_m3 == 0.0
    assert pollens.current.birch_grains_m3 == 0.0
    assert pollens.current.grass_grains_m3 == 0.0
    assert pollens.current.olive_grains_m3 == 0.0
    assert pollens.current.ragweed_grains_m3 == 0.0
    assert pollens.dominant_species == "mugwort"
    assert pollens.derived == ["daily", "dominant_species"]
    assert pollens.stale is False
    assert pollens.attribution == credit_text(*AIR_QUALITY)

    assert len(pollens.daily) == 4
    assert [day.mugwort_max_grains_m3 for day in pollens.daily] == [4.6, 2.5, 4.7, 0.5]
    assert [day.date for day in pollens.daily] == [
        "2026-11-15",
        "2026-11-16",
        "2026-11-17",
        "2026-11-18",
    ]


def test_parse_pollens_paris_off_season_preserves_zeros() -> None:
    payload = _load_fixture("paris_2026-11-15.json")
    pollens = OpenMeteoAirQualityCollector.parse_pollens(payload)

    assert pollens is not None
    assert pollens.current is not None
    for species in POLLEN_SPECIES:
        assert getattr(pollens.current, f"{species}_grains_m3") == 0.0
    assert pollens.dominant_species is None
    assert pollens.derived == ["daily"]
    assert len(pollens.daily) == 4
    assert all(day.grass_max_grains_m3 == 0.0 for day in pollens.daily)


def test_parse_pollens_outside_europe_returns_none_without_fabricating() -> None:
    payload = _load_fixture("new_york_outside_europe_2026-11-15.json")
    status = OpenMeteoAirQualityCollector.parse_response(payload)

    assert status.european_aqi is not None
    assert status.pollens is None


@pytest.mark.asyncio
async def test_collector_request_params_weight_and_stale_cache(sim_clock: SimClock) -> None:
    malaga = _load_fixture("malaga_2026-11-15.json")
    new_york = _load_fixture("new_york_outside_europe_2026-11-15.json")
    queries: list[dict[str, str]] = []
    fail_europe = False

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        queries.append(params)
        lat = float(params["latitude"])
        if lat < 38.0:
            if fail_europe:
                return httpx.Response(503)
            return httpx.Response(200, json=malaga)
        return httpx.Response(200, json=new_york)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    collector = OpenMeteoAirQualityCollector(http_client=client)
    try:
        in_eu = await collector.fetch_air_quality(36.74, -4.42)
        assert in_eu.pollens is not None
        assert in_eu.pollens.stale is False
        eu_hourly = queries[0]["hourly"].split(",")
        assert all(v in eu_hourly for v in POLLEN_API_VARIABLES.values())
        assert queries[0]["forecast_days"] == "4"
        assert collector.call_weight(queries[0]) == 1.4

        outside = await collector.fetch_air_quality(40.71, -74.01)
        assert outside.pollens is None
        outside_hourly = queries[1]["hourly"].split(",")
        assert not any(v in outside_hourly for v in POLLEN_API_VARIABLES.values())
        assert queries[1]["forecast_days"] == "4"
        assert collector.call_weight(queries[1]) == 1.0

        # After the 1-hour TTL expires and upstream returns 503, stale flag propagates to pollens.
        fail_europe = True
        sim_clock.advance(3605.0)
        stale_eu = await collector.fetch_air_quality(36.74, -4.42)
        assert stale_eu.stale is True
        assert stale_eu.pollens is not None
        assert stale_eu.pollens.stale is True
    finally:
        await client.aclose()


def test_point_and_pollens_endpoints_europe_cache_and_outside_coverage(
    world: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    malaga = _load_fixture("malaga_2026-11-15.json")
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=malaga)

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    collector = OpenMeteoAirQualityCollector(http_client=http_client)
    monkeypatch.setattr(world.aggregator, "air_quality", collector)

    # 1. Dedicated endpoint inside CAMS Europe
    resp = world.client.get("/v1/pollens", params={"lat": 36.74, "lon": -4.42})
    assert resp.status_code == 200
    body = resp.json()
    assert body["coverage"] == "cams_europe"
    assert body["status"] == "available"
    assert body["grid_lat"] == 36.7
    assert body["grid_lon"] == -4.4
    assert body["attribution"] == credit_text(*AIR_QUALITY)
    assert body["pollens"]["current"]["mugwort_grains_m3"] == 2.5
    assert body["pollens"]["dominant_species"] == "mugwort"
    assert len(body["pollens"]["daily"]) == 4
    assert calls == 1

    # 2. /v1/point in the same 0.1 degree cell reuses the cache with zero extra upstream calls
    point_resp = world.client.get("/v1/point", params={"lat": 36.72, "lon": -4.43})
    assert point_resp.status_code == 200
    point = point_resp.json()
    assert point["local_alert_level"] == "GREEN"
    assert point["air_quality"]["pollens"]["dominant_species"] == "mugwort"
    assert point["air_quality"]["pollens"]["current"]["mugwort_grains_m3"] == 2.5
    assert calls == 1

    # 3. Outside CAMS Europe: outside_coverage and zero upstream HTTP calls
    ny_resp = world.client.get("/v1/pollens", params={"lat": 40.71, "lon": -74.01})
    assert ny_resp.status_code == 200
    ny = ny_resp.json()
    assert ny["coverage"] == "outside_europe"
    assert ny["status"] == "outside_coverage"
    assert ny["pollens"] is None
    assert ny["attribution"] is None
    assert calls == 1


def test_pollens_endpoint_unavailable_when_upstream_fails_in_europe(
    world: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(failing_handler))
    collector = OpenMeteoAirQualityCollector(http_client=http_client)
    monkeypatch.setattr(world.aggregator, "air_quality", collector)

    resp = world.client.get("/v1/pollens", params={"lat": 48.85, "lon": 2.35})
    assert resp.status_code == 200
    body = resp.json()
    assert body["coverage"] == "cams_europe"
    assert body["status"] == "unavailable"
    assert body["pollens"] is None
    assert body["attribution"] is None


HOUR = 3600


def _air_provider(now: int, offset_s: int) -> Provider:
    """Open-Meteo's air quality at a place ``offset_s`` ahead of UTC: the days and the times are local with ``timezone=auto``, of UTC
    without it. The grass pollen of an hour is the number of hours since a fixed one, so that every hour has its own."""

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        offset = offset_s if params.get("timezone") == "auto" else 0
        midnight = (now + offset) // 86400 * 86400 - offset
        hours = [midnight + i * HOUR for i in range(24 * int(params["forecast_days"]))]

        def text(epoch: int) -> str:
            return datetime.fromtimestamp(epoch + offset, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M")

        return httpx.Response(
            200,
            json={
                "utc_offset_seconds": offset,
                "current": {"time": text(now // HOUR * HOUR), "interval": 3600, "us_aqi": 20, "uv_index": 0.0},
                "hourly": {
                    "time": [text(t) for t in hours],
                    "european_aqi": [10 + (t // HOUR) % 24 for t in hours],
                    "grass_pollen": [float(t // HOUR - GRASS_FROM) for t in hours],
                },
            },
        )

    return Provider(answer=answer)


GRASS_FROM = int(datetime(2027, 6, 9, tzinfo=timezone.utc).timestamp()) // HOUR


@pytest.mark.parametrize("now_utc", ["2027-06-09T22:30", "2027-06-10T12:00", "2027-06-10T21:30"])
async def test_the_peak_of_a_day_is_that_of_the_day_of_the_place(now_utc: str, sim_clock: SimClock) -> None:
    """In Paris in June, 10 June goes from 22:00 UTC on the 9th to 21:00 UTC on the 10th; at 0:30 there the first day is already the 10th."""
    now = int(datetime.fromisoformat(now_utc).replace(tzinfo=timezone.utc).timestamp())
    sim_clock.now = now - SimClock.EPOCH
    status = await OpenMeteoAirQualityCollector(http_client=_air_provider(now, 2 * HOUR).client()).fetch_air_quality(48.85, 2.35)

    assert status.pollens is not None and status.pollens.current is not None
    last_hour = datetime(2027, 6, 10, 21, tzinfo=timezone.utc)
    assert [(day.date, day.grass_max_grains_m3) for day in status.pollens.daily] == [
        ((last_hour + timedelta(days=n)).date().isoformat(), 45.0 + 24 * n) for n in range(4)
    ]
    # What is told of now does not move: the same hour, its time in UTC, and the 72 hours that follow it.
    hour = now // HOUR * HOUR
    assert status.pollens.observed_time == datetime.fromtimestamp(hour, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M")
    assert status.pollens.current.grass_grains_m3 == float(hour // HOUR - GRASS_FROM)
    assert status.hourly_series is not None
    assert [point.time_utc for point in status.hourly_series] == [hour + i * HOUR for i in range(72)]
    assert status.hourly_series[0].european_aqi == 10 + (hour // HOUR) % 24


def _local_payload(offset_s: int, current: str, known_hours: int = 96) -> dict[str, Any]:
    hours = [f"2027-06-{10 + i // 24}T{i % 24:02d}:00" for i in range(96)]
    return {
        "utc_offset_seconds": offset_s,
        "current": {"time": current, "us_aqi": 20},
        "hourly": {"time": hours, "european_aqi": [10] * 96, "grass_pollen": [float(i % 24) if i < known_hours else None for i in range(96)]},
    }


def test_a_day_the_forecast_does_not_cover_has_no_peak() -> None:
    pollens = OpenMeteoAirQualityCollector.parse_pollens(_local_payload(7200, "2027-06-10T00:00", known_hours=74))
    assert pollens is not None
    assert [(day.date, day.grass_max_grains_m3) for day in pollens.daily] == [("2027-06-10", 23.0), ("2027-06-11", 23.0), ("2027-06-12", 23.0)]
    cut = _local_payload(7200, "2027-06-10T00:00")
    cut["hourly"] = {name: values[:74] for name, values in cut["hourly"].items()}  # the hours themselves stop at 1:00
    assert OpenMeteoAirQualityCollector.parse_pollens(cut) == pollens


@pytest.mark.parametrize("hole", [None, -0.01])
def test_an_hour_missing_inside_a_day_keeps_its_peak(hole: float | None) -> None:
    payload = _local_payload(7200, "2027-06-10T13:00")
    payload["hourly"]["grass_pollen"][3] = payload["hourly"]["grass_pollen"][95] = hole
    pollens = OpenMeteoAirQualityCollector.parse_pollens(payload)
    assert pollens is not None
    # A null at the end of the series is where the forecast stops; a negative value was received, and is not used.
    assert [day.grass_max_grains_m3 for day in pollens.daily] == [23.0, 23.0, 23.0, *([] if hole is None else [22.0])]


def test_the_current_hour_is_found_in_a_time_zone_of_half_hours() -> None:
    status = OpenMeteoAirQualityCollector.parse_response(_local_payload(12600, "2027-06-10T13:30"))
    assert status.european_aqi == 10 and status.pollens is not None and status.pollens.current is not None
    assert status.pollens.current.grass_grains_m3 == 13.0 and status.pollens.observed_time == "2027-06-10T10:00"


def test_local_times_without_their_offset_are_not_told_as_utc() -> None:
    payload = _local_payload(7200, "2027-06-10T13:00")
    del payload["utc_offset_seconds"]
    status = OpenMeteoAirQualityCollector.parse_response(payload)
    assert status.european_aqi == 10 and status.hourly_series is None
    assert status.pollens is not None and status.pollens.observed_time is None and len(status.pollens.daily) == 4
