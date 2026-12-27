"""The settings of the card (the owner's choice of 2026-12-22, board 4): the editor in six sections, the order of the blocks of the home
page, how many hours and days, what a touch opens, the screen at rest, the order of the beaches and of the places kept.

Each new setting keeps today's drawing by default, and a card set up before is drawn and saved as it was. The card and its editor run
in Node; Home Assistant's own forms are checked by ``tools/card_in_home_assistant.py``.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_day import answer, day, nowcast
from .test_card_forecast_style import same_ids

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SOURCE = CARD_FILE.read_text(encoding="utf-8")
FRANCE = answer(rain_nowcast=nowcast())
# What tells each block of the home page of the made up answer (no line of the season).
MARKS = {"now": 'class="now', "rain_hour": 'class="tuile"', "hours": 'data-defil="h"', "days": 'data-defil="d"'}


def home(config: dict[str, Any] | None = None, width: int = 412) -> str:
    return re.sub(r"\bvi\d+", "vi", same_ids(day(FRANCE, config=config, width=width)["home"]))  # the ids are drawn at random or numbered


def order(page: str) -> list[str]:
    return sorted(MARKS, key=lambda k: page.index(MARKS[k]))


def test_a_card_set_up_before_is_drawn_as_it_was() -> None:
    """Without the new settings, or with a value the card does not know. (Compared outside the assertion: its diff would take minutes.)"""
    for width in (412, 960):
        plain = home(width=width)
        unknown = {"home_order": ["nowhere"], "home_hours": 13, "home_days": "all", "home_touch": "nowhere", "idle": "often"}
        same = home(unknown, width) == plain
        assert same
        # `home_blocks` was never an order: the form writes it in the order of the ticks.
        everything = ["days", "hours", "season", "rain_hour", "sky_band", "now"]
        same = home({"home_blocks": everything}, width) == plain
        assert same


def test_the_blocks_follow_the_order_asked_and_the_others_come_after() -> None:
    assert order(home()) == ["now", "rain_hour", "hours", "days"]
    assert order(home({"home_order": ["days", "hours"]})) == ["days", "hours", "now", "rain_hour"]
    # On a wide card the rain stays beside now, wherever now is.
    assert order(home({"home_order": ["days", "hours"]}, 960)) == ["days", "hours", "now", "rain_hour"]
    assert order(home({"home_order": ["rain_hour", "days"]}, 960)) == ["days", "now", "rain_hour", "hours"]
    for width in (412, 960):
        some = home({"home_order": ["days", "rain_hour"], "home_blocks": ["rain_hour", "days"]}, width)
        assert some.index(MARKS["days"]) < some.index(MARKS["rain_hour"]) and MARKS["hours"] not in some
        assert home({"home_order": ["days"]}, width).count(MARKS["rain_hour"]) == 1


@pytest.mark.parametrize("style", ["clouds", "classic", "sky"])
def test_the_strips_have_the_hours_and_the_days_asked(style: str) -> None:
    def counts(**config: Any) -> list[int]:
        page = home({"forecast_style": style, **config})
        return [len(re.search(rf'data-cols="([^"]*)"[^>]*data-defil="{k}"', page).group(1).split(",")) for k in "hd"]

    assert counts() == [72, 13 if style == "sky" else 14]
    assert counts(home_hours=24, home_days=5) == [24, 5]
    assert counts(home_hours=48, home_days=7) == [48, 7]


def test_a_touch_can_open_nothing_or_another_page() -> None:
    page = home({"home_touch": "none"})
    assert "data-day-open" not in page and "data-cols" not in page and MARKS["hours"] in page and MARKS["days"] in page
    assert home({"home_touch": "map"}).count("data-day-open") == 3


EDITOR = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
class El {
  constructor(tag = '') { this.tag = tag; this.on = {}; this.kids = []; this.found = {}; this.html = ''; this.dataset = {}; }
  set innerHTML(v) { this.html = v; this.found = {}; } get innerHTML() { return this.html; }
  addEventListener(name, f) { this.on[name] = f; }
  querySelector(s) { return (this.found[s] ??= new El(s)); } querySelectorAll() { return []; }
  getElementById(id) { return this.querySelector(`#${id}`); }
  append(...k) { this.kids.push(...k); } appendChild(k) { this.kids.push(k); return k; }
}
const context = { console, setTimeout, clearTimeout, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} },
  document: { createElement: (tag) => new El(tag) }, CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init.detail; } } };
context.window = context; context.El = El; context.__input = input;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
vm.runInContext(`(async () => {
  const i = __input, saved = [], asked = [], rows = {};
  const make = async (config) => {
    const e = new VigieCardEditor();
    e.attachShadow = () => { e.shadowRoot = new El(); return e.shadowRoot; };
    e.dispatchEvent = (ev) => { saved.push(ev.detail.config); };
    e._lang = 'fr'; e._formReady = true; e._entries = [{ entry_id: 'e', title: 'Maison', weather_and_card: true }];
    e._hass = { config: {}, callWS: async (m) => { asked.push(m); const a = i.answers[m.type]; if (a?.code) throw a; return typeof a === 'function' ? a(m) : m.type.endsWith('/set') ? {} : a ?? (m.type.endsWith('/spots') || m.type.endsWith('/entries') ? [] : {}); } };
    e._loadStations = async () => {};
    const draw = e._rows; e._rows = (holder, head, items, move, check) => { rows[holder.tag] = { head, items, move, check }; draw.call(e, holder, head, items, move, check); };
    e.setConfig(config); await e._loadSpots(); e._render();
    return e;
  };
  const out = await (async () => { ${input.body} })();
  return JSON.stringify(out);
})()`, context).then((s) => process.stdout.write(s), (err) => { console.error(err); process.exit(1); });
"""


