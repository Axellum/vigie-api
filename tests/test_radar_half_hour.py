"""The rain of the next half hour in Martinique and Guadeloupe, Météo-France's radar extended by a vigie-meteo gateway (ADR 0050).

The answers are shaped as the gateway's ``GET /v1/radar/antilles/nowcast`` of its code on 2026-11-28 (``app/main.py`` of
vigie-meteo): six 5-minute steps from ``radar_time``, ``source_model`` ``vigie-radar-extrapolation``. The rates are made up for
each case. No test touches the network.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.attribution import RAIN_RADAR_HALF_HOUR, credit_text
from app.collectors.radar_half_hour import (
    SOURCE_MODEL,
    HalfHourOfRain,
    RadarHalfHourCollector,
    RadarSteps,
    island_of,
    parse_radar_nowcast,
    quarter_hour_amounts,
)
from app.collectors.weather import OpenMeteoCollector
from tests.helpers import Provider, SimClock, forecast_provider, make_service

FORT_DE_FRANCE = (14.6037, -61.0731)
POINTE_A_PITRE = (16.2411, -61.5331)
MARIE_GALANTE = (15.95, -61.27)
SAINT_MARTIN = (18.07, -63.05)
PARIS = (48.8566, 2.3522)
RATES = [0.0, 2.8, 5.04, 5.04, 0.0, 0.0]  # mm/h, made up: a shower from the second step


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def gateway_answer(radar_time: int, rates: Sequence[Any], model: str = SOURCE_MODEL) -> dict[str, Any]:
    """An answer of the gateway: one step per rate from ``radar_time``."""
    return {
        "area": "antilles",
        "island": "martinique",
        "latitude": FORT_DE_FRANCE[0],
        "longitude": FORT_DE_FRANCE[1],
        "radar_time": _iso(radar_time),
        "interval_minutes": 5,
        "horizon_minutes": 30,
        "min_mm_h": 0.5,
        "steps": [
            {"start": _iso(radar_time + 300 * i), "end": _iso(radar_time + 300 * (i + 1)), "mm_h": rate}
            for i, rate in enumerate(rates)
        ],
        "motion": {"state": "measured", "speed_kmh": 30.0, "from_deg": 90.0},
        "source_model": model,
        "attribution": "Source : Météo-France, mosaïque radar lame d'eau (Licence Ouverte 2.0), prolongée de 30 min par Vigie",
    }


def latest_image(now_s: float) -> int:
    """The end of the latest radar image a few minutes ago: the 5-minute boundary before, minus 5 minutes."""
    return int(now_s) // 300 * 300 - 300


def test_only_points_of_the_islands_ask_the_gateway() -> None:
    assert island_of(*FORT_DE_FRANCE) == "martinique"
    assert island_of(*POINTE_A_PITRE) == "guadeloupe"
    assert island_of(*MARIE_GALANTE) == "guadeloupe"
    assert island_of(*SAINT_MARTIN) is None  # inside the ANTILLES radar grid, outside the islands of the bench
    assert island_of(*PARIS) is None


def test_an_answer_is_read_step_by_step() -> None:
    steps = parse_radar_nowcast(gateway_answer(1_795_900_500, [*RATES[:5], None]))
    assert steps == RadarSteps(start_utc=1_795_900_500, mm_h=(*RATES[:5], None))


@pytest.mark.parametrize(
    "change",
    [
        {"source_model": "meteofrance-piaf"},
        {"interval_minutes": 15},
        {"steps": []},
        {"radar_time": "2026-11-28T19:15:00"},  # no time zone
    ],
)
def test_an_answer_that_is_not_the_extended_radar_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        parse_radar_nowcast({**gateway_answer(1_795_900_500, RATES), **change})


@pytest.mark.parametrize("bad", [-1.0, 900.0, True, "2.0", float("nan")])
def test_a_rate_out_of_range_is_refused(bad: Any) -> None:
    with pytest.raises(ValueError):
        parse_radar_nowcast(gateway_answer(1_795_900_500, [bad, *RATES[1:]]))


def test_steps_that_do_not_follow_the_radar_time_are_refused() -> None:
    answer = gateway_answer(1_795_900_500, RATES)
    answer["steps"][3]["start"] = _iso(1_795_900_500 + 300 * 4)
    with pytest.raises(ValueError):
        parse_radar_nowcast(answer)


def test_the_quarter_hour_amounts_are_the_sums_of_three_five_minute_steps() -> None:
    assert quarter_hour_amounts(RATES) == [0.65, 0.42]
    assert quarter_hour_amounts([0.0] * 6) == [0.0, 0.0]


async def test_the_collector_snaps_the_point_and_caches_the_answer(sim_clock: SimClock) -> None:
    image = latest_image(sim_clock.time())
    gateway = Provider(payload=gateway_answer(image, RATES))
    collector = RadarHalfHourCollector("http://gateway.test", http_client=gateway.client())

    assert await collector.rain_next_half_hour(*FORT_DE_FRANCE) == HalfHourOfRain(image, RATES)
    assert await collector.rain_next_half_hour(FORT_DE_FRANCE[0] + 0.001, FORT_DE_FRANCE[1]) == HalfHourOfRain(image, RATES)
    assert gateway.count == 1  # the same cell: from the cache
    assert gateway.requests[0].url.path == "/v1/radar/antilles/nowcast"
    assert gateway.query(0) == {"lat": "14.6", "lon": "-61.07"}  # the rain grid, 0.01 degree

    assert await collector.rain_next_half_hour(*SAINT_MARTIN) is None  # outside the islands: not asked
    assert await collector.rain_next_half_hour(*PARIS) is None
    assert gateway.count == 1


async def test_a_step_the_radars_do_not_see_leaves_the_half_hour_unknown(sim_clock: SimClock) -> None:
    gateway = Provider(payload=gateway_answer(latest_image(sim_clock.time()), [*RATES[:5], None]))
    collector = RadarHalfHourCollector("http://gateway.test", http_client=gateway.client())
    assert await collector.rain_next_half_hour(*FORT_DE_FRANCE) is None


async def test_an_old_image_is_not_used_even_from_the_cache(sim_clock: SimClock) -> None:
    image = latest_image(sim_clock.time())
    answers = [httpx.Response(200, json=gateway_answer(image, RATES))]

    def answer(request: httpx.Request) -> httpx.Response:
        return answers.pop(0) if answers else httpx.Response(503)

    collector = RadarHalfHourCollector("http://gateway.test", http_client=Provider(answer=answer).client())
    assert await collector.rain_next_half_hour(*FORT_DE_FRANCE) == HalfHourOfRain(image, RATES)
    sim_clock.advance(300)  # expired, the gateway is down: the copy kept is still recent enough
    assert await collector.rain_next_half_hour(*FORT_DE_FRANCE) == HalfHourOfRain(image, RATES)
    sim_clock.advance(900)  # the image is now more than 20 minutes old
    assert await collector.rain_next_half_hour(*FORT_DE_FRANCE) is None


async def test_a_gateway_without_a_recent_image_gives_nothing(sim_clock: SimClock) -> None:
    down = Provider(answer=lambda request: httpx.Response(503))
    collector = RadarHalfHourCollector("http://gateway.test", http_client=down.client())
    assert await collector.rain_next_half_hour(*FORT_DE_FRANCE) is None
    assert collector.last_error is not None


def _service(tmp_path: Path, gateway: Optional[RadarHalfHourCollector]) -> Any:
    extra: dict[str, Any] = {"open_meteo": OpenMeteoCollector(http_client=forecast_provider().client())}
    if gateway is not None:
        extra["radar_half_hour"] = gateway
    return make_service(tmp_path / "half-hour.db", **extra)


async def test_the_point_takes_the_half_hour_and_says_how_far_it_goes(sim_clock: SimClock, tmp_path: Path) -> None:
    image = latest_image(sim_clock.time())
    gateway = Provider(payload=gateway_answer(image, RATES))
    service = _service(tmp_path, RadarHalfHourCollector("http://gateway.test", http_client=gateway.client()))

    point = await service.build_point_response(*FORT_DE_FRANCE)
    rain = point.rain_nowcast
    assert rain.horizon_minutes == 30
    assert rain.rate_5m_mm_h == RATES
    assert rain.mm_per_step == [0.65, 0.42]  # two quarter-hours: the model's hour is not used
    assert rain.start_utc == image and rain.interval_minutes == 15
    assert rain.max_mm_h == 5.04
    assert rain.rain_expected_60m is True
    assert rain.attribution == credit_text(*RAIN_RADAR_HALF_HOUR)  # the steps come from the extended radar alone
    # credited in the weather block too, as PIAF is (the credit of `/v1/points` is made of these)
    assert point.weather_attribution is not None and credit_text(*RAIN_RADAR_HALF_HOUR) in point.weather_attribution

    # The embedded frame reads an hour: for such a point it has none, never an hour completed with dry steps
    frame = (await service.build_embedded_frame(lat=FORT_DE_FRANCE[0], lon=FORT_DE_FRANCE[1])).splitlines()
    assert "RAIN5M|GPS|" in frame
    zone = next(line for line in frame if line.startswith("ZONE|GPS|")).split("|")
    assert zone[16:19] == ["", "", ""]


async def test_a_dry_half_hour_says_nothing_of_the_rest_of_the_hour(sim_clock: SimClock, tmp_path: Path) -> None:
    gateway = Provider(payload=gateway_answer(latest_image(sim_clock.time()), [0.0] * 6))
    service = _service(tmp_path, RadarHalfHourCollector("http://gateway.test", http_client=gateway.client()))
    rain = (await service.build_point_response(*FORT_DE_FRANCE)).rain_nowcast
    assert rain.mm_per_step == [0.0, 0.0] and rain.max_mm_h == 0.0
    assert rain.rain_expected_60m is None


async def test_the_places_of_a_map_take_the_half_hour_too(sim_clock: SimClock, tmp_path: Path) -> None:
    gateway = Provider(payload=gateway_answer(latest_image(sim_clock.time()), RATES))
    service = _service(tmp_path, RadarHalfHourCollector("http://gateway.test", http_client=gateway.client()))
    answer = await service.build_points_response([FORT_DE_FRANCE, PARIS])
    martinique, paris = answer.places
    assert martinique.rain_nowcast is not None and martinique.rain_nowcast.horizon_minutes == 30
    assert martinique.rain_nowcast.rate_5m_mm_h == RATES
    assert paris.rain_nowcast is not None and paris.rain_nowcast.horizon_minutes == 60  # Open-Meteo's hour, as before


async def test_the_zones_of_the_dashboard_do_not_ask_the_gateway(sim_clock: SimClock, tmp_path: Path) -> None:
    gateway = Provider(payload=gateway_answer(latest_image(sim_clock.time()), RATES))
    service = _service(tmp_path, RadarHalfHourCollector("http://gateway.test", http_client=gateway.client()))
    bundle, _ = await service.fetch_weather_with_fallback(*FORT_DE_FRANCE, half_hour=False)
    assert bundle is not None and "rain_half_hour" not in bundle
    assert gateway.count == 0


async def test_without_the_half_hour_the_rain_stays_the_weather_provider_s(sim_clock: SimClock, tmp_path: Path) -> None:
    down = Provider(answer=lambda request: httpx.Response(503))
    for gateway in (None, RadarHalfHourCollector("http://gateway.test", http_client=down.client())):
        rain = (await _service(tmp_path, gateway).build_point_response(*FORT_DE_FRANCE)).rain_nowcast
        assert rain.horizon_minutes == 60
        assert rain.rate_5m_mm_h is None
        assert rain.mm_per_step == [0.0, 0.2, 0.5, 0.1]  # tests/samples.py
        assert rain.attribution is not None and credit_text(*RAIN_RADAR_HALF_HOUR) not in rain.attribution


def test_the_source_is_listed_as_off_without_a_gateway(tmp_path: Path) -> None:
    service = _service(tmp_path, None)
    off = {item["provider_id"]: item["reason"] for item in service.disabled_sources()}
    assert "VIGIE_METEO_GATEWAY_URL" in off["meteofrance_radar_nowcast"]
    assert all(c.provider_id != "meteofrance_radar_nowcast" for c in service.get_all_collectors())


def test_the_gateway_switches_it_on_unless_the_overseas_weather_is_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_METEO_GATEWAY_URL", "http://gateway.test")
    assert make_service(tmp_path / "on.db").radar_half_hour is not None
    monkeypatch.setenv("VIGIE_METEO_GATEWAY_OVERSEAS", "0")
    assert make_service(tmp_path / "off.db").radar_half_hour is None
