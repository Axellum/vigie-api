"""The gases of the stranded sargassum in Martinique (Madininair, ``GET /v1/sargassum/gases``), ADR 0060; the recorded bulletin of 2026-11-28 in
``tests/fixtures/madininair_sargassum``."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.madininair_sargassum import MadininairSargassumCollector, level_of, martinique_day, parse_bulletin
from app.services.sargassum import query_sargassum_gases
from tests.helpers import Provider, SimClock

BULLETIN = (Path(__file__).parent / "fixtures" / "madininair_sargassum" / "bulletin_public_2026-11-28.json").read_bytes()
LE_ROBERT = (14.6773, -60.9406)
SAINTE_ANNE = (14.4405, -60.8798)
POINTE_A_PITRE = (16.2411, -61.5331)
CASTRIES = (14.0101, -60.9875)  # Saint Lucia
# 2026-11-29 at 10:50 in Martinique (14:50 UTC): the bulletin of the 29th is not out, the one of the 28th is the newest.
NOVEMBER_29_MORNING = datetime(2026, 11, 29, 14, 50, tzinfo=UTC).timestamp()


def _at(sim_clock: SimClock, epoch: float) -> None:
    sim_clock.now = epoch - SimClock.EPOCH


def _rows() -> list[dict[str, Any]]:
    return json.loads(BULLETIN)


def _bulletin_of(rows: list[dict[str, Any]], day: str) -> bytes:
    return json.dumps([{**row, "date": day} for row in rows]).encode()


def _api(days: dict[str, bytes], status: int = 200) -> Provider:
    """Madininair's API: the bulletin of each day given, ``[]`` for the others (before noon, or a day without one)."""

    def answer(request: httpx.Request) -> httpx.Response:
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, content=days.get(request.url.params["date_jour"], b"[]"))

    return Provider(answer=answer)


def test_the_bulletin_gives_each_site_its_two_gases() -> None:
    bulletin = parse_bulletin(BULLETIN, "2026-11-28")
    assert bulletin is not None and bulletin.date == "2026-11-28" and len(bulletin.sites) == 16
    four = next(site for site in bulletin.sites if site.site_id == 7)
    assert (four.name, four.network, four.commune_code, four.commune_name) == ("Four à Chaux - Le Robert", "fixe", "97222", "Le Robert")
    h2s = four.gases["H2S"]
    assert (h2s.ppm, h2s.shown, h2s.level, h2s.intensity, h2s.uptime_pct) == (0.43, "0.43", 3, "Moyen", 100)
    sainte_anne = next(site for site in bulletin.sites if site.site_id == 31)
    assert sainte_anne.gases["H2S"].shown == "<0.03" and sainte_anne.gases["H2S"].level == 1
    assert parse_bulletin(b"[]", "2026-11-29") is None


def test_the_levels_are_madininairs_words_and_a_new_word_is_refused() -> None:
    assert [level_of(w) for w in ("Très faible", "Faible", "Moyen", "Elevé", "Élevé", "Très élevé", None, "")] == [1, 2, 3, 4, 4, 5, None, None]
    with pytest.raises(ValueError):
        level_of("Extrême")
    rows = _rows()
    rows[0]["intensite"] = "Extrême"
    with pytest.raises(ValueError):
        parse_bulletin(json.dumps(rows).encode(), "2026-11-28")
    with pytest.raises(ValueError):
        parse_bulletin(b'{"detail": "Not Found"}', "2026-11-28")  # not a list
    with pytest.raises(ValueError):
        parse_bulletin(BULLETIN, "2026-11-27")  # rows of another day only


def test_the_day_of_martinique_is_four_hours_behind_utc() -> None:
    assert martinique_day(datetime(2026, 11, 29, 3, 59, tzinfo=UTC).timestamp()) == "2026-11-28"
    assert martinique_day(datetime(2026, 11, 29, 4, 0, tzinfo=UTC).timestamp()) == "2026-11-29"
    assert martinique_day(datetime(2026, 7, 14, 3, 0, tzinfo=UTC).timestamp()) == "2026-07-13"  # no summer time


