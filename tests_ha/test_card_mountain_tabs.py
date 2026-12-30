"""The Mountain page in three tabs (Area, Avalanche, Altitude; sketch B of 2026-12-19, "like the Sea"): the Area tab's summary, its
ribbon of 72 hours under one cursor and the table of the hours centred on it, the tabs kept while the page stays, and what is not
drawn because nothing serves it. The page is drawn by Node outside a browser, like the other pages.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_mountain import AREA, EVENING, render, station
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

HOUR = EVENING - EVENING % 3600  # the hour under way: the first of the ribbon


def hours(answer: dict[str, Any], part: str = "top") -> list[dict[str, Any]]:
    return [h for h in answer[part]["hourly"] if h["time_utc"] >= HOUR][:72]


def test_the_three_tabs_and_what_each_holds() -> None:
    area, avalanche, altitude = (render(station(), tab=t)["page"] for t in ("domain", "avalanche", "altitude"))
    for page, open_tab in ((area, "domain"), (avalanche, "avalanche"), (altitude, "altitude")):
        assert page.count("data-mtn-tab=") == 3 and f'data-mtn-tab="{open_tab}" aria-pressed="true"' in page
    assert 'data-mtn-tab="domain" aria-pressed="true"' in render(station())["page"]  # the one open first
    assert 'data-mtn-tab="domain" aria-pressed="true"' in render(station(), tab="nonsense")["page"]
    # the ribbon and its table only in the Area tab, the bulletin only in the Avalanche one, the snow bars and days in Altitude
    assert "data-mtn-range" in area and "data-mtn-range" not in avalanche + altitude
    assert "Bulletin d’avalanches" in text(avalanche) and "Bulletin d’avalanches" not in text(area) + text(altitude)
    assert "7 jours · en haut" in text(altitude) and "7 jours" not in text(area) + text(avalanche)
    # every tab keeps the chips and the sentence under them
    assert all("Neige en ce moment jusqu’au pied" in text(p) and p.count("data-station=") == 2 for p in (area, avalanche, altitude))


def test_the_summary_of_the_area_tab() -> None:
    area = text(render(station())["page"])
    assert "3 Mont-Blanc · Marqué au-dessus de 2 700 m 2 en dessous de 2 700 m" in area
    assert "Neige soufflée, avalanches de glissement" in area
    page = render(station())["page"]
    assert page.count('stroke="var(--vc-carte)" stroke-width="1.5"') == 8  # the rose of the aspects
    # a bulletin that is not in force says so in the same place
    none = station(None)
    none["avalanches"] = {"status": "outside_coverage", "covered_by": None, "bulletins": [], "attribution": None}
    assert "Aucun bulletin d’avalanche relayé par Vigie ne couvre ce lieu." in text(render(none)["page"])


def test_the_ribbon_is_the_72_hours_of_the_top_with_its_cursor() -> None:
    answer = station()
    out = render(answer)
    page = out["page"]
    top = hours(answer)
    assert out["rows"] == len(top) == 72
    assert '<input class="mc-rin" type="range" min="0" max="71" step="1" value="0" data-mtn-range' in page
    # the freezing level of every hour is a point of the line, between the top and the base of the station drawn as dashed lines;
    # the hours whose level the temperatures contradict (a foot below 0 °C under a level above it: the 8th to the 14th and the last
    # four) are not on it, but triangles under the line of the base (``test_card_mountain_freezing_guard.py``)
    iso = [h["freezing_level_m"] for h in top]
    assert iso[0] == 1500 + 10 * answer["top"]["hourly"].index(top[0])
    svg = page[page.index("<svg viewBox") : page.index("</svg>", page.index("<svg viewBox"))]
    lines = re.findall(r'<path d="(M[^"]+)" fill="none" stroke="#58B4FF" stroke-width="2.6"', svg)
    assert [len(re.findall(r"[CL]", d)) for d in lines] == [6, 53]  # hours 0 to 6, then 14 to 67: one segment between two hours
    assert len(re.findall(r'<path d="M[\d. ]+L[\d. ]+L[\d. ]+Z" fill="#58B4FF"/>', svg)) == 3  # 7 hours and 4: one every 6 hours
    assert "Sommet 2&nbsp;400&nbsp;m" in svg.replace("\xa0", "&nbsp;") or "Sommet 2 400 m" in text(svg)
    assert "Pied 1 350 m" in text(svg) and svg.count('stroke-dasharray="4 4"') == 2
    # the wind and its gusts (two lines) and one bar for each hour that gives a precipitation of 0.1 mm or more
    assert 'stroke="#7FD1FF" stroke-width="2.2"' in svg and 'stroke-dasharray="3 3" stroke-width="1.6"' in svg
    wet = [h for h in top if h["precipitation_mm"] and h["precipitation_mm"] >= 0.1]
    assert svg.count('rx="1.5"') == len(wet) > 0
    # the cursor and the pill: the chosen hour, its two arrows (the first one off), "now"
    assert svg.count('stroke="#3DDC97" stroke-width="2.2"') == 1
    assert re.search(r'<output>\w+ \d+ h</output>', page) and 'data-mtn-step="-1" aria-label="Une heure plus tôt" disabled' in page
    assert 'data-mtn-step="1" aria-label="Une heure plus tard">' in page and 'class="mc-now" data-mtn-hour="0"' in page


def test_the_cursor_moves_the_pill_the_line_and_the_table() -> None:
    answer = station()
    top, base = hours(answer), hours(answer, "base")
    first = render(answer)
    later = render(answer, time=top[30]["time_utc"], view=30)
    assert later["page"] != first["page"] and 'value="30" data-mtn-range' in later["page"]
    x = lambda page: re.search(r'<line x1="([\d.]+)" x2="\1" y1="0" y2="[\d.]+" stroke="#3DDC97"', page).group(1)  # noqa: E731
    # an hour is 1/72 of the width of the ribbon (about 446 px at 480): the cursor stands in the middle of the bar of its hour
    assert float(x(first["page"])) == pytest.approx(446 * 0.5 / 72, abs=1.5) and float(x(later["page"])) == pytest.approx(446 * 30.5 / 72, abs=1.5)
    # the picked column of the table is the chosen hour, with its values, centred (4 columns before it on a wide card)
    picked = re.search(r'<button type="button" data-mtn-hour="30" aria-pressed="true"[^>]*>(.*?)</button>', later["page"]).group(1)
    words = text(picked)
    written = lambda v: f"{round(v)}°".replace("-", "\u2212")  # noqa: E731  (the card writes the true minus sign)
    assert written(top[30]["temp_c"]) in words and written(base[30]["temp_c"]) in words
    assert f">{round(top[30]['wind_kmh'])}</b>" in picked and f">/{round(top[30]['wind_gust_kmh'])}</i>" in picked
    assert f">{top[30]['freezing_level_m']}</span>" in picked  # in the colour of its step against the station (`SCALES`)
    # the hours the callback of the card redraws (a finger on the range) are the same as the page's
    same = lambda html: re.sub(r"vi\d+", "vi", html)  # noqa: E731  (the icons number their masks each time they are drawn)
    assert later["view"]["time"] and same(later["view"]["table"]) in same(later["page"])
    assert same(later["view"]["ribbon"]) in same(later["page"])


@pytest.mark.parametrize(("width", "columns"), [(720, 8), (480, 6), (400, 5)])
def test_the_table_has_8_columns_on_a_wide_card_and_5_on_a_phone(width: int, columns: int) -> None:
    page = render(station(), width=width, time=hours(station())[20]["time_utc"])["page"]
    table = page[page.index('<div class="mc-hours mtn-hours"') :]
    assert len(re.findall(r'data-mtn-hour="\d+" aria-pressed', table)) == columns
    picked = int(re.search(r'data-mtn-hour="(\d+)" aria-pressed="true"', table).group(1))
    assert picked == 20
    first = int(re.search(r'data-mtn-hour="(\d+)" aria-pressed', table).group(1))
    assert picked - first == columns // 2


def test_the_table_stops_at_the_ends_of_the_72_hours() -> None:
    page = render(station(), width=720)["page"]
    ids = [int(i) for i in re.findall(r'data-mtn-hour="(\d+)" aria-pressed', page[page.index("mtn-hours") :])]
    assert ids == list(range(8))
    page = render(station(), width=720, time=hours(station())[71]["time_utc"])["page"]
    ids = [int(i) for i in re.findall(r'data-mtn-hour="(\d+)" aria-pressed', page[page.index("mtn-hours") :])]
    assert ids == list(range(64, 72))


def test_what_nothing_serves_is_not_drawn_and_the_snow_of_the_hour_is_not_named() -> None:
    for tab in ("domain", "avalanche", "altitude"):
        for lang in ("fr", "en"):
            words = text(render(station(), tab=tab, lang=lang)["page"]).lower()
            for banned in ("webcam", "neige horaire", "hourly snow", "limite pluie", "rain and snow limit", "inclinaison", "slope angle", "pas encore servi"):
                assert banned not in words
    # the wind is the model's, 10 m above the ground of its cell: never the summit's (the study of 2026-12-21)
    for lang, words in (("fr", "Vent (10 m), rafales (km/h) · précipitations"), ("en", "Wind (10 m), gusts (km/h) · precipitation")):
        page = text(render(station(), lang=lang)["page"])
        assert words in page and "sommet" not in page.replace("Sommet 2 400 m", "").lower() and "summit" not in page.lower()


def test_a_missing_value_is_a_gap_and_no_hours_means_no_ribbon() -> None:
    answer = station()
    for h in answer["top"]["hourly"][5:9]:
        h["freezing_level_m"] = None
        h["wind_gust_kmh"] = None
    page = render(answer)["page"]
    assert page.count('stroke="#58B4FF" stroke-width="2.6"') == 2  # the line of the freezing level is cut in two
    hours = page[page.index("mtn-hours") :]
    assert "<span></span>" in hours and "–" not in text(hours)  # an empty cell, no dash (the owner, 2026-12-20)
    answer["top"]["hourly"] = []
    out = render(answer)
    assert "data-mtn-range" not in out["page"] and out["rows"] == 0


CARD = r"""
const card = Object.create(VigieCard.prototype);
const el = (html = '') => ({ innerHTML: html, attrs: {}, value: '0', setAttribute(k, v) { this.attrs[k] = v; }, querySelector() { return null; } });
const parts = { '[data-mtn-range]': el(), '.mc-rv': el(), '.mtn-body': el() };
const root = { querySelector: (s) => (s === '.mtn' ? { querySelector: (q) => parts[q] || null } : null) };
Object.assign(card, { shadowRoot: Object.assign(root, { activeElement: null }), _lang: 'fr', _config: { _pages: [] },
  _mtn: { rows: [{ t: 100 }, { t: 200 }, { t: 300 }], view: (k) => ({ ribbon: `R${k}`, table: `T${k}`, time: `H${k}` }) } });
