"""The weather of a fixed list of towns, read in batches and kept ready (``GET /v1/towns/weather``, ADR 0052).

The instances are simulated from real answers recorded on 2026-11-29 (``tests/fixtures/towns_weather``); nothing here touches the
network. What is pinned: the bundled list; a reading keeps the source's values and units (null for what it did not give); France asks
the gateway and the rest of the world the self-hosted Open-Meteo, in batches, one request per node; the public Open-Meteo API is never
asked; a batch that fails keeps its towns' previous readings through one missed read, not two (ADR 0093); the answer is ready bytes
with an entity tag and a 304; it is read back from disk after a restart, with who asked for it (ADR 0093); and the scheduler reads it
only for an answer a visitor asked for within the last day, before the restart included.
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.collectors.weather import OpenMeteoCollector
from app.main import aggregator, app
from app.models.towns_weather import TownsWeatherResponse
from app.services import towns_weather as tw
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "towns_weather"
GATEWAY_ITEMS = json.loads((FIXTURES / "gateway-meteofrance-3.json").read_text(encoding="utf-8"))
OPEN_METEO_ITEMS = json.loads((FIXTURES / "open-meteo-3.json").read_text(encoding="utf-8"))
# Twenty real places read on 2026-12-18 at 11:29 UTC with the parameters of today (``forecast_hours=4``); see the README of the folder.
GATEWAY_FOUR_HOURS = json.loads((FIXTURES / "gateway-meteofrance-10-four-hours.json").read_text(encoding="utf-8"))
OPEN_METEO_FOUR_HOURS = json.loads((FIXTURES / "open-meteo-10-four-hours.json").read_text(encoding="utf-8"))
GATEWAY = "http://gateway.test:8000"
OPEN_METEO = "http://open-meteo.test:8081/v1/forecast"
RECORDED_AT = "2026-11-29T07:20:00"  # five minutes after the recorded conditions (07:15 UTC)


def at(text: str) -> float:
    from datetime import datetime, timezone

    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


def set_time(sim_clock: SimClock, text: str) -> None:
    sim_clock.now = at(text) - SimClock.EPOCH


TOWNS = (
    tw.Town("fr-75056", "Paris", None, "FR", 48.8566, 2.3522, 2_100_000),
    tw.Town("fr-69123", "Lyon", None, "FR", 45.7676, 4.8344, 520_000),
    tw.Town("ne-Q1490", "Tokyo", None, "JP", 35.687, 139.7495, 35_676_000),
    tw.Town("ne-Q60", "New York", None, "US", 40.7519, -73.982, 19_040_000),
    tw.Town("ne-Q174", "São Paulo", None, "BR", -23.5567, -46.627, 18_845_000),
)


class Instances:
    """The gateway and the self-hosted Open-Meteo: each location of a request is answered with a recorded location, its position
    replaced; ``failing`` hosts answer 500."""

    def __init__(self, gateway: Optional[list[dict[str, Any]]] = None, open_meteo: Optional[list[dict[str, Any]]] = None) -> None:
        self.asked: list[tuple[str, int, dict[str, str]]] = []  # (host, locations, params)
        self.failing: set[str] = set()
        self.transform: Optional[Any] = None
        self.recorded = {"gateway": gateway or GATEWAY_ITEMS, "open-meteo": open_meteo or OPEN_METEO_ITEMS}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = urlsplit(str(request.url)).hostname or ""
        assert "open-meteo.com" not in host  # the public API is never asked
        params = dict(request.url.params)
        lats, lons = params["latitude"].split(","), params["longitude"].split(",")
        assert len(lats) == len(lons)
        self.asked.append((host, len(lats), params))
        if host in self.failing:
            return httpx.Response(500, text="error")
        recorded = self.recorded["gateway" if host.startswith("gateway") else "open-meteo"]
        items = []
        for index, (lat, lon) in enumerate(zip(lats, lons, strict=True)):
            item = copy.deepcopy(recorded[index % len(recorded)])
            item["latitude"], item["longitude"] = float(lat), float(lon)
            if self.transform is not None:
                self.transform(item)
            items.append(item)
        return httpx.Response(200, json=items if len(items) > 1 else items[0])


def service(server: Instances, towns: tuple[tw.Town, ...] = TOWNS, store: Optional[Path] = None, gateway: Optional[str] = GATEWAY,
            open_meteo: Optional[str] = OPEN_METEO) -> tw.TownsWeatherService:  # fmt: skip
    return tw.TownsWeatherService(towns, 0.05, gateway, open_meteo, store_path=store, http_client=Provider(answer=server).client())


def rows_by_id(body: bytes) -> dict[str, dict[str, Any]]:
    answer = json.loads(body)
    return {row[0]: dict(zip(answer["fields"], row, strict=True)) for row in answer["towns"]}


# ============================================================================
# The list
# ============================================================================


def test_the_bundled_list_of_towns() -> None:
    towns = tw.load_towns()
    # 3,832 towns since the list takes 36 requests a read (ADR 0090, amendment), then 251 ski areas and 3,620 beaches (ADR 0095)
    assert 1_500 <= sum(1 for town in towns if town.kind == tw.KIND_TOWN) <= 4_000 and len(towns) <= 8_000
    assert len({town.id for town in towns}) == len(towns)
    populations = [town.population or 0 for town in towns]
    assert populations == sorted(populations, reverse=True)
    by_id = {town.id: town for town in towns}
    paris = by_id["fr-75056"]
    assert paris.name == "Paris" and paris.country == "FR" and abs(paris.lat - 48.857) < 0.01 and abs(paris.lon - 2.352) < 0.01
    assert {"GP", "MQ", "GF", "RE", "YT"} <= {town.country for town in towns}  # the overseas departments
    assert sum(1 for town in towns if town.id.startswith("fr-")) > 900
    for town in towns:
        assert len(town.country) == 2 and town.country.isupper()
        assert -90 <= town.lat <= 90 and -180 <= town.lon <= 180 and town.name


# ============================================================================
# A reading
# ============================================================================


def test_a_reading_keeps_the_values_of_the_source() -> None:
    reading = tw.parse_location(GATEWAY_ITEMS[0], tw.SOURCE_METEOFRANCE)
    assert reading == tw.Reading(
        source="meteofrance", time_utc=int(at("2026-11-29T07:15:00")), temp_c=4.0, weather_code=53, is_day=False, wind_kmh=8.2,
        wind_dir_deg=165, gust_kmh=18.4, rain_1h_mm=0.0,
    )  # fmt: skip


def test_the_rain_is_the_hour_in_progress() -> None:
    item = copy.deepcopy(GATEWAY_ITEMS[0])
    item["hourly"]["precipitation"] = [0.4, 1.2]  # 06:00-07:00, then 07:00-08:00 (the hour of 07:15)
    assert tw.parse_location(item, tw.SOURCE_METEOFRANCE).rain_1h_mm == 1.2  # type: ignore[union-attr]
    item["hourly"]["time"] = ["2026-11-29T05:00", "2026-11-29T06:00"]  # not the hour in progress
    assert tw.parse_location(item, tw.SOURCE_METEOFRANCE).rain_1h_mm is None  # type: ignore[union-attr]


def test_a_value_not_given_or_in_other_units_is_null_never_converted() -> None:
    item = copy.deepcopy(OPEN_METEO_ITEMS[0])
    item["current"]["temperature_2m"] = None
    item["current_units"]["wind_speed_10m"] = "m/s"
    del item["current"]["wind_gusts_10m"]
    reading = tw.parse_location(item, tw.SOURCE_OPEN_METEO)
    assert reading is not None and reading.temp_c is None and reading.wind_kmh is None and reading.gust_kmh is None
    assert reading.weather_code == OPEN_METEO_ITEMS[0]["current"]["weather_code"]
    assert tw.parse_location({"current": {"temperature_2m": 3.0}}, tw.SOURCE_OPEN_METEO) is None  # no time: nothing placed
    assert tw.parse_location("nonsense", tw.SOURCE_OPEN_METEO) is None


def test_the_public_open_meteo_api_is_never_an_instance_of_ours() -> None:
    assert tw.self_hosted_forecast_url({}) is None
    assert tw.self_hosted_forecast_url({"VIGIE_OPEN_METEO_FORECAST_URL": "https://api.open-meteo.com/v1/forecast"}) is None
    assert tw.self_hosted_forecast_url({"VIGIE_OPEN_METEO_FORECAST_URL": "https://customer-api.open-meteo.com/v1/forecast"}) is None
    assert tw.self_hosted_forecast_url({"VIGIE_OPEN_METEO_FORECAST_URL": "http://host.containers.internal:8081/v1/forecast"}) == (
        "http://host.containers.internal:8081/v1/forecast"
    )


# ============================================================================
# Reading the towns
# ============================================================================


async def test_france_asks_the_gateway_and_the_world_the_instance_in_batches(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    set_time(sim_clock, RECORDED_AT)
    monkeypatch.setattr(tw, "BATCH_SIZE", 2)
    server = Instances()
    s = service(server)
    assert await s.refresh()
    hosts = sorted((host, count) for host, count, _ in server.asked)
    assert hosts == [("gateway.test", 2), ("open-meteo.test", 1), ("open-meteo.test", 2)]
    gateway_params = next(params for host, _, params in server.asked if host == "gateway.test")
    assert gateway_params["models"] == "meteofrance_seamless" and gateway_params["timezone"] == "GMT"
    assert gateway_params["latitude"] == "48.85,45.75" and gateway_params["longitude"] == "2.35,4.85"  # the nodes of the grid
    assert all("models" not in params for host, _, params in server.asked if host == "open-meteo.test")
    assert {params["forecast_hours"] for _, _, params in server.asked} == {"4"}  # the hour in progress and the three after it
    body, _ = s.answer()
    answer = json.loads(body)
    assert answer["status"] == "ok" and answer["count"] == 5 and answer["read_count"] == 5 and answer["stale"] is False
    rows = rows_by_id(body)
    assert rows["fr-75056"]["source"] == "meteofrance" and rows["fr-75056"]["temp_c"] == 4.0 and rows["fr-75056"]["is_day"] is False
    assert rows["ne-Q1490"]["source"] == "open-meteo" and rows["ne-Q1490"]["temp_c"] == 11.1
    assert rows["fr-75056"]["lat"] == 48.8566  # the town's own position, its weather that of its node
    assert set(answer["sources"]) == {"meteofrance", "open-meteo"}
    assert "Open-Meteo" in answer["attribution"] and "Météo-France" in answer["attribution"] and "Natural Earth" in answer["attribution"]


async def test_two_towns_of_one_node_share_one_reading(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    twin = tw.Town("fr-99999", "Next door", None, "FR", 48.86, 2.36, 10_000)
    s = service(server, towns=(TOWNS[0], twin))
    assert await s.refresh()
    assert server.asked[0][1] == 1  # one node asked
    rows = rows_by_id(s.answer()[0])
    assert rows["fr-99999"]["temp_c"] == rows["fr-75056"]["temp_c"]


async def test_the_counts_say_what_they_count_rows_with_a_reading_and_readings_held(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    twin = tw.Town("fr-99999", "Next door", None, "FR", 48.86, 2.36, 10_000)
    unreachable = tw.Town("ne-Q1", "Nowhere", None, "XX", 10.0, 10.0, 5_000)  # no instance of ours reads it (no Open-Meteo)
    s = service(Instances(), towns=(TOWNS[0], twin, TOWNS[1], unreachable), open_meteo=None)
    assert await s.refresh()
    answer = json.loads(s.answer()[0])
    # Four rows, three of them read, two of those by one reading: ``count`` rows, ``read_count`` rows with a reading, ``read`` readings.
    assert answer["count"] == 4 and answer["read_count"] == 3
    assert s.status()["towns"] == 4 and s.status()["read"] == 2


async def test_the_answer_says_how_old_its_oldest_reading_is_while_stale_follows_the_newest(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)
    pending = json.loads(s.answer()[0])
    assert pending["oldest_time_utc"] is None  # nothing is read
    await s._refresh_task  # type: ignore[misc]
    first = json.loads(s.answer()[0])
    recorded = int(at("2026-11-29T07:15:00"))
    assert first["oldest_time_utc"] == recorded and first["stale"] is False
    # Forty minutes later (the longest time between two reads of the scheduler) the gateway answers with newer conditions, the
    # self-hosted Open-Meteo no longer does: its towns keep a reading 45 minutes older than the gateway's, and ``stale`` (the newest
    # reading) stays false, which is why the answer carries the oldest one. (A second missed read takes their weather away, ADR 0093.)
    sim_clock.advance(2400)
    server.failing = {"open-meteo.test"}

    def newer(item: dict[str, Any]) -> None:
        item["current"]["time"] = "2026-11-29T08:00"

    server.transform = newer
    assert await s.refresh()
    answer = json.loads(s.answer()[0])
    rows = rows_by_id(s.answer()[0])
    assert answer["stale"] is False and answer["oldest_time_utc"] == recorded
    assert rows["fr-75056"]["time_utc"] == int(at("2026-11-29T08:00:00")) and rows["ne-Q1490"]["time_utc"] == recorded
    assert answer["oldest_time_utc"] == min(row["time_utc"] for row in rows.values())
    assert json.loads(s.answer()[0])["oldest_time_utc"] == answer["oldest_time_utc"]
    # A time, not an age: the clock moving does not change it, nor the entity tag while ``stale`` does not change.
    body, etag = s.answer()
    sim_clock.advance(300)
    assert s.answer() == (body, etag)
    assert set(answer) == set(TownsWeatherResponse.model_fields)  # the schema of the documentation says everything the answer says


async def test_a_batch_that_fails_keeps_its_towns_previous_reading(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)
    assert await s.refresh()
    first = rows_by_id(s.answer()[0])
    sim_clock.advance(2400)  # the next read, 40 minutes later at most with the scheduler (two missed reads: ADR 0093, tests below)
    server.failing = {"open-meteo.test"}

    def warmer(item: dict[str, Any]) -> None:
        item["current"]["temperature_2m"] += 1
        item["current"]["time"] = "2026-11-29T08:00"

    server.transform = warmer
    assert await s.refresh()
    rows = rows_by_id(s.answer()[0])
    assert rows["fr-75056"]["temp_c"] == first["fr-75056"]["temp_c"] + 1 and rows["fr-75056"]["time_utc"] == int(at("2026-11-29T08:00:00"))
    assert rows["ne-Q1490"] == first["ne-Q1490"]  # its own, earlier time said
    assert s.last_error is not None and "open-meteo" in s.last_error


async def test_when_every_batch_fails_the_answer_held_is_kept(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)
    assert await s.refresh()
    held = s.answer()[0]
    server.failing = {"gateway.test", "open-meteo.test"}
    sim_clock.advance(3600)
    assert await s.refresh() is False
    assert rows_by_id(s.answer()[0]) == rows_by_id(held)
    sim_clock.advance(2 * 3600)  # the newest reading is now over two hours old
    assert json.loads(s.answer()[0])["stale"] is True


async def test_without_the_gateway_france_is_read_from_the_instance_and_without_either_nothing(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server, gateway=None)
    assert await s.refresh()
    assert {host for host, _, _ in server.asked} == {"open-meteo.test"}
    nothing = service(Instances(), gateway=None, open_meteo=None)
    answer = json.loads(nothing.answer()[0])
    assert answer["status"] == "not_configured" and answer["read_count"] == 0 and answer["count"] == 5
    end_of_grid = 7 + len(tw.WEATHER_FIELDS) + len(tw.GRID_FIELDS)
    assert all(row[7:end_of_grid] == [None] * (end_of_grid - 7) for row in answer["towns"])  # nothing reads them: no node
    assert all(row[end_of_grid:] == [tw.KIND_TOWN, None] for row in answer["towns"])  # what a row is does not need a reading
    assert nothing.collector is None and await nothing.refresh() is False


async def test_only_the_gateway_leaves_the_world_unread(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server, open_meteo=None)
    assert await s.refresh()
    rows = rows_by_id(s.answer()[0])
    assert rows["fr-75056"]["temp_c"] == 4.0 and rows["ne-Q1490"]["temp_c"] is None and rows["ne-Q1490"]["source"] is None


# ============================================================================
# The rain of the three hours
# ============================================================================

# The places of the two recorded files, in the order they were asked (the node of the grid of each is its own position).
FOUR_HOURS_TOWNS = (
    tw.Town("fr-84080", "Monteux", None, "FR", 44.05, 5.0, 100),
    tw.Town("fr-2A247", "Porto-Vecchio", None, "FR", 41.6, 9.3, 99),
    tw.Town("fr-71076", "Chalon-sur-Saône", None, "FR", 46.8, 4.85, 98),
    tw.Town("fr-07102", "Guilherand-Granges", None, "FR", 44.95, 4.85, 97),
    tw.Town("fr-71153", "Le Creusot", None, "FR", 46.8, 4.45, 96),
    tw.Town("fr-84031", "Carpentras", None, "FR", 44.05, 5.05, 95),
    tw.Town("ne-Q1492", "Barcelona", None, "ES", 41.4, 2.2, 94),
    tw.Town("ne-Q8692", "Bilbao", None, "ES", 43.25, -2.95, 93),
    tw.Town("fr-33063", "Bordeaux", None, "FR", 44.85, -0.6, 92),
    tw.Town("fr-38185", "Grenoble", None, "FR", 45.2, 5.75, 91),
    tw.Town("ne-Q527441", "Fianarantsoa", None, "MG", -21.45, 47.1, 90),
    tw.Town("ne-Q3915", "Antananarivo", None, "MG", -18.9, 47.5, 89),
    tw.Town("ne-Q40236", "Manaus", None, "BR", -3.1, -60.0, 88),
    tw.Town("ne-Q29445", "Juneau", None, "US", 58.3, -134.4, 87),
    tw.Town("ne-Q3838", "Kinshasa", None, "CD", -4.35, 15.3, 86),
    tw.Town("ne-Q192271", "Guiyang", None, "CN", 26.6, 106.7, 85),
    tw.Town("ne-Q1490", "Tokyo", None, "JP", 35.7, 139.75, 84),
    tw.Town("ne-Q1348", "Kolkata", None, "IN", 22.5, 88.3, 83),
    tw.Town("ne-Q956", "Beijing", None, "CN", 39.95, 116.4, 82),
    tw.Town("ne-Q2868", "Lima", None, "PE", -12.05, -77.05, 81),
)


def site_rain_of_next_three_hours(item: dict[str, Any], reading: tw.Reading, extra_hour: bool) -> tuple[float, int]:
    """What the maps show as the rain of a pill at "now": ``sumOf(next3)`` of ``readAt`` (``vigie_web/src/lib/townWeather.ts``) and of
    ``townReadAt`` (``vigie-card.js``), worked out from the hours ``GET /v1/points`` gives for the same answer of the instance.

    ``at`` is the start of the hour of "now"; ``next3`` are the three hours of the series from the one that holds ``at`` (each hour is the
    one that STARTS at its time, ADR 0080); a map adds their ``precipitation_mm`` and counts an hour without one as 0. Returns the sum and
    the number of hours it was made of.
    """
    points = OpenMeteoCollector.parse_hourly(item, extra_hour=extra_hour)["hourly_all"]
    at = reading.time_utc - reading.time_utc % 3600
    index = next((i for i, point in enumerate(points) if point.time_utc <= at < point.time_utc + 3600), None)
    next3 = [] if index is None else points[index : index + 3]
    return sum(p.precipitation_mm if p.precipitation_mm is not None else 0 for p in next3), len(next3)


async def test_the_rain_of_three_hours_is_the_sum_the_maps_make_of_the_next_three_hours(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-12-18T11:35:00")
    server = Instances(gateway=GATEWAY_FOUR_HOURS, open_meteo=OPEN_METEO_FOUR_HOURS)
    s = service(server, towns=FOUR_HOURS_TOWNS)
    assert await s.refresh()
    assert len(server.asked) == 2  # one request per instance: ten places each
    rows = rows_by_id(s.answer()[0])
    assert len(rows) == 20
    different_from_the_hour = 0
    for town, item in zip(FOUR_HOURS_TOWNS, [*GATEWAY_FOUR_HOURS, *OPEN_METEO_FOUR_HOURS], strict=True):
        row = rows[town.id]
        reading = tw.parse_location(item, row["source"])
        assert reading is not None and row["time_utc"] == reading.time_utc
        site_sum, hours = site_rain_of_next_three_hours(item, reading, extra_hour=row["source"] == tw.SOURCE_METEOFRANCE)
        assert hours == 3, town.name
        assert row["rain_3h_mm"] == round(site_sum, 2), town.name
        assert row["rain_3h_mm"] >= row["rain_1h_mm"], town.name  # the hour in progress is the first of the three
        different_from_the_hour += row["rain_3h_mm"] != row["rain_1h_mm"]
    # The recorded places are not all dry, and the three hours are not the hour in progress (else the test would prove nothing).
    assert sum(1 for row in rows.values() if row["rain_3h_mm"] > 0) >= 12
    assert different_from_the_hour >= 10
    assert rows["fr-84080"]["rain_1h_mm"] == 6.8 and rows["fr-84080"]["rain_3h_mm"] == 8.8  # Monteux: 6.8 + 1.1 + 0.9
    assert rows["ne-Q1490"]["rain_3h_mm"] == 0.0  # a dry place is 0, a place without the hours is null (next test)


def test_a_sum_of_three_hours_is_the_amounts_as_points_reads_them() -> None:
    labels = {3600 * 12: 0.004, 3600 * 13: 0.004, 3600 * 14: 0.004}
    assert tw.rain_of_hours(labels, 3600 * 11) == 0.0  # each hour is two decimals before they are added, as in GET /v1/points
    assert tw.rain_of_hours({3600 * 12: 0.1, 3600 * 13: 0.2, 3600 * 14: 0.3}, 3600 * 11) == 0.6  # no noise of floats
    assert tw.rain_of_hours({3600 * 12: 1.0}, 3600 * 11, hours=1) == 1.0
    assert tw.rain_of_hours({3600 * 12: -0.0, 3600 * 13: 0.0, 3600 * 14: 0.0}, 3600 * 11) == 0.0  # a negative zero is a zero


def test_a_sum_is_null_when_an_amount_is_negative_or_not_a_finite_number_never_a_zero_in_its_place() -> None:
    hour = 3600 * 11
    good = {hour + 3600: 0.5, hour + 7200: 1.0, hour + 10800: 0.25}
    assert tw.rain_of_hours(good, hour) == 1.75
    for index in (1, 2, 3):
        for bad in (-0.01, -5.0, float("nan"), float("inf"), float("-inf"), None):
            assert tw.rain_of_hours({**good, hour + index * 3600: bad}, hour) is None, (index, bad)  # type: ignore[dict-item]
    # The hours are the three CONSECUTIVE ones that start at the hour: a gap is a missing amount, not the next one along.
    assert tw.rain_of_hours({hour + 3600: 0.5, hour + 7200: 1.0, hour + 14400: 0.25}, hour) is None
    assert tw.rain_of_hours({hour + 7200: 1.0, hour + 10800: 0.25, hour + 14400: 0.5}, hour) is None  # the first hour is missing
    # In an answer: a negative amount is null (the source's word is not hidden by a 0), and the other columns are untouched.
    item = copy.deepcopy(GATEWAY_FOUR_HOURS[0])
    item["hourly"]["precipitation"][2] = -0.3  # the second hour of the three
    negative = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
    assert negative is not None and negative.rain_1h_mm == 6.8 and negative.rain_3h_mm is None
    item = copy.deepcopy(GATEWAY_FOUR_HOURS[0])
    item["hourly"]["precipitation"][3] = float("nan")  # what ``json.loads`` makes of a bare ``NaN``
    not_a_number = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
    assert not_a_number is not None and not_a_number.rain_1h_mm == 6.8 and not_a_number.rain_3h_mm is None
    item = copy.deepcopy(GATEWAY_FOUR_HOURS[0])
    item["current"]["temperature_2m"] = float("inf")
    item["hourly"]["precipitation"][0] = float("nan")  # the amount that ends at 11:00, the hour before the three: not used
    odd = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
    assert odd is not None and odd.temp_c is None and odd.rain_1h_mm == 6.8 and odd.rain_3h_mm == 8.8


def test_a_sum_over_hours_the_source_did_not_give_is_null_never_a_part_of_it() -> None:
    item = copy.deepcopy(GATEWAY_FOUR_HOURS[0])  # Monteux: 1.4, 6.8, 1.1, 0.9 at 11:00 ... 14:00, read at 11:15
    full = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
    assert full is not None and (full.rain_1h_mm, full.rain_3h_mm) == (6.8, 8.8)
    item["hourly"]["precipitation"][3] = None  # the third hour has no amount
    gap = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
    assert gap is not None and gap.rain_1h_mm == 6.8 and gap.rain_3h_mm is None  # not 7.9, not 8.8 with a 0
    item = copy.deepcopy(GATEWAY_FOUR_HOURS[0])
    for key in ("time", "precipitation"):
        item["hourly"][key] = item["hourly"][key][:3]  # an answer asked for three hours: the last of the three is missing
    short = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
    assert short is not None and short.rain_1h_mm == 6.8 and short.rain_3h_mm is None
    item = copy.deepcopy(GATEWAY_FOUR_HOURS[0])
    item["hourly_units"]["precipitation"] = "inch"  # another unit: nothing is converted
    other_unit = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
    assert other_unit is not None and other_unit.rain_1h_mm is None and other_unit.rain_3h_mm is None
    assert tw.parse_location({**item, "hourly": None}, tw.SOURCE_METEOFRANCE) is not None


def test_four_hours_are_the_least_that_hold_the_three_amounts_of_a_pill() -> None:
    """At any minute of an hour the amounts of its three hours are the 2nd to the 4th step of an answer that starts at the hour in progress."""
    for hour_minutes in ("11:00", "11:14", "11:15", "11:44", "11:59"):
        item = copy.deepcopy(GATEWAY_FOUR_HOURS[0])
        item["current"]["time"] = f"2026-12-18T{hour_minutes}"
        reading = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
        assert reading is not None and reading.rain_3h_mm == 8.8, hour_minutes
        item["hourly"]["time"] = item["hourly"]["time"][:3]  # three hours asked: the amount that ends at 14:00 is missing
        item["hourly"]["precipitation"] = item["hourly"]["precipitation"][:3]
        reading = tw.parse_location(item, tw.SOURCE_METEOFRANCE)
        assert reading is not None and reading.rain_3h_mm is None, hour_minutes
    assert tw.FORECAST_HOURS == tw.RAIN_WINDOW_HOURS + 1 == 4


async def test_a_reading_written_before_the_rain_of_three_hours_is_read_back_without_it(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, RECORDED_AT)
    store = tmp_path / "towns-weather.json"
    first = service(Instances(), store=store)
    assert await first.refresh()
    written = json.loads(store.read_text(encoding="utf-8"))
    for _source, _lat, _lon, fields in written["readings"]:
        del fields["rain_3h_mm"]  # the file of an earlier version
    store.write_text(json.dumps(written), encoding="utf-8")
    second = service(Instances(), store=store)
    assert await second.restore() == 5
    rows = rows_by_id(second.answer()[0])
    assert rows["fr-75056"]["rain_1h_mm"] == 0.0 and rows["fr-75056"]["rain_3h_mm"] is None  # not worked out, until the next read


# ============================================================================
# The node of the grid each town is read at
# ============================================================================


def asked_nodes(server: Instances) -> dict[str, set[tuple[float, float]]]:
    """The ``(latitude, longitude)`` pairs really sent to each instance, by host, as the instance reads them."""
    nodes: dict[str, set[tuple[float, float]]] = {}
    for host, _count, params in server.asked:
        pairs = zip(params["latitude"].split(","), params["longitude"].split(","), strict=True)
        nodes.setdefault(host, set()).update((float(lat), float(lon)) for lat, lon in pairs)
    return nodes


async def test_the_node_of_a_town_is_the_one_really_asked_of_the_instance(sim_clock: SimClock) -> None:
    set_time(sim_clock, "2026-12-18T11:35:00")
    server = Instances(gateway=GATEWAY_FOUR_HOURS, open_meteo=OPEN_METEO_FOUR_HOURS)
    half_step = tw.Town("ne-half", "On a half step", None, "ZZ", 0.025, 0.025, 50)  # 0.5 steps: Python rounds it to the even node, 0
    s = service(server, towns=(*FOUR_HOURS_TOWNS, half_step))
    assert await s.refresh()
    answer = json.loads(s.answer()[0])
    grid = len(tw.TOWN_FIELDS) + len(tw.WEATHER_FIELDS)
    assert answer["fields"][grid : grid + 2] == ["grid_lat", "grid_lon"] and answer["units"]["grid_lat"] == answer["units"]["grid_lon"] == "degree"
    asked = asked_nodes(server)
    host_of = {tw.SOURCE_METEOFRANCE: "gateway.test", tw.SOURCE_OPEN_METEO: "open-meteo.test"}
    named: dict[str, set[tuple[float, float]]] = {}
    for row in answer["towns"]:
        town = dict(zip(answer["fields"], row, strict=True))
        node = (town["grid_lat"], town["grid_lon"])
        assert node == tw.snap_to_grid(town["lat"], town["lon"], answer["grid_deg"]), town["name"]  # the grid of the answer
        assert node in asked[host_of[town["source"]]], town["name"]  # and a pair that was sent to the instance that gave this reading
        named.setdefault(host_of[town["source"]], set()).add(node)
    assert named == asked  # nothing asked that no row names, nothing named that was not asked
    rows = rows_by_id(s.answer()[0])
    assert (rows["ne-half"]["grid_lat"], rows["ne-half"]["grid_lon"]) == (0.0, 0.0)  # what the API asked; a client that rounds up asks 0.05


async def test_two_towns_of_one_node_have_the_same_node_and_a_town_no_instance_reads_has_none(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    twin = tw.Town("fr-99999", "Next door", None, "FR", 48.86, 2.36, 10_000)
    server = Instances()
    s = service(server, towns=(TOWNS[0], twin, TOWNS[2]), open_meteo=None)  # Tokyo has no instance of ours
    assert await s.refresh()
    rows = rows_by_id(s.answer()[0])
    assert rows["fr-75056"]["grid_lat"] == rows["fr-99999"]["grid_lat"] == 48.85
    assert rows["fr-75056"]["grid_lon"] == rows["fr-99999"]["grid_lon"] == 2.35
    assert asked_nodes(server) == {"gateway.test": {(48.85, 2.35)}}  # one node asked for the two towns
    tokyo = rows["ne-Q1490"]
    assert tokyo["source"] is None and tokyo["temp_c"] is None and tokyo["grid_lat"] is None and tokyo["grid_lon"] is None


# ============================================================================
# The beaches and the ski areas (ADR 0095)
# ============================================================================

BEACH = tw.Town("beach-paris-plages-test", "Paris Plages", None, "FR", 48.8590, 2.3410, None, tw.KIND_BEACH, "beach-paris-plages-test")
SKI_AREA = tw.Town("ski-tignes-test", "Tignes", None, "FR", 45.4690, 6.9070, None, tw.KIND_SKI_AREA, "ski-tignes-test")


async def test_a_beach_and_a_ski_area_are_rows_that_say_what_they_are_at_the_end_of_the_row(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server, towns=(TOWNS[0], TOWNS[2], BEACH, SKI_AREA))
    assert await s.refresh()
    answer = json.loads(s.answer()[0])
    assert answer["fields"][-2:] == ["kind", "place_id"] and answer["fields"][: len(tw.FIELDS) - 2] == list(tw.FIELDS[:-2])
    assert "kind" not in answer["units"] and "place_id" not in answer["units"]
    rows = rows_by_id(json.dumps(answer).encode())
    assert (rows["fr-75056"]["kind"], rows["fr-75056"]["place_id"]) == ("town", None)
    assert (rows["ne-Q1490"]["kind"], rows["ne-Q1490"]["place_id"]) == ("town", None)
    assert (rows[BEACH.id]["kind"], rows[BEACH.id]["place_id"]) == ("beach", "beach-paris-plages-test")
    assert (rows[SKI_AREA.id]["kind"], rows[SKI_AREA.id]["place_id"]) == ("ski_area", "ski-tignes-test")
    # read like a town: at the node of its own position, from the instance of its own position, the node shared with a town of it
    assert rows[BEACH.id]["source"] == "meteofrance" and rows[BEACH.id]["temp_c"] is not None
    assert (rows[BEACH.id]["grid_lat"], rows[BEACH.id]["grid_lon"]) == (rows["fr-75056"]["grid_lat"], rows["fr-75056"]["grid_lon"])
    assert asked_nodes(server)["gateway.test"] == {(48.85, 2.35), (45.45, 6.9)}  # Paris and its beach are one node: one place asked
    assert answer["count"] == 4 and answer["read_count"] == 4


def test_a_list_written_before_the_kinds_is_read_as_towns(tmp_path: Path) -> None:
    import gzip

    path = tmp_path / "towns.json.gz"
    rows = [["fr-75056", "Paris", None, "FR", 48.8566, 2.3522, 2_100_000]]
    path.write_bytes(gzip.compress(json.dumps({"fields": list(tw.TOWN_FIELDS), "towns": rows}).encode()))
    (paris,) = tw.load_towns(path)
    assert paris.kind == tw.KIND_TOWN and paris.place_id is None


@pytest.mark.parametrize(
    "row_id, kind, place_id",
    [
        ("x-1", "town", "beach-x"),
        ("beach-x", "beach", None),
        ("ski-x", "ski_area", None),
        ("harbour-x", "harbour", "harbour-x"),
        ("beach-x", "beach", 0),  # not an identifier
        ("ski-x", "beach", "ski-x"),  # the identifier of a ski area for a beach
        ("ski-x", "ski_area", ""),
        ("beach-x", "beach", "beach-y"),  # not the row's own identifier
        ("beach-", "beach", "beach-"),  # the prefix alone, no beach after it
        ("ski-abc", "town", None),  # a town under the identifier of a ski area
    ],
)
def test_a_row_whose_kind_and_place_id_disagree_is_refused(tmp_path: Path, row_id: str, kind: str, place_id: Any) -> None:
    import gzip

    path = tmp_path / "towns.json.gz"
    rows = [["fr-75056", "Paris", None, "FR", 48.8566, 2.3522, 2_100_000, "town", None], [row_id, "Somewhere", None, "FR", 45.0, 5.0, None, kind, place_id]]
    path.write_bytes(gzip.compress(json.dumps({"fields": list(tw.LIST_FIELDS), "towns": rows}).encode()))
    with pytest.raises(ValueError, match="of kind"):
        tw.load_towns(path)
    rows[1] = ["beach-x", "Somewhere", None, "FR", 45.0, 5.0, None, "beach", "beach-x"]  # the same row, right: read
    path.write_bytes(gzip.compress(json.dumps({"fields": list(tw.LIST_FIELDS), "towns": rows}).encode()))
    assert [t.kind for t in tw.load_towns(path)] == ["town", "beach"]


def test_the_service_says_when_one_read_of_its_grid_takes_more_requests_than_the_ceiling_lets_it(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The list fits the ceiling on the grid of 0.05 degree (``tools/build_towns.py`` checks it), but the grid is the deployment's
    (``VIGIE_GRID_FORECAST_DEG``): on a finer one the same list makes more nodes, which the service says at start and in its health."""
    monkeypatch.delenv("VIGIE_BUDGET_FRACTION", raising=False)
    towns = tw.load_towns()
    over = "the ceiling of towns_weather"
    with caplog.at_level(logging.WARNING):
        shipped = tw.TownsWeatherService(towns, 0.05, "http://gateway.test", "http://open-meteo.test")
    assert (shipped.requests_a_read, shipped.requests_allowed) == (50, 51)  # 26 + 24, of 170 an hour held to 90 % over three reads
    assert not [record for record in caplog.records if over in record.getMessage()]
    status = shipped.status()
    assert (status["requests_a_read"], status["requests_allowed"]) == (50, 51)
    with caplog.at_level(logging.WARNING):
        finer = tw.TownsWeatherService(towns, 0.025, "http://gateway.test", "http://open-meteo.test")
    assert finer.requests_a_read == 58 and finer.requests_allowed == 51
    warned = [record.getMessage() for record in caplog.records if over in record.getMessage()]
    assert len(warned) == 1 and "58 requests" in warned[0] and "the 51 " in warned[0]
    monkeypatch.setenv("VIGIE_BUDGET_FRACTION", "0.5")
    assert tw.TownsWeatherService(towns, 0.05, "http://gateway.test", "http://open-meteo.test").requests_allowed == 28  # 85 // 3
    assert tw.requests_a_read({"a": [(0.0, 0.0)] * 100, "b": [(0.0, 0.0)] * 101, "c": []}) == 3


