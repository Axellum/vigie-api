"""The rain soon at many places (``GET /v1/rain/soon``, ADR 0063), for alerts such as "rain in 12 minutes".

The gateway answers are shaped as in ``tests/test_meteo_gateway.py`` (PIAF) and ``tests/test_radar_half_hour.py`` (the radar of the
Antilles); the rates are made up for each case. No test touches the network.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.attribution import RAIN_PIAF, RAIN_RADAR_HALF_HOUR, credit_text
from app.collectors.meteo_gateway import MeteoGatewayRainCollector, quarter_hour_amounts
from app.collectors.radar_half_hour import RadarHalfHourCollector
from app.models.rain_soon import RAIN_SOON_MAX
from app.services.aggregator import rain_nowcast_of
from app.services.rain_soon import WET_RATE_MM_H, build_rain_soon, read_steps
from tests.conftest import World
from tests.helpers import Provider, SimClock
from tests.test_meteo_gateway import boundary
from tests.test_meteo_gateway import gateway_answer as piaf_answer
from tests.test_radar_half_hour import FORT_DE_FRANCE, latest_image
from tests.test_radar_half_hour import gateway_answer as radar_answer

PARIS = (48.8566, 2.3522)
LYON = (45.764, 4.8357)
OSLO = (59.9139, 10.7522)
T0 = 1_700_000_100  # a 5-minute boundary
DRY = [0.0] * 12

# ------------------------------------------------------------------------------------------------ reading the steps


def test_a_dry_hour_has_no_rain_ahead() -> None:
    reading = read_steps(T0, DRY, T0 + 10)
    assert reading.wet_now is False
    assert reading.rain_starts_utc is None and reading.rain_ends_utc is None
    assert reading.max_mm_h == 0.0


def test_rain_that_starts_later_gives_its_start_and_its_end() -> None:
    rates = [0.0, 0.0, 0.0, 1.2, 3.5, 2.0, 0.0, 0.0, 0.8, 0.0, 0.0, 0.0]
    reading = read_steps(T0, rates, T0 + 60)
    assert reading.wet_now is False
    assert reading.rain_starts_utc == T0 + 3 * 300  # the fourth step
    assert reading.rain_ends_utc == T0 + 6 * 300  # the first dry step after it: the second shower is not joined
    assert reading.max_mm_h == 3.5


def test_rain_now_starts_with_the_current_step_and_may_last_past_the_horizon() -> None:
    reading = read_steps(T0, [2.0] * 12, T0 + 200)
    assert reading.wet_now is True
    assert reading.rain_starts_utc == T0
    assert reading.rain_ends_utc is None  # it lasts to the end of the steps


def test_the_steps_already_over_are_left_out() -> None:
    # The radar of the Antilles starts at the end of its latest image, a few minutes ago: the first steps are over.
    rates = [5.0, 5.0, 0.0, 0.0, 1.0, 0.0]
    reading = read_steps(T0, rates, T0 + 2 * 300 + 30)  # now is in the third step
    assert reading.wet_now is False
    assert reading.rain_starts_utc == T0 + 4 * 300  # the shower of the first steps is past
    assert reading.rain_ends_utc == T0 + 5 * 300
    assert reading.max_mm_h == 1.0  # the rates of the steps not yet over

    assert read_steps(T0, rates, T0 + 6 * 300).max_mm_h is None  # every step is over: nothing is read
    assert read_steps(T0, [], T0).max_mm_h is None


def test_wet_is_above_the_threshold_only() -> None:
    assert read_steps(T0, [WET_RATE_MM_H] + [0.0] * 11, T0).wet_now is False
    assert read_steps(T0, [WET_RATE_MM_H + 0.01] + [0.0] * 11, T0).wet_now is True


@pytest.mark.parametrize("rate", [WET_RATE_MM_H + 0.001, 0.71, 1.0, 4.0])
@pytest.mark.parametrize("position", [0, 1, 2])
def test_a_wet_step_is_never_in_a_quarter_hour_that_v1_point_calls_dry(rate: float, position: int) -> None:
    rates = [0.0] * 12
    rates[3 + position] = rate  # one wet step in the second quarter of an hour, all else dry
    assert read_steps(T0, rates, T0).rain_starts_utc == T0 + (3 + position) * 300
    amounts = quarter_hour_amounts(rates)
    assert amounts[1] > 0.05  # the threshold of rain_expected_60m
    nowcast = rain_nowcast_of({"rain_next_60m": amounts, "rain_next_60m_start_utc": T0, "rain_rate_5m_mm_h": rates}, {})
    assert nowcast.rain_expected_60m is True


# ------------------------------------------------------------------------------------------------ the places


def _piaf(gateway: Provider) -> MeteoGatewayRainCollector:
    return MeteoGatewayRainCollector("http://gateway.test", http_client=gateway.client())


async def test_each_place_reads_its_source_in_the_order_asked(sim_clock: SimClock) -> None:
    now = sim_clock.time()
    start = boundary(now)
    rates = [0.0, 0.0, 1.5, 2.5, 0.0] + [0.0] * 13

    def piaf(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=piaf_answer(start, rates))

    image = latest_image(now)
    radar = Provider(payload=radar_answer(image, [0.0, 0.0, 0.0, 3.0, 3.0, 3.0]))
    answer = await build_rain_soon(
        [OSLO, PARIS, FORT_DE_FRANCE],
        now,
        _piaf(Provider(answer=piaf)),
        RadarHalfHourCollector("http://gateway.test", http_client=radar.client()),
    )

    oslo, paris, fdf = answer.places
    assert (oslo.lat, oslo.lon, oslo.status, oslo.source) == (59.9139, 10.7522, "outside", None)
    assert oslo.rate_5m_mm_h == [] and oslo.wet_now is None

    assert paris.status == "ok" and paris.source == "meteofrance_piaf"
    assert paris.start_utc == start and paris.interval_minutes == 5 and paris.horizon_minutes == 60
    assert paris.rate_5m_mm_h == rates[1:13]  # the twelve slices that end after the current boundary
    assert paris.wet_now is False and paris.rain_starts_utc == start + 300 and paris.rain_ends_utc == start + 900

    assert fdf.status == "ok" and fdf.source == "meteofrance_radar_nowcast" and fdf.horizon_minutes == 30
    assert fdf.start_utc == image and fdf.rain_starts_utc == image + 900 and fdf.rain_ends_utc is None

    assert answer.count == 3 and answer.wet_rate_mm_h == WET_RATE_MM_H
    assert answer.generated_utc == int(now)
    assert answer.attribution is not None
    assert credit_text(*RAIN_PIAF) in answer.attribution and credit_text(*RAIN_RADAR_HALF_HOUR) in answer.attribution
    assert set(answer.derived) == {
        "wet_now",
        "wet_now_source",
        "rain_starts_utc",
        "rain_ends_utc",
        "max_mm_h",
        "radar_mm_h",
        "radar_near_mm_h",
        "radar_far_mm_h",
    }
    # Without the radar mosaics, whether it rains now is the forecast's step of now.
    assert paris.wet_now_source == "forecast" and paris.radar_utc is None and paris.radar_mm_h is None
    assert oslo.wet_now_source is None


async def test_a_covered_place_that_cannot_be_read_is_unknown_never_dry(sim_clock: SimClock) -> None:
    now = sim_clock.time()
    down = Provider(answer=lambda request: httpx.Response(503))
    answer = await build_rain_soon([PARIS, FORT_DE_FRANCE], now, _piaf(down), None)
    assert [p.status for p in answer.places] == ["unknown", "unknown"]
    for place in answer.places:
        assert place.source is None and place.wet_now is None and place.rain_starts_utc is None and place.rate_5m_mm_h == []
    assert answer.attribution is None  # no source was read

    # Without a gateway at all (not configured): the same.
    assert [p.status for p in (await build_rain_soon([PARIS], now, None, None)).places] == ["unknown"]


async def test_two_places_of_one_cell_cost_one_reading_and_a_slow_place_does_not_hold_the_others(
    sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    start = boundary(sim_clock.time())
    gateway = Provider(payload=piaf_answer(start, DRY + [0.0] * 6))
    collector = _piaf(gateway)
    answer = await build_rain_soon([PARIS, (PARIS[0] + 0.001, PARIS[1])], sim_clock.time(), collector, None)
    assert [p.status for p in answer.places] == ["ok", "ok"]
    assert gateway.count == 1  # the same PIAF cell (0.01 degree)

    real = collector.rain_next_hour

    async def slow(lat: float, lon: float) -> Any:
        if lat == LYON[0]:
            raise RuntimeError("down")
        return await real(lat, lon)

    monkeypatch.setattr(collector, "rain_next_hour", slow)
    answer = await build_rain_soon([LYON, PARIS], sim_clock.time(), collector, None)
    assert [p.status for p in answer.places] == ["unknown", "ok"]


# ------------------------------------------------------------------------------------------------ the route


def test_the_route_answers_each_place_in_the_order_asked(world: World) -> None:
    response = world.client.get("/v1/rain/soon", params=[("at", "59.9139,10.7522"), ("at", "48.8566,2.3522")])
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["count"] == 2 and body["wet_rate_mm_h"] == WET_RATE_MM_H
    assert [(p["lat"], p["lon"]) for p in body["places"]] == [(59.9139, 10.7522), (48.8566, 2.3522)]
    assert body["places"][0]["status"] == "outside"
    assert body["places"][1]["status"] in ("ok", "unknown")  # the test instance may have no gateway


def test_the_route_documents_itself_in_openapi(world: World) -> None:
    route = world.client.get("/openapi.json").json()["paths"]["/v1/rain/soon"]["get"]
    assert "Weather" in route["tags"]
    assert {p["name"] for p in route["parameters"]} == {"at"}


@pytest.mark.parametrize(
    "params",
    [
        [],
        [("at", "abc")],
        [("at", "48.8")],
        [("at", "91,0")],
        [("at", "nan,nan")],
        [("at", f"{45 + k / 1000},6") for k in range(RAIN_SOON_MAX + 1)],
    ],
)
def test_the_route_refuses_what_is_not_1_to_100_positions(world: World, params: list[tuple[str, str]]) -> None:
    assert world.client.get("/v1/rain/soon", params=params).status_code == 422


def test_the_route_takes_up_to_100_places(world: World) -> None:
    params = [("at", f"{45 + k / 1000},6") for k in range(RAIN_SOON_MAX)]
    response = world.client.get("/v1/rain/soon", params=params)
    assert response.status_code == 200 and response.json()["count"] == RAIN_SOON_MAX
