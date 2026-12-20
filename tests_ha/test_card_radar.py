"""The rain radar on the card's Map page (vigie-web ``radar.ts``, ``radarLayer.svelte.ts``, ``RadarCard.svelte``; the app's
``MapWeather.kt``): the area of the view, the panel and its legend, the layers of the images, the loop, and the tiles read with
the login of the screen.

The list is what the integration gives of a real answer of ``/v1/radar/france`` (``radar_france_2026-11-28.json``). The page is
drawn by Node outside a browser; MapLibre is a fake that keeps its sources, its layers and their opacity."""

from __future__ import annotations

import re
import shutil

import pytest

from custom_components.vigie.map_radar import radar_list

from .conftest import recorded
from .test_card_map import render
from .test_card_season import text
from .test_card_wind import PARIS, run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

LIST = radar_list(recorded("radar_france_2026-11-28.json"))
TILES = "/api/vigie/e1/radar/france/{epoch}/{z}/{x}/{y}.png"
ANSWER = {"language": "fr", "area": "france", **LIST, "tiles": TILES}
FRAMES = LIST["frames"]
ON = {"towns": False, "flow": False, "wind": False, "radar": True}
SHOWN = {"area": "france", "status": "ok", "index": 7, "playing": False,
         "list": {"frames": FRAMES, "tiles": TILES, "legend": LIST["legend"], "attribution": LIST["attribution"], "bounds": LIST["bounds"], "min": 3, "max": 10}}


def test_the_area_of_the_view() -> None:
    out = run(r"""return [
      radarAreaOf([-3, 43, 7, 50], [2, 46.5], 6),      // France
      radarAreaOf([-12, 35, 30, 60], [9, 47], 4),      // Europe: it overlaps the mainland
      radarAreaOf([53, -22, 58, -19], [55.5, -21], 7), // La Réunion, by the centre of the view
      radarAreaOf([-62, 15, -60, 17], [-61, 16], 8),   // Guadeloupe
      radarAreaOf([164, -23, 168, -20], [166, -21.5], 7),
      radarAreaOf([-40, 30, -30, 40], [-35, 35], 5),   // the Atlantic
      radarAreaOf([-180, -85, 180, 85], [2, 46], 2),   // the world: under the zoom of the tiles
    ];""", {})
    assert out == ["france", "france", "reunion", "antilles", "new-caledonia", None, None]


def test_the_menu_offers_the_radar_off_at_first() -> None:
    page = render(extra={"mapMenu": True})["page"]
    assert re.findall(r'aria-checked="(true|false)" data-layer="([a-z]+)"', page)[-1] == ("false", "radar")
    assert "Pluie au radar" in text(page) and "carte-radar" not in page
    assert "radar" not in re.findall(r'data-layer="([a-z]+)"', render(extra={"mapMenu": True, "radarOff": True})["page"])


def test_the_panel_of_the_radar() -> None:
    page = render(point=PARIS, extra={"mapLayers": ON, "radar": SHOWN})["page"]
    panel = page.split('<div class="carte-radar"')[1].split('<div class="carte-legend"')[0]
    words = text('<div' + panel)
    # The time of the image shown (16:50 UTC, the clock of the place), the button, the legend's four values, the note.
    assert words.startswith("Radar de pluie · 17 h 50 Lecture 0,1 1 8 64 mm/h Mesuré par radar, pas une prévision.")
    assert 'type="range" min="0" max="7" step="1" value="7" data-radar-frame' in panel and 'aria-pressed="false"' in panel
    cells = re.findall(r'<i style="background:(rgba\([^)]+\))"></i>', panel)
    assert len(cells) == 9 and cells[0] == "rgba(166,206,227,0.67)" and cells[-1] == "rgba(88,28,135,1)"
    assert 'aria-label="Intensité de la pluie en millimètres par heure : ≥ 0,1, ≥ 0,5, ≥ 1,' in panel
    playing = render(point=PARIS, extra={"mapLayers": ON, "radar": {**SHOWN, "playing": True, "index": 2}})["page"]
    assert "Radar de pluie · 17 h 25 Pause" in text(playing) and 'aria-pressed="true"' in playing
    english = text(render(point=PARIS, lang="en", extra={"mapLayers": ON, "radar": SHOWN})["page"])
    assert "Rain radar · 17:50 Play 0.1 1 8 64 mm/h Measured by radar, not a forecast." in english
    said = {state: text(render(extra={"mapLayers": ON, "radar": {"area": "france", "status": state}})["page"]) for state in ("idle", "failed", "off")}
    assert "Chargement du radar de pluie…" in said["idle"] and "Le radar de pluie n’a pas pu être chargé." in said["failed"]
    assert "Le radar de pluie n’est pas disponible pour le moment." in said["off"]
    assert "Chargement du radar de pluie…" in text(render(extra={"mapLayers": ON})["page"])  # nothing asked yet
    none = text(render(extra={"mapLayers": ON, "radar": {"area": None, "status": "idle"}})["page"])
    assert "Pas de radar sur cette zone : France, Antilles, La Réunion et Nouvelle-Calédonie seulement." in none
    assert "carte-radar" not in render(extra={"mapLayers": ON, "radar": SHOWN, "radarOff": True})["page"]


