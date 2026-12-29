"""The Area tab of the Mountain page in the order of sketch B (chosen on 2026-12-20, "commence par la coupe"): the mountain in
section at the hour of the cursor, then its ribbon and table, the runs of the area (ADR 0109 of the API), the bulletin in short and
the ski areas near. The section follows the rules of the Android app's (vigie-web#457): what falls is what the model says at each
end that is wet, its 0 °C level goes through the guard of the temperatures, the bands of the bulletin only while it holds. The runs
are facts of the ground, never crossed with the level of danger. The page is drawn by Node outside a browser, like the other pages.
"""

from __future__ import annotations

import copy
import gzip
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.weather_data import ski_runs

from .conftest import recorded
from .test_card_mountain import EVENING, render, station
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

HOUR = EVENING - EVENING % 3600
RUNS_FILE = Path(__file__).resolve().parent.parent / "app" / "data" / "ski-pistes" / "ski-brevent-flegere-chamonix-b29b.json.gz"
SKI_CHAMONIX = recorded("skiareas_chamonix_2026-12-13.json")


def brevent_runs() -> dict[str, Any]:
    """The runs of Brévent/Flégère as the integration gives them, from the API's own file (its route adds the status)."""
    return ski_runs({**json.loads(gzip.decompress(RUNS_FILE.read_bytes())), "status": "available"})


def full(**kw: Any) -> dict[str, Any]:
    """Chamonix with its bulletin, its snow, its runs and the areas near it."""
    answer = station()
    answer["snow"] = recorded("snow_chamonix_2026-11-29.json")
    answer["runs"] = brevent_runs()
    answer["nearby"] = [
        {k: a[k] for k in ("id", "name", "distance_km", "foot_m", "top_m", "country", "lat", "lon")} for a in SKI_CHAMONIX["areas"][2:5]
    ]
    answer.update(kw)
    return answer


def at_hour(answer: dict[str, Any], **ends: dict[str, Any]) -> dict[str, Any]:
    """The answer with the first hour of the ribbon changed at the top (``top=``) and at the base (``base=``)."""
    answer = copy.deepcopy(answer)
    for part, values in ends.items():
        hour = next(h for h in answer[part]["hourly"] if h["time_utc"] == HOUR)
        hour.update(values)
    return answer


def cut(page: str) -> str:
    """The block of the section."""
    start = page.index('<div class="bloc mtn-sec">')
    return page[start : page.index('<div class="bloc">', start + 10)]


def test_the_area_tab_starts_with_the_section_then_the_hours_the_runs_the_bulletin_and_the_areas_near() -> None:
    page = render(full(), width=412)["page"]
    order = [page.index(k) for k in ('class="bloc mtn-sec"', "data-mtn-range", 'class="bloc runs"', 'class="mt mtav mtsum"', 'class="nbs"')]
    assert order == sorted(order)
    words = text(cut(page))
    assert "La montagne en coupe" in words and "Maintenant · Dim 21 h" in words
    assert "Haut 2 400 m" in words and "Pied 1 350 m" in words and "Profil schématique, altitudes à l’échelle." in words
    # the other tabs keep what they had: no section, no runs
    for tab in ("avalanche", "altitude"):
        other = render(full(), tab=tab)["page"]
        assert "mtn-sec" not in other and "bloc runs" not in other and 'class="nbs"' not in other


def test_the_section_follows_the_cursor() -> None:
    out = render(full(), width=412, view=30)
    assert "Maintenant" not in text(out["view"]["section"]) and "Mar 3 h" in text(out["view"]["section"])
    assert out["view"]["section"] != render(full(), width=412, view=0)["view"]["section"]


