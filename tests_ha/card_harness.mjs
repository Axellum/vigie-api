// The card in Node, for tests_ha/test_card.py: a browser without a browser (just what the card touches), then the card itself,
// whose module defines its elements. Arguments: the card's file, a recorded answer of `vigie/card/data`. Prints what each case
// drew, as one line of JSON.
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
  get isConnected() { return false; }
};
const defined = {};
globalThis.customElements = { get: (tag) => defined[tag], define: (tag, cls) => { defined[tag] = cls; } };
globalThis.window = globalThis;
globalThis.document = { createElement: () => new El() };
const stored = new Map();
globalThis.localStorage = { getItem: (k) => (stored.has(k) ? stored.get(k) : null), setItem: (k, v) => stored.set(k, String(v)) };

const [card, data] = process.argv.slice(2);
const answer = JSON.parse(await readFile(data, 'utf8'));
await import(pathToFileURL(card).href);
const Card = customElements.get('vigie-card');
const drawn = (c) => c.shadowRoot.querySelector('.root').innerHTML;
const hass = (reply) => ({ language: 'fr', locale: { language: 'fr' }, themes: { darkMode: true }, states: {}, connection: null, callWS: reply });
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const out = {};

// 1. A first card: "loading" until Home Assistant answers.
const first = new Card();
first.setConfig({ spot: 'auto' });
out.first_before = drawn(first);
let asked = 0;
// The data are asked once; in France the card then asks its Place page too (`vigie/card/place`), not counted here.
first.hass = hass(async (msg) => { if (msg?.type !== 'vigie/card/data') return { risks: null, water: null }; asked += 1; return answer; });
await tick();
out.first_after = drawn(first);
out.asked = asked;

// 2. A second card of the same request, in the same page: drawn at once, before it has Home Assistant.
const second = new Card();
second.setConfig({ spot: 'auto' });
out.second_before = drawn(second);

// 3. Kept in the browser's storage too, for the next visit.
out.stored_age_ms = Date.now() - JSON.parse(stored.get('vigie-card:last:|auto')).at;

// 4. Another spot: not the first one's answer.
const other = new Card();
other.setConfig({ spot: 'none' });
out.other_spot_before = drawn(other);

// 5. A request that fails for good shows its error, not the answer kept (a Home Assistant not ready yet: `test_card_restart.py`).
const failing = new Card();
failing.setConfig({ spot: 'auto' });
failing.hass = hass(async () => { throw { code: 'weather_off' }; });
await tick();
out.failed_after = drawn(failing);
// ... in the words of the reason given beside the code.
out.reasons = {};
for (const reason of ['entry_waiting', 'entry_gone', 'entry_off']) {
  const card = new Card();
  card.setConfig({ spot: 'none', entry_id: reason });
  card.hass = hass(async () => { throw { code: 'not_found', translation_key: reason }; });
  await tick();
  out.reasons[reason] = drawn(card);
}

// 6. An answer older than half an hour is not drawn.
stored.set('vigie-card:last:old|auto', JSON.stringify({ at: Date.now() - 31 * 60 * 1000, data: answer }));
const old = new Card();
old.setConfig({ spot: 'auto', entry_id: 'old' });
out.old_before = drawn(old);

// 7. The answers that come back together (the data, then its Place page) are drawn once, at the next frame.
const frames = [];
globalThis.requestAnimationFrame = (f) => frames.push(f);
globalThis.cancelAnimationFrame = (n) => { frames[n - 1] = null; };
const together = new Card();
together.setConfig({ spot: 'auto', entry_id: 'together' });
let draws = 0;
together._render = function () { draws += 1; return Card.prototype._render.call(this); };
together.hass = hass(async (msg) => (msg?.type === 'vigie/card/data' ? answer : { risks: null, water: null }));
await tick();
out.together_before_frame = drawn(together);
out.together_draws_before_frame = draws;
for (const f of frames.splice(0)) if (f) f();
out.together_after_frame = drawn(together);
out.together_draws = draws;
delete globalThis.requestAnimationFrame;
delete globalThis.cancelAnimationFrame;

// 8. The spots and the places of the Map page, asked ahead while the home page is shown: not drawn again for them, unless the
// answer says the integration has no map (the tab of the Map page goes).
let mapReply = { spots: [] };
const ahead = new Card();
ahead.setConfig({ spot: 'auto', entry_id: 'ahead' });
ahead.hass = hass(async (msg) => {
  if (msg?.type === 'vigie/card/data') return answer;
  if (msg?.type === 'vigie/card/map') { if (mapReply instanceof Error) throw { code: 'unknown_command' }; return mapReply; }
  if (msg?.type === 'vigie/card/places') return { places: [] };
  return { risks: null, water: null };
});
await tick();
let aheadDraws = 0;
ahead._render = function () { aheadDraws += 1; return Card.prototype._render.call(this); };
out.ahead_page = ahead._page;
await ahead._fetchPlaces();
await ahead._fetchMap();
out.ahead_draws = aheadDraws;
mapReply = new Error();
await ahead._fetchMap();
out.ahead_draws_no_map = aheadDraws;

console.log(JSON.stringify(out));
