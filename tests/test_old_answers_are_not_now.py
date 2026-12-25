"""An old answer served while the providers are out says how old it is, and never stands for now nor for a day that is over.

Every provider answers, then none does (HTTP 503), and the clock goes on: after 1 hour, 8 hours, 26 hours, 6 days. The days to come
stay for as long as one is held; the current conditions, the rain of the next hour, the past days and the warnings drawn from the
sea or the air go when they are over.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.flood_air import OpenMeteoAirQualityCollector, OpenMeteoFloodCollector
from app.collectors.marine import OpenMeteoMarineCollector
from app.collectors.weather import MetNorwayCollector, OpenMeteoCollector
from app.models.schemas import AirQualityStatus, PollenStatus
from app.services.aggregator import AggregatorService
from tests import samples
from tests.helpers import SimClock, make_service

LONDON = (51.5, -0.1)
HOUR = 3600.0
AGES = ("current_age_s", "daily_age_s")


def day(epoch_s: float, ahead: int = 0) -> str:
    return (datetime.fromtimestamp(epoch_s, tz=timezone.utc) + timedelta(days=ahead)).date().isoformat()


class OpenMeteo:
    """Open-Meteo's four APIs, whose answers start now; ``down``: every one answers HTTP 503."""

    def __init__(self, clock: SimClock, offset_s: int = 0) -> None:
        self.clock, self.offset_s, self.down = clock, offset_s, False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        now = self.clock.time()
        if self.down:
            return httpx.Response(503)
        if "marine" in request.url.host:
            return httpx.Response(200, json=samples.marine_payload())
        if "air-quality" in request.url.host:
            return httpx.Response(200, json={"current": {"european_aqi": 40, "dust": 240.0, "uv_index": 3.0}})
        if "flood" in request.url.host:
            days = [day(now, i) for i in range(7)]
            return httpx.Response(200, json={"daily": {"time": days, **{name: [2.0] * 7 for name in ("river_discharge", "river_discharge_mean", "river_discharge_max")}}})
        payload = samples.open_meteo_payload()
        payload["utc_offset_seconds"] = self.offset_s
        payload["daily"]["time"] = [day(now + self.offset_s, i) for i in range(5)]
        quarter = now + self.offset_s - (now + self.offset_s) % 900
        payload["minutely_15"]["time"] = [datetime.fromtimestamp(quarter + 900 * i, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M") for i in range(4)]
        return httpx.Response(200, json=payload)

    def service(self, tmp_path: Path, **others: Any) -> AggregatorService:
        client = httpx.AsyncClient(transport=httpx.MockTransport(self))
        return make_service(
            tmp_path / "x.db",
            open_meteo=OpenMeteoCollector(http_client=client),
            marine=OpenMeteoMarineCollector(http_client=client),
            flood=OpenMeteoFloodCollector(http_client=client),
            air_quality=OpenMeteoAirQualityCollector(http_client=client),
            **others,
        )


def point(api: AggregatorService, at: tuple[float, float] = LONDON) -> dict[str, Any]:
    return asyncio.run(api.build_point_response(*at, marine=True)).model_dump(mode="json")


@pytest.fixture()
def provider(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> OpenMeteo:
    monkeypatch.setattr(time, "time", sim_clock.time)
    return OpenMeteo(sim_clock)


def test_a_fresh_answer_reads_as_before(provider: OpenMeteo, tmp_path: Path) -> None:
    fresh = point(provider.service(tmp_path))
    assert fresh["current"]["temp_c"] == 18.2 and fresh["rain_nowcast"]["mm_per_step"] and len(fresh["daily"]) == 5
    assert not set(AGES) & set(fresh)
    for block in ("marine", "flood_risk", "air_quality"):
        assert fresh[block]["stale"] is False and "fetched_age_s" not in fresh[block]
    assert fresh["local_alert_level"] == "ORANGE"  # the sea and the dust


def test_an_answer_that_ages_loses_what_is_over_and_keeps_the_days_to_come(provider: OpenMeteo, sim_clock: SimClock, tmp_path: Path) -> None:
    api = provider.service(tmp_path)
    start = sim_clock.time()
    days = [d["date"] for d in point(api)["daily"]]
    provider.down = True

    sim_clock.now = 2 * HOUR
    recent = point(api)
    assert recent["current"]["temp_c"] == 18.2 and recent["current_age_s"] == recent["daily_age_s"] == 2 * HOUR
    assert recent["weather_provider"] == "Open-Meteo (stale cache)" and recent["fallback_used"] is True
    assert recent["rain_nowcast"]["mm_per_step"] is None and recent["rain_nowcast"]["rain_expected_60m"] is None  # that hour has ended

    sim_clock.now = 8 * HOUR
    old = point(api)
    assert old["current"] is None and "current_age_s" not in old and old["daily_age_s"] == 8 * HOUR
    assert [d["date"] for d in old["daily"]] == [d for d in days if d >= day(start + 8 * HOUR)]
    for block in ("marine", "flood_risk", "air_quality"):
        assert old[block]["stale"] is True and old[block]["fetched_age_s"] == 8 * HOUR
    assert old["local_alert_level"] is None  # eight hours old, the sea and the dust warn of nothing now

    sim_clock.now = 26 * HOUR
    older = point(api)
    assert [d["date"] for d in older["daily"]] == [d for d in days if d >= day(start + 26 * HOUR)] != []
    assert older["marine"] is None and older["flood_risk"] is None and older["air_quality"] is None

    sim_clock.now = 6 * 24 * HOUR
    over = point(api)
    assert over["daily"] == [] and over["current"] is None and not set(AGES) & set(over)


def test_the_warning_of_the_sea_still_counts_within_six_hours(provider: OpenMeteo, sim_clock: SimClock, tmp_path: Path) -> None:
    api = provider.service(tmp_path)
    point(api)
    provider.down = True
    sim_clock.now = 6 * HOUR
    assert point(api)["local_alert_level"] == "ORANGE"


def test_the_first_day_is_today_at_the_place(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(time, "time", sim_clock.time)
    tokyo = OpenMeteo(sim_clock, offset_s=9 * 3600)
    api = tokyo.service(tmp_path)
    point(api, (35.7, 139.7))
    tokyo.down = True
    for hours in (3, 12, 20, 30):
        sim_clock.now = hours * HOUR
        assert point(api, (35.7, 139.7))["daily"][0]["date"] == day(sim_clock.time() + 9 * 3600)


def test_a_fresh_answer_read_before_midnight_does_not_start_with_yesterday(provider: OpenMeteo, sim_clock: SimClock, tmp_path: Path) -> None:
    api = provider.service(tmp_path)
    to_midnight = 86400 - sim_clock.time() % 86400
    sim_clock.now = to_midnight - 60
    yesterday = point(api)["daily"][0]["date"]
    sim_clock.now = to_midnight + 60
    after = point(api)
    assert after["weather_provider"] == "Open-Meteo" and "daily_age_s" not in after
    assert after["daily"][0]["date"] == day(sim_clock.time()) > yesterday


def test_the_zones_of_the_displays_have_no_old_now_nor_past_day(provider: OpenMeteo, sim_clock: SimClock, tmp_path: Path) -> None:
    api = provider.service(tmp_path)
    asyncio.run(api.build_snapshot())
    provider.down = True
    sim_clock.now = 26 * HOUR
    snapshot = asyncio.run(api.build_snapshot())
    assert snapshot.zones
    for zone in snapshot.zones:
        assert zone.current is None and zone.rain_next_60m is None and zone.weather_source == "Open-Meteo (stale cache)"
        assert zone.daily_10d and zone.daily_10d[0].date >= day(sim_clock.time() + zone.utc_offset_s)


def test_the_more_recent_of_two_old_answers_is_served(provider: OpenMeteo, sim_clock: SimClock, tmp_path: Path) -> None:
    """MET Norway held an answer from an outage of days ago; Open-Meteo answered since, until two hours ago."""
    down = {"met": False}
    met_client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503) if down["met"] else httpx.Response(200, json=samples.metno_payload())))
    api = provider.service(tmp_path, met_norway=MetNorwayCollector(http_client=met_client))
    provider.down = True
    assert point(api)["weather_provider"].startswith("MET Norway")
    provider.down, down["met"] = False, True
    sim_clock.now = 48 * HOUR
    assert point(api)["weather_provider"] == "Open-Meteo"
    provider.down = True
    sim_clock.now = 50 * HOUR
    later = point(api)
    assert later["weather_provider"] == "Open-Meteo (stale cache)" and later["current"]["temp_c"] == 18.2


def test_the_days_that_complete_another_model_carry_their_age(provider: OpenMeteo, sim_clock: SimClock, tmp_path: Path) -> None:
    api = provider.service(tmp_path)
    assert "daily_age_s" not in asyncio.run(api.open_meteo.fetch_daily(48.85, 2.35))
    provider.down = True
    sim_clock.now = 10 * HOUR
    assert asyncio.run(api.open_meteo.fetch_daily(48.85, 2.35))["daily_age_s"] == 10 * HOUR


@pytest.mark.parametrize("budget_used_up", [False, True])
def test_a_more_recent_answer_of_the_second_source_is_served(
    provider: OpenMeteo, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, budget_used_up: bool
) -> None:
    """Open-Meteo stops (an outage, or its budget used up), MET Norway answers at 8 hours, then stops too."""
    down = {"met": False}
    met_client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503) if down["met"] else httpx.Response(200, json=samples.metno_payload())))
    api = provider.service(tmp_path, met_norway=MetNorwayCollector(http_client=met_client))
    point(api)
    if budget_used_up:
        monkeypatch.setattr(api.open_meteo.budget, "try_spend", lambda *args, **kwargs: False)
    else:
        provider.down = True
    sim_clock.now = 8 * HOUR
    assert point(api)["weather_provider"].startswith("MET Norway")
    down["met"] = True
    sim_clock.now = 10 * HOUR
    later = point(api)
    assert later["weather_provider"].startswith("MET Norway") and later["current"] is not None and later["current_age_s"] == 2 * HOUR


def test_the_pollens_keep_their_days_to_come_past_the_ceiling_of_the_air(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    api = make_service(tmp_path / "x.db")
    peaks = PollenStatus(stale=True)

    async def held(lat: float, lon: float) -> AirQualityStatus:
        return AirQualityStatus(european_aqi=40, stale=True, fetched_age_s=int(30 * HOUR), pollens=peaks)

    monkeypatch.setattr(api.air_quality, "fetch_air_quality", held)
    assert asyncio.run(api.get_air_quality_safe(*LONDON)) is None
    answer = asyncio.run(api.get_pollens(*LONDON))
    assert answer.status == "available" and answer.stale is True
