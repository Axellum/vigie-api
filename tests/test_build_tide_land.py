"""The lands the ocean tide grid takes for the sea, listed in the Home Assistant card (``tools/build_tide_land.py``)."""

from __future__ import annotations

import base64

import pytest

from tools import build_tide_land as build


def decode(encoded: str) -> list[int]:
    numbers, number, gap, shift = [], 0, 0, 0
    for byte in base64.b64decode(encoded):
        gap |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            number += gap
            numbers.append(number)
            gap = shift = 0
    return numbers


@pytest.fixture(scope="module")
def listed() -> list[int]:
    return build.quarters_on_land()


def test_the_card_has_the_list_the_grid_and_the_borders_give(listed: list[int]) -> None:
    """A new grid or new borders need ``python tools/build_tide_land.py``."""
    held = build.LINE.search(build.CARD.read_text(encoding="utf-8"))
    assert held is not None
    assert decode(held.group(1)) == listed
    drawn, _ = build.quarters_drawn()
    assert set(listed) <= set(drawn.tolist())
    assert len(listed) < 0.1 * len(drawn)  # the columns of the sea stay: only a few quarters go


def quarter(lat: float, lon: float, side: str) -> int:
    return (round((80 - lat) * 8) - (side[0] == "n")) * build.COLUMNS + round((lon + 180) * 8) - (side[1] == "w")


@pytest.mark.parametrize(
    ("lat", "lon", "side", "on_land"),
    [
        (46.0, -1.25, "nw", True),  # Oléron
        (46.0, -1.25, "sw", True),
        (47.25, -3.0, "nw", True),  # Belle-Île
        (47.25, -3.0, "se", False),  # the sea south-east of it
        (45.75, -1.25, "nw", False),  # the sea south-west of Oléron
        (47.5, -3.0, "sw", False),  # 0.6 % of land, the end of Quiberon: the column stays
        (44.5, -1.25, "nw", False),  # the coast of the Landes, touched by its edge
    ],
)
def test_the_islands_are_in_the_list_and_the_sea_beside_them_is_not(
    listed: list[int], lat: float, lon: float, side: str, on_land: bool
) -> None:
    assert quarter(lat, lon, side) in build.quarters_drawn()[0]  # else it would never be in the list
    assert (quarter(lat, lon, side) in listed) is on_land


def test_the_numbers_are_written_as_the_card_reads_them() -> None:
    numbers = [0, 5, 132, 16_500, 3_686_399]
    assert decode(build.encode(numbers)) == numbers
