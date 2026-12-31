"""The towns of the card's Map page stay where they are: a map that moves takes none away, one that comes closer only adds some, one
that goes away takes each away once; their name is there at once and their weather after, from the summary of the towns whole
(``vigie/card/towns_now``), asked once for every card of the page.

The map is a fake one that projects as the real one does (Mercator); its towns are drawn at random, always the same (``SEED``), at the
density of a country. The page is drawn by Node outside a browser, as in ``test_card_towns.py``."""

from __future__ import annotations

import random
import shutil
from typing import Any

import pytest

from custom_components.vigie.towns import EVERYWHERE_FIELDS

from .test_card_towns import NOW, WEATHER, run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SEED = 20261226
ROW = {"time_utc": NOW - 600, "temp_c": 12.3, "weather_code": 3, "is_day": True, "wind_kmh": 12, "wind_deg": 200, "gust_kmh": 20, "rain_3h_mm": 0}


def country() -> list[dict[str, Any]]:
    """900 towns over 8 by 6 degrees, a few cities, more towns, many villages, as the background names them."""
    rng = random.Random(SEED)
    kinds = ["city"] * 40 + ["town"] * 200 + ["village"] * 660
    return [{"p": {"class": kind, "name": f"{kind} {n}", "rank": rng.randint(1, 14)}, "lon": round(rng.uniform(-3, 5), 4), "lat": round(rng.uniform(42, 48), 4)}
            for n, kind in enumerate(kinds)]  # fmt: skip


MAP = r"""
  let W = 446, H = 617;
  const at = { lat: 45, lon: 1, zoom: 7 }, look = (lat, lon, zoom) => Object.assign(at, { lat, lon, zoom });
  const world = () => 512 * 2 ** at.zoom, mx = (lon) => ((lon + 180) / 360) * world(), my = (lat) => ((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * world();
  const back = (y) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / world()))) * 180) / Math.PI;
  const project = ([lon, lat]) => ({ x: mx(lon) - mx(at.lon) + W / 2, y: my(lat) - my(at.lat) + H / 2 });
  let moving = false, loaded = true;
  const all = i.features.map((f) => ({ properties: f.p, geometry: { type: 'Point', coordinates: [f.lon, f.lat] } }));
  const sources = { pins: { data: null, setData(d) { this.data = d; } } }, images = {};
  const map = { project, getZoom: () => at.zoom, isMoving: () => moving, isSourceLoaded: () => loaded, getSource: (id) => sources[id], hasImage: (id) => id in images, addImage: (id) => { images[id] = 1; },
    getBounds: () => { const lon = ((W / 2) * 360) / world(), y = my(at.lat); return { getWest: () => at.lon - lon, getEast: () => at.lon + lon, getNorth: () => back(y - H / 2), getSouth: () => back(y + H / 2) }; },
    getStyle: () => ({ layers: [{ id: 'label_village', type: 'symbol', source: 'openmaptiles', 'source-layer': 'place' }] }),
    querySourceFeatures: (source, o) => (source === 'openmaptiles' && o.sourceLayer === 'place' && loaded ? all : []) };
  const box = townsBox(W, H), asked = [];
  const cardOf = (entry) => {
    const card = Object.create(VigieCard.prototype);
    Object.assign(card, { _gl: map, _lang: 'fr', _page: 'map', _mapBox: { querySelector: (s) => (s === '.carte-towns' ? box : null) }, _config: { type: 'custom:vigie-card', entry_id: entry }, _render() {}, _renderSoon() {},
      _hass: { callWS: async (m) => {
        asked.push(m);
        if (m.type === 'vigie/card/town_places') return { fields: ['id', 'name', 'lat', 'lon', 'kind'], places: i.places || [], count: 0, retry_s: null };
        if (m.type === 'vigie/card/towns') return { attribution: 'Points', retry_s: 300, paused: false, towns: m.at.map(([lat, lon]) => ({ lat, lon, weather: i.weather, now: null })) };
        if (i.refuse) throw { code: i.refuse };
        const cells = [...new Map(i.features.map((f) => [cellKey(townCell(f.lat, f.lon)), townCell(f.lat, f.lon)])).values()].filter(([lat]) => lat < (i.north ?? 90));
        return { tag: 'one', fields: i.fields, rows: m.tag === 'one' ? null : cells.map((cell) => [...cell, ...i.row]), attribution: 'Résumé', retry_s: 300 };
      } } });
    card._mapC = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
    return card;
  };
  const card = cardOf(i.entry), settle = async () => { for (let k = 0; k < 40; k++) await null; };
  setTimeout = () => 0; // what fades is taken away later
  const seen = () => box.seen().map((k) => k.id), inside = (id) => { const [lat, lon] = id.split('@')[1].split(',').map(Number), p = project([lon, lat]); return p.x > 80 && p.x < W - 80 && p.y > 60 && p.y < H - 20; };
  // A gesture, frame by frame, then the map at rest.
  const go = async (lat, lon, zoom, each = () => {}) => {
    const from = { ...at }; moving = true;
    for (let k = 1; k <= 30; k++) { const s = k / 30; look(from.lat + (lat - from.lat) * s, from.lon + (lon - from.lon) * s, from.zoom + (zoom - from.zoom) * s); card._mapTownsMove(); each(); }
    moving = false; look(lat, lon, zoom); card._mapTowns(); await settle(); each();
  };
"""


