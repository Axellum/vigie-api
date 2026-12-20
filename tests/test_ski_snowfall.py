"""The snowfall forecast at the top of every ski area, read in batches and kept ready (``GET /v1/ski/snowfall``, ADR 0074).

The instances are simulated from real answers recorded on 2026-11-30 at 17:05 UTC (``tests/fixtures/ski_snowfall``), whose snow is
changed hour by hour where a test needs some; nothing here touches the network. What is pinned: the sums of 24 and 48 hours count the
hours that end after the current one, and are null when one is missing (never a partial sum); a unit other than centimetres places
nothing; France asks the gateway with Météo-France's models at the top of each area, the rest the self-hosted Open-Meteo, in batches,
and the public Open-Meteo API is never asked; a batch that fails keeps its areas' previous readings; the answer is ready bytes with an
entity tag and a 304, read again in the background once it is an hour old.
"""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app, french_source
from app.services import ski_snowfall as ss
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "ski_snowfall"
GATEWAY_ITEMS = json.loads((FIXTURES / "gateway-meteofrance-3.json").read_text(encoding="utf-8"))
OPEN_METEO_ITEMS = json.loads((FIXTURES / "open-meteo-2.json").read_text(encoding="utf-8"))
GATEWAY = "http://gateway.test:8000"
OPEN_METEO = "http://open-meteo.test:8081/v1/forecast"
RECORDED_AT = "2026-11-30T17:05:00"  # the answers start at the hour under way, 17:00 UTC


