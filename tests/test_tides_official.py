"""The official tide predictions of Norway (Kartverket) and the United States (NOAA CO-OPS) on ``GET /v1/tides`` (ADR 0073), read
from recorded answers."""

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
from app.collectors import coops_tides as coops
from app.collectors import kartverket_tides as kartverket
from app.collectors.official_tides import DAY_S, NotCovered, OfficialTide, window
from app.main import aggregator, app
from app.services import official_tides, tides
from app.services.tide_correction import NOT_ASKED

FIXTURES = Path(__file__).parent / "fixtures"
KV_PRE = (FIXTURES / "kartverket_tides" / "pre.xml").read_bytes()
KV_TAB = (FIXTURES / "kartverket_tides" / "tab.xml").read_bytes()
KV_OUTSIDE = (FIXTURES / "kartverket_tides" / "outside.xml").read_bytes()
COOPS_STATIONS = json.loads((FIXTURES / "coops_tides" / "stations.json").read_text(encoding="utf-8"))
COOPS_CURVE = json.loads((FIXTURES / "coops_tides" / "predictions.json").read_text(encoding="utf-8"))
COOPS_HILO = json.loads((FIXTURES / "coops_tides" / "hilo.json").read_text(encoding="utf-8"))
COOPS_ERROR = json.loads((FIXTURES / "coops_tides" / "error.json").read_text(encoding="utf-8"))
NOW = int(datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc).timestamp())  # the recordings were read that day
BERGEN = (60.3912, 5.3088)  # snapped to 60.39, 5.31, the position recorded
BATTERY = (40.70, -74.02)  # 0.5 km from CO-OPS' station 8518750


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


class KartverketApi:
    """Kartverket's water level API as recorded, recording every request."""

    def __init__(self, pre: bytes = KV_PRE) -> None:
        self.pre = pre
        self.asked: list[httpx.Request] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        return httpx.Response(200, content=self.pre if request.url.params["datatype"] == "pre" else KV_TAB)

    def collector(self) -> kartverket.KartverketTidesCollector:
        return kartverket.KartverketTidesCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


class CoopsApi:
    """CO-OPS' metadata and data APIs as recorded, recording every request."""

    def __init__(self, curve: object = COOPS_CURVE) -> None:
        self.curve = curve
        self.asked: Counter[str] = Counter()
        self.requests: list[httpx.Request] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if str(request.url).startswith(coops.STATIONS_URL):
            self.asked["stations"] += 1
            return httpx.Response(200, json=COOPS_STATIONS)
        interval = request.url.params["interval"]
        self.asked[interval] += 1
        return httpx.Response(200, json=self.curve if interval == "6" else COOPS_HILO)

    def collector(self) -> coops.CoopsTidesCollector:
        return coops.CoopsTidesCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


def bergen_tide() -> OfficialTide:
    return kartverket.parse_prediction(KV_PRE, KV_TAB, 60.39, 5.31)


def battery_tide() -> OfficialTide:
    battery = next(s for s in coops.parse_stations(COOPS_STATIONS) if s.id == "8518750")
    return coops.parse_prediction(COOPS_CURVE, COOPS_HILO, battery)


# ---------------------------------------------------------------------------- Kartverket


def test_kartverket_reads_the_heights_and_the_tide_table_of_a_position() -> None:
    tide = bergen_tide()
    assert len(tide.heights) == 1441 and tide.step_s == 600
    assert tide.heights[0] == (utc("2026-11-29T00:00"), 0.527) and tide.heights[-1][0] == utc("2026-12-09T00:00")
    assert len(tide.extremes) == 39 and tide.extremes[0] == (utc("2026-11-29T01:02"), "high", 0.61)
    assert (tide.station_id, tide.station_name, tide.datum) == ("BGO", "Bergen", "mean sea level (Kartverket)")
    assert tide.note == "Tides from Bergen; factor 1.00, delay 0 minutes; Quality High"


def test_kartverket_says_which_positions_are_outside_its_zones() -> None:
    assert kartverket.outside(KV_OUTSIDE) == "Position outside area"
    assert kartverket.outside(KV_PRE) is None
    with pytest.raises(ValueError, match="not MSL"):
        kartverket.parse_prediction(KV_PRE.replace(b"<reflevelcode>MSL", b"<reflevelcode>CD"), KV_TAB, 60.39, 5.31)


