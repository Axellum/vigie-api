"""The star of a place of the card: the same in every sheet and every page, filled when the place is kept, a second press takes it
away. A surf spot goes to the beaches of the Sea page, a station to those of the Mountain page, anything else to the places; the
lists of the places show the three.

The card runs in Node outside a browser, over a Home Assistant that keeps the lists it is given; the presses on the screen are
tried in a real Home Assistant."""

from __future__ import annotations

import shutil
from typing import Any

import pytest

from .test_card_kept_lists import CARD, CHAMONIX
from .test_card_season import text
from .test_card_towns import BIARRITZ, run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SPOTS = [
    {"id": "s-nord", "name": "Plage du Nord", "lat": 43.7, "lon": -1.44},
    {"id": "s-sud", "name": "Plage Sud", "lat": 43.65, "lon": -1.45},
]
DAX = {"kind": "town", "id": "town:dax", "extra": {"town": {"name": "Dax", "lat": 43.71, "lon": -1.05}}}
NORD = {"kind": "town", "id": "b1", "extra": {"town": {"name": "la Plage Nord", "lat": 43.701, "lon": -1.44, "kind": "beach"}}}
LAKE = {"kind": "town", "id": "b2", "extra": {"town": {"name": "Plage du Lac", "lat": 44.5, "lon": -1.1, "kind": "beach"}}}
SKI = {"kind": "town", "id": "ski-x", "extra": {"town": {"name": "Iraty", "lat": 43.02, "lon": -1.36, "kind": "ski_area"}}}

STAR = CARD + r"""
const kept = { places: i.places || [], spots: i.spotsKept || [], stations: i.stations ?? null }, writes = [];
answers['vigie/card/saved_places/subscribe'] = { entry_id: 'e2', places: kept.places };
answers['vigie/card/favorites/subscribe'] = { entry_id: 'e2', spots: kept.spots };
answers['vigie/card/stations/subscribe'] = { entry_id: 'e2', stations: kept.stations };
let refuse = false;
const others = hass.callWS;
hass.callWS = async (m) => {
  const list = m.type.match(/^vigie\/card\/(saved_places|favorites|stations)\/set$/);
  if (!list) return others(m);
  if (refuse) throw { code: 'unknown_error' };
  const key = { saved_places: 'places', favorites: 'spots', stations: 'stations' }[list[1]];
  writes.push([key, m.entry_id]); kept[key] = m[key];
  return { entry_id: 'e2', [key]: m[key] };
};
const card = newCard(i.config || {}); await tick();
card._mapData = { spots: i.spots || [] }; card._fetchTown = () => {}; card._fetchPlaceSheet = () => {}; card._fetchMine = () => {};
card._page = 'map';
const open = (s) => { card._mapSel = { kind: s.kind, id: s.id, ...s.extra }; };
const press = async () => { await card._starToggle(card._starred(), card._mapSel?.kind === 'mine' ? card._mapSel.id : null); await tick(); };
const names = () => kept.places.map((p) => p.name);
"""


def star(script: str, **given: Any) -> Any:
    return run(STAR + script, {"answers": {}, **given})


@pytest.mark.parametrize(("place", "icon"), [(DAX, "pin"), (LAKE, "waves"), (SKI, "mountain")])
def test_one_press_keeps_a_place_with_its_name_a_second_takes_it_away_a_third_brings_it_back(place: dict[str, Any], icon: str) -> None:
    out = star("""
      open(i.place); const before = card._starOf(card._starred()); await press();
      const first = kept.places[0], sheet = card._mapSel.kind, on = sheet === 'mine';
      await press(); const gone = names(), empty = { ...card._mapSel.point };
      await press(); return { before, first, on, gone, empty, back: kept.places[0], writes: writes.length };
    """, place=place)  # fmt: skip
    name = place["extra"]["town"]["name"]
    assert out["before"] == {"on": False} and out["on"] is True
    assert (out["first"]["name"], out["first"]["icon"]) == (name, icon)  # no form to fill
    assert out["gone"] == [] and out["empty"]["name"] == name  # the sheet stays, its star empty
    assert out["back"] == out["first"] and out["writes"] == 3


def test_a_place_taken_away_by_mistake_comes_back_at_its_rank_with_its_name() -> None:
    places = [{"id": n, "name": n, "lat": 44 + k, "lon": 1, "icon": "fish"} for k, n in enumerate(["A", "Mon coin", "C"])]
    out = star("open({ kind: 'mine', id: 'Mon coin' }); await press(); const gone = names(); await press(); return { gone, back: kept.places };", places=places)
    assert out["gone"] == ["A", "C"] and out["back"] == places


