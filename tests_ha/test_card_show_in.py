"""Where a beach or a mountain kept is shown: the menu of the head, on the home page, the page of its kind (Sea, Mountain), or both.
One mechanism for the two, chosen in the sheet, both at first, six at most on a page. The card runs in Node, as for the stars."""

from __future__ import annotations

import shutil
from typing import Any

import pytest

from .conftest import POINT, TIDES, recorded
from .test_card_kept_lists import CHAMONIX
from .test_card_season import text
from .test_card_star import LAKE, NORD, SPOTS, STAR
from .test_card_towns import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

# The integration that keeps where each is shown: what is not said again stays, "both" is not written.
SHOW = STAR + r"""
let shown = { ...(i.shown || {}) };
const told = (raw, was) => { const show = raw.show ?? was?.show, { show: _, ...rest } = raw; return show === 'home' || show === 'page' ? { ...rest, show } : rest; };
const before = hass.callWS, sent = [];
hass.callWS = async (m) => {
  if (m.type.endsWith('/set')) sent.push(m);
  if (m.type === 'vigie/card/data_at') return i.at;
  const was = { places: kept.places, stations: kept.stations || [] };
  const out = await before(m);
  if (out?.spots) { shown = Object.fromEntries(Object.entries({ ...shown, ...m.show }).filter(([k, v]) => m.spots.includes(k) && v !== 'both')); out.show = shown; }
  if (m.places) out.places = kept.places = m.places.map((p) => told(p, was.places.find((x) => x.id === p.id)));
  if (m.stations) out.stations = kept.stations = m.stations.map((s) => told(s, was.stations.find((x) => x.latitude === s.latitude)));
  return out;
};
if (!i.old) card._applyKept(kept.spots, shown);
card._applySaved(kept.places);
const target = () => card._whereOf(card._sheetKept());
const where = () => { const w = target(); return w && [w.kind, w.home, w.page, w.full]; };
const sea = () => seaKept(card._config).map((t) => t.id), mountain = () => stationsOf(card._config).map((s) => s.name);
const spotName = (id) => i.spots.find((s) => s.id === id)?.name || id;
const menu = () => [...savedOf(card._saved).filter((p) => !card._awayOf(p.show, { place: p.id })).map((p) => p.name),
  ...keptOf(card._config).filter((id) => !card._awayOf(card._keptShow?.[id], { spot: id })).map(spotName),
  ...card._ownStations().filter((x, k) => !card._awayOf(x.show, { station: k })).map((x) => x.name)];
const drawn = () => { const c = makeContext('fr', true, 420, { point: null }, card._config); c.savedReady = true; c.saved = card._saved; return c; };
const touch = async (which) => { await card._showIn(which); await tick(); return [where(), sea(), mountain(), menu()]; };
"""


def show(script: str, **given: Any) -> Any:
    return run(SHOW + script, {"answers": {}, "spots": SPOTS, **given})


def beach(n: int, **more: Any) -> dict[str, Any]:
    return {"id": f"p{n}", "name": f"Plage {n}", "lat": 44.0 + n / 10, "lon": -1.2, "icon": "waves", **more}


def mountain(n: int, **more: Any) -> dict[str, Any]:
    return {"id": f"m{n}", "name": f"Mont {n}", "lat": 45.0 + n / 5, "lon": 6.5, "icon": "mountain", **more}


AREAS = """
card._placeMarks = new Map(kept.places.filter((p) => p.icon === 'mountain').map((p) => [`${ownMarkKey(p)}|ski_area`, { list: [{ kind: 'ski_area', id: `ski-${p.id}`, name: p.name, lat: p.lat, lon: p.lon }] }]));
card._applyMountains();
"""


def test_a_beach_that_is_no_spot_is_on_the_sea_page_as_soon_as_it_is_kept_and_each_place_is_unticked_alone() -> None:
    out = show("open(i.lake); await press(); const at = [where(), sea().length, menu()]; return { at, home: await touch('home'), last: await touch('page'), both: await touch('home'), page: await touch('page'), sent: sent.map((m) => m.places[0].show ?? null) };", lake=LAKE)
    assert out["at"] == [["sea", True, True, False], 1, ["Plage du Lac"]]  # both at first
    assert out["home"][0] == ["sea", False, True, False] and len(out["home"][1]) == 1 and out["home"][3] == []
    assert out["last"] == out["home"]  # the only one left is not unticked: the star does that
    assert out["both"][0] == ["sea", True, True, False]
    assert out["page"][0] == ["sea", True, False, False] and out["page"][1] == [] and out["page"][3] == ["Plage du Lac"]
    assert out["sent"] == [None, "page", "both", "home"]


