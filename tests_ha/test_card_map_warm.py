"""The Map page made ready before it is opened (speed audit of 2026-11-29): once the card has drawn its data, when the browser is
idle, MapLibre is loaded and the spots and the places are asked, without making the map itself (no WebGL context, no tile).

The card runs in Node with a few stand-ins for the browser: an element that is on the screen, a canvas that has WebGL 2, and an
idle callback the test runs by hand. MapLibre cannot be imported there; the test sees that it was asked for.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import NORMALS, POINT, TIDES, recorded

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
class El {
  constructor() { this.style = {}; this.innerHTML = ''; this.classList = { toggle() {}, add() {}, remove() {} }; this.dataset = {}; }
  addEventListener() {}
  querySelector() { return this._child || (this._child = new El()); }
  querySelectorAll() { return []; }
  getElementById() { return null; }
  appendChild() {}
  prepend() {}
  getContext() { return { getExtension: () => null }; } // a canvas with WebGL 2
}
const idle = [];
const defined = {};
const context = {
  console, setTimeout, clearTimeout, Promise, JSON, Map, Set,
  HTMLElement: class extends El {
    attachShadow() { this.shadowRoot = new El(); return this.shadowRoot; }
    getBoundingClientRect() { return { width: 480 }; }
    get isConnected() { return true; }
  },
  customElements: { get: (tag) => defined[tag], define: (tag, cls) => { defined[tag] = cls; } },
  document: { createElement: () => new El(), addEventListener() {}, removeEventListener() {}, hidden: false },
  localStorage: { getItem: () => null, setItem() {} },
  requestIdleCallback: (fn) => { idle.push(fn); },
};
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
(async () => {
  const asked = [];
  const Card = defined['vigie-card'];
  const card = new Card();
  card.setConfig({ type: 'custom:vigie-card', spot: 'auto', ...(input.config || {}) });
  card.hass = {
    language: 'fr', locale: { language: 'fr' }, themes: { darkMode: true }, states: {}, connection: null,
    callWS: async (msg) => { asked.push(msg.type); return msg.type === 'vigie/card/data' ? input.data : msg.type === 'vigie/card/map' ? { spots: [] } : { places: [] }; },
  };
  for (let i = 0; i < 5; i += 1) await tick();
  const before = [...asked], waiting = idle.length;
  // The page opened while the spots are asked ahead: what makes the map waits for the same answer.
  let race = null;
  if (input.race) {
    let give; const send = card.hass ? card.hass.callWS : card._hass.callWS;
    card._hass.callWS = (msg) => (msg.type === 'vigie/card/map' ? new Promise((resolve) => { asked.push(msg.type); give = () => resolve({ spots: [{ id: 's' }] }); }) : send(msg));
    card._fetchMap();
    let had = 'not waited'; const second = card._fetchMap().then(() => { had = !!card._mapData; });
    await tick(); race = { early: had, asks: asked.filter((t) => t === 'vigie/card/map').length };
    give(); await second; race.had = had;
  }
  idle.splice(0).forEach((fn) => fn());
  const libAsked = vm.runInContext('mapLib !== null', context); // the import under way (it fails in Node, after this line)
  for (let i = 0; i < 5; i += 1) await tick();
  process.stdout.write(JSON.stringify({ before, waiting, after: asked, libAsked, map: !!card._mapData, gl: !!card._gl, places: !!card._places, race }));
})().catch((err) => { console.error(err); process.exit(1); });
"""


ANSWER: dict[str, Any] = {
    "entry_id": "e1", "title": "Vigie Biarritz", "language": "fr", "read_utc": "2026-11-22T13:10:00Z",
    "point": recorded(POINT), "tides": recorded(TIDES), "normals": recorded(NORMALS), "station_wind": None,
    "warnings": {"max_level": "green", "server_utc": "2026-11-22T13:10:00Z", "note": None, "attribution": "Vigie", "vigilances": []},
    "earthquakes": None, "spot": None, "activities": None,
}  # fmt: skip


def warm(config: dict[str, Any], race: bool = False) -> dict[str, Any]:
    result = subprocess.run(
        ["node", "-e", RUNNER, str(CARD_FILE)],
        input=json.dumps({"config": config, "data": ANSWER, "race": race}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_map_page_is_made_ready_when_the_browser_is_idle() -> None:
    out = warm({"pages": ["home", "map"]})
    assert out["before"] == ["vigie/card/data"]  # nothing for the map before the card has drawn its data
    assert out["waiting"] == 1
    assert out["libAsked"] is True
    assert "vigie/card/map" in out["after"] and "vigie/card/places" in out["after"]
    assert out["map"] is True and out["places"] is True
    assert out["gl"] is False  # the map itself is made when the page opens


def test_the_page_opened_while_the_spots_are_asked_ahead_waits_for_them() -> None:
    # Not waited for, the map was made without the kept beaches: centred on the place, with no beach in view on a phone.
    out = warm({"pages": ["home", "map"]}, race=True)
    assert out["race"] == {"early": "not waited", "asks": 1, "had": True}


def test_nothing_is_made_ready_for_a_card_without_the_map_page() -> None:
    out = warm({"pages": ["home", "details"]})
    assert out["waiting"] == 0
    assert out["libAsked"] is False
    assert out["after"] == ["vigie/card/data"]


def test_the_map_page_shown_first_makes_its_map_at_once() -> None:
    out = warm({"pages": ["map", "home"]})
    assert out["waiting"] == 0  # the page itself asks, nothing is waiting for the browser to be idle
