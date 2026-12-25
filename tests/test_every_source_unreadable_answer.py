"""No source takes an answer that is not one for "nothing to report".

A provider that breaks does not always answer an error: it may answer HTTP 200 with an empty body, ``{}``, an error written in JSON, an
empty list, ``null``, a page "down for maintenance" or another document. Read as a good answer, it replaces the last one that was read
and says "no earthquake", "no warning", "no risk here", fresh.

- **The bench**: every source of ``AggregatorService.get_all_collectors``, all the optional ones on, is asked by the routes of the
  application while all of them answer the same such thing (``tests/every_source.py``, a process of its own). None may take it for an
  answer, but where the provider itself means something by it (``MEANT``). A new source is in the bench without a line here; when no route
  reads it, the bench says so and it gets a line in ``every_source._direct``.
- **With an answer already held**: the feeds of the hazards keep it, marked stale, instead of an empty list; ``GET /v1/point`` still
  lists the hazard and does not count the source.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.base import CollectorUnavailableError
from app.collectors.disasters import GDACSCollector, NOAANWSCollector
from app.collectors.flood_air import USGSVolcanoCollector
from app.collectors.georisques import GeorisquesCollector
from app.collectors.marine import OpenMeteoMarineCollector
from app.collectors.meteofrance_bra import MeteoFranceBRACollector
from app.collectors.seismic import EMSCCollector, EMSCRegionalCollector, USGSCollector
from app.collectors.weather import OpenMeteoCollector
from tests import samples
from tests.every_source import KINDS
from tests.helpers import SimClock, make_service
from tests.vigilance_samples import nws_payload

# An answer that the provider itself gives for "nothing", by kind, with where it is written.
MEANT: dict[str, set[str]] = {
    "empty_list": {
        "usgs_volcano_gvp",  # the list of the volcanoes under an elevated alert: none is
        "smhi_warnings",  # the list of the warnings in force in Sweden: none is (docs/data-sources.md)
        "noaa_swpc_alerts",  # the messages of the last days: none (``SWPCAlertsCollector.parse``)
        "nve_avalanche",  # no region named: the regions are then unknown, never "no danger" (``NVEFeed.regions_in_answer``)
        "madininair_sargassum",  # the bulletin of the day is not out: answered as no bulletin (ADR 0060)
    },
}


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_no_source_takes_it_for_an_answer(kind: str) -> None:
    run = subprocess.run(
        [sys.executable, "-m", "tests.every_source", kind],
        cwd=Path(__file__).resolve().parent.parent,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert run.returncode == 0, run.stderr[-3000:]
    result: dict[str, Any] = json.loads(run.stdout)

    assert len(result["sources"]) >= 91  # every optional source is on: fewer means one that the environment of the bench no longer turns on
    never_asked = set(result["sources"]) - set(result["asked"])
    assert not never_asked, f"no route asked {never_asked}: add a place to PLACES or a call to _direct in tests/every_source.py"
    taken = {source: keys for source, keys in result["kept"].items() if source not in MEANT.get(kind, set())}
    assert not taken, f"{kind}: taken for a good answer, by {taken}"
    failed = {route: status for route, status in result["statuses"].items() if status == 500}
    assert not failed

    for route, answer in result["answers"].items():
        if route.startswith("/v1/point "):
            assert answer["current"] is None and answer["daily"] == [], route
            for block in ("avalanche", "flood", "air_quality", "marine", "space_weather"):
                assert not (answer.get(block) or {}).get("stale"), (route, block)
            if kind != "empty_list":  # the USGS says that no volcano is under an elevated alert: one source of nine
                assert answer["hazards_coverage"] == "unavailable" and answer["local_alert_level"] is None, route
        elif route.startswith("/v1/vigilances "):
            assert answer["vigilances"] == [] and answer["coverage"], route
            assert {entry["status"] for entry in answer["coverage"]} <= {"unavailable", "not_covered"}, (route, answer["coverage"])


# ---------------------------------------------------------------------------------------------- with an answer already held

QUAKE = {
    "id": "q1",
    "properties": {"mag": 6.1, "place": "Offshore", "flynn_region": "OFFSHORE", "time": 1792334500000, "magtype": "mw"},
    "geometry": {"coordinates": [2.4, 48.9, 10.0]},
}
EMSC_QUAKE = {**QUAKE, "properties": {**QUAKE["properties"], "time": "2026-10-18T12:00:00Z"}}  # type: ignore[dict-item]
FLOOD = {
    "properties": {"eventtype": "FL", "eventid": "1", "alertlevel": "Orange", "name": "Flood", "fromdate": "2026-10-18T10:00:00", "iscurrent": "true"},
    "geometry": {"coordinates": [2.4, 48.9]},
}
VOLCANO = {"vName": "Great Sitkin", "vnum": "311120", "lat": 52.0765, "long": -176.1109, "colorCode": "ORANGE", "sentUtc": "2026-10-19 20:01:42"}
HAZARD_FEEDS: dict[str, tuple[type, Any]] = {
    "usgs": (USGSCollector, {"features": [QUAKE]}),
    "emsc": (EMSCCollector, {"features": [EMSC_QUAKE]}),
    "emsc_regional": (EMSCRegionalCollector, {"features": [EMSC_QUAKE]}),
    "gdacs": (GDACSCollector, {"features": [FLOOD]}),
    "noaa_nws": (NOAANWSCollector, nws_payload()),
    "volcano": (USGSVolcanoCollector, [VOLCANO]),
}
UNREADABLE = [{}, {"error": True}, None, {"features": None}, {"features": [{"id": "z", "attributes": {}, "properties": {}}]}]


class Answers:
    """A provider that answers ``payload`` in JSON, HTTP 200."""

    def __init__(self, payload: Any) -> None:
        self.payload = payload

    def __call__(self, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=self.payload)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


@pytest.mark.parametrize("junk", UNREADABLE, ids=str)
@pytest.mark.parametrize("name", HAZARD_FEEDS)
def test_a_hazard_feed_keeps_its_last_answer_marked_stale_and_never_makes_a_calm_world(
    tmp_path: Path, sim_clock: SimClock, name: str, junk: Any
) -> None:
    build, good = HAZARD_FEEDS[name]
    provider = Answers(good)
    collector = build(http_client=provider.client())
    api = make_service(tmp_path / "x.db", **{name: collector})
    first = asyncio.run(collector.fetch_ex())
    assert first.value and not first.stale
    assert asyncio.run(api.collect_hazards_reading()).sources_ok == 1

    provider.payload = junk
    sim_clock.advance(collector.ttl_seconds + 1)
    later = asyncio.run(collector.fetch_ex())
    assert later.stale and later.value == first.value
    reading = asyncio.run(api.collect_hazards_reading())
    assert reading.sources_ok == 0 and [s.provider for s in reading.stale] == [collector.provider_id]

    # Nothing held: the source is unavailable, not a source that sees nothing.
    cold = build(http_client=provider.client())
    with pytest.raises(CollectorUnavailableError):
        asyncio.run(cold.fetch_ex())


@pytest.mark.parametrize("name", ["usgs", "emsc", "emsc_regional", "gdacs", "noaa_nws"])
def test_an_empty_list_of_features_is_a_quiet_day(sim_clock: SimClock, name: str) -> None:
    collector = HAZARD_FEEDS[name][0](http_client=Answers({"type": "FeatureCollection", "features": []}).client())
    fetched = asyncio.run(collector.fetch_ex())
    assert fetched.value == [] and not fetched.stale


def test_the_official_warnings_of_the_nws_are_not_emptied_by_an_answer_without_a_list(sim_clock: SimClock) -> None:
    provider = Answers(nws_payload())
    nws = NOAANWSCollector(http_client=provider.client())
    before = asyncio.run(nws.fetch_vigilances())
    assert before.value and not before.stale
    for junk in UNREADABLE:
        provider.payload = junk
        sim_clock.advance(nws.ttl_seconds + 1)
        after = asyncio.run(nws.fetch_vigilances())
        assert after.stale and after.value == before.value


def test_events_that_gdacs_no_longer_follows_and_volcanoes_without_a_colour_are_read_not_unreadable() -> None:
    ended = {**FLOOD, "properties": {**FLOOD["properties"], "iscurrent": "false"}}  # type: ignore[dict-item]
    assert GDACSCollector.parse_geojson({"features": [ended]}) == []
    unassigned = {**VOLCANO, "colorCode": "UNASSIGNED"}
    assert USGSVolcanoCollector.parse_volcanoes([unassigned]) == []
    # Beside one of them, an event or a volcano that is not understood is not "nothing" either.
    renamed = {**FLOOD, "properties": {**FLOOD["properties"], "alertlevel": None, "level": "Orange"}}  # type: ignore[dict-item]
    with pytest.raises(ValueError, match="1 current events, none understood"):
        GDACSCollector.parse_geojson({"features": [ended, renamed]})
    with pytest.raises(ValueError, match="1 volcanoes, none understood"):
        USGSVolcanoCollector.parse_volcanoes([unassigned, {"x": 1}])


async def test_a_place_is_without_sea_only_when_the_marine_model_says_so(sim_clock: SimClock) -> None:
    provider = Answers({"error": True})
    marine = OpenMeteoMarineCollector(http_client=provider.client())
    for junk in ({"error": True}, {"current": {}}):
        provider.payload = junk
        with pytest.raises(CollectorUnavailableError):
            await marine.fetch_marine(48.4, -4.5)
    provider.payload = {"current": {"time": "2026-10-18T12:00", "wave_height": None}}
    assert await marine.fetch_marine(48.4, -4.5) is None


async def test_the_days_of_a_forecast_are_not_emptied_by_an_answer_without_a_day(sim_clock: SimClock) -> None:
    provider = Answers(samples.open_meteo_payload())
    forecast = OpenMeteoCollector(http_client=provider.client())
    days = (await forecast.fetch_daily(48.85, 2.35))["daily_10d"]
    assert days
    provider.payload = {}
    sim_clock.advance(forecast.DAILY_TTL_SECONDS + 1)
    assert (await forecast.fetch_daily(48.85, 2.35))["daily_10d"] == days


async def test_a_place_is_outside_georisques_only_on_its_404(sim_clock: SimClock) -> None:
    answers = {"code": 200}
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(answers["code"])))
    with pytest.raises(CollectorUnavailableError):
        await GeorisquesCollector(http_client=client).fetch("p", lat=48.85, lon=2.35)
    answers["code"] = 404
    assert (await GeorisquesCollector(http_client=client).fetch("p", lat=48.85, lon=2.35)).outside is True


async def test_a_massif_has_no_avalanche_bulletin_only_on_its_404(sim_clock: SimClock) -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200)))
    with pytest.raises(CollectorUnavailableError):
        await MeteoFranceBRACollector("k" * 40, http_client=client).fetch_massif(3)
