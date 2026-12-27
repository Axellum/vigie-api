"""The places kept from the card's Map page (ADR 0081, sketch "un lieu choisi sur la carte" of 2026-12-13): the sheet of a point
picked on the map and of a place kept, the form of its name, the list of the places, the menu of the name of the place in the
head, and the card shown for a place (``vigie/card/data_at``) until the place of Home Assistant comes back.

The weather of a point is what the integration makes (``towns.town_weather``) of a real answer of ``/v1/points`` for the Basque
coast; the card's data are the answers recorded for Biarritz. The pages are drawn by Node outside a browser; the gestures on
the map itself (MapLibre, WebGL) are tried in a real Home Assistant.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import NORMALS, POINT, TIDES, recorded
from .test_card_map import render
from .test_card_season import text
from .test_card_towns import BIARRITZ, run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

FISHING = {"id": "a1b2c3", "name": "Coin de pêche", "lat": 43.527, "lon": -1.523, "icon": "fish"}
COUNTRY = {"id": "d4e5f6", "name": "Maison de campagne", "lat": 43.425, "lon": -1.505, "icon": "home"}
PICKED = {"lat": 43.4832, "lon": -1.5586}


def sheet(point: dict[str, Any], lang: str = "fr") -> str:
    return run("const c = makeContext(i.lang, true, 420, { point: null }, { _pages: PAGE_IDS }); return mapPointSheet(c, i.point);", {"lang": lang, "point": point})


# ------------------------------------------------------------------------------------------------------------- the sheets
def test_a_point_picked_shows_its_weather_and_can_be_kept_or_shown_whole() -> None:
    html = sheet({**PICKED, "weather": BIARRITZ, "savedReady": True, "savedCount": 2})
    words = text(html)
    assert words.startswith("Point choisi 43,483° N · 1,559° O · Maintenant")
    assert f"{round(BIARRITZ['current']['temp_c'])}°" in words  # its weather, as a town's
    assert "data-mine-name>" in html and "Garder ce lieu" in words and "data-at-show" in html and "Toute sa météo" in words
    # Read for its cell, not yet: said; an integration that cannot read it: said too.
    assert "Lecture de la météo de ce point…" in text(sheet({**PICKED, "savedReady": True, "savedCount": 0}))
    assert "La météo de ce point n’a pas pu être lue." in text(sheet({**PICKED, "failed": True, "savedReady": True, "savedCount": 0}))
    # Twenty places kept: no more, and why; the places not read yet: no button to keep.
    full = sheet({**PICKED, "weather": BIARRITZ, "savedReady": True, "savedCount": 20})
    assert "data-mine-name disabled" in full and "20 lieux au plus : retirez-en un pour en garder un autre." in text(full)
    assert "data-mine-name" not in sheet({**PICKED, "weather": BIARRITZ, "savedReady": False, "savedCount": 0})
    # South and west, in English.
    en = text(sheet({"lat": -33.8688, "lon": 151.2093, "weather": None, "savedReady": True, "savedCount": 0}, "en"))
    assert en.startswith("Point chosen 33.869° S · 151.209° E") and "Keep this place" in en and "All its weather" in en
    assert "1,559° W" not in text(sheet({**PICKED, "savedReady": True, "savedCount": 0}, "en")) and "1.559° W" in text(sheet({**PICKED, "savedReady": True, "savedCount": 0}, "en"))


def test_a_place_kept_shows_its_name_and_can_be_shown_renamed_or_removed() -> None:
    html = sheet({"lat": FISHING["lat"], "lon": FISHING["lon"], "place": FISHING, "weather": BIARRITZ, "savedReady": True, "savedCount": 1})
    assert text(html).startswith("Coin de pêche Lieu gardé · 43,527° N · 1,523° O · Maintenant")
    assert "data-at-show" in html and 'data-mine-rename aria-label="Renommer"' in html and 'data-mine-remove aria-label="Retirer"' in html
    assert "data-mine-name" not in html  # already kept
    ask = sheet({"lat": FISHING["lat"], "lon": FISHING["lon"], "place": FISHING, "removing": True, "savedReady": True, "savedCount": 1})
    assert "Retirer «&nbsp;Coin de pêche&nbsp;» de vos lieux&nbsp;?" in ask and "data-mine-remove-ok" in ask and "data-mine-cancel" in ask
    error = sheet({"lat": 1, "lon": 1, "place": FISHING, "error": "unknown_error", "savedReady": True, "savedCount": 1})
    assert "Home Assistant n’a pas gardé ce changement." in text(error)


def test_the_form_of_the_name_keeps_what_is_typed_and_offers_ideas_and_six_icons() -> None:
    html = sheet({**PICKED, "weather": BIARRITZ, "naming": {"name": "Coin de pêche", "icon": "fish"}, "savedReady": True, "savedCount": 0})
    assert 'maxlength="40" data-name-input value="Coin de pêche"' in html and "13/40" in html
    assert "Lecture" not in html and "thrs" not in html  # the weather makes room for the form
    assert [b for b in ("Maison de campagne", "Coin de pêche", "Chalet") if f'data-name-idea="{b}"' in html] == ["Maison de campagne", "Coin de pêche", "Chalet"]
    assert html.count("data-name-icon=") == 6 and 'data-name-icon="fish" aria-pressed="true" aria-label="Pêche"' in html
    assert "data-name-keep>" in html and "data-name-cancel" in html
    empty = sheet({**PICKED, "naming": {"name": "  ", "icon": "pin"}, "savedReady": True, "savedCount": 0})
    assert "data-name-keep disabled" in empty and 'data-name-icon="pin" aria-pressed="true"' in empty
    # A name with a quote stays a name.
    assert 'value="L&quot;étang"' in sheet({**PICKED, "naming": {"name": 'L"étang', "icon": "pin"}, "savedReady": True, "savedCount": 0})


# --------------------------------------------------------------------------------------------------- the list and the menu
def test_the_list_of_the_places_has_the_place_of_home_assistant_first_then_the_places_kept() -> None:
    html = run(
        "const c = makeContext('fr', true, 420, { point: null }, { _pages: PAGE_IDS }); c.homePlace = { name: 'Biarritz', temp: 14.2 };"
        " c.saved = i.saved; c.mapSelectedId = i.saved[0].id; return placesPanel(c);",
        {"saved": [{**FISHING, "temp": 13.2}, {**COUNTRY, "temp": None}]},
    )
    assert text(html).startswith("Lieux Biarritz le lieu de Home Assistant 14° Coin de pêche 13° Maison de campagne Double-clic ou appui long sur la carte")
    assert 'data-place-go="@home"' in html and f'class="lr on" data-place-go="{FISHING["id"]}"' in html


def test_the_name_of_the_place_in_the_head_opens_the_menu_of_the_places_once_one_is_kept() -> None:
    out = run(
        """
        const c = makeContext('fr', true, 420, { title: 'Vigie Biarritz' }, { _pages: i.pages, _at: i.at, name: i.at ? i.at.name : undefined });
        c.homeData = { title: 'Vigie Biarritz' }; c.homeName = 'Biarritz'; c.saved = i.saved; c.atMenuOn = i.saved.length > 0 || !!i.at;
        return { head: header(c).name, menu: atMenu(c) };
        """,
        {"pages": ["home", "map"], "at": FISHING, "saved": [FISHING, COUNTRY]},
    )
    assert 'class="lieu choix" data-at-menu aria-expanded="false" aria-label="Choisir le lieu affiché"' in out["head"] and "Coin de pêche" in out["head"]
    menu = out["menu"]
    assert text(menu) == "Biarritz le lieu de Home Assistant Coin de pêche Maison de campagne Ajouter un lieu sur la carte"
    assert 'aria-checked="false" data-at="@home"' in menu and f'aria-checked="true" data-at="{FISHING["id"]}"' in menu and 'data-go="map"' in menu
    # No place kept, the place of Home Assistant shown: the head as before.
    plain = run(
        "const c = makeContext('fr', true, 420, { title: 'Vigie Biarritz' }, { _pages: ['home'] }); c.atMenuOn = false; return header(c).name;", {}
    )
    assert "data-at-menu" not in plain and "Biarritz" in plain
    # A point shown without a name, and no Map page: listed with its position, no way to add one.
    point = run(
        "const c = makeContext('fr', true, 420, { title: null }, { _pages: ['home'], _at: i.at }); c.homeName = 'Biarritz'; c.saved = []; return atMenu(c);",
        {"at": {"id": None, "name": "Point choisi", **PICKED}},
    )
    assert "Point choisi 43,483° N · 1,559° O" in text(point) and 'data-go="map"' not in point


def test_the_map_page_has_the_button_of_the_places_the_hint_and_the_sheet_of_a_point() -> None:
    page = render(extra={"savedReady": True, "pickHint": True})["page"]
    assert 'class="clq lx" data-places aria-expanded="false" aria-label="Lieux"' in page and 'style="top:50px"' in page
    assert "Double-clic ou appui long&nbsp;: la météo de ce point" in page
    assert "pick-hint" not in render(extra={"savedReady": True, "pickHint": False})["page"]
    assert "data-places" not in render(extra={"savedReady": False, "pickHint": True})["page"]  # an integration without the places
    listed = render(extra={"savedReady": True, "placesOpen": True, "homePlace": {"name": "Biarritz", "temp": 14}, "saved": [FISHING]})["page"]
    assert "lieux-liste" in listed and "vt-moments" not in listed
    picked = render(extra={"savedReady": True, "mapSelected": {"point": {**PICKED, "weather": BIARRITZ, "savedReady": True, "savedCount": 0}}})["page"]
    assert "Point choisi" in text(picked) and "vt-moments" not in picked and "pick-hint" not in picked


# --------------------------------------------------------------------------------- the places drawn as towns (2026-12-22)
MAP = r"""
  // A map whose pixels are degrees: x = (lon + 2) * 400, y = (44 - lat) * 400, 400 x 500 px around Biarritz.
  setTimeout = () => 0; // a sheet that could not be read is asked again every minute while it is open: Node would never end
  let dx = 0, near = [{ id: 'ski-x', name: 'Iraty', distance_km: 4.2, lat: 43.02, lon: -1.36 }], top = 1500; const asked = []; let laidTowns = 0, laidPins = 0;
  const project = ([lon, lat]) => ({ x: (lon + 2) * 400 + dx, y: (44 - lat) * 400 });
  const map = { project, getZoom: () => 10, getBounds: () => ({ getWest: () => -2, getSouth: () => 42.75, getEast: () => -1, getNorth: () => 44 }) };
  let html = ''; const kids = [];
  const box = { clientWidth: 400, clientHeight: 500, get children() { return kids; },
    set innerHTML(h) { html = h; kids.length = 0; for (let n = h.split(/<button|<span class="vigie-pick"/).length - 1; n > 0; n--) kids.push({ style: {} }); } };
  const card = Object.create(VigieCard.prototype);
  Object.assign(card, { _gl: map, _page: 'map', _lang: 'fr', _dark: true, isConnected: true, _savedReady: true, _saved: i.saved, _mapOn: { towns: true, tide: false },
    _data: { title: 'Vigie Biarritz', point: { ...i.home, coordinates: { lat: 43.2, lon: -1.2 } } }, _mapData: { spots: i.spots || [] }, _shown: new Set((i.spots || []).map((s) => s.id)),
    _mapBox: { querySelector: (s) => (s === '.carte-mine' ? box : null) }, _config: { type: 'custom:vigie-card', entry_id: 'e1', _pages: ['home', 'mountain', 'sea', 'map'] },
    _mapPinsLayout() { laidPins++; }, _mapTownsLayout() { laidTowns++; }, _render() {}, _renderSoon() {},
    _hass: { callWS: async (m) => { asked.push(m); return m.type === 'vigie/card/towns' ? { towns: m.at.map(([lat, lon]) => ({ lat, lon, weather: i.weather })), retry_s: 900 }
      : m.type === 'vigie/card/ski_areas' ? { areas: near, auto: null }
      : m.type === 'vigie/card/mountain' ? { area: { id: m.ski_area, name: 'Iraty' }, top_m: top, base_m: 1200, top: null, base: null, snow: null } : null; } } });
  card._mapC = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' }); card._mapC.savedReady = true;
  const settle = async () => { for (let k = 0; k < 20; k++) await null; };
  const pills = () => html.split('<button').slice(1).map((h) => ({ cls: h.match(/class="([^"]*)"/)[1], id: h.match(/data-mine="([^"]*)"/)?.[1], label: h.match(/aria-label="([^"]*)"/)[1], band: (h.match(/pl-(beach|ski_area)/) || [])[1] || null,
    mark: h.includes('class="po"'), temp: (h.match(/>(-?\u2212?\d+)°<\/b>/) || [])[1] || null }));
