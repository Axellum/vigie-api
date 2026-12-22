"""What the card and its editor do with the lists kept for the entry (the places, the beaches, the stations of the Mountain page)
when a write or a read of them fails, when the integration is older than the command, and when a place is kept twice.

The card runs in Node outside a browser: the forms of the editor are plain objects, so what is checked is what they are given and
what Home Assistant is asked, not how they look."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import POINT, recorded
from .test_card_saved_places import HARNESS
from .test_card_towns import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

CHAMONIX = {"name": "Chamonix", "latitude": 45.92, "longitude": 6.87, "base_m": 1350, "top_m": 2400}
CAUTERETS = {"name": "Cauterets", "latitude": 42.889, "longitude": -0.114}
FISHING = {"id": "a1b2c3", "name": "Coin de pêche", "lat": 43.527, "lon": -1.523, "icon": "fish"}

# A card that is on the screen but draws nothing, and Home Assistant's connection: `answers` says what each command does (a list
# sent to the subscription, or `{ code }` to refuse it), read at each call; `asked` keeps what was asked.
CARD = r"""
const later = setTimeout;
globalThis.setTimeout = (f, ms) => { const timer = later(f, ms); if (ms > 5000) timer.unref(); return timer; }; // the card's own retries do not hold Node
globalThis.clearInterval = () => {};
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const asked = [], once = [], ended = [], ready = new Set(), follow = {}, answers = i.answers || {};
const reply = (msg) => { const a = answers[msg.type]; if (a && a.code) throw { code: a.code }; return a; };
const hass = {
  language: 'fr', locale: { language: 'fr' }, states: {}, config: { latitude: 45, longitude: 5 },
  connection: {
    subscribeMessage: async (cb, msg, options) => { asked.push(msg); once.push(options?.resubscribe === false); const a = reply(msg); follow[msg.type] = cb; cb(a || {}); return () => { ended.push(msg.type); }; },
    addEventListener: (name, f) => ready.add(f), removeEventListener: (name, f) => ready.delete(f),
  },
  callWS: async (msg) => { asked.push(msg); return reply(msg) ?? (msg.type === 'vigie/card/spots' ? [] : { spots: null, towns: [] }); },
};
const count = (type) => asked.filter((m) => m.type === type).length;
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const newCard = (config = {}) => {
  const card = new VigieCard();
  Object.defineProperty(card, 'isConnected', { value: true });
  card._render = () => {}; card._renderSoon = () => {}; card._mapMineLayout = () => {};
  card.setConfig(config); card.hass = hass;
  return card;
};
"""

# The editor over a shadow root of plain objects: each `innerHTML` written makes its elements anew, `ha-form` is an object that
# keeps what it is given.
EDITOR = CARD + r"""
class El {
  constructor(tag = '') { this.tag = tag; this.on = {}; this.kids = []; this.found = {}; this.html = ''; this.textContent = ''; this.dataset = {}; }
  set innerHTML(v) { this.html = v; this.found = {}; this.kids = []; } get innerHTML() { return this.html; }
  addEventListener(name, f) { this.on[name] = f; }
  querySelector(s) { return (this.found[s] ??= new El(s)); }
  querySelectorAll() { return []; }
  getElementById(id) { return this.querySelector(`#${id}`); }
  append(...k) { this.kids.push(...k); } appendChild(k) { this.kids.push(k); return k; }
}
globalThis.document = { createElement: (tag) => new El(tag) };
globalThis.CustomEvent = class { constructor(type, init) { this.type = type; this.detail = init.detail; } };
const saved = [];
const editorOf = async (config) => {
  const e = new VigieCardEditor();
  e.attachShadow = () => { e.shadowRoot = new El(); return e.shadowRoot; };
  e.dispatchEvent = (ev) => { saved.push(ev.detail.config); e.setConfig(ev.detail.config); };
  e._lang = i.lang || 'fr'; e._hass = hass; e._formReady = true; e._entries = [];
  e.setConfig(config);
  await e._loadSpots(); e._render();
  return e;
};
const stationsBox = (e) => e.shadowRoot.getElementById('stations');
const names = (e) => (e._stationForms || []).map((f) => f.data.name);
const type = (e, k, value) => e._stationForms[k].on['value-changed']({ detail: { value: { ...e._stationForms[k].data, ...value } } });
const pause = () => new Promise((resolve) => setTimeout(resolve, STATIONS_WRITE_MS + 60));
"""


# ------------------------------------------------------------------------------------------------------- the places kept
SUBSCRIBE = "vigie/card/saved_places/subscribe"


def test_the_places_are_asked_again_after_a_failure_that_is_not_an_older_integration() -> None:
    got = run(CARD + r"""