@pytest.mark.asyncio
async def test_kartverket_asks_a_position_twice_a_day_on_its_grid(sim_clock) -> None:  # type: ignore[no-untyped-def]
    sim_clock.now = NOW - sim_clock.EPOCH
    api = KartverketApi()
    collector = api.collector()
    tide = await collector.prediction(*BERGEN)
    assert isinstance(tide, OfficialTide) and (tide.place_lat, tide.place_lon) == (60.39, 5.31)
    await collector.prediction(60.3896, 5.3121)  # the same position on the grid, the same day: nothing asked
    assert [r.url.params["datatype"] for r in api.asked] == ["pre", "tab"]
    params = api.asked[0].url.params
    assert (params["lat"], params["lon"], params["refcode"], params["interval"], params["tzone"]) == ("60.39", "5.31", "msl", "10", "0")
    assert (params["fromtime"], params["totime"]) == ("2026-11-29T00:00", "2026-12-09T00:00")
    sim_clock.advance(DAY_S)  # the next day: the window moves, read again
    await collector.prediction(*BERGEN)
    assert len(api.asked) == 4


@pytest.mark.asyncio
async def test_kartverket_a_position_outside_its_zones_is_remembered_for_the_day(sim_clock) -> None:  # type: ignore[no-untyped-def]
    sim_clock.now = NOW - sim_clock.EPOCH
    api = KartverketApi(pre=KV_OUTSIDE)
    collector = api.collector()
    assert await collector.prediction(69.9, 31.0) == NotCovered("kartverket_tides", "Position outside area")
    await collector.prediction(69.9, 31.0)
    assert len(api.asked) == 1  # no tide table asked, and not asked again today


# ---------------------------------------------------------------------------- NOAA CO-OPS


def test_coops_reads_the_harmonic_stations_and_a_prediction() -> None:
    stations = coops.parse_stations(COOPS_STATIONS)
    assert len(stations) == 104  # the 256 subordinate stations of the sample are left out
    tide = battery_tide()
    assert (tide.station_id, tide.station_name) == ("8518750", "NEW YORK (The Battery)")
    assert len(tide.heights) == 2400 and tide.step_s == 360 and tide.heights[0][0] == utc("2026-11-29T00:00")
    assert len(tide.extremes) == 38 and tide.extremes[0][1:] == ("high", 0.597)
    assert coops.error_of(COOPS_ERROR) == "No Predictions data was found. Please make sure the Datum input is valid."


@pytest.mark.asyncio
async def test_coops_asks_the_list_once_and_a_station_twice_a_day(sim_clock) -> None:  # type: ignore[no-untyped-def]
    sim_clock.now = NOW - sim_clock.EPOCH
    api = CoopsApi()
    collector = api.collector()
    battery = next(s for s in await collector.stations() if s.id == "8518750")
    assert isinstance(await collector.prediction(battery), OfficialTide)
    await collector.stations()
    await collector.prediction(battery)
    assert api.asked == Counter({"stations": 1, "6": 1, "hilo": 1})
    params = next(r for r in api.requests if r.url.params.get("interval") == "6").url.params
    assert (params["datum"], params["units"], params["time_zone"], params["begin_date"], params["end_date"]) == (
        "MSL",
        "metric",
        "gmt",
        "20261129",
        "20261208",
    )


@pytest.mark.asyncio
async def test_coops_an_error_is_not_covered_in_its_words(sim_clock) -> None:  # type: ignore[no-untyped-def]
    sim_clock.now = NOW - sim_clock.EPOCH
    api = CoopsApi(curve=COOPS_ERROR)
    collector = api.collector()
    battery = next(s for s in await collector.stations() if s.id == "8518750")
    answer = await collector.prediction(battery)
    assert isinstance(answer, NotCovered) and "Datum input" in answer.reason
    assert api.asked["hilo"] == 0


# ---------------------------------------------------------------------------- which prediction answers a point


