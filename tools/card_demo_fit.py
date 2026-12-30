"""Check that the home, Sea, Place and Mountain pages of the dashboard card fit the card at every width it takes, on the answers of the online demo.

    python tools/build_card_demo.py _site
    python tools/card_demo_fit.py _site --out fit-captures

The demo (`demo/`, put together by `tools/build_card_demo.py`) draws the card of this commit without Home Assistant, in Home
Assistant's font and line height, on answers recorded at three public places: Biarritz (a beach), Chamonix (the mountains, with
a pill of the season: the avalanches) and Tokyo (abroad, the home page of the world). This script serves the built folder on
this machine, opens it in Chromium (Playwright) for each place, in French and in English, and sets the card from 300 to 720 px
wide (the widget of the Windows app is 300 px, a phone 340 to 400, a column of a desktop 339 to 560), then the home page from 640 to 960 px
(a section of a desktop's dashboard), its head judged too: no two of its parts on each other, no tab too narrow for its name or
its icon (`HEAD_CLASH`), with the card's pill and with the longest pill of a warning (`LONG_PILL`), this last
one from 300 to 480 px as well, beside a long date (`LONG_DATE`). The home page, in each style
of its forecasts (`forecast_style`: the clouds, then the classic tiles, then the drawn sky) and in some of its other settings
(with the line of a measured fog under now too, `FOG`; `VARIANTS`: the hours and the days in two styles, the tallest rain and wind of each style, the drawn sky in figures alone,
no band of the sky, the days alone), fails when:

- it scrolls, or the card grows (the card is 824 px high in a sections view, and as high as a longer page: `_grow` of the card;
  `_render` draws its home page again until it fits the 824 px);
- a text or a box goes past its left or right edge (the page hides what goes over, so it is cut off without an ellipsis); the
  strips of the hours and of the days scroll sideways, so only the strip itself is held inside the page, not what it scrolls to;
- a text of a block of columns (the hours, the days) goes under its bottom (the gusts of the days did, on 2026-11-27);
- from 340 px, a text is cut by an ellipsis or two neighbouring columns crowd (`CROWDED` of `tools/card_in_home_assistant.py`).

A place whose card has beaches (Biarritz) then shows its Sea page, each beach in its tab, from 340 to 720 px (on a phone also with
what the sea is made of in place of the activities, `+` in the report), judged the same way,
and a text cut by its ellipsis measured by a Range, to the fraction of a pixel (`CUT`), and no word of its ribbon on a bar of
the swell (`RIBBON_ON_BARS`). With two beaches, the row of their tabs
made it scroll on a phone's card, and words of its tiles were cut (seen on 2026-11-27). The Place page ("Lieu", sketch "A, synthèse
+ onglets" of 2026-12-19: the old Alerts, Place and Normal? pages) is judged tab by tab: its Summary must fit the card without
growing from 360 px (a phone's card) to 720 px (`SUMMARY_FROM`; narrower, the card grows: the widget of the Windows app, 300 px,
shows the home page only), its Climate tab (the old Normal? page, the thermometer of the month, sketch D of 2026-11-29) from 300 to
720 px, and every other tab keeps its text inside the card (the tabs Water & Soil and Risks are long: the card grows). The Mountain
page of a place that has one (Chamonix) is judged the same way, each of its three tabs (Area, Avalanche, Altitude) at every width:
they are long, so the card grows (its Altitude tab put "yesterday" 0.9 px past the card at 300 px in English, unseen while this
script did not open the page: review of 2026-12-19). No page scrolls inside the card: the table of the Area tab was cut at its last
row on a dashboard (2026-12-20); the card is as high as such a page.

Home Assistant draws its cards in Roboto, and so does the demo: it serves the files of Home Assistant's frontend
(`demo/fonts/roboto/`), a Roboto installed on the machine first, as Home Assistant does. Without either, a browser draws the card
in the machine's own font (Segoe UI on Windows, DejaVu Sans on Linux), wider, which cuts what Home Assistant does not. The script
says which font it measured in, and whether the demo served it; `--need-roboto` (the CI, whose machine has no Roboto of its own:
what a visitor without it sees) fails without Roboto. A capture of the card is kept in `--out` for each failure. The `card` job of the Home Assistant workflow stays the reference
in Home Assistant's own frontend (Biarritz, 390 and 1280 px); this one covers the widths and the places that job does not
(Chamonix scrolled by 13 px from 300 to 380 px wide, and Tokyo's pill went 30 px past the edge, at every width: seen on
2026-11-27). Standard library and Playwright only; nothing leaves this machine.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
import threading
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

# The same rule of a cut or crowded text as the job in a real Home Assistant.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from card_in_home_assistant import CROWDED  # noqa: E402

PLACES = ("biarritz", "chamonix", "tokyo")
LANGS = ("fr", "en")
# The styles of the forecasts of the home page (`FORECAST_STYLES` of the card), the default first.
FORECAST_STYLES = ("clouds", "classic", "sky")
# The settings of the home page measured after the default (named in the report and the captures), each on top of the card's own:
# the other styles, the hours and the days in two styles each way, the tallest ways of the drawn sky (the ribbon, 11 px, and the
# curve of the wind, 8 px) and the days alone (the strip that grows the most; then in a card of the home page alone, as high as
# what it shows).
VARIANTS = (
    *((s, {"forecast_style": s}) for s in FORECAST_STYLES[1:]),
    ("sky-classic", {"hours_style": "sky", "days_style": "classic"}),
    ("classic-sky", {"hours_style": "classic", "days_style": "sky"}),
    ("sky-tall", {"forecast_style": "sky", "sky_rain": "ribbon", "sky_wind": "line"}),
    # The tallest rain and wind of the classic and clouds styles, and the drawn sky in figures alone (`rain_style`, `wind_style`).
    ("classic-tall", {"forecast_style": "classic", "rain_style": "columns", "wind_style": "line"}),
    ("clouds-tall", {"forecast_style": "clouds", "rain_style": "veil", "wind_style": "line"}),
    # Without the band of the sky, which gives back the most on a tight page.
    ("no-band", {"hours_style": "clouds", "days_style": "sky", "home_blocks": ["now", "rain_hour", "hours", "days", "season"]}),
    ("sky-figures", {"forecast_style": "sky", "rain_style": "figures", "wind_style": "figures"}),
    ("days", {"forecast_style": "sky", "home_blocks": ["days"]}),
    ("days-short", {"forecast_style": "sky", "home_blocks": ["days"], "pages": ["home"]}),
)
WIDTHS = (300, 320, 340, 360, 390, 420, 480, 560, 720)
LOOK_WIDTHS = tuple(w for w in WIDTHS if w <= 480 or w == 720)  # the phones, and the widths the page offers (`#widths`)
# The home page of a wide card, its head judged too (`HEAD_CLASH`): a section of Home Assistant in a window of 1,100 to 1,280 px
# is 780 to 960 px wide; the head of a wide card starts at 650 px.
WIDE_WIDTHS = (640, 660, 700, 780, 830, 880, 960)
# The longest pill of a warning, in both languages ("Vagues-submersion orange", "Orange waves and flooding": 250 px), put on the
# home page of a wide card at each of these widths: it went past its column and squeezed the tabs to 24 px for icons of 20, at
# 660 px (2026-12-20).
LONG_PILL = r"""(c) => { const w = c._data.warnings || {}; c._dataKept = c._data;
  c._data = { ...c._data, warnings: { ...w, max_level: 'orange', vigilances: [{ id: 'fit', level: 'orange', phenomenon: 'coastal' }] } };
  c._render(); }"""
# A fog measured near the place (`measured_fog`, ADR 0123), made up here: a line more under now, the page as full as it was recorded.
# The nearest distance has the longest words. Metropolitan France only.
FOG = r"""(c) => { const now = Math.floor(Date.now() / 1000);
  const fog = { status: 'fog', distance_km: 0.3, measured_utc: now - 720, max_age_minutes: 30 };
  c._data = { ...c._data, point: { ...c._data.point, measured_fog: fog } }; c._render(); }"""
FOG_SHOWN = "(c) => c.shadowRoot.querySelectorAll('.page .brume-l').length"
FOG_PLACES = ("biarritz", "chamonix")
# The card's own settings and the tightest of `VARIANTS` (all of them fitted when the line was added, 2026-12-25).
FOG_STYLES = {"own": {}, **{s: v for s, v in VARIANTS if s in ("sky-tall", "classic-tall", "clouds-tall", "no-band")}}
# The same pill on a narrow card, beside a long date ("Mercredi 15 septembre", "Wednesday September 15"): it went over the day of
# the week up to 390 px, unseen (its column ends on the right, and what goes over its left does not count in `scrollWidth`; 2026-12-22).
# `LONG_DATE` puts that day of the week and that month in the head until `DATE_BACK`; the number of the day stays the one of the record.
NARROW_WIDTHS = tuple(w for w in WIDTHS if w <= 480)
LONG_DATE = r"""() => {
  const p = Intl.DateTimeFormat.prototype, kept = globalThis.__dateFormat ||= Object.getOwnPropertyDescriptor(p, 'format');
  const long = new Date(Date.UTC(2026, 8, 30, 12));
  Object.defineProperty(p, 'format', { ...kept, get() {
    const own = kept.get.call(this), o = this.resolvedOptions();
    return (o.weekday || o.month) && !o.day && !o.year && !o.hour ? () => own(long) : own;
  } });
}"""
DATE_BACK = "() => Object.defineProperty(Intl.DateTimeFormat.prototype, 'format', globalThis.__dateFormat)"
# A long name of a place, whole in the head of a page beside the longest pill, on a phone's card and on a wide one ("Chamonix-Mont-Bl…" on
# a phone of 360 px, seen on 2026-12-22): measured by a Range, and on its two lines. Only the name is judged there (`HEAD_CLASH` judges
# the rest of the head of a wide card, above). A card of a single page has no tabs beside its name.
LONG_NAMES = ("Saint-Jean-de-Luz", "Chamonix-Mont-Blanc")
NAME_WIDTHS = (360, 412, 700, 960)
NAME_CUT = r"""(c) => {
  const e = c.shadowRoot.querySelector('.entete .lieu>span,.entete .lh>b');
  if (!e) return ['no name of the place in the head'];
  const r = document.createRange(); r.selectNodeContents(e);
  return r.getBoundingClientRect().width > e.getBoundingClientRect().width + 0.5 || e.scrollHeight > e.clientHeight + 1
    ? [`the name of the place is cut: ${e.textContent}`] : [];
}"""
# Narrower, the card may end a long word with an ellipsis (it still fits, and puts nothing past its edges).
STRICT_FROM = 340
# The Sea page is measured from a phone's card up (the widget of the Windows app, 300 px, shows the home page only).
SEA_FROM = 340
# The Summary of the Place page must fit the card, without scrolling, from this width (its blocks are drawn tighter, step by step, by
# the height the card measured them over: `lieuLevel` of the card; below it the page scrolls).
SUMMARY_FROM = 360
# The tabs of the Mountain page (`MOUNTAIN_TABS` of the card), the one open first first.
MOUNTAIN_TABS = ("domain", "avalanche", "altitude")
# A text or a bordered box of the page past its left or right edge, measured on the text itself (a cell stretched to its
# column, or a label box wider than its text, hides where the text ends). A text its box ends with an ellipsis is not past
# the edge but cut, which the rule of a cut text judges.
PAST_EDGES = r"""(p) => {
  const pr = p.getBoundingClientRect(), out = [], range = document.createRange();
  const past = (b) => b.width > 0 && (b.right > pr.right + 0.5 || b.left < pr.left - 0.5);
  const ellipsis = (t) => {
    for (let e = t.parentElement; e && e !== p; e = e.parentElement) {
      if (getComputedStyle(e).textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 0.5) return true;
    }
    return false;
  };
  // A strip that scrolls sideways (the hours, the days) holds more than it shows: what is past its edges is scrolled to, and only
  // the strip itself must stay inside the page.
  const walk = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
  for (let t = walk.nextNode(); t; t = walk.nextNode()) {
    if (!t.textContent.trim() || ellipsis(t) || t.parentElement.closest('.defil')) continue;
    range.selectNodeContents(t);
    if (past(range.getBoundingClientRect())) out.push('text: ' + t.textContent.trim().slice(0, 30));
  }
  for (const e of p.querySelectorAll('*')) {
    const s = getComputedStyle(e);
    if (!(parseFloat(s.borderLeftWidth) || parseFloat(s.borderRightWidth)) || e.closest('.defil')) continue;
    if (past(e.getBoundingClientRect())) out.push('box: ' + (e.textContent || e.className).trim().slice(0, 30));
  }
  for (const d of p.querySelectorAll('.defil')) if (past(d.getBoundingClientRect())) out.push('strip: ' + d.dataset.defil);
  // A block of columns (the hours, the days) holds what it says: a text under its bottom crosses the ring of today's column.
  for (const cols of p.querySelectorAll('.cols')) {
    const bottom = cols.getBoundingClientRect().bottom, inside = document.createTreeWalker(cols, NodeFilter.SHOW_TEXT);
    for (let t = inside.nextNode(); t; t = inside.nextNode()) {
      if (!t.textContent.trim()) continue;
      range.selectNodeContents(t);
      const b = range.getBoundingClientRect();
      if (b.height > 0 && b.bottom > bottom + 0.5) out.push('under its columns: ' + t.textContent.trim().slice(0, 30));
    }
  }
  return out;
}"""


# A text that ends in an ellipsis on the Sea page: its own width, measured by a Range, is wider than its box, even by a fraction
# of a pixel (`scrollWidth` is rounded, and missed "pas tous les jours" cut by half a pixel, its ellipsis shown: 2026-11-27).
CUT = r"""(p) => {
  const out = [], range = document.createRange();
  for (const e of p.querySelectorAll('*')) {
    const s = getComputedStyle(e);
    if (s.textOverflow !== 'ellipsis' || s.overflowX === 'visible' || !e.textContent.trim()) continue;
    range.selectNodeContents(e);
    const box = e.getBoundingClientRect().width - parseFloat(s.borderLeftWidth) - parseFloat(s.borderRightWidth)
      - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight);
    const w = range.getBoundingClientRect().width;
    if (w > box + 0.05) out.push(`cut by ${(w - box).toFixed(1)} px: ` + e.textContent.trim().slice(0, 30));
  }
  return out;
}"""


# The head of the card (the clock or the place, the pill of a warning or of the season, the tabs): no two of its parts on each
# other, and none wider than its own box. The pill went over the tabs on a card of 780 to 880 px: its column shrank under it
# (Chamonix in the demo, a warning of wind in a real Home Assistant; seen on 2026-12-20).
HEAD_CLASH = r"""(c) => {
  const h = c.shadowRoot.querySelector('.entete');
  if (!h) return [];
  const parts = [...h.querySelectorAll('.horloge,.cote>*,.lieu,.pastille,.nav')].filter((e, i, all) => !all.some((o) => o !== e && o.contains(e)));
  const name = (e) => String(e.className.baseVal ?? e.className).split(' ')[0], out = [];
  parts.forEach((a, i) => parts.slice(i + 1).forEach((b) => {
    const A = a.getBoundingClientRect(), B = b.getBoundingClientRect();
    const dx = Math.min(A.right, B.right) - Math.max(A.left, B.left), dy = Math.min(A.bottom, B.bottom) - Math.max(A.top, B.top);
    if (dx > 0.5 && dy > 0.5) out.push(`head: ${name(a)} on ${name(b)} by ${dx.toFixed(1)} px`);
  }));
  for (const e of h.querySelectorAll('.cote,.lieu,.pastille')) {
    if (e.scrollWidth > e.clientWidth + 0.5) out.push(`head: ${name(e)} wider than its box by ${e.scrollWidth - e.clientWidth} px`);
  }
  // A tab of the bar beside them with less than 4 px on each side of its name or its icon (the card's own measure, `cramped`).
  for (const b of h.querySelectorAll('.nav button')) {
    const r = document.createRange();
    r.selectNodeContents(b);
    const w = r.getBoundingClientRect().width;
    if (w > b.clientWidth - 8 + 0.5) out.push(`head: a tab holds ${w.toFixed(1)} px in ${b.clientWidth} px`);
  }
  return out;
}"""


# A word of the ribbon of the Sea page (the 72 hours) on a bar of the swell: "Swell (m)" was written over the bars of a swell of
# 8 m (seen on 2026-12-20), and over those of the demo at most widths.
RIBBON_ON_BARS = r"""(c) => {
  const svg = [...c.shadowRoot.querySelectorAll('.page svg')].find((s) => (s.getAttribute('aria-label') || '').endsWith('72 h'));
  if (!svg) return [];
  const bars = [...svg.querySelectorAll('rect[rx="1.5"]')].map((q) => q.getBoundingClientRect());
  return [...svg.querySelectorAll('text')].flatMap((t) => {
    const a = t.getBoundingClientRect();
    const n = bars.filter((b) => b.left < a.right - 0.5 && b.right > a.left + 0.5 && b.top < a.bottom - 0.5 && b.bottom > a.top + 0.5).length;
    return n ? [`ribbon: "${t.textContent.slice(0, 30)}" on ${n} bar(s) of the swell`] : [];
  });
}"""


# Whether the page draws in Roboto, installed on this machine or served by the demo and loaded: a text in "Roboto, monospace" as
# wide as in monospace alone was drawn in the fallback. Run on the demo page, whose fonts are loaded before the card is drawn.
HAS_ROBOTO = r"""() => {
  const c = document.createElement('canvas').getContext('2d'), s = 'mmmmmmmmmmlllliiiiWW 0123456789';
  c.font = '40px monospace'; const mono = c.measureText(s).width;
  c.font = '40px Roboto, monospace'; return Math.abs(c.measureText(s).width - mono) > 0.5;
}"""


def set_width(page: Any, width: int) -> None:
    """Set the card's width, and wait until it has drawn itself again at it (its ResizeObserver), then measured its page."""
    page.evaluate("(w) => document.getElementById('frame').style.setProperty('--card-width', w + 'px')", width)
    page.wait_for_function("(w) => document.querySelector('vigie-card')._width === w", arg=width, timeout=10_000)
    page.wait_for_timeout(150)


