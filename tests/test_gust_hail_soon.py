"""The gusts and hail soon at many places (``GET /v1/gusts-hail/soon``, ADR 0075), for alerts such as "gusts of 85 km/h around 15:30".

The gateway answers are shaped as in ``tests/test_meteofrance_shortterm.py`` (its ``step`` and ``payload``); the gusts and the hail are
made up for each case. No test touches the network.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.attribution import credit_text
from app.collectors.meteofrance_shortterm import (
    HAIL_KG_M2,
    HAIL_SMALL_KG_M2,
    MeteoFranceShortTermCollector,
    parse_gateway_shortterm,
    summarize,
)
from app.models.gust_hail_soon import GUST_HAIL_SOON_MAX
from app.services.gust_hail_soon import build_gust_hail_soon, hail_level
from tests.conftest import World
from tests.helpers import Provider, SimClock
from tests.test_meteofrance_shortterm import BASE, VANNES, payload, quiet, step

OSLO = (59.9139, 10.7522)
LYON = (45.764, 4.8357)
FORT_DE_FRANCE = (14.6161, -61.0588)


def gateway(steps: list[dict[str, Any]], status: int = 200) -> Provider:
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/shortterm"
        if status != 200:
            return httpx.Response(status, json={"title": "x"})
        return httpx.Response(200, json=payload(steps))

    return Provider(answer=answer)


def collector(provider: Provider) -> MeteoFranceShortTermCollector:
    return MeteoFranceShortTermCollector("http://gateway.test", http_client=provider.client())


def at_run(sim_clock: SimClock, seconds: int = 10) -> float:
    """Put the clock ``seconds`` after the run's hour and give the time."""
    sim_clock.now = BASE - SimClock.EPOCH + seconds
    return sim_clock.time()


# ------------------------------------------------------------------------------------------------ the places


async def test_each_place_reads_its_steps_in_the_order_asked(sim_clock: SimClock) -> None:
    now = at_run(sim_clock)
    steps = [
        step(k, gust=40 + 3 * k if k <= 10 else 70 - k, hail=20.0 if k == 6 else 9.0 if k == 5 else 1.0 if k == 7 else 0.0)
        for k in range(1, 25)
    ]
    answer = await build_gust_hail_soon([OSLO, VANNES, FORT_DE_FRANCE], now, collector(gateway(steps)))

    oslo, vannes, fdf = answer.places
    assert (oslo.lat, oslo.lon, oslo.status, oslo.source) == (59.9139, 10.7522, "outside", None)
    assert oslo.gust_kmh == [] and oslo.hail_kg_m2 == [] and oslo.rain_mm == [] and oslo.gust_max_kmh is None and oslo.hail_level is None
    assert fdf.status == "outside" and fdf.rain_mm == []  # AROME-PI is metropolitan France and Corsica only

    assert vannes.status == "ok" and vannes.source == "meteofrance_shortterm"
    assert vannes.run_utc == BASE and vannes.interval_minutes == 15
    assert vannes.step_end_utc == [BASE + 900 * k for k in range(1, 25)]
    assert vannes.gust_kmh == [s["wind_gust_kmh"] for s in steps]
    assert vannes.hail_kg_m2[4:7] == [9.0, 20.0, 1.0]
    assert vannes.gust_max_kmh == 70 and vannes.gust_max_at_utc == BASE + 900 * 10  # the first step that reaches it
    assert vannes.hail_level == "hail" and vannes.hail_max_kg_m2 == 20.0
    assert vannes.hail_first_at_utc == BASE + 900 * 5  # small hail comes before the hail
    assert vannes.horizon_minutes == 6 * 60

    assert answer.count == 3 and answer.generated_utc == int(now)
    assert (answer.hail_small_kg_m2, answer.hail_kg_m2) == (HAIL_SMALL_KG_M2, HAIL_KG_M2)
    assert answer.attribution == credit_text("meteofrance_shortterm")
    assert set(answer.derived) >= {"gust_max_kmh", "hail_level", "hail_first_at_utc"}
    assert "rain_mm" not in answer.derived


async def test_it_agrees_with_short_term_of_v1_point(sim_clock: SimClock) -> None:
    """Same cell, same steps, same levels as the point: an alert never says what the Details page does not show."""
    now = at_run(sim_clock, 900 * 3 + 30)  # the first three steps are past
    steps = [
        step(k, gust=95 if k == 8 else 30, hail=8.0 if k == 12 else 0.0, rain=round(0.25 * (k % 5), 2))
        for k in range(1, 25)
    ]
    provider = gateway(steps)
    short = collector(provider)
    answer = await build_gust_hail_soon([VANNES], now, short)
    point = await short.short_term(*VANNES)
    assert point is not None and provider.count == 1  # the point is read from the cache the batch filled
    place = answer.places[0]
    assert place.step_end_utc == [s.time_utc for s in point.steps]
    assert place.gust_kmh == [s.wind_gust_kmh for s in point.steps]
    assert place.rain_mm == [s.rain_mm for s in point.steps]
    assert len(place.rain_mm) == len(place.step_end_utc)
    assert (place.gust_max_kmh, place.gust_max_at_utc) == (point.gusts.max_kmh, point.gusts.at_utc)
    assert (place.hail_level, place.hail_max_kg_m2, place.hail_first_at_utc) == (point.hail.level, point.hail.max_kg_m2, point.hail.first_at_utc)
    assert place.hail_level == "small_hail"