def at(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


def set_time(sim_clock: SimClock, text: str) -> None:
    sim_clock.now = at(text) - SimClock.EPOCH


AREAS = (
    ss.Area("ski-abries-ebfb", "Abriès", 44.8013, 6.9511, 2399),
    ss.Area("ski-alpe-d-huez", "Alpe d'Huez", 45.0556, 6.3, 3300),
    ss.Area("ski-no-height", "Sans remontée", 45.9, 6.8, None),
    ss.Area("ski-axamer-lizum", "Axamer Lizum", 47.19, 11.30, 2340),
)


def snow_at(item: dict[str, Any], hours: dict[str, float]) -> None:
    """Put ``hours`` (ISO time -> cm) in the recorded answer, the other hours left as recorded (0.0 on that day)."""
    times = item["hourly"]["time"]
    for moment, cm in hours.items():
        item["hourly"]["snowfall"][times.index(moment)] = cm


class Instances:
    """The gateway and the self-hosted Open-Meteo: each location is answered with a recorded location; ``failing`` hosts answer 500."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.failing: set[str] = set()
        self.transform: Optional[Callable[[dict[str, Any]], None]] = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = urlsplit(str(request.url)).hostname or ""
        assert "open-meteo.com" not in host  # the public API is never asked
        params = dict(request.url.params)
        lats = params["latitude"].split(",")
        assert len(lats) == len(params["longitude"].split(","))
        if "elevation" in params:
            assert len(params["elevation"].split(",")) == len(lats)
        self.asked.append((host, params))
        if host in self.failing:
            return httpx.Response(500, text="error")
        recorded = GATEWAY_ITEMS if host.startswith("gateway") else OPEN_METEO_ITEMS
        items = []
        for index in range(len(lats)):
            item = copy.deepcopy(recorded[index % len(recorded)])
            if self.transform is not None:
                self.transform(item)
            items.append(item)
        return httpx.Response(200, json=items if len(items) > 1 else items[0])


def service(server: Instances, areas: tuple[ss.Area, ...] = AREAS, gateway: Optional[str] = GATEWAY,
            open_meteo: Optional[str] = OPEN_METEO) -> ss.SkiSnowfallService:  # fmt: skip
    return ss.SkiSnowfallService(areas, 0.05, gateway, open_meteo, http_client=Provider(answer=server).client())


def by_id(body: bytes) -> dict[str, dict[str, Any]]:
    return {row["id"]: row for row in json.loads(body)["areas"]}


# ============================================================================
# Reading one location
# ============================================================================


def test_the_recorded_answers_have_the_hourly_snow_in_centimetres() -> None:
    for item in [*GATEWAY_ITEMS, *OPEN_METEO_ITEMS]:
        assert item["hourly_units"]["snowfall"] == "cm"
        assert item["hourly"]["time"][0] == "2026-11-30T17:00"
        assert len(item["hourly"]["snowfall"]) == 49


def test_the_sums_count_the_hours_that_end_after_the_current_one() -> None:
    item = copy.deepcopy(GATEWAY_ITEMS[0])
    # 17:00 is the snow of 16:00-17:00, already fallen: not counted. 18:00 is the first hour counted, 17:00 the next day the 24th,
    # 17:00 two days later the 48th.
    snow_at(item, {"2026-11-30T17:00": 9.0, "2026-11-30T18:00": 1.0, "2026-12-01T17:00": 2.0, "2026-12-01T18:00": 4.0, "2026-12-02T17:00": 8.5})
    reading = ss.parse_location(item, "meteofrance", at(RECORDED_AT))
    assert reading is not None
    assert reading.from_utc == at("2026-11-30T17:00")
    assert reading.snowfall_24h_cm == 3.0
    assert reading.snowfall_48h_cm == 15.5
    assert reading.snow_from_utc == at("2026-11-30T18:00")
    assert reading.snow_until_utc == at("2026-12-02T17:00")


def test_a_dry_answer_is_zero_and_has_no_snow_hours() -> None:
    reading = ss.parse_location(GATEWAY_ITEMS[1], "meteofrance", at(RECORDED_AT))
    assert reading is not None
    assert (reading.snowfall_24h_cm, reading.snowfall_48h_cm) == (0.0, 0.0)
    assert reading.snow_from_utc is None and reading.snow_until_utc is None


def test_less_than_a_millimetre_of_snow_in_an_hour_is_not_a_snowy_hour_but_is_counted() -> None:
    item = copy.deepcopy(GATEWAY_ITEMS[0])
    snow_at(item, {"2026-11-30T20:00": 0.05, "2026-11-30T21:00": 0.07})
    reading = ss.parse_location(item, "meteofrance", at(RECORDED_AT))
    assert reading is not None
    assert reading.snowfall_24h_cm == 0.1
    assert reading.snow_from_utc is None


def test_a_missing_hour_makes_the_sum_unknown_never_a_partial_sum() -> None:
    item = copy.deepcopy(GATEWAY_ITEMS[0])
    snow_at(item, {"2026-12-02T10:00": None})  # type: ignore[dict-item]
    reading = ss.parse_location(item, "meteofrance", at(RECORDED_AT))
    assert reading is not None
    assert reading.snowfall_24h_cm == 0.0  # the 24 first hours are all there
    assert reading.snowfall_48h_cm is None


def test_an_answer_read_an_hour_later_lacks_its_last_hour_so_its_48_hours_are_unknown() -> None:
    reading = ss.parse_location(GATEWAY_ITEMS[0], "meteofrance", at("2026-11-30T18:05:00"))
    assert reading is not None
    assert reading.snowfall_24h_cm == 0.0
    assert reading.snowfall_48h_cm is None


@pytest.mark.parametrize("unit", ["mm", "inch", None])
def test_a_unit_other_than_centimetres_places_nothing(unit: Optional[str]) -> None:
    item = copy.deepcopy(GATEWAY_ITEMS[0])
    item["hourly_units"]["snowfall"] = unit
    assert ss.parse_location(item, "meteofrance", at(RECORDED_AT)) is None


def test_a_negative_or_odd_value_is_unknown() -> None:
    item = copy.deepcopy(GATEWAY_ITEMS[0])
    snow_at(item, {"2026-11-30T19:00": -1.0})
    reading = ss.parse_location(item, "meteofrance", at(RECORDED_AT))
    assert reading is not None and reading.snowfall_24h_cm is None


# ============================================================================
# The list and the batches
# ============================================================================


def test_every_bundled_area_is_asked_at_its_top_else_its_foot() -> None:
    areas = ss.load_areas()
    assert len(areas) >= 245
    assert len({area.id for area in areas}) == len(areas)
    from app.services import beaches

    for entry, area in zip(beaches.area_entries(), areas, strict=True):
        expected = entry.area.top_m if entry.area.top_m is not None else entry.area.foot_m
        assert area.elevation_m == (None if expected is None else int(expected))


def test_france_asks_the_gateway_with_meteo_france_models_at_the_tops_and_the_rest_the_self_hosted_open_meteo(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)
    assert asyncio.run(s.refresh())
    hosts = sorted(((host, params.get("models"), params.get("elevation"), params["forecast_hours"]) for host, params in server.asked), key=str)
    assert hosts == [
        ("gateway.test", "meteofrance_seamless", "2399,3300", "49"),
        ("gateway.test", "meteofrance_seamless", None, "49"),  # the area with no height, in a batch of its own
        ("open-meteo.test", None, "2340", "49"),
    ]
    rows = by_id(s.answer()[0])
    assert rows["ski-abries-ebfb"]["source"] == "meteofrance"
    assert rows["ski-axamer-lizum"]["source"] == "open-meteo"
    assert rows["ski-no-height"]["elevation_m"] is None
    assert rows["ski-abries-ebfb"]["snowfall_48h_cm"] == 0.0


def test_without_a_self_hosted_open_meteo_an_area_outside_france_is_not_read(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server, open_meteo=None)
    assert asyncio.run(s.refresh())
    assert {host for host, _ in server.asked} == {"gateway.test"}
    row = by_id(s.answer()[0])["ski-axamer-lizum"]
    assert (row["source"], row["read_utc"], row["snowfall_48h_cm"]) == (None, None, None)


def test_the_areas_go_by_batches_of_a_hundred(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    areas = tuple(ss.Area(f"a{k}", f"A{k}", 43.0 + (k // 23) * 0.3, 5.0 + (k % 23) * 0.1, 2000) for k in range(230))
    server = Instances()
    s = service(server, areas=areas)
    assert asyncio.run(s.refresh())
    assert sorted(len(params["latitude"].split(",")) for _, params in server.asked) == [30, 100, 100]
    assert json.loads(s.answer()[0])["read_count"] == 230


def test_a_failing_batch_keeps_its_areas_previous_readings(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    server.transform = lambda item: snow_at(item, {"2026-11-30T20:00": 6.0})
    s = service(server)
    assert asyncio.run(s.refresh())
    before = by_id(s.answer()[0])["ski-axamer-lizum"]
    set_time(sim_clock, "2026-11-30T18:10:00")
    server.failing.add("open-meteo.test")
    server.transform = None
    assert asyncio.run(s.refresh())
    rows = by_id(s.answer()[0])
    assert rows["ski-axamer-lizum"] == before  # kept, with its own time
    assert rows["ski-abries-ebfb"]["read_utc"] == at("2026-11-30T18:10:00")
    assert s.last_error and "open-meteo" in s.last_error


def test_the_gateway_down_opens_the_circuit_of_its_french_source_while_open_meteo_is_read(sim_clock: SimClock) -> None:
    # Every batch of the gateway fails, the self-hosted Open-Meteo answers: one collector for both counted no failure, its
    # circuit stayed closed and the French source looked healthy (review of vigie-api#359, PROOF 1).
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    server.failing.add("gateway.test")
    s = service(server)
    france, abroad = s.collectors
    for minutes in range(0, 50, 10):  # five reads, ten minutes apart
        set_time(sim_clock, f"2026-11-30T17:{5 + minutes:02d}:00")
        assert asyncio.run(s.refresh())  # the areas outside France are read each time
    assert (france.provider_id, france.circuit_state.value, france.consecutive_failures >= 3) == ("meteofrance_ski_snowfall", "OPEN", True)
    assert (abroad.provider_id, abroad.circuit_state.value, abroad.failures_total) == ("ski_snowfall", "CLOSED", 0)
    assert france.failures_total >= 3 and france.outages_total == 1
    rows = by_id(s.answer()[0])
    assert rows["ski-axamer-lizum"]["source"] == "open-meteo" and rows["ski-abries-ebfb"]["read_utc"] is None
    assert s.last_error and "meteofrance" in s.last_error


def test_the_gateway_down_shows_in_the_providers_as_a_french_source_down(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    # The same outage as the API and the alerts see it: a French source of the fresh snow with its circuit open (on main, the one
    # source of the fresh snow stayed CLOSED and was not a French source).
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    server.failing.add("gateway.test")
    s = service(server)
    for minutes in range(0, 50, 10):
        set_time(sim_clock, f"2026-11-30T17:{5 + minutes:02d}:00")
        assert asyncio.run(s.refresh())
    monkeypatch.setattr(ss, "_shared", s)
    with TestClient(app) as client:
        providers = client.get("/v1/providers").json()
    states = {p["provider_id"]: p["circuit_state"] for p in providers if p["provider_id"].endswith("ski_snowfall")}
    assert [pid for pid, state in states.items() if state == "OPEN" and french_source(pid)] == ["meteofrance_ski_snowfall"]
    assert states == {"meteofrance_ski_snowfall": "OPEN", "ski_snowfall": "CLOSED"}


def test_open_meteo_down_opens_only_its_own_circuit(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    server.failing.add("open-meteo.test")
    s = service(server)
    for minutes in range(0, 30, 10):
        set_time(sim_clock, f"2026-11-30T17:{5 + minutes:02d}:00")
        assert asyncio.run(s.refresh())
    assert {c.provider_id: c.circuit_state.value for c in s.collectors} == {"meteofrance_ski_snowfall": "CLOSED", "ski_snowfall": "OPEN"}


def test_nothing_is_kept_when_every_batch_fails(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    server.failing.update({"gateway.test", "open-meteo.test"})
    s = service(server)
    assert not asyncio.run(s.refresh())
    answer = json.loads(s.answer()[0])
    assert answer["status"] == "pending" and answer["read_count"] == 0


# ============================================================================
# The answer
# ============================================================================


def test_not_configured_without_any_instance_of_our_own() -> None:
    s = ss.SkiSnowfallService(AREAS, 0.05, None, None)
    answer = json.loads(s.answer()[0])
    assert answer["status"] == "not_configured"
    assert answer["count"] == len(AREAS) and answer["read_count"] == 0
    assert all(row["snowfall_48h_cm"] is None for row in answer["areas"])


def test_the_answer_says_its_sources_its_credits_and_what_vigie_worked_out(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    s = service(Instances())
    asyncio.run(s.refresh())
    answer = json.loads(s.answer()[0])
    assert answer["status"] == "ok" and answer["hours"] == 48 and answer["stale"] is False
    assert set(answer["sources"]) == {"meteofrance", "open-meteo"}
    assert "OpenStreetMap" in answer["attribution"]
    assert "snowfall_48h_cm" in answer["derived"]
    assert "Not for safety" in answer["note"]


def test_the_answer_turns_stale_three_hours_after_its_newest_reading(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)
    asyncio.run(s.refresh())
    server.failing.update({"gateway.test", "open-meteo.test"})
    set_time(sim_clock, "2026-11-30T20:06:00")
    assert json.loads(s.answer()[0])["stale"] is True


def test_the_route_serves_the_ready_answer_with_an_etag_and_a_304(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    s = service(Instances())
    asyncio.run(s.refresh())
    monkeypatch.setattr(ss, "_shared", s)
    with TestClient(app) as client:
        first = client.get("/v1/ski/snowfall")
        assert first.status_code == 200
        assert first.headers["cache-control"] == ss.CACHE_CONTROL
        assert first.json()["areas"][0]["id"] == "ski-abries-ebfb"
        again = client.get("/v1/ski/snowfall", headers={"If-None-Match": first.headers["etag"]})
        assert again.status_code == 304 and again.content == b""


def test_an_answer_an_hour_old_is_read_again_in_the_background_and_served_meanwhile(sim_clock: SimClock) -> None:
    set_time(sim_clock, RECORDED_AT)
    server = Instances()
    s = service(server)

    async def scenario() -> None:
        await s.refresh()
        asked = len(server.asked)
        set_time(sim_clock, "2026-11-30T17:30:00")
        s.answer()
        await asyncio.sleep(0)
        assert len(server.asked) == asked  # not yet an hour old
        set_time(sim_clock, "2026-11-30T18:06:00")
        held = s.answer()[0]
        assert by_id(held)["ski-abries-ebfb"]["read_utc"] == at(RECORDED_AT)  # served as it is meanwhile
        assert s._refresh_task is not None
        await s._refresh_task
        assert len(server.asked) > asked
        assert by_id(s.answer()[0])["ski-abries-ebfb"]["read_utc"] == at("2026-11-30T18:06:00")

    asyncio.run(scenario())