@pytest.mark.parametrize(
    ("top", "base", "said", "drawn"),
    [
        # both ends wet, both under 1 °C: snow down to the base, flakes only
        ({"temp_c": -6.0, "precipitation_mm": 1.0, "weather_code": 73}, {"temp_c": 0.5, "precipitation_mm": 0.8, "weather_code": 73},
         "Neige jusqu’au pied", {"flakes"}),
        # snow at the top, rain at the base: flakes above, flakes and drops under
        ({"temp_c": -4.0, "precipitation_mm": 1.0, "weather_code": 73}, {"temp_c": 4.0, "precipitation_mm": 1.0, "weather_code": 63},
         "Neige en haut, pluie au pied", {"flakes", "drops"}),
        # the top dry: only the base is judged
        ({"temp_c": -4.0, "precipitation_mm": 0.0, "weather_code": 3}, {"temp_c": 5.0, "precipitation_mm": 0.4, "weather_code": 61},
         "Pluie au pied", {"drops"}),
        # the base dry: only the top
        ({"temp_c": -4.0, "precipitation_mm": 0.3, "weather_code": 71}, {"temp_c": 5.0, "precipitation_mm": 0.0, "weather_code": 3},
         "Neige en haut", {"flakes"}),
        # rain that freezes, in the cold: rain at both ends, and rain at the base under the snow of the top
        ({"temp_c": -1.0, "precipitation_mm": 1.0, "weather_code": 66}, {"temp_c": -2.0, "precipitation_mm": 0.8, "weather_code": 67},
         "Pluie jusqu’en haut", {"drops"}),
        ({"temp_c": -6.0, "precipitation_mm": 1.0, "weather_code": 73}, {"temp_c": -1.0, "precipitation_mm": 1.0, "weather_code": 56},
         "Neige en haut, pluie au pied", {"flakes", "drops"}),
        # the cold still makes snow of the rain of the model that does not freeze
        ({"temp_c": -4.0, "precipitation_mm": 1.0, "weather_code": 63}, {"temp_c": 0.0, "precipitation_mm": 1.0, "weather_code": 63},
         "Neige jusqu’au pied", {"flakes"}),
    ],
)
def test_what_falls_is_what_the_model_says_at_each_wet_end(top: dict[str, Any], base: dict[str, Any], said: str, drawn: set[str]) -> None:
    block = cut(render(at_hour(full(), top=top, base=base), width=412)["page"])
    assert f'<div class="sec-ph">{said}</div>' in block
    flakes, drops = block.count("<circle "), block.count('stroke-linecap="round"/>')
    assert ({"flakes"} if flakes and not drops else {"drops"} if drops and not flakes else {"flakes", "drops"}) == drawn
    assert "Neige ou pluie d’après le modèle" in text(block)


def test_never_snow_up_high_above_0_c_and_nothing_said_when_dry() -> None:
    # an inversion: +2 °C at the top, wet, a snow code; the base dry
    block = cut(render(at_hour(full(), top={"temp_c": 2.0, "precipitation_mm": 0.5, "weather_code": 73}, base={"precipitation_mm": 0.0}), width=412)["page"])
    assert 'class="sec-ph"' not in block
    dry = at_hour(full(), top={"precipitation_mm": 0.0}, base={"precipitation_mm": 0.0})
    block = cut(render(dry, width=412)["page"])
    assert 'class="sec-ph"' not in block and "<circle " not in block and "Neige ou pluie d’après" not in text(block)


def test_the_freezing_level_is_checked_against_the_temperatures() -> None:
    # a level of 2 100 m with the base below 0 °C: the temperatures say 0 °C is under the foot, pinned at the bottom with its arrow
    block = cut(render(at_hour(full(), top={"temp_c": -6.0, "freezing_level_m": 2100}, base={"temp_c": -1.0}), width=412)["page"])
    assert "0 °C sous le pied ▼" in text(block) and "2 100" not in text(block)
    # the model's level where the temperatures agree with it: at its height, the same figure as the table at that hour
    page = render(at_hour(full(), top={"temp_c": -6.0, "freezing_level_m": 1830}, base={"temp_c": 3.0}), width=412)["page"]
    assert "0 °C · 1 830 m" in text(cut(page)) and ">1830<" in page[page.index("mtn-hours") :]


