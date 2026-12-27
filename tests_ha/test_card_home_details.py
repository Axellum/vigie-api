"""The home page of the card, as the sketches chosen on 2026-11-27 draw it, what the page of a day says of today, and its fixed size.

Home: now, the rain of the hour as a tile, the hours and the days in columns tinted by their sun, which scroll sideways (24 hours
and 7 days in view); no credits (the other pages give them). The rain of their columns: tests_ha/test_card_rain_columns.py. Today, under its
ribbon (tests_ha/test_card_day.py): the rain until tomorrow noon in a few periods, the hour by 5 minutes, the evening by quarter hour
and the chances per 3 hours. The answers are the ones recorded on 2026-11-22; the pages are drawn by Node
outside a browser, and their look is checked in a real Home Assistant by the `card` job of the workflow.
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
from .test_card_strip_colours import colours

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

EVENING = 1_795_378_800  # 2026-11-22 20:20 UTC, a few minutes after the reads of Chamonix and Angoulême
BIARRITZ_READ = 1_795_353_069  # 2026-11-22 13:11 UTC, the read of Biarritz
ANGOULEME = recorded("point_angouleme_2026-11-22.json")
CHAMONIX = recorded("point_chamonix_2026-11-22.json")
BIARRITZ = recorded("point_biarritz_2026-11-22.json")

# The card runs in a bare context with the few names of a browser it needs when it loads; the pages come out as HTML.
RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now_ms)};`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input, all = ['home', 'details', 'alerts', 'sea', 'normal'];
  const c = makeContext(i.lang, true, i.width, i.data, { type: 'custom:vigie-card', _pages: all, ...(i.config || {}) });
  if (i.squeeze) c.squeeze = i.squeeze;  // what the card measured the home page over by (see _render)
  if (i.now_less) c.nowLess = i.now_less;  // a line of "now" measured cut (see _render)
  const card = new VigieCard();
  const home = pageHome(c);
  // Drawn again in the same drawing of the card, each time by what it measured over in all (see _render).
  const again = (i.again || []).map((s) => { c.squeeze = s; return pageHome(c); });
  return JSON.stringify({ home, again, details: pageDetails(c), pages: availablePages(c, all), header: header(c).right,
    grid: card.getGridOptions(), size: card.getCardSize() });
})()`, context));
"""


def render(point: dict[str, Any], *, lang: str = "fr", width: int = 374, now: int = EVENING, warnings: dict[str, Any] | None = None,
           squeeze: int = 0, now_less: int = 0, again: tuple[int, ...] = (), config: dict[str, Any] | None = None) -> dict[str, Any]:
    data = {"point": point, "forest_fire": None, "warnings": warnings, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", "-e", RUNNER, str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": now * 1000, "data": data, "squeeze": squeeze, "now_less": now_less,
                          "again": list(again), "config": config}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_card_has_the_size_of_the_sketches_at_least_and_grows_with_a_longer_page() -> None:
    """480 x 824 px at least: the whole width of a section of the sections grid, 16 units of 50 px elsewhere (760 px and 12 rows
    until the clouds and the light of the strips, 2026-12-01). The rows follow the card: a page still longer than 824 px once
    fitted makes the card as high as it (`grand`), rather than scrolling inside it (the table of the Area of a station was cut at
    its last row on a dashboard, 2026-12-20)."""
    out = render(ANGOULEME)
    assert out["grid"] == {"columns": 12, "min_columns": 12, "rows": "auto"}
    assert out["size"] == 16
    css = CARD_FILE.read_text(encoding="utf-8")
    assert "ha-card{height:824px;" in css
    assert "ha-card.grand{height:auto;min-height:824px}" in css
    assert "ha-card.grand .page{flex:none;overflow-y:visible}" in css


# A card drawn by hand: its ha-card, a page whose height is set, and the host; what the host and the card are while the page
# is measured (at 824 px, without `grand`) is written down.
GROW = r"""
const card = Object.create(VigieCard.prototype), seen = [], out = {};
const classes = new Set(), ha = { classList: { contains: (k) => classes.has(k), remove: (k) => classes.delete(k),
  toggle: (k, on) => (on ? classes.add(k) : classes.delete(k)) }, offsetHeight: 824, querySelector: () => page };
let tall = 1180;
const page = { get scrollHeight() { seen.push([card.style.minHeight, classes.has('grand')]); return tall; }, clientHeight: 820 };
Object.assign(card, { style: { minHeight: '' }, _page: 'mountain', shadowRoot: { querySelector: (s) => (s === 'ha-card' ? ha : null) } });
card._grow(); out.grown = [classes.has('grand'), card.style.minHeight, card.getCardSize()];
ha.offsetHeight = 1182;
card._grow(); out.again = [classes.has('grand'), card.style.minHeight, seen.slice(-1)[0], card.getCardSize()];
tall = 600; card._grow(); out.shorter = [classes.has('grand'), card.style.minHeight];
ha.offsetHeight = 824; out.size = card.getCardSize();
tall = 1180; card._page = 'map'; card._grow(); out.map = classes.has('grand');
card._page = 'sea'; classes.add('court'); card._grow(); out.short = classes.has('grand'); classes.delete('court');
// An hour chosen on the Sea or the Mountain page draws its table again: the card is measured again.
let grows = 0; card._grow = () => { grows += 1; };
const part = () => ({ innerHTML: '', value: '0', setAttribute() {}, querySelector: () => null });
const parts = { '.mc-rv': part(), '.mc-pre': part(), '.mc-body': part(), '.mtn-body': part(), '[data-mtn-range]': part(), input: part() };
const el = { querySelector: (q) => parts[q] || null };
card.shadowRoot = { activeElement: null, querySelector: (s) => (s === '.mc' || s === '.mtn' ? el : null) };
marineView = () => ({ time: 'H', pre: 'P', body: 'B' }); marineRibbonView = () => 'R';
card._marine = { hours: [{ t: 1 }, { t: 2 }] }; card._selectMarineHour(1);
card._mtn = { rows: [{ t: 1 }, { t: 2 }], view: () => ({ ribbon: 'R', table: 'T', time: 'H' }) }; card._selectMountainHour(1);
out.grows = grows;
return out;
"""