const card = newCard(); await tick();
const first = [count(i.type), !!card._savedReady, !!card._savedOff];
answers[i.type] = { places: i.places };
await card._fetch(); await tick(); // the card's own read, every 5 minutes
await card._fetch(); await tick(); // followed: not asked twice
return { first, then: [count(i.type), card._savedReady, card._saved.map((p) => p.name)] };
""", {"type": SUBSCRIBE, "answers": {SUBSCRIBE: {"code": "not_found"}}, "places": [FISHING]})  # fmt: skip
    assert got["first"] == [1, False, False]
    assert got["then"] == [2, True, ["Coin de pêche"]]


def test_an_integration_without_the_places_is_asked_once() -> None:
    got = run(CARD + "const card = newCard(); await tick(); await card._fetch(); await tick(); return [count(i.type), card._savedOff];",
              {"type": SUBSCRIBE, "answers": {SUBSCRIBE: {"code": "unknown_command"}}})  # fmt: skip
    assert got == [1, True]


KEEP = CARD + r"""
const card = newCard(); await tick();
card._mapSelect('point', 'p', { point: i.point });
card._nameStart(i.point);
const started = { naming: card._naming ? card._naming.lat : null, sel: [card._mapSel.kind, card._mapSel.id] };
card._naming = { id: null, name: 'Digue', icon: 'pin', lat: i.point.lat, lon: i.point.lon };
await card._nameKeep();
const set = asked.filter((m) => m.type === 'vigie/card/saved_places/set').pop();
return { started, written: set ? set.places.map((p) => p.name) : null, sel: [card._mapSel.kind, card._mapSel.id], naming: card._naming };
"""


def test_a_point_on_a_place_kept_already_selects_it_instead_of_keeping_it_twice() -> None:
    answers = {SUBSCRIBE: {"places": [{**FISHING, "id": "far", "lat": 43.529}, FISHING]}}
    # Some 80 m from the fishing spot: that place, by the button and by the form.
    got = run(KEEP, {"answers": answers, "point": {"lat": 43.527, "lon": -1.522}})
    assert got["started"] == {"naming": None, "sel": ["mine", FISHING["id"]]}
    assert got["written"] is None and got["sel"] == ["mine", FISHING["id"]] and got["naming"] is None


def test_a_point_further_than_a_hundred_metres_is_a_place_of_its_own() -> None:
    # 111 m away; and the list that already holds two places at one spot is written as it is.
    twin = {**FISHING, "id": "twin", "name": "Jumeau"}
    got = run(KEEP, {"answers": {SUBSCRIBE: {"places": [FISHING, twin]}}, "point": {"lat": 43.528, "lon": -1.523}})
    assert got["started"]["naming"] == 43.528
    assert got["written"] == ["Coin de pêche", "Jumeau", "Digue"]


# ------------------------------------------------------------------------------------------- the beaches in the editor
@pytest.mark.parametrize(("lang", "words"), [("fr", "n’a pas gardé ce changement"), ("en", "did not keep this change")])
def test_a_beach_that_could_not_be_kept_is_said_over_the_beaches(lang: str, words: str) -> None:
    got = run(EDITOR + r"""
