"""The layers of the card's Map page together, as a screen of the house showed them on 2026-12-22 with the tides, the wind, the
rain and the towns all ticked: the other layers brought back beside the tides stay so at the next visit, the pills of the towns
wait for the background alone (the rain being played kept the map from ever resting), none goes under the label of a port, the
trails stop once the map is scrolled out of the screen, the legend of the rain has its colours, and a pace said by the integration
is followed. The page is drawn by Node outside a browser, over a fake map whose pixels are degrees."""

from __future__ import annotations

import re
import shutil
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_towns import TOWNS, WEATHER
from .test_card_wind import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

STORE = r"""
  const store = new Map();
  globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
  store.set('vigie-card-map-layers', JSON.stringify({ towns: true, flow: true, wind: false, tide: true, radar: true }));
  const visit = () => { const card = Object.create(VigieCard.prototype); Object.assign(card, { _page: 'map', _config: {}, _render() {} });
    for (const f of ['_flowSync', '_windSync', '_tideSync', '_radarSync', '_mapTowns', '_mapWindLayout', '_mapTownsLayout', '_tideStepBack']) card[f] = () => {}; return card; };
  const drawn = (card) => Object.entries(card._mapLayersDrawn()).filter(([, v]) => v).map(([k]) => k).join();
"""


def test_the_layers_brought_back_beside_the_tides_stay_at_the_next_visit() -> None:
    out = run(STORE + r"""
      const one = visit(), first = drawn(one);           // the tides alone at first, as chosen on 2026-12-22
      one._mapToggle('flow');                            // a touch on the wind, ticked but held back: the layers come back
      const touched = [drawn(one), one._mapOn.flow], next = drawn(visit());
      const two = visit(); two._mapToggle('tide'); const without = drawn(two);
      two._mapToggle('tide'); const again = drawn(two);  // the tides turned off and on: the layers stay
      two._tideOthersChoose(false); const back = drawn(two), after = drawn(visit());
      globalThis.localStorage = { getItem() { throw new Error('no'); }, setItem() { throw new Error('no'); }, removeItem() { throw new Error('no'); } };
      const none = visit(); none._mapOn = { towns: true, flow: true, wind: false, tide: true, radar: false }; const closed = drawn(none); none._tideOthersChoose(true);
      return { first, touched, next, without, again, back, after, closed, visit: drawn(none) };
    """, {})
    assert out["first"] == "tide" and out["touched"] == ["towns,flow,tide,radar", True]
    assert out["next"] == "towns,flow,tide,radar"
    assert out["without"] == "towns,flow,radar" and out["again"] == "towns,flow,tide,radar"
    assert out["back"] == "tide" and out["after"] == "tide"  # held back again, there too
    assert out["closed"] == "tide" and out["visit"] == "towns,flow,tide"  # a browser that keeps nothing: for this visit


def test_the_towns_wait_for_the_background_alone() -> None:
    out = run(r"""
      const loaded = { openmaptiles: false, 'vigie-radar-1': false }; let moving = false, read = 0;
      const card = Object.create(VigieCard.prototype);
      Object.assign(card, { _page: 'map', _placeSource: 'openmaptiles', _mapTowns() { read++; },
        _gl: { isMoving: () => moving, isSourceLoaded: (id) => { if (!(id in loaded)) throw new Error('no source'); return loaded[id]; } } });
      const at = () => { card._townsLoaded(); return read; };
      const waiting = at();
      loaded.openmaptiles = true; const ready = at();   // the radar still loads its tiles
      moving = true; const gesture = at(); moving = false;
      card._page = 'home'; const away = at(); card._page = 'map';
      card._placeSource = undefined; const style = at(); card._placeSource = 'gone'; const gone = at();
      return { waiting, ready, gesture, away, style, gone };
    """, {})
    assert out == {"waiting": 0, "ready": 1, "gesture": 1, "away": 1, "style": 1, "gone": 1}
    card = CARD_FILE.read_text(encoding="utf-8")
    # asked when a tile of the background comes, and at the first frame after a gesture
    assert "map.on('sourcedata', (e) => { if (e?.sourceId && e.sourceId === this._placeSource) this._townsLoaded(); });" in card
    assert re.search(r"map\.on\('moveend', \(\) => \{[^\n]*map\.once\?\.\('render', \(\) => this\._townsLoaded\(\)\); \}\);", card)