@pytest.mark.asyncio
async def test_resolve_kartverket_in_norway_coops_near_its_stations_else_none(sim_clock) -> None:  # type: ignore[no-untyped-def]
    sim_clock.now = NOW - sim_clock.EPOCH
    kv, us = KartverketApi().collector(), CoopsApi().collector()
    bergen = await official_tides.resolve(kv, us, *BERGEN)
    assert bergen.tide is not None and bergen.source == "kartverket_tides"
    battery = await official_tides.resolve(kv, us, *BATTERY)
    assert battery.tide is not None and battery.tide.station_id == "8518750"
    # Montauk Point is far from Norway, and 30 km from the nearest harmonic station of the sample
    far = await official_tides.resolve(kv, us, 41.2, -71.6)
    assert far == official_tides.Resolved(None, "outside_coverage")
    outside = await official_tides.resolve(KartverketApi(pre=KV_OUTSIDE).collector(), us, 69.9, 31.0)
    assert (outside.reason, outside.source, outside.detail) == ("outside_coverage", "kartverket_tides", "Position outside area")


@pytest.mark.asyncio
async def test_resolve_a_failing_service_leaves_the_model(sim_clock) -> None:  # type: ignore[no-untyped-def]
    sim_clock.now = NOW - sim_clock.EPOCH

    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    failing = kartverket.KartverketTidesCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(broken)))
    assert await official_tides.resolve(failing, None, *BERGEN) == official_tides.Resolved(None, "unavailable", "kartverket_tides")


# ---------------------------------------------------------------------------- the answer


def test_the_answer_is_the_services_prediction_as_published() -> None:
    resolved = official_tides.Resolved(bergen_tide(), None, "kartverket_tides")
    start = utc("2026-11-30T17:00")
    answer = tides.tides_at(*BERGEN, start, 1.0, 10, NOW, NOT_ASKED, resolved)
    assert answer.model == "Kartverket tide prediction" and answer.prediction.source == "official"
    assert answer.prediction.interpolated is False and "heights" not in answer.derived
    assert (answer.cell.lat, answer.cell.lon) == (60.39, 5.31) and answer.cell.distance_km < 1.0
    published = dict(bergen_tide().heights)
    assert all(published[h.time_utc] == h.height_m for h in answer.heights)
    assert len(answer.heights) == 145
    # every high and low water of the day is Kartverket's, the range of each against the one before it
    table = [e for e in bergen_tide().extremes if start <= e[0] <= start + DAY_S]
    assert [(e.time_utc, e.kind, e.height_m) for e in answer.extremes] == [(t, k, h) for t, k, h in table]
    assert all(e.range_m is not None for e in answer.extremes)
    assert answer.now.next_high is not None and answer.now.next_high.time_utc > NOW
    assert answer.coefficients_estimated == [] and answer.calibration.applied is False
    assert answer.attribution.startswith("Source: the Norwegian Mapping Authority, Hydrographic Service")
    assert "tidal zone" in answer.limits and "EOT20" not in answer.attribution


def test_a_step_that_is_not_the_services_is_interpolated_and_said() -> None:
    resolved = official_tides.Resolved(battery_tide(), None, "coops_tides")
    answer = tides.tides_at(*BATTERY, utc("2026-11-30T17:00"), 1.0, 15, NOW, NOT_ASKED, resolved)
    assert answer.prediction.interpolated is True and answer.derived[0] == "heights"
    published = dict(battery_tide().heights)
    quarter = next(h for h in answer.heights if h.time_utc == utc("2026-11-30T17:15"))  # between 17:12 and 17:18
    low, high = sorted((published[utc("2026-11-30T17:12")], published[utc("2026-11-30T17:18")]))
    assert low <= quarter.height_m <= high
    assert answer.prediction.station_name == "NEW YORK (The Battery)" and "harmonic station" in answer.limits


def test_the_tide_now_is_the_services_and_its_next_waters_are_the_first_to_come() -> None:
    resolved = official_tides.Resolved(bergen_tide(), None, "kartverket_tides")
    trends = set()
    for hour in range(0, 13, 2):
        moment = NOW + hour * 3600
        now = tides.tides_at(*BERGEN, NOW, 1.0, 10, moment, NOT_ASKED, resolved).now
        coming = [(t, kind) for t, kind, _ in bergen_tide().extremes if t > moment]
        assert now.next_high is not None and now.next_high.time_utc == min(t for t, kind in coming if kind == "high")
        assert now.next_low is not None and now.next_low.time_utc == min(t for t, kind in coming if kind == "low")
        if min(abs(t - moment) for t, _, _ in bergen_tide().extremes) > 1800:  # at a turn, two published heights can be equal
            assert now.trend == ("rising" if min(coming)[1] == "high" else "falling")
            trends.add(now.trend)
    assert trends == {"rising", "falling"}