def steady(script: str, entry: str, **more: Any) -> Any:
    """Another ``entry`` each time a test needs one: what is read is kept for every card of the page."""
    fields, row = list(EVERYWHERE_FIELDS), [ROW[name] for name in EVERYWHERE_FIELDS[2:]]
    return run(MAP + script, {"features": country(), "weather": WEATHER["43.50,-1.55"], "entry": entry, "fields": fields, "row": row, **more})


def test_a_map_that_moves_takes_no_town_away_and_does_not_make_one_again() -> None:
    out = steady("""
      card._mapTowns(); await settle();
      const first = seen(), els = new Map(box.kids.map((k) => [k.id, k])), lost = new Set(), again = new Set();
      let before = first;
      const watch = () => { const now = new Set(seen()); for (const id of before) if (!now.has(id) && inside(id)) lost.add(id); before = [...now];
        for (const k of box.kids) { if (k.classes.has('out')) continue; if (els.has(k.id) && els.get(k.id) !== k && !els.get(k.id).classes.has('out')) again.add(k.id); els.set(k.id, k); } };
      for (const [lat, lon] of [[45, 1.6], [45.8, 1.6], [45.8, .4], [44.4, 1], [45, 1]]) await go(lat, lon, 7, watch);
      return { first, last: seen(), lost: [...lost], again: [...again] };
    """, "pan")  # fmt: skip
    assert len(out["first"]) > 8 and out["lost"] == [] and out["again"] == []
    assert sorted(out["last"]) == sorted(out["first"])  # the same view shows the same towns, whatever was seen between


def test_a_map_that_comes_closer_only_adds_towns_and_one_that_goes_away_takes_each_once() -> None:
    out = steady("""
      card._mapTowns(); await settle();
      const first = seen(), lost = new Set(), blinks = new Set(), gone = new Set();
      let before = first;
      const closer = () => { const now = new Set(seen()); for (const id of before) if (!now.has(id) && inside(id)) lost.add(id); before = [...now]; };
      await go(45, 1, 8, closer); await go(45, 1, 9.3, closer); const close = seen();
      before = close;
      const away = () => { const now = new Set(seen()); for (const id of before) if (!now.has(id)) gone.add(id); for (const id of now) if (gone.has(id)) blinks.add(id); before = [...now]; };
      await go(45, 1, 8, away); await go(45, 1, 7, away); const same = seen(); await go(45, 1, 5.5, away);
      return { first, close, back: same, wide: seen(), lost: [...lost], blinks: [...blinks] };
    """, "zoom")  # fmt: skip
    assert out["lost"] == [] and out["blinks"] == []
    assert sorted(out["back"]) == sorted(out["first"]) and any(t.startswith("village") for t in out["close"])
    assert out["wide"] and all(t.startswith("city") for t in out["wide"])