LOOP = r"""
  // A fake of MapLibre: its layers in order, its sources, the opacity of each radar layer.
  const layers = [{ id: 'background', type: 'background' }, { id: 'water', type: 'fill' }, { id: 'place-label', type: 'symbol' }, { id: 'pins', type: 'symbol' }];
  const sources = new Map(), opacity = new Map();
  let zoom = 6, centre = [2, 46.5], bounds = [-3, 43, 7, 50];
  const map = { getZoom: () => zoom, getCenter: () => ({ lng: centre[0], lat: centre[1] }),
    getBounds: () => ({ getWest: () => bounds[0], getSouth: () => bounds[1], getEast: () => bounds[2], getNorth: () => bounds[3] }),
    getStyle: () => ({ layers }), getLayer: (id) => layers.find((l) => l.id === id), getSource: (id) => sources.get(id),
    addSource: (id, s) => { sources.set(id, s); }, removeSource: (id) => { sources.delete(id); },
    addLayer: (l, before) => { layers.splice(before ? layers.findIndex((x) => x.id === before) : layers.length, 0, { id: l.id, type: l.type, fade: l.paint['raster-fade-duration'] }); opacity.set(l.id, l.paint['raster-opacity']); },
    removeLayer: (id) => { layers.splice(layers.findIndex((l) => l.id === id), 1); opacity.delete(id); },
    setPaintProperty: (id, key, v) => { if (key === 'raster-opacity') opacity.set(id, v); },
    isSourceLoaded: () => true };  // every image has its tiles here: the wait for them is `test_each_image_waits_for_its_tiles`
  const realTimeout = setTimeout, timers = [];
  setTimeout = (fn, ms) => { timers.push({ fn, ms }); return timers.length; };
  clearTimeout = () => {};
  const settle = async () => { for (let k = 0; k < 6; k++) await new Promise((r) => realTimeout(r, 0)); };
  const asked = [];
  const card = Object.create(VigieCard.prototype);
  Object.assign(card, { _gl: map, _glReady: true, _page: 'map', isConnected: true, _mapOn: { towns: false, flow: false, wind: false, radar: true },
    _config: { type: 'custom:vigie-card', entry_id: 'e1' }, _render() {},
    _hass: { callWS: async (m) => { asked.push([m.type, m.area, m.entry_id]); return m.area === 'france' ? i.answer : { status: 'unavailable', frames: [] }; } } });
  const radar = () => layers.filter((l) => l.id.startsWith('vigie-radar-'));
  const look = () => ({ layers: radar().map((l) => [Number(l.id.slice(12)), opacity.get(l.id)]), index: card._radarState?.index, playing: !!card._radarState?.playing });
  const step = () => { const t = timers[timers.length - 1]; t.fn(); return t.ms; };
  card._radarSync(); await settle();
  const first = { asked: [...asked], ...look(), order: layers.map((l) => l.id), source: sources.get(radar()[0].id), fade: radar()[0].fade };
  card._radarPlay(true);
  const played = { ...look(), wait: timers[timers.length - 1].ms };
  const waits = [];
  for (let k = 0; k < 8; k++) waits.push(step());
  const looped = look();
  document.hidden = true; card._radarSync(); const hidden = look(); document.hidden = false;
  card._radarPlay(true); card._page = 'home'; card._radarSync(); const otherPage = look(); card._page = 'map';
  card._radarChoose(3); const chosen = look();
  __now += 4 * 60 * 1000; card._radarSync(); await settle(); const four = asked.length;
  __now += 2 * 60 * 1000; card._radarSync(); await settle(); const six = asked.length;
  bounds = [-40, 30, -30, 40]; centre = [-35, 35]; card._radarSync(); await settle(); const sea = { ...look(), area: card._radarState.area, asked: asked.length };
  bounds = [53, -22, 58, -19]; centre = [55.5, -21]; card._radarSync(); await settle(); const reunion = { area: card._radarState.area, status: card._radarState.status, last: asked[asked.length - 1] };
  card._mapOn.radar = false; card._radarSync(); const off = { ...look(), state: card._radarState };
  return { first, played, waits, looped, hidden, otherPage, chosen, four, six, sea, reunion, off };
"""