def test_the_same_beach_has_one_star_that_of_the_surf_spot() -> None:
    out = star("""
      open(i.nord); const twin = card._starOf(card._starred()); open(i.lake); const alone = card._starOf(card._starred());
      card._config._pages = ['home', 'map']; open(i.nord); const noSea = card._starOf(card._starred());
      return { twin, alone, noSea };
    """, spots=SPOTS, nord=NORD, lake=LAKE)  # fmt: skip
    assert out == {"twin": {"twin": "s-nord"}, "alone": {"on": False}, "noSea": {"on": False}}
    # kept as a place before: its star is full, and takes that place away
    was = {"id": "p", "name": "la Plage Nord", "lat": 43.701, "lon": -1.44, "icon": "waves"}
    out = star("open(i.nord); const on = card._starOf(card._starred()); await press(); return { on, names: names() };", spots=SPOTS, nord=NORD, places=[was])
    assert out == {"on": {"on": True}, "names": []}


def test_a_refused_write_changes_nothing_and_is_said() -> None:
    place = {"id": "p", "name": "Dax", "lat": 43.71, "lon": -1.05, "icon": "pin"}
    out = star("refuse = true; open({ kind: 'mine', id: 'p' }); await press(); return [card._mapSel.kind, card._mapSel.id, card._saved.length, card._savedError];", places=[place])
    assert out == ["mine", "p", 1, "unknown_error"]
    out = star("refuse = true; open(i.dax); await press(); return [card._mapSel.kind, card._saved.length, card._savedError];", dax=DAX)
    assert out == ["town", 0, "unknown_error"]


def test_two_quick_presses_do_one_thing_and_twenty_places_are_the_most() -> None:
    assert star("open(i.dax); const t = card._starred(); await Promise.all([card._starToggle(t), card._starToggle(t)]); return names();", dax=DAX) == ["Dax"]
    full = [{"id": f"p{k}", "name": f"P{k}", "lat": 40 + k, "lon": 10, "icon": "pin"} for k in range(20)]
    out = star("""
      open(i.dax); await press();
      const c = makeContext('fr', true, 420, { point: null }, { _pages: PAGE_IDS }); c.savedReady = true; c.saved = card._saved;
      return { n: kept.places.length, writes: writes.length, row: starRow(c, { on: false }), kept: starRow(c, { on: true }) };
    """, dax=DAX, places=full)  # fmt: skip
    assert out["n"] == 20 and out["writes"] == 0
    assert "20 lieux au plus" in text(out["row"]) and " disabled" in out["row"] and " disabled" not in out["kept"]


@pytest.mark.parametrize(("lang", "words"), [("fr", ["Garder", "Gardé"]), ("en", ["Keep", "Kept"])])
def test_every_sheet_has_the_star_first_in_its_last_row(lang: str, words: list[str]) -> None:
    out = run("""
      const c = makeContext(i.lang, true, 420, { point: null }, { _pages: PAGE_IDS, _kept: [] }); c.savedReady = c.keptReady = true; c.saved = [];
      const town = (kind, star) => mapTownSheet(c, { id: 'x', name: 'Ici', lat: 43.5, lon: -1.5, kind, weather: i.weather, star });
      return { town: town(null, { on: false }), beach: town('beach', { on: true }), ski: town('ski_area', { on: false }), twin: town('beach', { twin: 's' }),
        bathing: mapPlaceSheet(c, { id: 'b', name: 'Ici', type: 'bathing', lat: 43.5, lon: -1.5, star: { on: false } }),
        point: mapPointSheet(c, { lat: 43.5, lon: -1.5, savedReady: true, savedCount: 0 }),
        removed: mapPointSheet(c, { lat: 43.5, lon: -1.5, name: 'Mon coin', icon: 'fish', savedReady: true, savedCount: 0 }),
        old: town(null, null) };
    """, {"lang": lang, "weather": BIARRITZ})  # fmt: skip
    old = out.pop("old")
    assert "<svg" in old and 'class="keep' not in old  # an integration without the places
    for name, html in out.items():
        row = html[html.rindex('<div class="acts">') :]
        assert row.startswith('<div class="acts"><button class="keep'), name
        assert html.count('class="keep') == 1, name
        assert f"<span>{words[name == 'beach']}</span>" in row, name
    assert 'data-keep="s"' in out["twin"] and "data-mine-name" in out["point"] and "Mon coin" in text(out["removed"])


def test_a_mountain_kept_is_a_tab_of_the_mountain_page_and_its_star_there_takes_it_away() -> None:
    chalet = {"id": "p", "name": "Chalet", "lat": 43.05, "lon": -1.4, "icon": "mountain"}
    far = {"id": "q", "name": "Loin", "lat": 47, "lon": 1, "icon": "mountain"}
    out = star("""
      card._placeMarks = new Map([[`${ownMarkKey(i.places[0])}|ski_area`, { list: [{ id: 'ski-x', name: 'Iraty', kind: 'ski_area', lat: 43.02, lon: -1.36 }] }]]);
      card._applyMountains(); const tabs = stationsOf(card._config).map((s) => [s.name, s.latitude, s.ski_area || null]);
      card._page = 'mountain'; card._station = 1; card._stationStar(); await tick(); await tick();
      const after = stationsOf(card._config).map((s) => [s.name, !!s.temp]), left = names(), shown = card._station, stations = kept.stations;
      card._stationStar(); await tick(); await tick();
      return { tabs, after, left, shown, stations, back: names() };
    """, places=[chalet, far], stations=[CHAMONIX])  # fmt: skip
    assert out["tabs"] == [["Chamonix", 45.92, None], ["Chalet", 43.02, "ski-x"]]  # the one far from any ski area stays a place
    assert out["after"] == [["Chamonix", False], ["Chalet", True]] and out["shown"] == 1 and out["left"] == ["Loin"]
    assert out["stations"] == [CHAMONIX]  # the user's own stations are not written
    assert out["back"] == ["Chalet", "Loin"]


