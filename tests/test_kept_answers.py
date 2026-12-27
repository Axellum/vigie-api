"""The last answer of a source survives a restart, in the database, and is served stale up to the maximum age of its source (ADR 0099).

A restart is played by a second service on the same database, with every collector new (nothing in memory) and the provider down.
Every provider is simulated (``tests/vigilance_upstream.py``, the recorded answers of the tests of each source): nothing is read from a
real source. ``tests/conftest.py`` also writes and reads back every answer the sources of ``KEPT_MAX_AGE_S`` give in any test.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from app import clock
from app.collectors import kept as kept_module
from app.collectors.avalanches import EuregioAvalancheCollector, SLFAvalancheCollector, SLFKeptFeed
from app.collectors.base import BaseCollector, CollectorUnavailableError, kept_value_type
from app.collectors.disasters import GDACSCollector, NOAANWSCollector
from app.collectors.dwd import DWDCollector
from app.collectors.eccc import ECCCCollector
from app.collectors.geosphere import GeoSphereCollector
from app.collectors.grid import coord_str
from app.collectors.jtwc import JTWCCollector
from app.collectors.kept import (
    KEPT_MAX_AGE_S,
    ROW_MAX_BYTES,
    TOUCH_EVERY_S,
    KeptAnswers,
    KeptCodec,
    attach_kept_answers,
    names_a_position,
)
from app.collectors.knmi import KNMICollector
from app.collectors.meteoalarm import COUNTRY_FEEDS as METEOALARM_FEEDS
from app.collectors.meteoalarm import MeteoAlarmCollector
from app.collectors.meteofrance import MeteoFranceVigilanceCollector
from app.collectors.meteofrance_bra import MeteoFranceBRACollector
from app.collectors.meteofrance_overseas_vigilance import TERRITORIES as OVERSEAS_TERRITORIES
from app.collectors.meteofrance_overseas_vigilance import MeteoFranceOverseasVigilanceCollector
from app.collectors.metservice import MetServiceCollector
from app.collectors.nhc import NHCCollector
from app.collectors.nve_avalanche import NVEAvalancheCollector
from app.collectors.smhi import SMHICollector
from app.collectors.tsunami import TsunamiCollector
from app.collectors.vigicrues import VigicruesCollector
from app.services.vigilance import VigilanceService
from tests import vigilance_samples as samples
from tests.helpers import SimClock, make_service, unavailable_client
from tests.test_nhc import Server as NHCServer
from tests.test_nhc import collector_for as nhc_for
from tests.test_storm_dedup import gdacs_storm
from tests.vigilance_upstream import Upstream, atom_entry, atom_feed, renewed
from tests.vigilance_upstream import make_service as vigilance_service

HOUR = 3600


@pytest.fixture(autouse=True)
def kept_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """``tests/conftest.py`` turns the kept answers off for the suite (one shared database): these tests turn them on."""
    monkeypatch.setenv("VIGIE_KEPT_ANSWERS", "1")


def started(upstream: Upstream, db: Path) -> VigilanceService:
    """The warnings of a process just started on ``db``: every collector new, nothing in memory."""
    service = vigilance_service(upstream, national=True)
    collectors = [service.meteoalarm, service.noaa_nws, service.dwd, service.eccc, service.metservice, service.vigicrues]
    assert attach_kept_answers(collectors, lambda: db) is not None
    return service


def statuses(response: Any) -> list[tuple[str, str]]:
    return [(c.source, c.status) for c in response.coverage]


@pytest.fixture()
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture()
async def germany_read(upstream: Upstream, sim_clock: SimClock, tmp_path: Path) -> tuple[Path, Any]:
    """The German warnings read once by the DWD, written to the database; then the DWD is down, and MeteoAlarm too."""
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    db = tmp_path / "vigie.db"
    before = await started(upstream, db).for_country("DE")
    assert statuses(before) == [("dwd", "ok")] and len(before.vigilances) == 7
    upstream.dwd = 503
    upstream.feeds["germany"] = 503  # MeteoAlarm cannot stand in for the DWD either
    return db, before


# ---------------------------------------------------------------------------------------------------------------- a restart


@pytest.mark.asyncio
async def test_a_copy_kept_before_a_restart_is_served_stale_with_the_age_of_the_read_it_keeps(
    germany_read: tuple[Path, Any], upstream: Upstream, sim_clock: SimClock
) -> None:
    db, before = germany_read
    sim_clock.advance(600)
    service = started(upstream, db)
    after = await service.for_country("DE")
    assert [(c.source, c.status, c.fetched_age_s) for c in after.coverage] == [("dwd", "stale", 600)]
    assert [v.model_dump() for v in after.vigilances] == [v.model_dump() for v in before.vigilances]

    # The shapes of the areas came back with the warnings: a point inside one is still told of it.
    inside = before.vigilances[0].shape.representative_point()
    at_point = await service.for_point(inside.y, inside.x)
    assert before.vigilances[0].id in [v.id for v in at_point.vigilances]


@pytest.mark.asyncio
async def test_a_copy_read_back_counts_for_nothing_in_the_health_of_its_source(
    germany_read: tuple[Path, Any], upstream: Upstream, tmp_path: Path
) -> None:
    db, _ = germany_read
    kept = started(upstream, db)
    assert statuses(await kept.for_country("DE")) == [("dwd", "stale")]
    without = started(upstream, tmp_path / "nothing-kept.db")
    assert statuses(await without.for_country("DE")) == [("dwd", "unavailable"), ("meteoalarm", "unavailable")]

    health = kept.dwd.get_health()
    assert health == without.dwd.get_health()  # the same failure, the same health: the copy is not in the cache it reports on
    assert (health.healthy, health.cache_age_s, health.data_age_s, health.last_success_utc) == (True, None, None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("age_s", "status"), [(6 * HOUR, "stale"), (6 * HOUR + 1, "unavailable")])
async def test_past_the_maximum_age_of_its_source_the_copy_is_not_served(
    age_s: int, status: str, germany_read: tuple[Path, Any], upstream: Upstream, sim_clock: SimClock
) -> None:
    db, _ = germany_read
    assert KEPT_MAX_AGE_S["dwd_cap"] == 6 * HOUR
    sim_clock.advance(age_s)
    after = await started(upstream, db).for_country("DE")
    assert statuses(after)[0] == ("dwd", status)
    assert (after.vigilances == []) == (status == "unavailable")


@pytest.mark.asyncio
async def test_a_copy_served_stops_being_served_once_past_the_maximum_age(
    germany_read: tuple[Path, Any], upstream: Upstream, sim_clock: SimClock
) -> None:
    db, _ = germany_read
    service = started(upstream, db)
    sim_clock.advance(HOUR)
    assert statuses(await service.for_country("DE")) == [("dwd", "stale")]
    sim_clock.advance(5 * HOUR + 1)
    later = await service.for_country("DE")
    assert statuses(later) == [("dwd", "unavailable"), ("meteoalarm", "unavailable")] and later.vigilances == []


@pytest.mark.asyncio
async def test_a_copy_stays_when_the_warnings_of_meteoalarm_have_no_shape_here(
    germany_read: tuple[Path, Any], upstream: Upstream, sim_clock: SimClock
) -> None:
    """A restart during a failure does not take a warning in force away from its place (ADR 0140)."""
    db, before = germany_read
    upstream.feeds["germany"] = atom_feed(atom_entry("c", code="DE999", name="Nirgendwo"))
    sim_clock.advance(600)
    place = before.vigilances[0].shape.representative_point()
    after = await started(upstream, db).for_point(place.y, place.x)
    assert before.vigilances[0].id in [v.id for v in after.vigilances] and statuses(after) == [("dwd", "stale")]


@pytest.mark.asyncio
async def test_a_copy_gives_way_to_meteoalarm_when_meteoalarm_answers(
    germany_read: tuple[Path, Any], upstream: Upstream, sim_clock: SimClock, tmp_path: Path
) -> None:
    """MeteoAlarm stands in for a national service that gives no answer: the copy changes nothing to that, it is the last resort."""
    db, _ = germany_read
    del upstream.feeds["germany"]  # MeteoAlarm answers again
    sim_clock.advance(600)
    after = await started(upstream, db).for_country("DE")
    assert statuses(after) == [("dwd", "unavailable"), ("meteoalarm", "ok")]
    assert "kept from before a restart" in (after.coverage[0].note or "")

    # The same answer as an instance that kept nothing, but for the note of the DWD.
    without = await started(upstream, tmp_path / "nothing-kept.db").for_country("DE")
    assert [v.model_dump() for v in after.vigilances] == [v.model_dump() for v in without.vigilances]
    assert after.coverage[1] == without.coverage[1]


@pytest.mark.asyncio
async def test_the_first_answer_after_the_restart_replaces_the_copy(
    germany_read: tuple[Path, Any], upstream: Upstream, sim_clock: SimClock
) -> None:
    db, _ = germany_read
    service = started(upstream, db)
    sim_clock.advance(600)
    assert statuses(await service.for_country("DE")) == [("dwd", "stale")]

    upstream.dwd = samples.national_fixture("dwd", "status_district_mul.zip")
    back = await service.for_country("DE")
    assert [(c.source, c.status, c.fetched_age_s) for c in back.coverage] == [("dwd", "ok", 0)]
    row = KeptAnswers(lambda: db).read("dwd_cap", "status")
    assert row is not None and row.read_utc == int(clock.wall())


# ---------------------------------------------------------------------------------- what a collector holds outside its cache


@pytest.mark.asyncio
async def test_the_vigilances_of_the_nws_come_back_with_its_hazards(upstream: Upstream, sim_clock: SimClock, tmp_path: Path) -> None:
    """The NWS reads its vigilances with its hazards and holds them apart (``last_vigilances``): they are kept with them."""
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    db = tmp_path / "vigie.db"
    before = await started(upstream, db).for_country("US")
    assert statuses(before) == [("noaa_nws", "ok")] and before.vigilances

    upstream.nws = 503
    sim_clock.advance(300)
    after = await started(upstream, db).for_country("US")
    assert [(c.source, c.status, c.fetched_age_s) for c in after.coverage] == [("noaa_nws", "stale", 300)]
    assert [v.model_dump() for v in after.vigilances] == [v.model_dump() for v in before.vigilances]


@pytest.mark.asyncio
async def test_the_storms_of_the_nhc_come_back_with_their_forecasts_and_are_listed_stale_among_the_hazards(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    db = tmp_path / "vigie.db"
    first = make_service(db, nhc=nhc_for(NHCServer()))
    hazards = await first.nhc.fetch()
    assert [h.id for h in hazards] == ["nhc_al092026"] and first.nhc.last_state.storms[0].forecast is not None

    sim_clock.advance(900)
    restarted = make_service(db, nhc=NHCCollector(http_client=unavailable_client()))
    fetched = await restarted.nhc.fetch_ex()
    assert fetched.stale and fetched.restored and fetched.value == hazards
    assert [h.event_key for h in fetched.value] == [h.event_key for h in hazards] == ["cyclone:isaias:2026"]
    assert restarted.nhc.last_state == first.nhc.last_state  # the storm and its forecast, for the storm routes

    reading = await restarted.collect_hazards_reading()
    assert "nhc_al092026" in [h.id for h in reading.hazards]
    assert [(s.provider, s.fetched_age_s) for s in reading.stale] == [("nhc_storms", 900)]  # served stale, not counted (#365)


@pytest.mark.asyncio
async def test_a_copy_already_past_its_maximum_age_at_the_restart_gives_back_nothing_not_even_what_is_held_apart(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    db = tmp_path / "vigie.db"
    await make_service(db, nhc=nhc_for(NHCServer())).nhc.fetch()
    sim_clock.advance(KEPT_MAX_AGE_S["nhc_storms"] + 1)
    restarted = make_service(db, nhc=NHCCollector(http_client=unavailable_client()))
    with pytest.raises(CollectorUnavailableError):
        await restarted.nhc.fetch_ex()
    assert restarted.nhc.last_state == NHCCollector(http_client=unavailable_client()).last_state  # no storm of 6 hours ago
    assert restarted.nhc.cached_age_s() is None


# ------------------------------------------------------------------------------------------------------ which sources, and how


def test_every_source_of_the_list_is_kept_with_its_own_maximum_age() -> None:
    """The 22 sources of ADR 0099, each by its class: each can write and read its values (a class that cannot fails here)."""
    classes: dict[str, type[BaseCollector[Any]]] = {
        "meteofrance_vigilance": MeteoFranceVigilanceCollector,
        "meteofrance_vigilance_overseas": MeteoFranceOverseasVigilanceCollector,
        "vigicrues_flow": VigicruesCollector,
        "meteofrance_bra": MeteoFranceBRACollector,
        "meteoalarm_atom": MeteoAlarmCollector,
        "dwd_cap": DWDCollector,
        "knmi_warnings": KNMICollector,
        "smhi_warnings": SMHICollector,
        "geosphere_warnings": GeoSphereCollector,
        "eccc_alerts": ECCCCollector,
        "noaa_nws": NOAANWSCollector,
        "metservice_cap": MetServiceCollector,
        "slf_avalanche": SLFAvalancheCollector,
        "euregio_avalanche": EuregioAvalancheCollector,
        "nve_avalanche": NVEAvalancheCollector,
        "nhc_storms": NHCCollector,
        "jtwc_storms": JTWCCollector,
        "tsunami_warning_centers": TsunamiCollector,
        "gdacs_global": GDACSCollector,
    }
    from app.collectors.asnr_nuclear import AsnrNuclearNoticesCollector
    from app.collectors.atmo_pollen import AtmoPollenCollector
    from app.collectors.madininair_sargassum import MadininairSargassumCollector

    classes.update(
        asnr_nuclear_notices=AsnrNuclearNoticesCollector, atmo_pollen=AtmoPollenCollector, madininair_sargassum=MadininairSargassumCollector
    )
    assert set(classes) == set(KEPT_MAX_AGE_S) and len(classes) == 22
    for cls in classes.values():
        KeptCodec.of(cls.kept_type if cls.kept_type is not None else kept_value_type(cls), cls.kept_state_type)
    assert SLFAvalancheCollector.kept_type is SLFKeptFeed  # its spatial index is built again, not written

    hours = {provider: age // HOUR for provider, age in KEPT_MAX_AGE_S.items()}
    assert {hours[p] for p in ("meteofrance_bra", "slf_avalanche", "euregio_avalanche", "nve_avalanche")} == {36}
    assert (hours["atmo_pollen"], hours["madininair_sargassum"], hours["asnr_nuclear_notices"]) == (48, 48, 7 * 24)
    assert {age for provider, age in hours.items() if age not in (36, 48, 7 * 24)} == {6}


def test_the_aggregator_keeps_the_answers_of_its_sources_in_its_own_database(tmp_path: Path) -> None:
    """All 22, those that need a key included (made by the aggregator when the instance has the key, given here)."""
    db = tmp_path / "vigie.db"
    api = make_service(
        db,
        knmi=KNMICollector("a key", http_client=unavailable_client()),
        meteofrance=MeteoFranceVigilanceCollector("a key", http_client=unavailable_client()),
        meteofrance_overseas_vigilance=MeteoFranceOverseasVigilanceCollector("a key", http_client=unavailable_client()),
        meteofrance_bra=MeteoFranceBRACollector("a key", http_client=unavailable_client()),
    )
    assert api.kept_answers is not None
    wired = {c.provider_id: c for c in api.get_all_collectors() if c.kept is not None}
    assert set(wired) == set(KEPT_MAX_AGE_S)
    assert all(c.kept is api.kept_answers and c.kept_max_age_s == KEPT_MAX_AGE_S[p] for p, c in wired.items())
    assert api.kept_answers.sizes() == {}  # the table exists once something is written; nothing is read at the start


def test_off_with_vigie_kept_answers_0(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_KEPT_ANSWERS", "0")
    api = make_service(tmp_path / "vigie.db")
    assert api.kept_answers is None and all(c.kept is None for c in api.get_all_collectors())


# ------------------------------------------------------------------------------------------------- what is written, and when


class Feed(BaseCollector[list[int]]):
    """A source that answers ``answer`` while ``up``, and fails else."""

    def __init__(self, db: Path, provider_id: str = "gdacs_global") -> None:
        super().__init__(provider_id=provider_id, name="a feed", domain="test", ttl_seconds=60, http_client=unavailable_client())
        self.answer = [1, 2, 3]
        self.up = True
        self.store = KeptAnswers(lambda: db)
        self.keep_answers(self.store, KEPT_MAX_AGE_S[provider_id])

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> list[int]:
        if not self.up:
            raise httpx.ConnectError("down")
        return list(self.answer)


@pytest.mark.asyncio
async def test_a_key_that_names_a_position_is_never_written(sim_clock: SimClock, tmp_path: Path) -> None:
    feed = Feed(tmp_path / "vigie.db")
    for key in ("48.85,2.35", "stations:-21.11, 55.53", "48,2", "aqi:-5,43.25", "point:48.0,2.0", "pt:0,0", "q?lat=48&lon=2", "global"):
        await feed.fetch_ex(cache_key=key)
    assert set(feed.store.sizes()) == {("gdacs_global", "global")}


def _france_nodes(step: float = 0.05) -> list[tuple[float, float]]:
    """The nodes of a grid of ``step`` degrees over metropolitan France and Corsica, as the API snaps a point to them."""
    lats = [round(41.30 + step * i, 4) for i in range(round((51.15 - 41.30) / step) + 1)]
    lons = [round(-5.20 + step * j, 4) for j in range(round((9.65 + 5.20) / step) + 1)]
    return [(lat, lon) for lat in lats for lon in lons]


def test_every_node_of_a_grid_written_by_coord_str_names_a_position_whole_degrees_too() -> None:
    nodes = _france_nodes()
    whole = [(lat, lon) for lat, lon in nodes if float(coord_str(lat)).is_integer() or float(coord_str(lon)).is_integer()]
    assert len(nodes) == 59004 and len(whole) == 5800  # one node in ten has a whole degree: ``coord_str(48.0)`` is ``48``
    missed = [(lat, lon) for lat, lon in nodes if not names_a_position(f"{coord_str(lat)},{coord_str(lon)}")]
    assert missed == []


@pytest.mark.parametrize("lat, lon", [(48.0, 2.0), (48.0, 2.35), (-21.0, 55.5), (0.0, 0.0), (-0.0, -5.0), (43.2964, 5.3698), (1e-05, -2.0)])
def test_every_way_the_code_writes_a_position_in_a_key_names_one(lat: float, lon: float) -> None:
    ways = {
        "coord_str": (coord_str(lat), coord_str(lon)),
        "2 decimals": (f"{lat:.2f}", f"{lon:.2f}"),
        "4 decimals": (f"{lat:.4f}", f"{lon:.4f}"),
        "repr": (f"{lat}", f"{lon}"),
        "whole": (str(int(lat)), str(int(lon))),
    }
    for way, (a, b) in ways.items():
        # the shapes of the keys the collectors build (``grep -rn 'coord_str(' app/``), and a position named in a query
        keys = [
            f"{a},{b}",
            f"{a}, {b}",
            f"aqi:{a},{b}",
            f"climate:{a},{b}:12-20:06:2025",
            f"metno:{a},{b}@1200m:3600",
            f"om-hourly-arome:{a},{b}@850m",
            f"stations:{a},{b}",
            f"point:{a},{b}",
            f"lat={a}&lon={b}",
            f"latitude={a}",
            f"lng={b}",
        ]
        assert [key for key in keys if not names_a_position(key)] == [], way


def test_no_key_of_a_source_whose_answers_are_kept_is_taken_for_a_position() -> None:
    """The keys the kept sources read under (``fetch``/``fetch_ex`` of each): all of them are written."""
    keys = ["global", "status", "flow", "feed", "warnings", "alerts", "france", "martinique"]
    keys += [f"massif:{code}" for code in range(1, 100)]
    keys += [f"atom:{country}" for country in METEOALARM_FEEDS]
    keys += sorted({territory.feed for territory in OVERSEAS_TERRITORIES})
    assert [key for key in keys if names_a_position(key)] == []


@pytest.mark.asyncio
async def test_an_answer_that_did_not_change_is_not_written_again_only_the_time_of_its_read_at_most_every_15_minutes(
    sim_clock: SimClock, tmp_path: Path
) -> None:
    db = tmp_path / "vigie.db"
    feed = Feed(db)
    written_at = int(clock.wall())
    await feed.fetch()

    def read_utc() -> int:
        row = feed.store.read("gdacs_global", "global")
        assert row is not None
        return row.read_utc

    sim_clock.advance(61)
    await feed.fetch()  # the same answer, one minute later: nothing written
    assert read_utc() == written_at
    sim_clock.advance(TOUCH_EVERY_S)
    await feed.fetch()  # the same answer, 15 minutes after the write: only its time moves
    assert read_utc() == int(clock.wall())

    feed.answer = [4]
    sim_clock.advance(61)
    await feed.fetch()  # a new answer: written at once
    copy = KeptCodec.of(list[int]).decode(feed.store.read("gdacs_global", "global").blob)  # type: ignore[union-attr]
    assert copy == ([4], None) and read_utc() == int(clock.wall())


@pytest.mark.asyncio
async def test_a_copy_read_back_is_always_stale_even_a_minute_old(sim_clock: SimClock, tmp_path: Path) -> None:
    db = tmp_path / "vigie.db"
    await Feed(db).fetch()
    sim_clock.advance(60)
    restarted = Feed(db)
    restarted.up = False
    fetched = await restarted.fetch_ex()
    assert (fetched.value, fetched.stale, fetched.restored) == ([1, 2, 3], True, True)
    assert restarted.cached_age_s() == 60 and restarted._cache == {}


def test_an_answer_too_big_or_past_the_size_of_the_table_is_not_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = KeptAnswers(lambda: tmp_path / "vigie.db")
    assert store.write("dwd_cap", "status", 1, "s", b"x" * (ROW_MAX_BYTES + 1)) == "too_big"
    monkeypatch.setattr(kept_module, "TABLE_MAX_BYTES", 100)
    assert store.write("dwd_cap", "status", 1, "s", b"x" * 60) == "written"
    assert store.write("knmi_warnings", "warnings", 1, "s", b"x" * 60) == "table_full"
    assert store.write("dwd_cap", "status", 2, "s", b"y" * 90) == "written"  # a row replaced counts for its new size only
    assert store.sizes() == {("dwd_cap", "status"): 90}
    assert KeptAnswers(lambda: None).write("dwd_cap", "status", 1, "s", b"x") == "no_database"


def _rows_of_an_older_version(db: Path) -> None:
    """The table as a version that kept more sources left it: two rows of a source no longer kept (80 bytes), one of a source of
    the list whose collector this instance does not have (no key), one of a source it has."""
    store = KeptAnswers(lambda: db)
    assert store.write("dwd_cap", "status", 1, "s", b"d" * 10) == "written"
    assert store.write("knmi_warnings", "warnings", 1, "s", b"k" * 10) == "written"
    with sqlite3.connect(db) as conn:
        conn.executemany(
            "INSERT INTO collector_kept (provider_id, cache_key, read_utc, schema, value) VALUES (?, ?, ?, ?, ?)",
            [("a_retired_source", "status", 1, "s", b"r" * 40), ("a_retired_source", "zone:7", 1, "s", b"r" * 40)],
        )
    conn.close()


def test_the_rows_of_a_source_no_longer_kept_are_dropped_when_a_process_opens_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing reads them again, and they took the room of the others: a source of the list keeps its row, even one this instance
    has no collector for."""
    db = tmp_path / "vigie.db"
    _rows_of_an_older_version(db)
    monkeypatch.setattr(kept_module, "TABLE_MAX_BYTES", 120)  # full with the rows of the source no longer kept
    restarted = KeptAnswers(lambda: db)
    assert restarted.write("gdacs_global", "global", 2, "s", b"g" * 60) == "written"
    assert restarted.sizes() == {("dwd_cap", "status"): 10, ("knmi_warnings", "warnings"): 10, ("gdacs_global", "global"): 60}


