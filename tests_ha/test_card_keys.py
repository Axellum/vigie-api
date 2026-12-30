"""The keyboard on the card: what ← and →, then Escape do (audit of 2026-12-22).

The arrows changed the page even from a strip of the home page, which could then not be read at the keyboard, and from the cursor of
the radar; Escape closed nothing. The card runs in Node, its `_key` given the keys a browser would: what a key is pressed on is
said by the selectors it answers. The same gestures in a browser are in ``tools/card_demo_fit.py`` (`KEYS`).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

HARNESS = r"""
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
const Card = customElements.get('vigie-card');
const card = (page) => {
  const c = new Card();
  c.setConfig({ pages: ['home', 'details', 'place', 'map'] });
  c._render = () => {}; c._visible = ['home', 'details', 'place', 'map']; c._page = page;
  return c;
};
// A key pressed on an element inside `inside` (the selectors it or a parent answers): the page after it, whether the card kept it.
const press = (c, key, inside = [], more = {}) => {
  const did = { stopped: false, prevented: false };
  const closest = (sel) => (sel.split(',').some((s) => inside.includes(s)) ? {} : null);
  c._key({ key, ...more, target: { closest }, stopPropagation() { did.stopped = true; }, preventDefault() { did.prevented = true; } });
  return { page: c._page, ...did };
};
const out = {};
out.next = press(card('home'), 'ArrowRight');
out.before = press(card('details'), 'ArrowLeft');
out.last = press(card('map'), 'ArrowRight');
out.strip = press(card('home'), 'ArrowRight', ['.defil']);
out.moments = press(card('map'), 'ArrowLeft', ['.vt-moments']);
out.cursor = press(card('details'), 'ArrowRight', ['input']);
out.in_menu = [['.lieux-menu'], ['.clq-menu'], ['.fiche']].map((inside) => press(card('map'), 'ArrowLeft', inside).page);
out.back = press(card('details'), 'ArrowLeft', [], { altKey: true });
// Escape: one thing at a time, the last opened first; nothing open, the key is left to Home Assistant.
const map = card('map');
map._mapSel = { kind: 'spot', id: 'a' }; map._mapMenu = true; map._atMenuOpen = true; map._naming = { name: '', icon: 'pin' };
const state = () => ({ at: !!map._atMenuOpen, layers: !!map._mapMenu, naming: !!map._naming, sheet: !!map._mapSel });
out.escape = [];
for (let i = 0; i < 5; i++) { const did = press(map, 'Escape'); out.escape.push({ ...state(), stopped: did.stopped }); }
const places = card('map'); places._placesOpen = true; press(places, 'Escape'); out.places = places._placesOpen;
const menu = card('home'); menu._atMenuOpen = true; press(menu, 'Escape'); out.menu_home = menu._atMenuOpen;
// In the name of a place, the keys are the name's.
const naming = card('map'); naming._naming = { id: null, name: 'x' }; naming._mapSel = { kind: 'point', id: 'p' };
out.typing = press(naming, 'ArrowRight', ['[data-name-input]', 'input']);
press(naming, 'Escape', ['[data-name-input]', 'input']); out.named = { naming: !!naming._naming, sheet: !!naming._mapSel };
// What takes the focus back after a drawing: `_focusKept` before it, `_focusBack` after it, over a drawing of a few elements. `is`: the
// selectors an element or a parent answers; `off`: it does not take the focus; `gone`: it is not in the next drawing.
const page = { name: 'page', is: ['.page'] };
const focusAfter = (shown, drawn, before, after, more = {}) => {
  const c = card(shown); c._drawnPage = drawn; c._mapSel = more.sheet || null; c._drawnSheet = more.drawnSheet || null;
  const root = { activeElement: null };
  const make = (e) => ({ ...e, tabIndex: 0, attributes: Object.entries(e.data || {}).map(([name, value]) => ({ name, value })),
    closest: (sel) => (sel.split(',').some((s) => e.is?.includes(s)) ? {} : null), matches: (sel) => sel.split(',').some((s) => (e.own || e.is)?.includes(s)),
    focus() { if (!e.off) root.activeElement = this; } });
  const answers = (e, sel) => (e.own || e.is)?.includes(sel) || e.attributes.some((a) => sel === `[${a.name}="${a.value}"]` || sel === `[${a.name}]`);
  let all = before.map(make);
  root.querySelectorAll = (sel) => all.filter((e) => answers(e, sel));
  root.querySelector = (sel) => root.querySelectorAll(sel)[0] || null;
  root.contains = (e) => all.includes(e);
  root.activeElement = more.none ? null : all[more.at || 0];
  c.shadowRoot = root;
  const kept = c._focusKept(), el = root.activeElement;
  all = [...(more.same ? [el] : []), ...after.map(make)]; root.activeElement = more.typing ? all[0] : null; // what the drawing does
  c._focusBack(kept, all.find((e) => e.name === 'page'));
  return root.activeElement?.name ?? null;
};
const tab = { name: 'open tab', is: ['.nav [aria-selected="true"]', '.nav'], data: { 'data-go': 'details' } };
const cursor = { name: 'cursor', is: ['.carte-zone'], data: { 'data-radar-frame': '' } };
const pin = { name: 'pin', is: ['.carte-zone'], data: { 'data-pin': 'a' } }, sheet = { name: 'sheet', is: ['.fiche'] };
const row = (n) => ({ name: `row ${n}`, is: ['.lieux-menu'], own: ['x'], data: { 'data-at': n } }), opener = { name: 'menu button', data: { 'data-at-menu': '' } };
out.focus = {
  tab: focusAfter('details', 'home', [tab], [tab, page]),
  link: focusAfter('details', 'home', [{ name: 'pill', data: { 'data-go': 'details' } }], [{ name: 'other', data: { 'data-go': 'x' } }, tab, page]),
  page: focusAfter('details', 'home', [page], [tab, page]),
  cursor: focusAfter('map', 'map', [cursor], [cursor, page]), // its arrows must not become the page's
  second: focusAfter('place', 'place', [{ name: 'first', data: { 'data-go': 'map' } }, { name: 'second', data: { 'data-go': 'map' } }],
    [{ name: 'first', data: { 'data-go': 'map' } }, { name: 'second', data: { 'data-go': 'map' } }, page], { at: 1 }),
  opened: focusAfter('map', 'map', [pin], [pin, sheet, page], { sheet: { id: 'a' } }),
  kept: focusAfter('map', 'map', [pin], [sheet, page], { sheet: { id: 'a' }, drawnSheet: '{"id":"a"}', same: true }),
  closed: focusAfter('home', 'home', [row('a')], [opener, page]), // Escape from a line of the menu
  in_menu: focusAfter('home', 'home', [row('a'), row('b')], [opener, row('a'), row('b'), page], { at: 1 }),
  disabled: focusAfter('sea', 'sea', [{ name: 'step', data: { 'data-marine-step': '1' } }], [{ name: 'step', off: true, data: { 'data-marine-step': '1' } }, page]),
  typing: focusAfter('map', 'map', [cursor], [{ name: 'name being typed' }, cursor, page], { typing: true }),
  none: focusAfter('home', 'home', [opener], [opener, page], { none: true }),
};
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def keys(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    harness = tmp_path_factory.mktemp("keys") / "harness.mjs"
    harness.write_text(HARNESS, encoding="utf-8")
    done = subprocess.run(["node", str(harness), str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_arrows_change_the_page_and_stop_at_the_ends(keys: dict[str, Any]) -> None:
    assert keys["next"]["page"] == "details"
    assert keys["before"]["page"] == "home"
    assert keys["last"]["page"] == "map"


def test_the_arrows_are_a_strips_or_a_cursors_when_pressed_on_it(keys: dict[str, Any]) -> None:
    # Not prevented: the browser scrolls the strip, or moves the cursor.
    assert keys["strip"] == {"page": "home", "stopped": False, "prevented": False}
    assert keys["moments"] == {"page": "map", "stopped": False, "prevented": False}
    assert keys["cursor"] == {"page": "details", "stopped": True, "prevented": False}
    assert keys["in_menu"] == ["map"] * 3  # an open menu or sheet does not lead to another page


def test_the_back_key_of_the_browser_is_left_to_it(keys: dict[str, Any]) -> None:
    assert keys["back"] == {"page": "details", "stopped": False, "prevented": False}


def test_escape_closes_one_thing_at_a_time_then_is_left_to_home_assistant(keys: dict[str, Any]) -> None:
    assert keys["escape"] == [
        {"at": False, "layers": True, "naming": True, "sheet": True, "stopped": True},
        {"at": False, "layers": False, "naming": True, "sheet": True, "stopped": True},
        {"at": False, "layers": False, "naming": False, "sheet": True, "stopped": True},
        {"at": False, "layers": False, "naming": False, "sheet": False, "stopped": True},
        {"at": False, "layers": False, "naming": False, "sheet": False, "stopped": False},
    ]
    assert keys["places"] is False and keys["menu_home"] is False


def test_a_key_typed_in_a_name_is_the_names(keys: dict[str, Any]) -> None:
    assert keys["typing"] == {"page": "map", "stopped": True, "prevented": False}
    assert keys["named"] == {"naming": False, "sheet": True}  # Escape leaves the form, not the sheet


def test_the_focus_comes_back_after_a_drawing(keys: dict[str, Any]) -> None:
    assert keys["focus"] == {
        "tab": "open tab",
        "link": "open tab",  # a link that led to another page: its tab, not the top of the document
        "page": "page",
        "cursor": "cursor",  # on the page, its next arrow would change the page
        "second": "second",
        "opened": "sheet",  # the sheet a pin opened, a dialog
        "kept": "pin",  # drawn again with the same sheet, the pin keeps it
        "closed": "menu button",
        "in_menu": "row b",
        "disabled": "page",
        "typing": "name being typed",
        "none": None,  # nothing had it: the card takes it from nobody
    }