@pytest.mark.parametrize(
    "fields, row",
    [
        (tw.LIST_FIELDS, ["fr-75056", "Paris", None, "FR", 48.8566, 2.3522, 2_100_000]),  # seven values under the nine columns
        (tw.TOWN_FIELDS, ["beach-x", "Somewhere", None, "FR", 45.0, 5.0, None, "beach", "beach-x"]),  # nine under the seven
    ],
)
def test_a_row_of_another_width_than_the_fields_of_the_list_is_refused(tmp_path: Path, fields: tuple[str, ...], row: list[Any]) -> None:
    # A row is read by its position: one of another width would read a column under the wrong name, or be taken for a town.
    import gzip

    path = tmp_path / "towns.json.gz"
    path.write_bytes(gzip.compress(json.dumps({"fields": list(fields), "towns": [row]}).encode()))
    with pytest.raises(ValueError, match="values for its"):
        tw.load_towns(path)


def test_the_bundled_list_has_a_node_per_town_in_the_range_of_the_grid() -> None:
    s = tw.TownsWeatherService(tw.load_towns(), 0.05, GATEWAY, OPEN_METEO)
    towns = tw.load_towns()
    assert len(s.node_of) == len(towns)
    for town in towns:
        lat, lon = s.node_of[town.id]
        assert -90 <= lat <= 90 and -180 <= lon <= 180
        assert abs(lat - town.lat) <= 0.025 + 1e-9 and abs(lon - town.lon) <= 0.025 + 1e-9, town.id  # the nearest node, at most half a step
        assert f"{lat:.4f}".rstrip("0").rstrip(".") == tw.coord_str(lat)  # the text asked of the instance reads back as this very number