# The Sea page drawn for the beach of rank `i` (its answer of `vigie/card/beach` in, its head drawn), not the page of before.
SHOWN_BEACH = r"""(i) => {
  const c = document.querySelector('vigie-card');
  return (c._beachIdx || 0) === i && c._beach?.spot?.id === c._config.beaches[i] && !!c.shadowRoot.querySelector('.page .lsc');
}"""


def show_beach(page: Any, i: int) -> None:
    """Show the beach of rank `i` on the Sea page: its tab when there are several."""
    tabs = page.locator("vigie-card").locator(".sch")
    if tabs.count() > i:
        tabs.nth(i).click()
    page.wait_for_function(SHOWN_BEACH, arg=i, timeout=10_000)
    page.wait_for_timeout(150)


# Pages known to go a little over the 824 px on the recorded answers, by their label, and by how much at most (none today): the card
# then grows by as much, nothing is cut. To be taken out as the card is corrected; every other page, and more than that, still fails.
CARD_HEIGHT = 824
KNOWN_OVER: dict[str, int] = {}
# What a visitor looks for first, at every place: the temperature and the days to come (Tokyo had neither, 2026-12-22).
HAS_WEATHER = r"""(c) => (c.shadowRoot.querySelector('.page').textContent.match(/-?\d+\s?°/g) || []).length >= 6"""