const out = [];
card._selectMountainHour(2); out.push([card._mtnTime, parts['.mc-rv'].innerHTML, parts['.mtn-body'].innerHTML, parts['[data-mtn-range]'].value, parts['[data-mtn-range]'].attrs['aria-valuetext']]);
card._selectMountainHour(9); out.push([card._mtnTime, parts['.mc-rv'].innerHTML]);
card._selectMountainHour(-4); out.push([card._mtnTime, parts['.mc-rv'].innerHTML]);
card._mtnTab = 'altitude'; card._mtnTime = 200;
Object.assign(card, { _mapSel: { kind: 'town', id: 'ski-x', town: { name: 'X', lat: 45.9, lon: 6.8 } }, _fetchMountain() {}, _render() {}, _station: 0 });
card._mapOpenMountain('ski-x');
out.push([card._page, card._mtnTab, card._mtnTime, card._tempStation && card._tempStation.ski_area, stationsOf(card._config).length]);
// The plain sky under the drawing is that of the hour chosen, by night and by day.
const nights = [], sky = { classList: { toggle: (name, on) => nights.push([name, on]) } }, known = { hour: {} };
parts['.lsc'] = { querySelector: () => sky };
Object.assign(card, { _land: known, _landscape() {}, _mtn: { rows: [{ t: 1, top: { is_day: true } }, { t: 2, top: { is_day: false } }],
  view: () => ({ ribbon: '', table: '', time: '', land: known, scene: '' }) } });