# ============================================================================
# The cells asked of /v1/points that the summary does not hold
# ============================================================================

POINTS_CELLS = "vigie_api_points_cells_total"


def points_cells(reason: str) -> float:
    from app import metrics

    return metrics.REGISTRY.get_sample_value(POINTS_CELLS, {"reason": reason}) or 0.0


def test_the_cells_of_a_request_are_counted_once_each_and_told_apart_by_the_summary() -> None:
    s = service(Instances(), open_meteo=None)  # Paris and Lyon are read, Tokyo, New York and Sao Paulo are not
    paris = (48.8566, 2.3522)
    same_cell = (48.86, 2.36)  # the node of Paris, 48.85 2.35
    north = (48.9, 2.35)
    assert s.cells_in_summary([paris, same_cell, north, (0.0, 0.0)]) == (1, 2)  # three cells of four places
    assert s.cells_in_summary([(35.687, 139.7495)]) == (0, 1)  # a node no instance of ours reads is not in the summary
    assert s.cells_in_summary([]) == (0, 0)
    assert s.summary_nodes == {s.node_of["fr-75056"], s.node_of["fr-69123"]}
    everything = service(Instances())
    assert everything.cells_in_summary([(35.687, 139.7495), (40.7519, -73.982)]) == (2, 0)
    assert service(Instances(), gateway=None, open_meteo=None).cells_in_summary([paris]) == (0, 1)  # nothing configured: none is held