# What the page gives the card and says beside it, asked as the card asks (the Map page itself is not opened: its background comes
# from a server the demo must not depend on): a town of the summary (Paris) now and not later, a town around a place (Anglet) later
# too, a point of the sea neither; the summary whole, then no row for a card that holds it; and every option of the configuration in the YAML.
ANSWERS = r"""async (c) => {
  const at = [[48.85, 2.35], [43.5, -1.5], [0, -30]], ask = (now) => c._hass.callWS({ type: 'vigie/card/towns', at, ...(now ? { now } : {}) });
  const [now, later] = [(await ask(true)).towns, (await ask(false)).towns], wrong = [], warm = (v) => typeof v === 'number' && v > -60 && v < 60;
  if (!warm(now[0].now?.temp_c) || !warm(now[1].now?.temp_c) || Math.abs(now[0].now.time_utc - Date.now() / 1000) > 7200 || now[0].weather) wrong.push('the towns now');
  if (later[0].weather || !warm(later[1].weather?.current?.temp_c) || later[1].weather.daily.length < 4 || 'now' in later[1]) wrong.push('the towns later');
  if (now[2].now || now[2].weather || later[2].weather) wrong.push('a town where none was recorded');
  const whole = await c._hass.callWS({ type: 'vigie/card/towns_now' }), again = await c._hass.callWS({ type: 'vigie/card/towns_now', tag: whole.tag });
  if (!whole.rows.some((r) => r[0] === 48.85 && r[1] === 2.35 && warm(r[whole.fields.indexOf('temp_c')])) || again.rows !== null) wrong.push('the summary whole');
  const said = document.getElementById('yaml').textContent, apart = ['type', 'entry_id', '_pages', 'start_page'];
  const lost = Object.keys(c._config).filter((k) => !k.startsWith('_') && !apart.includes(k) && !new RegExp(`^${k}:`, 'm').test(said));
  return [...wrong, ...lost.map((k) => `${k} is not in the YAML`)];
}"""