def test_the_images_are_drawn_and_played_while_the_page_is_seen() -> None:
    out = run(LOOP, {"answer": ANSWER})
    first = out["first"]
    assert first["asked"] == [["vigie/card/radar", "france", "e1"]]
    # The newest image alone at first, at the opacity of the website, under the first name of the background.
    assert first["layers"] == [[FRAMES[-1], 0.85]] and first["index"] == 7
    assert first["order"] == ["background", "water", f"vigie-radar-{FRAMES[-1]}", "place-label", "pins"]
    assert first["source"]["tiles"] == [f"vigie-ha:///api/vigie/e1/radar/france/{FRAMES[-1]}/{{z}}/{{x}}/{{y}}.png"]
    assert first["source"]["tileSize"] == 256 and (first["source"]["minzoom"], first["source"]["maxzoom"]) == (3, 10) and first["fade"] == 0
    # Played: from the oldest, every image drawn (only the one shown seen), 600 ms each and 1.5 s on the newest, in a loop.
    played = out["played"]
    assert played["index"] == 0 and played["playing"] and played["wait"] == 600
    assert sorted(played["layers"]) == [[e, 0.85 if k == 0 else 0] for k, e in enumerate(FRAMES)]
    assert out["waits"] == [600] * 7 + [1500] and out["looped"]["index"] == 0
    assert out["hidden"]["playing"] is False and out["otherPage"]["playing"] is False  # a hidden tab, another page: it stops
    assert out["chosen"]["index"] == 3 and out["chosen"]["playing"] is False
    assert [o for _, o in out["chosen"]["layers"]].count(0.85) == 1
    assert out["four"] == 1 and out["six"] == 2  # the list asked again after 5 minutes
    assert out["sea"]["area"] is None and out["sea"]["layers"] == [] and out["sea"]["asked"] == 2  # no radar over the Atlantic
    assert out["reunion"] == {"area": "reunion", "status": "failed", "last": ["vigie/card/radar", "reunion", "e1"]}
    assert out["off"]["layers"] == [] and out["off"]["state"] is None


def test_a_tile_is_read_with_the_login_of_the_screen() -> None:
    out = run(r"""
      const asked = [];
      radarHass = { fetchWithAuth: async (path, init) => { asked.push([path, !!init.signal]); return { ok: path.endsWith('/21.png'), status: path.endsWith('/21.png') ? 200 : 503, arrayBuffer: async () => new ArrayBuffer(5) }; } };
      const got = await radarTileFetch({ url: 'vigie-ha:///api/vigie/e1/radar/france/1795884600/6/31/21.png' }, { signal: {} });
      let failed = null;
      try { await radarTileFetch({ url: 'vigie-ha:///api/vigie/e1/radar/france/1795884600/6/31/22.png' }, { signal: {} }); } catch (err) { failed = err.message; }
      return { asked, bytes: got.data.byteLength, failed };
    """, {})
    assert out["asked"] == [["/api/vigie/e1/radar/france/1795884600/6/31/21.png", True], ["/api/vigie/e1/radar/france/1795884600/6/31/22.png", True]]
    assert out["bytes"] == 5 and out["failed"] == "Vigie card radar: HTTP 503"