def test_the_cells_asked_of_points_are_counted_by_reason_and_nothing_else(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import metrics

    monkeypatch.setattr(world.aggregator, "towns_weather", service(Instances()))
    before = {reason: points_cells(reason) for reason in metrics.POINTS_CELLS_REASONS}
    query = [("at", f"{lat},{lon}") for lat, lon in ((48.8566, 2.3522), (48.86, 2.36), (48.9, 2.35), (48.85, 2.4))]
    assert world.client.get("/v1/points", params=query).status_code == 200
    assert points_cells("in_summary") - before["in_summary"] == 1  # Paris, and the other position in its cell, once
    assert points_cells("not_in_summary") - before["not_in_summary"] == 2  # the cell to the north and the one to the east
    assert world.client.get("/v1/point", params={"lat": 0.0, "lon": 0.0}).status_code == 200  # one place: not counted here
    assert world.client.get("/v1/points", params=[("at", "48.85,2.35"), ("at", "not-a-place")]).status_code == 422  # refused: none
    assert points_cells("in_summary") - before["in_summary"] == 1 and points_cells("not_in_summary") - before["not_in_summary"] == 2
    # Two labels in all, bounded: no place, no visitor, no cell reaches the series.
    samples = [sample for family in metrics.REGISTRY.collect() if family.name == POINTS_CELLS.removesuffix("_total") for sample in family.samples]
    assert {sample.name for sample in samples} <= {POINTS_CELLS, POINTS_CELLS.removesuffix("_total") + "_created"}
    assert {tuple(sample.labels) for sample in samples} == {("reason",)}
    assert {sample.labels["reason"] for sample in samples} == set(metrics.POINTS_CELLS_REASONS)
    assert "48.85" not in metrics.generate_latest(metrics.REGISTRY).decode()  # nowhere in what /internal/metrics says


# ============================================================================
# The answer
# ============================================================================


async def test_the_first_answer_is_pending_and_starts_a_read_in_the_background(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)
    body, _ = s.answer()
    assert json.loads(body)["status"] == "pending"
    # Before the first read no column of the weather is known, the rain included: this is what `rain_1h_mm` null on every town was
    # on 2026-12-18 at 09:01 UTC (nobody had asked for the answer for a day, so nothing had been read), not a gap in the reading.
    assert all(row[7 : 7 + len(tw.WEATHER_FIELDS)] == [None] * len(tw.WEATHER_FIELDS) for row in json.loads(body)["towns"])
    # The node a town is read at is not a reading: it is there already, the very one the first read will ask.
    grid = tw.FIELDS.index("grid_lat")
    assert all(row[grid : grid + 2] == list(s.node_of[row[0]]) for row in json.loads(body)["towns"])
    assert s._refresh_task is not None
    await s._refresh_task
    assert json.loads(s.answer()[0])["status"] == "ok"
    asked = len(server.asked)
    s.answer()
    assert s._refresh_task.done() and len(server.asked) == asked  # fresh: not read again


async def test_the_route_serves_ready_bytes_with_an_entity_tag_and_a_304(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    set_time(sim_clock, RECORDED_AT)
    s = service(Instances())
    assert await s.refresh()
    monkeypatch.setattr(aggregator, "towns_weather", s)
    client = TestClient(app)
    response = client.get("/v1/towns/weather")
    assert response.status_code == 200 and response.headers["content-type"] == "application/json"
    assert response.headers["cache-control"] == tw.CACHE_CONTROL
    etag = response.headers["etag"]
    assert etag.startswith('"') and response.json()["count"] == 5
    again = client.get("/v1/towns/weather", headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.content == b"" and again.headers["etag"] == etag
    assert client.get("/v1/towns/weather", headers={"If-None-Match": '"other"'}).status_code == 200


async def test_the_readings_are_read_back_after_a_restart(sim_clock: SimClock, tmp_path: Path) -> None:
    set_time(sim_clock, RECORDED_AT)
    store = tmp_path / "towns-weather.json"
    first = service(Instances(), store=store)
    assert await first.refresh()
    sim_clock.advance(120)
    server = Instances()
    second = service(server, store=store)
    assert await second.restore() == 5
    assert rows_by_id(second.answer()[0]) == rows_by_id(first.answer()[0])
    assert server.asked == []  # fresh: nothing asked
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    assert await service(Instances(), store=broken).restore() == 0


async def test_the_scheduler_reads_the_towns_only_for_an_answer_asked_within_a_day(sim_clock: SimClock) -> None:
    from types import SimpleNamespace

    from app.services.scheduler import BackgroundAlertScheduler

    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)
    scheduler = BackgroundAlertScheduler(SimpleNamespace(towns_weather=s), ws_hub=SimpleNamespace())  # type: ignore[arg-type]
    assert await scheduler.run_towns_cycle() is False and server.asked == []  # nobody asked
    s.last_asked_utc = at(RECORDED_AT) - 3600
    assert await scheduler.run_towns_cycle() is True and server.asked
    assert scheduler.get_status()["last_towns_run_utc"] is not None


async def test_who_asked_is_kept_across_a_restart_and_the_scheduler_reads_at_its_minutes_without_a_visitor(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    """Seen on the public server on 2026-12-19: restarted at 06:05 UTC, it had read nothing at 06:07 and still nothing at 06:19, because
    who asked for the list was only kept in memory and the scheduler reads only a list asked for within a day: the first read waited for
    a visitor. Who asked is now written with the readings and read back (ADR 0093): the first read is the scheduler's, at 06:07."""
    import asyncio
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app import clock
    from app.services.scheduler import BackgroundAlertScheduler

    set_time(sim_clock, "2026-11-29T05:30:00")
    store = tmp_path / "towns-weather.json"
    before = service(Instances(), store=store)
    before.answer()  # a visitor asks: the answer is pending and a read starts, which writes the readings and who asked
    await before._refresh_task  # type: ignore[misc]
    assert json.loads(store.read_text(encoding="utf-8"))["last_asked_utc"] == at("2026-11-29T05:30:00")

    set_time(sim_clock, "2026-11-29T06:05:00")  # the restart
    server = Instances()
    after = service(server, store=store)
    assert await after.restore() == 5
    assert after.last_asked_utc == at("2026-11-29T05:30:00") and after.wanted(clock.wall())

    def no_visitor() -> tuple[bytes, str]:
        raise AssertionError("no visitor asks after the restart")

    after.answer = no_visitor  # type: ignore[method-assign]
    scheduler = BackgroundAlertScheduler(SimpleNamespace(towns_weather=after), ws_hub=SimpleNamespace())  # type: ignore[arg-type]
    cycles: list[tuple[str, bool]] = []
    run_cycle = scheduler.run_towns_cycle

    async def first_cycle() -> bool:
        started = datetime.fromtimestamp(clock.wall(), timezone.utc).strftime("%H:%M:%S")
        read = await run_cycle()
        cycles.append((started, read))
        scheduler.running = False
        return read

    scheduler.run_towns_cycle = first_cycle  # type: ignore[method-assign]
    scheduler.running = True
    await asyncio.wait_for(scheduler._towns_loop(), timeout=10)  # on the simulated clock
    assert cycles == [("06:07:00", True)] and {host for host, _, _ in server.asked} == {"gateway.test", "open-meteo.test"}


async def test_after_a_restart_a_list_nobody_asked_for_within_a_day_is_not_read(sim_clock: SimClock, tmp_path: Path) -> None:
    """Who asked is read back only when it was within ``WANTED_S`` (a day): past it, the scheduler reads nothing, as before a restart."""
    from types import SimpleNamespace

    from app import clock
    from app.services.scheduler import BackgroundAlertScheduler

    set_time(sim_clock, RECORDED_AT)
    store = tmp_path / "towns-weather.json"
    before = service(Instances(), store=store)
    before.answer()
    await before._refresh_task  # type: ignore[misc]
    for since, wanted in ((tw.WANTED_S - 60, True), (tw.WANTED_S, False), (3 * tw.WANTED_S, False)):
        set_time(sim_clock, RECORDED_AT)
        sim_clock.advance(since)
        server = Instances()
        after = service(server, store=store)
        await after.restore()
        scheduler = BackgroundAlertScheduler(SimpleNamespace(towns_weather=after), ws_hub=SimpleNamespace())  # type: ignore[arg-type]
        assert after.wanted(clock.wall()) is wanted, since
        assert await scheduler.run_towns_cycle() is wanted and bool(server.asked) is wanted, since
        # A read after the restart writes who asked again, unchanged: a restart does not make the list wanted for longer.
        assert json.loads(store.read_text(encoding="utf-8"))["last_asked_utc"] == at(RECORDED_AT)


async def test_a_file_without_who_asked_or_with_a_value_that_is_not_a_time_is_read_back(sim_clock: SimClock, tmp_path: Path) -> None:
    """A file written before who asked was kept (no such field), or with a value that is not a time, reads back its readings and leaves
    who asked unknown (the first read then waits for a visitor, as before). A time to come (a clock set back) is taken as now, so it never
    makes the list wanted for more than a day."""
    set_time(sim_clock, RECORDED_AT)
    now = at(RECORDED_AT)
    store = tmp_path / "towns-weather.json"
    first = service(Instances(), store=store)
    first.last_asked_utc = now - 600
    assert await first.refresh()
    written = json.loads(store.read_text(encoding="utf-8"))
    missing = object()
    for value, restored in (
        (missing, None),  # an earlier version
        (None, None),
        ("2026-11-29T07:10:00", None),
        (True, None),
        (float("nan"), None),
        (now - 600, now - 600),
        (now + 3 * 86400, now),
    ):
        payload = dict(written)
        payload.pop("last_asked_utc", None)
        if value is not missing:
            payload["last_asked_utc"] = value
        store.write_text(json.dumps(payload), encoding="utf-8")
        second = service(Instances(), store=store)
        assert await second.restore() == 5, value
        assert second.last_asked_utc == restored, value
        assert rows_by_id(second.answer()[0])["fr-75056"]["temp_c"] == 4.0, value


def conditions_of_the_quarter(item: dict[str, Any]) -> None:
    """An instance that answers the conditions of the quarter hour in progress, as Open-Meteo's ``current`` does (``interval: 900``)."""
    from datetime import datetime, timezone

    from app import clock

    quarter = int(clock.wall()) // 900 * 900
    item["current"]["time"] = datetime.fromtimestamp(quarter, timezone.utc).strftime("%Y-%m-%dT%H:%M")


WORLD = ("ne-Q1490", "ne-Q60", "ne-Q174")  # the towns of the self-hosted Open-Meteo in ``TOWNS``


async def test_a_town_whose_batch_misses_two_reads_in_a_row_is_served_without_weather(sim_clock: SimClock, tmp_path: Path) -> None:
    """A batch that fails keeps its towns' reading through one missed read, not two (ADR 0093): a reading more than ``STALE_S`` older
    than the read that made the answer is served as a town no reading reached, its weather ``null``. It was served at any age before,
    while ``stale`` followed the newest reading. The age is taken at the read, not with the clock: between two reads the answer and its
    tag do not change, and a restart serves the same."""
    set_time(sim_clock, "2026-11-29T07:07:00")
    store = tmp_path / "towns-weather.json"
    server = Instances()
    server.transform = conditions_of_the_quarter
    s = service(server, store=store)
    s.scheduled = True  # the scheduler reads at 7 and 47 past: a request does not add a read
    assert await s.refresh()  # every town read, at 07:00
    server.failing = {"open-meteo.test"}  # the instance of the world stops answering

    set_time(sim_clock, "2026-11-29T07:47:00")  # one missed read: 47 minutes old, still served
    assert await s.refresh()
    rows = rows_by_id(s.answer()[0])
    assert all(rows[town]["time_utc"] == at("2026-11-29T07:00:00") and rows[town]["temp_c"] is not None for town in WORLD)

    set_time(sim_clock, "2026-11-29T08:07:00")  # two missed reads: 67 minutes old, served without weather
    assert await s.refresh()
    body, etag = s.answer()
    answer, rows = json.loads(body), rows_by_id(body)
    for town in WORLD:
        assert [rows[town][name] for name in tw.WEATHER_FIELDS] == [None] * len(tw.WEATHER_FIELDS), town
        assert (rows[town]["grid_lat"], rows[town]["grid_lon"]) == s.node_of[town]  # the node is a fact of the town, still there
    assert rows["fr-75056"]["time_utc"] == at("2026-11-29T08:00:00") and rows["fr-75056"]["temp_c"] == 4.0
    assert answer["status"] == "ok" and answer["stale"] is False and answer["count"] == 5 and answer["read_count"] == 2
    assert answer["oldest_time_utc"] == at("2026-11-29T08:00:00")  # the oldest of the rows served
    assert set(answer["sources"]) == {"meteofrance"}  # no credit for a source of which nothing is served
    assert s.status()["read"] == 5  # the readings held: the world's are kept, in case its instance answers an older time

    restarted = service(Instances(), store=store)
    assert await restarted.restore() == 5
    assert rows_by_id(restarted.answer()[0]) == rows  # a restart serves the same
    sim_clock.advance(30 * 60)
    assert s.answer() == (body, etag)  # 97 minutes old now, and the answer is the same: the age is taken at the read

    server.failing = set()  # the instance answers again
    set_time(sim_clock, "2026-11-29T08:47:00")
    assert await s.refresh()
    rows = rows_by_id(s.answer()[0])
    assert all(rows[town]["time_utc"] == at("2026-11-29T08:45:00") for town in WORLD)


async def test_a_town_is_served_through_one_missed_read_and_never_two_hours_old_while_the_answer_is_not_stale(sim_clock: SimClock) -> None:
    """Six hours of reads at 7 and 47 past, the instance of the world failing on some of them: after each read its towns are served when
    they missed fewer than two reads in a row; and at every minute, a row of an answer that is not ``stale`` is less than two hours old
    (``stale`` bounds the newest reading to an hour, the bound of a row is an hour before the read that made the answer)."""
    from app import clock

    set_time(sim_clock, "2026-11-29T07:00:00")
    server = Instances()
    server.transform = conditions_of_the_quarter
    s = service(server)
    s.scheduled = True
    failing = iter((False, True, False, True, True, False, True, True, True, False, False, True))  # the twelve reads of the six hours
    missed = 0
    for step in range(6 * 60):
        moment = int(clock.wall())
        if moment // 60 % 60 in tw.READ_MINUTES:
            fails = next(failing)
            server.failing = {"open-meteo.test"} if fails else set()
            assert await s.refresh()
            missed = missed + 1 if fails else 0
            rows = rows_by_id(s.answer()[0])
            assert all((rows[town]["temp_c"] is not None) is (missed < 2) for town in WORLD), (step, missed)
        if s.status()["generated_utc"] is None:  # before the first read (a request would start one off the minutes)
            sim_clock.advance(60)
            continue
        answer = json.loads(s.answer()[0])
        if not answer["stale"]:
            ages = [moment - row[8] for row in answer["towns"] if row[8] is not None]
            assert ages and max(ages) < 2 * tw.STALE_S, step
        sim_clock.advance(60)


# A read of the whole list lands about two minutes after it starts (105 s on the public server on 2026-12-18 at 15:23 UTC, 24 requests).
READ_LANDS_S = 120


def test_the_towns_are_read_twice_an_hour_at_seven_and_forty_seven_past() -> None:
    from app.services.scheduler import seconds_to_towns_read

    assert tw.READ_MINUTES == (7, 47) and tw.REFRESH_S == 1800.0  # two reads an hour: 30 minutes on average
    assert seconds_to_towns_read(at("2026-11-29T07:00:00")) == 7 * 60
    assert seconds_to_towns_read(at("2026-11-29T07:07:00")) == 40 * 60  # that moment now: the next one is 07:47
    assert seconds_to_towns_read(at("2026-11-29T07:08:30")) == 38 * 60 + 30  # 07:47
    assert seconds_to_towns_read(at("2026-11-29T07:30:00")) == 17 * 60  # 07:47: no read at 07:22 or 07:37 any more
    assert seconds_to_towns_read(at("2026-11-29T07:47:00")) == 20 * 60  # 07:47 is a read; 08:07 follows it by 20 minutes
    assert seconds_to_towns_read(at("2026-11-29T07:53:00")) == 14 * 60  # 08:07, the hour's first read again
    assert seconds_to_towns_read(at("2026-11-29T07:59:59.5")) == 7 * 60 + 0.5
    start = at("2026-11-29T07:00:00")
    next_reads = {(step * 30.0 + seconds_to_towns_read(start + step * 30.0)) / 60 % 60 for step in range(120)}  # minute of the next read
    assert next_reads == {7.0, 47.0}  # two reads an hour, whatever the moment one asks


async def test_the_scheduler_reads_at_seven_and_forty_seven_past_and_at_no_other_minute(sim_clock: SimClock) -> None:
    """The loop of the scheduler itself, run for four hours on the simulated clock: a read at 7 and 47 past each hour, none between."""
    import asyncio
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app import clock
    from app.services.scheduler import BackgroundAlertScheduler

    set_time(sim_clock, "2026-11-29T06:50:00")
    server = Instances()
    s = service(server)
    s.last_asked_utc = clock.wall()  # a visitor asked
    scheduler = BackgroundAlertScheduler(SimpleNamespace(towns_weather=s), ws_hub=SimpleNamespace())  # type: ignore[arg-type]
    reads: list[tuple[str, int]] = []  # (time the read started, requests it sent)
    refresh = s.refresh

    async def counted_refresh() -> bool:
        started, asked = clock.wall(), len(server.asked)
        result = await refresh()
        reads.append((datetime.fromtimestamp(started, timezone.utc).strftime("%H:%M:%S"), len(server.asked) - asked))
        scheduler.running = len(reads) < 8
        return result

    s.refresh = counted_refresh  # type: ignore[method-assign]
    scheduler.running = True
    await asyncio.wait_for(scheduler._towns_loop(), timeout=10)  # the loop waits on the simulated clock, not for real
    assert [started for started, _ in reads] == [
        "07:07:00", "07:47:00", "08:07:00", "08:47:00", "09:07:00", "09:47:00", "10:07:00", "10:47:00"
    ]  # fmt: skip
    assert all(requests == 2 for _, requests in reads)  # each read asks both instances (one batch each for the five towns)


async def test_a_visitor_starts_no_read_between_the_minutes_of_the_scheduler(sim_clock: SimClock) -> None:
    """With the scheduler on, the list is read at 7 and 47 past and at no other minute, however often a visitor asks. A visitor's
    request used to read an answer 30 minutes old again: from 37 past, ten minutes before the scheduler's read, a third read an hour."""
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app import clock
    from app.services.scheduler import BackgroundAlertScheduler

    set_time(sim_clock, "2026-11-29T06:59:00")
    server = Instances()
    s = service(server)
    scheduler = BackgroundAlertScheduler(SimpleNamespace(towns_weather=s), ws_hub=SimpleNamespace())  # type: ignore[arg-type]
    s.scheduled = True  # what the scheduler's loop says while it runs (next test)
    reads: list[str] = []
    for _ in range(3 * 60):  # three hours, a visitor every minute
        moment = datetime.fromtimestamp(clock.wall(), timezone.utc)
        asked = len(server.asked)
        if moment.second == 0 and moment.minute in tw.READ_MINUTES:
            await scheduler.run_towns_cycle()
        s.answer()
        if s._refresh_task is not None:
            await s._refresh_task
        if len(server.asked) > asked:
            reads.append(moment.strftime("%H:%M"))
        sim_clock.advance(60)
    # The first visitor finds no answer at all (``pending``): that one is read at once, then only the scheduler reads.
    assert reads == ["06:59", "07:07", "07:47", "08:07", "08:47", "09:07", "09:47"]


async def test_a_visitor_reads_again_only_an_answer_the_scheduler_did_not_keep_fresh(sim_clock: SimClock) -> None:
    """Without the scheduler a visitor's request reads again an answer ``REFRESH_S`` (30 minutes) old; with it, only an answer
    ``STALE_S`` (an hour) old, which the scheduler's reads (every 20 or 40 minutes) never leave: nobody asked within a day, a restart read
    back an older answer, or its reads failed."""
    set_time(sim_clock, RECORDED_AT)
    for scheduled, limit in ((False, tw.REFRESH_S), (True, tw.STALE_S)):
        server = Instances()
        s = service(server)
        s.scheduled = scheduled
        assert await s.refresh()
        for age, reads in ((limit - 1, False), (limit, True)):
            set_time(sim_clock, RECORDED_AT)
            sim_clock.advance(age)
            asked = len(server.asked)
            s.answer()
            if s._refresh_task is not None:
                await s._refresh_task
                s._refresh_task = None
            assert (len(server.asked) > asked) is reads, (scheduled, age)
            set_time(sim_clock, RECORDED_AT)
            assert await s.refresh()  # the answer is fresh again for the next age
    assert tw.REFRESH_S < tw.STALE_S


async def test_the_loop_of_the_scheduler_tells_the_list_it_reads_it(sim_clock: SimClock) -> None:
    import asyncio
    from types import SimpleNamespace

    from app import clock
    from app.services.scheduler import BackgroundAlertScheduler

    set_time(sim_clock, "2026-11-29T07:06:00")
    s = service(Instances())
    s.last_asked_utc = clock.wall()
    scheduler = BackgroundAlertScheduler(SimpleNamespace(towns_weather=s), ws_hub=SimpleNamespace())  # type: ignore[arg-type]
    seen: list[bool] = []
    refresh = s.refresh

    async def watched_refresh() -> bool:
        seen.append(s.scheduled)
        scheduler.running = False
        return await refresh()

    s.refresh = watched_refresh  # type: ignore[method-assign]
    assert s.scheduled is False  # no scheduler: a visitor's request reads the list
    scheduler.running = True
    await asyncio.wait_for(scheduler._towns_loop(), timeout=10)
    assert seen == [True] and s.scheduled is False  # said while the loop runs, and no longer once it stopped


async def test_a_reading_older_than_the_one_held_does_not_replace_it(sim_clock: SimClock, tmp_path: Path) -> None:
    """An instance that answers an earlier ``current.time`` than the one held (a run taken back, an instance restarted on older data)
    does not make a town older: each town keeps the newer of the two, in memory and after a restart. A reading of the same time replaces
    the one held (an instance changes what it says under the same time, ADR 0089)."""
    set_time(sim_clock, RECORDED_AT)
    store = tmp_path / "towns-weather.json"
    server = Instances()
    s = service(server, store=store)
    assert await s.refresh()  # the readings of 07:15
    first = rows_by_id(s.answer()[0])

    def earlier(item: dict[str, Any]) -> None:
        item["current"]["time"] = "2026-11-29T06:45"
        item["current"]["temperature_2m"] -= 3

    server.transform = earlier
    sim_clock.advance(1800)
    assert await s.refresh()
    assert rows_by_id(s.answer()[0]) == first

    restarted = service(server, store=store)
    assert await restarted.restore() == 5
    assert await restarted.refresh()  # its collector holds nothing yet: only the readings read back are newer
    assert rows_by_id(restarted.answer()[0]) == first

    def same_time_warmer(item: dict[str, Any]) -> None:
        item["current"]["temperature_2m"] += 1  # still 07:15

    server.transform = same_time_warmer
    assert await s.refresh()
    assert rows_by_id(s.answer()[0])["fr-75056"]["temp_c"] == first["fr-75056"]["temp_c"] + 1


def _age_when_a_read_lands(missed: int) -> list[float]:
    """For each read of an hour, how old its newest reading is (seconds) when the next read lands, ``missed`` reads being missed. A
    read takes the quarter hour of Open-Meteo's ``current`` it falls in (``time_utc``)."""
    minutes = tw.READ_MINUTES
    ages = []
    for minute in minutes:
        after = sorted(m + 60 * hour for hour in (0, 1, 2) for m in minutes if m + 60 * hour > minute)
        ages.append((after[missed] - minute // 15 * 15) * 60.0 + READ_LANDS_S)
    return ages


async def test_the_answer_is_stale_once_a_read_was_missed_and_not_between_two_reads(sim_clock: SimClock) -> None:
    """Read at 7 past, the reading is the whole hour's and it is 49 minutes old when the read of 47 past lands; a missed read makes the
    newest reading 64 or 69 minutes old. ``stale`` (an hour) falls between the two."""
    assert max(_age_when_a_read_lands(0)) == 49 * 60 and min(_age_when_a_read_lands(1)) == 64 * 60
    assert max(_age_when_a_read_lands(0)) < tw.STALE_S < min(_age_when_a_read_lands(1))
    assert tw.STALE_S == 3600.0
    set_time(sim_clock, RECORDED_AT)
    s = service(Instances())
    assert await s.refresh()  # the recorded readings are of 07:15
    set_time(sim_clock, "2026-11-29T08:04:00")  # 49 minutes later: the longest wait between two reads
    assert json.loads(s.answer()[0])["stale"] is False
    set_time(sim_clock, "2026-11-29T08:16:00")  # 61 minutes: a read was missed
    assert json.loads(s.answer()[0])["stale"] is True


def test_a_cache_never_serves_a_copy_that_missed_two_reads() -> None:
    """A cache may serve its copy for ``max-age``, then for ``stale-while-revalidate`` more while it asks again. Together they stay within
    the shortest time between two reads (20 minutes, from 47 past to 7 past), so a copy a cache serves has missed one read at most."""
    minutes = tw.READ_MINUTES
    gaps = [(after - before) % 60 * 60 for before, after in zip(minutes, minutes[1:] + minutes[:1], strict=True)]
    assert sorted(gaps) == [1200, 2400]
    assert tw.CACHE_CONTROL == "public, max-age=300, stale-while-revalidate=900"
    max_age = int(tw.CACHE_CONTROL.split("max-age=")[1].split(",")[0])
    swr = int(tw.CACHE_CONTROL.split("stale-while-revalidate=")[1])
    assert max_age + swr == min(gaps)


def test_the_contract_page_lists_the_columns_in_their_order() -> None:
    page = (Path(__file__).resolve().parents[1] / "docs" / "towns-weather.md").read_text(encoding="utf-8")
    for index, name in enumerate(tw.FIELDS):
        assert f"| {index} | `{name}` |" in page, name
    assert f"| {len(tw.FIELDS)} |" not in page  # no column documented that the code does not send
    assert tw.CACHE_CONTROL in page


async def test_two_reads_at_once_ask_the_instances_once(sim_clock: SimClock) -> None:
    import asyncio

    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)
    assert await asyncio.gather(s.refresh(), s.refresh()) == [True, True]
    assert len(server.asked) == 2  # one request per instance, not two