def test_the_bands_of_the_bulletin_only_while_it_holds() -> None:
    answer = full()
    bulletin = answer["avalanches"]["bulletins"][0]
    bulletin["valid_until"] = "2026-11-22T21:30:00+00:00"  # past the first hour of the ribbon, not past the next ones
    out = render(answer, width=412, view=3)
    now, later = cut(out["page"]), out["view"]["section"]
    assert now.count('fill-opacity=".9"') >= 2 and "2 700" in text(now)  # the two bands, and the height where the level changes
    assert 'fill-opacity=".9"' not in later and "Bulletin d’avalanche valable jusqu’à Dim 22 h : ses tranches ne sont plus dessinées." in text(later)
    # without an end of validity: drawn for now only
    del bulletin["valid_until"]
    out = render(answer, width=412, view=3)
    assert 'fill-opacity=".9"' in cut(out["page"]) and "ses tranches ne sont dessinées que pour maintenant" in text(out["view"]["section"])


def test_the_runs_of_the_area_one_line_a_name_their_heights_and_their_aspect() -> None:
    runs = brevent_runs()
    assert runs["count"] == 35 and len(runs["runs"]) == 35  # 61 stretches of OpenStreetMap: 34 names once accents are folded, two "Floria" 742 m apart
    bozon = next(r for r in runs["runs"] if r["name"] == "Charles Bozon")
    assert (bozon["top_m"], bozon["bot_m"], bozon["grade"]) == (2501, 2072, "advanced")  # 2 502 and 2 072 m measured on 2026-12-20
    cornu = next(r for r in runs["runs"] if r["name"] == "Col Cornu")
    assert (cornu["top_m"], cornu["bot_m"], cornu["aspect"]) == (2323, 1865, "SE")
    assert sum(1 for r in runs["runs"] if r["name"] in ("Pylônes", "Pylones")) == 1
    page = render(full(), width=412)["page"]
    block = page[page.index('class="bloc runs"') : page.index('class="mt mtav mtsum"')]
    words = text(block)
    assert "Pistes · 35" in words and "Charles Bozon 2 501 → 2 072 m E" in words and "Col Cornu 2 323 → 1 865 m SE" in words
    assert block.count('class="rl"') == 12 and "Toutes les pistes (35)" in words  # 12 first, the others behind a button
    # the two roses side by side and the fixed words: never a run in the colour of a level of danger
    assert "Versants des pistes" in words and "Pentes du bulletin" in words
    assert "Hors des pistes, le bulletin d’avalanche vise toutes les pentes." in words and "Vigie ne sait pas si une piste est ouverte." in words
    # a bulletin that names some aspects only: those
    answer = full()
    for problem in answer["avalanches"]["bulletins"][0]["avalanche_problems"]:
        problem["aspects"] = ["N", "NE"]
    assert "vise les pentes N, NE." in text(render(answer, width=412)["page"])
    lines = block[block.index('class="rls"') :]
    assert not any(colour in lines for colour in ("#FFD25C", "#FFA24D", "#FF6B5E", "#6FE3B0"))


def test_all_the_runs_when_asked() -> None:
    page = render(full(), width=412, runs_all=True)["page"]
    assert page.count('class="rl"') == 35 and "Moins de pistes" in text(page) and 'data-mtn-runs="1"' in page


def test_no_runs_no_block_and_no_hole() -> None:
    for runs in (None, {"status": "outside_coverage", "count": 0, "aspects": {}, "runs": []}, {"status": "available", "runs": []}):
        page = render(full(runs=runs), width=412)["page"]
        assert "bloc runs" not in page and "Pistes" not in text(page) and "OpenStreetMap" not in text(page.split('class="pied"')[-1])
    # a run without its aspect: its place kept empty, never a dash
    answer = full()
    answer["runs"]["runs"][0]["aspect"] = None
    block = render(answer, width=412)["page"]
    assert '<span class="ra"></span>' in block


def test_the_credit_names_the_runs_sources_when_they_are_drawn() -> None:
    page = render(full(), width=412)["page"]
    credit = text(page[page.index('class="pied"') :])
    assert "OpenStreetMap" in credit and "IGN" in credit
    assert "OpenStreetMap" not in text(render(full(), tab="avalanche")["page"].split('class="pied"')[-1])