"""


def kept(name: str, lat: float, lon: float, icon: str) -> dict[str, Any]:
    return {"id": name.lower().replace(" ", "-"), "name": name, "lat": lat, "lon": lon, "icon": icon}


def drawn(script: str, saved: list[dict[str, Any]], **more: Any) -> Any:
    return run(MAP + script, {"saved": saved, "weather": BIARRITZ, "home": BIARRITZ, **more})


def test_a_place_kept_is_drawn_as_a_town_with_its_mark_and_follows_the_moment() -> None:
    out = drawn("""
      card._mapMineLayout(); const waiting = pills();
      await card._fetchMine(); await settle(); const read = pills(), at = asked.find((a) => a.type === 'vigie/card/towns').at.length;
      card._townMoment = 6; card._mapMineLayout(); const day = html.includes('class="lo"');
      return { waiting, read, at, day };
    """, [kept("Coin", 43.6, -1.5, "fish"), kept("Ma plage", 43.4, -1.6, "waves"), kept("Chalet", 43.05, -1.4, "mountain")])  # fmt: skip
    temp = str(round(BIARRITZ["current"]["temp_c"]))
    # its name at once, then its weather; the place of Home Assistant has its own
    assert [p["temp"] for p in out["waiting"]] == [None, None, None, temp] and out["at"] == 3
    assert [p["id"] for p in out["read"]] == ["coin", "ma-plage", "chalet", "@home"]
    assert all(p["temp"] == temp and p["mark"] and p["cls"] == "vigie-town own" for p in out["read"])
    assert [p["band"] for p in out["read"]] == [None, "beach", "ski_area", None]
    assert out["read"][0]["label"].startswith("Coin (lieu gardé) : ") and out["read"][1]["label"].startswith("Ma plage (lieu gardé, plage) : ")
    assert out["read"][2]["label"].startswith("Chalet (lieu gardé, montagne) : ") and out["read"][3]["label"].startswith("Biarritz : ")
    assert out["day"] is True  # the day after tomorrow: the highest and the lowest, as for the towns


def test_the_places_come_first_and_one_without_room_keeps_its_mark() -> None:
    out = drawn("""
      await card._fetchMine(); await settle();
      const first = pills(), laid = [laidPins > 0, laidTowns > 0], n = laidTowns; card._mapMineLayout(); const still = laidTowns === n;
      const boxes = card._mineBoxes.map((b) => [...b]); dx = 25; card._mapMineMove(); const moved = card._mineBoxes.map((b, k) => b[0] - boxes[k][0]);
      dx = 0; card._mapSel = { kind: 'mine', id: 'same' }; card._mapMineLayout(); const chosen = pills();
      return { first, laid, still, moved, chosen };
    """, [kept("Coin", 43.6, -1.5, "fish"), kept("Same", 43.6, -1.49, "star"), kept("Edge", 43.4, -1.995, "waves")])  # fmt: skip
    assert [p["cls"] for p in out["first"]] == ["vigie-town own", "vigie-mine", "vigie-mine", "vigie-town own"]
    assert out["first"][2]["label"] == "Edge (lieu gardé, plage)"  # its mark alone still says what it is
    assert out["laid"] == [True, True] and out["still"] is True  # what is under them makes room, once
    assert out["moved"] == [25, 25, 25, 25]  # their room follows the gesture
    assert out["chosen"][1]["cls"] == "vigie-town own selected"  # the one chosen keeps its pill


def test_the_home_gives_way_to_a_place_kept_beside_it() -> None:
    """Seen from afar, two pills do not hold: the weather of the home is all over the card, the one of a place kept is only here."""
    script = """
      await card._fetchMine(); await settle(); const at = (zoom) => { map.project = ([lon, lat]) => ({ x: 200 + (lon + 1.2) * zoom, y: 250 + (43.2 - lat) * zoom }); card._mapMineLayout(); return pills().map((p) => [p.id, p.cls]); };
      return { far: at(20), near: at(400) };
    """
    out = drawn(script, [kept("Chalet", 43.0, -1.0, "mountain")])  # 4 px from the home, then 80
    assert out["far"] == [["chalet", "vigie-town own"]]  # its mark would cover the name of the place
    assert out["near"] == [["chalet", "vigie-town own"], ["@home", "vigie-town own"]]


def test_a_pill_moves_aside_from_the_dot_of_a_spot() -> None:
    script = "await card._fetchMine(); await settle(); return card._mineShown.find((x) => x.it.id === 'coin').dx;"
    place = [kept("Coin", 43.6, -1.5, "fish")]
    assert drawn(script, place) == 0
    assert drawn(script, place, spots=[{"id": "s", "name": "S", "lat": 43.64, "lon": -1.56}]) > 0


def test_a_pill_is_not_drawn_under_the_views_of_the_tides() -> None:
    script = "await card._fetchMine(); await settle(); card._mapTabs = i.tabs; card._mapMineLayout(); return pills().map((p) => p.cls);"
    place = [kept("Coin", 43.84, -1.5, "fish")]  # 64 px from the top of the map
    assert drawn(script, place, tabs=None) == ["vigie-town own", "vigie-town own"]
    assert drawn(script, place, tabs=[50, 0, 350, 44]) == ["vigie-mine", "vigie-town own"]


def test_the_panels_at_the_bottom_take_their_own_room_not_the_whole_width() -> None:
    """On a wide card with the tides, the wind and the rain, the places and the towns beside the panels keep their weather."""
    script = REAL + """
      townsAt([['left', 43.1, -1.8], ['right', 43.1, -1.2]]); card._mapFoot = 200;
      const lay = async (bars) => { card._mapBars = bars; card._mapMineLayout(); const mine = pills().map((p) => [p.id, p.cls, p.temp !== null]); card._saved = []; card._data = null; card._mapMineLayout(); card._mapTownsLayout(); const towns = drawnTowns(); return { mine, towns }; };
      await card._fetchMine(); await settle(); const saved = card._saved, data = card._data;
      const free = await lay([]); card._saved = saved; card._data = data;
      const bars = await lay([[8, 200, 200, 8]]); card._saved = saved; card._data = data; box.clientHeight = towns.clientHeight = 900; const taller = await lay([[8, 200, 200, 8]]);
      return { free, bars, taller };
    """
    places = [kept("Beside", 43.0, -1.1, "mountain"), kept("Under", 43.0, -1.8, "mountain")]
    out = drawn(script, places)
    assert out["free"]["mine"][:2] == [["beside", "vigie-town own", True], ["under", "vigie-town own", True]]
    assert out["bars"]["mine"][:2] == [["beside", "vigie-town own", True], ["under", "vigie-mine", False]]
    assert out["free"]["towns"] == ["left", "right"] and out["bars"]["towns"] == ["right"]
    assert out["taller"] == out["free"]  # the panels hold to the bottom: a card made taller frees what was under them


def test_a_beach_of_the_users_own_has_the_tide_of_the_nearest_beach_at_any_zoom() -> None:
    tides = {"start_utc": 0, "curves": [[[0, 0, -190], [360, 1, 190], [720, 0, -190]]]}
    listed = [["beach-near", "Près", 43.41, -1.6, "beach", None, None, None, None, 0], ["beach-far", "Loin", 43.36, -1.6, "beach", None, None, None, None, None]]
    out = drawn("""
      const ts = Math.floor(Date.now() / 1000), call = card._hass.callWS, places = [];
      i.tides.start_utc = ts - 2 * 3600;
      card._hass.callWS = async (m) => { if (m.type !== 'vigie/card/town_places') return call(m); places.push(m);
        return { fields: i.fields, places: m.kinds[0] === 'beach' ? i.listed : [], count: 2, retry_s: null, refresh_s: 10800, tides: i.tides, attribution: 'Tide: test.' }; };
      map.getZoom = () => 6;
      await card._fetchMine(); await settle(); await settle(); const read = pills(), sea = html.includes('pm sea'), lines = (html.match(/class="l2"/g) || []).length;
      await card._askOwnMarks(); await settle();
      return { read, sea, lines, places, credits: card._ownMarksCredits() };
    """, [kept("Coin", 43.6, -1.5, "fish"), kept("Ma plage", 43.4, -1.6, "waves"), kept("Chalet", 43.05, -1.4, "mountain")],
        tides=tides, listed=listed, fields=["id", "name", "lat", "lon", "kind", "lifts", "drop_m", "snow_fill", "snow_top_cm", "tide"])  # fmt: skip
    # one ask for each place of theirs, a small box around it, then not again before its time: the kind its icon says, else both
    asked = [(sorted(p["kinds"]), [round(v, 2) for v in p["bbox"]]) for p in out["places"]]
    assert asked == [(["beach", "ski_area"], [-1.58, 43.55, -1.42, 43.65]), (["beach"], [-1.68, 43.35, -1.52, 43.45]), (["ski_area"], [-1.48, 43.0, -1.32, 43.1])]
    assert out["sea"] is True and out["lines"] == 1 and out["credits"] == ["Tide: test."]  # the mountain, abroad, shows nothing to credit
    assert "la mer monte" in next(p["label"] for p in out["read"] if p["id"] == "ma-plage")


def test_the_room_of_a_panel_is_the_one_it_has_on_the_page() -> None:
    out = run("""
      const el = (l, t, w, h) => ({ offsetLeft: l, offsetTop: t, offsetWidth: w, offsetHeight: h, offsetParent: { clientHeight: 560 } });
      return partsRoom([el(8, 513, 569, 39), null, el(8, 395, 300, 112), el(0, 0, 0, 0)]);
    """, {})
    assert out == [[8, 577, 47, 8], [8, 308, 165, 53]]  # counted from the bottom; one absent or hidden takes none


def test_the_home_gives_way_to_a_port_of_the_tides_with_the_other_layers_or_not() -> None:
    script = """
      const port = tidePortsIn([-2, 42.75, -1, 44])[0], at = (dx, dy) => ({ lat: port.lat - dy / 400, lon: port.lon + dx / 400 });
      await card._fetchMine(); await settle();
      const lay = (tide, others, home, ready = true) => { card._tidesOn = () => tide; card._tidesFirst = () => tide && !others; card._tidePorts = { data: {} }; card._tideState = { status: ready ? 'ok' : 'failed' }; card._data.point.coordinates = home; card._mapMineLayout(); return pills().map((p) => [p.id, p.cls]); };
      card._saved = []; const close = at(8, -7), aside = at(45, 0);
      const out = { off: lay(false, false, close), alone: lay(true, false, close), away: lay(true, false, at(8, 200)), others: lay(true, true, close), waiting: lay(true, true, close, false), aside: lay(true, true, aside) };
      const p = project([port.lon, port.lat]); out.over = card._mineBoxes.some((b) => boxesTouch(b, [p.x - 7, p.y - 7, p.x + 7, p.y + 7]));
      card._saved = [{ ...i.saved[0], ...close }]; card._saved[0].id = 'mine'; await card._fetchMine(); await settle(); out.mine = lay(true, true, at(8, 200)); out.temp = pills()[0].temp !== null;
      out.beside = (card._saved[0] = { ...card._saved[0], ...aside }, await card._fetchMine(), await settle(), lay(true, true, at(8, 200)), card._mineBoxes.some((b) => boxesTouch(b, [p.x - 7, p.y - 7, p.x + 7, p.y + 7])));
      return out;
    """
    out = drawn(script, [kept("Mine", 43.0, -1.1, "pin")])
    pill = ["@home", "vigie-town own"]
    assert out["off"] == [pill] and out["waiting"] == [pill]
    assert out["away"] == [["@home", "vigie-mine"]]  # the tides alone: a landmark
    assert out["alone"] == [] and out["others"] == []  # its mark would hide the tide of the port
    assert out["aside"] == [pill] and out["over"] is False
    assert out["mine"][0] == ["mine", "vigie-town own"] and out["temp"] is True  # a place kept has its weather, over the port or not
    assert out["beside"] is False  # and leaves the port uncovered when moving aside is enough


def test_the_place_whose_sheet_opens_is_not_left_under_the_buttons() -> None:
    out = drawn("""
      const pans = []; map.panBy = (by) => pans.push(by);
      const zone = { clientWidth: 400, clientHeight: 500 }, root = (h) => ({ querySelector: (q) => (q === '.fiche' ? { offsetHeight: h } : zone) });
      const open = (id, h) => { card._mapSel = { kind: 'mine', id }; card._mapPanned = null; card._mapKeepInView(root(h)); card._mapKeepInView(root(h)); };
      open('edge', 200); open('low', 200); open('middle', 200);
      return pans;
    """, [kept("Edge", 43.8, -1.95, "waves"), kept("Low", 43.05, -1.95, "pin"), kept("Middle", 43.8, -1.5, "pin")])  # fmt: skip
    # 20 px from the left and 80 from the top: moved aside; under the sheet: moved up, and aside where that puts it beside the buttons
    assert out == [[-102, 0], [-102, 234]]  # once each; the third is in view already


def test_a_place_just_kept_elsewhere_has_its_weather_at_once() -> None:
    out = drawn("""
      const weathers = () => asked.filter((a) => a.type === 'vigie/card/towns');
      await card._fetchMine(); await settle(); const first = weathers().length;
      card._fetchMine(); await settle(); const same = weathers().length;          // nothing new: not asked again
      card._saved = [...card._saved, { id: 'n', name: 'Neuf', lat: 43.1, lon: -1.7, icon: 'pin' }]; card._fetchMine(); await settle();
      return { first, same, after: weathers().length, at: weathers().pop().at };
    """, [kept("Coin", 43.6, -1.5, "fish")])  # fmt: skip
    assert (out["first"], out["same"], out["after"]) == (1, 1, 2) and len(out["at"]) == 1


SHEET = r"""
  const c0 = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
  // The sheet of the place whose sheet is open, as `_render` gives it.
  const sheetNow = () => { const place = card._mineOf(card._mapSel.id), like = card._sheetPlace();
    return mapPointSheet(c0, { lat: place.lat, lon: place.lon, place, weather: i.weather, savedReady: true, savedCount: 1, like: like ? { ...like, ...card._placeSheetOf(like, like.id) } : null }); };
  const types = () => asked.map((m) => m.type.replace('vigie/card/', ''));