def editor(body: str, answers: dict[str, Any] | None = None) -> Any:
    run = subprocess.run(["node", "-e", EDITOR, str(CARD_FILE)], input=json.dumps({"body": body, "answers": answers or {}}), capture_output=True, text=True, encoding="utf-8", check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_editor_has_the_six_sections_in_order_and_the_last_one_closed() -> None:
    got = editor("""const e = await make({ type: 'x' }), html = e.shadowRoot.html;
      return { heads: [...html.matchAll(/<details class="rub" id="r-(\\w+)"( open)?><summary>(.*?)<.summary>/g)].map((m) => [m[1], !!m[2], m[3]]),
        fields: Object.fromEntries(Object.entries(e._forms).map(([k, f]) => [k, f.schema.map((s) => s.name)])),
        data: Object.fromEntries(Object.entries(e._forms).map(([k, f]) => [k, Object.keys(f.data)])),
        words: Object.values(e._forms).flatMap((f) => f.schema.flatMap((s) => [f.computeLabel(s), f.computeHelper(s) ?? '-', ...(s.selector.select?.options || []).map((o) => o.label)])) };""")
    assert [h[2] for h in got["heads"]] == ["Mes lieux", "Accueil", "Apparence", "Pages", "Alertes", "Avancé"]
    assert [h[1] for h in got["heads"]] == [True] * 5 + [False]
    assert got["fields"] == {
        "places": ["entry_id", "name", "beaches"], "look": ["icon_style", "text_size", "density", "animations"], "pages": ["start_page"],
        "home": ["hours_style", "days_style", "home_hours", "home_days", "rain_style", "wind_style", "sky_animation", "home_touch"],
        "advanced": ["wind_unit", "temp_unit", "idle", "idle_delay", "spot", "weather_entity"],
    }  # fmt: skip
    for key, names in got["data"].items():
        assert set(names) <= set(got["fields"][key])  # a form never says the fields of another one
    assert all(w and "_" not in w and "{" not in w for w in got["words"]), got["words"]


def test_both_languages_have_every_word_of_the_editor() -> None:
    block = SOURCE[SOURCE.index("const EDITOR_TEXT = {") : SOURCE.index("// ----", SOURCE.index("const EDITOR_TEXT = {"))]
    french, english = block.split("\n  en: {")
    keys = [set(re.findall(r"(?:^|[,{]|\n)\s*(\w+): ['\"]", part)) for part in (french, english)]
    assert keys[0] - {"fr"} == keys[1] and len(keys[1]) > 90


def test_saving_one_section_writes_nothing_of_the_others() -> None:
    got = editor("""for (const [id, name, value] of i.answers.changes) {
        const e = await make({ type: 'x', beaches: ['a', 'b'], stations: [{ name: 'S', latitude: 1, longitude: 2 }] });
        const f = e._forms[id]; f.on['value-changed']({ detail: { value: { ...f.data, [name]: value } } });
      }
      return saved;""", {"changes": [
        ["home", "home_hours", "24"], ["home", "home_days", "all"], ["home", "home_touch", "day"], ["home", "home_touch", "none"],
        ["advanced", "idle_delay", 90], ["advanced", "idle_delay", 2], ["look", "icon_style", "line"]],
        "vigie/card/favorites": {"code": "unknown_command"}})  # fmt: skip
    base = {"type": "x", "beaches": ["a", "b"], "stations": [{"name": "S", "latitude": 1, "longitude": 2}]}
    # The form gives back a value for each field of its section: those the card had not, at their usual one, are not written.
    assert got[0] == {**base, "home_hours": 24}
    assert got[1] == got[2] == base
    assert got[3] == {**base, "home_touch": "none"}
    assert got[4] == {**base, "idle_delay": 90} and got[5] == base
    assert got[6] == {**base, "icon_style": "line"}


def test_the_blocks_are_ticked_and_put_in_order_without_writing_the_usual_one() -> None:
    got = editor("""const e = await make({ type: 'x' }), r = () => rows['#blocks'], usual = r().items.map((x) => x.id);
      r().move(['days', ...usual.filter((b) => b !== 'days')]);
      r().check('season', false);
      const shown = r().items.map((x) => [x.id, x.on]);
      r().check('season', true); r().move(usual);
      return { usual, shown, saved };""")
    usual = ["now", "sky_band", "rain_hour", "season", "hours", "days"]
    assert got["usual"] == usual and got["shown"][0] == ["days", True] and ["season", False] in got["shown"]
    moved = ["days", *usual[:-1]]
    assert got["saved"] == [
        {"type": "x", "home_order": moved}, {"type": "x", "home_order": moved, "home_blocks": [b for b in usual if b != "season"]},
        {"type": "x", "home_order": moved}, {"type": "x"},
    ]  # fmt: skip


PLACES = [{"id": k, "name": k.upper(), "lat": 1.0, "lon": 2.0, "icon": "pin"} for k in "abc"]


def test_the_places_kept_are_put_in_order_on_the_list_of_the_moment() -> None:
    """Read again before the change: a place kept meanwhile on another screen is not lost."""
    got = editor("""const e = await make({ type: 'x', entry_id: 'e' }), first = rows['#place-order'].items.map((x) => x.label);
      i.answers['vigie/card/saved_places'].places.push(i.answers.more);
      await e._orderPlaces(['c', 'a', 'b']);
      const set = asked.filter((m) => m.type === 'vigie/card/saved_places/set').pop();
      i.answers['vigie/card/saved_places/set'] = { code: 'not_found' };
      await e._orderPlaces(['a', 'b', 'c']);
      return { first, set, after: rows['#place-order'].items.map((x) => x.id), head: rows['#place-order'].head, saved };""",
        {"vigie/card/saved_places": {"places": PLACES}, "more": {**PLACES[0], "id": "d", "name": "D"}})  # fmt: skip
    assert got["first"] == ["A", "B", "C"]
    assert [p["id"] for p in got["set"]["places"]] == ["c", "a", "b", "d"] and got["set"]["entry_id"] == "e" and got["set"]["places"][0] == PLACES[2]
    assert got["after"] == ["c", "a", "b", "d"] and "n’a pas été gardé" in got["head"]  # refused: the order of before, and it is said
    assert got["saved"] == []  # nothing of it in the configuration of the card


def test_the_beaches_kept_are_put_in_order() -> None:
    got = editor("""const e = await make({ type: 'x' });
      rows['#beach-order'].move(['b', 'a']);
      return asked.filter((m) => m.type.endsWith('favorites/set')).map((m) => m.spots);""", {"vigie/card/favorites": {"spots": ["a", "b"], "entry_id": "e"}})
    assert got == [["b", "a"]]


IDLE = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context; context.__input = input;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
process.stdout.write(vm.runInContext(`(() => {
  let now = 1e12; Date.now = () => now;
  return JSON.stringify(__input.map(({ config, page, seconds }) => {
    const card = new VigieCard(), seen = [];
    card._render = () => seen.push([Math.round((now - 1e12) / 1000), card._page]); card._clockSync = () => {};
    card._config = config; card._visible = ['home', 'details', 'place', 'map']; card._page = page; card._touched = now; card._defil = {};
    const start = now;
    for (let s = 5; s <= seconds; s += 5) { now = start + s * 1000; card._idle(); }
    now = start;
    return seen;
  }));
})()`, context));
"""


def test_the_screen_at_rest_follows_its_delay_and_its_pages() -> None:
    cases = [
        ({}, "map", 70), ({"idle_delay": 15}, "map", 70), ({"idle": "often"}, "map", 70), ({"idle": "none", "idle_delay": 5}, "map", 70),
        ({"idle": "cycle"}, "home", 60), ({"idle": "cycle", "idle_delay": 30, "idle_pages": ["home", "map"]}, "details", 100),
        ({"idle": "cycle", "idle_pages": ["sea"]}, "home", 25), ({"idle": "cycle", "idle_pages": ["map"]}, "home", 60),
    ]  # fmt: skip
    payload = [{"config": c, "page": p, "seconds": s} for c, p, s in cases]
    run = subprocess.run(["node", "-e", IDLE, str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=False)
    assert run.returncode == 0, run.stderr
    got = json.loads(run.stdout)
    assert got[0] == [[60, "home"]] and got[1] == [[15, "home"]]
    assert got[2] == got[3] == []  # a word the card does not know stays on the page, as before these settings
    assert got[4] == [[20, "details"], [40, "place"], [60, "map"]]
    assert got[5] == [[30, "home"], [60, "map"], [90, "home"]]
    assert got[6] == [[20, "details"]]  # none of the pages chosen has something to show: every page
    assert got[7] == [[20, "map"]]  # one page chosen: it goes there and stays


def test_the_titles_of_the_sections_follow_a_language_that_comes_later() -> None:
    said = editor("""const e = await make({ entry_id: 'e' }), title = () => e.shadowRoot.querySelector('#r-home>summary').innerHTML, first = title();
      e._lang = 'en'; e._render(); return [first, title()];""")
    assert said[0] and said[1] and said[0] != said[1]
