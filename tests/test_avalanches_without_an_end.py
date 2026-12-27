"""A bulletin whose end is missing or cannot be read does not stay in force for weeks."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.avalanches import (
    EuregioAvalancheCollector,
    SLFAvalancheCollector,
    is_bulletin_active,
    parse_euregio_json,
    parse_slf_geojson,
    refresh_expiry_flags,
)
from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_bra import MeteoFranceBRACollector, parse_bra_xml
from tests.helpers import SimClock, make_service

FIXTURES = Path(__file__).parent / "fixtures" / "avalanches"
FIXTURE = (FIXTURES / "meteofrance_bra_mont_blanc.xml").read_bytes()
WRITTEN = datetime(2026, 11, 16, 15, 0, tzinfo=timezone.utc)  # 16:00 in Paris
CHAMONIX = (45.9237, 6.8694)


def bulletin(end: bytes) -> bytes:
    """The bulletin with its two dates of end (the same) replaced."""
    damaged = re.sub(rb' DATEVALIDITE="[^"]*"', end, re.sub(rb' DATEECHEANCE="[^"]*"', b"", FIXTURE))
    assert damaged != FIXTURE
    return damaged


@pytest.mark.parametrize("end", [b"", b' DATEVALIDITE=""', b' DATEVALIDITE="tomorrow"'])
@pytest.mark.parametrize(("age", "active"), [(timedelta(hours=3), True), (timedelta(hours=26), True), (timedelta(days=2), False), (timedelta(days=41), False)])
def test_a_bulletin_without_an_end_holds_one_day(end: bytes, age: timedelta, active: bool) -> None:
    now = WRITTEN + age
    read = parse_bra_xml(bulletin(end), now)
    assert read is not None and read.valid_until is None
    assert is_bulletin_active(read, now) is active
    assert [b.is_expired for b in refresh_expiry_flags([read], now)] == [not active]


def test_the_other_date_of_end_of_a_bra_stands_for_a_missing_one() -> None:
    read = parse_bra_xml(re.sub(rb' DATEVALIDITE="[^"]*"', b"", FIXTURE), WRITTEN)
    assert read is not None and read.valid_until == datetime(2026, 11, 17, 17, 0, tzinfo=timezone.utc)


def test_a_bra_whose_date_cannot_be_read_is_refused_and_not_no_bulletin() -> None:
    with pytest.raises(ValueError, match="date"):
        parse_bra_xml(re.sub(rb' DATEBULLETIN="[^"]*"', b' DATEBULLETIN="16/11/2026"', FIXTURE), WRITTEN)


@pytest.mark.parametrize("attribute", [b"DATEBULLETIN", b"ID"])
def test_a_bra_with_a_danger_and_no_date_or_no_massif_is_not_no_bulletin(attribute: bytes) -> None:
    damaged = re.sub(rb"(<BULLETINS_NEIGE_AVALANCHE[^>]*?) " + attribute + rb'="[^"]*"', rb"\1", FIXTURE, count=1)
    assert damaged != FIXTURE
    with pytest.raises(ValueError, match="no massif code or no date"):
        parse_bra_xml(damaged, WRITTEN)


def undated(props: dict[str, Any]) -> None:
    props["validTime"], props["publicationTime"] = {}, None


def test_a_caaml_answer_with_no_date_at_all_is_refused() -> None:
    """Its levels could be of any day, and leaving them out would read "no bulletin in force"."""
    slf = json.loads((FIXTURES / "slf_caaml_en.geojson").read_text(encoding="utf-8"))
    euregio = json.loads((FIXTURES / "euregio_winter_caaml_en.json").read_text(encoding="utf-8"))
    for props in [f["properties"] for f in slf["features"]] + euregio["bulletins"]:
        undated(props)
    with pytest.raises(ValueError, match="no bulletin has a date"):
        parse_slf_geojson(slf, WRITTEN)
    with pytest.raises(ValueError, match="no bulletin has a date"):
        parse_euregio_json(euregio, WRITTEN)


def test_one_undated_bulletin_holds_as_long_as_its_neighbours() -> None:
    slf = json.loads((FIXTURES / "slf_caaml_en.geojson").read_text(encoding="utf-8"))
    whole = parse_slf_geojson(slf, WRITTEN)
    count, ends = len(whole.features), [f.bulletin.valid_until for f in whole.features if f.bulletin.valid_until is not None]
    undated(slf["features"][0]["properties"])
    in_time, late = min(ends) - timedelta(hours=1), max(ends) + timedelta(days=41)
    read = [f.bulletin for f in parse_slf_geojson(slf, in_time).features]
    assert len(read) == count > 1 and is_bulletin_active(read[0], in_time)
    assert not any(is_bulletin_active(f.bulletin, late) for f in parse_slf_geojson(slf, late).features)


def test_one_undated_bulletin_of_the_euregio_ends_with_its_neighbours_while_the_source_is_down() -> None:
    euregio = json.loads((FIXTURES / "euregio_winter_caaml_en.json").read_text(encoding="utf-8"))
    ends = [b.valid_until for b in parse_euregio_json(euregio, WRITTEN).bulletins if b.valid_until is not None]
    undated(euregio["bulletins"][0])
    held = parse_euregio_json(euregio, min(ends) - timedelta(hours=1))  # one good read, held while the source is down
    region = held.bulletins[0].regions[0].region_id
    assert [is_bulletin_active(b, min(ends) - timedelta(hours=1)) for b in held.match_regions([region])] == [True]
    late = max(ends) + timedelta(hours=1)
    assert not any(is_bulletin_active(b, late) for b in held.match_regions([region]))
    assert all(b.is_expired for b in refresh_expiry_flags(held.match_regions([region]), late))
    assert "held_until" not in held.bulletins[0].model_dump_json()


@pytest.mark.parametrize("source", ["slf", "euregio"])
async def test_an_answer_with_an_undated_bulletin_is_kept_for_a_restart_with_its_limit(source: str, sim_clock: SimClock) -> None:
    sim_clock.now = WRITTEN.timestamp() - SimClock.EPOCH
    name = {"slf": "slf_caaml_en.geojson", "euregio": "euregio_winter_caaml_en.json"}[source]
    payload = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    undated(payload["features"][0]["properties"] if source == "slf" else payload["bulletins"][0])
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))
    collector = SLFAvalancheCollector(http_client=client) if source == "slf" else EuregioAvalancheCollector(http_client=client)
    feed = (await collector.fetch_feed()).value
    first = feed.features[0].bulletin if source == "slf" else feed.bulletins[0]
    assert first.held_until is not None  # ``_answers_kept_whole`` (conftest) checks that the answer read here can be kept with it


def test_the_publication_stands_for_a_missing_start() -> None:
    read = parse_bra_xml(FIXTURE, WRITTEN)
    assert read is not None
    published = read.model_copy(update={"valid_from": None, "valid_until": None, "publication_time": WRITTEN})
    assert is_bulletin_active(published, WRITTEN + timedelta(hours=20))
    assert not is_bulletin_active(published, WRITTEN + timedelta(hours=27))


async def test_the_point_does_not_show_the_level_of_an_old_bulletin(tmp_path: Path, sim_clock: SimClock) -> None:
    sim_clock.now = (WRITTEN + timedelta(days=41)).timestamp() - SimClock.EPOCH
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=bulletin(b""))))
    service = make_service(tmp_path / "x.db", meteofrance_bra=MeteoFranceBRACollector("mf_bra_token_1234567890abcdef==", http_client=http))
    summary = await service.get_avalanche_safe(*CHAMONIX)
    assert summary is None or (summary.max_danger_level is None and summary.status != "active")
    answer = await service.get_avalanches(lat=CHAMONIX[0], lon=CHAMONIX[1])
    assert answer.max_danger_level is None and answer.bulletins == []


async def test_a_massif_that_cannot_be_read_does_not_cut_the_others(sim_clock: SimClock) -> None:
    sim_clock.now = WRITTEN.timestamp() - SimClock.EPOCH
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["id-massif"])
        spoiled = re.sub(rb' DATEBULLETIN="[^"]*"', b' DATEBULLETIN="16/11/2026"', FIXTURE)
        return httpx.Response(200, content=spoiled if asked[-1] == "3" else FIXTURE)

    collector = MeteoFranceBRACollector("mf_bra_token_1234567890abcdef==", http_client=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    for _ in range(30):  # half an hour, asked every minute
        with pytest.raises(CollectorUnavailableError, match="(?i)read"):
            await collector.fetch_massif(3)
        sim_clock.advance(60)
    assert asked.count("3") == 2
    assert (await collector.fetch_massif(10)).value.bulletin is not None


async def test_the_bulletin_held_serves_while_the_new_one_cannot_be_read(sim_clock: SimClock) -> None:
    sim_clock.now = WRITTEN.timestamp() - SimClock.EPOCH
    content = [FIXTURE]
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=content[0])))
    collector = MeteoFranceBRACollector("mf_bra_token_1234567890abcdef==", http_client=http)
    first = (await collector.fetch_massif(3)).value.bulletin
    content[0] = re.sub(rb' DATEBULLETIN="[^"]*"', b"", FIXTURE)
    sim_clock.advance(3600)
    for _ in range(3):
        held = await collector.fetch_massif(3)
        assert held.stale and held.value.bulletin == first


def test_an_empty_shell_without_a_danger_is_no_bulletin() -> None:
    shell = b'<BULLETINS_NEIGE_AVALANCHE ID="3"><CARTOUCHERISQUE><RISQUE RISQUEMAXI="" RISQUE1=""/></CARTOUCHERISQUE></BULLETINS_NEIGE_AVALANCHE>'
    assert parse_bra_xml(shell, WRITTEN) is None
    with pytest.raises(ValueError, match="no date"):  # its levels by altitude are lost, not the one of the massif
        parse_bra_xml(shell.replace(b'RISQUEMAXI=""', b'RISQUEMAXI="3" ALTITUDE="2000"'), WRITTEN)