def test_a_hole_in_the_services_heights_is_never_drawn_over() -> None:
    tide = bergen_tide()
    whole = tides.tides_at(*BERGEN, NOW, 1.0, 10, NOW, NOT_ASKED, official_tides.Resolved(tide, None, "kartverket_tides"))
    assert whole.prediction.source == "official"
    holed = tide._replace(heights=tuple(h for h in tide.heights if not NOW + 6 * 3600 < h[0] < NOW + 8 * 3600))
    answer = tides.tides_at(*BERGEN, NOW, 1.0, 10, NOW, NOT_ASKED, official_tides.Resolved(holed, None, "kartverket_tides"))
    assert answer.prediction.source == "model" and answer.prediction.reason == "outside_window"


def test_a_window_the_service_does_not_hold_is_the_model_and_says_why() -> None:
    resolved = official_tides.Resolved(bergen_tide(), None, "kartverket_tides")
    answer = tides.tides_at(*BERGEN, utc("2026-12-20T00:00"), 1.0, 60, NOW, NOT_ASKED, resolved)
    assert answer.model == "FES2022b" and answer.prediction.source == "model"
    assert (answer.prediction.reason, answer.prediction.provider) == ("outside_window", "kartverket_tides")


def test_the_route_serves_the_official_prediction_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))
    monkeypatch.setattr(aggregator, "kartverket_tides", KartverketApi().collector())
    monkeypatch.setattr(aggregator, "coops_tides", CoopsApi().collector())
    client = TestClient(app)
    params = {"lat": BERGEN[0], "lon": BERGEN[1], "days": 1, "interval_minutes": 30}
    official = client.get("/v1/tides", params={**params, "prediction": "official"}).json()
    assert official["prediction"]["source"] == "official" and official["prediction"]["provider"] == "kartverket_tides"
    assert official["model"] == "Kartverket tide prediction"
    plain = client.get("/v1/tides", params=params).json()
    assert plain["model"] == "FES2022b" and plain["prediction"] == {
        "source": "model",
        "provider": None,
        "station_id": None,
        "station_name": None,
        "datum": "mean sea level of the model",
        "step_minutes": None,
        "interpolated": False,
        "note": None,
        "reason": "not_asked",
        "detail": None,
    }
    assert client.get("/v1/tides", params={**params, "prediction": "nearest"}).status_code == 422


def test_north_of_the_model_the_official_prediction_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))
    api = KartverketApi()  # answers the recorded prediction whatever the position
    monkeypatch.setattr(aggregator, "kartverket_tides", api.collector())
    client = TestClient(app)
    tromso = {"lat": 69.6489, "lon": 18.9551, "days": 1}
    official = client.get("/v1/tides", params={**tromso, "prediction": "official"})
    assert official.status_code == 200 and official.json()["cell"]["lat"] == 69.65
    assert api.asked[0].url.params["lat"] == "69.65" and api.asked[0].url.params["lon"] == "18.96"
    assert client.get("/v1/tides", params=tromso).status_code == 200  # FES2022b covers up to 80 N
    assert client.get("/v1/tides", params={"lat": 85.0, "lon": 0.0, "days": 1}).status_code == 404


def test_window_is_fixed_for_a_utc_day() -> None:
    assert window(NOW) == (utc("2026-11-29T00:00"), utc("2026-12-09T00:00"))
    assert window(utc("2026-11-30T23:59")) == window(NOW)


def test_the_route_answers_even_when_both_services_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))

    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client_of = httpx.AsyncClient(transport=httpx.MockTransport(broken))
    monkeypatch.setattr(aggregator, "kartverket_tides", kartverket.KartverketTidesCollector(http_client=client_of))
    monkeypatch.setattr(aggregator, "coops_tides", coops.CoopsTidesCollector(http_client=client_of))
    body = TestClient(app).get("/v1/tides", params={"lat": BATTERY[0], "lon": BATTERY[1], "prediction": "official"}).json()
    assert body["model"] == "FES2022b" and body["prediction"]["reason"] == "unavailable"
    asyncio.run(client_of.aclose())