def test_the_aggregator_drops_the_rows_of_the_sources_no_longer_kept(tmp_path: Path) -> None:
    db = tmp_path / "vigie.db"
    _rows_of_an_older_version(db)
    api = make_service(db)
    assert api.kept_answers is not None
    assert set(api.kept_answers.sizes()) == {("dwd_cap", "status"), ("knmi_warnings", "warnings")}


@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["another type", "a field missing", "not zlib"])
async def test_a_row_that_cannot_be_read_whole_is_left_aside(damage: str, sim_clock: SimClock, tmp_path: Path) -> None:
    db = tmp_path / "vigie.db"
    await Feed(db).fetch()
    with sqlite3.connect(db) as conn:
        if damage == "another type":
            conn.execute("UPDATE collector_kept SET schema = 'list[str]'")
        elif damage == "a field missing":
            import json
            import zlib

            conn.execute("UPDATE collector_kept SET value = ?", (zlib.compress(json.dumps({"value": ["not a number"]}).encode()),))
        else:
            conn.execute("UPDATE collector_kept SET value = ?", (b"not zlib",))
    restarted = Feed(db)
    restarted.up = False
    with pytest.raises(CollectorUnavailableError):
        await restarted.fetch_ex()


@pytest.mark.asyncio
async def test_a_copy_gives_way_to_meteoalarm_served_stale_when_its_answer_is_more_recent(
    germany_read: tuple[Path, Any], upstream: Upstream, sim_clock: SimClock
) -> None:
    """R12: MeteoAlarm answered after the restart, then failed once: its own answer, 6 minutes old, is more recent than the copy of
    the DWD kept before the restart, 5 hours old. The newest answer is served, not the copy."""
    db, _ = germany_read
    sim_clock.advance(5 * HOUR)
    service = started(upstream, db)
    upstream.feeds["germany"] = renewed("germany", clock.wall())  # MeteoAlarm answers
    first = await service.for_country("DE")
    assert statuses(first) == [("dwd", "unavailable"), ("meteoalarm", "ok")]

    upstream.feeds["germany"] = 503  # and fails once its answer (3 minutes) has expired: it serves that answer stale
    sim_clock.advance(360)
    after = await service.for_country("DE")
    assert [(c.source, c.status, c.fetched_age_s) for c in after.coverage] == [("dwd", "unavailable", 5 * HOUR + 360), ("meteoalarm", "stale", 360)]
    assert [v.id for v in after.vigilances] == [v.id for v in first.vigilances]


