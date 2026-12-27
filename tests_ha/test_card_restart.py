"""A dashboard left open while Home Assistant restarts: the card fills by itself a few seconds after Home Assistant is back, without
waiting for its round of every 5 minutes nor asking in a burst, and it leaves no timer nor subscription behind once taken away.

The connection comes back before the integration is set up: its commands are refused (`unknown_command`), then its entry is not
loaded yet (`not_found`). The card runs in Node outside a browser, on a clock the test turns by hand."""

from __future__ import annotations

import shutil
from typing import Any

import pytest

from .test_card_towns import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

CARD = r"""
// The timers of the card on the clock of the test: `turn(ms)` runs those that fall due, in their order.
const timers = new Map(); let next = 1, now = 0;
const breathe = async () => { for (let k = 0; k < 60; k++) await null; };
globalThis.setTimeout = (f, ms = 0) => { timers.set(next, { f, at: now + ms }); return next++; };
globalThis.setInterval = (f, ms) => { timers.set(next, { f, at: now + ms, every: ms }); return next++; };
globalThis.clearTimeout = globalThis.clearInterval = (id) => { timers.delete(id); };
const turn = async (ms) => {
  for (const end = now + ms; ;) {
    const due = [...timers].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
    if (!due) { now = end; return; }
    const [id, t] = due; __now += t.at - now; now = t.at;
    if (t.every) t.at += t.every; else timers.delete(id);
    t.f(); await breathe();
  }
};
const heard = () => { const on = new Set(); return { on, addEventListener: (name, f) => on.add(f), removeEventListener: (name, f) => on.delete(f) }; };
globalThis.document = { hidden: false, ...heard() };
globalThis.localStorage = { getItem: () => null, setItem: () => {} };
const asked = [], open = new Set(); let refuse = null; // the refusal of every command, `null` when the integration answers
const connection = {
  ...heard(),
  subscribeMessage: async (cb, msg) => { asked.push([msg.type, now]); if (refuse || late.has(msg.type)) throw refuse || NOT_YET; open.add(msg); return async () => { open.delete(msg); }; },
};
const hassOf = (state) => ({
  language: 'fr', locale: { language: 'fr' }, states: {}, config: { state }, connection,
  callWS: async (msg) => { asked.push([msg.type, now]); if (refuse || late.has(msg.type)) throw refuse || NOT_YET; return i.answers?.[msg.type] ?? { spots: null, towns: [] }; },
});
const late = new Set(); // the commands still refused while the others are answered
const at = (type) => asked.filter((m) => m[0] === type).map((m) => m[1] / 1000);
let there = true;
const newCard = async (config = {}) => {
  const card = new VigieCard();
  Object.defineProperty(card, 'isConnected', { get: () => there });
  card._render = card._renderSoon = card._mapWarm = card._mapDraw = card._idle = () => {};
  card.setConfig(config); card.connectedCallback(); card.hass = hassOf('RUNNING'); await breathe();
  return card;
};
// The connection cut, then back: what was subscribed died with it, and the connection tells it is ready.
const back = async () => { open.clear(); for (const f of [...connection.on]) f(); await breathe(); };
const DATA = 'vigie/card/data', UNKNOWN = { code: 'unknown_command' }, NOT_YET = { code: 'not_found' };
"""


def test_the_card_fills_by_itself_a_few_seconds_after_home_assistant_is_back() -> None:
    got = run(CARD + r"""
const card = await newCard({ entry_id: 'e1' }); asked.length = 0;
refuse = UNKNOWN; await back();
const held = [!!card._data, card._error];
card._townsOff = card._radarOff = card._tideOff = true; card._mapError = 'unknown_command'; // the Map page asked meanwhile
await turn(6000); refuse = NOT_YET; await turn(10000);
refuse = null; await turn(20000);
const asks = at(DATA), lists = open.size; await turn(200000);
return { held, asks, later: at(DATA).length, lists, error: card._error, off: [card._keptOff, card._savedOff, card._stationsOff, card._townsOff, card._radarOff, card._tideOff], map: card._mapError };
""", {})  # fmt: skip
    assert got["held"] == [True, None]  # the answer held stays drawn while it is asked again
    assert got["asks"] == [0, 5, 15, 35]  # 5 s, then twice as long each time
    assert got["later"] == 4 and got["lists"] == 3 and got["error"] is None
    assert got["off"] == [False] * 6 and got["map"] is None


