"""The answers the card keeps in the browser's storage (ADR 0044: drawn at once from the last answer) stay within a bound.

The storage is shared with Home Assistant and every card of the same address. An audit of 2026-12-20 found that each point
picked on the Map page added some 62,000 characters for good, and that the storage was full at the 80th point, for the other
cards too. The card now keeps its latest answers only, removes those too old to be drawn when it loads, and touches no other key.
The card runs in Node, with a storage that refuses a write past 5,242,880 characters as Chromium did in that audit.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import NORMALS, POINT, TIDES, recorded

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

QUOTA = 5_242_880
PREFIX = "vigie-card:last:"
# Other keys of the same address: Home Assistant's, another card's, the card's own settings, a name close to the card's prefix.
FOREIGN = {
    "selectedTheme": '{"theme":"default","dark":true}',
    "other-card:cache": "z" * 200_000,
    "vigie-card-map-layers": '["radar","relief"]',
    "vigie-card-pick-hint": "1",
    "vigie-card:lastly": "not an answer",
}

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
const [card, data, other, quota] = process.argv.slice(2);
const QUOTA = Number(quota), PREFIX = 'vigie-card:last:';
// The browser's storage, keys and values counted in characters, refusing a write past the quota.
const stored = new Map();
const used = () => [...stored].reduce((n, [k, v]) => n + k.length + v.length, 0);
globalThis.localStorage = {
  get length() { return stored.size; },
  key: (i) => [...stored.keys()][i] ?? null,
  getItem: (k) => (stored.has(k) ? stored.get(k) : null),
  setItem: (k, v) => {
    v = String(v);
    const was = stored.has(k) ? k.length + stored.get(k).length : 0;
    if (used() - was + k.length + v.length > QUOTA) throw Object.assign(new Error('full'), { name: 'QuotaExceededError' });
    stored.set(k, v);
  },
  removeItem: (k) => { stored.delete(k); },
};
const answer = JSON.parse(await readFile(data, 'utf8')), FOREIGN = JSON.parse(await readFile(other, 'utf8'));
const pad = 'x'.repeat(60000), now = Date.now(), out = {};
// What an earlier card left: 30 points older than half an hour, a text it did not write, a fresh answer of the house.
for (let i = 0; i < 30; i += 1) stored.set(`${PREFIX}e1|@43.${1000 + i},-1.5000`, JSON.stringify({ at: now - (31 + i) * 60000, data: { ...answer, pad } }));
stored.set(`${PREFIX}e1|broken`, 'not json');
stored.set(`${PREFIX}e1|`, JSON.stringify({ at: now - 5 * 60000, data: answer }));
for (const [k, v] of Object.entries(FOREIGN)) stored.set(k, v);
const foreignNow = () => Object.fromEntries(Object.keys(FOREIGN).map((k) => [k, stored.get(k) ?? null]));
await import(pathToFileURL(card).href);
out.loaded_own = [...stored.keys()].filter((k) => k.startsWith(PREFIX)).sort();
out.loaded_foreign = foreignNow();

// A hundred points picked one after the other, each answer some 60,000 characters more than the house's.
const Card = customElements.get('vigie-card');
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const card1 = new Card();
card1.setConfig({ spot: 'none', entry_id: 'e1', pages: ['home', 'details', 'alerts', 'normal'] });
card1.hass = {
  language: 'fr', locale: { language: 'fr' }, themes: { darkMode: true }, states: {}, connection: null,
  callWS: async (msg) => {
    if (msg.type === 'vigie/card/data_at') return { ...answer, title: null, at: { lat: msg.lat, lon: msg.lon }, pad };
    if (msg.type === 'vigie/card/data') return answer;
    return { risks: null, water: null };
  },
};
await tick(); await tick();
const own = () => [...stored].filter(([k]) => k.startsWith(PREFIX));
const points = [];
let mostChars = 0, mostKeys = 0;
for (let i = 0; i < 100; i += 1) {
  const p = { name: `Point ${i}`, lat: 43 + i / 1000, lon: -1.5 - i / 1000 };
  points.push(p);
  card1._showAt(p); await tick(); await tick();
  const o = own();
  mostChars = Math.max(mostChars, o.reduce((n, [k, v]) => n + k.length + v.length, 0));
  mostKeys = Math.max(mostKeys, o.length);
}
out.most_chars = mostChars; out.most_keys = mostKeys; out.used = used();
out.answer_chars = JSON.stringify({ at: now, data: { ...answer, title: null, at: points[99], pad } }).length;
const parsed = (v) => { try { return JSON.parse(v); } catch (err) { return null; } };
const newest = own().map(([, v]) => parsed(v)).filter(Boolean).sort((a, b) => b.at - a.at)[0];
out.newest_at = newest?.data?.at ?? null; out.last_point = { lat: points[99].lat, lon: points[99].lon };
// The point before the last is drawn at once when shown again; the first is not (gone from memory and from the storage).
card1._showAt(points[98]); out.recent_at_once = card1._atData !== null;
card1._showAt(points[0]); out.oldest_at_once = card1._atData !== null;
await tick(); await tick();
out.foreign = foreignNow();
// Another card of the address can still write 100,000 characters.
try { localStorage.setItem('another-card:big', 'y'.repeat(100000)); out.other_write = true; } catch (err) { out.other_write = err.name; }
console.log(JSON.stringify(out));
"""


