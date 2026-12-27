"""The Place page ("Lieu") of the card, sketch "A, synthèse + onglets" chosen by the owner on 2026-12-19: the old Alerts, Place and Normal?
pages are one page with a short menu, the Summary first on one screen, then the tabs Water & Soil, Risks (the old Alerts page, then
Géorisques) and Climate (the old Normal? page). A tab with nothing to show is not in the menu; the gases of the sargassum and the next
eclipse stay after them. A dashboard that lists `alerts`, `place` or `normal` opens the page on the tab of that page.

The answers are those of an earlier online demo (`fixtures/card-demo/chamonix.json`, `biarritz.json`, `tokyo.json`: real answers of the public
instance read on 2026-12-15 and 2026-12-17), as the demo gives them to the card; the page is drawn by Node outside a browser, like the
other pages. What fits the card, on the screen, is judged by `tools/card_demo_fit.py` (the `pages` workflow).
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

from .payloads import forest_fire
from .test_card_season import text
from .test_card_towns import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

DEMO = Path(__file__).resolve().parent / "fixtures" / "card-demo"  # kept here: `demo/data` is recorded again now and then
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
  const i = __input, pages = i.pages || PAGE_IDS;
  const config = { type: 'custom:vigie-card', _pages: pages, stations: i.stations || [], ...(i.config || {}) };
  const make = (view) => {
    const c = makeContext(i.lang, true, i.width, i.data, config);
    c.place = i.place || null; c.placeAvailable = true; c.placeView = view || null; c.squeeze = i.squeeze || 0; c.tight = i.tight || 0;
    return c;
  };
  const first = make(i.view), tabs = lieuTabs(first), out = { tabs, pages: availablePages(first, PAGE_IDS), page: pagePlace(first), by_tab: {} };
  for (const tab of tabs) out.by_tab[tab] = pagePlace(make(tab));
  out.old = { alerts: pageAlerts(make()), normal: pageNormal(make()) };
  out.pagesOf = (i.lists || []).map((l) => pagesOf(l));
  out.entry = (i.configs || []).map((k) => lieuEntryTab(k) ?? null);
  out.ids = PAGE_IDS;
  out.keys = { fr: Object.keys(TEXT.fr), en: Object.keys(TEXT.en), others: Object.keys(TEXT).filter((k) => k !== 'fr' && k !== 'en') };
  return JSON.stringify(out);
})()`, context));
"""


def demo(place: str) -> dict[str, Any]:
    """A recorded place of the demo: what its card is given (the answer of the integration, its Place page answer)."""
    record = json.loads((DEMO / f"{place}.json").read_text(encoding="utf-8"))
    page = record.get("place_page") or {}
    return {
        "data": record["answer"],
        "place": {"risks": page.get("risks"), "water": page.get("water")},
        "stations": record["place"].get("stations", []),
        "now_ms": (record["answer"]["warnings"]["server_utc"] + 5) * 1000,
    }


def render(source: str | dict[str, Any] = "chamonix", *, lang: str = "fr", width: int = 720, **kw: Any) -> dict[str, Any]:
    """The page of a recorded place of the demo (or of the answer given), `kw` of the payload added: `view`, `place`, `tight`..."""
    base = demo(source) if isinstance(source, str) else source
    payload = {"lang": lang, "width": width, **base, **kw}
    run = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


# --------------------------------------------------------------------------------------------------------- the menu


def test_the_tabs_and_their_order_at_chamonix() -> None:
    out = render()
    assert out["tabs"] == ["summary", "water", "risks", "climate", "eclipse"]
    # One page for what three pages said: the old ones are not pages any more, the Map stays apart.
    assert "alerts" not in out["ids"] and "normal" not in out["ids"] and "place" in out["ids"] and "map" in out["ids"]
    assert [p for p in out["pages"] if p in ("alerts", "place", "normal")] == ["place"]
    # The Summary opens the page.
    assert text(out["by_tab"]["summary"]) == text(out["page"])
    words = text(out["page"])
    assert words.index("Synthèse") < words.index("Eau & Sols") < words.index("Risques") < words.index("Climat") < words.index("Éclipse")
    assert text(render(lang="en")["page"]).startswith("Summary Water & Soil Risks Climate Eclipse")


