"""The ASNR's notices of incidents in the French nuclear installations (``GET /v1/nuclear/notices``, ADR 0079), on the feed recorded on 2026-12-01."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.collectors.asnr_nuclear import (
    FEED_URL,
    AsnrNuclearNoticesCollector,
    NoticeFeed,
    cache_lifetime_s,
    parse_feed,
    plain,
)
from app.main import aggregator
from app.models.nuclear import NuclearNotices
from app.services.nuclear_notices import MAX_RADIUS_KM, build_response, query_notices
from app.services.nuclear_sites import find_site, ines_level, normalize, site_by_id, sites
from tests.conftest import World
from tests.helpers import SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "asnr"
FEED = (FIXTURES / "avis-incidents-INB.xml").read_bytes()
LAST_MODIFIED = "Mon, 30 Nov 2026 16:28:05 GMT"
CACHE_CONTROL = "public, s-maxage=600, stale-while-revalidate=300, stale-if-error=300"
AFTER_THE_FEED = 1_796_100_000 - SimClock.EPOCH  # 2026-12-01 05:20 UTC on the simulated clock
CATTENOM = (49.4160, 6.2183)


class AsnrHost:
    """The recorded ASNR host: the status it gives and every request it received."""

    def __init__(self, status: int = 200, body: bytes = FEED) -> None:
        self.status, self.body = status, body
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, text="down")
        if request.headers.get("If-Modified-Since") == LAST_MODIFIED:
            return httpx.Response(304, headers={"cache-control": CACHE_CONTROL})
        return httpx.Response(200, content=self.body, headers={"Last-Modified": LAST_MODIFIED, "cache-control": CACHE_CONTROL})


def collector(host: AsnrHost) -> AsnrNuclearNoticesCollector:
    return AsnrNuclearNoticesCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(host)))


def recorded() -> NoticeFeed:
    return parse_feed(FEED)


# --- the feed ---------------------------------------------------------------------------------------------------------------------------


def test_the_feed_keeps_the_asnr_words() -> None:
    feed = recorded()
    assert len(feed.notices) == 50 and feed.published_utc == 1_796_056_085  # Mon, 30 Nov 2026 17:28:05 +0100
    first = feed.notices[0]
    assert first.title == "Fuite de gazole sur une pompe à carburant avec atteinte de la nappe phréatique"
    assert first.description is not None and first.description.startswith("Le 15 octobre 2026, l’exploitant de la centrale nucléaire en cours")
    assert first.url.endswith("/avis-d-incident-des-installations-nucleaires/fuite-de-gazole-sur-une-pompe-a-carburant-avec-atteinte-de-la-nappe-phreatique")
    assert first.id == "2fa9d791dda75327d24fb65e82d7fc72" and first.published_utc == 1_796_056_085
    dates = [notice.published_utc for notice in feed.notices]
    assert dates == sorted(dates, reverse=True) and None not in dates  # newest first, every item dated


def test_an_item_without_a_title_or_a_link_is_skipped_and_a_page_that_is_not_a_feed_raises() -> None:
    xml = b"<rss><channel><item><title>T</title></item><item><title>A</title><link>https://x</link></item></channel></rss>"
    assert [notice.title for notice in parse_feed(xml).notices] == ["A"]
    with pytest.raises(ValueError):
        parse_feed(b"<html><body>maintenance</body></html>")


def test_tags_and_entities_are_removed_from_the_words() -> None:
    assert plain("<p>Le 3&nbsp;novembre, <b>EDF</b> a déclaré &amp; classé</p>") == "Le 3 novembre, EDF a déclaré & classé"


def test_the_cache_lifetime_is_what_the_server_says_within_bounds() -> None:
    assert cache_lifetime_s(CACHE_CONTROL) == 600
    assert cache_lifetime_s("public, max-age=1800") == 1800
    assert cache_lifetime_s("public, s-maxage=30") == 600  # never asked more than every 10 minutes
    assert cache_lifetime_s("public, s-maxage=86400") == 3600
    assert cache_lifetime_s(None) == 600 and cache_lifetime_s("no-store") == 600


@pytest.mark.asyncio
async def test_the_feed_is_asked_conditionally_and_a_304_keeps_the_notices(sim_clock: SimClock) -> None:
    host = AsnrHost()
    source = collector(host)
    first = (await source.fetch_feed()).value
    again = (await source.fetch_feed()).value  # within the 10 minutes: no request
    assert len(host.requests) == 1 and again is first
    assert "If-Modified-Since" not in host.requests[0].headers and str(host.requests[0].url) == FEED_URL
    sim_clock.advance(601)
    second = (await source.fetch_feed()).value
    assert len(host.requests) == 2 and host.requests[1].headers["If-Modified-Since"] == LAST_MODIFIED
    assert second is first  # the 304 kept the items
    sim_clock.advance(601)
    await source.fetch_feed()
    assert len(host.requests) == 3 and host.requests[2].headers["If-Modified-Since"] == LAST_MODIFIED  # the validator is kept across a 304


@pytest.mark.asyncio
async def test_a_304_to_a_request_that_was_not_conditional_is_a_failure(sim_clock: SimClock) -> None:
    answer = await query_notices(collector(AsnrHost(status=304)))
    assert answer.status == "unavailable" and answer.notices == []


@pytest.mark.asyncio
async def test_the_asnr_down_is_unavailable_and_a_copy_is_served_stale(sim_clock: SimClock) -> None:
    down = await query_notices(collector(AsnrHost(status=503)))
    assert down.status == "unavailable" and down.attribution.startswith("Source: ASNR")
    host = AsnrHost()
    source = collector(host)
    assert (await query_notices(source)).stale is False
    host.status = 503
    sim_clock.advance(700)
    kept = await query_notices(source)
    assert kept.status == "available" and kept.stale is True and len(kept.notices) == 50


# --- the site a text names --------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "site"),
    [
        ("l’exploitant de la centrale nucléaire de Cattenom a déclaré", "cattenom"),
        ("du réacteur 2 de la centrale nucléaire du Bugey", "bugey"),
        ("réacteur n° 1 et 2 de la centrale nucléaire de Chinon B", "chinon"),
        ("le site de Cadarache", "cadarache"),
        ("la centrale nucléaire de Saint-Laurent-des-Eaux", "saint-laurent"),
        ("CENTRALE NUCLEAIRE DE SAINT LAURENT DES EAUX", "saint-laurent"),  # no accent, no hyphen, capitals
        ("la centrale nucléaire de Flamanville (réacteur EPR)", "flamanville"),
        ("le réacteur EPR de Flamanville", "flamanville"),
        ("centrale nucléaire en cours de démantèlement de Fessenheim", "fessenheim"),
        ("le CEA à Saclay", "saclay"),
        ("l’institut Laue-Langevin (ILL)", "ill"),
        ("la centrale nucléaire de Cruas-Meysse", "cruas"),
        ("la centrale de Cruas", "cruas"),
        ("la centrale nucléaire de Saint-Alban-Saint-Maurice", "saint-alban"),
        ("de l'usine de La Hague", "la-hague"),
        ("le Centre de stockage de l’Aube", "csa"),
    ],
)
def test_a_site_is_found_by_the_name_the_text_writes(text: str, site: str) -> None:
    found = find_site(text)
    assert found is not None and found.id == site


def test_a_text_that_names_no_site_or_two_has_none() -> None:
    assert find_site("EDF a déclaré un événement significatif pour la sûreté du réacteur 1") is None
    assert find_site("La société Framatome a déclaré un événement significatif relatif à la gestion des déchets") is None
    assert find_site("Cattenom et Gravelines") is None  # two sites: never one of them at a guess
    same = find_site("Cattenom", "la centrale de Cattenom")
    assert same is not None and same.id == "cattenom"  # the same site twice is one site
    assert find_site(None, "") is None
    assert find_site("la prochinonaise") is None  # a name is found whole, not inside another word


def test_the_table_of_sites_is_complete_and_sourced() -> None:
    table = sites()
    assert len(table) == 29 and len({site.id for site in table}) == 29
    assert all(41 < site.lat < 52 and -5 < site.lon < 9 for site in table)  # metropolitan France
    assert all(site.aliases and site.position_source for site in table)
    assert site_by_id("fessenheim") is not None and site_by_id("nowhere") is None
    assert len([site for site in table if site.position_source.startswith("EDF")]) == 18  # the 18 sites of the reactors in operation
    for site in table:  # one name, one site
        for alias in site.aliases:
            found = find_site(alias)
            assert found is not None and found.id == site.id
    assert normalize("Saint-Laurent-des-Eaux, l’Épreuve") == " saint laurent des eaux l epreuve "


# --- the INES level a text states -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "level"),
    [
        ("EDF a reclassé au niveau 1 de l’échelle INES un événement significatif pour la sûreté", 1),
        ("a été classé au niveau 0 de l'échelle INES", 0),  # level 0 is a level the text states
        ("classé au niveau 2 de l’échelle internationale des événements nucléaires et radiologiques (INES)", 2),
        ("Cette déclaration a fait l’objet d’une mise à jour. Il a été reclassé au niveau 1 de l’échelle INES.", 1),
        ("Niveau 1 de l'échelle INES", 1),
        ("cet événement n’est pas classé sur l’échelle INES", None),  # not rated: not level 0
        ("événement hors échelle INES", None),
        ("un événement significatif pour la sûreté relatif au réacteur 1", None),
        ("la conduite à tenir de niveau 1 du plan d'urgence. L'échelle INES n'est pas utilisée ici", None),  # a « niveau » outside the INES sentence
        ("classé au niveau 0, puis reclassé au niveau 1 de l'échelle INES", None),  # two levels in one sentence: not resolved
        ("classé au niveau 9 de l'échelle INES", None),  # beyond the scale
    ],
)
def test_the_ines_level_is_read_only_when_the_text_states_one(text: str, level: int | None) -> None:
    assert ines_level(text) == level


def test_the_recorded_notices_give_their_site_and_their_level() -> None:
    feed = recorded()
    found = {n.title: (find_site(n.title, n.description), ines_level(n.title, n.description)) for n in feed.notices}
    assert len(found) == 50  # the titles are distinct
    assert sum(1 for site, _ in found.values() if site is not None) == 39
    assert sorted(level for _, level in found.values() if level is not None) == [1, 1, 1]
    site, level = found["Reclassement d’un évènement significatif pour la sûreté"]
    assert site is None and level == 1  # « EDF a reclassé au niveau 1 » names no site
    site, level = found["Non-respect des règles générales d’exploitation lors de manutentions du combustible"]
    assert site is not None and site.id == "cattenom" and level == 1
    assert found["Écart de gestion de déchets nucléaires"] == (None, None)  # Framatome: no site named
    site, level = found["Fuite de gazole sur une pompe à carburant avec atteinte de la nappe phréatique"]
    assert site is not None and site.id == "fessenheim" and level is None
    site, level = found["Distribution d’un faisceau de neutrons en présence d’un opérateur dans une aire expérimentale"]
    assert site is not None and site.id == "ill"
    expected = {"gravelines", "chooz", "nogent", "bugey", "blayais", "cattenom", "golfech", "tricastin", "chinon", "saclay", "fontenay-aux-roses"}
    assert expected <= {site.id for site, _ in found.values() if site is not None}


# --- the answer -------------------------------------------------------------------------------------------------------------------------


def test_the_answer_lists_every_notice_newest_first_with_what_vigie_derived(sim_clock: SimClock) -> None:
    answer = build_response(recorded())
    assert answer.status == "available" and len(answer.notices) == 50 and answer.lat is None and answer.unplaced is None
    dates = [n.published_utc or 0 for n in answer.notices]
    assert dates == sorted(dates, reverse=True)
    assert all(n.derived == ["site", "ines_level"] for n in answer.notices)
    assert sum(1 for n in answer.notices if n.site is None) == 11  # still listed, never placed at a guess
    assert all(n.site.distance_km is None for n in answer.notices if n.site)
    assert "not a danger to the public" in answer.note and "FR-Alert" in answer.note
    assert answer.attribution.startswith("Source: ASNR") and "Licence Ouverte 2.0" in answer.attribution


def test_a_position_keeps_the_notices_whose_site_is_within_the_radius(sim_clock: SimClock) -> None:
    near = build_response(recorded(), lat=CATTENOM[0], lon=CATTENOM[1], radius_km=10)
    assert {n.site.id for n in near.notices if n.site} == {"cattenom"} and len(near.notices) == 5
    assert all(n.site and n.site.distance_km is not None and n.site.distance_km < 1 for n in near.notices)
    assert near.radius_km == 10 and near.unplaced == 11  # the notices that name no site cannot be placed: counted, left out
    default = build_response(recorded(), lat=CATTENOM[0], lon=CATTENOM[1])
    assert default.radius_km == 100
    assert {n.site.id for n in default.notices if n.site} == {"cattenom"}  # Chooz is about 127 km away: not within 100
    wide = build_response(recorded(), lat=CATTENOM[0], lon=CATTENOM[1], radius_km=MAX_RADIUS_KM)
    distances = {n.site.id: n.site.distance_km for n in wide.notices if n.site}
    assert {"cattenom", "chooz", "nogent", "gravelines", "fessenheim"} <= set(distances) and "tricastin" not in distances
    assert distances["chooz"] == pytest.approx(127.1, abs=1) and distances["fessenheim"] == pytest.approx(195, abs=1)


def test_days_keeps_the_notices_published_in_the_last_days(sim_clock: SimClock) -> None:
    sim_clock.advance(AFTER_THE_FEED)  # the wall clock is 2026-12-01 05:20 UTC
    week = build_response(recorded(), days=15)
    assert week.days == 15 and 4 <= len(week.notices) <= 8
    assert min(n.published_utc or 0 for n in week.notices) >= 1_796_100_000 - 15 * 86_400
    assert len(build_response(recorded(), days=1).notices) == 1  # the notice of 2026-11-30 17:28
    assert len(build_response(recorded(), days=3650).notices) == 50
    combined = build_response(recorded(), days=20, lat=CATTENOM[0], lon=CATTENOM[1], radius_km=10)
    assert all(n.site and n.site.id == "cattenom" for n in combined.notices) and len(combined.notices) == 2  # the two of 2026-11-13


# --- the route --------------------------------------------------------------------------------------------------------------------------


@pytest.fixture()
def asnr_world(world: World, monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> World:
    monkeypatch.setattr(aggregator, "asnr_nuclear", collector(AsnrHost()))
    sim_clock.advance(AFTER_THE_FEED)
    return world


def test_the_route_answers_the_notices_and_says_what_is_ours(asnr_world: World) -> None:
    response = asnr_world.client.get("/v1/nuclear/notices")
    assert response.status_code == 200 and response.headers["cache-control"] == "public, max-age=600"
    answer = NuclearNotices.model_validate(response.json())
    assert answer.status == "available" and len(answer.notices) == 50
    item = next(n for n in answer.notices if n.site and n.site.id == "fessenheim")
    assert item.title.startswith("Fuite de gazole") and item.ines_level is None and item.derived == ["site", "ines_level"]
    assert item.site is not None and item.site.name == "Fessenheim" and item.site.lat == pytest.approx(47.9036, abs=1e-3)
    raw = response.json()["notices"][0]
    assert raw["ines_level"] is None and raw["site"]["distance_km"] is None  # null, not 0


def test_the_route_filters_by_position_radius_and_days(asnr_world: World) -> None:
    near = asnr_world.client.get("/v1/nuclear/notices", params={"lat": CATTENOM[0], "lon": CATTENOM[1], "radius_km": 10}).json()
    assert {n["site"]["id"] for n in near["notices"]} == {"cattenom"} and near["unplaced"] == 11 and near["radius_km"] == 10
    recent = asnr_world.client.get("/v1/nuclear/notices", params={"days": 1}).json()
    assert recent["days"] == 1 and len(recent["notices"]) == 1  # the notice of 2026-11-30


@pytest.mark.parametrize(
    "params",
    [
        {"lat": 49.4},  # a latitude without a longitude
        {"lon": 6.2},
        {"radius_km": 10},  # a radius without a position
        {"lat": 49.4, "lon": 6.2, "radius_km": 0},
        {"lat": 49.4, "lon": 6.2, "radius_km": MAX_RADIUS_KM + 1},
        {"days": 0},
        {"days": 4000},
        {"lat": 95, "lon": 6.2},
    ],
)
def test_the_route_refuses_what_it_cannot_answer(asnr_world: World, params: dict[str, float]) -> None:
    assert asnr_world.client.get("/v1/nuclear/notices", params=params).status_code == 422


def test_the_route_is_described_in_the_openapi_document_and_is_read_only(asnr_world: World) -> None:
    document = asnr_world.client.get("/openapi.json").json()
    operation = document["paths"]["/v1/nuclear/notices"]
    assert list(operation) == ["get"]  # nothing here changes anything: no admin token to ask
    description = operation["get"]["description"]
    for words in ("not a hazard", "never raises an alert", "FR-Alert", "never 0", "derived", "Licence Ouverte 2.0", "EDF's open data"):
        assert words in description
    assert {p["name"] for p in operation["get"]["parameters"]} == {"lat", "lon", "radius_km", "days"}
    schema = document["components"]["schemas"]["NuclearNotice"]["properties"]
    assert "worked out by Vigie" in schema["derived"]["description"] and "not level 0" in schema["ines_level"]["description"]


def test_the_collector_is_in_the_health_and_not_among_the_hazards(asnr_world: World) -> None:
    assert "asnr_nuclear_notices" in {health.provider_id for health in aggregator.get_providers_health()}
    assert "asnr_nuclear_notices" in {row["provider_id"] for row in asnr_world.client.get("/v1/health").json()["providers"]}
    hazards = asnr_world.client.get("/v1/geojson/hazards").text.lower()
    assert "asnr" not in hazards and "nuclear" not in hazards