def judge(
    page: Any,
    width: int,
    label: str,
    found: list[str],
    out: Path,
    problems: list[str],
    by_range: bool = False,
    may_grow: bool = False,
) -> str:
    """The page the card shows at this width: `found` and what scrolls, goes over its edges or is cut, kept in `problems`
    with a capture in `out`. `by_range`: a text cut by its ellipsis is measured by a Range (`CUT`). `may_grow`: a page that is
    long by nature (a tab of the Place or the Mountain page, the Surf and Wind tabs of the Sea page) makes the card as high as
    it; any other must fit the 824 px. No page scrolls inside the card."""
    card = page.locator("vigie-card")
    known = KNOWN_OVER.get(label, 0)
    over = card.locator(".page").evaluate("(p) => p.scrollHeight - p.clientHeight")
    if over > (1 if known else 0):
        found.append(f"scrolls by {over} px")
    grown = card.evaluate(
        "(c) => { const h = c.shadowRoot.querySelector('ha-card'); return h.classList.contains('grand') ? Math.round(h.getBoundingClientRect().height) : 0; }"
    )
    if grown and not may_grow and not (known and grown - CARD_HEIGHT <= known):
        found.append(f"the card grows to {grown} px")
    edges = card.locator(".page").evaluate(PAST_EDGES)
    found += [x if x.startswith("under") else f"past the edge, {x}" for x in edges]
    if width >= STRICT_FROM:
        found += card.locator(".page").evaluate(CROWDED)
        if by_range:
            found += card.locator(".page").evaluate(CUT)
    if found:
        problems.append(f"{label}: {'; '.join(found[:4])}")
        out.mkdir(parents=True, exist_ok=True)
        page.locator("#frame").screenshot(path=str(out / f"{label}.png"))
    if found:
        return "NO"
    return f"ok(+{grown - CARD_HEIGHT if grown else over})" if known and (grown or over > 0) else "ok"