def test_a_mountain_has_the_same_choice_as_a_beach() -> None:
    out = show(AREAS + "card._mapSel = { kind: 'mine', id: 'm1' }; return { at: where(), home: await touch('home'), both: await touch('home'), page: await touch('page') };", places=[mountain(1)])
    assert out["at"] == ["mountain", True, True, False]
    assert out["home"] == [["mountain", False, True, False], [], ["Mont 1"], []]
    assert out["both"][0] == ["mountain", True, True, False]
    assert out["page"] == [["mountain", True, False, False], [], [], ["Mont 1"]]


def test_a_surf_spot_and_the_beach_that_is_that_spot_have_one_choice() -> None:
    script = "open(i.sel); return { at: where(), page: await touch('page'), shown, spots: sent.map((m) => m.spots) };"
    for sel in ({"kind": "spot", "id": "s-nord", "extra": {}}, NORD):
        out = show(script, spotsKept=["s-nord", "s-sud"], sel=sel)
        assert out["at"] == ["sea", True, True, False]
        assert out["page"][0] == ["sea", True, False, False] and out["page"][1] == ["s-sud"] and out["page"][3] == ["Plage du Nord", "Plage Sud"]
        assert out["shown"] == {"s-nord": "home"} and out["spots"] == [["s-nord", "s-sud"]]  # nothing taken away


def test_a_station_typed_by_hand_keeps_its_altitudes_and_the_others_their_tabs() -> None:
    other = {"name": "Other", "latitude": 44.0, "longitude": 6.0, "top_m": 2000}
    out = show(
        """card._stationsReady = true; card._applyStations(kept.stations); card._page = 'mountain'; card._station = 1;
        card._sheetKept = () => ({ station: 0 }); const page = await touch('page'), left = card._stationNow().name;
        const own = card._stationTarget(card._stationNow()); card._keptGo('station:0'); const s = card._stationNow();
        return { page, left, target: own, stations: kept.stations, open: [s.name, s.top_m, !!s.temp], on: card._starOf(card._stationTarget(s)), tabs: mountain() };""",
        stations=[CHAMONIX, other],
    )
    assert out["page"][2] == ["Other"] and out["left"] == "Other" and out["target"] == {"station": 1}  # its rank in the list, not in the tabs
    assert out["stations"][0] == {**CHAMONIX, "show": "home"} and out["stations"][1] == other
    # From the menu, the one of the home page only opens in a tab for a while, its star still full.
    assert out["open"] == [CHAMONIX["name"], CHAMONIX["top_m"], True] and out["on"] == {"on": True} and out["tabs"] == ["Other", CHAMONIX["name"]]


def test_the_seventh_is_kept_on_the_home_page_and_its_sheet_says_why() -> None:
    six = [beach(n) for n in range(6)]
    out = show(
        """open(i.lake); await press(); const at = [where(), sea().length, menu().length]; const row = whereRow(drawn(), target());
        const page = await touch('page'); await card._keep('s-nord'); const spot = shown;
        card._mapSel = { kind: 'mine', id: 'p0' }; await touch('page'); open(i.lake); return { at, row, page: page[0], spot, room: await touch('page') };""",
        places=six, lake=LAKE,
    )  # fmt: skip
    assert out["at"] == [["sea", True, False, True], 6, 7]
    assert "La page Mer a déjà ses six plages" in text(out["row"]) and out["row"].count("disabled") == 2  # nothing to untick, no room to tick
    assert out["page"] == ["sea", True, False, True] and out["spot"] == {"s-nord": "home"}
    assert out["room"][0] == ["sea", True, True, False]  # one taken away from the page: there is room
    seven = show(AREAS + "card._mapSel = { kind: 'mine', id: 'm6' }; return [where(), mountain().length, menu().length];", places=[mountain(n) for n in range(7)])
    assert seven == [["mountain", True, False, True], 6, 7]


def test_what_is_of_its_page_only_is_never_lost_when_the_page_has_no_room_for_it() -> None:
    """Shown on the Sea page only, then six spots ticked in the editor come before it: back in the menu."""
    spots = [f"s{n}" for n in range(6)]
    out = show("return [sea(), menu().includes('Plage 1')];", places=[beach(1, show="page")], spotsKept=spots)
    assert out == [spots, True]
    assert show("return menu();", places=[beach(1, show="page")], config={"pages": ["home", "map"]}) == ["Plage 1"]  # a card without that page


def test_an_older_integration_has_no_choice_and_is_sent_nothing_new() -> None:
    out = show("card._keptReady = true; card._mapSel = { kind: 'mine', id: 'p1' }; const at = where(); await card._keep('s-nord'); return { at, sea: sea(), sent };", places=[beach(1)], old=True)
    assert out["at"] is None and out["sea"] == ["s-nord", "place:p1"]
    assert "show" not in out["sent"][0]