const e = await editorOf({ type: 'x', beaches: ['a'] });
const before = e._form.error ?? null;
e._form.on['value-changed']({ detail: { value: { ...e._form.data, beaches: ['a', 'b'] } } });
await tick(); await tick();
const failed = { error: e._form.error, shown: e._form.data.beaches, config: saved.at(-1).beaches };
answers[i.set] = { spots: ['a', 'b'] };
e._form.on['value-changed']({ detail: { value: { ...e._form.data, beaches: ['a', 'b'] } } });
await tick(); await tick();
return { before, failed, after: { error: e._form.error ?? null, shown: e._form.data.beaches, config: saved.at(-1).beaches ?? null } };
""", {"lang": lang, "set": "vigie/card/favorites/set", "answers": {"vigie/card/favorites/set": {"code": "not_found"}}})  # fmt: skip
    assert got["before"] is None
    # The list of before is back, in the form and in the configuration (the entry has none of its own yet).
    assert words in got["failed"]["error"]["beaches"] and got["failed"]["shown"] == ["a"] and got["failed"]["config"] == ["a"]
    assert got["after"] == {"error": None, "shown": ["a", "b"], "config": None}


# ------------------------------------------------------------------------------------------ the stations of the entry
FOLLOW = "vigie/card/stations/subscribe"


def test_the_card_shows_the_stations_of_the_entry_and_its_own_until_some_are_written() -> None:
    got = run(CARD + r"""
const card = newCard({ stations: i.own }); await tick();
const shown = () => stationsOf(card._config).map((s) => s.name), out = { own: shown() };
follow[i.type]({ stations: [i.other, i.own[0]] }); out.shared = shown(); out.station = card._station;
follow[i.type]({ stations: [] }); out.none = shown();
return out;
""", {"type": FOLLOW, "answers": {FOLLOW: {"stations": None}}, "own": [CHAMONIX], "other": CAUTERETS})  # fmt: skip
    assert got["own"] == ["Chamonix"]
    assert got["shared"] == ["Cauterets", "Chamonix"] and got["station"] == 1  # the station shown stays shown
    assert got["none"] == []


def test_the_stations_are_asked_again_after_a_failure_and_once_of_an_older_integration() -> None:
    script = CARD + r"""
const card = newCard({ stations: i.own }); await tick();
await card._fetch(); await tick();
return [count(i.type), stationsOf(card._config).map((s) => s.name)];
"""
    data = {"type": FOLLOW, "own": [CHAMONIX]}
    assert run(script, {**data, "answers": {FOLLOW: {"code": "not_found"}}}) == [2, ["Chamonix"]]
    assert run(script, {**data, "answers": {FOLLOW: {"code": "unknown_command"}}}) == [1, ["Chamonix"]]


def test_a_card_that_opens_on_the_mountain_page_waits_for_the_stations_of_the_entry(tmp_path: Path) -> None:
    answer = {
        "entry_id": "e1", "title": "Vigie Biarritz", "language": "fr", "read_utc": 1795350600, "point": recorded(POINT), "tides": None,
        "normals": None, "station_wind": None, "warnings": None, "earthquakes": None, "spot": None, "activities": None,
    }  # fmt: skip
    (tmp_path / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
    (tmp_path / "saved.json").write_text(json.dumps([CHAMONIX]), encoding="utf-8")
    # The browser of `test_card_saved_places.py`, the pages really drawn: the stations come after the first drawing.
    harness = HARNESS.split("const asked = []")[0] + r"""