def keys(page: Any) -> list[str]:
    """What the keyboard and the mouse do on the card, in a browser: the arrows on a strip, a day opened and left, the focus after a
    drawing, Escape on a menu. What the card decides is in ``tests_ha/test_card_keys.py``; the scroll and the focus are the browser's."""
    card, wrong = page.locator("vigie-card"), []
    focus = "(c) => { const a = c.shadowRoot.activeElement; return a && (Object.keys(a.dataset)[0] || a.className); }"
    strip = "(c) => Math.round(c.shadowRoot.querySelector('.defil[data-defil=\"d\"]')?.scrollLeft ?? -1)"

    def expect(what: str, got: Any, wanted: Any) -> None:
        if got != wanted:
            wrong.append(f"keyboard: {what}: {got!r}, not {wanted!r}")

    set_width(page, 480)
    card.evaluate("(c) => c._go('home')")
    # A strip is one stop of Tab: the arrows go from one of its columns to the next and bring it in view, Enter opens it.
    page.locator('vigie-card .defil[data-defil="d"] .vise').focus()
    for _ in range(7):
        page.keyboard.press("ArrowRight")
    for _ in range(20):  # the browser scrolls it smoothly
        if card.evaluate(strip) > 0:
            break
        page.wait_for_timeout(100)
    else:
        wrong.append("keyboard: the arrows on the strip of the days do not scroll it")
    expect("an arrow on the strip of the days, the page", card.evaluate("(c) => c._page"), "home")
    card.evaluate("(c) => c._render()")
    aimed = "(c) => c.shadowRoot.querySelector('.defil[data-defil=\"d\"] .vise') === c.shadowRoot.activeElement"
    expect("the strip drawn again, the focus", card.evaluate(aimed), True)
    left, shown = card.evaluate(strip), "(c) => [c._page, c._dayView && c._dayView.days.indexOf(c._dayView.day)]"
    page.keyboard.press("Enter")
    expect("Enter on the eighth day, the page and the day", card.evaluate(shown), ["details", 7])
    expect("a day opened, the focus", card.evaluate(focus), "dayName")
    page.keyboard.press("Escape")
    expect("Escape on a day, the page, the strip and the focus", [card.evaluate(shown)[0], card.evaluate(strip), card.evaluate(aimed)], ["home", left, True])
    # The mouse: a drag scrolls the strip and opens nothing, a click opens the day under it, wherever the strip is scrolled to.
    card.evaluate("(c) => c._go('home')")
    box = page.locator('vigie-card .defil[data-defil="d"]').bounding_box()
    x, y = box["x"] + box["width"] - 20, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 200, y, steps=8)
    page.mouse.up()
    expect("a drag on the days, the page", card.evaluate(shown)[0], "home")
    column = card.evaluate("(c, x) => { const s = c.shadowRoot.querySelector('.defil[data-defil=\"d\"]'); "
                           "return Math.floor((x - s.getBoundingClientRect().left + s.scrollLeft) / Number(s.dataset.cw)); }", x)  # fmt: skip
    page.mouse.click(x, y)
    expect("a click on a day after a drag, the page and the day", card.evaluate(shown), ["details", column])
    page.locator("vigie-card [data-day-back]").click()
    expect("the way back, the page", card.evaluate(shown)[0], "home")
    card.evaluate("(c) => c._go('place')")
    page.locator("vigie-card [data-pview]").nth(1).focus()
    page.keyboard.press("Enter")
    expect("a tab of the Place page, the focus", card.evaluate(focus), "pview")
    page.locator('vigie-card .nav [aria-selected="true"]').focus()
    page.keyboard.press("ArrowLeft")
    expect("an arrow on the tabs, the page", card.evaluate("(c) => c._page"), "details")
    expect("an arrow on the tabs, the focus", card.evaluate(focus), "go")
    # The menu of the places, not one of the Map page: its background comes from a server the demo must not depend on.
    card.evaluate("""(c) => {
      c._before = [c._saved, c._savedReady];
      c._saved = [{ id: 'a', name: 'A', lat: 45.9, lon: 6.8, icon: 'pin' }]; c._savedReady = true; c._go('home');
    }""")
    page.locator("vigie-card [data-at-menu]").focus()
    page.keyboard.press("Enter")
    page.locator("vigie-card .lieux-menu [data-at]").first.focus()
    page.keyboard.press("Escape")
    expect("Escape from a line of the places, the menu", card.evaluate("(c) => !!c._atMenuOpen"), False)
    expect("Escape from a line of the places, the focus", card.evaluate(focus), "atMenu")
    card.evaluate("(c) => { [c._saved, c._savedReady] = c._before; c._atMenuOpen = false; c._go('home'); }")
    return wrong


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 (the base's name)  the requests of the page are not news
        pass


def serve(folder: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    """Serve `folder` on a free port of this machine; the server and its address."""
    handler = functools.partial(_Quiet, directory=str(folder))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("site", type=Path, help="the folder written by tools/build_card_demo.py")
    parser.add_argument("--out", type=Path, default=Path("fit-captures"), help="where the captures of the failures go")
    parser.add_argument(
        "--need-roboto", action="store_true", help="fail when Roboto, Home Assistant's font, is missing"
    )
    args = parser.parse_args(argv)
    if not (args.site / "vigie-card.js").is_file():
        print(
            f"{args.site} has no vigie-card.js: run python tools/build_card_demo.py {args.site} first", file=sys.stderr
        )
        return 2
    server, base = serve(args.site)
    problems: list[str] = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            probe = browser.new_page()
            served: list[str] = []
            probe.on(
                "response",
                lambda r: served.append(r.url.rsplit("/", 1)[-1]) if "/fonts/" in r.url and r.ok else None,
            )
            probe.goto(f"{base}/index.html")
            probe.wait_for_function(
                "() => document.querySelector('vigie-card')?.shadowRoot?.querySelector('.page')", timeout=30_000
            )
            probe.evaluate("() => document.fonts.ready")
            roboto = probe.evaluate(HAS_ROBOTO)
            probe.close()
            if not roboto:
                note = (
                    "Roboto, the font of Home Assistant, is neither on this machine nor served by the demo "
                    "(demo/fonts/roboto/): the card is measured in this machine's own font"
                )
                if args.need_roboto:
                    print(note, file=sys.stderr)
                    browser.close()
                    return 2
                print(f"({note})")
            elif served:
                print(
                    f"(the card is measured in Roboto, the font of Home Assistant, served by the demo: {', '.join(sorted(served))})"
                )
            else:
                print("(the card is measured in Roboto, the font of Home Assistant, installed on this machine)")
            for place in PLACES:
                for lang in LANGS:
                    page = browser.new_page(viewport={"width": 1300, "height": 1100})
                    errors: list[str] = []
                    page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                    page.on("console", lambda m, errors=errors: errors.append(m.text) if m.type == "error" else None)
                    stored = json.dumps({"place": place, "look": "clouds", "theme": "dark", "lang": lang, "width": 480})
                    page.add_init_script(f"localStorage.setItem('vigie-demo', {json.dumps(stored)})")
                    page.goto(f"{base}/index.html")
                    page.wait_for_function(
                        "() => document.querySelector('vigie-card')?.shadowRoot?.querySelector('.page')", timeout=30_000
                    )
                    page.evaluate("() => document.fonts.ready")
                    row = []
                    card = page.locator("vigie-card")
                    if not card.evaluate(HAS_WEATHER):
                        problems.append(f"{place}_{lang}: no temperature or no days on the home page")
                    problems += [f"{place}_{lang}: {x}" for x in card.evaluate(ANSWERS)]
                    for width in WIDTHS:
                        set_width(page, width)
                        shown = card.evaluate("(c) => c._page")
                        found = [] if shown == "home" else [f"the page shown is {shown}, not home"]
                        row.append(
                            f"{width}:{judge(page, width, f'{place}_{lang}_{width}', found, args.out, problems)}"
                        )
                    print(f"{place} {lang}: {' '.join(row)}")
                    # Wider, as in a section of a desktop's dashboard, with its head (`HEAD_CLASH`).
                    row = []
                    for width in WIDE_WIDTHS:
                        set_width(page, width)
                        shown = card.evaluate("(c) => c._page")
                        found = [] if shown == "home" else [f"the page shown is {shown}, not home"]
                        found += card.evaluate(HEAD_CLASH)
                        row.append(
                            f"{width}:{judge(page, width, f'{place}_{lang}_wide_{width}', found, args.out, problems)}"
                        )
                    print(f"{place} {lang} wide: {' '.join(row)}")
                    # The same with the longest pill (`LONG_PILL`), then the card's own warnings back.
                    card.evaluate(LONG_PILL)
                    row = []
                    for width in WIDE_WIDTHS:
                        set_width(page, width)
                        card.evaluate("(c) => c._render()")
                        found = [] if card.evaluate("(c) => !!c.shadowRoot.querySelector('.entete .pastille')") else ["no pill"]
                        found += card.evaluate(HEAD_CLASH)
                        row.append(
                            f"{width}:{judge(page, width, f'{place}_{lang}_wide_pill_{width}', found, args.out, problems)}"
                        )
                    print(f"{place} {lang} wide, long pill: {' '.join(row)}")
                    # On a narrow card, beside a long date too.
                    page.evaluate(LONG_DATE)
                    row = []
                    for width in NARROW_WIDTHS:
                        set_width(page, width)
                        card.evaluate("(c) => c._render()")
                        found = [] if card.evaluate("(c) => !!c.shadowRoot.querySelector('.entete .pastille')") else ["no pill"]
                        found += card.evaluate(HEAD_CLASH)
                        row.append(
                            f"{width}:{judge(page, width, f'{place}_{lang}_narrow_pill_{width}', found, args.out, problems)}"
                        )
                    page.evaluate(DATE_BACK)
                    card.evaluate("(c) => { c._data = c._dataKept; c._render(); }")
                    print(f"{place} {lang} narrow, long pill: {' '.join(row)}")
                    # Long names of a place, on the home page and on another (its head has no clock), then alone on a card of one page.
                    if place == "chamonix":
                        named = card.evaluate("(c) => c._config")
                        row = []
                        for name in LONG_NAMES:
                            for one in (False, True):
                                settings = {"name": name, **({"pages": ["details"]} if one else {})}
                                card.evaluate("(c, [o, v]) => c.setConfig({ ...o, ...v })", [named, settings])
                                card.evaluate(LONG_PILL)
                                for width in NAME_WIDTHS:
                                    set_width(page, width)
                                    for shown in ("details",) if one else ("details", "home"):
                                        card.evaluate("(c, to) => { c._go(to); c._render(); }", shown)
                                        cut = card.evaluate(NAME_CUT)
                                        problems += [f"{place}_{lang}_{shown}_{width}{'_alone' if one else ''}: {x}" for x in cut]
                                        row.append(f"{width}:{'NO' if cut else 'ok'}")
                                card.evaluate("(c) => { c._data = c._dataKept; }")
                        card.evaluate("(c, o) => { c.setConfig(o); c._go('home'); }", named)  # as it was, for what comes next
                        lost = keys(page) if lang == LANGS[0] else []
                        problems += [f"{place} {lang}: {x}" for x in lost]
                        print(f"{place} {lang} keyboard: {'NO' if lost else 'ok'}")
                        print(f"{place} {lang} long names: {' '.join(row)}")
                    # The home page again in its other settings (`VARIANTS`), judged the same way; then the card's own again.
                    own = card.evaluate("(c) => c._config")
                    for style, settings in VARIANTS:
                        card.evaluate("(c, [o, v]) => c.setConfig({ ...o, ...v })", [own, settings])
                        row = []
                        for width in WIDTHS:
                            set_width(page, width)
                            shown = card.evaluate("(c) => c._page")
                            found = [] if shown == "home" else [f"the page shown is {shown}, not home"]
                            row.append(
                                f"{width}:{judge(page, width, f'{place}_{lang}_{style}_{width}', found, args.out, problems)}"
                            )
                        print(f"{place} {lang} {style}: {' '.join(row)}")
                    # And with a measured fog under now (`FOG`).
                    for style, settings in FOG_STYLES.items() if place in FOG_PLACES else ():
                        card.evaluate("(c, [o, v]) => c.setConfig({ ...o, ...v })", [own, settings])
                        card.evaluate(FOG)
                        row = []
                        for width in (*WIDTHS, *WIDE_WIDTHS):
                            set_width(page, width)
                            found = [] if card.evaluate(FOG_SHOWN) == 1 else ["no line of the fog"]
                            row.append(
                                f"{width}:{judge(page, width, f'{place}_{lang}_fog_{style}_{width}', found, args.out, problems)}"
                            )
                        print(f"{place} {lang} fog, {style}: {' '.join(row)}")
                    card.evaluate("(c, o) => c.setConfig(o)", own)
                    # And in the look the page opens with (the drawn sky and its options, `LOOKS` of `demo/demo.js`), chosen by its
                    # button as a visitor does: it is the card most of them see.
                    if page.locator("#looks").is_visible():
                        page.click("#looks button[data-value=sky]")
                        row = []
                        for width in LOOK_WIDTHS:
                            set_width(page, width)
                            look = card.evaluate("(c) => c._config.days_style")
                            found = [] if look == "sky" else ["not the look of the page"]
                            mark = judge(page, width, f"{place}_{lang}_look_{width}", found, args.out, problems)
                            row.append(f"{width}:{mark}")
                        print(f"{place} {lang} look of the page: {' '.join(row)}")
                        page.click("#looks button[data-value=clouds]")
                    # The Sea page of each beach the card is set to (one tab each), on a phone's card and wider.
                    beaches = card.evaluate("(c) => (c._config.beaches || []).length")
                    if beaches:
                        card.evaluate("(c) => c._go('sea')")
                        row = []
                        for width in (w for w in WIDTHS if w >= SEA_FROM):
                            set_width(page, width)
                            marks = []
                            for i in range(beaches):
                                show_beach(page, i)
                                found = [] if card.evaluate("(c) => c._page") == "sea" else ["not the Sea page"]
                                found += card.evaluate(RIBBON_ON_BARS)
                                mark = judge(
                                    page,
                                    width,
                                    f"{place}_{lang}_sea{i + 1}_{width}",
                                    found,
                                    args.out,
                                    problems,
                                    by_range=True,
                                )
                                # On a phone, what the sea is made of stands in for the activities when the waves or the
                                # swell are touched: judged the same way, then the activities back.
                                if card.evaluate("(c) => !!c.shadowRoot.querySelector('.page [data-sea-parts]')"):
                                    card.evaluate("(c) => { c._seaParts = true; c._render(); }")
                                    parts = (
                                        []
                                        if card.evaluate("(c) => !!c.shadowRoot.querySelector('.page .bmer')")
                                        else ["no parts of the sea"]
                                    )
                                    mark += "+" + judge(
                                        page,
                                        width,
                                        f"{place}_{lang}_sea{i + 1}_parts_{width}",
                                        parts,
                                        args.out,
                                        problems,
                                        by_range=True,
                                    )
                                    card.evaluate("(c) => { c._seaParts = false; c._render(); }")
                                # The page of a beach has three tabs (Beach, Surf, Wind) on the same hour: the two others are
                                # judged the same way, then Beach back. This is what the parts of the sea were on the page
                                # before it (its 24 checks stopped when it left that page).
                                # The Surf tab twice: its section, then the detail of it (distances, survey, profiles).
                                for tab, detail in (("surf", False), ("surf", True), ("wind", False)):
                                    card.evaluate("(c, [t, d]) => { c._seaTab = t; c._seaCut = d; c._render(); }", [tab, detail])
                                    found = (
                                        []
                                        if card.evaluate(
                                            "(c, t) => !!c.shadowRoot.querySelector(`.page [data-marine-tab=${t}][aria-pressed=true]`)",
                                            tab,
                                        )
                                        else [f"no {tab} tab"]
                                    )
                                    mark += "+" + judge(
                                        page,
                                        width,
                                        f"{place}_{lang}_sea{i + 1}_{tab}{'_detail' if detail else ''}_{width}",
                                        found,
                                        args.out,
                                        problems,
                                        by_range=True,
                                        may_grow=True,
                                    )
                                    card.evaluate("(c) => { c._seaTab = 'plage'; c._seaCut = false; c._render(); }")
                                marks.append(mark)
                            row.append(f"{width}:{'/'.join(marks)}")
                        print(f"{place} {lang} sea ({beaches} beaches): {' '.join(row)}")
                    # The Place page, where the card has one: each of its tabs at every width (the Climate tab, the old Normal? page, ran
                    # 13 px over at 300 px in French, unseen while it was measured from 340 px: 2026-11-29).
                    if card.evaluate("(c) => (c._visible || []).includes('place')"):
                        card.evaluate("(c) => c._go('place')")
                        tabs = card.evaluate("(c) => c._placeViews || []")
                        for tab in tabs:
                            row = []
                            for width in WIDTHS:
                                set_width(page, width)
                                card.evaluate("(c, t) => { c._placeView = t; c._render(); }", tab)
                                page.wait_for_timeout(100)
                                shown = card.evaluate("(c) => [c._page, c._placeView]")
                                found = [] if shown == ["place", tab] else [f"the page shown is {shown}, not the {tab} tab"]
                                label = f"{place}_{lang}_place_{tab}_{width}"
                                if tab == "summary" and width < SUMMARY_FROM:
                                    row.append(f"{width}:-")
                                    continue
                                grows = tab not in ("summary", "climate")
                                row.append(
                                    f"{width}:{judge(page, width, label, found, args.out, problems, by_range=True, may_grow=grows)}"
                                )
                            print(f"{place} {lang} place/{tab}: {' '.join(row)}")
                    # The Mountain page, where the card has one: each of its tabs at every width, long by nature (the card grows).
                    if card.evaluate("(c) => (c._visible || []).includes('mountain')"):
                        card.evaluate("(c) => c._go('mountain')")
                        for tab in MOUNTAIN_TABS:
                            row = []
                            for width in WIDTHS:
                                set_width(page, width)
                                card.evaluate("(c, t) => { c._mtnTab = t; c._render(); }", tab)
                                page.wait_for_timeout(100)
                                shown = card.evaluate(
                                    "(c, t) => [c._page, !!c.shadowRoot.querySelector(`.page [data-mtn-tab=${t}][aria-pressed=true]`)]",
                                    tab,
                                )
                                found = [] if shown == ["mountain", True] else [f"the page shown is {shown}, not the {tab} tab"]
                                label = f"{place}_{lang}_mountain_{tab}_{width}"
                                row.append(
                                    f"{width}:{judge(page, width, label, found, args.out, problems, by_range=True, may_grow=True)}"
                                )
                            print(f"{place} {lang} mountain/{tab}: {' '.join(row)}")
                    problems += [f"{place}_{lang}: the browser logged {e}" for e in errors]
                    page.close()
            browser.close()
    finally:
        server.shutdown()
    if problems:
        print(f"\nA page does not fit the card ({len(problems)}):", file=sys.stderr)
        for line in problems:
            print(f"  {line}", file=sys.stderr)
        return 1
    print(
        f"\nThe home page fits the card at {len(WIDTHS)} widths, and at {len(WIDE_WIDTHS)} wider with its head, in {len(VARIANTS) + 1} settings ({len(FORECAST_STYLES)} styles), for {len(PLACES)} places, in {len(LANGS)} languages;"
        " so do the Sea page of each beach of the demo from a phone's card up, the Summary of the Place page from 360 px, and its other tabs"
        " (the Climate tab at every width), and the three tabs of the Mountain page at every width."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