async def test_missing_or_null_rain_mm_stays_none_and_keeps_status_ok(sim_clock: SimClock) -> None:
    """Omitted or null gateway rain_mm stays None (JSON null), never 0.0, and does not turn the place unknown."""
    now = at_run(sim_clock)
    steps = [
        step(1),  # rain_mm omitted
        {**step(2), "rain_mm": None},  # explicit null
        step(3, rain=0.0),
        step(4, rain=1.35),
    ]
    answer = await build_gust_hail_soon([VANNES], now, collector(gateway(steps)))
    place = answer.places[0]
    assert place.status == "ok"
    assert place.rain_mm == [None, None, 0.0, 1.35]
    dumped = answer.model_dump(mode="json")
    assert dumped["places"][0]["rain_mm"] == [None, None, 0.0, 1.35]
    assert "rain_mm" not in dumped["derived"]


async def test_a_calm_place_says_so_with_its_steps(sim_clock: SimClock) -> None:
    now = at_run(sim_clock)
    place = (await build_gust_hail_soon([VANNES], now, collector(gateway(quiet())))).places[0]
    assert place.status == "ok" and place.gust_max_kmh == 20 and place.hail_level == "none" and place.hail_first_at_utc is None
    assert len(place.gust_kmh) == 24


@pytest.mark.parametrize("status", [503, 500])
async def test_a_covered_place_that_cannot_be_read_is_unknown_never_calm(sim_clock: SimClock, status: int) -> None:
    now = at_run(sim_clock)
    answer = await build_gust_hail_soon([VANNES, LYON], now, collector(gateway(quiet(), status=status)))
    assert [p.status for p in answer.places] == ["unknown", "unknown"]
    for place in answer.places:
        assert place.source is None and place.gust_kmh == [] and place.hail_kg_m2 == [] and place.rain_mm == []
        assert place.gust_max_kmh is None and place.hail_level is None
    assert answer.attribution is None  # no source was read

    # Without a gateway at all (not configured): the same.
    assert [p.status for p in (await build_gust_hail_soon([VANNES], now, None)).places] == ["unknown"]


async def test_off_the_model_map_is_outside_and_a_run_entirely_past_is_unknown(sim_clock: SimClock) -> None:
    now = at_run(sim_clock)
    assert (await build_gust_hail_soon([VANNES], now, collector(gateway([], status=404)))).places[0].status == "outside"

    # A run whose every step ended before now: nothing ahead was read.
    late = at_run(sim_clock, 900 * 25)
    old = await build_gust_hail_soon([VANNES], late, collector(gateway(quiet())))
    assert old.places[0].status == "unknown"
    assert summarize(parse_gateway_shortterm(payload(quiet())), late) is None  # as the point: no short_term


async def test_two_places_of_one_cell_cost_one_reading_and_a_slow_place_does_not_hold_the_others(
    sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = at_run(sim_clock)
    provider = gateway(quiet())
    short = collector(provider)
    answer = await build_gust_hail_soon([VANNES, (VANNES[0] + 0.004, VANNES[1] - 0.003)], now, short)
    assert [p.status for p in answer.places] == ["ok", "ok"]
    assert provider.count == 1  # the same cell of the forecast grid (0.05 degree)

    real = short.raw_steps

    async def failing(lat: float, lon: float) -> Any:
        if lat == LYON[0]:
            raise RuntimeError("down")
        return await real(lat, lon)

    monkeypatch.setattr(short, "raw_steps", failing)
    answer = await build_gust_hail_soon([LYON, VANNES], now, short)
    assert [p.status for p in answer.places] == ["unknown", "ok"]


@pytest.mark.parametrize(("kg_m2", "level"), [(0.0, "none"), (7.9, "none"), (8.0, "small_hail"), (15.9, "small_hail"), (16.0, "hail")])
def test_the_hail_levels_are_meteo_frances(kg_m2: float, level: str) -> None:
    assert hail_level(kg_m2) == level


# ------------------------------------------------------------------------------------------------ the route


def test_the_route_answers_each_place_in_the_order_asked(world: World) -> None:
    response = world.client.get("/v1/gusts-hail/soon", params=[("at", "59.9139,10.7522"), ("at", "47.66,-2.76")])
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["count"] == 2 and body["hail_small_kg_m2"] == HAIL_SMALL_KG_M2
    assert [(p["lat"], p["lon"]) for p in body["places"]] == [(59.9139, 10.7522), (47.66, -2.76)]
    assert body["places"][0]["status"] == "outside"
    assert body["places"][0]["rain_mm"] == []
    assert body["places"][1]["status"] in ("ok", "unknown")  # the test instance may have no gateway
    assert isinstance(body["places"][1]["rain_mm"], list)


def test_the_route_documents_itself_in_openapi(world: World) -> None:
    route = world.client.get("/openapi.json").json()["paths"]["/v1/gusts-hail/soon"]["get"]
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
        [("at", f"{45 + k / 1000},6") for k in range(GUST_HAIL_SOON_MAX + 1)],
    ],
)
def test_the_route_refuses_what_is_not_1_to_100_positions(world: World, params: list[tuple[str, str]]) -> None:
    assert world.client.get("/v1/gusts-hail/soon", params=params).status_code == 422


def test_the_route_takes_up_to_100_places(world: World) -> None:
    params = [("at", f"{45 + k / 1000},6") for k in range(GUST_HAIL_SOON_MAX)]
    response = world.client.get("/v1/gusts-hail/soon", params=params)
    assert response.status_code == 200 and response.json()["count"] == GUST_HAIL_SOON_MAX