WAIT = r"""
  // A fake of MapLibre whose sources have their tiles when the test says so, which gives its events to the card's listeners
  // (`_radarListen`), and draws a frame when told.
  const layers = [{ id: 'place-label', type: 'symbol' }], sources = new Map(), ready = new Set(), frames = [], on = {};
  const map = { getZoom: () => 6, getCenter: () => ({ lng: 2, lat: 46.5 }),
    getBounds: () => ({ getWest: () => -3, getSouth: () => 43, getEast: () => 7, getNorth: () => 50 }),
    getStyle: () => ({ layers }), getLayer: (id) => layers.find((l) => l.id === id), getSource: (id) => sources.get(id),
    addSource: (id, s) => { sources.set(id, s); }, removeSource: (id) => { sources.delete(id); },
    addLayer: (l) => { layers.push({ id: l.id, type: l.type }); }, removeLayer: (id) => { layers.splice(layers.findIndex((l) => l.id === id), 1); },
    setPaintProperty: () => {}, isSourceLoaded: (id) => ready.has(id),
    on: (name, fn) => { (on[name] ||= []).push(fn); }, once: (name, fn) => { if (name === 'render') frames.push(fn); } };
  const emit = (name, e) => (on[name] || []).forEach((fn) => fn(e));
  const realTimeout = setTimeout, timers = [];
  setTimeout = (fn, ms) => { const t = { fn, ms, live: true }; timers.push(t); return t; };
  clearTimeout = (t) => { if (t) t.live = false; };
  const settle = async () => { for (let k = 0; k < 6; k++) await new Promise((r) => realTimeout(r, 0)); };
  const live = () => timers.filter((t) => t.live).map((t) => t.ms);
  const fire = (ms) => { const t = timers.find((x) => x.live && x.ms === ms); if (t) { t.live = false; t.fn(); } return !!t; };
  let answer = i.answer;
  const card = Object.create(VigieCard.prototype);
  Object.assign(card, { _gl: map, _glReady: true, _page: 'map', isConnected: true, _mapOn: { towns: false, flow: false, wind: false, radar: true },
    _config: { type: 'custom:vigie-card', entry_id: 'e1' }, _render() {}, _hass: { callWS: async () => answer } });
  card._radarListen?.(map);
  const id = (e) => 'vigie-radar-' + e, F = i.answer.frames;
  const tiles = (k) => { ready.add(id(F[k])); emit('sourcedata', { sourceId: id(F[k]), sourceDataType: 'content' }); };
  const at = () => card._radarState.index;
  card._radarSync(); await settle();
  tiles(7);
  card._radarPlay(true);
  const start = { index: at(), playing: card._radarState.playing, waits: live() };
  tiles(0); const first = { index: at(), waits: live() };
  fire(600); const early = at();
  tiles(1); const second = at();
  fire(600); fire(1800); const given = at();
  // The end of a move: the source of image 3 says it is loaded, with the tiles of the view left, until MapLibre draws a frame.
  emit('moveend'); ready.add(id(F[3])); fire(600); const moved = at();
  frames.splice(0).forEach((f) => f()); const drawn = at();
  // Another move, and the last tile of image 4 refused: no frame, no event; the guard goes on.
  ready.add(id(F[4])); emit('moveend'); fire(600); const refused = at(); fire(1800); const after = at();
  frames.length = 0; emit('idle');
  tiles(5); fire(600); tiles(6); fire(600);
  const loaded = { index: at(), waits: live() };
  fire(600); const last = { index: at(), waits: live() };
  // A new list while the newest waits: the oldest gone (its source with it), a newer one listed, still without tiles.
  answer = { ...i.answer, frames: [...F.slice(1), F[7] + 300] }; card._radarState.at = 0; card._fetchRadar('france'); await settle();
  const renewed = [at(), card._radarState.playing, sources.has(id(F[0]))];
  fire(1500); renewed.push(at()); fire(1800); renewed.push(at());
  card._radarPlay(false); tiles(1);
  const stopped = { index: at(), playing: card._radarState.playing, waits: live() };
  emit('moveend'); card._mapDrop(); const dropped = card._radarMoved;
  return { start, first, early, second, given, moved, drawn, refused, after, loaded, last, renewed, stopped, dropped };
"""


def test_each_image_waits_for_its_tiles() -> None:
    out = run(WAIT, {"answer": ANSWER})
    # Play on the newest image: it stays shown while the oldest has no tiles (every image is asked now), at most 1.8 s.
    assert out["start"] == {"index": 7, "playing": True, "waits": [1800]}
    assert out["first"] == {"index": 0, "waits": [1800, 600]}
    # A step waits past its 600 ms for the tiles of the next image (told by MapLibre's 'sourcedata'), and goes on without
    # them after 1.8 s.
    assert (out["early"], out["second"], out["given"]) == (0, 1, 2)
    # After a move, a source is believed loaded only once MapLibre has drawn the frame that asks for the tiles of the new view;
    # a tile refused then (no frame, no event) does not stop the loop.
    assert (out["moved"], out["drawn"]) == (2, 3) and (out["refused"], out["after"]) == (3, 4)
    # An image whose tiles are in is shown after its time alone (the newest 1.5 s); its guard goes with the wait.
    assert out["loaded"] == {"index": 6, "waits": [1800, 600]} and out["last"] == {"index": 7, "waits": [1800, 1500]}
    # A new list during a wait: the image shown keeps its place in it (6), and the loop goes on to the newer image, here
    # after the guard since it has no tiles.
    assert out["renewed"] == [6, True, False, 6, 7]
    assert out["stopped"] == {"index": 7, "playing": False, "waits": []}
    assert out["dropped"] is False  # a map given back leaves no move pending for the next one