def test_a_station_of_the_configuration_taken_away_comes_back_as_it_was() -> None:
    stations = [CHAMONIX, {"name": "Iraty", "latitude": 43.02, "longitude": -1.36, "ski_area": "ski-x", "top_m": 1500}]
    out = star("""
      card._page = 'mountain'; card._station = 1; card._stationStar(); await tick(); await tick();
      const left = kept.stations, S = card._stationNow();
      open(i.ski); const sheet = card._starOf(card._starred());
      card._mapSel = null; card._stationStar(); await tick(); await tick();
      return { left, shown: [S.name, S.top_m, !!S.temp], sheet, back: kept.stations, on: (open(i.ski), card._starOf(card._starred())) };
    """, config={"stations": stations}, ski=SKI)  # fmt: skip
    assert out["left"] == [CHAMONIX] and out["shown"] == ["Iraty", 1500, True] and out["sheet"] == {"on": False}
    assert out["back"] == stations and out["on"] == {"on": True}


def test_the_lists_show_the_beaches_and_the_stations_too_and_each_opens_its_page() -> None:
    out = run("""
      const c = makeContext('fr', true, 420, { title: 'Vigie Biarritz' }, { _pages: PAGE_IDS }); c.homeName = 'Biarritz'; c.homePlace = { name: 'Biarritz', temp: 14 };
      c.saved = [{ id: 'd', name: 'Dax', lat: 43.7, lon: -1, icon: 'pin' }]; c.keptBeaches = [{ id: 's-nord', name: 'Plage du Nord' }]; c.keptStations = [{ at: 0, name: 'Chamonix' }];
      return { panel: placesPanel(c), menu: atMenu(c) };
    """, {})  # fmt: skip
    for html in out.values():
        words = text(html)
        assert words.index("Dax") < words.index("Plage du Nord") < words.index("Chamonix")
        assert "beach:s-nord" in html and "station:0" in html
    out = star("""
      const at = []; card._showAt = (p) => { at.push(p); card._at = null; }; card._mapOpenSea = (id) => at.push(id); card._fetchMountain = () => {};
      card._at = { name: 'Dax' }; card._keptGo('beach:s-nord'); card._keptGo('station:0'); return { at, page: card._page, station: card._station };
    """, stations=[CHAMONIX])  # fmt: skip
    assert out == {"at": [None, "s-nord"], "page": "mountain", "station": 0}


def test_the_head_has_the_star_of_the_place_shown_never_of_the_one_of_home_assistant() -> None:
    out = run("""
      const head = (at) => { const c = makeContext('fr', true, 420, { title: 'Vigie Biarritz' }, { _pages: PAGE_IDS, _at: at, name: at?.name }); c.atMenuOn = true; c.atStar = !!at; c.saved = []; return header(c).name; };
      return [head(null), head({ id: null, name: 'Dax', lat: 1, lon: 1 }), head({ id: 'd', name: 'Dax', lat: 1, lon: 1, icon: 'pin' })];
    """, {})  # fmt: skip
    assert "bstar" not in out[0] and 'data-at-star aria-pressed="false"' in out[1] and 'data-at-star aria-pressed="true"' in out[2]
    out = star("""
      card._at = { id: null, name: 'Dax', lat: 43.71, lon: -1.05, icon: 'pin' }; card._atStar(); await tick(); const on = [card._at.id === kept.places[0].id, names()];
      card._atStar(); await tick(); return { on, off: [card._at.id, card._at.name, names()] };
    """)
    assert out == {"on": [True, ["Dax"]], "off": [None, "Dax", []]}


def test_a_station_typed_by_hand_is_the_ski_area_its_page_reads() -> None:
    """One star for both: the station of the configuration has no ski area of its own, its answer says which one it took."""
    typed = {"name": "Mon coin", "latitude": 43.05, "longitude": -1.36}
    out = star("""
      open(i.ski); const before = card._starOf(card._starred());
      answers['vigie/card/mountain'] = { area: { id: 'ski-x', name: 'Iraty' }, top_m: 1500, base_m: 1200, top: null, base: null, snow: null };
      card._station = 0; await card._fetchMountain(); await tick(); return [before, card._starOf(card._starred())];
    """, config={"stations": [typed]}, ski=SKI)  # fmt: skip
    assert out == [{"on": False}, {"on": True}]