def test_no_two_pills_touch_at_any_zoom_and_none_hangs_on_the_view() -> None:
    out = steady("""
      const at0 = (lat, lon) => { look(lat, lon, 7); const list = i.features.map((f, n) => { const p = project([f.lon, f.lat]), cls = f.p.class; return { id: f.p.name, x: p.x, y: p.y, w: 62 + (n % 5) * 20, h: 44, from: TOWN_FROM_ZOOM[cls], order: TOWN_ORDER[cls] * 100 + f.p.rank, kind: n % 40 ? undefined : 'beach' }; });
        return townZooms(list.sort((a, b) => (a.kind ? 1 : 0) - (b.kind ? 1 : 0) || a.order - b.order), 7); };
      const list = at0(45, 1), other = new Map(at0(42.5, 4).map((t) => [t.id, t.minz])), over = [], counts = [];
      for (let z = 5; z <= 14; z += .25) {
        const drawn = list.filter((t) => townFits(t, z)), k = 2 ** (z - 7); counts.push(drawn.length);
        for (const a of drawn) for (const b of drawn) if (a.nth < b.nth && boxesTouch(pillBox(a.x * k, a.y * k, a.w, a.h), pillBox(b.x * k, b.y * k, b.w, b.h))) over.push([z, a.id, b.id]);
      }
      return { over, counts, moved: list.filter((t) => Math.abs((other.get(t.id) === t.minz ? 0 : other.get(t.id) - t.minz)) > .021).length, all: list.length };
    """, "rule")  # fmt: skip
    assert out["over"] == [] and out["all"] == 900
    assert out["counts"] == sorted(out["counts"]) and out["counts"][-1] > 700  # a beach that waits for its room apart
    assert out["moved"] == 0


def test_a_beach_a_town_hides_takes_no_room_from_the_next_beach() -> None:
    out = steady("""
      const pill = (id, y, from, kind) => ({ id, x: 0, y, w: 100, h: 44, from, order: 1, kind });
      // The first beach is alone until the town's name comes, at 10: the second one is then clear of both. The last one would have
      // its room for a moment only, before the name of a town: it waits.
      const list = townZooms([pill('town', 0, 10), pill('late', 960, 9.3), pill('first', 30, 9, 'beach'), pill('second', 60, 9, 'beach'), pill('brief', 1000, 9, 'beach')], 10).filter((t) => t.y < 100 || t.kind);
      return { seen: [9.5, 10, 10.6, 10.7].map((z) => list.filter((t) => townFits(t, z)).map((t) => t.id)), soon: [9.5, 10, 10.6, 10.7].map((z) => list.filter((t) => townSoon(t, z)).map((t) => t.id)) };
    """, "hidden")  # fmt: skip
    assert out["seen"] == [["first"], ["town", "second"], ["town", "second", "brief"], ["town", "first", "second", "brief"]]
    # The weather of the one hidden is asked when it is about to come back: its pill may be narrower than the room kept for it.
    assert out["soon"] == [["second"], ["brief"], ["first"], []]


def test_a_name_first_then_its_weather_in_the_same_pill() -> None:
    out = steady("""
      card._mapTowns(); const names = box.seen().map((k) => k.innerHTML), els = box.seen();
      await settle(); const read = box.seen();
      return { names, read: read.map((k) => k.innerHTML), same: els.every((k) => read.includes(k)), fresh: els.every((k) => k.classes.has('fresh')), count: [els.length, read.length] };
    """, "name")  # fmt: skip
    assert out["names"] and all(h.startswith('<span class="tpl none"></span><span class="nm">') for h in out["names"])
    assert all(">12°</b>" in h for h in out["read"]) and out["same"] is True and out["fresh"] is True


def test_the_whole_summary_is_asked_once_for_every_card_then_with_its_tag() -> None:
    out = steady("""
      const two = cardOf(i.entry); card._mapTowns(); two._mapTowns(); await settle();
      await go(45.8, 2, 7); await go(44, 0, 7); await go(44, 0, 8);
      const read = box.seen().every((k) => k.innerHTML.includes('12°')), n = asked.length, types = asked.map((m) => m.type), credit = card._pillsCredit(true);
      __now += 301 * 1000; card._fetchTownsNow(); await settle();
      const later = asked.slice(n), still = box.seen().every((k) => k.innerHTML.includes('12°'));
      card._townMoment = 1; card._mapTownsLayout(); await settle();
      return { read, types: types.filter((t) => t !== 'vigie/card/town_places'), credit, later, still, other: asked.slice(n + 1).map((m) => [m.type, !!m.now]), points: card._pillsCredit(true) };
    """, "once")  # fmt: skip
    assert out["types"] == ["vigie/card/towns_now"] and out["read"] is True  # the towns the map comes to have their weather at once
    assert out["later"] == [{"type": "vigie/card/towns_now", "entry_id": "once", "tag": "one"}] and out["still"] is True  # its rows held: none given again
    assert out["other"] == [["vigie/card/towns", False]]  # another moment: the forecasts of the towns drawn
    assert out["credit"] == "Résumé" and out["points"] == "Points"


