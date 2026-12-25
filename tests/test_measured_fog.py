"""Tests for the fog a near station measures (``measured_fog`` of ``GET /v1/point``, ADR 0123)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app import clock
from app.collectors.meteofrance_obs import MeteoFranceObsCollector, VisibilityReading, parse_visibility, with_same_since
from app.models.schemas import DeviceType
from app.services import measured_fog as mf
from tests.conftest import World
from tests.helpers import SimClock
from tests.test_france_later_temperatures import _service
from tests.test_meteofrance_weather import VANNES

KEY = "mf-obs-test-token-1234567890=="
NOW = datetime(2026, 12, 25, 18, 40, tzinfo=timezone.utc).timestamp()
AT = int(NOW) - 240
BLAGNAC, LIMOGES = "31069001", "87085006"  # in the bundled list of names: 151 m and 402 m
PLACE = (43.6, 1.44)  # Toulouse, about 8 km from its airport


def row(station: str = BLAGNAC, lat: float = 43.621, lon: float = 1.378833, **more: Any) -> dict[str, Any]:
    return {"geo_id_insee": station, "lat": lat, "lon": lon, "validity_time": "2026-12-25T18:36:00Z", "ff": 2.0, "u": 100, "rr_per": 0.0, "vv": 130, **more}


def reading(**more: Any) -> VisibilityReading:
    base = VisibilityReading(BLAGNAC, AT, 43.621, 1.378833, 130, 100.0, 0.0, AT)
    return base._replace(**more)


def status(*readings: VisibilityReading, altitude: Optional[float] = 146.0) -> str:
    return mf.nearest_measure(readings, *PLACE, altitude, NOW).status


def test_parse_visibility_keeps_stations_without_wind_and_leaves_the_unknown_unknown() -> None:
    rows = parse_visibility([row(ff=None), row("87085006", u=None, rr_per=None, vv=170.0), row("33281001", vv=None), row("40192001", vv=-1), row("1", lat=None)])
    assert [r.station_id for r in rows] == [BLAGNAC, LIMOGES]
    assert (rows[0].visibility_m, rows[0].humidity_pct, rows[0].precip_6m_mm, rows[0].measured_utc) == (130, 100.0, 0.0, AT)
    assert rows[1].humidity_pct is None and rows[1].precip_6m_mm is None


def test_fog_says_where_when_and_how_far() -> None:
    fog = mf.nearest_measure((reading(),), *PLACE, 146.0, NOW)
    assert fog.status == "fog" and fog.station_id == BLAGNAC and fog.station_name and fog.station_alt_m == 151
    assert (fog.station_lat, fog.station_lon) == (43.621, 1.378833)
    assert fog.distance_km == pytest.approx(5.4, abs=0.2) and fog.visibility_m == 130 and fog.measured_utc == AT
    assert (fog.fog_below_m, fog.max_distance_km, fog.max_altitude_gap_m, fog.max_age_minutes) == (1000, 20.0, 50, 30)


def test_no_fog_is_not_the_absence_of_a_measure() -> None:
    assert status(reading(visibility_m=1000)) == "no_fog"
    assert status(reading(visibility_m=999)) == "fog"
    assert status() == "no_measure"
    assert mf.measured_fog(None, *PLACE, 146.0, NOW).status == "unavailable"
    assert mf.nearest_measure((), *PLACE, 146.0, NOW).station_id is None


def test_distance_altitude_and_age_are_bounded() -> None:
    assert status(reading(lat=43.77)) == "fog" and status(reading(lat=43.79)) == "no_measure"
    assert status(reading(), altitude=101) == "fog" and status(reading(), altitude=100) == "no_measure"
    assert status(reading(), altitude=201) == "fog" and status(reading(), altitude=202) == "no_measure"
    assert status(reading(), altitude=None) == "no_measure"  # never assumed to be at the station's height
    old = int(NOW) - mf.MAX_AGE_S
    assert status(reading(measured_utc=old, same_since_utc=old)) == "fog"
    assert status(reading(measured_utc=old - 1, same_since_utc=old - 1)) == "no_measure"
    assert status(reading(measured_utc=int(NOW) + mf.MAX_AHEAD_S + 1)) == "no_measure"


def test_rain_is_not_called_fog_and_an_incoherent_measure_is_passed_over() -> None:
    assert status(reading(precip_6m_mm=0.2)) == "precipitation"
    assert status(reading(precip_6m_mm=None)) == "no_measure"
    assert status(reading(humidity_pct=89.0)) == "no_measure" and status(reading(humidity_pct=90.0)) == "fog"
    assert status(reading(humidity_pct=None)) == "no_measure"
    assert status(reading(visibility_m=20000, humidity_pct=None, precip_6m_mm=None)) == "no_fog"


def test_the_nearest_usable_station_decides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mf, "names", lambda: {BLAGNAC: ("NEAR", 151), "2": ("FAR", 150)})
    far = reading(station_id="2", lat=43.72)
    clear = reading(visibility_m=15000)
    for order in ((clear, far), (far, clear)):
        assert status(*order) == "no_fog"
    dirty = reading(humidity_pct=60.0)
    assert mf.nearest_measure((dirty, far), *PLACE, 146.0, NOW).station_name == "FAR"


def test_a_frozen_sensor_stops_announcing_fog() -> None:
    held: dict[str, VisibilityReading] = {}
    for step in range(0, 13 * 3600, 360):
        held = with_same_since([reading(measured_utc=AT + step, same_since_utc=AT + step)], held)
        seen = held[BLAGNAC]
        assert seen.same_since_utc == AT
        assert mf._coherent(seen) is (step <= mf.FROZEN_AFTER_S)
    later = seen.measured_utc
    moved = with_same_since([reading(measured_utc=later + 360, same_since_utc=later + 360, visibility_m=140)], held)
    assert moved[BLAGNAC].same_since_utc == later + 360 and mf._coherent(moved[BLAGNAC])
    # read again within 3 hours, it is still the same row; the same value after longer without a reading is not
    for wait, since in ((3 * 3600, AT), (3 * 3600 + 1, later + 3 * 3600 + 1)):
        again = with_same_since([reading(measured_utc=later + wait, same_since_utc=later + wait)], held)
        assert again[BLAGNAC].same_since_utc == since
    # the package read twice changes nothing
    assert with_same_since([reading(measured_utc=later, same_since_utc=later)], held) == held


def collector(handler: Any) -> MeteoFranceObsCollector:
    return MeteoFranceObsCollector(KEY, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_one_request_gives_the_wind_and_the_visibility() -> None:
    calls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json=[row(ff=None), row(LIMOGES, 45.861, 1.175, vv=None)])

    source = collector(answer)
    assert list((await source.fetch_latest()).readings) == [LIMOGES]
    visibilities, stale = await source.fetch_visibility()
    assert [v.station_id for v in visibilities] == [BLAGNAC] and not stale and len(calls) == 1


def at_iso(unix: float) -> str:
    return datetime.fromtimestamp(unix, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


async def test_packages_in_a_row_show_a_frozen_sensor_and_pass_over_a_clock_ahead(sim_clock: SimClock) -> None:
    start = clock.wall()
    skew = 86400.0  # the first package dates the measure of tomorrow

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[row(validity_time=at_iso(clock.wall() - 300 + skew))])

    source = collector(answer)

    async def said() -> str:
        await source.fetch_latest(force_refresh=True)
        return mf.measured_fog(await mf.read_visibility(source), *PLACE, 146.0, clock.wall()).status

    assert await said() == "no_measure"
    skew = 0.0
    sim_clock.advance(3600)
    assert await said() == "fog"  # the wrong date did not hide the station
    while clock.wall() - start < 12 * 3600:
        sim_clock.advance(3600)
        assert await said() == "fog"
    sim_clock.advance(7200)
    assert await said() == "no_measure"  # 130 m to the metre for more than 12 hours


async def test_stations_that_stop_answering_leave_the_last_measure_while_it_is_recent(sim_clock: SimClock) -> None:
    down = False
    at = at_iso(clock.wall() - 300)

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if down else httpx.Response(200, json=[row(validity_time=at)])

    source = collector(answer)
    assert await mf.read_visibility(source) is not None
    down = True
    sim_clock.advance(20 * 60)
    assert mf.measured_fog(await mf.read_visibility(source), *PLACE, 146.0, clock.wall()).status == "fog"
    sim_clock.advance(10 * 60)
    assert mf.measured_fog(await mf.read_visibility(source), *PLACE, 146.0, clock.wall()).status != "fog"


async def test_a_slow_package_leaves_the_last_measure_while_it_is_recent(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    source = collector(lambda request: httpx.Response(200, json=[row(validity_time=at_iso(clock.wall() - 300))]))
    await source.fetch_latest()

    async def never() -> Any:
        await asyncio.sleep(60)

    monkeypatch.setattr(source, "fetch_visibility", never)
    monkeypatch.setattr(mf, "WAIT_S", 0.01)
    sim_clock.advance(20 * 60)
    assert mf.measured_fog(await mf.read_visibility(source), *PLACE, 146.0, clock.wall()).status == "fog"
    sim_clock.advance(10 * 60)
    assert await mf.read_visibility(source) is None


async def test_the_point_does_not_wait_for_slow_or_broken_stations(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mf, "WAIT_S", 0.01)

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.2)
        return httpx.Response(200, json=[row()])

    assert await mf.read_visibility(collector(slow)) is None
    monkeypatch.setattr(mf, "WAIT_S", 3.0)
    assert await mf.read_visibility(collector(lambda request: httpx.Response(500))) is None


def test_point_route(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    client = world.client
    now = row(validity_time=at_iso(clock.wall() - 300))
    ask = {"lat": PLACE[0], "lon": PLACE[1], "compact": "false", "elevation": 150}
    monkeypatch.setattr(world.aggregator, "meteofrance_obs", None)
    assert client.get("/v1/point", params=ask).json()["measured_fog"] is None

    monkeypatch.setattr(world.aggregator, "meteofrance_obs", collector(lambda request: httpx.Response(200, json=[now])))
    body = client.get("/v1/point", params=ask).json()
    assert body["measured_fog"]["status"] == "fog" and body["measured_fog"]["visibility_m"] == 130
    assert "Licence Ouverte" in body["measured_fog"]["attribution"]
    assert client.get("/v1/point", params={**ask, "compact": "true"}).json()["measured_fog"] is None
    assert client.get("/v1/point", params={**ask, "lat": 52.52, "lon": 13.4}).json()["measured_fog"] is None
    # Brussels: in the rectangle of France, not in France
    assert client.get("/v1/point", params={**ask, "lat": 50.85, "lon": 4.35}).json()["measured_fog"] is None


@pytest.mark.parametrize("gateway", [True, False])
@pytest.mark.parametrize(("altitude", "expected"), [(20.0, "fog"), (300.0, "no_measure")])
async def test_the_altitude_of_the_place_is_the_one_its_weather_is_computed_for(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, altitude: float, expected: str, gateway: bool
) -> None:
    monkeypatch.setattr(mf, "names", lambda: {BLAGNAC: ("NEAR", 5)})
    service, _gateway, _public = _service(tmp_path, altitude)
    if not gateway:  # Open-Meteo gives the weather, and its altitude
        service.meteofrance_weather = None
    at = datetime.fromtimestamp(clock.wall() - 300, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    near = row(lat=VANNES[0], lon=VANNES[1], validity_time=at)
    service.meteofrance_obs = collector(lambda request: httpx.Response(200, json=[near]))
    point = await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=False)
    assert point.measured_fog is not None and point.measured_fog.status == expected