FEATURES: list[dict[str, Any]] = [
    {"p": {"class": "city", "name": "Bayonne", "rank": 4}, "lon": -1.47, "lat": 43.52},
    {"p": {"class": "village", "name": "Ciboure", "rank": 12}, "lon": -1.67, "lat": 43.38},
]


def test_no_town_under_the_label_of_a_port() -> None:
    script = TOWNS.replace("  card._mapTowns(); await settle();\n  const first", "  card._portTaken = i.ports;\n  card._mapTowns(); await settle();\n  const first")
    assert script != TOWNS

    def names(ports: list[list[int]]) -> list[str]:
        return re.findall(r'<span class="nm">([^<]+)</span>', run(script, {"features": FEATURES, "weather": WEATHER, "ports": ports})["first"]["html"])

    assert names([]) == ["Bayonne", "Ciboure"]
    assert names([[200, 170, 330, 210]]) == ["Ciboure"]  # a label over Bayonne


def test_the_trails_stop_out_of_the_screen() -> None:
    out = run(r"""
      const ran = [], card = Object.create(VigieCard.prototype);
      const field = { status: 'ok', valid_utc: Math.round(__now / 3600000) * 3600, levels: [] };
      Object.assign(card, { _page: 'map', isConnected: true, _glReady: true, _dark: true, _config: {}, _mapOn: { towns: false, flow: true, wind: false, tide: false, radar: false },
        _gl: { getZoom: () => 6, getBounds: () => ({ getWest: () => -3, getSouth: () => 43, getEast: () => 7, getNorth: () => 50 }) },
        _flowState: { field, status: 'ok', at: __now, asking: new Set(), failed: new Map(), grids: {} },
        _flowDark: true, _flowEngine: { run: (on) => ran.push(on), setGrids() {}, destroy() { ran.push('gone'); }, recolour() {} } });
      card._flowStill = stillOf(card._config);
      card._flowSync(); card._mapAway = true; card._flowSync(); card._mapAway = false; card._flowSync();
      return ran;
    """, {})
    assert out == [True, False, True]


def test_the_legend_of_the_rain_keeps_its_colours() -> None:
    """Its class is also that of a line of the runs of the Mountain page, a grid whose padding left no height to the colours."""
    card = CARD_FILE.read_text(encoding="utf-8")
    rule = re.search(r"\.carte-radar \.rl\{([^}]*)\}", card)
    assert rule is not None
    said = dict(p.split(":", 1) for p in rule[1].split(";") if p)
    assert said["display"] == "flex" and said["align-items"] == "stretch" and said["padding"] == "0" and said["height"] == "8px"


def test_the_towns_left_by_the_pace_are_asked_when_it_says() -> None:
    out = run(r"""
      const timers = []; setTimeout = (fn, ms) => { timers.push({ fn, ms }); return timers.length; }; clearTimeout = () => {};
      const card = Object.create(VigieCard.prototype); let retry = 1, asked = 0;
      Object.assign(card, { _page: 'map', isConnected: true, _gl: {}, _mapOn: { towns: true }, _config: {}, _townMoment: 5, _towns: [{ id: 'a', name: 'A', lat: 47, lon: 7 }], _mapTownsLayout() {}, _render() {},
        _hass: { callWS: async (m) => { asked++; return { towns: m.at.map(([lat, lon]) => ({ lat, lon, weather: null })), retry_s: retry }; } } });
      await card._fetchTowns(); const soon = { asked, ms: timers.map((t) => t.ms) };
      retry = 60; __now += 1020; timers[0].fn(); for (let k = 0; k < 9; k++) await null;
      return { soon, asked, timers: timers.length, next: card._townsNextAt - __now };
    """, {})
    assert out["soon"] == {"asked": 1, "ms": [1020]}
    assert out["asked"] == 2 and out["timers"] == 1 and out["next"] == 60_000  # a longer wait is the card's round's