def test_a_tab_with_nothing_to_show_is_not_in_the_menu() -> None:
    # Tokyo: no rivers of Hub'Eau, no normals of Météo-France: no Water & Soil tab, no Climate tab.
    assert render("tokyo")["tabs"] == ["summary", "risks", "eclipse"]
    # Chamonix without the page of Home Assistant (the answer not read yet, or an older integration): the Summary and the Risks tab
    # keep what the answer of the card says, the Water tab is the lines of VigiEau and of the soil, and the Climate tab stays.
    assert render("chamonix", place=None)["tabs"] == ["summary", "water", "risks", "climate", "eclipse"]
    # No place, no normals, no drought, no soil: no Water, no Climate.
    base = demo("chamonix")
    bare = copy.deepcopy(base)
    bare["place"] = None
    bare["data"]["normals"] = None
    bare["data"]["climate_recent"] = None
    bare["data"]["station_wind"] = None
    bare["data"]["soil_moisture"] = None
    bare["data"]["eclipse"] = None
    bare["data"]["point"]["drought"] = None
    assert render(bare)["tabs"] == ["summary", "risks"]
    # Nothing at all (no warnings, no answer of the place): the Risks tab stays, as the old Alerts page was always there, and says the
    # warnings are unknown; the link of the home page's warnings (`data-go="alerts"`) has a page to open.
    empty = copy.deepcopy(bare)
    empty["data"]["warnings"] = None
    empty["data"]["point"]["avalanche"] = None
    gone = render(empty)
    assert gone["tabs"] == ["risks"] and "place" in gone["pages"]
    assert "Vigilances inconnues" in text(gone["page"]) and "Vigilances inconnues" in text(gone["old"]["alerts"])


def _unread(place: str, **drought: Any) -> dict[str, Any]:
    """The place with a drought VigiEau could not be read for, as the API says it."""
    base = copy.deepcopy(demo(place))
    base["data"]["point"]["drought"] = {
        "status": "unavailable", "max_level": None, "restrictions_in_force": None, "zones": [], "availability": {}, "cell_part": None,
        "attribution": "Source: VigiEau, Ministère de la Transition écologique (https://vigieau.gouv.fr). Licence Ouverte 2.0", **drought,
    }  # fmt: skip
    return base


@pytest.mark.parametrize("width", [374, 720])
def test_a_drought_that_was_not_read_is_said_with_why_and_a_link(width: int) -> None:
    out = render(_unread("biarritz"), width=width)
    summary, water = text(out["by_tab"]["summary"]), text(out["by_tab"]["water"])
    assert "Sécheresse : inconnue" in summary
    assert "Sécheresse Inconnue VigiEau n\u2019a pas répondu" in water and "Des restrictions d\u2019eau sont possibles." in water
    assert "Vérifier sur VigiEau" in water and 'href="https://vigieau.gouv.fr"' in out["by_tab"]["water"]
    assert "Drought: not known" in text(render(_unread("biarritz"), width=width, lang="en")["by_tab"]["summary"])


def test_an_unread_drought_alone_opens_the_water_tab() -> None:
    bare = _unread("chamonix")
    bare["place"] = None
    bare["data"]["soil_moisture"] = None
    assert "water" in render(bare)["tabs"]


def test_a_drought_not_read_is_not_said_where_it_is_known_or_does_not_concern_the_place() -> None:
    # Read: the level, or nothing. The unread French part of the cell of a place across the
    # border: nothing either, though Météo-France reads its weather too.
    abroad = _unread("biarritz", cell_part={"lat": 50.78, "lon": 3.12, "country": "FR"})
    abroad["data"]["point"]["weather_provider"] = "Météo-France (AROME, ARPEGE)"
    for base in (_unread("biarritz", status="confirmed_none"), demo("chamonix"), abroad):
        for page in render(base)["by_tab"].values():
            assert "Sécheresse : inconnue" not in text(page) and "Vérifier sur VigiEau" not in text(page)