@pytest.mark.asyncio
async def test_a_storm_read_back_never_wins_over_gdacs_read_now_and_its_forecast_goes_with_the_copy(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R12: the NHC's storm read back after a restart, 5 hours old, against GDACS's report of now; past the 6 hours of the copy the
    storm and its forecast held apart go too (``hazards_with_forecast``)."""
    db = tmp_path / "vigie.db"
    await make_service(db, nhc=nhc_for(NHCServer())).nhc.fetch()
    sim_clock.advance(5 * HOUR)
    restarted = make_service(db, nhc=NHCCollector(http_client=unavailable_client()))
    monkeypatch.setattr(restarted.gdacs, "fetch", AsyncMock(return_value=[gdacs_storm("ISAIAS-26")]))
    reading = await restarted.collect_hazards_reading()
    storm = next(h for h in reading.hazards if h.id == "nhc_al092026")
    assert sorted(storm.sources) == ["GDACS", "NHC"]
    assert (storm.lat, storm.lon, storm.value_primary) == (37.5, -84.0, 194.4)  # GDACS's of now, not the NHC's of 5 hours ago
    assert [s.provider for s in reading.stale] == ["nhc_storms"] and restarted.hazards_with_forecast() == {"nhc_al092026"}

    sim_clock.advance(HOUR + 10)  # past the maximum age of the copy (6 hours)
    later = await restarted.collect_hazards_reading()
    assert [(h.id, h.sources) for h in later.hazards] == [("gdacs_tc_1001334", ["GDACS"])]
    assert restarted.nhc.last_state == NHCCollector(http_client=unavailable_client()).last_state
    assert restarted.hazards_with_forecast() == set()