def test_the_page_of_a_beach_that_is_no_spot_says_what_is_missing() -> None:
    at = {"point": {**recorded(POINT), "marine": {"wave_height_m": 1.2, "wave_period_s": 9, "sea_surface_temperature_c": 13}}, "tides": recorded(TIDES)}
    script = """card._page = 'sea'; card._config._pages = PAGE_IDS; card._bKey = beachKey(card._config, card._beachNow()); await card._fetchBeach(); const c = drawn(); c.bath = { tab: beachList(c.config, null, null)[0], data: card._beach, ...(i.water || { sea: true, water: null }) }; const html = PAGE_RENDER.sea(c);
        await card._bathStar(); const gone = [kept.places.length, seaTabs(card._config).map((t) => !!t.gone)]; await card._bathStar();
        return { html, gone, back: [kept.places, seaTabs(card._config).map((t) => !!t.gone)] };"""
    out = show(script, places=[beach(1)], at=at)
    words = text(out["html"])
    assert "Plage 1" in words and "n’est pas un spot de surf connu" in words and "1,2 m" in words.replace("\xa0", " ") and "Marée du large" in words
    assert 'data-star-bath aria-pressed="true"' in out["html"]
    assert out["gone"] == [0, [True]]  # its star empty, it stays shown until another page is chosen
    assert out["back"] == [[beach(1)], [False]]
    # On a lake, the sea of the coast beside it is not its own; nor is anything said of it before it is known.
    lake = text(show(script, places=[beach(1)], at=at, water={"sea": False, "water": "excellent"})["html"])
    wait = text(show(script, places=[beach(1)], at=at, water={"sea": None, "water": None})["html"])
    assert "ni vagues ni marée" in lake and "Qualité de l’eau" in lake and "Lecture de la mer" in wait
    for words in (lake, wait):
        assert "Vagues" not in words and "Marée du large" not in words and "FES2022" not in words
    bare = show(script, places=[beach(1)], at={"point": {**recorded(POINT), "marine": None}, "tides": None})
    assert "Vagues inconnues" in text(bare["html"]) and "Pas de marée connue ici" in text(bare["html"])


def test_the_sheet_of_a_beach_kept_opens_its_own_tab() -> None:
    out = show(
        """card._mapSel = { kind: 'mine', id: 'p1' }; card._config._pages = PAGE_IDS; const s = card._placeSheetOf(card._sheetPlace(), card._sheetPlace().id);
        const go = placeGo(drawn(), { ...card._sheetPlace(), ...s }); card._mapOpenSea(s.tab); return { go, now: card._beachNow().id, temp: card._temp };""",
        places=[beach(1)], spotsKept=["s-sud"],
    )  # fmt: skip
    assert 'data-open-sea="place:p1"' in out["go"] and out["now"] == "place:p1" and out["temp"] is None


def test_a_beach_of_a_lake_is_known_from_the_list_of_the_beaches() -> None:
    script = """const p = kept.places[0], at = (sea) => new Map([[`${ownMarkKey(p)}|beach`, { list: [{ kind: 'beach', id: 'b', name: p.name, lat: p.lat, lon: p.lon, sea }] }]]), said = () => card._waterOf(card._bathings[0]).sea;
        const out = [said()]; card._placeMarks = at(false); out.push(said()); card._placeMarks = at(true); out.push(said()); return out;"""
    assert show(script, places=[beach(1)]) == [None, False, True]


def test_a_beach_kept_that_is_a_spot_shows_the_page_of_that_spot_once_the_spots_are_known() -> None:
    """Kept as a place (a point named by hand): its tab and its star stay those of the place."""
    out = show(
        """card._mapData = null; card._bathings = null; card._applyBeaches(); const first = card._bathings[0].spot; answers['vigie/card/map'] = { spots: i.spots };
        await card._fetchMap(); const b = card._bathings[0]; return { before: first, id: b.id, spot: b.spot, key: beachKey(card._config, b) === beachKey(card._config, { id: 's-nord' }) };""",
        places=[{"id": "p1", "name": "Chez nous", "lat": 43.7, "lon": -1.44, "icon": "waves"}],
    )
    assert out == {"before": None, "id": "place:p1", "spot": "s-nord", "key": True}


def test_the_sea_page_opened_after_a_star_on_the_map_has_its_beach_read_already() -> None:
    out = show("const read = [], call = hass.callWS; hass.callWS = async (m) => { read.push(m.type); return call(m); }; open(i.lake); await press(); await tick(); return [read.filter((x) => x === 'vigie/card/data_at').length, !!card._beach];", lake=LAKE, at={"point": recorded(POINT)})
    assert out == [1, True]


