"""No dash for an unknown value, anywhere in the card: the owner, 2026-12-20, « Là, j'aime pas le tiret, en fait, ça sert à rien.
À chaque fois, tu me le remets, donc enlève le tiret. » An unknown value is left out with its words, as the website does it
(vigie-web#425 to #435); a range (« 14 h – 16 h ») and a separator stay. Drawn by Node outside a browser.
"""

from __future__ import annotations

import copy
import re
import shutil
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_mountain import render as mountain
from .test_card_mountain import station
from .test_card_season import text
from .test_card_towns import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SOURCE = CARD_FILE.read_text(encoding="utf-8")
DASHES = ("\u2013", "\u2014")
RANGE = re.compile(r"\d[^\d\u2013\u2014]{0,4}[\u2013\u2014]\s*\d")  # « 14 h – 16 h », « 1 730 m – 2 420 m », « 10–25 »: allowed
CONTEXT = "const c = makeContext(i.lang || 'fr', true, 400, { point: null }, { type: 'custom:vigie-card', _pages: ['home'] });"


def lone_dashes(words: str) -> list[str]:
    """The dashes of ``words`` that are not in a range, with what is before them."""
    rest = RANGE.sub(" ", words)
    return [rest[max(0, k - 40): k + 10] for k, ch in enumerate(rest) if ch in DASHES]


def pages(answer: dict[str, Any]) -> list[str]:
    """The two tabs of the Mountain page: the area, the altitude."""
    return [mountain(answer)["page"], mountain(answer, tab="altitude")["page"]]


def test_no_dash_stands_for_a_value_in_the_source() -> None:
    """The ways a dash came back: a value or a fallback that is a dash alone (`?? '–'`, `: '–'`, `return '–'`, `|| '–'`), or a
    dash alone between two tags. Each was a value the answer did not give."""
    placeholder = re.compile(r"(\?\?|\?|:|return|\|\|)\s*'(\\u2013|\\u2014|\u2013|\u2014|-)'")
    assert not placeholder.findall(SOURCE)
    # A dash given alone as what a cell or a function writes (`cell('', '–')`).
    assert not re.findall(r"[(,]\s*'(\\u2013|\\u2014|\u2013|\u2014)'\s*[),]", SOURCE)
    assert not re.search(r">\s*(\\u2013|\\u2014|\u2013|\u2014)\s*<", SOURCE)


def test_an_unknown_value_is_written_as_nothing() -> None:
    assert run(CONTEXT + " return [c.fmt(null), c.fmt(undefined), c.fmt(NaN), c.fmt('x'), c.fmt(2.46, 1), c.fmt(0)];", {}) == [
        "", "", "", "", "2,5", "0"]


def test_a_low_or_a_high_alone_says_which() -> None:
    """« 3° / – » said nothing of the dash; the one known is said with its word."""
    script = CONTEXT + " const say = (v) => `${c.fmt(v)}°`; return [loHi(c, 3, 12, say), loHi(c, 3, null, say), loHi(c, null, 12, say), loHi(c, null, null, say)];"
    assert run(script, {}) == ["3° / 12°", "min 3°", "max 12°", ""]
    assert run(script, {"lang": "en"})[1:3] == ["low 3°", "high 12°"]


def test_the_tables_of_the_mountain_leave_an_unknown_cell_empty() -> None:
    """The wind of an hour unknown at the top: its cell is empty, not a dash; the summary without a level has no box with a dash."""
    answer = station(None)
    for h in answer["top"]["hourly"][:6]:
        h.update(wind_kmh=None, wind_gust_kmh=None, wind_deg=None)
    answer["avalanches"] = {"status": "confirmed_none", "covered_by": None, "bulletins": [], "attribution": None}
    for page in pages(answer):
        assert not lone_dashes(text(page))
    area = pages(answer)[0]
    assert "Pas de bulletin d’avalanche en cours pour ce lieu" in text(area) and 'class="sq"' not in area


def holes(answer: dict[str, Any]) -> dict[str, Any]:
    """The answer with every number of its first hours unknown (made up)."""
    out = copy.deepcopy(answer)
    for part in ("top", "base"):
        for h in out.get(part, {}).get("hourly", [])[:4]:
            for k, v in list(h.items()):
                if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "time_utc":
                    h[k] = None
    return out


def test_the_table_of_the_hours_of_a_beach_leaves_an_unknown_cell_empty() -> None:
    """The next hours of a beach (Sea page, every 3 hours): waves, period and wind unknown at an hour leave three empty cells."""
    script = CONTEXT + """
      const from = hourFrom(c);
      const hours = Array.from({ length: 24 }, (_, k) => ({ time_utc: from + k * 3600,
        waves: k === 3 ? { height_m: null, period_s: null } : { height_m: 1.2, period_s: 9 },
        wind: k === 3 ? { speed_kmh: null, from_deg: null } : { speed_kmh: 22, from_deg: 270 } }));
      return beachTable(c, { forecast: { hours } }, 20);"""
    table = run(script, {})
    assert 'class="btab"' in table and table.count('<span class="c" style="height:20px;"></span>') == 3
    assert not lone_dashes(text(table))


def test_a_station_with_holes_draws_no_dash() -> None:
    for page in pages(holes(station(None))):
        assert not lone_dashes(text(page))