let follow = null;
const opened = async (stations) => {
  const card = new Card();
  card.setConfig({ spot: 'none', start_page: 'mountain' });
  card.hass = {
    language: 'fr', locale: { language: 'fr' }, themes: { darkMode: true }, states: {},
    connection: { subscribeMessage: async (cb, msg) => { if (msg.type === 'vigie/card/stations/subscribe') follow = cb; return () => {}; } },
    callWS: async (msg) => (msg.type === 'vigie/card/data' ? answer : { risks: null, water: null }),
  };
  await tick(); await tick();
  const before = card._page;
  follow({ stations }); await tick();
  return [before, card._page, card._visible.includes('mountain')];
};
console.log(JSON.stringify([await opened(SAVED), await opened(null)]));
process.exit(0);
"""
    (tmp_path / "harness.mjs").write_text(harness, encoding="utf-8")
    done = subprocess.run(["node", str(tmp_path / "harness.mjs"), str(CARD_FILE), str(tmp_path / "answer.json"), str(tmp_path / "saved.json")],
                          capture_output=True, text=True, encoding="utf-8", check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == [["home", "mountain", True], ["home", "home", False]]


SET = "vigie/card/stations/set"


def test_the_first_change_in_the_editor_writes_the_list_of_the_entry_and_leaves_the_configuration() -> None:
    got = run(EDITOR + r"""
const e = await editorOf({ type: 'x', entry_id: 'e1', stations: [i.own] });
const out = { shown: names(e), help: stationsBox(e).innerHTML };
type(e, 0, { name: 'Chamonix-M' }); type(e, 0, { name: 'Chamonix-Mont-Blanc' });
out.waiting = [count(i.set), names(e), saved.length];
await pause();
out.written = asked.filter((m) => m.type === i.set); out.config = e._config; out.after = names(e);
stationsBox(e).querySelector('#st-add').on.click();
e.disconnectedCallback(); await tick(); // the editor closed at once: written all the same
out.added = asked.filter((m) => m.type === i.set).pop().stations.length;
return out;
""", {"set": SET, "answers": {FOLLOW: {"stations": None}, SET: {"stations": []}}, "own": CHAMONIX})  # fmt: skip
    assert got["shown"] == ["Chamonix"] and "sur tous les écrans de ce lieu" in got["help"]
    assert got["waiting"] == [0, ["Chamonix-Mont-Blanc"], 0]  # the typing goes on: nothing written yet
    assert got["written"] == [{"type": SET, "entry_id": "e1", "stations": [{**CHAMONIX, "name": "Chamonix-Mont-Blanc", "ski_area": None}]}]
    assert got["config"] == {"type": "x", "entry_id": "e1", "stations": [CHAMONIX]} and got["after"] == ["Chamonix-Mont-Blanc"]
    assert got["added"] == 2


def test_the_editor_shows_the_list_of_the_entry_rather_than_the_configuration() -> None:
    got = run(EDITOR + "const e = await editorOf({ type: 'x', stations: [i.own] }); return names(e);",
              {"answers": {FOLLOW: {"stations": [CAUTERETS]}}, "own": CHAMONIX})  # fmt: skip
    assert got == ["Cauterets"]


def test_a_change_of_the_stations_that_is_not_kept_is_said_and_the_configuration_stays() -> None:
    got = run(EDITOR + r"""
const e = await editorOf({ type: 'x', stations: [i.own] });
type(e, 0, { name: 'Autre' }); await pause();
return { error: stationsBox(e).querySelector('#st-error').textContent, shown: names(e), config: e._config.stations, saved: saved.length };
""", {"answers": {FOLLOW: {"stations": None}, SET: {"code": "timeout"}}, "own": CHAMONIX})  # fmt: skip
    assert "n’a pas gardé ce changement" in got["error"] and got["shown"] == ["Chamonix"]
    assert got["config"] == [CHAMONIX] and got["saved"] == 0


def test_an_older_integration_leaves_the_stations_in_the_configuration() -> None:
    got = run(EDITOR + r"""
const e = await editorOf({ type: 'x', stations: [i.own] });
const help = stationsBox(e).innerHTML;
type(e, 0, { name: 'Autre' }); await pause();
return { help, written: count(i.set), config: saved.at(-1).stations };
""", {"set": SET, "answers": {FOLLOW: {"code": "unknown_command"}}, "own": CHAMONIX})  # fmt: skip
    assert "sur tous les écrans" not in got["help"] and got["written"] == 0
    assert got["config"] == [{**CHAMONIX, "name": "Autre"}]


def test_stations_that_could_not_be_read_are_not_offered_to_change() -> None:
    got = run(EDITOR + r"""
