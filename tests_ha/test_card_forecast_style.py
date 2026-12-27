"""The two styles of the hours and the days of the home page, chosen in the editor (`forecast_style`, asked on 2026-12-12).

`clouds`, the default: the drawing of the Meridien screen (the sky by level, the light, a temperature curve, columns of rain).
`classic`: a tile for each hour and each day with its icon and its figures, closer to the first versions of the card. The home
page is drawn by Node outside a browser (``card_render.cjs``) with the answer recorded at Angoulême on 2026-11-22, some days of it
changed here and labelled as such. That the classic tiles fit the card in a browser, at every width, is checked by
``tools/card_demo_fit.py`` (the `fit` job of the workflow).
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

HARNESS = Path(__file__).with_name("card_render.cjs")
EVENING = 1_795_378_800  # 2026-11-22 20:20 UTC, a few minutes after the read of Angoulême
ANGOULEME = recorded("point_angouleme_2026-11-22.json")
SOURCE = CARD_FILE.read_text(encoding="utf-8")


def home(point: dict[str, Any] = ANGOULEME, config: dict[str, Any] | None = None, *, lang: str = "fr", width: int = 412, squeeze: int = 0,
         ctx: dict[str, Any] | None = None) -> str:
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": EVENING * 1000, "data": data, "config": config or {}, "squeeze": squeeze, "ctx": ctx}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["home"]


def same_ids(page: str) -> str:
    """A page with the ids of its drawings left out: each drawing numbers its own at random."""
    return re.sub(r'(id="|url\(#|href="#)[^")]*', r"\1", page)


def strip(page: str, key: str) -> str:
    """The strip of the hours (`h`) or of the days (`d`), from its scroller to the next one."""
    start = page.index(f'data-defil="{key}"')
    end = page.find('data-defil="', start + 1)
    return page[start : end if end > 0 else len(page)]


def tiles(page: str, key: str) -> list[str]:
    """The text of each tile of a strip of the classic style: its header (the hour or the day), then its body."""
    part = strip(page, key)
    heads = [text(x) for x in re.findall(r'<span class="ph[^"]*"[^>]*>(.*?)</span>', part)]
    bodies = [text(x) for x in re.split(r'<div class="kc[ "][^>]*>', part)[1:]]
    assert len(heads) == len(bodies), (len(heads), len(bodies))
    return [f"{head} {body}" for head, body in zip(heads, bodies, strict=True)]


def test_the_clouds_are_the_default_and_an_unknown_style_falls_back_to_them() -> None:
    """A card set up before the option, or with a style this version does not know, keeps the drawing of the Meridien screen."""
    default = home()
    assert same_ids(home(config={"forecast_style": "clouds"})) == same_ids(default)
    assert same_ids(home(config={"forecast_style": "tiles"})) == same_ids(default)
    assert 'class="ov nuages"' in default and 'class="ov lumiere"' in default and 'class="kc"' not in default


def test_the_classic_style_draws_a_tile_for_each_hour_and_each_day_and_no_clouds() -> None:
    """The same 72 hours and 10 days, as many in view as the clouds show (7 and 5 on a phone), the same titles; no clouds by
    level, no light, no curve and no columns of rain."""
    clouds, classic = home(), home(config={"forecast_style": "classic"})
    assert len(tiles(classic, "h")) == 72 and len(tiles(classic, "d")) == 10
    for key in ("h", "d"):
        width = re.compile(rf'data-defil="{key}"><div class="cols" style="width:([\d.]+)px')
        assert width.findall(classic) == width.findall(clouds) and len(width.findall(classic)) == 1
    assert "72 h · heure par heure" in text(classic) and "10 jours" in text(classic)
    assert 'class="ov nuages"' not in classic and 'class="ov lumiere"' not in classic
    assert 'class="lb"' not in classic and 'class="rb"' not in classic
    # The rest of the page is the same: what is above the strips does not change with their style.
    assert classic[: classic.index('data-defil="h"')].count('class="now') == clouds[: clouds.index('data-defil="h"')].count('class="now')


def test_an_hour_says_its_time_its_temperature_its_rain_and_its_wind() -> None:
    """The first hour in the accent colour, its header the time of now (21 h 20 in France), the day's name at the first hour of a
    day, the rain of the hour from 0.1 mm with a drop, under it its chance from 10 %, nothing when dry; the gust from 40 km/h."""
    point = copy.deepcopy(ANGOULEME)
    hours = point["hourly"]
    hours[1]["precipitation_mm"], hours[2]["precipitation_mm"] = 1.24, 0.0  # made up
    hours[2]["precipitation_probability_pct"], hours[3]["precipitation_probability_pct"] = 40, 5  # made up
    hours[3]["precipitation_mm"] = 0.0  # made up
    hours[1]["wind_gust_kmh"] = 65.0  # made up
    page = home(point, {"forecast_style": "classic"})
    h = tiles(page, "h")
    assert h[0].startswith("21 h 20") and "10°" in h[0]
    assert h[1].startswith("22 h") and "1,2" in h[1] and "raf. 65" in h[1]
    assert "40 %" in h[2] and "%" not in h[3]
    assert h[3].startswith("Lun")  # midnight: the first hour of Monday 23
    english = tiles(home(point, {"forecast_style": "classic"}, lang="en"), "h")
    assert english[0].startswith("21:20") and "1.2" in english[1] and "gusts 65" in english[1] and english[3].startswith("Mon")


@pytest.mark.parametrize("style", ["clouds", "classic"])
def test_the_amounts_and_the_chances_of_the_hours_are_on_two_lines(style: str) -> None:
    """"0,2 mm" beside "68 %" on one line had to be read twice (three reviews of 2026-12-27). An hour says both; a strip with one of
    the two keeps one line and its height."""
    def page(mm: float, chance: float | None) -> str:
        point = copy.deepcopy(ANGOULEME)
        point.pop("rain_hourly", None)
        for hour in point["hourly"]:
            hour["precipitation_mm"], hour["precipitation_probability_pct"] = 0.0, chance
        point["hourly"][3]["precipitation_mm"] = mm
        return home(point, {"forecast_style": style})

    def height(html: str) -> int:
        found = re.search(r'data-defil="h"><div class="cols" style="width:[\d.]+px;height:(\d+)px', html)
        assert found
        return int(found.group(1))

    both, amounts, chances = page(0.6, 70), page(0.6, None), page(0.0, 70)
    assert height(both) - height(amounts) in (13, 14)
    if style == "classic":  # the clouds read the rain of the finest step too, which the recorded answer has
        assert height(amounts) == height(chances)
    strip = both[both.index('data-defil="h"'): both.index('data-defil="d"')]
    assert "mm</span>" in strip or "0,6" in strip
    assert strip.count("70&nbsp;%") == len(tiles(page(0.6, 70), "h") if style == "classic" else re.findall("70&nbsp;%", strip)) > 10


@pytest.mark.parametrize("style", ["clouds", "classic"])
def test_a_page_short_of_room_gives_back_the_line_of_the_chances_and_keeps_those_of_the_dry_hours(style: str) -> None:
    """The first recording of the change lost every chance of the clouds and the sky band with a fog (Chamonix, 2026-12-27): short of
    room, one line has the amount of an hour, else its chance, as before; the band of the sky is not given back for the second line."""
    point = copy.deepcopy(ANGOULEME)
    point.pop("rain_hourly", None)
    for i, hour in enumerate(point["hourly"]):
        hour["precipitation_mm"], hour["precipitation_probability_pct"] = 0.6 if i % 2 else 0.0, 70

    def hours(squeeze: int) -> str:
        page = home(point, {"forecast_style": style}, squeeze=squeeze, ctx={"snugFrom": 60})
        return page[page.index('data-defil="h"'): page.index('data-defil="d"')]

    roomy, short, tight = (hours(squeeze).count("70&nbsp;%") for squeeze in (0, 100, 260))
    assert 10 < tight < roomy == short  # the gaps and the curves first


def test_the_gold_of_a_day_fades_with_its_rain() -> None:
    """7 hours of sunshine with 36 mm looked like a fine day (2026-12-27): no gold from 10 mm, all of it up to 2; the hours stay said."""
    def sunny(rain: float) -> str:
        point = copy.deepcopy(ANGOULEME)
        for day in point["daily"]:
            day["sunshine_h"], day["rain_mm"] = 8, rain
        page = home(point, {"forecast_style": "classic"})
        assert "8 h" in tiles(page, "d")[2]
        heads = page[page.index('data-defil="d"'):]
        return "".join(re.findall(r"#[0-9A-Fa-f]{6}", heads[: heads.index('class="gr kl"')]))

    assert sunny(0) == sunny(2) != sunny(6) != sunny(36) == sunny(10)

    def sky(rain: float) -> list[str]:
        """The glass of the headers of the days in the drawn sky."""
        point = copy.deepcopy(ANGOULEME)
        for day in point["daily"]:
            day["sunshine_h"], day["rain_mm"] = 8, rain
        page = home(point, {"forecast_style": "sky"})
        return re.findall(r'<rect x="[\d.]+" y="0" width="[\d.]+" height="\d+" rx="8" fill="(#[0-9a-fA-F]{6})"/>', page[page.index('data-defil="d"'):])

    assert len(sky(0)) > 5 and sky(0) == sky(2) != sky(10) == sky(36) and len(set(sky(36))) == 1


def test_a_day_says_its_temperatures_its_rain_or_snow_and_its_wind() -> None:
    """The high and the low over a bar of the day, the rain in a pill from 0.5 mm, "dry" when the answer gives less, nothing when
    it gives no amount, the fresh snow in place of the rain from 1 cm."""
    point = copy.deepcopy(ANGOULEME)
    days = point["daily"]
    days[1]["rain_mm"], days[2]["rain_mm"] = 4.2, 0.1  # made up
    days[3].pop("rain_mm", None)  # made up: no amount
    days[4]["snowfall_cm"] = 3.0  # made up
    page = home(point, {"forecast_style": "classic"})
    d = tiles(page, "d")
    assert d[0].startswith("Auj.") and d[1].startswith("Lun 23")
    assert "13°" in d[1] and "9°" in d[1]  # 13.4 and 8.5
    assert "4 mm" in d[1] and "sec" not in d[1]
    assert "sec" in d[2] and "mm" not in d[2]
    assert "sec" not in d[3] and "mm" not in d[3]
    assert "3 cm" in d[4] and "mm" not in d[4]
    assert "km/h" in d[1]
    assert 'class="kb"' not in strip(page, "d")  # no bar of the day since 2026-12-20 (the owner: "take the dash away")


def test_a_card_measured_too_tall_gives_back_the_gaps_of_the_tiles_then_lines_never_figures() -> None:
    """Home Assistant's fonts can make the page taller than the card: the tiles give back their gaps first, then the line of the
    gusts and the bar of the days; the hour, the icon, the temperatures, the rain and the wind stay."""
    point = copy.deepcopy(ANGOULEME)
    point["hourly"][1]["wind_gust_kmh"] = 65.0  # made up

    def heights(page: str) -> list[int]:
        return [int(x) for x in re.findall(r'class="cols" style="width:[^;"]*;height:(\d+)px"', page)]

    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}

    def squeezed(px: int) -> str:
        result = subprocess.run(
            ["node", str(HARNESS), str(CARD_FILE)],
            input=json.dumps({"lang": "fr", "width": 412, "now_ms": EVENING * 1000, "data": data, "config": {"forecast_style": "classic"},
                              "squeeze": px}),
            capture_output=True, text=True, encoding="utf-8", check=False,
        )  # fmt: skip
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)["home"]

    roomy, tight = home(point, {"forecast_style": "classic"}), squeezed(500)
    assert heights(roomy)[0] > heights(tight)[0] and heights(roomy)[1] > heights(tight)[1]
    assert "raf. 65" in text(strip(roomy, "h")) and "raf." not in text(strip(tight, "h"))
    assert 'class="kb"' not in strip(tight, "d")
    for t in tiles(tight, "h")[:3]:  # the hour (the time of now first), the temperature, the wind (its unit in the legend)
        assert re.fullmatch(r"\d+ h( \d+)? \d+° .*\d+", t), t
    for t in tiles(tight, "d")[:3]:
        assert "°" in t and "km/h" in t, t


def test_the_editor_offers_the_three_styles_in_both_languages() -> None:
    """The styles are two lists in the visual editor, one for the hours and one for the days (2026-12-13), with a line of help;
    the clouds come first (the default), the drawn sky (`sky`) is the third. A card set up with `forecast_style` shows it in both;
    the form, once it writes the two, drops it."""
    assert "const FORECAST_STYLES = ['clouds', 'classic', 'sky'];" in SOURCE
    assert "...['hours_style', 'days_style'].map((name) => pick(name, FORECAST_STYLES," in SOURCE
    # The styles the form shows, and those `_fromForm` compares with: one function (`formStyles`).
    assert "const both = FORECAST_STYLES.includes(cf.forecast_style) ? cf.forecast_style : FORECAST_STYLES[0];" in SOURCE
    assert "cf = this._config, styles = formStyles(cf);" in SOURCE
    assert "delete config.forecast_style;" in SOURCE
    for key in ("hours_style", "days_style", "forecast_clouds", "forecast_classic", "forecast_sky", "forecast_style_help"):
        assert SOURCE.count(f"{key}: '") == 2, key  # French and English