"""
CHALET = kept("Chalet", 43.05, -1.4, "mountain")


def test_a_mountain_kept_has_the_sheet_of_the_ski_area_near_it_and_opens_its_page() -> None:
    out = drawn(SHEET + """
      card._mapSelect('mine', 'chalet'); await settle();
      const opened = []; card._openArea = (t, id) => opened.push([t.name, t.lat, id]); const sheet = sheetNow(); card._mapOpenMountain(card._sheetPlace().id);
      return { asked, opened, sheet };
    """, [CHALET])  # fmt: skip
    # the area found around the place, then read where it is, not where the place is: its page shows the same
    assert out["asked"] == [{"type": "vigie/card/ski_areas", "lat": 43.05, "lon": -1.4, "name": "Chalet", "entry_id": "e1"},
                            {"type": "vigie/card/mountain", "lat": 43.02, "lon": -1.36, "ski_area": "ski-x", "entry_id": "e1"}]  # fmt: skip
    assert out["opened"] == [["Iraty", 43.02, "ski-x"]]
    words = text(out["sheet"])
    assert words.startswith("Chalet Lieu gardé · Montagne · Maintenant") and "Iraty à 4 km · Sommet 1 500 m" in words and "data-open-mountain" in out["sheet"]


def test_a_mountain_kept_says_none_only_when_the_ski_areas_were_read() -> None:
    script = SHEET + "near = i.near; top = i.top; card._mapSelect('mine', 'chalet'); await settle(); return { sheet: sheetNow(), types: types() };"
    area = {"id": "ski-x", "name": "Iraty", "lat": 43.02, "lon": -1.36}
    none, far = (drawn(script, [CHALET], near=near, top=1500) for near in ([], [{**area, "distance_km": 14}]))
    for out in (none, far):
        assert "Pas de domaine skiable connu à moins de 10 km" in text(out["sheet"]) and "data-open-mountain" not in out["sheet"] and out["types"] == ["ski_areas"]
    failed = drawn(script, [CHALET], near=None, top=1500)  # not read: nothing is said of what is there
    assert "Pas encore lu : nouvel essai dans une minute." in text(failed["sheet"]) and "Pas de domaine" not in text(failed["sheet"])
    here = drawn(script, [CHALET], near=[{**area, "distance_km": 0.4}], top=1500)
    assert "Iraty · Sommet 1 500 m" in text(here["sheet"])  # in the area: no distance
    bare = drawn(script, [CHALET], near=[{**area, "distance_km": 4.2}], top=None)
    assert "Iraty à 4 km · Ce domaine n’a pas d’altitude connue." in text(bare["sheet"]) and "data-open-mountain" in bare["sheet"]


def test_an_open_sheet_follows_the_icon_and_the_name_changed_elsewhere() -> None:
    out = drawn(SHEET + """
      card._mapSelect('mine', 'chalet'); await settle(); const first = types();
      card._applySaved([{ ...i.saved[0], icon: 'mountain' }]); await settle(); const icon = types(), sheet = sheetNow();
      card._applySaved([{ ...i.saved[0], icon: 'mountain', name: 'Gavarnie' }]); await settle();
      const named = asked.filter((m) => m.type === 'vigie/card/ski_areas').map((m) => m.name);
      card._applySaved(card._saved); await settle(); const again = asked.filter((m) => m.type === 'vigie/card/ski_areas').length;
      return { first, icon, sheet, named, again };
    """, [kept("Chalet", 43.05, -1.4, "pin")])  # fmt: skip
    assert "ski_areas" not in out["first"] and out["icon"].count("ski_areas") == 1 and "Iraty à 4 km" in text(out["sheet"])
    assert out["named"] == ["Chalet", "Gavarnie"] and out["again"] == 2  # another name, maybe another area; the same one is not read again


def test_the_place_of_home_assistant_has_a_sheet_of_its_own() -> None:
    out = drawn(SHEET + """
      const shown = [], jumps = []; card._showAt = (at, back) => shown.push([at, back]); map.jumpTo = (to) => jumps.push(to.center);
      card._placesOpen = true; card._placeGo('@home'); const sheet = sheetNow(), like = card._sheetPlace(); card._applySaved(card._saved);
      const stays = [card._mapSel, card._placesOpen]; card._sheetShowAt();
      card._mapSelect('mine', 'coin'); card._sheetShowAt();
      return { sheet, like, stays, jumps, shown: shown.map(([at, back]) => [at && at.name, back]) };
    """, [kept("Coin", 43.6, -1.5, "fish")])  # fmt: skip
    assert out["stays"] == [{"kind": "mine", "id": "@home"}, False] and out["jumps"] == [[-1.2, 43.2]] and out["like"] is None
    # its weather and its page, no position, nothing to rename or remove
    assert text(out["sheet"]).startswith("Biarritz le lieu de Home Assistant · Maintenant") and "° N" not in text(out["sheet"])
    assert "data-mine-remove" not in out["sheet"] and "data-mine-rename" not in out["sheet"] and "data-mine-name" not in out["sheet"]
    assert out["shown"] == [[None, True], ["Coin", True]]  # the card itself, then the card shown for the place


def test_the_flag_of_a_beach_is_never_the_green_of_the_card() -> None:
    """Wherever the icon of a beach is drawn: a green flag on a beach says that bathing is watched and without danger, which nobody said."""
    out = run(r"""
      const flags = (html) => html.split('<svg').slice(1).filter((s) => s.includes('M6 21 V4')).map((s) => s.match(/stroke="([^"]*)"/)?.[1] || s.slice(0, 160));
      return [true, false].map((dark) => {
        const c = makeContext('fr', dark, 420, { title: 'Vigie Biarritz' }, { _pages: ['home', 'map'], _at: i.at, name: i.at.name });
        c.homeData = { title: 'Vigie Biarritz' }; c.homeName = 'Biarritz'; c.saved = [i.at]; c.atMenuOn = true;
        const s = { lat: i.at.lat, lon: i.at.lon, place: i.at, weather: i.weather, savedReady: true, savedCount: 1 };
        const form = mapPointSheet(c, { ...s, naming: { ...i.at } });
        return { green: c.P.accent, sheet: flags(mapPointSheet(c, s)), list: flags(placesPanel(c)), menu: flags(atMenu(c)), head: flags(header(c).name),
          form: flags(form), picked: form.includes('class="nic on pl" data-name-icon="waves"') };
      });
    """, {"at": kept("Ma plage", 43.4, -1.6, "waves"), "weather": BIARRITZ})  # fmt: skip
    for theme in out:
        for where in ("sheet", "list", "menu", "head"):
            assert set(theme[where]) == {"#1d86c4"}, (where, theme)
        assert theme["form"] == ["#1d86c4", "#fff"] and theme["picked"] is True and theme["green"] != "#1d86c4"


REAL = r"""
  // The pins of the spots and the towns laid by the card itself, over the same map.
  delete card._mapPinsLayout; delete card._mapTownsLayout; card._mapRoom = () => {};
  const pins = { clientWidth: 400, clientHeight: 500, children: [], innerHTML: '' }, towns = townsBox(400, 500);
  card._mapBox = { querySelector: (s) => ({ '.carte-mine': box, '.carte-pins': pins, '.carte-towns': towns })[s] || null };
  const townsAt = (list) => { card._townsAllOff = true; card._townPool = new Map(list.map(([id, lat, lon]) => [id, [{ id, of: id, name: id, lat, lon, from: 9, order: 1 }]])); card._townList = null; keepTowns(card._mapKey(), [...card._townPool.values()].flat().map((t) => { const [lat, lon] = townCell(t.lat, t.lon); return { lat, lon, weather: i.weather }; }), Date.now()); };
  const drawnPins = () => [...pins.innerHTML.matchAll(/data-pin="([^"]*)"/g)].map((m) => m[1]), drawnTowns = () => towns.seen().map((k) => k.id);