def bound(name: str) -> int:
    found = re.search(rf"^const {name} = (\d+);", CARD_FILE.read_text(encoding="utf-8"), re.M)
    assert found, name
    return int(found.group(1))


@pytest.fixture(scope="module")
def kept(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    tmp = tmp_path_factory.mktemp("storage")
    answer: dict[str, Any] = {
        "entry_id": "e1", "title": "Vigie Biarritz", "language": "fr", "read_utc": 1795350600,
        "point": recorded(POINT), "tides": recorded(TIDES), "normals": recorded(NORMALS), "station_wind": None,
        "warnings": {"max_level": "none", "server_utc": 1795350600, "note": None, "attribution": "Vigie", "vigilances": []},
        "earthquakes": None, "spot": None, "activities": None,
    }  # fmt: skip
    (tmp / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
    (tmp / "foreign.json").write_text(json.dumps(FOREIGN), encoding="utf-8")
    harness = tmp / "harness.mjs"
    harness.write_text(HARNESS, encoding="utf-8")
    done = subprocess.run(["node", str(harness), str(CARD_FILE), str(tmp / "answer.json"), str(tmp / "foreign.json"), str(QUOTA)],
                          capture_output=True, text=True, encoding="utf-8", check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_the_bounds_leave_most_of_the_storage_to_the_others() -> None:
    assert 4 <= bound("LAST_KEEP") <= 16
    assert bound("LAST_MAX_CHARS") <= QUOTA // 5


def test_when_it_loads_the_card_removes_its_answers_too_old_or_not_its_own_and_keeps_the_fresh_one(kept: dict[str, Any]) -> None:
    assert kept["loaded_own"] == [f"{PREFIX}e1|"]
    assert kept["loaded_foreign"] == FOREIGN


def test_a_hundred_points_picked_keep_the_storage_under_its_bound(kept: dict[str, Any]) -> None:
    # Each answer is large enough for the bound in characters to count, not only the number of answers.
    assert kept["answer_chars"] * bound("LAST_KEEP") > bound("LAST_MAX_CHARS")
    assert kept["most_chars"] <= bound("LAST_MAX_CHARS")
    assert kept["most_keys"] <= bound("LAST_KEEP")
    # The latest answer is the one kept, and drawn at once; the first is gone, from memory too.
    assert kept["newest_at"] == kept["last_point"]
    assert kept["recent_at_once"] is True
    assert kept["oldest_at_once"] is False


def test_the_keys_of_the_other_cards_are_untouched_and_they_can_still_write(kept: dict[str, Any]) -> None:
    assert kept["foreign"] == FOREIGN
    assert kept["other_write"] is True
    assert kept["used"] + 100_000 <= QUOTA


# The card alone in Node with a storage seeded with `seed`, whose writes throw an error named `refuse` (none: they are written);
# it loads, then keeps `data` under `key`. What it left, whether it threw, and whether the answer is drawn at once from memory.
STORE = r"""
const fs = require('fs'), vm = require('vm');
const i = JSON.parse(fs.readFileSync(0, 'utf8'));
const stored = new Map(Object.entries(i.seed || {}));
const localStorage = {
  get length() { return stored.size; },
  key: (n) => [...stored.keys()][n] ?? null,
  getItem: (k) => (stored.has(k) ? stored.get(k) : null),
  setItem: (k, v) => {
    if (i.refuse) throw Object.assign(new Error('refused'), { name: i.refuse });
    stored.set(k, String(v));
  },
  removeItem: (k) => { stored.delete(k); },
};
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} }, localStorage };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(i.now_ms)};`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
const out = { loaded: [...stored.keys()].sort(), thrown: null };
context.__i = i;
try { vm.runInContext('keepAnswer(__i.key, __i.data)', context); } catch (err) { out.thrown = String(err && err.name); }
out.drawn = vm.runInContext('lastAnswer(__i.key)', context) !== null;
out.stored = [...stored.keys()].sort();
process.stdout.write(JSON.stringify(out));
"""
NOW_MS = 1_795_350_600_000


def stored(seed: dict[str, Any], data: Any, *, key: str = "e1|", refuse: str | None = None) -> dict[str, Any]:
    done = subprocess.run(["node", "-e", STORE, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False,
                          input=json.dumps({"seed": seed, "data": data, "key": key, "refuse": refuse, "now_ms": NOW_MS}))  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def kept_at(minutes: float, data: Any = "x") -> str:
    """An answer as the card writes it, kept ``minutes`` ago (in the future when negative)."""
    return json.dumps({"at": NOW_MS - int(minutes * 60_000), "data": data}, separators=(",", ":"))


@pytest.mark.parametrize("refuse", ["QuotaExceededError", "SecurityError", "Error"])
def test_a_write_refused_keeps_the_answer_in_memory_and_throws_nothing(refuse: str) -> None:
    """The storage full, or refused (a private window, a policy): the card throws nothing, whatever the error, and draws the
    answer from memory. A card that threw on an error other than the quota stopped drawing (a mutant of the review of #415)."""
    out = stored({}, {"point": None}, refuse=refuse)
    assert out["thrown"] is None and out["drawn"] is True and out["stored"] == []


def test_an_answer_dated_in_the_future_is_removed_when_the_card_loads() -> None:
    """A clock set back, or an answer written by another computer ahead in time: more than 30 minutes ahead it is not kept, as
    one more than 30 minutes old (a mutant of the review of #415 kept it)."""
    seed = {f"{PREFIX}e1|ahead": kept_at(-120), f"{PREFIX}e1|near": kept_at(-10), f"{PREFIX}e1|": kept_at(5)}
    assert stored(seed, None, key="e2|")["loaded"] == [f"{PREFIX}e1|", f"{PREFIX}e1|near"]


def test_an_answer_larger_than_the_bound_is_kept_in_memory_only() -> None:
    """Never written, and the older answer under its key goes, while the others stay (a mutant of the review of #415 wrote it,
    after removing every other answer to make room)."""
    seed = {f"{PREFIX}e1|": kept_at(5), f"{PREFIX}e2|": kept_at(5)}
    out = stored(seed, {"pad": "x" * (bound("LAST_MAX_CHARS") + 1)})
    assert out["drawn"] is True and out["thrown"] is None
    assert out["stored"] == [f"{PREFIX}e2|"]