def test_the_card_grows_without_moving_the_dashboard_never_on_the_map_and_again_when_an_hour_is_chosen() -> None:
    """Review of 2026-12-20: the host keeps the height of a grown card while its page is measured at 824 px, or a dashboard
    scrolled down to it would jump up at each drawing; the Map page stays at 824 px (its map fills the card); an hour chosen on
    the Sea or Mountain page, which draws its table again, measures the card again; 16 units of 50 px until the card grows."""
    script = (
        "const fs = require('fs'), vm = require('vm');\n"
        "const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };\n"
        "context.window = context; vm.createContext(context);\n"
        "vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });\n"
        "process.stdout.write(JSON.stringify(vm.runInContext('(() => {' + fs.readFileSync(0, 'utf8') + '})()', context)));\n"
    )
    result = subprocess.run(["node", "-e", script, str(CARD_FILE)], input=GROW, capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["grown"] == [True, "", 17]  # 824 px measured before the card grows
    assert out["again"] == [True, "", ["1182px", False], 24]  # measured at 824 px, the host still 1,182 px high
    assert out["shorter"] == [False, ""]
    assert out["size"] == 16
    assert out["map"] is False and out["short"] is False
    assert out["grows"] == 2


def heights(html: str) -> list[int]:
    """The heights of the blocks of columns, hours then days."""
    return [int(h) for h in re.findall(r'class="cols" style="width:[^;"]*;height:(\d+)px"', html)]


# The rows of the clouds by level (16 px) and the band of the light (17 px, 4 px into the rain of the hours, 2 into the days'),
# from the clouds and the radiation of Angoulême's hours (see test_card_clouds_light.py).
SKY_H, SKY_D = 16 + 17 - 4, 16 + 17 - 2
# The line of the amounts of rain under the days (16 px, since 2026-12-12), from the daily amounts of Angoulême.
AM = 16
# The strips of the clouds style without the sky: since 2026-12-20 a header over each (22 and 26 px), the body of the hours 189 px
# high (the rain in a veil 30 px high, its amount under it, the wind), that of the days 241 px less the 20 the header gave it.
HOURS, DAYS = 22 + 189, 26 + 241 - 20


def test_a_home_page_measured_too_tall_is_drawn_with_flatter_curves_never_flatter_than_set() -> None:
    """The card measures its home page and draws it again by what it is over (Home Assistant's fonts, a long header): the
    hours lose a third, the days two thirds, at most 26 and 52 px (the curves stay readable; past that the page scrolls)."""
    drawn = heights(render(ANGOULEME)["home"])
    over12 = heights(render(ANGOULEME, squeeze=12)["home"])
    assert over12[0] == drawn[0] - 4 and over12[1] == drawn[1] - 8
    # Past the band of the sky on one line, the days 13 px shorter still (their icons 4 px smaller, their foot 9 px shorter).
    assert heights(render(ANGOULEME, squeeze=500)["home"]) == [HOURS - 26 + SKY_H, DAYS - 52 + SKY_D + AM - 13]  # no chance per hour


def test_a_home_page_still_too_tall_with_the_sky_on_one_line_is_drawn_tighter() -> None:
    """Since the days say their sunshine and their rain again (2026-12-12, 31 px), a phone's card was 10 to 24 px too short
    with everything else at its tightest: past the band of the sky on one line, the blocks 4 px apart (6 before), the pill of the
    season 4 px of padding (7), the icons of the days 30 px (34) and the wind of the days right under their amount."""
    point = with_sunshine(ANGOULEME, [6.0] * 10)
    line = render(point, squeeze=60)["home"]  # rest 20: the band on one line, not tighter
    tight = render(point, squeeze=100)["home"]  # rest 60
    assert "gap:6px" in line and "gap:4px" in tight and "7px 12px" in line and "4px 12px" in tight
    assert 'bloc aere tasse' not in line and 'bloc aere tasse' in tight
    days = lambda page: page.split('data-defil="d"')[1]  # noqa: E731
    assert '<svg width="34" height="34"' in days(line) and '<svg width="30" height="30"' in days(tight)
    assert heights(tight)[1] == heights(line)[1] - 13 and heights(tight)[0] == heights(line)[0]
    assert sun_lines(days(tight))[:3] == ["6 h"] * 3 and "sec" in text(days(tight))


def test_a_home_page_still_over_at_its_tightest_brings_its_blocks_closer_then_flattens_the_days() -> None:
    """The rain of the hour and the pill of the season at once (the demo recorded on 2026-12-15): at its tightest a phone's card
    was still 5 px over at Biarritz, 10 at Chamonix at 300 px (the pill on two lines), and scrolled. What the card measures over
    once the page is tight goes to the gaps between its blocks (4 px, 2 at least), then to the curve of the days (18 px at
    most, 12 until the headers of the strips of 2026-12-20), then to the hours (18 px at most); a page tight at once is drawn as
    before, and the words of the blocks stay as they are."""
    point = with_sunshine(ANGOULEME, [6.0] * 10)
    out = render(point, squeeze=100, again=(100, 103, 120, 1000))  # tight (rest 60), then 0, 3, 20 and 900 px over in all
    tight, same, closer, flatter, flattest = out["home"], *out["again"]
    gap = lambda page: int(re.search(r'<div class="pile" style="gap:(\d+)px">', page).group(1))  # noqa: E731
    assert [gap(p) for p in (tight, same, closer, flatter, flattest)] == [4, 4, 3, 2, 2]  # five gaps: 1 px closer each gives 5
    days = [heights(p)[1] for p in (tight, same, closer, flatter, flattest)]
    assert days == [days[0]] * 3 + [days[0] - 10, days[0] - 18]  # 20 px: 10 from the gaps, 10 from the days; never more than 18
    hours = [heights(p)[0] for p in (tight, same, closer, flatter, flattest)]
    assert hours == [hours[0]] * 4 + [hours[0] - 18]  # the hours as they were, until the days have nothing left
    assert text(tight) == text(flattest)
    assert heights(render(point, squeeze=1000)["home"]) == heights(tight)  # tight at once: nothing measured over after it


GAP = re.compile(r'<div class="pile" style="gap:(\d+)px">')


def test_past_the_days_the_hours_of_the_clouds_give_their_veil_then_their_curve() -> None:
    """Snow in the hour, the pill of the avalanches on two lines and the hours of the clouds (the demo recorded on 2026-12-22):
    the card was 7 px over at 300 px, 13 with the wind in a curve, with nothing left to give back. The hours do: the veil of
    their rain first (10 of its 30 px), then their curve, 8 px at most, never flat; with a rain that has no veil, the curve alone."""
    point = with_sunshine(ANGOULEME, [6.0] * 10)
    # Five gaps: 10 px, and the days 18: what is over 28 px comes from the hours.
    out = render(point, squeeze=100, again=(128, 135, 141, 300))["again"]
    first = heights(out[0])
    assert [first[0] - heights(p)[0] for p in out] == [0, 7, 13, 18] and len({heights(p)[1] for p in out}) == 1
    curve = lambda page: page.split('data-defil="h"')[1]  # noqa: E731
    line = lambda page: re.search(r'<path d="([^"]+)" fill="none" stroke="url\(#[^"]+" stroke-width="4"', curve(page)).group(1)  # noqa: E731
    assert line(out[1]) == line(out[0]) != line(out[2])  # 7 px: the veil alone
    ys = [float(y) for y in re.findall(r"[ ,](-?[\d.]+)(?= |C|$)", line(out[3]))]
    assert max(ys) - min(ys) > 5  # still a curve, not a flat line
    ribbon = render(point, squeeze=100, again=(128, 300), config={"rain_style": "ribbon"})["again"]
    assert heights(ribbon[0])[0] - heights(ribbon[1])[0] == 8
    assert text(out[0]) == text(out[3])


def test_days_at_their_least_height_leave_what_is_missing_to_the_hours_at_once() -> None:
    """The days in the drawn sky and the classic ones have no curve left to flatten on a tight page: counted as if they had, the
    card ran out of drawings still 4 px over."""
    point = with_sunshine(ANGOULEME, [6.0] * 10)
    for style in ("sky", "classic"):
        out = render(point, squeeze=130, again=(130, 144), config={"hours_style": "clouds", "days_style": style})["again"]
        assert [heights(out[0])[0] - heights(p)[0] for p in out] == [0, 4], style  # 14 px: 10 from the gaps, 4 from the hours


def test_a_home_page_without_the_band_of_the_sky_is_tighter_as_soon_as_it_is_measured_still_over() -> None:
    """The band of the sky on one line gives back 36 to 46 px before the page is drawn tighter; a page that does not show it waited
    for px it never had (3 to 4 px over in the snow of 2026-12-22, and nothing done about it)."""
    point = with_sunshine(ANGOULEME, [6.0] * 10)
    blocks = {"home_blocks": ["now", "rain_hour", "hours", "days", "season"]}
    gap = lambda page: int(GAP.search(page).group(1))  # noqa: E731
    bare = render(point, squeeze=60, again=(60, 63), config=blocks)["again"]  # rest 20, then 3 px measured over
    whole = render(point, squeeze=60, again=(60, 63))["again"]
    assert [gap(p) for p in bare] == [6, 4] and "4px 12px" in bare[1]
    assert [gap(p) for p in whole] == [6, 6]  # with the band, as before


def test_the_gusts_of_the_days_have_their_own_line_in_the_columns_and_go_once_the_curves_are_at_their_flattest() -> None:
    """The line of the gusts under the wind of a day is 16 px of its column (it went past its bottom, seen on 2026-11-27); once
    both curves are at their flattest and the page is still too tall, the days leave it out (the gusts stay on Details)."""
    # Angoulême has gusts on two days and a pill of the season, which flattens the curves by 38 px on a narrow card: 40 px more
    # and both are at their flattest (26 and 52 px), one more and the days leave their gusts out.
    days = lambda page: text(page).split("10 jours", 1)[1]  # noqa: E731
    home, flattest, over = (render(ANGOULEME, squeeze=s)["home"] for s in (0, 40, 41))
    assert home.count('class="pc rf"') == 2 and "raf." in days(home)
    assert heights(home) == [HOURS - 13 + SKY_H, DAYS + 16 - 25 + SKY_D + AM]
    assert flattest.count('class="pc rf"') == 2 and heights(flattest) == [HOURS - 26 + SKY_H, DAYS + 16 - 52 + SKY_D + AM]
    assert 'class="pc rf"' not in over and "raf." not in days(over)
    assert heights(over) == [HOURS - 26 + SKY_H, DAYS - 52 + SKY_D + AM]


def test_on_a_phone_now_stands_in_a_column_with_its_gauges_beside() -> None:
    """Sketch A of 2026-12-01: four gauges beside now. On a phone's card (under 448 px inside) now is a column, icon and
    temperature over the words, which leaves the gauges the room of their words (measured on the demo, 300 to 480 px); from 448 px
    now is a line and the gauges 212 px wide, 220 px on a card of 520 px or more ("NW · gusts 44" went 0.3 px past its gauge, which put the four of
    them under now and the page 19 px over, 2026-12-22); under 340 px, all a little smaller."""
    for width in (339, 374, 412):
        home = render(ANGOULEME, width=width)["home"]
        assert '<div class="now col">' in home and ('class="jauges petites mini"' in home) == (width < 340)
        now = text(home.split('class="ciel')[0])
        assert "Bruine faible" in now and "ressenti 8°" in now and "12 km/h" in now and "SO · raf. 22" in now
    wide = render(ANGOULEME, width=480)["home"]
    assert '<div class="now col">' not in wide and '<div class="jauges" style="width:212px">' in wide
    for width in (520, 560, 608):
        assert '<div class="jauges" style="width:220px">' in render(ANGOULEME, width=width)["home"], width


def test_a_text_of_now_measured_cut_puts_the_gauges_under_it_in_a_row() -> None:
    """A longer word than in French or another font is measured by the card itself (`_render`): the gauges go under now, four in
    a row."""
    home = render(ANGOULEME, lang="en", width=412)["home"]
    assert 'class="jauges petites"' in home and "SW · gusts 22" in text(home)
    less = render(ANGOULEME, lang="en", width=412, now_less=1)["home"]
    assert '<div class="jauges quatre">' in less and '<div class="now col">' not in less and "feels like 8°" in text(less)


def day_names(html: str) -> list[str]:
    """The names of the days, in the headers of their columns (since 2026-12-20)."""
    return [text(b) for b in re.findall(r'<span class="ph[^"]*"[^>]*>(.*?)</span>', html.split('data-defil="d"', 1)[1])]


def test_the_day_columns_are_wide_enough_for_the_day_and_its_date() -> None:
    """Seen on the dashboard of the author on 2026-11-27: a card 339 px wide (a section of three on a desktop), seven columns of
    44 px, "Sam 28Dim 29" and "21 mm0,5 mm" touching; they said the day name alone. Since 2026-12-12 ("less crowded, like
    Meridien") a column of the days is 72 px or more where the card has room for four of them (60 px at the narrowest card):
    4 days in view at 339 px, 5 on a phone, the day and its date in each."""
    narrow = render(ANGOULEME, width=339)["home"]
    assert day_names(narrow)[:3] == ["Auj.", "Lun 23", "Mar 24"] and "serre" not in narrow
    assert 'data-defil="d"><div class="cols" style="width:767.5px' in narrow  # 10 days of 307 / 4 px
    wide = render(ANGOULEME, width=412)["home"]
    assert day_names(wide)[:3] == ["Auj.", "Lun 23", "Mar 24"] and "serre" not in wide
    assert '<div class="bloc aere">' in wide and ".aere .dh b{font-size:15px}" in CARD_FILE.read_text(encoding="utf-8")


def test_every_hour_has_a_column_wide_enough_to_say_it_whole() -> None:
    """Until 2026-12-12 a phone showed the hours by 2 in columns of 32 px, too narrow for "21:00" (English said "21"). Since then
    an hour has its own column of 52 px or more ("less crowded, like Meridien"): 7 in view on a phone, the hour said whole. The
    first hour of a day says the day's name: the hours go on over three days (from 2026-12-01), scrolled to. Since 2026-12-20
    the hour is in the header of its column, the first one the time of now."""
    hours = lambda html: [text(x) for x in re.findall(r'<span class="ph[^"]*"[^>]*>(.*?)</span>', html.split('data-defil="h"', 1)[1].split('data-defil="d"', 1)[0])]  # noqa: E731
    phone = render(ANGOULEME, lang="en", width=412)["home"]
    assert hours(phone)[:5] == ["21:20", "22:00", "23:00", "Mon", "01:00"]
    assert 'data-defil="h"><div class="cols" style="width:3908.6px' in phone  # 72 hours of 380 / 7 px
    assert hours(render(ANGOULEME, lang="en", width=1200)["home"])[:5] == ["21:20", "22:00", "23:00", "Mon", "01:00"]
    assert hours(render(ANGOULEME, width=412)["home"])[:5] == ["21 h 20", "22 h", "23 h", "Lun", "1 h"]


def day_cells(html: str) -> list[str]:
    """The bottom of each day column: the rain, its chance, the wind, the gusts."""
    return html.split('<div class="db">')[1:]


def day_wind(cell: str) -> str:
    return text(re.search(r'<span class="vt2"(?: style="[^"]*")?>(.*?)</span>', cell).group(1))


def day_gust(cell: str) -> str | None:
    found = re.search(r'<span class="pc rf"[^>]*>(.*?)</span>', cell)
    return text(found.group(1)) if found else None


def test_the_gust_of_today_is_left_out_when_below_the_wind_of_the_whole_day() -> None:
    """Today the gust is the one of the hours still to come, the wind the highest of the whole day: "33/24" read wrong. The wind
    says its unit and the gust goes on its own line (the "Calme" sketch chosen on 2026-11-27)."""
    cells = day_cells(render(ANGOULEME)["home"])
    assert day_wind(cells[0]) == "33 km/h" and day_gust(cells[0]) is None
    assert day_wind(cells[1]) == "13 km/h" and day_gust(cells[1]) == "raf. 25"
    assert day_gust(day_cells(render(ANGOULEME, lang="en")["home"])[1]) == "gusts 25"


def test_colour_only_where_it_says_something() -> None:
    """The "Calme" sketch: the temperatures keep the colour of their value; the rain is in the colours of the radar (sketch C of
    2026-12-01). Since sketch A of 2026-12-01 the wind of now is in its gauge, in the colour of its band (under 20 km/h: green).
    Since 2026-12-20 (the owner: "A, the digit coloured") the wind and the gust of the hours and of the days take the colour of
    their step from 20 km/h, grey under it (tests_ha/test_card_strip_colours.py); the gust of the hours of the clouds style is
    written 5 km/h or more above the wind, as in the classic style (the sketch chosen that day: "the veil", the wind in figures)."""
    home = render(ANGOULEME, width=412)["home"]
    now = home.split('class="tuile"')[0]
    assert '<b style="color:#CBD5DF">12<small> km/h</small></b><small>SO · raf. 22</small>' in now
    assert re.search(r'font-size:\d+px;color:#[0-9a-f]{6}">[0-9]+°', now)  # the temperature in its colour (a mix of the ramp)
    hours = home.split('class="cols"')[1]
    vt = re.findall(r'<div class="vt"><span[^>]*>(?:<svg.*?</svg>)?(\d+)</span>(.*?)</div>', hours)
    assert len(vt) == 72 and vt[0][0] == "12" and re.fullmatch(r'<small style="color:#[0-9A-Fa-f]{6};font-weight:700">raf\.&nbsp;22</small>', vt[0][1])
    assert all(("raf." in g) == (g != "") for _, g in vt)
    assert 'class="gauge"' not in home  # the gauge of the days of before
    css = CARD_FILE.read_text(encoding="utf-8")
    assert re.search(r"\n\.vt span\{[^}]*color:var\(--vc-t2\)", css) and re.search(r"\n\.vt2\{[^}]*color:var\(--vc-t2\)", css)
    # A strong gust, of an hour and of a day, in its colour.
    point = copy.deepcopy(ANGOULEME)
    for h in point["hourly"][:2]:
        h["wind_gust_kmh"] = 85.0
    for h in point["hourly"]:
        if h["time_utc"] >= 1_795_388_400 + 3 * 3600 and h["time_utc"] < 1_795_388_400 + 6 * 3600:
            h["wind_gust_kmh"] = 66.0
    stormy = render(point, width=412)["home"]
    of_hour = re.search(r'<small style="color:(#[0-9A-Fa-f]{6});font-weight:700">raf\.&nbsp;85</small>', stormy.split('class="cols"')[1])
    of_day = re.search(r'<span class="pc rf" style="color:(#[0-9A-Fa-f]{6});font-weight:700">raf\. 66</span>', stormy)
    assert of_hour and of_day and (of_hour.group(1), of_day.group(1)) == ("#eaafe0", "#f8acbd")  # the steps of 75 and 62 km/h, readable
    cells = day_cells(home)
    assert day_wind(cells[0]) == "33 km/h" and re.search(r'<span class="vt2" style="color:#[0-9A-Fa-f]{6}">', cells[0])  # 30 km/h step
    assert '<span class="vt2">' in cells[1]  # 13 km/h: under the first step, the colour of the text


def test_on_narrow_day_columns_the_wind_keeps_its_unit_and_loses_its_arrow() -> None:
    """339 px, the dashboard of the author: "↖ 11 km/h" came within 3 px of its neighbour; on a 412 px phone "↖ 28 km/h"
    touched the ring of today's column. The arrow only where the line stays 4 px off it; the direction is in the hours. Since
    2026-12-12 the columns of the days are 72 px or more from a card of 322 px: the arrow is there from 339 px, and "↖ 105 km/h"
    loses its arrow on the narrowest cards (290 px, four columns of 64 px)."""
    def arrows(point: dict[str, Any], width: int) -> list[bool]:
        found = [re.search(r'<span class="vt2"(?: style="[^"]*")?>(.*?)</span>', c) for c in day_cells(render(point, width=width)["home"])]
        return [m is not None and "<svg" in m.group(1) for m in found]

    cells = day_cells(render(ANGOULEME, width=339)["home"])
    assert day_wind(cells[1]) == "13 km/h"
    assert arrows(ANGOULEME, 339)[1] and arrows(ANGOULEME, 412)[1] and arrows(ANGOULEME, 480)[1]
    gale = copy.deepcopy(ANGOULEME)
    gale["daily"][1]["wind_max"] = 105  # "↖ 105 km/h" is 7 px wider
    assert arrows(gale, 339)[1]
    assert not arrows(gale, 290)[1] and day_wind(day_cells(render(gale, width=290)["home"])[1]) == "105 km/h"


def test_the_redrawn_pages_set_their_own_line_height_and_the_rain_tile_drops_the_times_it_has_no_room_for() -> None:
    """Home Assistant gives its text a line height of 1.6, which made the home page of the fixed card scroll on a phone."""
    css = CARD_FILE.read_text(encoding="utf-8")
    assert re.search(r"\n\.pile\{[^}]*line-height:normal", css)
    assert re.search(r"\n:host\{display:block\}", css)  # not the height of a panel view: the card is 824 px high
    assert "@container (max-width:130px){.tuile .tl span:nth-child(2){display:none}}" in css
    assert "@container (max-width:80px){.tuile .tl{display:none}}" in css
    # its second line ("Prochaine pluie après-demain vers 6 h") goes on two lines rather than ending in "…"
    assert re.search(r"\.tuile \.tt small\{[^}]*-webkit-line-clamp:2", css)


def test_home_says_now_the_rain_of_the_hour_the_hours_and_the_days_without_credits() -> None:
    out = render(ANGOULEME)
    home = text(out["home"])
    assert "Bruine faible" in home and "ressenti 8°" in home and "83 % très humide" in home
    assert "1021 ↗ beau temps" in home and "Assez bon air" in home and "UV faible" in home
    assert "Rafales" not in home  # the gust to come left the home page with sketch A (2026-12-01); the days and Details say gusts
    assert "Pas de pluie dans l’heure" in home and "Prochaine pluie vers 22 h 20" in home  # AROME-PI from 22:15, after the dry hour
    assert "72 h · heure par heure" in home and "10 jours" in home and "Auj." in home  # "· max et min" left out under 352 px
    assert "10 jours · max et min" in text(render(ANGOULEME, width=412)["home"])
    assert "Données" not in home
    # A column per hour (72 hours, 6 in view at 374 px) and per day (10, 4 in view); the current one and today ringed (the ring
    # over its column since 2026-12-20, under the header and the tile both).
    assert out["home"].count('class="cl"') == 72 + 10 + 2 and out["home"].count("box-shadow:inset") == 2


def test_on_a_wall_screen_the_hours_go_one_by_one_over_ten_days() -> None:
    home = render(ANGOULEME, width=1200)["home"]
    assert "72 h · heure par heure" in text(home) and "10 jours · max et min" in text(home)
    assert home.count('class="cl"') == 72 + 10 + 2  # and the two rings


def columns(html: str) -> str:
    """The styles of the columns only (the legend above them shows the whole ramp)."""
    return " ".join(re.findall(r'class="cl" style="([^"]*)"', html)).lower()


def test_the_glow_of_a_column_follows_its_sun() -> None:
    """Navy at night, grey under a cloudy sky, gold under the sun (the "Lueur" of the sketches, dark theme)."""
    assert "#6f8fe0" in columns(render(ANGOULEME)["home"])  # the evening hours
    point = copy.deepcopy(ANGOULEME)
    point["coordinates"] = None  # with a place, the hour in progress follows its sun, down in this evening
    for h in point["hourly"]:
        h.update(is_day=True, cloud_cover_pct=0)
    sunny = columns(render(point)["home"])
    assert "#ffc94a" in sunny and "#6f8fe0" not in sunny


def test_snow_is_said_as_snow() -> None:
    """The kind of now is AROME-PI's quarter hour under way, else the weather of now: at Chamonix's read AROME-PI says rain from
    20:15 to 20:30 UTC (its step ends at its time), the weather of now snow (73)."""
    assert "Il pleut" in text(render(CHAMONIX)["home"])
    point = copy.deepcopy(CHAMONIX)
    del point["short_term"]
    home = text(render(point)["home"])
    assert "Il neige" in home and "modérée" in home


def test_an_hour_without_precipitation_leaves_the_kind_to_the_weather_now() -> None:
    """The case the review of vigie-web#413 found: the hour of now overcast (3) while the API sets snow now (71, under 0.5 °C).
    The card said « Il pleut »; a code of no precipitation says nothing of the kind, the weather now does. An hour of rain (61)
    still comes first, and an hour without a code leaves it to the weather now as well."""

    def home(hour_code: int | None) -> str:
        point = copy.deepcopy(CHAMONIX)
        del point["short_term"]
        point["current"]["weather_code"] = 71
        hour = next(h for h in point["hourly"] if h["time_utc"] <= EVENING < h["time_utc"] + 3600)
        hour["weather_code"] = hour_code
        return text(render(point)["home"])

    assert "Il neige" in home(3) and "Il pleut" not in home(3)
    assert "Il neige" in home(None)
    assert "Il neige" in home(45) and "Il neige" in home(48)  # fog and rime fog: no precipitation either
    assert "Il pleut" in home(61)  # the hour of the answer before the weather now, as the site reads it


def test_details_give_the_rain_until_tomorrow_noon_the_three_magnifiers_and_the_chances() -> None:
    details = text(render(ANGOULEME)["details"])
    assert "La pluie d’ici demain midi" in details and "Sec → 22 h 20" in details and "Pluie → 23 h 45" in details and "Sec → 12 h" in details
    assert "Dans l’heure · toutes les 5 min" in details and "radar PIAF · mm/h" in details
    assert "Jusqu’à 2 h · par quart d’heure" in details and "Heure par heure" in details  # the end of its last step
    assert "Chances par 3 h" in details and "35 scénarios PE-AROME" in details
    assert "Pluie ≥ 1 mm" in details and "Rafales ≥ 56" in details and "Orage" in details
    assert "Neige ≥ 1 mm" not in details and "Rafales ≥ 93" not in details  # none of the windows has some
    assert "grêle" not in details  # on a phone, hail and visibility only when there is some
    assert "grêle : non · visibilité : bonne" in text(render(ANGOULEME, width=480)["details"])
    assert "Données : Météo-France" in details  # the credits stay on this page


def test_details_keep_the_notice_of_eumetsat_when_the_answer_carries_it() -> None:
    """The clouds of now seen by Meteosat (ADR 0134): the notice as `app/attribution.py` writes it, with the year of the answer."""
    notice = "Contains modified EUMETSAT Meteosat Cloud Mask 2026"
    assert notice.replace("2026", "[Year]") in (Path(__file__).parents[1] / "app" / "attribution.py").read_text(encoding="utf-8")
    said = f"{notice} (https://view.eumetsat.int, CC BY 4.0). The cloud cover of now and of the next hours is worked out by Vigie from this image and the forecast"
    seen = {**ANGOULEME, "weather_attribution": f"{ANGOULEME['weather_attribution']} | {said}"}
    assert f"PE-AROME) · {notice} · relayées par Vigie" in text(render(seen)["details"])
    assert "EUMETSAT" not in text(render(ANGOULEME)["details"])  # an answer that did not use the image


def test_details_add_the_rows_of_snow_and_of_strong_gusts_when_there_are_some() -> None:
    details = text(render(CHAMONIX)["details"])
    assert "Neige ≥ 1 mm" in details and "Rafales ≥ 93" in details and "Pluie et neige → 12 h" in details


def test_a_dry_half_hour_between_two_rains_is_part_of_the_rain() -> None:
    """Biarritz at its read, the nowcast from its 5-minute boundary: PIAF, then AROME-PI by quarter hour (each step ending at its
    `time_utc`)."""
    point = copy.deepcopy(BIARRITZ)
    point["rain_nowcast"]["start_utc"] = BIARRITZ_READ - BIARRITZ_READ % 300
    details = text(render(point, now=BIARRITZ_READ)["details"])
    assert "Sec → 14 h 50" in details and "Pluie faible → 15 h 45" in details and "Accalmie → 17 h 15" in details
    assert "Pluie → 18 h 30" in details and "Pluie → 17 h 30" not in details  # 17:30 to 18:00 dry: one rain
    assert "maint." in details and "14 h 50" in details  # the first rain of the hour is labelled


def test_the_same_in_english() -> None:
    out = render(ANGOULEME, lang="en")
    assert "No rain in the next hour" in text(out["home"]) and "Rain until tomorrow noon" in text(out["details"])
    assert "Today" in text(out["home"]) and "Chances per 3 h" in text(out["details"])


def test_the_warning_pill_names_the_phenomenon() -> None:
    warnings = {"max_level": "orange", "vigilances": [{"level": "yellow", "phenomenon": "rain"}, {"level": "orange", "phenomenon": "wind"}]}
    assert "Vent orange" in text(render(ANGOULEME, warnings=warnings)["header"])
    assert "Orange wind" in text(render(ANGOULEME, warnings=warnings, lang="en")["header"])
    unread = {"max_level": None, "note": None, "vigilances": [], "warnings_read": False}
    assert "Vigilances inconnues" in text(render(ANGOULEME, warnings=unread)["header"])
    assert "Vigilance jaune" in text(render(ANGOULEME, warnings={"max_level": "yellow"})["header"])  # no phenomenon given


def test_details_are_shown_only_where_there_is_something_to_draw() -> None:
    assert "details" in render(ANGOULEME)["pages"]
    point = copy.deepcopy(ANGOULEME)
    del point["short_term"], point["probabilities"]
    assert "details" in render(point)["pages"]  # in France the nowcast and the hours are enough
    assert "details" not in render(recorded("point_tokyo_2026-11-22.json"))["pages"]


def with_sunshine(point: dict[str, Any], hours: list[float | None]) -> dict[str, Any]:
    """The answer with the hours of sunshine of its days (`sunshine_h`, from 2026-11-27); the recorded answers have none."""
    out = copy.deepcopy(point)
    for i, day in enumerate(out["daily"]):
        day["sunshine_h"] = hours[i] if i < len(hours) else None
    return out


def sun_lines(html: str) -> list[str]:
    return [text(x) for x in re.findall(r'<span class="ds"[^>]*>(.*?)</span>', html)]


def test_the_hours_of_sunshine_are_under_the_days_and_in_the_figures_of_a_day() -> None:
    """Under the icons of the days of the home page since 2026-12-12 (the owner's choice), under an hour in minutes, the days the answer
    gives none an empty line; on the page of a day, among its figures (tests_ha/test_card_day.py)."""
    out = render(with_sunshine(ANGOULEME, [2.0, 1.0, 4.2, 0.5, 0.0, 5.0, 7.3]), width=412)
    assert sun_lines(out["home"]) == ["2 h", "1 h", "4 h", "30 min", "0 h", "5 h", "7 h", "", "", ""] and "soleil · pluie" not in text(out["home"])
    assert "<small>Soleil</small><b>2&nbsp;h</b>" in out["details"].replace("2 h", "2&nbsp;h")


def test_the_days_whose_sunshine_is_unknown_say_none() -> None:
    assert "Soleil" not in text(render(ANGOULEME)["details"])  # the recorded answer: no hours of sunshine at all
    # The home page: the line of sunshine under the icons of the days (15 px) only where the answer gives some.
    bare, sunny = heights(render(ANGOULEME)["home"]), heights(render(with_sunshine(ANGOULEME, [2.0] * 10))["home"])
    assert sunny == [bare[0], bare[1] + 15] and 'class="ds"' not in render(ANGOULEME)["home"]


def test_the_glow_of_a_day_follows_its_share_of_sunshine_when_the_answer_gives_it() -> None:
    """Gold for a day of sun, grey for a day without, whatever the cloud cover of its hours says (it is only an estimate)."""
    def day_columns(point: dict[str, Any]) -> list[str]:
        return re.findall(r'class="cl" style="([^"]*)"', render(point)["home"].split('data-defil="d"')[1])
    def top(style: str) -> tuple[int, int, int, int]:  # the colour at the top of the column, "#rrggbbaa"
        h = re.search(r"#([0-9a-f]{8}) 0%", style.lower()).group(1)
        return tuple(int(h[k:k + 2], 16) for k in (0, 2, 4, 6))
    columns = day_columns(with_sunshine(ANGOULEME, [None, 8.5, 0.0]))
    sunny, grey = top(columns[1]), top(columns[2])  # 8.5 h of the 9 h of daylight of late November, and 0 h
    assert sunny[3] > 2 * grey[3]  # the glow of a day of sun is far stronger
    assert sunny[0] - sunny[2] > 120 and abs(grey[0] - grey[2]) < 40  # and gold, where a day without sun stays grey


def with_amounts(point: dict[str, Any], amounts: dict[int, float], kind: str | None = None) -> dict[str, Any]:
    """The point with an amount for each quarter hour of AROME-PI (made-up values: the steps not given are dry, 0 mm)."""
    point = copy.deepcopy(point)
    for i, step in enumerate(point["short_term"]["steps"]):
        step["rain_mm"] = amounts.get(i, 0.0)
        if kind and i in amounts:
            step["precipitation"] = kind
    return point


def test_the_amount_of_a_rain_of_quarter_hours_takes_the_colour_of_its_mean_rate() -> None:
    """As the website writes every amount (vigie-web#430), in the class of the radar of its rate: 0.8 mm in two quarter hours is
    1.6 mm/h (the class of 1 mm/h), 0.4 mm in three about 0.5 mm/h. The card wrote them all in the one blue of the rain."""
    tones = colours()["dark"]["tones"]["rain"]  # at 0.1, 0.5, 1, 2, 4, 8, 16 and 32 mm/h
    details = render(with_amounts(ANGOULEME, {4: 0.5, 5: 0.3, 7: 0.2, 8: 0.1, 9: 0.1}))["details"]
    assert f'top:45px;color:{tones[2]}">0,8 mm</span>' in details
    assert f'top:45px;color:{tones[1]}">0,4 mm</span>' in details


def test_with_the_amounts_the_quarter_hours_are_bars_and_each_rain_says_its_amount() -> None:
    """Angoulême in the evening: rain at the 5th and 6th quarter hours, then from the 8th to the 10th (AROME-PI)."""
    details = render(with_amounts(ANGOULEME, {4: 0.5, 5: 0.3, 7: 0.2, 8: 0.1, 9: 0.1}))["details"]
    assert details.count('class="q15"') == 19 and 'class="run"' not in details
    assert ">0,8 mm<" in details and ">0,4 mm<" in details
    assert ">0.8 mm<" in render(with_amounts(ANGOULEME, {4: 0.5, 5: 0.3}), lang="en")["details"]


def test_an_amount_of_snow_says_it_is_snow() -> None:
    assert ">neige · 0,8 mm<" in render(with_amounts(ANGOULEME, {4: 0.5, 5: 0.3}, "snow"))["details"]


def test_without_the_amounts_the_rain_keeps_its_periods() -> None:
    """An API from before the amounts: the strip of periods as before."""
    details = render(ANGOULEME)["details"]
    assert 'class="run"' in details and 'class="q15"' not in details


def test_light_amounts_make_a_light_rain() -> None:
    """0.1 mm a quarter hour is 0.4 mm/h: the rain of these quarter hours is light."""
    details = text(render(with_amounts(ANGOULEME, {4: 0.1, 5: 0.1, 7: 0.1, 8: 0.1, 9: 0.1}))["details"])
    assert "Pluie faible" in details


def test_a_dry_hour_before_a_rain_of_arome_pi_says_when_it_comes_and_how_much() -> None:
    """Angoulême in the evening: no rain in the hour; AROME-PI rains at its 5th and 6th quarter hours (22:15 to 22:45,
    each ending at its time), said from the end of the dry hour (22:20)."""
    home = render(with_amounts(ANGOULEME, {4: 0.5, 5: 0.3}))["home"]
    assert "Pluie à 22 h 20" in text(home) and "0,8 mm jusqu’à 22 h 45" in text(home)
    assert "Pas de pluie dans l’heure" not in text(home) and "Prochaine pluie" not in text(home)
    tile = home[home.index('class="bars"'):home.index('</span>', home.index('class="bars"'))]
    assert tile.count("<i ") == 19  # a bar per quarter hour of AROME-PI, up to its six hours
    english = text(render(with_amounts(ANGOULEME, {4: 0.5, 5: 0.3}), lang="en")["home"])
    assert "Rain at 22:20" in english and "0.8 mm until 22:45" in english



def test_the_bars_of_the_rain_tile_light_the_quarter_hours_that_rain_only() -> None:
    """The owner, 2026-12-13, on the app and the card: the bars of "Rain at 20:15" were lit for quarter hours of 0.01 mm that
    AROME-PI calls dry, while the hours stayed dry. One rule for the whole card (`rainsAt`): a quarter hour rains when it names
    a precipitation or brings 0.05 mm at least; a wet one without an amount is lit at the first class. A quarter hour that ends
    within the hour of the nowcast stays dark: the radar, the fresher, sees that hour dry (the head and the hours skip it too)."""
    point = with_amounts(ANGOULEME, {2: 0.3, 4: 0.5, 5: 0.3, 7: 0.01, 8: 0.0})
    steps = point["short_term"]["steps"]
    for i in (2, 4, 5, 7):
        steps[i]["precipitation"] = "rain" if i != 7 else "none"  # made up: the 8th quarter hour 0.01 mm, that AROME-PI calls dry
    steps[8].update(precipitation="drizzle", rain_mm=None)  # made up: drizzle without an amount
    home = render(point)["home"]
    tile = home[home.index('class="bars"'):home.index("</span>", home.index('class="bars"'))]
    heights = [float(h) for h in re.findall(r'<i style="height:([\d.]+)px', tile)]
    assert len(heights) == 19, heights
    assert heights[4] > 3 and heights[5] > 3 and heights[8] > 3, heights  # rain, rain, drizzle without an amount
    assert heights[7] == 3 and heights[6] == 3, heights  # 0.01 mm that AROME-PI calls dry, and a dry one
    assert heights[2] == 3, heights  # 0.3 mm from 21:45 to 22:00, within the dry hour of the nowcast (to 22:20)
    assert "Pluie à 22 h 20" in text(home)

def test_a_snow_of_arome_pi_is_said_as_snow() -> None:
    point = with_amounts(ANGOULEME, {4: 0.5, 5: 0.3}, "snow")
    assert "Neige à 22 h 20" in text(render(point)["home"])


def test_a_rain_within_the_hour_adds_the_amount_of_arome_pi() -> None:
    point = with_amounts(ANGOULEME, {1: 0.5, 2: 0.3})
    point["rain_nowcast"].update({"rate_5m_mm_h": [0.0, 0.0, 1.2, 2.0] + [0.0] * 8, "start_utc": EVENING - EVENING % 300})
    home = text(render(point)["home"])
    assert "Pluie dans environ 10 min" in home and "· 0,8 mm" in home


def test_without_the_amounts_or_without_rain_in_six_hours_the_tile_is_the_one_of_before() -> None:
    assert "Pas de pluie dans l’heure" in text(render(ANGOULEME)["home"])  # an API from before the amounts
    dry = with_amounts(ANGOULEME, {})
    for step in dry["short_term"]["steps"]:
        step["precipitation"] = "none"
    home = text(render(dry)["home"])
    assert "Pas de pluie dans l’heure" in home and "Pluie à" not in home
