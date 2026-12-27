"""Which bathing sites face the open sea (``exposure`` of ``GET /v1/sea/places``, ADR 0131), in the real file, and how it is built.

The serious mistake is a sheltered site called ``open``: it would be given the waves and the tide of the sea outside.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.sea_communes import CommuneBathing, NearBeach
from app.models.sea_places import Place
from app.services import beaches, sea_places
from app.services.geodesy import haversine_km
from tools import build_bathing_exposures as tool
from tools.build_beaches_ski_areas import CALM_ON_THE_PHOTOGRAPH as CALM_BEACHES


def beach(exposure: str | None, id: str = "beach-x") -> NearBeach:
    return NearBeach(id=id, name="x", lat=44, lon=-1, water="sea", exposure=exposure, distance_km=0.1)


# ------------------------------------------------------------------------------------------------------------------- the file


def by_ref() -> dict[str, Place]:
    return {e.place.ref: e.place for e in sea_places.entries() if e.place.type == "bathing"}


def test_the_file_speaks_of_bathing_sites_that_exist() -> None:
    known = {p.id for p in by_ref().values()}
    assert set(sea_places.exposures()) <= known
    assert set(sea_places.exposures().values()) == {"open", "sheltered"}
    assert all(e.place.exposure is None for e in sea_places.entries() if e.place.type != "bathing")


def test_the_sites_seen_in_calm_water_exist_and_have_no_answer() -> None:
    sites = by_ref()
    assert set(sites) >= tool.CALM_ON_THE_PHOTOGRAPH
    assert {sites[ref].exposure for ref in tool.CALM_ON_THE_PHOTOGRAPH} == {None}


@pytest.mark.parametrize(
    ("commune", "word", "expected"),
    [
        ("Le Tréport", "", {"open"}),
        ("Soorts-Hossegor", "lac marin", {"sheltered"}),
        ("Soorts-Hossegor", "graviere", {"open"}),
        ("Arès", "", {"sheltered"}),  # the bay of Arcachon
        ("Audenge", "", {"sheltered"}),
        ("Balaruc-les-Bains", "etang de thau", {"sheltered"}),
        ("Vitrolles", "", {"sheltered"}),  # the lagoon of Berre
        ("Vannes", "conleau", {"sheltered"}),  # the gulf of Morbihan
        ("La Bernerie-en-Retz", "plan d eau", {None}),  # a basin behind a dyke
        ("Ploubazlanec", "loguivy", {None}),  # the mouth of the Trieux, and the beach beside it
        ("Lanmodez", "pors guyon", {None}),
        ("La Barre-de-Monts", "fromentine", {None}),  # the strait of Noirmoutier
        ("Collioure", "saint vincent", {None}),  # behind the breakwater of the harbour
        ("Les Trois-Îlets", "anse a l ane", {None}),  # two sites of one beach, one answer
        ("Agde", "lagon", {None}),  # a basin of the marina, behind the beach
    ],
)
def test_the_hard_cases(commune: str, word: str, expected: set[str | None]) -> None:
    found = {p.exposure for p in by_ref().values() if p.commune == commune and word in sea_places.fold(p.name or "")}
    assert found == expected


# Where a site in calm water is a few steps from a beach that does face the sea: a pool on the beach of Saint-Quay-Portrieux.
ANOTHER_WATER = {("22325/805", "Plage du Châtelet")}


def test_a_beach_at_a_site_seen_in_calm_water_is_not_called_open() -> None:
    calm = [p for ref, p in by_ref().items() if ref in tool.CALM_ON_THE_PHOTOGRAPH]
    found = {
        (site.ref, e.beach.name)
        for site in calm
        for e in beaches.beach_entries()
        if e.beach.exposure == "open" and haversine_km(site.lat, site.lon, e.beach.lat, e.beach.lon) <= 0.1
    }
    assert found == ANOTHER_WATER


def test_a_site_at_the_bottom_of_a_horseshoe_bay_is_not_called_open() -> None:
    # the last place of its bay still `open` when the others, 460 m away, had been taken out
    assert by_ref()["29021/934"].name == "Garo" and by_ref()["29021/934"].exposure is None


def test_a_site_never_contradicts_the_beach_beside_it() -> None:
    calm = {e.beach.id for e in beaches.beach_entries() if f"{e.beach.source}:{e.beach.ref}" in CALM_BEACHES}
    sites = tool.every_site()
    assert len(sites) == len(by_ref())
    for site in sites:
        if site.beach and site.beach.exposure:
            assert site.place.exposure in (site.beach.exposure, None), site.place.id
        if site.beach and site.beach.id in calm:
            assert site.place.exposure is None, site.place.id


def test_the_routes_say_it_and_credit_the_coastline() -> None:
    client = TestClient(app)
    site = next(p for p in by_ref().values() if p.commune == "Le Tréport")
    one = client.get(f"/v1/sea/places/{site.id}").json()
    assert one["place"]["exposure"] == "open" and "exposure" in one["derived"] and "IGN" in one["attribution"]
    commune = client.get("/v1/sea/communes/76711").json()
    assert [b["place"]["exposure"] for b in commune["bathing"]] == ["open"] and "IGN" in commune["attribution"]


# --------------------------------------------------------------------------------------------------------------------- the tool


@pytest.mark.parametrize(
    ("own", "beside", "expected"),
    [
        ("open", None, "open"),
        ("sheltered", None, "sheltered"),
        (None, None, None),
        (None, beach("open"), "open"),
        (None, beach("sheltered"), "sheltered"),
        ("open", beach(None), "open"),
        ("open", beach("open"), "open"),
        ("open", beach("sheltered"), None),  # they contradict each other
        ("sheltered", beach("open"), None),
        ("open", beach(None, "beach-calm"), None),  # the beach was seen in calm water
    ],
)
def test_a_site_takes_the_answer_of_its_beach_else_its_own(
    own: str | None, beside: NearBeach | None, expected: str | None
) -> None:
    assert tool.site_exposure("40304/1", own, beside, {"beach-calm"}) == expected


def test_a_site_seen_in_calm_water_has_no_answer_whatever_the_rule_says() -> None:
    ref = next(iter(tool.CALM_ON_THE_PHOTOGRAPH))
    assert tool.site_exposure(ref, "open", beach("open"), set()) is None


def test_a_site_two_readers_saw_open_is_open_unless_the_rule_or_its_beach_says_otherwise() -> None:
    assert not tool.CALM_ON_THE_PHOTOGRAPH & tool.OPEN_ON_THE_PHOTOGRAPH
    assert {by_ref()[ref].exposure for ref in tool.OPEN_ON_THE_PHOTOGRAPH} == {"open"}
    ref = min(tool.OPEN_ON_THE_PHOTOGRAPH)
    assert tool.site_exposure(ref, None, None, set()) == "open"
    assert tool.site_exposure(ref, "sheltered", None, set()) == "sheltered"
    assert tool.site_exposure(ref, None, beach("sheltered"), set()) is None
    assert tool.site_exposure(ref, None, beach(None, "beach-calm"), {"beach-calm"}) is None


def test_a_new_open_site_waits_for_somebody_to_look_at_it() -> None:
    def site(id: str, beside: NearBeach | None) -> CommuneBathing:
        return CommuneBathing(
            place=Place(id=id, type="bathing", name=id, lat=44, lon=-1, source="qsb", ref=f"1/{id}"), beach=beside
        )

    sites = [site("new", None), site("known", None), site("by-its-beach", beach("open")), site("calm", None)]
    found = {"new": "open", "known": "open", "by-its-beach": "open", "calm": "sheltered"}
    assert [s.place.id for s in tool.not_seen_yet(sites, found, {"known": "open"})] == ["new"]
    listed = site("listed", None)
    listed.place.ref = min(tool.OPEN_ON_THE_PHOTOGRAPH)  # two readers have looked at it
    assert tool.not_seen_yet([listed], {"listed": "open"}, {}) == []