def test_a_town_out_of_the_summary_is_asked_on_its_own_and_an_older_integration_as_before() -> None:
    script = """
      card._mapTowns(); await settle();
      const cells = asked.filter((m) => m.type === 'vigie/card/towns').flatMap((m) => m.at), drawn = box.seen().length;
      return { types: asked.map((m) => m.type).filter((t) => t !== 'vigie/card/town_places'), cells, drawn, all: box.seen().every((k) => k.innerHTML.includes('°</b>')) };
    """
    some = steady(script, "some", north=45)
    assert some["types"] == ["vigie/card/towns_now", "vigie/card/towns"] and some["all"] is True
    assert 0 < len(some["cells"]) < some["drawn"] and all(lat >= 45 for lat, _ in some["cells"])
    old = steady(script, "old", refuse="unknown_command")
    assert old["types"] == ["vigie/card/towns_now", "vigie/card/towns"] and old["all"] is True
    assert old["drawn"] <= len(old["cells"]) <= 40  # those about to have their room too: one question is enough


def test_a_wide_card_asks_for_all_its_towns_a_question_after_the_other() -> None:
    out = steady("""
      W = 1800; H = 900; box.clientWidth = W; box.clientHeight = H; card._mapTowns(); await settle();
      const asks = asked.filter((m) => m.type === 'vigie/card/towns').map((m) => m.at.length), drawn = box.seen().length;
      card._mapTownsLayout(); await settle();
      return { asks, drawn, read: box.seen().filter((k) => k.innerHTML.includes('°</b>')).length, more: asked.filter((m) => m.type === 'vigie/card/towns').length - asks.length };
    """, "wide", refuse="unknown_command")  # fmt: skip
    assert out["drawn"] > 40 and out["read"] == out["drawn"]
    assert max(out["asks"]) == 40 and len(out["asks"]) == 2 and out["more"] == 0


@pytest.mark.parametrize("late", [False, True])
def test_the_towns_the_pace_of_the_integration_left_without_weather_are_the_ones_asked_again(late: bool) -> None:
    """The questions past the pace of the integration (one every 6 s once its burst is used, ``EACH_S``) come back without weather. A very wide card has three
    of them; ``late``: the first one too, as when the map had moved just before. Every town has its weather a few seconds later."""
    out = steady("""
      const real = Date.now, timers = []; let clock = real(), last = i.late ? clock - 1000 : 0; Date.now = () => clock;
      setTimeout = (f, ms) => { if (ms >= 1000) timers.push([f, clock + ms]); return timers.length; };
      const send = card._hass.callWS;
      card._hass.callWS = async (m) => { const a = await send(m); if (m.type !== 'vigie/card/towns') return a;
        const early = clock - last < 6000; if (!early) last = clock;
        return early ? { ...a, retry_s: 6, towns: a.towns.map((t) => ({ ...t, weather: null })) } : a; };
      const read = () => box.seen().filter((k) => k.innerHTML.includes('°</b>')).length;
      globalThis.document = { ...globalThis.document, hidden: false }; card.isConnected = true; card._mapLayersDrawn = () => ({ towns: true });
      W = 2600; H = 1200; box.clientWidth = W; box.clientHeight = H; card._mapTowns(); await settle();
      const first = read(), drawn = box.seen().length;
      for (let s = 1; s <= 35; s++) { clock += 1000; // its timers, and its own round of 5 s (`_idle`)
        for (const [f] of timers.splice(0).filter((t) => (t[1] <= clock ? true : (timers.push(t), false)))) f();
        if (s % 5 === 0 && clock >= (card._townsNextAt || Infinity)) card._fetchTowns(true);
        await settle(); }
      Date.now = real;
      return { first, drawn, last: box.seen().length, read: read(), asks: asked.filter((m) => m.type === 'vigie/card/towns').length };
    """, f"pace-{late}", refuse="unknown_command", late=late)  # fmt: skip
    assert out["drawn"] > 80 and (out["first"] == 0 if late else 0 < out["first"] <= 40)
    assert out["read"] == out["last"] >= out["drawn"] and out["asks"] < 14


