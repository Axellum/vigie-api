"""A source that fails after a good read: its last answer never says "nothing now", and what is still served says how old it is.

The avalanche bulletins, the aurora of SWPC, the drought restrictions, the forest fire danger, the lightning of AROME and the
fresh snow of the ski areas: each is read once, then its source answers HTTP 503 while the clock goes on.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from app import clock
from app.collectors.base import Fetched
from app.collectors.meteofrance_lightning import BlockGrid, LightningField, storms_at
from app.collectors.nve_avalanche import NVEAvalancheCollector
from app.collectors.vigieau import VigiEauCollector, VigiEauZonesResult, result_now
from app.models.drought import DroughtAvailability, DroughtDepartmentSummary
from app.services import ski_snow_summary, ski_snowfall
from app.services.forest_fire import query_forest_fire
from tests import test_aurora, test_forest_fire, test_nve_avalanche, test_ski_snowfall, test_vigieau_unavailable
from tests.helpers import Provider, SimClock, make_service

HOUR = 3600


class Outage:
    """Lets ``provider`` answer until ``down``; HTTP 503 from then on."""

    def __init__(self, *providers: Provider) -> None:
        self.down = False
        for provider in providers:
            answer = provider.answer or (lambda request, payload=provider.payload: httpx.Response(200, json=payload))
            provider.answer = lambda request, answer=answer: httpx.Response(503) if self.down else answer(request)


def test_an_expired_avalanche_bulletin_held_is_not_no_bulletin(tmp_path: Path, sim_clock: SimClock) -> None:
    down = False
    test_nve_avalanche._set_now(sim_clock, test_nve_avalanche.NOW)
    transport = httpx.MockTransport(lambda r: httpx.Response(503) if down else httpx.Response(200, content=test_nve_avalanche.WINTER))
    api = make_service(tmp_path / "x.db", nve_avalanche=NVEAvalancheCollector(http_client=httpx.AsyncClient(transport=transport)))
    lat, lon = test_nve_avalanche.NARVIK
    first = asyncio.run(api.get_avalanche_safe(lat, lon))
    assert first is not None and first.status == "active"

    down = True
    sim_clock.now += HOUR
    still = asyncio.run(api.get_avalanche_safe(lat, lon))
    assert still is not None and (still.status, still.max_danger_level, still.stale) == ("active", first.max_danger_level, True)

    sim_clock.now += 48 * HOUR
    assert asyncio.run(api.get_avalanche_safe(lat, lon)) is None
    full = asyncio.run(api.get_avalanches(lat=lat, lon=lon))
    assert (full.status, full.max_danger_level, full.stale) == ("unavailable", None, True) and "not known" in (full.note or "")


def test_the_aurora_says_which_product_is_old_then_that_it_is_unavailable(tmp_path: Path, sim_clock: SimClock) -> None:
    sim_clock.now = test_aurora.utc("2026-10-28T21:00:00") - SimClock.EPOCH
    api, swpc, weather = test_aurora.sky_service(tmp_path)
    outage = Outage(swpc, weather)
    start = sim_clock.now
    fresh = asyncio.run(api.aurora.aurora(69.65, 18.96))
    assert fresh.messages and not fresh.unavailable and "stale_sources" not in fresh.model_dump()
    assert fresh.place and fresh.place.estimate and fresh.place.estimate.clouds_known

    outage.down = True
    sim_clock.now = start + 5 * HOUR
    old = asyncio.run(api.aurora.aurora(69.65, 18.96))
    assert old.kp_now is not None and old.messages and not old.unavailable
    assert len(old.stale_sources) == 4 and all(s.fetched_age_s >= 5 * HOUR for s in old.stale_sources)

    sim_clock.now = start + 10 * HOUR
    older = asyncio.run(api.aurora.aurora(69.65, 18.96))
    assert "noaa_swpc_alerts" in older.unavailable and older.messages == [] and older.solar_wind is None and older.oval is None
    assert [s.provider for s in older.stale_sources] == ["noaa_swpc_kp_forecast"] and older.kp_now is not None
    assert older.place is not None and (older.place.estimate is None or not older.place.estimate.clouds_known)

    sim_clock.now = start + 30 * HOUR
    over = asyncio.run(api.aurora.aurora(69.65, 18.96))
    assert len(over.unavailable) == 4 and over.kp_now is None and over.kp == [] and over.stale_sources == []


def test_no_restriction_read_days_ago_is_not_known_any_more(tmp_path: Path, sim_clock: SimClock) -> None:
    provider = test_vigieau_unavailable._lyon_provider()
    outage = Outage(provider)
    api = make_service(tmp_path / "x.db", vigieau=VigiEauCollector(http_client=provider.client()))
    lyon = test_vigieau_unavailable.LYON
    fresh = asyncio.run(api.get_drought_safe(*lyon))
    assert fresh is not None and fresh.status == "confirmed_none" and not {"stale", "fetched_age_s"} & set(fresh.model_dump())

    outage.down = True
    start = sim_clock.now
    sim_clock.now = start + 5 * HOUR
    old = asyncio.run(api.get_drought_safe(*lyon))
    assert old is not None and (old.status, old.stale, old.fetched_age_s) == ("confirmed_none", True, 5 * HOUR)
    sim_clock.now = start + 7 * 24 * HOUR
    over = asyncio.run(api.get_drought_safe(*lyon))
    assert over is not None and (over.status, over.restrictions_in_force, over.stale) == ("unavailable", None, True)
    route = asyncio.run(api.get_drought_zones(lat=lyon[0], lon=lyon[1])).model_dump()
    assert (route["status"], route["restrictions_in_force"], route["fetched_age_s"]) == ("unavailable", None, 7 * 24 * HOUR)
    assert {held["status"] for held in route["availability"].values()} == {"unavailable"}


def test_the_forest_fire_danger_of_last_week_is_unavailable(sim_clock: SimClock) -> None:
    provider = test_forest_fire._gateway(None)
    outage = Outage(provider)
    collector = test_forest_fire._collector(provider)
    lat, lon = test_forest_fire.CARCASSONNE

    def danger() -> dict[str, Any]:
        return asyncio.run(query_forest_fire(collector, lat=lat, lon=lon)).model_dump()

    fresh = danger()
    assert fresh["status"] == "available" and "stale" not in fresh
    outage.down = True
    sim_clock.now += 5 * HOUR
    old = danger()
    assert old["status"] == "available" and old["stale"] is True and old["fetched_age_s"] == 5 * HOUR
    sim_clock.now += 7 * 24 * HOUR
    assert danger()["status"] == "unavailable"


@pytest.mark.parametrize(("hours", "until"), [([*range(1, 31)], None), ([1, 2], 2), ([1, 2, *range(4, 31)], 2), ([3, 4], 0)])
def test_no_lightning_says_when_the_run_does_not_reach_a_day_ahead(hours: list[int], until: int | None) -> None:
    now = 1_790_000_000 // HOUR * HOUR
    start = datetime.fromtimestamp(now - 24 * HOUR, tz=timezone.utc)

    def calm(to_utc: int) -> BlockGrid:
        valid = datetime.fromtimestamp(to_utc, tz=timezone.utc)
        return BlockGrid(start, valid, 52.0, -5.0, 0.1, 0.1, 1, 120, 150, np.zeros((120, 150), dtype=np.float32))

    run = LightningField(start, {now + i * HOUR: calm(now + i * HOUR) for i in hours})
    storms = storms_at(run, 48.0, 2.0, now, "x")
    assert storms is not None and storms.next_24h is None
    assert storms.model_dump().get("next_24h_until_utc") == (None if until is None else now + until * HOUR)


def test_the_snow_summary_dates_its_snowfall_and_drops_a_day_old_one(sim_clock: SimClock) -> None:
    test_ski_snowfall.set_time(sim_clock, "2026-11-30T17:05:00")
    server = test_ski_snowfall.Instances()
    server.transform = lambda item: test_ski_snowfall.snow_at(item, {"2026-11-30T20:00": 7.2})
    snowfall = test_ski_snowfall.service(server, areas=ski_snowfall.load_areas())
    ski_snow_summary.clear_cache()

    def area() -> dict[str, Any]:
        body = json.loads(asyncio.run(ski_snow_summary.answer(None, snowfall))[0])
        return next(row for row in body["areas"] if row["id"] == "ski-abries-ebfb")

    read = int(clock.wall())
    assert asyncio.run(snowfall.refresh())
    assert area()["snowfall_24h_cm"] is not None and area()["snowfall_read_utc"] == read
    sim_clock.now += 25 * HOUR
    assert (area()["snowfall_24h_cm"], area()["snowfall_48h_cm"], area()["snowfall_read_utc"]) == (None, None, None)


def test_a_restriction_on_one_water_says_nothing_of_the_others_once_old() -> None:
    held = {"SUP": DroughtAvailability(status="available"), "AEP": DroughtAvailability(status="confirmed_none")}
    result = VigiEauZonesResult(status="available", availability=held)
    old = result_now(Fetched(result, stale=True, age_s=25 * HOUR))
    assert (old.status, old.availability["SUP"].status, old.availability["AEP"].status) == ("available", "available", "unavailable")
    assert result.availability["AEP"].status == "confirmed_none"  # the answer held is left as it was read
    for answer in (Fetched(result, age_s=25 * HOUR), Fetched(result, stale=True, age_s=23 * HOUR)):
        assert result_now(answer) is result


def test_the_drought_routes_do_not_repeat_an_old_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    api = make_service(tmp_path / "x.db")
    zones = VigiEauZonesResult(status="available", availability={"AEP": DroughtAvailability(status="confirmed_none")})
    departments = [
        DroughtDepartmentSummary(code="01", name="Ain", restrictions_in_force=False),
        DroughtDepartmentSummary(code="02", name="Aisne", restrictions_in_force=True),
    ]

    def drought(age_s: int) -> tuple[Any, list[Any], dict[str, Any]]:
        async def point(*args: Any, **kwargs: Any) -> Any:
            return Fetched(zones, stale=True, age_s=age_s)

        async def summaries(*args: Any, **kwargs: Any) -> Any:
            return Fetched(departments, stale=True, age_s=age_s)

        monkeypatch.setattr(api.vigieau, "fetch_commune", point)
        monkeypatch.setattr(api.vigieau, "fetch_departments", summaries)
        one = asyncio.run(api.get_drought_zones(commune="69123", water_type="AEP"))
        listed = asyncio.run(api.get_drought_departments()).model_dump()
        return one.restrictions_in_force, [d["restrictions_in_force"] for d in listed["departments"]], listed

    assert drought(5 * HOUR)[:2] == (False, [False, True])
    in_force, listed, body = drought(25 * HOUR)
    assert in_force is None and listed == [None, True] and body["fetched_age_s"] == 25 * HOUR