card._selectMountainHour(1); card._selectMountainHour(0);
out.push(nights);
return out;
"""


def test_the_hour_redraws_the_ribbon_and_the_table_and_a_ski_area_opens_on_the_area_tab() -> None:
    script = (
        "const fs = require('fs'), vm = require('vm');\n"
        "const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };\n"
        "context.window = context; vm.createContext(context);\n"
        "vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });\n"
        "process.stdout.write(JSON.stringify(vm.runInContext('(() => {' + fs.readFileSync(0, 'utf8') + '})()', context)));\n"
    )
    result = subprocess.run(["node", "-e", script, str(CARD_FILE)], input=CARD, capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    a, b, c, opened, nights = json.loads(result.stdout)
    assert nights == [["nuit", True], ["nuit", False]]
    assert a == [300, "R2", "T2", 2, "H2"]  # the hour chosen is kept; the range, the pill and the table follow
    assert b == [300, "R2"] and c == [None, "R0"]  # past the ends it stops there; the first hour is "now" (no hour kept)
    assert opened == ["mountain", None, None, "ski-x", 1]


CREDIT = re.compile(r'<div class="pied">([^<]*)</div>\s*$')  # the last line of a page


def test_every_tab_ends_with_the_credit_of_the_sources_it_draws_and_of_them_only() -> None:
    """The Licence Ouverte of Météo-France (its models, its bulletins, its snow) and the licences of the other sources drawn ask for
    their credit: a line under every tab names the sources of what the page draws, what of Météo-France beside its name, as on the
    sketch ("Données : Météo-France (BRA, nivologie), Open-Meteo · relayées par Vigie"), and not the air quality the credit of the
    weather of a point also carries (CAMS, of Copernicus: nothing of the air is drawn here)."""
    snow = recorded("snow_chamonix_2026-11-29.json")
    for lang, line in (("fr", "Données : Météo-France (AROME, ARPEGE, BRA, nivologie), Open-Meteo · relayées par Vigie"),
                       ("en", "Data: Météo-France (AROME, ARPEGE, BRA, snowpack), Open-Meteo · relayed by Vigie")):
        for tab in ("domain", "avalanche", "altitude"):
            found = CREDIT.search(render({**station(), "snow": snow}, tab=tab, lang=lang)["page"])
            # The Avalanche tab draws the bulletin, not the snow on the ground: its snow is not named there (review of 2026-12-19).
            said = line if tab != "avalanche" else line.replace(", nivologie", "").replace(", snowpack", "")
            assert found and text(found.group(1)) == said, (lang, tab)
    # The snow is named where it is drawn: the summary of the Area tab draws its levels without the day of the model, the block of
    # the Altitude tab does not; a snow the model did not give is drawn nowhere.
    for answer, named in (({**snow, "model_date": None}, {"domain"}), ({**snow, "status": "unavailable"}, set())):
        for tab in ("domain", "avalanche", "altitude"):
            page = render({**station(), "snow": answer}, tab=tab)["page"]
            found = CREDIT.search(page)
            assert found and ("nivologie" in found.group(1)) == (tab in named), (answer.get("status"), tab)
            assert ("Neige au sol" in text(page).replace("Neige au sol inconnue", "")) == (tab == "altitude" and "altitude" in named or tab == "domain" and "domain" in named), tab
    assert "Air quality: CAMS" in station()["top"]["weather_attribution"]  # the recorded answer carries it...
    attribution = (CARD_FILE.parents[3] / "app" / "attribution.py").read_text(encoding="utf-8")
    assert '"Air quality: CAMS' in attribution  # ...as the API writes it, which the card leaves out by its first words
    # Only what is drawn: no bulletin, no snow, then the ground of an area (IGN in France, Copernicus abroad).
    for answer, line in ((station(None), "Météo-France (AROME, ARPEGE), Open-Meteo"),
                         ({**station(), "area": AREA, "top_m": 2400, "base_m": 1350}, "Météo-France (AROME, ARPEGE, BRA), Open-Meteo, IGN, OpenStreetMap"),
                         ({**station(), "area": {**AREA, "country": "CH"}, "top_m": 2400, "base_m": 1350},
                          "Météo-France (AROME, ARPEGE, BRA), Open-Meteo, OpenStreetMap, Copernicus")):
        found = CREDIT.search(render(answer, stations=[{"latitude": 45.92, "longitude": 6.87}] if "area" in answer else None)["page"])
        assert found and text(found.group(1)) == f"Données : {line} · relayées par Vigie"


def test_every_range_of_the_card_moves_its_hour_and_never_the_page() -> None:
    """A drag on a range (the ribbon of the Sea, of the Mountain, of a day) and the arrows of the keyboard on it move its hour: the card's
    swipe and its keys that change the page leave them alone (the Mountain's range was left out of both: a drag to the right and
    the left arrow went to the Map page, the right arrow did nothing; review of 2026-12-19). Its gestures in a browser are in
    ``tools/card_in_home_assistant.py``."""
    card = CARD_FILE.read_text(encoding="utf-8")
    ranges = set(re.findall(r'type="range"[^>]*?\b(data-[a-z]+-range)\b', card))
    assert ranges == {"data-marine-range", "data-mtn-range", "data-day-range"}
    swipe = re.search(r"this\._swipe = ev\.target\.closest\('([^']+)'\)", card)
    assert swipe
    for attribute in ranges:
        assert f"[{attribute}]" in swipe.group(1).split(","), attribute
    # Every range is an <input>, whose keys are its own (`_key`, played in test_card_keys.py): none is named, so none is left out.
    assert "if (on('input')) { ev.stopPropagation(); return; }" in card


def test_a_gap_between_two_hours_ends_the_ribbon_there() -> None:
    """The ribbon places its hours by their time, the range and the table by their rank: the hours after a gap are left out."""
    answer = station()
    gone = HOUR + 10 * 3600
    answer["top"] = {**answer["top"], "hourly": [h for h in answer["top"]["hourly"] if h["time_utc"] != gone]}
    out = render(answer)
    assert out["rows"] == 10 and render(station())["rows"] == 72
    assert 'max="9"' in out["page"]  # the range ends with the ribbon


def test_the_words_on_the_left_of_the_ribbon_start_past_its_cursor_at_the_first_hour() -> None:
    """Where the cursor stands when the page opens (the first hour, with the line of now beside it), its line crossed the first
    letter of the day and of the words of the ribbon (seen on 2026-12-19): they start past it."""
    ribbon = render(station())["view"]["ribbon"]
    lines = re.findall(r'<line x1="([\d.]+)" x2="[\d.]+" y1="[\d.]+" y2="[\d.]+" stroke="[^"]+" stroke-width="([\d.]+)"', ribbon)
    edge = max(float(x) + float(width) / 2 for x, width in lines if float(x) < 20)
    words = re.findall(r'<text x="([\d.]+)"[^>]*>(Iso 0[^<]*|Vent \(10[^<]*|Pied [^<]*)</text>', ribbon)
    day = re.search(r'<text x="([\d.]+)" y="11"', ribbon)
    assert len(words) == 3 and day and edge > 4
    assert min(float(x) for x, _ in words) > edge and float(day.group(1)) > edge


def test_the_word_beside_a_title_of_the_page_stays_whole() -> None:
    """At 300 px in English, the title of the snow and its day ("yesterday") were both cut, the day 0.9 px past the card (review of
    2026-12-19): the word beside a title keeps its width. At 300 px, the title of the snow then lost its end, and the legend of the
    days read "vent ..." for "vent 10 m" (review of 2026-12-21): a title and its word that do not fit on one line wrap, the word
    under the title, whole; a title alone wider than the card still ends in an ellipsis, never past it. The words under the figure
    of a tile ("0 °C sous le pied, d'après les températures") are not cut after two lines either. Seen at every width by
    ``tools/card_demo_fit.py``."""
    card = CARD_FILE.read_text(encoding="utf-8")
    assert ".mtn .st{flex-wrap:wrap;height:auto;min-height:16px;row-gap:1px}" in card
    assert ".mtn .st b{min-width:0;overflow:hidden;text-overflow:ellipsis}" in card and ".mtn .st>span{flex:none;max-width:100%}" in card
    assert ".mtn .mt:not(.mtsum)>.d{display:block;overflow:visible}" in card
    assert ".st>span{display:block;font-size:11px;color:var(--vc-t4);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}" in card
    assert "Neige au sol" in text(render({**station(), "snow": recorded("snow_chamonix_2026-11-29.json")}, tab="altitude", width=300)["page"])


def ribbon_of(out: dict[str, Any]) -> tuple[str, float]:
    """The drawing of the ribbon of a page and its width."""
    page = out["page"]
    start = page.index('<div class="mc-rv">')
    svg = page[page.index("<svg viewBox", start) : page.index("</svg>", start)]
    return svg, float(re.match(r'<svg viewBox="0 0 ([\d.]+)', svg).group(1))


def test_the_words_of_the_ribbon_are_drawn_over_its_lines() -> None:
    """The line of the cursor was drawn over the words of the ribbon, across their halo, at the first 18 hours (review of
    2026-12-19): every word is drawn after the lines of the cursor and of now, with its halo; only the dots of the cursor follow."""
    for k in (0, 5, 12):
        svg, _ = ribbon_of(render(station(), time=hours(station())[k]["time_utc"]))
        texts = [m.start() for m in re.finditer(r"<text ", svg)]
        cursor = svg.index('stroke="#3DDC97" stroke-width="2.2"/>')
        now = svg.index('stroke-dasharray="2 3"/>')
        assert len(texts) >= 8 and min(texts) > max(cursor, now), k
        assert svg.count('paint-order="stroke"') == len(texts)
        assert max(texts) < svg.index("<circle")


def test_the_hours_under_the_ribbon_stay_inside_it() -> None:
    """At 720 px in English, "06:00", the last hour under the ribbon, went 0.9 px past its right edge (half of it is 14.9 px in
    Roboto at 11 px, bold; "18 h" is 11 px): the hours are held inside, the last one ending the ribbon here (its answer stops at 18:00)."""
    answer = station()
    end = HOUR + 69 * 3600  # 18:00 in Chamonix, three days on
    for part in ("top", "base"):
        answer[part] = {**answer[part], "hourly": [h for h in answer[part]["hourly"] if h["time_utc"] <= end]}
    for lang, last, half in (("en", "18:00", 15), ("fr", "18 h", 11)):
        svg, width = ribbon_of(render(answer, lang=lang, width=720))
        words = re.findall(r'<text x="([\d.]+)" y="[\d.]+" text-anchor="middle"[^>]*>(\d+(?::00| h))</text>', svg)
        assert words and words[-1][1] == last, words
        for x, word in words:
            assert half <= float(x) <= width - half, (lang, word, x, width)


def test_a_day_is_named_on_the_ribbon_only_where_its_hours_leave_room() -> None:
    """At 23:00, the day under way has one hour on the ribbon: its name crossed the next day's; and a day whose first hour or two end
    the ribbon put its name past it. A name is drawn where its hours leave it room."""
    answer = station()
    late = render(answer, now=EVENING + 2 * 3600)  # 23:20 in Chamonix: Sunday has an hour left
    svg, width = ribbon_of(late)
    names = [(float(x), name) for x, name in re.findall(r'<text x="([\d.]+)" y="11"[^>]*>([^<]+)</text>', svg)]
    assert [name for _, name in names] == ["Lun", "Mar", "Mer"], names
    assert all(b - a >= 60 for (a, _), (b, _) in zip(names, names[1:], strict=False))
    end = HOUR + 52 * 3600  # 01:00 in Chamonix, the night of Tuesday to Wednesday: Wednesday has two hours at the end
    for part in ("top", "base"):
        answer[part] = {**answer[part], "hourly": [h for h in answer[part]["hourly"] if h["time_utc"] <= end]}
    svg, width = ribbon_of(render(answer, width=720))
    names = [(float(x), name) for x, name in re.findall(r'<text x="([\d.]+)" y="11"[^>]*>([^<]+)</text>', svg)]
    assert [name for _, name in names] == ["Dim", "Lun", "Mar"] and names[-1][0] + 30 <= width, names


def test_the_words_of_the_base_never_touch_the_others() -> None:
    """An area of 200 m (1 800 to 2 000 m) under a freezing level far below (200 m): "Pied 1 800 m" stuck under "Iso 0 °C (m)",
    crossed by the line of the top (review of 2026-12-19). Its words go under its line when there is no room above it: near the
    words of the freezing level (1 800 to 2 000 m), or under the line of the top (1 000 to 1 150 m, its line lower)."""
    answer = station()
    for h in answer["top"]["hourly"]:
        h["freezing_level_m"] = 200
    for base_m, top_m in ((1800, 2000), (1000, 1150)):
        svg, _ = ribbon_of(render(answer, stations=[{"name": "Petit", "latitude": 45.92, "longitude": 6.87, "base_m": base_m, "top_m": top_m}]))
        iso = float(re.search(r'<text x="[\d.]+" y="([\d.]+)"[^>]*>Iso 0 °C \(m\)</text>', svg).group(1))
        word = re.search(r'<text x="[\d.]+" y="([\d.]+)"[^>]*>Pied (\d)(?:&nbsp;|\s)(\d+)(?:&nbsp;|\s)m</text>', svg)
        assert word and int(word.group(2) + word.group(3)) == base_m
        base = float(word.group(1))
        lines = [float(y) for y in re.findall(r'<line x1="0" x2="[\d.]+" y1="([\d.]+)" y2="\1" stroke="[^"]+" stroke-dasharray="4 4"/>', svg)]
        assert len(lines) == 2
        # its letters (10 px, about 7.5 px above the line they stand on) clear of the words of the freezing level and of both lines
        assert base - 8 >= iso + 4, base_m
        assert all(not (base - 9 <= y <= base + 1) for y in lines), (base_m, base, lines)


def test_the_table_gives_the_precipitation_of_the_hour_at_the_top() -> None:
    """The bars of the ribbon in figures (review of 2026-12-19): the precipitation of each hour at the top, in mm, rain in the colour
    of its class of the radar (the owner's choice of 2026-12-20, `SCALES`: tests_ha/test_card_table_colours.py), snow in the colour of
    the text (white as its bar in the dark theme), 0 where the ribbon draws no bar."""
    answer = station()
    top = hours(answer)
    wet = [k for k, h in enumerate(top) if h["precipitation_mm"] is not None and h["precipitation_mm"] >= 0.1]
    dry = [k for k in range(len(top)) if k not in wet]
    assert len(wet) >= 3 and dry
    top[wet[len(wet) // 2]].update(temp_c=6.0, weather_code=61)  # every wet hour of the top is snow: one of rain
    bars = re.findall(r'<rect [^>]*rx="1.5" fill="([^"]+)"', ribbon_of(render(answer))[0])
    assert len(bars) == len(wet) and set(bars) == {"#FFFFFF", "#58B4FF"}
    for k in (wet[0], wet[len(wet) // 2], wet[-1], dry[0]):
        page = render(answer, width=720, time=top[k]["time_utc"])["page"]
        table = page[page.index('<div class="mc-hours mtn-hours"') :]
        assert "<span>Précip. <small>mm</small></span>" in table
        picked = re.search(rf'<button type="button" data-mtn-hour="{k}" aria-pressed="true"[^>]*>(.*?)</button>', table).group(1)
        if k in wet:
            mm = round(top[k]["precipitation_mm"], 1)
            figure = (str(int(mm)) if mm == int(mm) else str(mm)).replace(".", ",")
            if bars[wet.index(k)] == "#58B4FF":  # rain
                assert re.search(rf'<b class="ton" style="--t:#[0-9a-fA-F]{{6}}">{figure}</b>', picked), (k, picked)
            else:  # snow, as its bar
                assert f'<b style="color:#F4F7FA">{figure}</b>' in picked, (k, figure, picked)
        else:
            assert "<span>0</span>" in picked, (k, picked)
    assert "<span>Precip. <small>mm</small></span>" in render(answer, lang="en", width=720)["page"]