@pytest.mark.parametrize("width", [374, 720])
def test_a_forest_fire_danger_that_was_not_read_is_said_in_the_risks_tab_only(width: int) -> None:
    base = copy.deepcopy(demo("biarritz"))
    base["data"]["forest_fire"] = forest_fire(None, None, reference_time=None, status="unavailable")
    said = [tab for tab, page in render(base, width=width)["by_tab"].items() if "Feux de forêt Non lu" in text(page)]
    assert said == ["risks"]


def test_the_page_stays_with_the_card_choosing_a_view_that_is_not_there() -> None:
    # A tab asked that is not in the menu (the page changed under the card) opens the first one.
    assert text(render(view="sargassum")["page"]) == text(render(view="summary")["page"])


# ---------------------------------------------------------------------------------------------------- old dashboards


def test_the_old_pages_of_a_configuration_are_the_place_page_once() -> None:
    out = render(
        lists=[
            ["home", "alerts", "normal"],
            ["alerts", "place", "normal"],
            ["normal", "sea", "alerts"],
            ["details", "place", "map"],
            ["nowhere", "alerts", 3],
            [],
            None,
        ]
    )
    assert out["pagesOf"] == [["home", "place"], ["place"], ["place", "sea"], ["details", "place", "map"], ["place"], [], []]


def test_a_card_that_lists_old_pages_opens_the_place_page_on_their_tab() -> None:
    configs = [
        {"pages": ["home", "alerts"]},
        {"pages": ["normal", "alerts"]},
        {"pages": ["place", "alerts"]},  # the Place page is listed: it opens on its Summary
        {"pages": ["home", "place"]},
        {"pages": ["home", "details"]},
        {},
    ]
    assert render(configs=configs)["entry"] == ["risks", "climate", None, None, None, None]


