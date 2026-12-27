"""Where the tide holds without the waves (``tools/build_tide_reach.py``, ADR 0139). Nothing here touches the network."""

from __future__ import annotations

import json
from typing import Any, Optional

import pytest
from shapely.geometry import LineString, box
from shapely.strtree import STRtree

from app.services import beach_tides, beaches, sea_places
from tools import build_tide_reach as reach
from tools.beach_exposure import KM_PER_DEG, _Sea

# A coast that runs north to south at 0.5 degree east, near the equator: a kilometre is the same to the east and to the north.
KM = 1 / KM_PER_DEG
COAST = 0.5
MIDDLE = 0.5


def _way(*land: Any, x_km: float, y_km: float = 0.0) -> Optional[float]:
    """The way from a point ``x_km`` east of the coast; the land is the mainland and the shapes given."""
    mainland = box(COAST, -3, 5, 4)
    for shape in land:
        mainland = shape(mainland)
    sea = _Sea((0, 0), STRtree([p for p in getattr(mainland, "geoms", [mainland])]), [], [])
    return reach.way_to_the_sea(sea, MIDDLE + y_km * KM, COAST + x_km * KM)


def _dug(west: float, south: float, east: float, north: float) -> Any:
    """Water dug in the land, in kilometres from the middle of the coast."""
    return lambda land: land.difference(
        box(COAST + west * KM, MIDDLE + south * KM, COAST + east * KM, MIDDLE + north * KM)
    )


def _built(west: float, south: float, east: float, north: float) -> Any:
    return lambda land: land.union(
        box(COAST + west * KM, MIDDLE + south * KM, COAST + east * KM, MIDDLE + north * KM)
    )


def test_a_beach_of_the_coast_and_one_behind_a_breakwater_have_the_tide() -> None:
    assert _way(x_km=0.02) == pytest.approx(0.2, abs=0.1)
    # A breakwater of 800 m, 500 m from the beach: the sea goes round it.
    assert _way(_built(-0.6, -0.4, -0.5, 0.4), x_km=0.02) is not None


def test_a_wide_bay_has_the_tide_and_a_narrow_mouth_has_not() -> None:
    assert _way(_dug(-0.1, -0.5, 1.0, 0.5), x_km=1.02) == pytest.approx(1.0, abs=0.4)
    # The same water behind a mouth of 200 m.
    narrow = (_dug(0.3, -0.5, 1.0, 0.5), _dug(-0.1, -0.1, 0.35, 0.1))
    assert _way(*narrow, x_km=1.02) is None


def test_a_long_bay_has_not_the_tide() -> None:
    assert _way(_dug(-0.1, -0.5, 3.5, 0.5), x_km=3.52) is None


def test_the_water_of_a_lagoon_is_not_left_for_the_ocean_behind_the_bar() -> None:
    # 200 m of sand between the ocean and a lagoon a kilometre wide; the beach is on the bar, by the lagoon.
    assert _way(_dug(0.2, -0.5, 1.2, 0.5), x_km=0.18) is None


@pytest.mark.parametrize("bar_km", [0.1, 0.2, 0.3])
def test_on_a_bar_as_near_to_the_lagoon_as_to_the_ocean_the_doubt_wins(bar_km: float) -> None:
    lagoon = _dug(bar_km, -0.5, bar_km + 1.0, 0.5)
    assert _way(lagoon, x_km=bar_km / 2) is None
    # Between two waters that both reach the sea there is no doubt.
    assert _way(lagoon, _dug(-0.1, 0.2, bar_km + 1.0, 1.0), x_km=bar_km / 2) is not None


@pytest.mark.parametrize("shift_km", [0.0, 0.012, 0.025, 0.037])
def test_a_thin_dike_across_the_grid_is_not_crossed(shift_km: float) -> None:
    """A basin closed by a dike of 5 m at 45 degrees: the diagonal steps of the grid do not jump it."""

    def closed(land: Any) -> Any:
        dug = land.difference(box(COAST - 0.1 * KM, MIDDLE - 0.6 * KM, COAST + 0.6 * KM, MIDDLE + 0.6 * KM))
        dike = LineString(
            [(COAST + shift_km * KM, MIDDLE - 0.7 * KM), (COAST + (shift_km + 1.4) * KM, MIDDLE + 0.7 * KM)]
        )
        return dug.union(dike.buffer(0.0025 * KM, cap_style="flat"))

    assert _way(closed, x_km=0.62, y_km=-0.4) is None  # in the corner behind the dike
    assert _way(closed, x_km=0.62, y_km=0.4) is not None  # on its other side