def test_a_card_opened_while_home_assistant_starts_is_filled_when_it_has_started() -> None:
    got = run(CARD + r"""
refuse = UNKNOWN;
const card = await newCard({ entry_id: 'e1', stations: [{ name: 'A', latitude: 45, longitude: 6 }] });
const first = [card._data ?? null, card._error];
card.hass = hassOf('STARTING'); await turn(16000); refuse = null;
card.hass = hassOf('RUNNING'); await breathe(); // Home Assistant says it has started
card.hass = hassOf('RUNNING'); await breathe();
const asks = at(DATA); await turn(100000);
return { first, asks, later: at(DATA).length, filled: !!card._data && !!card._mountain, error: [card._error, card._mError] };
""", {})  # fmt: skip
    assert got["first"] == [None, "unknown_command"]
    assert got["asks"] == [0, 5, 15, 16] and got["later"] == 4
    assert got["filled"] and got["error"] == [None, None]


def test_the_connection_cut_is_asked_again_and_another_failure_waits_for_its_turn() -> None:
    script = CARD + "refuse = i.refuse; const card = await newCard({ entry_id: 'e1' }); await turn(60000); return [at(DATA), card._error];"
    assert run(script, {"refuse": {"code": 3, "message": "Connection lost"}})[0] == [0, 5, 15, 35]
    assert run(script, {"refuse": {"code": "timeout"}}) == [[0], "timeout"]


def test_the_answer_held_stays_drawn_when_the_connection_is_cut() -> None:
    """The refusal as Home Assistant 2026.12.3 gives it in a browser when its connection is cut (read on 2026-12-27): the number is inside."""
    lost = {"type": "result", "success": False, "error": {"code": 3, "message": "Connection lost"}}
    got = run(CARD + r"""
const card = await newCard({ entry_id: 'e1' }); asked.length = 0;
refuse = i.refuse; card._fetch(); await breathe();
const cut = [!!card._data, card._error];
card._error = 'timeout'; card._fetch(); await breathe(); const after = card._error; // a failure said before the cut goes with it
await turn(6000); refuse = null; await turn(10000);
return { cut, after, asks: at(DATA), back: [!!card._data, card._error] };
""", {"refuse": lost})  # fmt: skip
    assert got["cut"] == [True, None] and got["after"] is None
    assert got["asks"] == [0, 0, 5, 15] and got["back"] == [True, None]


def test_a_card_made_anew_keeps_the_answer_held_while_it_is_not_in_the_page_yet() -> None:
    """Home Assistant back, it makes the cards of the open dashboard anew: they ask before they are in the page (read on 2026-12-27)."""
    got = run(CARD + r"""
await newCard({ entry_id: 'e1' }); refuse = UNKNOWN; there = false; asked.length = 0; const before = timers.size;
const card = new VigieCard();
Object.defineProperty(card, 'isConnected', { get: () => there });
card._render = card._renderSoon = card._mapWarm = card._mapDraw = card._idle = () => {};
card.setConfig({ entry_id: 'e1' }); card.hass = hassOf('RUNNING'); await breathe();
const away = [!!card._data, card._error, timers.size - before];
there = true; card.connectedCallback(); await breathe();
return { away, shown: [!!card._data, card._error], asks: at(DATA).length };
""", {})  # fmt: skip
    assert got["away"] == [True, None, 0]  # no timer for a card that may never be shown
    assert got["shown"] == [True, None] and got["asks"] == 2


def test_a_refusal_that_lasts_is_not_asked_in_a_burst() -> None:
    got = run(CARD + r"""
refuse = NOT_YET; const card = await newCard({ entry_id: 'gone' });
await turn(3600 * 1000);
return { asks: at(DATA), error: card._error };
""", {})  # fmt: skip
    # Six more, further and further apart, then the round of every 5 minutes alone, for the whole hour.
    assert got["asks"] == [0, 5, 15, 35, 75, 155, 300, 315, *range(600, 3601, 300)]
    assert got["error"] == "not_found"


def test_the_reason_beside_a_refusal_is_kept_and_only_a_place_removed_is_not_asked_again() -> None:
    script = CARD + "refuse = i.refuse; const card = await newCard({ entry_id: 'e1' }); await turn(60000); return [at(DATA), card._error];"
    for reason, asks in (("entry_waiting", [0, 5, 15, 35]), ("entry_off", [0, 5, 15, 35]), ("entry_gone", [0])):
        assert run(script, {"refuse": {"code": "not_found", "translation_key": reason}}) == [asks, reason]
    assert run(script, {"refuse": {"code": "not_found"}}) == [[0, 5, 15, 35], "not_found"]