"""


def test_the_pins_and_the_towns_make_room_for_the_places() -> None:
    script = REAL + """
      townsAt([['beside', 42.95, -1.45], ['away', 43.1, -1.7]]); card._saved = []; card._mapMineLayout(); card._mapPinsLayout(); card._mapTownsLayout();
      const without = [drawnPins(), drawnTowns()]; card._saved = i.saved; await card._fetchMine(); await settle();
      return { without, with: [drawnPins(), drawnTowns()] };
    """
    spots = [{"id": "under", "name": "Under", "lat": 43.63, "lon": -1.36}, {"id": "free", "name": "Free", "lat": 43.35, "lon": -1.3}]
    out = drawn(script, [kept("Coin", 43.6, -1.5, "fish"), kept("Repère", 42.95, -1.5, "pin")], spots=spots)
    assert sorted(out["without"][0]) == ["free", "under"] and sorted(out["without"][1]) == ["away", "beside"]
    assert out["with"] == [["free"], ["away"]]


# A ski area with its snow, two beaches of one name with their tide, and a beach beside the middle of a town (made-up points).
LISTED = [["ski-x", "Iraty", 43.02, -1.36, "ski_area", 5, 300, 0.5, 80, None], ["beach-n", "Grande Plage", 43.612, -1.5, "beach", None, None, None, None, 0],
          ["beach-s", "Grande Plage", 43.6, -1.5, "beach", None, None, None, None, 0], ["beach-t", "Plage du Port", 43.4, -1.602, "beach", None, None, None, None, 0]]  # fmt: skip
STANDS = REAL + """
  const now = Math.floor(Date.now() / 1000), call = card._hass.callWS, answer = { fields: ['id', 'name', 'lat', 'lon', 'kind', 'lifts', 'drop_m', 'snow_fill', 'snow_top_cm', 'tide'],
    places: i.listed, count: 4, retry_s: null, refresh_s: 10800, snow_day: new Date().toISOString().slice(0, 10), attribution: 'Test.',
    tides: { start_utc: now - 2 * 3600, curves: [[[0, 0, -190], [360, 1, 190], [720, 0, -190]]] } };
  card._hass.callWS = async (m) => (m.type === 'vigie/card/town_places' ? { ...answer, places: i.listed.filter((x) => m.kinds.includes(x[4])) } : call(m));
  card._data = null; townsAt([['Iraty', 43.03, -1.37], ['Biarritz', 43.4, -1.6]]);
  for (const x of townPlacesOf(answer)) card._townPool.set(x.id, [{ ...x, of: x.id, from: 9, order: 2 }]);
  // The map close to a point: 100 px for 0.01 degree.
  const look = (lat, lon) => { map.project = ([x, y]) => ({ x: 200 + (x - lon) * 10000, y: 250 + (lat - y) * 10000 }); card._townList = null; card._mapMineLayout(); card._mapTownsLayout(); return drawnTowns(); };
  await card._fetchMine(); await settle(); await settle();