@pytest.mark.asyncio
async def test_before_noon_the_bulletin_of_the_day_before_with_the_nearest_sites_first(sim_clock: SimClock) -> None:
    _at(sim_clock, NOVEMBER_29_MORNING)
    api = _api({"2026-11-28": BULLETIN})
    collector = MadininairSargassumCollector(http_client=api.client())
    answer = await query_sargassum_gases(collector, lat=LE_ROBERT[0], lon=LE_ROBERT[1])
    assert answer.status == "available" and answer.date == "2026-11-28" and len(answer.sites) == 16
    assert [r.url.params["date_jour"] for r in api.requests] == ["2026-11-29", "2026-11-28"]
    first = answer.sites[0]
    assert first.commune.code == "97222" and first.commune.distance_km is not None and first.commune.distance_km < 3
    distances = [site.commune.distance_km for site in answer.sites]
    assert all(d is not None for d in distances) and distances == sorted(distances)  # type: ignore[type-var]
    assert answer.sites[-1].commune.code in {"97226", "97206"}  # Sainte-Anne or Le Diamant, the farthest from Le Robert
    four = next(site for site in answer.sites if site.id == 7)
    assert four.h2s is not None and (four.h2s.ppm, four.h2s.level, four.h2s.label, four.h2s.intensity) == (0.43, 3, "medium", "Moyen")
    assert four.nh3 is not None and four.nh3.label == "very low"
    assert (answer.highest_level, answer.highest_label) == (3, "medium")
    assert "Madininair – Observatoire de la qualité de l'air en Martinique" in answer.attribution
    assert "sites.commune.distance_km" in answer.derived
    # Kept 30 minutes: the next question asks nothing.
    await query_sargassum_gases(collector, lat=SAINTE_ANNE[0], lon=SAINTE_ANNE[1])
    assert api.count == 2


@pytest.mark.asyncio
async def test_after_noon_the_bulletin_of_the_day_in_one_request(sim_clock: SimClock) -> None:
    _at(sim_clock, datetime(2026, 11, 29, 17, 0, tzinfo=UTC).timestamp())  # 13:00 in Martinique
    rows = _rows()
    for row in rows:
        if row["id_site"] == 31 and row["polluant"] == "H2S":
            row.update(moy24h=1.62, valeur=1.62, intensite="Elevé")
    api = _api({"2026-11-29": _bulletin_of(rows, "2026-11-29")})
    answer = await query_sargassum_gases(MadininairSargassumCollector(http_client=api.client()), lat=SAINTE_ANNE[0], lon=SAINTE_ANNE[1])
    assert answer.date == "2026-11-29" and api.count == 1
    assert answer.sites[0].id == 31 and answer.sites[0].h2s is not None and answer.sites[0].h2s.label == "high"
    assert (answer.highest_level, answer.highest_label) == (4, "high")


@pytest.mark.asyncio
async def test_outside_martinique_nothing_is_asked(sim_clock: SimClock) -> None:
    api = _api({"2026-11-28": BULLETIN})
    collector = MadininairSargassumCollector(http_client=api.client())
    for lat, lon in (POINTE_A_PITRE, CASTRIES, (48.857, 2.352), (4.9372, -52.3260)):  # Guadeloupe, Saint Lucia, Paris, Cayenne
        answer = await query_sargassum_gases(collector, lat=lat, lon=lon)
        assert answer.status == "outside_coverage" and answer.sites == []
    assert api.count == 0


@pytest.mark.asyncio
async def test_no_bulletin_or_an_error_is_unavailable(sim_clock: SimClock) -> None:
    _at(sim_clock, NOVEMBER_29_MORNING)
    for api in (_api({}), _api({}, status=503)):
        answer = await query_sargassum_gases(MadininairSargassumCollector(http_client=api.client()), lat=LE_ROBERT[0], lon=LE_ROBERT[1])
        assert answer.status == "unavailable" and answer.sites == [] and answer.date is None


def test_the_route(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    from fastapi.testclient import TestClient

    from app.main import aggregator, app

    _at(sim_clock, NOVEMBER_29_MORNING)
    monkeypatch.setattr(aggregator, "madininair_sargassum", MadininairSargassumCollector(http_client=_api({"2026-11-28": BULLETIN}).client()))
    client = TestClient(app)
    answer = client.get("/v1/sargassum/gases", params={"lat": LE_ROBERT[0], "lon": LE_ROBERT[1]})
    assert answer.status_code == 200 and answer.headers["cache-control"] == "public, max-age=1800"
    assert answer.json()["status"] == "available" and len(answer.json()["sites"]) == 16
    away = client.get("/v1/sargassum/gases", params={"lat": 48.857, "lon": 2.352})
    assert away.json()["status"] == "outside_coverage" and away.headers["cache-control"] == "public, max-age=300"