def test_a_station_of_the_home_page_only_keeps_its_star_once_its_ski_area_is_known_and_opens_the_right_tab() -> None:
    station = {"name": "Chamonix", "latitude": 45.92, "longitude": 6.87, "show": "home"}
    script = AREAS + """card._applyStations(kept.stations); card._keptGo('station:0'); const S = card._stationNow();
        keepAnswer(stationKey(card._config, S), { area: { id: 'ski-x', name: 'X' } }); return [S.name, card._starOf(card._stationTarget(S)), mountain()];"""
    assert show(script, stations=[station], places=[mountain(1)]) == ["Chamonix", {"on": True}, ["Mont 1", "Chamonix"]]
    # The same ski area is there as a mountain kept: its tab, not the last one.
    out = show(script, stations=[{**station, "ski_area": "ski-m1"}], places=[mountain(1), mountain(2)])
    assert out[0] == "Mont 1" and out[2] == ["Mont 1", "Mont 2"]


def test_what_is_kept_twice_is_told_and_changed_together() -> None:
    twin = {"id": "p1", "name": "Chez nous", "lat": 43.7, "lon": -1.44, "icon": "waves"}
    sea = show("card._mapSel = { kind: 'mine', id: 'p1' }; const at = where(); return [at, await touch('home'), await touch('home'), await touch('page')];", places=[twin], spotsKept=["s-nord"])
    assert sea[0] == ["sea", True, True, False] and sea[1][0] == ["sea", False, True, False] and sea[1][3] == []
    assert sorted(sea[2][3]) == ["Chez nous", "Plage du Nord"] and sea[3][0] == ["sea", True, False, False] and sea[3][1] == []
    station = {"name": "La station", "latitude": 45.2, "longitude": 6.5, "ski_area": "ski-m1"}
    peak = show(AREAS + "card._applyStations(kept.stations); card._mapSel = { kind: 'mine', id: 'm1' }; const at = where(); return [at, await touch('home'), await touch('home'), await touch('page')];", places=[mountain(1)], stations=[station])
    assert peak[0] == ["mountain", True, True, False] and peak[1][0] == ["mountain", False, True, False] and peak[1][3] == []
    assert peak[3][0] == ["mountain", True, False, False] and peak[3][2] == []


def test_a_card_without_the_map_page_asks_the_spots_to_know_which_beach_is_one() -> None:
    script = """card._config = { ...card._config, _pages: ['home', 'sea'] }; card._mapData = null; card._bathings = null; answers['vigie/card/map'] = { spots: i.spots };
        card._applyBeaches(); await tick(); await tick(); return card._bathings[0].spot;"""
    assert show(script, places=[{"id": "p1", "name": "Chez nous", "lat": 43.7, "lon": -1.44, "icon": "waves"}]) == "s-nord"


def test_the_star_of_a_station_of_the_home_page_only_takes_it_away_and_back_without_a_double() -> None:
    station = {"name": "Chamonix", "latitude": 45.92, "longitude": 6.87, "show": "home"}
    script = """card._applyStations(kept.stations); card._keptGo('station:0');
        const now = () => [card._ownStations().map((s) => s.name), card._starOf(card._stationTarget(card._stationNow())).on];
        const out = []; for (let n = 0; n < 4; n++) { await card._stationStar(); await tick(); out.push(now()); }
        const call = hass.callWS; hass.callWS = async (m) => { if (m.type.endsWith('/set')) throw { code: 'error' }; return call(m); };
        await card._stationStar(); out.push(now()); return out;"""
    off, on = [["Autre"], False], [["Chamonix", "Autre"], True]
    assert show(script, stations=[station, {"name": "Autre", "latitude": 44.1, "longitude": 6.2}]) == [off, on, off, on, on]


def test_the_stations_of_the_entry_not_read_yet_are_never_written_over() -> None:
    script = AREAS + """card._stationsReady = false; card._stations = null; card._config = { ...card._config, _stations: null, stations: i.old_ones };
        card._mapSel = { kind: 'mine', id: 'm1' }; await touch('page'); await touch('home'); return sent.map((m) => m.type);"""
    old = [{"name": "Vieille", "latitude": 45.2, "longitude": 6.5, "ski_area": "ski-m1"}]
    assert "vigie/card/stations/set" not in show(script, places=[mountain(1)], old_ones=old)


def test_the_places_come_before_the_spots_on_a_card_just_opened() -> None:
    script = """delete card._twins; card._mapData = null; card._bathings = null; card._mountains = null; card._config = { ...card._config, _bathings: null };
        card._applySaved(kept.places); return sea();"""
    assert show(script, places=[beach(1)]) == ["place:p1"]
