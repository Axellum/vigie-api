"""The keyboard on the card: what ← and →, then Escape do (audit of 2026-12-22).

The arrows changed the page even from a strip of the home page, which could then not be read at the keyboard, and from the cursor of
the radar; Escape closed nothing. The card runs in Node, its `_key` given the keys a browser would: what a key is pressed on is
said by the selectors it answers. The scroll of the strip and the focus given back after a drawing are the browser's.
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
out.back = press(card('details'), 'ArrowLeft', [], { altKey: true });
// Escape: one thing at a time, the last opened first; nothing open, the key is left to Home Assistant.
const map = card('map');
map._mapSel = { kind: 'spot', id: 'a' }; map._mapMenu = true; map._atMenuOpen = true; map._removing = 'a';
const state = () => ({ at: !!map._atMenuOpen, layers: !!map._mapMenu, removing: !!map._removing, sheet: !!map._mapSel });
out.escape = [];
for (let i = 0; i < 5; i++) { const did = press(map, 'Escape'); out.escape.push({ ...state(), stopped: did.stopped }); }
const places = card('map'); places._placesOpen = true; press(places, 'Escape'); out.places = places._placesOpen;
const menu = card('home'); menu._atMenuOpen = true; press(menu, 'Escape'); out.menu_home = menu._atMenuOpen;
// In the name of a place, the keys are the name's.
const naming = card('map'); naming._naming = { id: null, name: 'x' }; naming._mapSel = { kind: 'point', id: 'p' };
out.typing = press(naming, 'ArrowRight', ['[data-name-input]', 'input']);
press(naming, 'Escape', ['[data-name-input]', 'input']); out.named = { naming: !!naming._naming, sheet: !!naming._mapSel };
// What takes the focus back after a drawing.
const kept = (page, drawn, is, attrs = [], dataset = {}) => {
  const c = card(page); c._drawnPage = drawn;
  const has = (sel) => sel.split(',').some((s) => is.includes(s));
  c.shadowRoot = { activeElement: { closest: (sel) => (has(sel) ? {} : null), matches: has, hasAttribute: (a) => attrs.includes(a), dataset } };
  return c._focusKept();
};
out.focus = {
  tab: kept('details', 'home', ['.nav']), strip: kept('home', 'home', ['.defil'], [], { defil: 'd' }), page: kept('home', 'home', ['.page']),
  layers: kept('map', 'map', ['.carte-zone'], ['data-layers']), pin: kept('map', 'map', ['.carte-zone']), link: kept('place', 'home', []), other: kept('home', 'home', []),
};
const none = card('home'); none.shadowRoot = { activeElement: null }; out.focus.none = none._focusKept();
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


def test_the_back_key_of_the_browser_is_left_to_it(keys: dict[str, Any]) -> None:
    assert keys["back"] == {"page": "details", "stopped": False, "prevented": False}


def test_escape_closes_one_thing_at_a_time_then_is_left_to_home_assistant(keys: dict[str, Any]) -> None:
    assert keys["escape"] == [
        {"at": False, "layers": True, "removing": True, "sheet": True, "stopped": True},
        {"at": False, "layers": False, "removing": True, "sheet": True, "stopped": True},
        {"at": False, "layers": False, "removing": False, "sheet": True, "stopped": True},
        {"at": False, "layers": False, "removing": False, "sheet": False, "stopped": True},
        {"at": False, "layers": False, "removing": False, "sheet": False, "stopped": False},
    ]
    assert keys["places"] is False and keys["menu_home"] is False


def test_a_key_typed_in_a_name_is_the_names(keys: dict[str, Any]) -> None:
    assert keys["typing"] == {"page": "map", "stopped": True, "prevented": False}
    assert keys["named"] == {"naming": False, "sheet": True}  # Escape leaves the form, not the sheet


def test_the_focus_comes_back_after_a_drawing(keys: dict[str, Any]) -> None:
    tab = '.nav [aria-selected="true"]'
    assert keys["focus"] == {
        "tab": tab, "strip": '.defil[data-defil="d"]', "page": ".page", "layers": "[data-layers]",
        "pin": ".fiche",  # the sheet it opened, so that Escape closes it
        "link": tab,  # a link that led to another page: its tab, not the top of the document
        "other": None, "none": None,
    }
