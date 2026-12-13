"""The places kept from the card's Map page (ADR 0081, sketch "un lieu choisi sur la carte" of 2026-12-13): the sheet of a point
picked on the map and of a place kept, the form of its name, the list of the places, the menu of the name of the place in the
head, and the card shown for a place (``vigie/card/data_at``) until the place of Home Assistant comes back.

The weather of a point is what the integration makes (``towns.town_weather``) of a real answer of ``/v1/points`` for the Basque
coast; the card's data are the answers recorded for Biarritz. The pages are drawn by Node outside a browser; the gestures on
the map itself (MapLibre, WebGL) are tried in a real Home Assistant.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import NORMALS, POINT, TIDES, recorded
from .test_card_map import render
from .test_card_season import text
from .test_card_towns import BIARRITZ, run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

FISHING = {"id": "a1b2c3", "name": "Coin de pêche", "lat": 43.527, "lon": -1.523, "icon": "fish"}
COUNTRY = {"id": "d4e5f6", "name": "Maison de campagne", "lat": 43.425, "lon": -1.505, "icon": "home"}
PICKED = {"lat": 43.4832, "lon": -1.5586}


def sheet(point: dict[str, Any], lang: str = "fr") -> str:
    return run("const c = makeContext(i.lang, true, 420, { point: null }, { _pages: PAGE_IDS }); return mapPointSheet(c, i.point);", {"lang": lang, "point": point})


# ------------------------------------------------------------------------------------------------------------- the sheets
def test_a_point_picked_shows_its_weather_and_can_be_kept_or_shown_whole() -> None:
    html = sheet({**PICKED, "weather": BIARRITZ, "savedReady": True, "savedCount": 2})
    words = text(html)
    assert words.startswith("Point choisi 43,483° N · 1,559° O · Maintenant")
    assert f"{round(BIARRITZ['current']['temp_c'])}°" in words  # its weather, as a town's
    assert "data-mine-name>" in html and "Garder ce lieu" in words and "data-at-show" in html and "Toute sa météo" in words
    # Read for its cell, not yet: said; an integration that cannot read it: said too.
    assert "Lecture de la météo de ce point…" in text(sheet({**PICKED, "savedReady": True, "savedCount": 0}))
    assert "La météo de ce point n’a pas pu être lue." in text(sheet({**PICKED, "failed": True, "savedReady": True, "savedCount": 0}))
    # Twenty places kept: no more, and why; the places not read yet: no button to keep.
    full = sheet({**PICKED, "weather": BIARRITZ, "savedReady": True, "savedCount": 20})
    assert "data-mine-name disabled" in full and "20 lieux au plus : retirez-en un pour en garder un autre." in text(full)
    assert "data-mine-name" not in sheet({**PICKED, "weather": BIARRITZ, "savedReady": False, "savedCount": 0})
    # South and west, in English.
    en = text(sheet({"lat": -33.8688, "lon": 151.2093, "weather": None, "savedReady": True, "savedCount": 0}, "en"))
    assert en.startswith("Point chosen 33.869° S · 151.209° E") and "Keep this place" in en and "All its weather" in en
    assert "1,559° W" not in text(sheet({**PICKED, "savedReady": True, "savedCount": 0}, "en")) and "1.559° W" in text(sheet({**PICKED, "savedReady": True, "savedCount": 0}, "en"))


def test_a_place_kept_shows_its_name_and_can_be_shown_renamed_or_removed() -> None:
    html = sheet({"lat": FISHING["lat"], "lon": FISHING["lon"], "place": FISHING, "weather": BIARRITZ, "savedReady": True, "savedCount": 1})
    assert text(html).startswith("Coin de pêche Lieu gardé · 43,527° N · 1,523° O · Maintenant")
    assert "data-at-show" in html and 'data-mine-rename aria-label="Renommer"' in html and 'data-mine-remove aria-label="Retirer"' in html
    assert "data-mine-name" not in html  # already kept
    ask = sheet({"lat": FISHING["lat"], "lon": FISHING["lon"], "place": FISHING, "removing": True, "savedReady": True, "savedCount": 1})
    assert "Retirer «&nbsp;Coin de pêche&nbsp;» de vos lieux&nbsp;?" in ask and "data-mine-remove-ok" in ask and "data-mine-cancel" in ask
    error = sheet({"lat": 1, "lon": 1, "place": FISHING, "error": "unknown_error", "savedReady": True, "savedCount": 1})
    assert "Home Assistant n’a pas gardé ce changement." in text(error)


def test_the_form_of_the_name_keeps_what_is_typed_and_offers_ideas_and_six_icons() -> None:
    html = sheet({**PICKED, "weather": BIARRITZ, "naming": {"name": "Coin de pêche", "icon": "fish"}, "savedReady": True, "savedCount": 0})
    assert 'maxlength="40" data-name-input value="Coin de pêche"' in html and "13/40" in html
    assert "Lecture" not in html and "thrs" not in html  # the weather makes room for the form
    assert [b for b in ("Maison de campagne", "Coin de pêche", "Chalet") if f'data-name-idea="{b}"' in html] == ["Maison de campagne", "Coin de pêche", "Chalet"]
    assert html.count("data-name-icon=") == 6 and 'data-name-icon="fish" aria-pressed="true" aria-label="Pêche"' in html
    assert "data-name-keep>" in html and "data-name-cancel" in html
    empty = sheet({**PICKED, "naming": {"name": "  ", "icon": "pin"}, "savedReady": True, "savedCount": 0})
    assert "data-name-keep disabled" in empty and 'data-name-icon="pin" aria-pressed="true"' in empty
    # A name with a quote stays a name.
    assert 'value="L&quot;étang"' in sheet({**PICKED, "naming": {"name": 'L"étang', "icon": "pin"}, "savedReady": True, "savedCount": 0})


# --------------------------------------------------------------------------------------------------- the list and the menu
def test_the_list_of_the_places_has_the_place_of_home_assistant_first_then_the_places_kept() -> None:
    html = run(
        "const c = makeContext('fr', true, 420, { point: null }, { _pages: PAGE_IDS }); c.homePlace = { name: 'Biarritz', temp: 14.2 };"
        " c.saved = i.saved; c.mapSelectedId = i.saved[0].id; return placesPanel(c);",
        {"saved": [{**FISHING, "temp": 13.2}, {**COUNTRY, "temp": None}]},
    )
    assert text(html).startswith("Lieux Biarritz le lieu de Home Assistant 14° Coin de pêche 13° Maison de campagne Double-clic ou appui long sur la carte")
    assert 'data-place-go="@home"' in html and f'class="lr on" data-place-go="{FISHING["id"]}"' in html


def test_the_name_of_the_place_in_the_head_opens_the_menu_of_the_places_once_one_is_kept() -> None:
    out = run(
        """
        const c = makeContext('fr', true, 420, { title: 'Vigie Biarritz' }, { _pages: i.pages, _at: i.at, name: i.at ? i.at.name : undefined });
        c.homeData = { title: 'Vigie Biarritz' }; c.homeName = 'Biarritz'; c.saved = i.saved; c.atMenuOn = i.saved.length > 0 || !!i.at;
        return { head: header(c).name, menu: atMenu(c) };
        """,
        {"pages": ["home", "map"], "at": FISHING, "saved": [FISHING, COUNTRY]},
    )
    assert 'class="lieu choix" data-at-menu aria-expanded="false" aria-label="Choisir le lieu affiché"' in out["head"] and "Coin de pêche" in out["head"]
    menu = out["menu"]
    assert text(menu) == "Biarritz le lieu de Home Assistant Coin de pêche Maison de campagne Ajouter un lieu sur la carte"
    assert 'aria-checked="false" data-at="@home"' in menu and f'aria-checked="true" data-at="{FISHING["id"]}"' in menu and 'data-go="map"' in menu
    # No place kept, the place of Home Assistant shown: the head as before.
    plain = run(
        "const c = makeContext('fr', true, 420, { title: 'Vigie Biarritz' }, { _pages: ['home'] }); c.atMenuOn = false; return header(c).name;", {}
    )
    assert "data-at-menu" not in plain and "Biarritz" in plain
    # A point shown without a name, and no Map page: listed with its position, no way to add one.
    point = run(
        "const c = makeContext('fr', true, 420, { title: null }, { _pages: ['home'], _at: i.at }); c.homeName = 'Biarritz'; c.saved = []; return atMenu(c);",
        {"at": {"id": None, "name": "Point choisi", **PICKED}},
    )
    assert "Point choisi 43,483° N · 1,559° O" in text(point) and 'data-go="map"' not in point


def test_the_map_page_has_the_button_of_the_places_the_hint_and_the_sheet_of_a_point() -> None:
    page = render(extra={"savedReady": True, "pickHint": True})["page"]
    assert 'class="clq lx" data-places aria-expanded="false" aria-label="Lieux"' in page and 'style="top:50px"' in page
    assert "Double-clic ou appui long&nbsp;: la météo de ce point" in page
    assert "pick-hint" not in render(extra={"savedReady": True, "pickHint": False})["page"]
    assert "data-places" not in render(extra={"savedReady": False, "pickHint": True})["page"]  # an integration without the places
    listed = render(extra={"savedReady": True, "placesOpen": True, "homePlace": {"name": "Biarritz", "temp": 14}, "saved": [FISHING]})["page"]
    assert "lieux-liste" in listed and "vt-moments" not in listed
    picked = render(extra={"savedReady": True, "mapSelected": {"point": {**PICKED, "weather": BIARRITZ, "savedReady": True, "savedCount": 0}}})["page"]
    assert "Point choisi" in text(picked) and "vt-moments" not in picked and "pick-hint" not in picked


# ------------------------------------------------------------------------------------------- the card shown for a place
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
const stored = new Map();
globalThis.localStorage = { getItem: (k) => (stored.has(k) ? stored.get(k) : null), setItem: (k, v) => stored.set(k, String(v)) };
const [card, data, saved] = process.argv.slice(2);
const answer = JSON.parse(await readFile(data, 'utf8')), SAVED = JSON.parse(await readFile(saved, 'utf8'));
await import(pathToFileURL(card).href);
const Card = customElements.get('vigie-card');
const drawn = (c) => c.shadowRoot.querySelector('.root').innerHTML;
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const asked = [], out = {};
let follow = null, failAt = false;
const orange = { max_level: 'orange', server_utc: 1, note: null, attribution: 'Vigie', vigilances: [{ level: 'orange', phenomenon: 'wind', onset: null, expires: null }] };
const card1 = new Card();
card1.setConfig({ spot: 'none', pages: ['home', 'details', 'alerts', 'sea', 'normal'] });
card1.hass = {
  language: 'fr', locale: { language: 'fr' }, themes: { darkMode: true }, states: {},
  connection: { subscribeMessage: async (cb, msg) => { asked.push(msg); if (msg.type === 'vigie/card/saved_places/subscribe') { follow = cb; cb({ places: SAVED }); } else cb({ spots: null }); return () => {}; } },
  callWS: async (msg) => {
    asked.push(msg);
    if (msg.type === 'vigie/card/data') return answer;
    if (msg.type === 'vigie/card/data_at') { if (failAt) throw { code: 'unavailable' }; return { ...answer, title: null, at: { lat: msg.lat, lon: msg.lon }, warnings: orange }; }
    if (msg.type === 'vigie/card/saved_places/set') return { entry_id: 'e1', places: msg.places };
    if (msg.type === 'vigie/card/towns') return { towns: [] };
    return { risks: null, water: null };
  },
};
await tick(); await tick();
out.home = drawn(card1); out.home_pages = card1._visible;
card1._atMenuOpen = true; card1._render(); out.menu = drawn(card1); card1._atMenuOpen = false;
card1._showAt(SAVED[0]); await tick(); await tick();
out.at = drawn(card1); out.at_pages = card1._visible;
out.asked_at = asked.filter((m) => m.type === 'vigie/card/data_at');
follow({ places: [{ ...SAVED[0], name: 'Spot du matin' }, SAVED[1]] });
out.renamed = drawn(card1);
card1._touched = Date.now() - 61000; card1._idle();
out.idle_at = card1._at ?? null; out.after_idle = drawn(card1);
card1._showAt(SAVED[1]); await tick(); follow({ places: [SAVED[0]] });
out.removed_at = card1._at ?? null;
failAt = true; card1._showAt(SAVED[0]); await tick(); await tick();
out.failed = drawn(card1); failAt = false;
card1._showAt(null);
card1._mapSel = { kind: 'point', id: 'p', point: { lat: 43.6, lon: -1.4 } };
card1._naming = { id: null, name: '  Chalet  ', icon: 'mountain', lat: 43.6, lon: -1.4 };
await card1._nameKeep();
out.set = asked.filter((m) => m.type === 'vigie/card/saved_places/set').pop();
out.sel = card1._mapSel; out.naming = card1._naming ?? null;
card1._pickAt = 0; card1._mapPick({ lat: 43.123456, lng: 358.5 }); out.pick = card1._mapSel;
card1._mapPick({ lat: 1, lng: 1 }); out.pick_again = card1._mapSel;
out.hint_stored = stored.get('vigie-card-pick-hint') ?? null;
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def shown(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    tmp = tmp_path_factory.mktemp("at")
    answer: dict[str, Any] = {
        "entry_id": "e1", "title": "Vigie Biarritz", "language": "fr", "read_utc": 1795350600,
        "point": recorded(POINT), "tides": recorded(TIDES), "normals": recorded(NORMALS), "station_wind": None,
        "warnings": {"max_level": "none", "server_utc": 1795350600, "note": None, "attribution": "Vigie", "vigilances": []},
        "earthquakes": None, "spot": None, "activities": None,
    }  # fmt: skip
    (tmp / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
    (tmp / "saved.json").write_text(json.dumps([FISHING, COUNTRY]), encoding="utf-8")
    harness = tmp / "harness.mjs"
    harness.write_text(HARNESS, encoding="utf-8")
    done = subprocess.run(["node", str(harness), str(CARD_FILE), str(tmp / "answer.json"), str(tmp / "saved.json")],
                          capture_output=True, text=True, encoding="utf-8", check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_the_head_lists_the_places_kept_and_the_card_shows_one_until_home_assistant_s_comes_back(shown: dict[str, Any]) -> None:
    assert "data-at-menu" in shown["home"] and "Biarritz" in text(shown["home"]) and "sea" in shown["home_pages"]
    assert "lieux-menu" in shown["menu"] and "Coin de pêche" in text(shown["menu"])
    # The fishing spot: its weather asked at its position, its name and its warning in the head, without the pages of the house.
    assert [(m["lat"], m["lon"]) for m in shown["asked_at"]][:1] == [(FISHING["lat"], FISHING["lon"])]
    assert "Coin de pêche" in text(shown["at"]) and "Vent orange" in text(shown["at"])
    assert "sea" not in shown["at_pages"] and "home" in shown["at_pages"]
    # Renamed on another screen: the head follows.
    assert "Spot du matin" in text(shown["renamed"])
    # Left alone a minute: back to the place of Home Assistant.
    assert shown["idle_at"] is None and "Spot du matin" not in text(shown["after_idle"]).split("Biarritz")[0]
    # The place shown taken away on another screen: back too.
    assert shown["removed_at"] is None
    # A place that does not answer: its name, and the way back.
    assert "Coin de pêche" in text(shown["failed"]) and 'data-at="@home"' in shown["failed"] and "Revenir à Biarritz" in text(shown["failed"])


def test_a_name_kept_is_written_for_every_screen_and_a_point_is_picked_once(shown: dict[str, Any]) -> None:
    places = shown["set"]["places"]
    assert [p["name"] for p in places] == ["Coin de pêche", "Chalet"]  # trimmed, after the places kept
    new = places[-1]
    assert new["icon"] == "mountain" and (new["lat"], new["lon"]) == (43.6, -1.4) and new["id"] and new["id"] != FISHING["id"]
    assert shown["sel"]["kind"] == "mine" and shown["sel"]["id"] == new["id"] and shown["naming"] is None
    # A point picked: at four decimals, its longitude brought back to the map; the same touch's second event is not a new pick.
    assert shown["pick"]["kind"] == "point" and shown["pick"]["point"] == {"lat": 43.1235, "lon": -1.5}
    assert shown["pick_again"] == shown["pick"] and shown["hint_stored"] == "1"


def test_the_card_names_the_places_in_both_languages() -> None:
    source = Path(CARD_FILE).read_text(encoding="utf-8")
    for key in ("mp_point", "mp_keep_place", "mp_all_weather", "mp_places_hint", "at_menu", "at_back", "mp_name_ideas"):
        assert source.count(f"{key}: ") == 2, key