"""


def test_a_place_kept_and_the_place_it_was_kept_at_are_one_pill() -> None:
    """Kept at a ski area, a beach or a town, a place had a second pill beside its own once the map was close, and with the icon of a
    pin neither the snow nor the tide (the site has the same rule, vigie-web ``keptPlaces.ts``)."""

    def one(name: str, lat: float, lon: float, icon: str) -> dict[str, Any]:
        script = STANDS + "const others = look(i.saved[0].lat, i.saved[0].lon); return { ...pills()[0], others, line: (html.match(/class=\"l2\"[^>]*>([^<]*)/) || [])[1] || null };"
        return drawn(script, [kept(name, lat, lon, icon)], listed=LISTED)

    for icon in ("pin", "mountain"):  # at the village of the ski area, 1.4 km from the middle of it: its snow, and its pill goes
        ski = one("Iraty", 43.03, -1.37, icon)
        assert ski["band"] == "ski_area" and ski["mark"] and "80" in ski["line"] and ski["others"] == []
        assert ski["label"].startswith("Iraty (lieu gardé, montagne) : ")
    # There under another name, it is the village: the ski area keeps its pill.
    hut = one("Cabane", 43.03, -1.37, "star")
    assert hut["band"] is None and hut["others"] == ["ski-x"]
    # In the ski area under the name of a town 2.4 km away: its snow, and the town keeps its pill.
    out = drawn(STANDS + """
      card._townPool.set('t', [{ id: 'far', of: 'far', from: 9, order: 1, name: 'Laur', lat: 43.02, lon: -1.33 }]);
      const others = look(43.02, -1.345); return { ...pills()[0], others };
    """, [kept("Laur", 43.02, -1.36, "pin")], listed=LISTED)  # fmt: skip
    assert out["band"] == "ski_area" and "far" in out["others"] and "ski-x" not in out["others"]
    # On a beach: its tide, and the beach of the same name 1.2 km away is another one.
    for name in ("Notre plage", "Grande Plage"):
        beach = one(name, 43.601, -1.5, "home")
        assert beach["band"] == "beach" and beach["line"].startswith("haute ") and beach["others"] == ["beach-n"]
    # In a town, nearer than the beach beside it: the town, without a tide.
    town = one("Chez nous", 43.4, -1.6, "home")
    assert town["band"] is None and town["line"] is None and "Biarritz" not in town["others"]


def test_the_sheet_of_a_place_just_kept_is_read_as_soon_as_what_it_stands_for_is_known() -> None:
    """With a pin, only the answer of the list says that the place is a ski area: its sheet stayed on "Reading...", nothing asked."""
    out = drawn(STANDS + """
      card._saved = []; card._placeMarks = card._ownMarkAsks = null; asked.length = 0;
      card._mapSel = { kind: 'mine', id: i.saved[0].id }; card._saved = i.saved; card._placeSheetAgain(); const before = asked.length;
      await card._fetchMine(); await settle(); await settle();
      return { before, kind: card._sheetPlace()?.kind ?? null, asked: asked.map((m) => m.type) };
    """, [kept("Iraty", 43.03, -1.37, "pin")], listed=LISTED)  # fmt: skip
    assert out["before"] == 0 and out["kind"] == "ski_area"
    assert "vigie/card/ski_areas" in out["asked"]


def test_the_other_pill_stays_while_the_place_kept_has_only_its_mark() -> None:
    """At the edge or under another one, a place kept is a round mark, without a name nor the snow: the ski area keeps its pill. The
    name of the town beside it is not written a second time in the background, but only while the place has its own pill."""
    out = drawn(STANDS + """
      map.getBounds = () => null; const state = () => ({ own: 'dx' in card._mineShown[0], names: card._mineRoom.filter((r) => r[3] === 'center').length });
      const seen = [look(43.03, -1.37), state()], edge = [look(43.03, -1.37 + 0.0214), state()], back = [look(43.03, -1.37), state()];
      return { seen, edge, back };
    """, [kept("Iraty", 43.03, -1.37, "pin")], listed=LISTED)  # fmt: skip
    assert out["seen"] == out["back"] == [[], {"own": True, "names": 1}]
    assert out["edge"][1] == {"own": False, "names": 0} and "ski-x" in out["edge"][0]


def test_the_other_pill_is_back_when_the_place_kept_is_out_of_view_or_removed() -> None:
    out = drawn(STANDS + """
      map.getBounds = () => null; const first = look(43.03, -1.37), away = look(43.02, -1.346);
      card._saved = []; return { first, away, removed: look(43.03, -1.37) };
    """, [kept("Iraty", 43.03, -1.37, "pin")], listed=LISTED)  # fmt: skip
    assert out == {"first": [], "away": ["ski-x"], "removed": ["Iraty", "ski-x"]}


def test_nothing_is_drawn_under_the_buttons_nor_the_views_of_the_tides() -> None:
    script = REAL + """
      card._saved = []; card._data = null; townsAt([['button', 43.74, -1.9], ['top', 43.86, -1.45]]);
      const lay = (tabs, ready) => { card._mapTabs = tabs; card._mapC.savedReady = ready; card._mapPinsLayout(); card._mapTownsLayout(); return [drawnPins(), drawnTowns()]; };
      return { bare: lay(null, false), places: lay(null, true), tabs: lay([50, 0, 350, 44], false) };
    """
    out = drawn(script, [], spots=[{"id": "high", "name": "High", "lat": 43.93, "lon": -1.2}])
    assert out["bare"] == [["high"], ["button", "top"]]
    assert out["places"] == [["high"], ["top"]]  # the button of the places, under the one of the layers
    assert out["tabs"] == [[], ["button"]]


def test_everything_follows_a_gesture_the_places_first() -> None:
    out = drawn("""
      const calls = []; for (const f of ['_mapMineMove', '_mapPinsLayout', '_mapTownsMove', '_mapWindMove', '_tidePortsMove']) card[f] = () => calls.push(f);
      card._mapMoved(); return calls;
    """, [])  # fmt: skip
    assert out == ["_mapMineMove", "_mapPinsLayout", "_mapTownsMove", "_mapWindMove", "_tidePortsMove"]


def test_each_point_is_asked_at_its_own_time() -> None:
    out = drawn("""
      document = { hidden: false }; let known = false; const answer = card._hass.callWS, timers = [], cleared = [];
      setTimeout = (fn, ms) => { timers.push({ fn, ms }); return timers.length; }; clearTimeout = (id) => { cleared.push(id); };
      card._hass.callWS = async (m) => { const a = await answer(m); return { ...a, retry_s: 2, towns: a.towns.map((t) => (t.lat > 43.55 && !known ? { ...t, weather: null } : t)) }; };
      const pick = async (lat) => { card._mapSel = { kind: 'point', id: 'p', point: { lat, lon: -1.5 } }; card._fetchMine(); await settle(); };
      await pick(43.6); const late = timers.map((t) => t.ms); await pick(43.6); const soon = asked.length;   // not known yet: not asked again before its time
      await pick(43.1); const other = asked.length; __now += 2100; known = true; await pick(43.6); const back = asked.length;
      await pick(43.1); const fresh = asked.length;
      const ask = card._fetchMine, runs = []; card._fetchMine = () => runs.push(1); timers[0].fn(); card._page = 'home'; timers[0].fn(); card._page = 'map'; card._fetchMine = ask;
      card._mineTimer = 77; card._tideStop = card._radarStop = () => {}; card._mapDrop();
      return { late, soon, other, back, fresh, runs: runs.length, dropped: cleared.includes(77) };
    """, [])  # fmt: skip
    assert out["late"] == [2020] and out["soon"] == 1 and out["other"] == 2
    assert out["back"] == 3 and out["fresh"] == 3  # the first again once its time has come, whatever was read meanwhile; the other is known
    assert out["runs"] == 1 and out["dropped"] is True  # the page left: nothing asked; the map given back: no timer left


# ------------------------------------------------------------------------------------------- the card shown for a place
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
const stored = new Map();
globalThis.localStorage = { getItem: (k) => (stored.has(k) ? stored.get(k) : null), setItem: (k, v) => stored.set(k, String(v)) };
const [card, data, saved] = process.argv.slice(2);
const answer = JSON.parse(await readFile(data, 'utf8')), SAVED = JSON.parse(await readFile(saved, 'utf8'));
await import(pathToFileURL(card).href);
const Card = customElements.get('vigie-card');
const drawn = (c) => c.shadowRoot.querySelector('.root').innerHTML;
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const asked = [], out = {};
let follow = null, failAt = false;
const orange = { max_level: 'orange', server_utc: 1, note: null, attribution: 'Vigie', vigilances: [{ level: 'orange', phenomenon: 'wind', onset: null, expires: null }] };
const card1 = new Card();
card1.setConfig({ spot: 'none', pages: ['home', 'details', 'alerts', 'sea', 'normal'] });
card1.hass = {
  language: 'fr', locale: { language: 'fr' }, themes: { darkMode: true }, states: {},
  connection: { subscribeMessage: async (cb, msg) => { asked.push(msg); if (msg.type === 'vigie/card/saved_places/subscribe') { follow = cb; cb({ places: SAVED }); } else cb({ spots: null }); return () => {}; } },
  callWS: async (msg) => {
    asked.push(msg);
    if (msg.type === 'vigie/card/data') return answer;
    if (msg.type === 'vigie/card/data_at') { if (failAt) throw { code: 'unavailable' }; return { ...answer, title: null, at: { lat: msg.lat, lon: msg.lon }, warnings: orange }; }
    if (msg.type === 'vigie/card/saved_places/set') return { entry_id: 'e1', places: msg.places };
    if (msg.type === 'vigie/card/towns') return { towns: [] };
    return { risks: null, water: null };
  },
};
await tick(); await tick();
out.home = drawn(card1); out.home_pages = card1._visible;
card1._atMenuOpen = true; card1._render(); out.menu = drawn(card1); card1._atMenuOpen = false;
card1._showAt(SAVED[0]); await tick(); await tick();
out.at = drawn(card1); out.at_pages = card1._visible;
out.asked_at = asked.filter((m) => m.type === 'vigie/card/data_at');
follow({ places: [{ ...SAVED[0], name: 'Spot du matin' }, SAVED[1]] });
out.renamed = drawn(card1);
card1._touched = Date.now() - 61000; card1._idle();
out.idle_at = card1._at ?? null; out.after_idle = drawn(card1);
card1._showAt(SAVED[1]); await tick(); follow({ places: [SAVED[0]] });
out.removed_at = card1._at ?? null;
failAt = true; card1._showAt(SAVED[0]); await tick(); await tick();
out.failed = drawn(card1); failAt = false;
card1._showAt(null);
card1._mapSel = { kind: 'point', id: 'p', point: { lat: 43.6, lon: -1.4 } };
card1._naming = { id: null, name: '  Chalet  ', icon: 'mountain', lat: 43.6, lon: -1.4 };
await card1._nameKeep();
out.set = asked.filter((m) => m.type === 'vigie/card/saved_places/set').pop();
out.sel = card1._mapSel; out.naming = card1._naming ?? null;
card1._pickAt = 0; card1._mapPick({ lat: 43.123456, lng: 358.5 }); out.pick = card1._mapSel;
card1._mapPick({ lat: 1, lng: 1 }); out.pick_again = card1._mapSel;
out.hint_stored = stored.get('vigie-card-pick-hint') ?? null;
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def shown(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    tmp = tmp_path_factory.mktemp("at")
    answer: dict[str, Any] = {
        "entry_id": "e1", "title": "Vigie Biarritz", "language": "fr", "read_utc": 1795350600,
        "point": recorded(POINT), "tides": recorded(TIDES), "normals": recorded(NORMALS), "station_wind": None,
        "warnings": {"max_level": "none", "server_utc": 1795350600, "note": None, "attribution": "Vigie", "vigilances": []},
        "earthquakes": None, "spot": None, "activities": None,
    }  # fmt: skip
    (tmp / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
    (tmp / "saved.json").write_text(json.dumps([FISHING, COUNTRY]), encoding="utf-8")
    harness = tmp / "harness.mjs"
    harness.write_text(HARNESS, encoding="utf-8")
    done = subprocess.run(["node", str(harness), str(CARD_FILE), str(tmp / "answer.json"), str(tmp / "saved.json")],
                          capture_output=True, text=True, encoding="utf-8", check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_the_head_lists_the_places_kept_and_the_card_shows_one_until_home_assistant_s_comes_back(shown: dict[str, Any]) -> None:
    assert "data-at-menu" in shown["home"] and "Biarritz" in text(shown["home"]) and "sea" in shown["home_pages"]
    assert "lieux-menu" in shown["menu"] and "Coin de pêche" in text(shown["menu"])
    # The fishing spot: its weather asked at its position, its name and its warning in the head, without the pages of the house.
    assert [(m["lat"], m["lon"]) for m in shown["asked_at"]][:1] == [(FISHING["lat"], FISHING["lon"])]
    assert "Coin de pêche" in text(shown["at"]) and "Vent orange" in text(shown["at"])
    assert "sea" not in shown["at_pages"] and "home" in shown["at_pages"]
    # Renamed on another screen: the head follows.
    assert "Spot du matin" in text(shown["renamed"])
    # Left alone a minute: back to the place of Home Assistant.
    assert shown["idle_at"] is None and "Spot du matin" not in text(shown["after_idle"]).split("Biarritz")[0]
    # The place shown taken away on another screen: back too.
    assert shown["removed_at"] is None
    # A place that does not answer: its name, and the way back.
    assert "Coin de pêche" in text(shown["failed"]) and 'data-at="@home"' in shown["failed"] and "Revenir à Biarritz" in text(shown["failed"])


def test_a_name_kept_is_written_for_every_screen_and_a_point_is_picked_once(shown: dict[str, Any]) -> None:
    places = shown["set"]["places"]
    assert [p["name"] for p in places] == ["Coin de pêche", "Chalet"]  # trimmed, after the places kept
    new = places[-1]
    assert new["icon"] == "mountain" and (new["lat"], new["lon"]) == (43.6, -1.4) and new["id"] and new["id"] != FISHING["id"]
    assert shown["sel"]["kind"] == "mine" and shown["sel"]["id"] == new["id"] and shown["naming"] is None
    # A point picked: at four decimals, its longitude brought back to the map; the same touch's second event is not a new pick.
    assert shown["pick"]["kind"] == "point" and shown["pick"]["point"] == {"lat": 43.1235, "lon": -1.5}
    assert shown["pick_again"] == shown["pick"] and shown["hint_stored"] == "1"


def test_the_card_names_the_places_in_both_languages() -> None:
    source = Path(CARD_FILE).read_text(encoding="utf-8")
    for key in ("mp_point", "mp_keep_place", "mp_all_weather", "mp_places_hint", "at_menu", "at_back", "mp_name_ideas"):
        assert source.count(f"{key}: ") == 2, key