def test_a_beach_or_a_station_refused_alone_is_asked_again_alone() -> None:
    got = run(CARD + r"""
const card = await newCard({ entry_id: 'e1', beaches: ['a'], stations: [{ name: 'A', latitude: 45, longitude: 6 }] });
asked.length = 0; card._refusal('mountain', NOT_YET); await turn(6000);
return asked.map((m) => m[0]);
""", {"answers": {"vigie/card/spots": []}})  # fmt: skip
    assert got == ["vigie/card/mountain"]


def forecast(script: str) -> Any:
    return run(CARD + r"""
const FORECAST = 'weather/subscribe_forecast', config = { entry_id: 'e1', weather_entity: 'weather.home' };
const forecasts = () => [...open].filter((m) => m.type === FORECAST).length;
""" + script, {})  # fmt: skip


def test_the_forecast_of_the_weather_entity_is_followed_again_after_a_restart() -> None:
    got = forecast(r"""
await newCard(config); const first = forecasts(); asked.length = 0;
refuse = UNKNOWN; await back(); const down = forecasts();
refuse = null; await turn(20000);
return [first, down, forecasts()];
""")
    assert got == [1, 0, 1]


def test_a_weather_entity_ready_after_vigie_is_followed_as_soon_as_home_assistant_has_started() -> None:
    got = forecast(r"""
const card = await newCard(config); asked.length = 0;
card.hass = hassOf('STARTING'); refuse = NOT_YET; late.add(FORECAST); await back();
await turn(4000); refuse = null; await turn(16000); late.clear();
card.hass = hassOf('RUNNING'); await breathe();
return { asks: at(FORECAST), followed: forecasts() };
""")
    assert got["followed"] == 1 and got["asks"][-1] == 20


def test_four_lists_refused_together_wait_once() -> None:
    got = forecast(r"""
await newCard(config); asked.length = 0;
refuse = { code: 'timeout' }; await back(); await turn(110000);
return at(FORECAST);
""")
    assert got == [0, 15, 45, 105]  # 15 s, then twice as long: not 2 minutes after the first four refusals


def test_the_place_page_keeps_its_tabs_while_home_assistant_starts() -> None:
    got = run(CARD + r"""
const card = await newCard({ entry_id: 'e1', pages: ['place'] }), place = card._place; asked.length = 0;
refuse = UNKNOWN; await back(); await turn(4000);
const down = [at('vigie/card/place').length, card._placeOff, card._place === place];
refuse = null; await turn(2000);
return { had: !!place, down, after: at('vigie/card/place').length };
""", {"answers": {"vigie/card/data": {"normals": {"status": "available"}}, "vigie/card/place": {"risks": {"status": "available", "natural": ["x"]}}}})  # fmt: skip
    assert got == {"had": True, "down": [0, False, True], "after": 1}


def test_the_places_of_the_map_refused_while_starting_are_asked_again() -> None:
    got = run(CARD + r"""
refuse = NOT_YET;
const card = await newCard({ entry_id: 'e1' }); card._mapDraw = () => {}; card._page = 'map'; asked.length = 0;
card._townPlaces = { box: [0, 40, 9, 50], kinds: ['beach'], list: ['held'], retryAt: 0 }; card._townPlacesOff = true;
card._fetchPlaces(); await breathe();
await turn(6000); refuse = null; await turn(10000);
const asks = at('vigie/card/places'); await turn(3600 * 1000);
return { asks, later: at('vigie/card/places').length, around: [card._townPlacesOff, card._townPlaces.kinds, card._townPlaces.list] };
""", {})  # fmt: skip
    assert got["asks"] == [0, 5, 15] and got["later"] == 3  # then once in 6 hours, as before
    assert got["around"] == [False, [], ["held"]]  # those around the view are asked again, the list held meanwhile


def test_a_card_taken_away_leaves_no_timer_and_no_subscription() -> None:
    got = forecast(r"""
const card = await newCard(config), full = open.size;
const leave = async () => { there = false; card.disconnectedCallback(); await breathe(); return [timers.size, open.size, connection.on.size, document.on.size]; };
const left = [await leave()];
// Taken away while the subscriptions are being asked, and while what was refused waits to be asked again.
there = true; card.connectedCallback(); left.push(await leave());
there = true; refuse = UNKNOWN; card.connectedCallback(); await breathe(); left.push(await leave());
there = true; refuse = null; card.connectedCallback(); await breathe();
return { full, left, again: [open.size, connection.on.size] };
""")
    assert got["full"] == 4 and got["left"] == [[0, 0, 0, 0]] * 3
    assert got["again"] == [4, 1]