def test_a_beach_never_takes_the_place_of_a_town_and_waits_for_the_background() -> None:
    beach = ["beach-x", "Plage", 45.0, 1.0, "beach"]
    out = steady("""
      i.places = [i.beach]; i.features.push({ p: { class: 'village', name: 'Bourg', rank: 1 }, lat: 45.001, lon: 1.001 });
      all.push({ properties: { class: 'village', name: 'Bourg', rank: 1 }, geometry: { type: 'Point', coordinates: [1.001, 45.001] } });
      look(45, 1, 12); loaded = false; card._mapTowns(); await settle(); const waiting = seen();
      loaded = true; card._mapTowns(); await settle();
      return { waiting, seen: seen() };
    """, "beach", beach=beach)  # fmt: skip
    assert out["waiting"] == [] and "Bourg@45.001,1.001" in out["seen"] and "beach-x" not in out["seen"]  # vie-privee-ok


def test_a_map_too_wide_to_know_every_town_keeps_those_in_view_until_the_wider_tile_is_read() -> None:
    """A tile of the background names fewer towns the wider it is: one drawn waits for the wider one before it goes."""
    out = steady("""
      const close = [{ properties: { class: 'town', name: 'Seule', rank: 9 }, tile: { z: 8, x: 128, y: 91 }, geometry: { type: 'Point', coordinates: [1, 45] } }];
      let tiles = close; map.querySourceFeatures = () => tiles;
      look(45, 1, 8); card._mapTowns(); await settle(); const first = seen();
      loaded = false; moving = true; look(45, 1, 7.4); card._mapTownsMove(); const waits = seen();
      tiles = [...close, { ...close[0], properties: { class: 'city', name: 'Autre', rank: 1 }, tile: { z: 7, x: 64, y: 46 }, geometry: { type: 'Point', coordinates: [1.4, 45.2] } }];
      loaded = true; card._mapTowns();
      return { first, waits, key: tileKey(7, 45, 1), then: seen() };
    """, "wide", features=[])  # fmt: skip
    assert out["first"] == ["Seule@45.000,1.000"] and out["waits"] == out["first"]  # vie-privee-ok
    assert out["key"] == "7/64/46" and out["then"] == ["Autre@45.200,1.400"]  # the wider tile read, without the first town, vie-privee-ok


def test_a_pill_moved_in_by_a_side_never_hides_one_that_is_whole() -> None:
    out = steady("""
      i.row[i.fields.indexOf('rain_3h_mm') - 2] = 5;             // wet: pills of 98 px, 115 px apart, the first one moved in by 35
      look(45, 1, 8); const at0 = (x) => { const y = my(45); return ((x - W / 2 + mx(1)) / world()) * 360 - 180; };
      const near = [['Au bord', 430, 1], ['Entière', 315, 2]].map(([name, x, rank]) => ({ properties: { class: 'town', name, rank }, geometry: { type: 'Point', coordinates: [at0(x), 45] } }));
      i.features = near.map((f) => ({ lon: f.geometry.coordinates[0], lat: 45 })); all.push(...near);
      card._mapTowns(); await settle();
      return Object.fromEntries(box.kids.map((k) => [k.id.split('@')[0], k.classes.has('veil')]));
    """, "side", features=[])
    assert out == {"Au bord": True, "Entière": False}