def test_the_areas_near_open_as_stations() -> None:
    page = render(full(), width=412)["page"]
    block = page[page.index('class="nbs"') :]
    assert block.count("data-open-area=") == 3 and 'data-open-area="ski-les-planards-chamonix-fa25"' in block
    assert "Les Planards (Chamonix)" in text(block) and "à 0,8 km" in text(block)
    # an area without its position cannot be opened: left out
    answer = full()
    for area in answer["nearby"]:
        del area["lat"]
    assert 'class="nbs"' not in render(answer, width=412)["page"]
    assert 'class="nbs"' not in render(full(nearby=None), width=412)["page"]


@pytest.mark.parametrize("width", [300, 412, 1280])
@pytest.mark.parametrize("lang", ["fr", "en"])
def test_the_section_fits_and_has_no_dash_in_both_languages(width: int, lang: str) -> None:
    page = render(full(), width=width, lang=lang)["page"]
    svg = cut(page)
    assert re.search(r'<svg class="sec-svg" viewBox="0 0 [\d.]+ \d+" width="[\d.]+"', svg)
    found = re.search(r'<svg class="sec-svg" viewBox="0 0 ([\d.]+)', svg)
    assert found is not None and float(found.group(1)) <= width
    words = text(page)
    assert " – " not in re.sub(r"\d( m)? – \d", "", words) and "—" not in words  # a range of heights, never a dash for a value
    if lang == "en":
        assert "The mountain in section" in words and "Runs · 35" in words and "Ski areas nearby" in words


def _label_and_ground(page: str) -> tuple[tuple[float, float, float, float], list[tuple[float, float]]]:
    """The box of the 0 °C level's words (left, right, top, foot; 0.6 em a character, as the card guesses) and the outline of the
    ground (the valley floor, then the mountain) of the section."""
    svg = cut(page)
    found = re.search(r'<text x="([\d.]+)" y="([\d.]+)" font-size="(\d+)"[^>]*text-anchor="end"[^>]*>((?:≈&nbsp;)?0&nbsp;°C · [^<]*)</text>', svg)
    assert found is not None
    right, at, size = float(found.group(1)), float(found.group(2)), int(found.group(3))
    width = len(re.sub(r"&[#\w]+;", " ", found.group(4))) * size * 0.6
    path = re.search(r'<path d="M0 ([^"]+)" fill="[^"]+" stroke="[^"]+" stroke-width="1.2"/>', svg)
    assert path is not None
    nums = [float(v) for v in re.findall(r"-?[\d.]+", "0 " + path.group(1))]
    outline = list(zip(nums[0::2], nums[1::2], strict=True))[:-2]  # the top of the ground, not its sides and bottom
    return (right - width, right, at - size, at + 3), outline


@pytest.mark.parametrize("width", [412, 1280])
@pytest.mark.parametrize("level", [1400, 1450, 1500, 1550, 1700, 2000])
def test_the_freezing_level_words_never_cross_the_slope(width: int, level: int) -> None:
    """The words of the 0 °C level stand in the sky or inside the mountain, never across its outline: at 1 250 m over Brévent's
    foot (1 047 m) they sat on the right flank, unreadable (capture of 2026-12-22)."""
    answer = at_hour(full(), top={"freezing_level_m": level, "temp_c": -8.0}, base={"temp_c": 2.0})
    page = render(answer, width=width)["page"]
    (left, right, top, foot), outline = _label_and_ground(page)
    assert left >= 2
    heights = []
    for (xa, ya), (xb, yb) in zip(outline, outline[1:], strict=False):
        if xb == xa:
            continue
        for x in (left, right, *[x for x in (xa, xb) if left <= x <= right]):
            if min(xa, xb) <= x <= max(xa, xb):
                heights.append(ya + (yb - ya) * (x - xa) / (xb - xa))
    assert heights and (min(heights) > foot or max(heights) < top), (width, level, left, right, top, foot)
