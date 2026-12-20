"""The levels of an avalanche bulletin on the Mountain page. A level that changes during the day is drawn as the bulletin says it: its
first level, then the one it turns to, with no hour the bulletin does not give (Météo-France's "indice de risque limité évoluant en
marqué", 20 December 2026 in Haute-Bigorre, written "2 at every elevation" under a square of 3). The square and the rose carry the
maximum, and the bands never stay under it.

The bulletin is the recorded one of Gourette (Météo-France, Aspe Ossau) with its levels changed.
"""

from __future__ import annotations

import copy
import re
import shutil
from collections.abc import Sequence
from typing import Any

import pytest

from .conftest import recorded
from .test_card_mountain import render, station

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

GOURETTE = recorded("avalanches_gourette_2026-11-27.json")
ROW = re.compile(r'<div class="bd"[^>]*><b[^>]*>(\d)</b><span>([^<]*)</span></div>')
SUMMARY = re.compile(r'<span class="sq"[^>]*>(\d)</span><div class="mtt"><b class="v"[^>]*>([^<]*)</b><span class="d">([^<]*)</span>')
EVERYWHERE = None  # a rating without a band of altitude


def bulletin(ratings: Sequence[tuple[int, str, dict[str, Any] | None]], top: int) -> dict[str, Any]:
    """The answer of the Mountain page for Gourette, its bulletin with these levels (level, part of the day, band) and this maximum."""
    answer = copy.deepcopy(GOURETTE)
    answer["max_danger_level"] = top
    b = answer["bulletins"][0]
    b["max_danger_level"] = top
    b["danger_ratings"] = [{"main_value": None, "level": level, "valid_time_period": period, "elevation": band, "subdivision": None}
                           for level, period, band in ratings]
    mountain = station(avalanches=None)
    mountain["avalanches"] = answer
    return mountain


def rows(mountain: dict[str, Any], lang: str = "fr") -> list[tuple[str, str]]:
    return ROW.findall(render(mountain, index=1, tab="avalanche", lang=lang)["page"])


def summary(mountain: dict[str, Any]) -> tuple[str, str, str]:
    found = SUMMARY.search(render(mountain, index=1, tab="domain")["page"])
    assert found, "no summary of the bulletin on the Area tab"
    square, title, sub = (re.sub(r"&nbsp;|\u00a0|\u202f", " ", x) for x in found.groups())
    return square, title, sub


RISING = [(2, "earlier", EVERYWHERE), (3, "later", EVERYWHERE)]  # what the API answers for Haute-Bigorre on 20 December 2026 now


def test_a_level_that_rises_during_the_day_is_drawn_first_then_and_never_as_a_morning() -> None:
    page = render(bulletin(RISING, 3), index=1, tab="avalanche")["page"]
    assert ROW.findall(page) == [("2", "d\u2019abord, à toutes les altitudes"), ("3", "puis, à toutes les altitudes")]
    assert "matin" not in page and "après-midi" not in page
    assert rows(bulletin(RISING, 3), lang="en") == [("2", "earlier, at every altitude"), ("3", "later, at every altitude")]
    # The square of the Area tab is the maximum, its title the word of that level alone; the other level follows with its part of the day.
    square, title, sub = summary(bulletin(RISING, 3))
    assert square == "3" and title.endswith("Marqué") and "puis" not in title
    assert sub.startswith("2 d\u2019abord, à toutes les altitudes")


def test_bands_that_stay_under_the_maximum_end_with_it() -> None:
    # The answer of the API before it kept how a level changes: the 2 alone, under a maximum of 3.
    old = bulletin([(2, "all_day", EVERYWHERE)], 3)
    assert rows(old) == [("2", "à toutes les altitudes"), ("3", "maximum du bulletin")]
    square, title, sub = summary(old)
    assert square == "3" and title.endswith("Marqué") and sub.startswith("2 à toutes les altitudes")
    # Bands that reach it are drawn as they are.
    assert rows(bulletin([(2, "all_day", EVERYWHERE)], 2)) == [("2", "à toutes les altitudes")]


def test_two_bands_that_change_keep_their_three_highest_levels_in_the_order_of_the_day() -> None:
    below, above = {"lower_bound": None, "upper_bound": 2000}, {"lower_bound": 2000, "upper_bound": None}
    got = rows(bulletin([(2, "earlier", below), (3, "later", below), (3, "earlier", above), (4, "later", above)], 4))
    assert [level for level, _ in got] == ["3", "4", "3"]  # the 2 of the lower band dropped, never the 4
    assert [words.split(",")[0] for _, words in got] == ["d\u2019abord", "puis", "puis"]
    assert "au-dessus" in got[0][1] and "au-dessus" in got[1][1] and "en dessous" in got[2][1]


BELOW, ABOVE = {"lower_bound": None, "upper_bound": 2000}, {"lower_bound": 2000, "upper_bound": None}


def test_the_area_tab_never_loses_the_band_of_a_maximum_that_changes_during_the_day() -> None:
    # The maximum, 4, comes later above 2 000 m: its band is not in the title, so it stays in the line under it, with its part of the day.
    square, title, sub = summary(bulletin([(2, "all_day", BELOW), (3, "earlier", ABOVE), (4, "later", ABOVE)], 4))
    assert square == "4" and title.endswith("Fort")
    assert "3 d\u2019abord, au-dessus de 2 000 m" in sub and "4 puis, au-dessus de 2 000 m" in sub and "2 en dessous de 2 000 m" in sub
    # A level that falls during the day: the 3 it starts at is said, under the square of 3.
    square, title, sub = summary(bulletin([(3, "earlier", EVERYWHERE), (2, "later", EVERYWHERE)], 3))
    assert square == "3" and title.endswith("Marqué")
    assert "3 d\u2019abord, à toutes les altitudes" in sub and "2 puis, à toutes les altitudes" in sub


def test_the_square_is_never_under_a_band_and_one_level_both_parts_of_the_day_is_one_line() -> None:
    # A maximum under one of the bulletin's own bands: the square takes the band.
    square, _, _ = summary(bulletin([(2, "all_day", EVERYWHERE), (3, "all_day", BELOW)], 2))
    assert square == "3"
    assert rows(bulletin([(3, "earlier", EVERYWHERE), (3, "later", EVERYWHERE)], 3)) == [("3", "à toutes les altitudes")]
