"""Whether a beach by the sea faces the open sea (``tools/beach_exposure.py``), on a coast drawn for the test and in the catalogue. Nothing
here touches the network."""

from __future__ import annotations

from typing import Any, Optional

import pytest

from app.services import beaches
from tools import beach_exposure as tool
from tools import build_beaches_ski_areas as build

KM_LAT = 1 / tool.KM_PER_DEG
KM_LON = KM_LAT / 0.7071  # at 45 degrees


def ring(*points: tuple[float, float]) -> list[tuple[float, float]]:
    """A closed line from points in kilometres east and north of 45 N, 0.5 E."""
    return [(0.5 + x * KM_LON, 45.0 + y * KM_LAT) for x, y in [*points, points[0]]]


# A square island whose north shore is the line y = 0. At x = 10 a channel 0.4 km wide leads to a bay 8 km by 4; at x = -10 a lagoon the sea
# does not reach; at x = -20 a pool 100 m from the shore.
ISLAND = ring(
    (-35, 0), (9.8, 0), (9.8, -1), (6, -1), (6, -5), (14, -5), (14, -1), (10.2, -1), (10.2, 0), (35, 0), (35, -60), (-35, -60),
)  # fmt: skip
LAGOON = ring((-14, -1), (-6, -1), (-6, -5), (-14, -5))
POOL = ring((-20.3, -0.1), (-19.7, -0.1), (-19.7, -0.2), (-20.3, -0.2))
REEF = ring((-8, 1), (8, 1), (8, 1.1), (-8, 1.1))


def exposure(x: float, y: float, shore_km: float = tool.SHORE_KM, reefs: Any = ()) -> Optional[str]:
    at = (45.0 + y * KM_LAT, 0.5 + x * KM_LON, shore_km)
    return tool.exposures([at], [ISLAND, LAGOON, POOL], reefs, borders=(), others=[])[0]


def test_a_shore_before_the_open_sea_is_open_and_a_lagoon_or_a_closed_bay_is_sheltered() -> None:
    assert exposure(0, -0.05) == "open"
    assert exposure(-10, -4.95) == "sheltered"  # no water leads to the sea
    assert exposure(6.05, -3) == "sheltered"  # the sea comes in by the channel, the waves do not


def test_what_is_not_sure_has_no_answer() -> None:
    assert exposure(0, -0.5) is None  # its shore is too far
    assert exposure(0, -0.5, shore_km=2.0) == "open"
    assert exposure(-20, -0.25) is None  # the pool is the nearest shore, the open sea is 250 m away
    assert exposure(-20, -0.4) is None  # nor when the open sea is farther than a beach may be from its shore
    assert exposure(10, -4.95) is None  # in front of the channel: a few looks reach the sea


def notch(depth: float) -> list[tuple[float, float]]:
    """The island with a creek 1 km wide in its north shore, its beach at the bottom."""
    return ring((-35, 0), (-0.5, 0), (-0.5, -depth), (0.5, -depth), (0.5, 0), (35, 0), (35, -60), (-35, -60))


def test_a_creek_is_open_when_it_sees_enough_of_the_sea() -> None:
    def at_the_bottom(depth: float) -> Optional[str]:
        at = (45.0 - (depth + 0.05) * KM_LAT, 0.5, tool.SHORE_KM)
        return tool.exposures([at], [notch(depth)], borders=(), others=[])[0]

    assert at_the_bottom(1.13) == "open"  # 65 degrees
    assert at_the_bottom(1.8) is None  # 35 degrees


def test_a_reef_in_front_leaves_the_beach_without_an_answer() -> None:
    assert exposure(0, -0.05, reefs=[REEF]) is None
    assert exposure(-28, -0.05, reefs=[REEF]) == "open"  # far along the shore from it


def test_a_reef_near_the_shore_or_far_from_it_closes_the_sea_too() -> None:
    near = ring((-8, 0.2), (8, 0.2), (8, 0.25), (-8, 0.25))  # one does not look from beyond it
    assert exposure(0, -0.05, reefs=[near]) is None
    assert exposure(-28, -0.05, reefs=[near]) == "open"
    at_the_shore = ring((-8, 0.03), (8, 0.03), (8, 0.05), (-8, 0.05))
    assert exposure(0, -0.05, reefs=[at_the_shore]) is None
    wide_lagoon = ring((-15, 0.01), (-15, 12), (15, 12), (15, 0.01))[:-1]
    assert exposure(0, -0.05, reefs=[wide_lagoon]) is None


def test_the_reefs_are_read_from_ways_and_relations() -> None:
    line = [{"lat": 1.0, "lon": 2.0}, {"lat": 1.5, "lon": 2.5}]
    elements = [
        {"type": "way", "geometry": line},
        {"type": "relation", "members": [{"type": "way", "geometry": line}, {"type": "node", "lat": 1.0, "lon": 2.0}]},
        {"type": "node", "lat": 1.0, "lon": 2.0},
    ]
    assert tool.reef_lines(elements) == [[(2.0, 1.0), (2.5, 1.5)]] * 2