HARNESS = r"""
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
class El {
  constructor() { this.style = {}; this.innerHTML = ''; }
  addEventListener() {}
  querySelector() { return this._child || (this._child = new El()); }
  querySelectorAll() { return []; }
}
globalThis.HTMLElement = class extends El {
  attachShadow() { this.shadowRoot = new El(); return this.shadowRoot; }
  getBoundingClientRect() { return { width: 420 }; }
  get isConnected() { return true; }
};
const defined = {};
globalThis.customElements = { get: (tag) => defined[tag], define: (tag, cls) => { defined[tag] = cls; } };
globalThis.window = globalThis;
globalThis.document = { createElement: () => new El(), hidden: false };
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
await import(pathToFileURL(process.argv[2]).href);
const Card = customElements.get('vigie-card'), Editor = customElements.get('vigie-card-editor');
const out = {};
const open = (config, visible) => { const c = new Card(); c.setConfig(config); c._visible = visible || ['home', 'details', 'place', 'sea', 'map']; return c; };
// The page and the tab a card opens on.
out.start = [
  { pages: ['home', 'alerts'], start_page: 'alerts' }, { pages: ['home', 'normal'], start_page: 'normal' }, { pages: ['home', 'place', 'normal'], start_page: 'place' },
  { pages: ['place', 'home'] }, { pages: ['alerts', 'home'] }, { pages: ['home', 'alerts'], start_page: 'normal' },
].map((config) => { const c = open(config); return [c._page, c._placeView ?? null, c._config._pages]; });
// A link `data-go="alerts"` (the warnings of the home page) or `data-go="normal"` goes to the tab; `place` to the Summary or the tab left.
const link = open({ pages: ['home', 'place', 'alerts'] });
const seen = [];
for (const go of ['alerts', 'normal', 'place', 'home', 'place']) { link._go(go); seen.push([go, link._page, link._placeView ?? null]); }
link._placeView = 'water'; link._go('place'); seen.push(['place-again', link._page, link._placeView]);
link._go('alerts'); seen.push(['alerts-again', link._page, link._placeView]);
link._go('home'); link._go('water'); seen.push(['water', link._page, link._placeView]);
out.go = seen;
// A page that is not on the card is not reached.
const only = open({ pages: ['home', 'details'] }, ['home', 'details']); only._go('alerts'); out.not_listed = only._page;
// A screen that goes through the pages by itself (`idle: cycle`) comes round to the Place page on its opening tab, not on the tab left.
out.cycle = [{ pages: ['home', 'place'], idle: 'cycle' }, { pages: ['home', 'normal'], idle: 'cycle' }].map((config) => {
  const c = open(config, ['home', 'place']);
  c._render = () => {}; c._clockSync = () => {};
  c._placeView = 'water'; c._page = 'home'; c._touched = 0; c._cycled = 0;
  c._idle();
  return [c._page, c._placeView ?? null];
});
// An old configuration is still valid; one that lists nothing the card knows is not.
const valid = [['alerts'], ['normal'], ['alerts', 'normal', 'place'], ['home', 'nowhere']].map((pages) => { try { new Card().setConfig({ pages }); return true; } catch (e) { return false; } });
out.valid = valid;
out.invalid = [['nowhere'], []].map((pages) => { try { new Card().setConfig({ pages }); return 'accepted'; } catch (e) { return String(e.message); } });
// The editor: the Place page once, in the place of the first of the old pages; the start page offered is the Place page.
const editor = new Editor();
out.editor = [['alerts', 'place', 'normal'], ['normal', 'home', 'alerts'], ['home', 'alerts']].map((pages) => { editor._config = { pages }; return [editor._order(), editor._shown()]; });
editor._config = { pages: ['home', 'alerts', 'normal'] };
out.editor_default = [new Editor()].map((e) => { e._config = {}; return [e._order(), e._shown()]; })[0];
// Opening the card again on a start page that the editor kept (`alerts`): still the tab of the alerts.
const form = { ...editor };
editor._config = { pages: ['home', 'alerts'], start_page: 'alerts' };
const changes = []; editor._changed = (config) => changes.push(config);
editor._fromForm({ start_page: 'place' });
out.editor_start_kept = changes.map((c) => c.start_page);
editor._fromForm({ start_page: 'home' });
out.editor_start_changed = changes.map((c) => c.start_page);
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def card(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    harness = tmp_path_factory.mktemp("lieu") / "harness.mjs"
    harness.write_text(HARNESS, encoding="utf-8")
    done = subprocess.run(["node", str(harness), str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_start_page_and_its_tab(card: dict[str, Any]) -> None:
    start = card["start"]
    assert start[0][:2] == ["place", "risks"] and start[0][2] == ["home", "place"]  # `alerts` is the Risks tab
    assert start[1][:2] == ["place", "climate"]  # `normal` is the Climate tab
    assert start[2][:2] == ["place", "summary"]  # `place` is the Summary
    assert start[3][:2] == ["place", None]  # first of the pages, the Place page: the card opens it on its Summary
    assert start[4][:2] == ["place", "risks"] and start[4][2] == ["place", "home"]  # first of the pages, the old Alerts page
    assert start[5][:2] == ["place", "climate"]  # the start page named wins over the pages


def test_the_links_to_the_old_pages_open_their_tab(card: dict[str, Any]) -> None:
    assert card["go"] == [
        ["alerts", "place", "risks"],  # the warnings of the home page
        ["normal", "place", "climate"],
        ["place", "place", "climate"],  # the bar, on the page: the tab stays
        ["home", "home", "climate"],
        ["place", "place", None],  # the bar, from another page: the Summary
        ["place-again", "place", "water"],  # on the page, a tab chosen stays
        ["alerts-again", "place", "risks"],
        ["water", "place", "water"],  # the drought and the soils of the home page
    ]
    assert card["not_listed"] == "home"  # a card without the page does not go to it


def test_a_screen_going_through_the_pages_comes_to_the_place_page_on_its_opening_tab(card: dict[str, Any]) -> None:
    # As from the bar: the Summary, or the tab of the old page the configuration lists (`normal`: the Climate tab).
    assert card["cycle"] == [["place", None], ["place", "climate"]]


def test_old_configurations_stay_valid(card: dict[str, Any]) -> None:
    assert card["valid"] == [True, True, True, True]  # `alerts` alone is the Place page; an unknown page is dropped, not an error
    assert all("pages: at least one of" in message for message in card["invalid"])


def test_the_editor_offers_the_place_page_once(card: dict[str, Any]) -> None:
    (a, _), (b, _), (c, _) = card["editor"][0], card["editor"][1], card["editor"][2]
    assert a[0] == "place" and a.count("place") == 1 and "alerts" not in a and "normal" not in a
    assert b[:2] == ["place", "home"] and b.count("place") == 1
    assert c[:2] == ["home", "place"] and c.count("place") == 1
    assert [shown for _, shown in card["editor"]] == [["place"], ["place", "home"], ["home", "place"]]
    order, shown = card["editor_default"]
    assert order == shown and order.count("place") == 1 and "alerts" not in order and "normal" not in order


def test_the_editor_keeps_an_old_start_page_until_another_is_chosen(card: dict[str, Any]) -> None:
    assert card["editor_start_kept"] == ["alerts"]  # `place` chosen on the form is what the form showed for `alerts`: unchanged
    assert card["editor_start_changed"] == ["alerts", "home"]


# ------------------------------------------------------------------------------------------------------ the Summary


def test_warnings_that_were_not_read_are_never_said_absent() -> None:
    base = demo("chamonix")
    data = {**base["data"], "warnings": {**base["data"]["warnings"], "max_level": None, "note": None, "vigilances": [], "warnings_read": False, "rivers_read": False}}
    for width in (374, 720):
        words = text(render({**base, "data": data}, width=width)["page"])
        assert "Vigilances inconnues" in words and "Vigicrues : non lu" in words
        assert "pas de vigilance" not in words and "Aucune vigilance" not in words
    # Where Vigicrues does not cover the place, nothing is said of it.
    data["warnings"] = {**data["warnings"], "max_level": "none", "warnings_read": True, "rivers_read": None}
    for width in (374, 720):
        assert "Vigicrues" not in text(render({**base, "data": data}, width=width)["page"]).split("Massif")[0]


def test_warnings_that_no_place_can_be_given_are_never_said_absent() -> None:
    """Italy, Greece, Croatia, Poland: the source answered, with warnings whose areas have no outline here (`not_matchable`)."""
    base = demo("chamonix")
    unknown = {"max_level": None, "note": None, "vigilances": [], "warnings_read": True, "rivers_read": None}
    data = {**base["data"], "warnings": {**base["data"]["warnings"], **unknown}}
    for width in (374, 720):
        words = text(render({**base, "data": data}, width=width)["page"])
        assert "Vigilances inconnues" in words
        assert "pas de vigilance" not in words and "Aucune vigilance" not in words


def test_the_summary_of_chamonix_says_the_seven_things_on_one_page() -> None:
    words = text(render()["page"])
    # The warnings and the rivers of Vigicrues.
    assert "Vigilances officielles" in words and "Avalanches · jaune" in words and "Vigicrues : pas de vigilance" in words
    # The massif of the position (its bulletin of avalanches).
    assert "Massif" in words and "Mont-Blanc · Marqué (3 / 5)" in words and "Neige soufflée" in words
    # The main river, its 48 hours, the groundwater, VigiEau and the soils.
    assert "Rivières, nappe & sécheresse" in words and "0,81 m" in words and "3,38 m³/s" in words and "L'Arve (1,2 km)" in words
    assert "avant-hier" in words and "hier" in words and "maintenant" in words and "48 h" in words
    assert "Débit proche de la normale de décembre (2,8 m³/s)" in words and "La Diosaz 0,98 m" in words and "Nappe Passy" in words
    assert "VigiEau : Vigilance (Arve amont, 0 restr.)" in words and "Sols : Normal" in words
    # The risks at the address, then in the commune.
    assert "Risques à l’adresse & commune" in words and "Radon significatif (classe 3)" in words and "Séisme moyen (zone 4)" in words
    assert "Pollution des sols à l’adresse" in words and "Argiles faible ici, moyen dans la commune" in words
    assert "Dans la commune : Inondation" in words and "10 ICPE (< 5 km, 0 Seveso)" in words
    # The normals and the records of the month, and the day compared.
    assert "Normales & records déc. · Les Houches" in words and "−19,0° (2005)" in words and "+14,5° (2003)" in words
    assert "Aujourd" not in words and "Auj. +2,5° / +5,6°" in words and "Normale déc. −4,6° / +0,7°" in words
    assert "Pluie j. : 0 mm / record 65 mm (1992)" in words and "normale du mois 111 mm" in words
    assert "avant-hier : −6,1° / +2,8° · 3,4 mm" in words
    assert "Chamonix-Mont-Blanc (74056)" in words
    # What the sketch marks "not served yet" is not drawn: the page says only what the API gives.
    assert "ICPE" in words and "Seveso" in words  # served (industrial_sites)
    credit = words[words.index("Données :") :]
    assert "Météo-France" in credit and "Vigicrues" in credit and "VigiEau" in credit and "Hub'Eau" in credit and "Géorisques" in credit


def test_the_summary_in_english_and_on_a_phone() -> None:
    words = text(render(lang="en")["page"])
    assert "Official warnings" in words and "Massif" in words and "Rivers, groundwater & drought" in words
    assert "Risks at the address & commune" in words and "Normals & records Dec" in words
    phone = text(render(lang="en", width=400)["page"])
    # A phone's card: the same blocks, the warnings and the massif in two columns, the rest one under the other.
    assert "Warnings" in phone and "Massif · Mont-Blanc" in phone and "3/5 · Considerable" in phone or "3/5" in phone
    assert "0.81 m" in phone and "Risks at the address & commune" in phone and "Normals & records Dec" in phone


def test_the_summary_is_squeezed_by_the_height_it_was_measured_over() -> None:
    plain = text(render(width=400)["page"])
    assert "Dans la commune : Inondation" in plain and "Nappe Passy" in plain
    steps = [text(render(width=400, tight=t, squeeze=40 * t)["page"]) for t in (1, 2, 3, 4)]
    assert "Dans la commune : Inondation" in steps[0]  # 1: the curve of the river is lower
    assert "Dans la commune : Inondation · Remontée de nappe · Mouvements de terrain · …" in steps[1] and "· Avalanche ·" not in steps[1]  # 2: three risks of the commune
    assert "Dans la commune" not in steps[2] and "Nappe Passy" in steps[2]  # 3: none, the Risks tab says them all
    assert "Dans la commune" not in steps[3] and "Nappe Passy" not in steps[3] and "VigiEau : Vigilance" in steps[3]  # 4: the notes too
    assert "Avalanche" in text(render(width=400, tight=4)["by_tab"]["risks"])  # the Risks tab says them all, squeezed or not


def test_the_summary_without_a_massif_gives_its_row_to_the_warnings() -> None:
    biarritz = render("biarritz")
    words = text(biarritz["page"])
    assert "Massif" not in words and "Vigilances officielles" in words
    assert "L'Adour" in biarritz["by_tab"]["water"] or "Adour" in text(biarritz["by_tab"]["water"])


# ---------------------------------------------------------------------------------------- nothing is lost in the merge


# What the old Alerts page said at Chamonix on 2026-12-15 (wall screen), read on the card before the merge: each is now on the Risks tab,
# apart from the heading "De saison" of a block whose lines are on the Water & Soil tab (the drought, the soil moisture).
OLD_ALERTS = [
    "Vigilance jaune", "Haute-Savoie · Météo-France, lue à 8 h 30", "Avalanches", "jusqu’à 0 h", "Haute-Savoie (74) : Vigilance jaune avalanches",
    "Le bulletin et les conseils de Météo-France", "De saison", "3 · marqué", "Secteur : Mont-Blanc · Neige soufflée, avalanches de glissement",
    "Bulletin valable jusqu’à 18 h", "Risque du bulletin de montagne (BRA), distinct de la vigilance", "Le bulletin d’avalanche de Météo-France",
    "Crues", "Vigicrues", "Aucun tronçon de rivière en vigilance près du lieu.",
]  # fmt: skip
# What the old Normal? page said there: all of it is on the Climate tab.
OLD_NORMAL = [
    "Plus doux que la normale", "Surtout la nuit : minimum 7,1° au-dessus de la normale", "Décembre, records et normales", "station à 6,4 km", "14,5°",
    "record de chaleur", "2 déc. 2003", "5,6°", "maximum du jour · +4,9°", "2,5°", "minimum du jour · +7,1°", "0,7° normale du maximum",
    "−4,6° normale du minimum", "−19°", "record de froid", "30 déc. 2005", "Pluie du jour", "0 mm", "normale du mois 111 mm",
    "record 65 mm · 4 déc. 1992", "Rafales, en km/h", "prévu : AROME-PI", "prévu 13", "Avant-hier à Les Houches", "3,4 mm de pluie",
    "Normale de décembre : −5° / 1°",
    "Données : Météo-France (fiches climatologiques, records depuis 1991, observations) · comparaison calculée par Vigie",
]  # fmt: skip


def test_every_line_of_the_old_alerts_page_is_on_the_risks_tab() -> None:
    risks = text(render()["by_tab"]["risks"])
    water = text(render()["by_tab"]["water"])
    for line in OLD_ALERTS:
        if line == "De saison":
            continue  # said below
        assert line in risks, line
    # The lines of the season that are water (the drought, the soil moisture) moved to the Water & Soil tab, whole; the avalanche stays.
    assert "De saison" in risks and "Avalanches 3 · marqué" in risks and "Humidité du sol sur 10 jours" not in risks and "Les restrictions sur VigiEau" not in risks
    for line in ("Sécheresse", "Sols", "Autour de la normale", "Les restrictions sur VigiEau", "Eaux souterraines", "jusqu’au 20 déc."):
        assert line in water, line


def test_every_line_of_the_old_normal_page_is_on_the_climate_tab() -> None:
    climate = render()["by_tab"]["climate"]
    words = text(climate)
    for line in OLD_NORMAL:
        assert line in words, line
    # The tab is the old page itself: what it drew is what the Climate tab draws.
    assert text(render()["old"]["normal"]) in words


def test_the_risks_tab_is_the_old_alerts_page_then_geo_risks() -> None:
    out = render()
    risks = out["by_tab"]["risks"]
    # The page that was drawn before is drawn first, whole, apart from the lines of water it now leaves to the other tab and its foot.
    old = out["old"]["alerts"]
    head = old[: old.index('<div class="pied">')]
    assert text(head).split(" Crues ")[0] in text(risks)
    assert "Naturels" in text(risks) and "Technologiques" in text(risks) and "Le rapport complet sur Géorisques" in text(risks)
    assert "texte officiel tel quel" in text(risks)  # the credit of an official text keeps its words


def test_the_earthquakes_and_the_floods_of_the_old_alerts_page_are_still_said() -> None:
    base = demo("chamonix")
    quake = {
        "status": "available",
        "attribution": "USGS",
        "earthquakes": [{"id": "x", "magnitude": 5.1, "place": "42 km N of Somewhere", "time_utc": base["now_ms"] // 1000 - 3600, "latitude": 46.2, "longitude": 7.1,
                         "distance_km": 42.0, "depth_km": 10.0, "source": "usgs", "url": None}],
    }
    base["data"] = {**base["data"], "earthquakes": quake}
    out = render(base)
    assert "Séismes proches" in text(out["by_tab"]["risks"]) and "Séismes proches" in text(out["old"]["alerts"])


def test_the_keys_of_every_language_are_the_same() -> None:
    keys = render()["keys"]
    assert set(keys["fr"]) == set(keys["en"])
    for name in ("pl_summary", "pl_climate", "pl_water", "lieu_official", "lieu_massif", "lieu_water", "lieu_risks", "lieu_climate", "lieu_icpe"):
        assert name in keys["fr"] and name in keys["en"], name
    assert not keys["others"]


def test_warnings_not_read_are_said_unknown_on_the_summary_and_on_the_risks_tab() -> None:
    # As the home page says it, and the old Alerts page did; nothing is said of the rivers, not known either.
    base = copy.deepcopy(demo("chamonix"))
    base["data"]["warnings"] = None
    for width in (720, 400):
        out = render(base, width=width)
        summary, risks = text(out["by_tab"]["summary"]), text(out["by_tab"]["risks"])
        assert "Vigilances inconnues" in summary and "Vigilances inconnues" in risks, width
        assert "pas de vigilance" not in summary and "Crues : RAS" not in summary, width


def test_the_climate_tab_is_there_when_the_old_normal_page_drew_the_gusts() -> None:
    # The normals read without a figure of the month or of the records, nor the station's wind or days: the old page drew the gusts
    # forecast, and the Climate tab does.
    base = copy.deepcopy(demo("chamonix"))
    base["data"]["normals"] = {**base["data"]["normals"], "normals": {}, "records": {}}
    base["data"]["station_wind"] = None
    base["data"]["climate_recent"] = None
    out = render(base)
    old = text(out["old"]["normal"])
    assert "climate" in out["tabs"] and "Rafales" in old and old in text(out["by_tab"]["climate"])


def test_the_water_lines_of_the_season_are_not_said_again_on_the_risks_tab() -> None:
    # Biarritz: the soil moisture is a line of the season; the Water & Soil tab says it, the Risks tab not again.
    out = render("biarritz")
    water, risks = text(out["by_tab"]["water"]), text(out["by_tab"]["risks"])
    assert "Humidité du sol sur 10 jours" in water and "Humidité du sol sur 10 jours" not in risks
    assert "Très sec" not in risks


def test_the_notes_under_the_river_of_the_summary_name_each_river_once() -> None:
    # Biarritz: the Adour has two stations near it; the notes give the nearest, then the next river (the Nive).
    words = text(render("biarritz")["by_tab"]["summary"])
    notes = words[words.index("Débit") : words.index("Nappe")]
    assert notes.count("Adour") == 1 and "La Nive" in notes


def test_the_thermometer_of_the_climate_tab_goes_down_to_90_px_when_the_card_is_short() -> None:
    # On a 300 px card the tabs' row takes a line more than the old page had: measured too tall, the thermometer is 90 px (it stopped
    # at 110, and the tab ran 17 px over its height).
    climate = render(width=300, view="climate", squeeze=400)["by_tab"]["climate"]
    assert "90" in re.findall(r'<svg width="\d+" height="(\d+)"', climate)


def test_a_swipe_goes_through_the_tabs_of_the_page_before_the_next_page() -> None:
    """The tabs of the Sea and Mountain pages as those of the Place page; a page without tabs is left at once."""
    got = run(r"""
const swipes = (page, n, step, at) => {
  const card = new VigieCard(); card._render = () => {}; card.setConfig({}); card._visible = ['home', 'sea', 'mountain']; card._page = page;
  const tabs = Array.from({ length: n }, (_, k) => ({ getAttribute: () => String(k === at), click: () => { at = k; } }));
  const root = { querySelectorAll: (sel) => (sel.includes('.mc-switch [data-marine-tab]') && sel.includes('.mtn-tabs [data-mtn-tab]') ? tabs : []) }, seen = [];
  for (let k = 0; k < 3; k++) { card._swiped(root, step); seen.push(card._page === page ? at : card._page); if (card._page !== page) break; }
  return seen;
};
return [swipes('sea', 3, 1, 0), swipes('mountain', 3, -1, 2), swipes('home', 0, 1, -1), swipes('mountain', 0, 1, -1)];
""", {})  # fmt: skip
    assert got == [[1, 2, "mountain"], [1, 0, "sea"], ["sea"], [-1, -1, -1]]