const e = await editorOf({ type: 'x', stations: [i.own] });
const out = { html: stationsBox(e).innerHTML, forms: names(e) };
answers[i.follow] = { stations: [i.other] };
stationsBox(e).querySelector('#st-retry').on.click(); await tick(); await tick();
return { ...out, after: names(e) };
""", {"follow": FOLLOW, "answers": {FOLLOW: {"code": "not_found"}}, "own": CHAMONIX, "other": CAUTERETS})  # fmt: skip
    assert "pas pu être lues" in got["html"] and got["forms"] == [] and got["after"] == ["Cauterets"]


def test_another_entry_chosen_shows_its_own_stations_and_writes_what_waited_for_the_first() -> None:
    got = run(EDITOR + r"""
hass.connection.subscribeMessage = async (cb, msg) => { cb({ entry_id: msg.entry_id, stations: msg.entry_id === 'e2' ? [i.other] : [i.own] }); return () => {}; };
const e = await editorOf({ type: 'x', entry_id: 'e1' });
type(e, 0, { name: 'Autre' });
e._changed({ ...e._config, entry_id: 'e2' });
const meanwhile = names(e);
await pause();
return { meanwhile, shown: names(e), written: asked.filter((m) => m.type === i.set).map((m) => [m.entry_id, m.stations[0].name]) };
""", {"set": SET, "own": CHAMONIX, "other": CAUTERETS})  # fmt: skip
    assert got == {"meanwhile": [], "shown": ["Cauterets"], "written": [["e1", "Autre"]]}


# A store like the integration's: a list for each entry, the first entry loaded when none is asked for, every follower told.
STORE = EDITOR + r"""
const store = i.store || {}, loaded = i.loaded || ['e1'], followers = new Set(), sets = [];
const at = (m) => m.entry_id || loaded[0];
hass.connection.subscribeMessage = async (cb, m) => {
  const f = { entry: at(m), cb }; followers.add(f); cb({ entry_id: f.entry, stations: store[f.entry] ?? null });
  return () => followers.delete(f);
};
hass.callWS = async (m) => {
  if (m.type !== i.set) return m.type === 'vigie/card/spots' ? [] : { spots: null };
  if (i.fail) throw { code: 'timeout' };
  store[at(m)] = m.stations; sets.push(at(m));
  for (const f of followers) if (f.entry === at(m)) f.cb({ entry_id: f.entry, stations: m.stations });
  return { entry_id: at(m), stations: m.stations };
};
const kept = (entry) => (store[entry] || []).map((s) => s.name);
"""


def test_the_stations_of_a_second_card_stay_in_its_configuration() -> None:
    got = run(STORE + r"""
const e = await editorOf({ type: 'x', entry_id: 'e1', stations: [i.other] });
type(e, 0, { name: 'Chamonix 2' }); await pause();
return { kept: kept('e1'), config: e._config.stations, given: saved.length };
""", {"set": SET, "store": {"e1": [CHAMONIX]}, "other": CAUTERETS})  # fmt: skip
    assert got == {"kept": ["Chamonix 2"], "config": [CAUTERETS], "given": 0}


def test_two_editors_left_open_do_not_erase_each_other_s_stations() -> None:
    got = run(STORE + r"""
const a = await editorOf({ type: 'x' }), b = await editorOf({ type: 'x' });
b._editStations([...b._stationList(), i.other]); await pause();
const seen = names(a);
type(a, 0, { name: 'Chamonix ' }); await pause(); // the space being typed is not taken away when the list comes back
const typed = names(a);
a.disconnectedCallback(); b.disconnectedCallback();
return { seen, typed, kept: kept('e1'), followers: followers.size };
""", {"set": SET, "store": {"e1": [CHAMONIX]}, "other": CAUTERETS})  # fmt: skip
    assert got == {"seen": ["Chamonix", "Cauterets"], "typed": ["Chamonix ", "Cauterets"], "kept": ["Chamonix", "Cauterets"], "followers": 0}


def test_an_editor_without_an_entry_writes_to_the_one_it_read() -> None:
    got = run(STORE + r"""