def test_the_build_writes_it_on_the_beaches_by_the_sea_that_have_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[Any] = []
    monkeypatch.setattr(
        build, "exposures", lambda places, coast, reefs: asked.append((places, coast)) or ["open", None]
    )
    found = [
        {"id": "a", "name": "A", "at": (45.0, 0.1), "water": "sea", "source": "osm", "ref": "relation/15787524"},
        {"id": "b", "name": "B", "at": (45.0, 0.2), "water": "inland", "source": "ign", "ref": "B"},
        {"id": "c", "name": "C", "at": (45.0, 0.3), "water": "sea", "source": "ign", "ref": "C"},
    ]
    build.set_exposures(found, [[(45.0, 0.1), (45.0, 0.2)]], [])
    # the beach whose shore is known to be farther is looked at from farther; the coast is given longitude first
    assert asked == [([(45.0, 0.1, build.FARTHER_SHORE_KM), (45.0, 0.3, tool.SHORE_KM)], [[(0.1, 45.0), (0.2, 45.0)]])]
    assert [build.beach_record(b).get("exposure", "none") for b in found] == ["open", "none", "none"]


def test_a_beach_seen_calm_on_the_photographs_has_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "exposures", lambda places, coast, reefs: ["open"] * len(places))
    source, ref = min(build.CALM_ON_THE_PHOTOGRAPH).split(":")
    found = [{"at": (45.0, 0.1), "water": "sea", "source": source, "ref": r} for r in (ref, "another")]
    build.set_exposures(found, [], [])
    assert [b.get("exposure") for b in found] == [None, "open"]


def test_a_beach_two_readers_saw_open_is_open_when_the_rule_says_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    source, ref = min(build.OPEN_ON_THE_PHOTOGRAPH).split(":")
    for rule, expected in ((None, ["open", None]), ("sheltered", ["sheltered", "sheltered"])):
        monkeypatch.setattr(build, "exposures", lambda places, coast, reefs, rule=rule: [rule] * len(places))
        found = [{"at": (45.0, 0.1), "water": "sea", "source": source, "ref": r} for r in (ref, "another")]
        build.set_exposures(found, [], [])
        assert [b.get("exposure") for b in found] == expected


def _of(name: str, box: tuple[float, float, float, float]) -> set[Optional[str]]:
    south, west, north, east = box
    found = [e.beach for e in beaches.beach_entries() if e.beach.name == name]
    return {b.exposure for b in found if south < b.lat < north and west < b.lon < east}


def test_the_catalogue_tells_the_marine_lakes_and_the_closed_bays_from_the_ocean() -> None:
    hossegor = (43.6, -1.5, 43.7, -1.4)
    assert _of("Plage de la Gravière", hossegor) == {"open"}
    assert _of("Plage du Rey", hossegor) == _of("Plage du Parc", hossegor) == {"sheltered"}
    arcachon = (44.55, -1.27, 44.8, -1.0)
    assert _of("Plage du Truc Vert", arcachon) == {"open"}
    assert _of("Plage d'Eyrac", arcachon) == {"sheltered"}
    assert _of("Plage du Moulin Blanc", (48.3, -4.6, 48.5, -4.3)) == {"sheltered"}  # Brest
    assert _of("Plage de Conleau", (47.5, -2.9, 47.7, -2.7)) == {"sheltered"}  # the gulf of Morbihan
    assert _of("le Ranquet", (43.4, 4.9, 43.6, 5.3)) == {"sheltered"}  # the lagoon of Berre


def test_a_beach_behind_a_reef_is_not_told_open_in_the_catalogue() -> None:
    assert _of("Plage de Saint-Pierre", (-21.4, 55.4, -21.3, 55.5)) == {None}  # La Réunion, a reef near the shore
    assert _of("Plage de Sainte-Anne", (16.2, -61.4, 16.3, -61.3)) == {None}  # Guadeloupe
    mayotte = [e.beach for e in beaches.beach_entries() if e.beach.lat < 0 and e.beach.lon < 46]
    assert mayotte and {b.exposure for b in mayotte} == {None}  # its barrier is far from the shore
    assert _of("Plage de Grand Cul-de-Sac", (17.8, -62.9, 18.0, -62.7)) == {None}  # a reef OpenStreetMap does not have
    assert _of("Plage de Boucan-Canot", (-21.1, 55.1, -21.0, 55.3)) == {"open"}
    # seen on the photographs of 2026-12-27: the bottom of the bay of the Mont-Saint-Michel, and between two breakwaters of Marseille
    assert _of("Plage de Saint-Michel", (48.7, -1.6, 48.8, -1.5)) == {None}
    assert _of("Plage Borély", (43.2, 5.3, 43.3, 5.4)) == {None}


def test_the_beaches_seen_calm_on_the_photographs_are_in_the_catalogue_without_an_answer() -> None:
    seen = {
        f"{e.beach.source}:{e.beach.ref}": e.beach for e in beaches.beach_entries() if e.beach.country == beaches.FRANCE
    }
    assert {seen[key].exposure for key in build.CALM_ON_THE_PHOTOGRAPH} == {None}
    assert {seen[key].exposure for key in build.OPEN_ON_THE_PHOTOGRAPH} == {"open"}
    assert not build.CALM_ON_THE_PHOTOGRAPH & build.OPEN_ON_THE_PHOTOGRAPH


def test_only_a_beach_of_france_by_the_sea_has_an_exposure_and_most_do() -> None:
    every = [entry.beach for entry in beaches.beach_entries()]
    told = [beach for beach in every if beach.exposure is not None]
    assert all(beach.water == "sea" and beach.country == beaches.FRANCE for beach in told)
    sea = sum(beach.water == "sea" and beach.country == beaches.FRANCE for beach in every)
    assert 0.55 < len(told) / sea < 1
