"""A bulletin whose end is missing or cannot be read does not stay in force for weeks."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors.avalanches import is_bulletin_active
from app.collectors.meteofrance_bra import MeteoFranceBRACollector, parse_bra_xml
from tests.helpers import SimClock, make_service

FIXTURE = (Path(__file__).parent / "fixtures" / "avalanches" / "meteofrance_bra_mont_blanc.xml").read_bytes()
WRITTEN = datetime(2026, 11, 16, 15, 0, tzinfo=timezone.utc)  # 16:00 in Paris
CHAMONIX = (45.9237, 6.8694)


def bulletin(end: bytes) -> bytes:
    damaged = re.sub(rb' DATEVALIDITE="[^"]*"', end, FIXTURE)
    assert damaged != FIXTURE
    return damaged


@pytest.mark.parametrize("end", [b"", b' DATEVALIDITE=""', b' DATEVALIDITE="tomorrow"'])
@pytest.mark.parametrize(("age", "active"), [(timedelta(hours=3), True), (timedelta(hours=23), True), (timedelta(days=2), False), (timedelta(days=41), False)])
def test_a_bulletin_without_an_end_holds_one_day(end: bytes, age: timedelta, active: bool) -> None:
    now = WRITTEN + age
    read = parse_bra_xml(bulletin(end), now)
    assert read is not None and read.valid_until is None
    assert is_bulletin_active(read, now) is active


def test_a_bulletin_with_no_date_at_all_is_not_said_in_force() -> None:
    read = parse_bra_xml(FIXTURE, WRITTEN)
    assert read is not None
    undated = read.model_copy(update={"valid_from": None, "valid_until": None, "publication_time": None})
    assert not is_bulletin_active(undated, WRITTEN)


def test_the_publication_stands_for_a_missing_start() -> None:
    read = parse_bra_xml(FIXTURE, WRITTEN)
    assert read is not None
    published = read.model_copy(update={"valid_from": None, "valid_until": None, "publication_time": WRITTEN})
    assert is_bulletin_active(published, WRITTEN + timedelta(hours=20))
    assert not is_bulletin_active(published, WRITTEN + timedelta(hours=25))


async def test_the_point_does_not_show_the_level_of_an_old_bulletin(tmp_path: Path, sim_clock: SimClock) -> None:
    sim_clock.now = (WRITTEN + timedelta(days=41)).timestamp() - SimClock.EPOCH
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=bulletin(b""))))
    service = make_service(tmp_path / "x.db", meteofrance_bra=MeteoFranceBRACollector("mf_bra_token_1234567890abcdef==", http_client=http))
    summary = await service.get_avalanche_safe(*CHAMONIX)
    assert summary is None or (summary.max_danger_level is None and summary.status != "active")
    answer = await service.get_avalanches(lat=CHAMONIX[0], lon=CHAMONIX[1])
    assert answer.max_danger_level is None and answer.bulletins == []