def test_the_arrow_of_the_tide_turns_at_the_high_water_not_at_the_next_hour() -> None:
    out = steady(r"""
      const pins = { clientWidth: W, clientHeight: H, innerHTML: '' }, now = 1798531320, spot = { id: 's', name: 'Plage de la Piste', lat: 45, lon: 1 };
      Object.assign(card, { _mapBox: { querySelector: (s) => (s === '.carte-pins' ? pins : null) }, _mapData: { spots: [spot] }, _shown: new Set(['s']), _glTheme: 'dark' });
      card._mapC.now = now; look(45, 1, 9);
      return [now + 60, now, now - 43 * 60, null].map((tide_turns_utc) => {
        spot.now = { tide_trend: 'rising', tide_turns_utc }; card._mapPinsLayout();
        return ['rising', 'falling'].filter((way) => pins.innerHTML.includes(MAP_TIDE[way]));
      });
    """, "tide")  # fmt: skip
    assert out == [["rising"], ["falling"], ["falling"], ["rising"]]


def test_the_pin_of_a_spot_stops_at_the_side_of_the_map_and_is_not_thrown_over_the_towns() -> None:
    out = steady(r"""
      const pins = { clientWidth: W, clientHeight: H, innerHTML: '' }, spot = { id: 's', name: 'Plage de la Piste', lat: 45, lon: 1 };
      Object.assign(card, { _mapBox: { querySelector: (s) => (s === '.carte-pins' ? pins : null) }, _mapData: { spots: [spot] }, _shown: new Set(['s']), _glTheme: 'dark' });
      return [0, .4, .7, 2].map((lon) => { look(45, 1 + lon * .5, 9); card._mapPinsLayout(); return { x: project([1, 45]).x, box: card._pinBoxes[0] || null, drawn: pins.innerHTML.match(/right:(-?\d+)px/)?.[1] }; });
    """, "pin")  # fmt: skip
    first, *rest = out
    width = first["box"][2] - first["box"][0]
    assert first["box"][2] == pytest.approx(first["x"] - 9, abs=1)  # to the left of its point
    for pin in rest:
        if pin["box"] is None:
            continue
        assert pin["box"][0] == pytest.approx(max(4, pin["x"] - 9 - width), abs=1) and int(pin["drawn"]) == pytest.approx(446 - pin["box"][2], abs=1)
    assert any(pin["box"] and pin["box"][0] == pytest.approx(4, abs=1) for pin in rest)


def test_a_forecast_read_hours_ago_is_no_longer_drawn_whether_the_integration_answers_or_not() -> None:
    """The API down, the map left open: past 3 hours the integration gives no weather, and the card kept the one it had without an end."""
    out = steady("""
      const key = card._mapKey(), t = i.features[0], cell = townCell(t.lat, t.lon), k = cellKey(cell), t0 = Date.now(), HOUR = 3600e3;
      const give = (h, more) => keepTowns(key, [{ lat: cell[0], lon: cell[1], weather: null, now: null, ...more }], t0 + h * HOUR, true, 60);
      const shown = (h, kind = 'now') => !!townAt(townsKept.get(`${key}|${k}`), null, { kind, day: 0 }, Math.floor((t0 + h * HOUR) / 1000), t0 + h * HOUR, t);
      give(0, { weather: i.weather });
      const silent = [shown(0), shown(2.9), shown(3.1)]; // Home Assistant does not answer: nothing is kept again
      give(2.9, {}); const held = shown(2.9);
      give(3.1, {}); const past = [shown(3.1), !!townsKept.get(`${key}|${k}`).weather];
      give(4, { weather: i.weather }); const again = townsStaleAt(key, [k], t0 + 4 * HOUR) - (t0 + 4 * HOUR);
      return { silent, held, past, again };
    """, "too-old")  # fmt: skip
    assert out == {"silent": [True, True, False], "held": True, "past": [False, False], "again": 3 * 3600 * 1000 + 1}  # drawn again without it at 3 hours


def test_a_sheet_and_the_list_of_the_places_show_no_weather_their_pill_no_longer_shows() -> None:
    out = run(
        "const H = 3600 * 1000, k = 'sheet|1,1'; townsKept.set(k, { at: 5 * H, readAt: 2 * H, weather: { current: { temp_c: 14.6 } }, until: 0 });"
        " return [4.9, 5.1].map((h) => keptWeather(k, h * H)).map((w) => pointTemp(w)).concat(keptWeather('sheet|2,2', 0));",
        {},
    )
    assert out == [14.6, None, None]