const e = await editorOf({ type: 'x' });
loaded.unshift('e1'); // the first entry finishes loading after the read
type(e, 0, { name: 'Autre' }); await pause();
return { sets, e1: kept('e1'), e2: kept('e2') };
""", {"set": SET, "loaded": ["e2"], "store": {"e1": [CHAMONIX], "e2": [CAUTERETS]}})  # fmt: skip
    assert got == {"sets": ["e2"], "e1": ["Chamonix"], "e2": ["Autre"]}


def test_an_editor_closed_on_a_write_refused_leaves_the_stations_of_the_configuration() -> None:
    got = run(STORE + r"""
const e = await editorOf({ type: 'x', stations: [i.own] });
type(e, 0, { name: 'Autre' }); e.disconnectedCallback(); await pause();
return [e._config.stations, saved.length];
""", {"set": SET, "fail": True, "own": CHAMONIX})  # fmt: skip
    assert got == [[CHAMONIX], 0]


BEACHES = "vigie/card/favorites/subscribe"
LISTS = {BEACHES: {"entry_id": "e2", "spots": ["a"]}, SUBSCRIBE: {"entry_id": "e2", "places": [FISHING]}, FOLLOW: {"entry_id": "e2", "stations": [CHAMONIX]}}


def test_a_card_without_an_entry_writes_to_the_one_it_follows() -> None:
    got = run(CARD + r"""
const card = newCard(); await tick();
await card._keep('b'); await card._mineRemove(card._saved[0].id);
return asked.filter((m) => m.type.endsWith('/set')).map((m) => [m.type, m.entry_id]);
""", {"answers": LISTS})  # fmt: skip
    assert got == [["vigie/card/favorites/set", "e2"], ["vigie/card/saved_places/set", "e2"]]


def test_the_three_lists_are_followed_again_when_the_connection_comes_back() -> None:
    got = run(CARD + r"""
const lists = Object.keys(answers), counts = () => lists.map(count);
const shown = (c) => [keptOf(c._config), c._saved.map((p) => p.name), stationsOf(c._config).map((s) => s.name)];
const card = newCard(); await tick();
const out = { first: counts(), once: once.every(Boolean), listeners: ready.size };
// Home Assistant starts again: its commands are not there yet, and what is on the screen stays.
hass.config.state = 'STARTING';
const good = { ...answers };
for (const k of lists) answers[k] = { code: 'unknown_command' };
for (const f of [...ready]) f(); await tick();
out.starting = { asked: counts(), shown: shown(card), off: !!(card._keptOff || card._savedOff || card._stationsOff), again: card._followWait };
Object.assign(answers, good); hass.config.state = 'RUNNING';
card._followAll(); await tick();
out.back = { asked: counts(), ready: [card._keptReady, card._savedReady, card._stationsReady] };
out.ended = [...ended]; // those of the lost connection are not ended: their numbers may be others' by now
card.disconnectedCallback();
out.gone = { listeners: ready.size, ended: ended.length };
return out;
""", {"answers": LISTS})  # fmt: skip
    assert got["first"] == [1, 1, 1] and got["once"] is True and got["listeners"] == 1
    assert got["starting"] == {"asked": [2, 2, 2], "shown": [["a"], ["Coin de pêche"], ["Chamonix"]], "off": False, "again": got["starting"]["again"]}
    assert got["starting"]["again"] >= 15_000
    assert got["back"] == {"asked": [3, 3, 3], "ready": [True, True, True]}
    assert got["ended"] == [] and got["gone"] == {"listeners": 0, "ended": 3}


def test_the_words_of_the_editor_are_in_both_languages() -> None:
    source = CARD_FILE.read_text(encoding="utf-8")
    for key in ("stations_kept_help", "kept_error", "stations_unread", "retry"):
        assert source.count(f" {key}: '") == 2, key