def test_no_water_near_has_no_answer() -> None:
    assert _way(x_km=0.8) is None


def test_what_is_looked_at() -> None:
    assert reach.asked("x", 48.65, -2.03, None)
    assert not reach.asked("x", 48.65, -2.03, "sheltered")
    assert not reach.asked("x", 48.65, -2.03, "open")
    assert not reach.asked("x", -12.8, 45.2, None)
    assert all(not reach.asked(ref, 48.65, -2.03, None) for ref in reach.POOLS)


@pytest.mark.parametrize(
    ("name", "lat", "lon", "inside"),
    [
        ("Royan", 45.621, -1.03, False),
        ("Pontaillac", 45.627, -1.05, False),
        ("Soulac", 45.51, -1.13, False),
        ("Meschers", 45.556, -0.955, True),
        ("Saint-Nicolas, on the ocean", 45.564, -1.079, False),
        ("Le Verdon", 45.55, -1.05, True),
        ("Pauillac", 45.2, -0.74, True),
    ],
)
def test_the_gironde_is_left_out_above_its_mouth(name: str, lat: float, lon: float, inside: bool) -> None:
    assert reach.in_the_gironde(lat, lon) is inside, name


def _places() -> dict[str, Any]:
    known = {entry.beach.id: entry.beach for entry in beaches.beach_entries()}
    return known | {entry.place.id: entry.place for entry in sea_places.entries()}


def test_the_file_names_places_that_exist_and_have_no_answer() -> None:
    data = json.loads(beach_tides.TIDE_ALONE_FILE.read_text(encoding="utf-8"))
    ids, places = list(data["tide"]), _places()
    assert ids == sorted(ids) and len(ids) > 500 and set(data["tide"].values()) == {True}
    for place in (places[i] for i in ids):
        assert reach.asked(place.ref, place.lat, place.lon, place.exposure), place.id


def _near(lat: float, lon: float, km: float, kinds: tuple[Optional[str], ...] = (None,)) -> tuple[int, int]:
    """How many beaches and bathing sites of these exposures are near a point, and how many have the tide."""
    alone = set(beach_tides.tide_without_waves())
    inside = [
        p.id
        for p in _places().values()
        if (abs(p.lat - lat) < km * KM and abs(p.lon - lon) < km * KM * 1.4 and p.exposure in kinds)
        and (getattr(p, "water", None) == "sea" or getattr(p, "type", None) == "bathing")
    ]
    return len(inside), len(alone.intersection(inside))


@pytest.mark.parametrize(
    ("name", "lat", "lon", "km"),
    [
        ("Saint-Malo, below the walls", 48.6490, -2.0290, 0.6),  # vie-privee-ok
        ("Douarnenez", 48.0950, -4.3290, 0.6),  # vie-privee-ok
        ("Saint-Jean-de-Luz", 43.3900, -1.6640, 0.6),  # vie-privee-ok
    ],
)
def test_the_towns_it_was_made_for_have_their_tide(name: str, lat: float, lon: float, km: float) -> None:
    near, held = _near(lat, lon, km)
    assert held == near > 0, name


@pytest.mark.parametrize(
    ("name", "lat", "lon", "km"),
    [
        ("the bay of Arcachon", 44.70, -1.14, 9),
        ("the roadstead of Brest", 48.33, -4.36, 8),
        ("the Rance", 48.55, -2.00, 7),
        ("the lagoon of Berre", 43.46, 5.12, 8),
        ("the lake of Hossegor", 43.675, -1.426, 0.9),
        ("the ria of Étel", 47.69, -3.15, 3),
        ("Mayotte", -12.8, 45.15, 30),
    ],
)
def test_the_closed_waters_have_none(name: str, lat: float, lon: float, km: float) -> None:
    near, held = _near(lat, lon, km, (None, "sheltered"))
    assert near > 0 and held == 0, name
