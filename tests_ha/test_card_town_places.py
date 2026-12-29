"""The beaches and the ski areas of France on the card's Map page (the owner's decision 3 of 2026-12-19, and his choices of the
evening): pills of the same list as the towns, sorted and spaced alike, with a small icon; their sheet, the weather of their cell
with what a beach or a ski area adds (the sea, the tide and the UV of a beach; the altitudes of a ski area, the temperature and the
snow there), and the button of their page, hidden when the card has not that page or no surf spot is near enough a beach.

The places are what ``vigie/card/town_places`` serves from the summary of the towns (``towns.summary_places``); the weather of the
cells is what the integration makes (``towns.town_weather``) of a real answer of ``/v1/points``; the sea of a beach is the recorded
answer of the demo (Biarritz, ``fixtures/card-demo/biarritz.json``), as ``vigie/card/data_at`` serves it; the snow of a ski area is a real
answer of ``/v1/snow/depth`` (``snow_chamonix_2026-11-29.json``). The page is drawn by Node outside a browser; the map is a fake
whose pixels are degrees, as in ``test_card_towns.py``.
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.weather_data import mountain_snow

from .conftest import recorded
from .test_card_map import render
from .test_card_season import text
from .test_card_towns import BIARRITZ, WEATHER, run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

DEMO = json.loads((Path(__file__).parent / "fixtures" / "card-demo" / "biarritz.json").read_text(encoding="utf-8"))
SEA = DEMO["answer"]  # what `vigie/card/data_at` serves for a point, recorded at Biarritz
SEA_NOW = DEMO["recorded_utc"]
SNOW = mountain_snow(recorded("snow_chamonix_2026-11-29.json"))
FIELDS = ["id", "name", "lat", "lon", "kind"]
HENDAYE = ["beach-hendaye-1a2b", "Plage de Hendaye", 43.375, -1.775, "beach"]
CORSAIRES = ["beach-corsaires-3c4d", "Plage des Corsaires", 43.4881, -1.5615, "beach"]
IRATY = ["ski-iraty-5e6f", "Iraty", 43.03, -1.05, "ski_area"]

PLACES = r"""
  // A map whose pixels are degrees: x = (lon + 2) * 400, y = (44 - lat) * 400, 400 x 500 px around Biarritz, moved by `i.moves`.
  let dx = 0, dy = 0, zoom = i.zoom;
  const project = ([lon, lat]) => ({ x: (lon + 2 + dx) * 400, y: (44 + dy - lat) * 400 });
  const bounds = () => (i.bounds ? { getWest: () => i.bounds[0], getSouth: () => i.bounds[1], getEast: () => i.bounds[2], getNorth: () => i.bounds[3] }
    : { getWest: () => -2 - dx, getSouth: () => 42.75 + dy, getEast: () => -1 - dx, getNorth: () => 44 + dy });
  const features = i.features.map((f) => ({ properties: f.p, geometry: { type: 'Point', coordinates: [f.lon, f.lat] } }));
  const asked = [], sources = { pins: { data: null, setData(d) { this.data = d; } } }, images = {};
  const map = { getZoom: () => zoom, project, getBounds: bounds, getSource: (id) => sources[id], hasImage: (id) => id in images, addImage: (id) => { images[id] = 1; },
    getStyle: () => ({ layers: [{ id: 'label_village', type: 'symbol', source: 'openmaptiles', 'source-layer': 'place' }] }),
    querySourceFeatures: (source, o) => (source === 'openmaptiles' && o.sourceLayer === 'place' ? features : []) };
  const box = townsBox(400, 500), kids = box.kids;
  const card = Object.create(VigieCard.prototype);
  Object.assign(card, { _gl: map, _lang: 'fr', _page: 'map', _mapBox: { querySelector: (s) => (s === '.carte-towns' ? box : null) },
    _config: { type: 'custom:vigie-card', entry_id: 'e1' }, _renderSoon() {}, _render() {},
    _hass: { callWS: async (m) => {
      if (m.type === 'vigie/card/towns_now') throw { code: 'unknown_command' };
      asked.push(m);
      if (m.type === 'vigie/card/town_places') {
        if (i.old) throw { code: 'unknown_command' };
        if (i.fail || asked.filter((a) => a.type === m.type).length > 20) throw { code: 'timeout' }; // and a loop stopped
        const [w, s, e, n] = m.bbox, found = i.places.filter((p) => m.kinds.includes(p[4]) && p[2] >= s && p[2] <= n && p[3] >= w && p[3] <= e);
        return { language: 'fr', fields: i.fields, places: found.slice(0, i.limit || 1000), count: found.length, retry_s: i.retry ?? null };
      }
      return { language: 'fr', retry_s: 900, paused: false,
        towns: m.at.map(([lat, lon]) => ({ lat, lon, weather: i.weather[`${lat.toFixed(2)},${lon.toFixed(2)}`] || i.any })) };
    } } });
  card._mapC = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
  const settle = () => new Promise((r) => setTimeout(r, 0));
  const shot = () => ({ asked: asked.map((m) => (m.type === 'vigie/card/town_places' ? { bbox: m.bbox, kinds: m.kinds } : { at: m.at })),
    ids: box.seen().map((k) => k.id), labels: box.seen().map((k) => k.label), html: box.html });
  const out = [];
  card._mapTowns(); await settle(); await settle();
  out.push(shot());
  for (const [mx, my, z] of i.moves || []) { dx = mx; dy = my; zoom = z; card._mapTowns(); await settle(); await settle(); out.push(shot()); }
  clearTimeout(card._townPlacesTimer);
  const held = card._townPlaces;
  return { out, off: !!card._townPlacesOff, held: held && { box: held.box, n: held.list.length, retryIn: held.retryAt ? Math.round((held.retryAt - Date.now()) / 1000) : 0 } };
"""


def features() -> list[dict[str, Any]]:
    return [
        {"p": {"class": "city", "name": "Baiona", "name:fr": "Bayonne", "rank": 4}, "lon": -1.4748, "lat": 43.52},
        {"p": {"class": "village", "name": "Ciboure", "rank": 12}, "lon": -1.67, "lat": 43.38},  # its pill would touch Hendaye's
    ]


def places(**more: Any) -> dict[str, Any]:
    return {"features": features(), "fields": FIELDS, "places": [IRATY, CORSAIRES, HENDAYE], "weather": WEATHER, "any": BIARRITZ, **more}


def bayonne_alone() -> list[dict[str, Any]]:
    """The background without the village of Ciboure, whose pill would keep Hendaye's out: for the tests of what is asked."""
    return features()[:1]


def test_the_beaches_and_ski_areas_are_pills_of_the_list_of_the_towns() -> None:
    first = run(PLACES, places(zoom=10))["out"][0]
    # one ask for the places around the view (twice the view), then one for the weather of the pills kept, as for towns
    assert first["asked"][0] == {"bbox": [-2.5, 42.125, -0.5, 44.625], "kinds": ["ski_area", "beach"]}
    assert [a for a in first["asked"] if "at" in a] == [{"at": [[43.5, -1.45], [43.4, -1.65], [43.05, -1.05]]}]
    # Bayonne first (a town), the village of Ciboure, then the ski area of Iraty; a place never takes a town's room, so the beach
    # of Hendaye, whose pill would touch Ciboure's, is left out, as the beach of the Corsaires, which touches Bayonne's
    assert first["ids"] == ["Baiona@43.520,-1.475", "Ciboure@43.380,-1.670", IRATY[0]]
    temp = round(BIARRITZ["current"]["temp_c"])
    assert first["labels"][2:] == [f"Iraty (domaine skiable) : {temp}°"]
    names = re.findall(r'<span class="nm">(.*?)</span>', first["html"])
    assert names == ["Bayonne", "Ciboure", "Iraty"]
    # the towns have no mark; the ski area has its own, before its weather
    assert re.findall(r'<span class="tpl([^"]*)">(<span class="pm">)?', first["html"]) == [("", ""), ("", ""), (" pl-ski_area", '<span class="pm">')]
    # without the village, the beach has its room
    alone = run(PLACES, places(zoom=10, features=bayonne_alone()))["out"][0]
    assert alone["ids"] == ["Baiona@43.520,-1.475", IRATY[0], HENDAYE[0]]
    assert alone["labels"][1:] == [f"Iraty (domaine skiable) : {temp}°", f"Plage de Hendaye (plage) : {temp}°"]


def test_a_beach_has_a_flag_and_a_ski_area_its_peaks_on_a_band_the_width_counts() -> None:
    out = run("""
      const c = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
      const r = { kind: 'cloud', temp: 12 };
      return [null, 'beach', 'ski_area'].map((k) => ({ html: pillHtml(c, 'Iraty', r, k), w: pillWidth(r, 'Iraty', bandWidth(k, false)) }));
    """, {})
    town, beach, ski = out
    assert 'class="pm"' not in town["html"]
    assert beach["html"].startswith('<span class="tpl pl-beach"><span class="pm"><svg') and ski["html"].startswith('<span class="tpl pl-ski_area"><span class="pm"><svg')
    marks = [re.search(r'<span class="pm">(.*?)</span>', x["html"])[1] for x in (beach, ski)]  # type: ignore[index]
    assert marks[0] != marks[1]
    # the flag is white on the band: no colour of a bathing flag, which the list of the places does not say
    assert set(re.findall(r"#[0-9a-f]{3,6}", marks[0])) == {"#fff", "#0b2b45"}  # and its dark outline
    assert [beach["w"], ski["w"]] == [town["w"] + 27, town["w"] + 30]


NOON = 1797678000  # 2026-12-19 at 11:00 UTC, noon on the coast of France
# Low water at 09:00 UTC, high at 15:00, low at 21:00, 3.8 m between them; and a sea with hardly any tide.
TURNS = {"start_utc": NOON - 2 * 3600, "curves": [[[0, 0, -190], [360, 1, 190], [720, 0, -190]], [[0, 0, -6], [360, 1, 8], [720, 0, -7]]]}
MARKED = [*FIELDS, "lifts", "drop_m", "snow_fill", "snow_top_cm", "tide"]


def day_of(now: int, before: int) -> str:
    """The day so many days before that of an instant, as the snow model gives its own."""
    return datetime.fromtimestamp(now - before * 86400, tz=UTC).date().isoformat()


def test_a_beach_shows_its_tide_and_a_ski_area_its_snow() -> None:
    out = run("""
      const c = makeContext(i.lang, true, 480, { point: null }, { type: 'custom:vigie-card' });
      const r = { kind: 'cloud', temp: 12, rain: null, wind: null, low: null };
      const moments = { now: { kind: 'now' }, later: { kind: 'hour', t: i.now + 6 * 3600 }, tomorrow: { kind: 'local', days: 1, hour: 8 }, day: { kind: 'day', days: 2 } };
      return townPlacesOf(i.answer).map((p) => Object.fromEntries(Object.entries(moments).map(([k, m]) => {
        const at = placeAt(p, p, m, i.now), line = placeLine(c, p, at), html = pillHtml(c, p.name, r, p.kind, null, at, line);
        return [k, { at, line, said: placeLine(c, p, at, true), html, w: pillWidth(r, 'x', bandWidth(p.kind, at.tide), null, line) }];
      })));
    """, {"lang": "fr", "now": NOON, "answer": {"fields": MARKED, "tides": TURNS, "snow_day": day_of(NOON, 1), "places": [
        ["b1", "Hendaye", 43.375, -1.775, "beach", None, None, None, None, 0],
        ["b2", "Anse", 14.6, -60.9, "beach", None, None, None, None, 0],
        ["b3", "Nice", 43.69, 7.26, "beach", None, None, None, None, 1],
        ["b4", "Lac", 45.8, 6.1, "beach", None, None, None, None, None],
        ["s1", "Montets", 45.96, 6.96, "ski_area", 7, 1523, 0.5, 169, None],
        ["s2", "Bas", 45.0, 6.0, "ski_area", 1, 57, 0.0, 0, None],
        ["s3", "Pyr", 43.0, -1.0, "ski_area", 1, 57, None, None, None],
    ]}})
    hendaye, anse, nice, lake, montets, bare, unknown = out
    # two hours after low water, a quarter full and rising; six hours later, falling from the high water of 16:00
    assert hendaye["now"]["at"] == {"tide": {"full": 0.25, "rising": True, "next": NOON + 4 * 3600}}
    assert hendaye["now"]["line"] == "haute 16\u00a0h" and hendaye["now"]["said"] == "la mer monte, haute à 16\u00a0h"
    assert hendaye["later"]["line"] == "basse 22\u00a0h" and hendaye["later"]["at"]["tide"]["full"] == 0.75
    assert 'class="pm sea"><i style="height:31%">' in hendaye["now"]["html"] and 'data-way="up"' in hendaye["now"]["html"]
    assert 'data-way="down"' in hendaye["later"]["html"] and '<span class="l2">basse' in hendaye["later"]["html"]
    assert anse["now"]["line"] == "haute 11\u00a0h"  # on the clock of the beach
    # a whole day has no tide to tell, nor a sea with hardly any, nor a lake: the flag alone, on one line
    for alone in (hendaye["day"], nice["now"], lake["now"]):
        assert alone["at"] == {"tide": None} and alone["line"] == "" and "pm sea" not in alone["html"] and " two" not in alone["html"]
    assert montets["now"]["line"] == "neige 1,7\u00a0m" and 'height="10.5"' in montets["now"]["html"]
    assert montets["later"]["line"] == "neige 1,7\u00a0m"
    for other in (montets["tomorrow"], montets["day"]):
        assert other["line"] == "" and 'height="10.5"' in other["html"]  # the depth is not that of another day
    assert bare["now"]["line"] == "sans neige" and 'height="1.4"' in bare["now"]["html"]
    assert unknown["now"]["line"] == "" and "stroke-dasharray" in unknown["now"]["html"]
    assert hendaye["now"]["w"] > lake["now"]["w"]


def test_a_snow_model_that_stopped_is_no_longer_told_then_no_longer_drawn() -> None:
    """Météo-France writes its model every day; it stopped for nine days in December 2026."""
    out = run("""
      return i.days.map((day) => {
        const [p] = townPlacesOf({ fields: i.fields, snow_day: day, places: [i.place] });
        return placeAt(p, p, { kind: 'now' }, i.now).snow;
      });
    """, {"now": NOON, "fields": MARKED, "place": ["s1", "Montets", 45.96, 6.96, "ski_area", 7, 1523, 0.5, 169, None],
          "days": [day_of(NOON, 1), day_of(NOON, 3), day_of(NOON, 4), day_of(NOON, 15), day_of(NOON, 16), None]})
    assert [snow and (snow["fill"], snow["top"]) for snow in out] == [(0.5, 169), (0.5, 169), (0.5, None), (0.5, None), None, None]


def test_the_tide_is_asked_again_when_the_integration_says_while_the_view_does_not_move() -> None:
    got = run(PLACES.replace("retry_s: i.retry ?? null }", "retry_s: null, refresh_s: 300, tides: i.tides }") + "", places(
        zoom=10, features=bayonne_alone(), fields=MARKED, places=[[*HENDAYE, None, None, None, None, 0]], tides=TURNS, moves=[(0, 0, 10)]))
    first, still = got["out"]
    assert len([a for a in still["asked"] if "bbox" in a]) == 1 and "pl-beach" in first["html"]
    late = run(PLACES.replace("retry_s: i.retry ?? null }", "retry_s: null, refresh_s: 300, tides: i.tides }")
               .replace("card._mapTowns(); await settle(); await settle(); out.push(shot()); }", "card._townPlaces.oldAt = Date.now(); card._mapTowns(); await settle(); await settle(); out.push(shot()); }"), places(
        zoom=10, features=bayonne_alone(), fields=MARKED, places=[[*HENDAYE, None, None, None, None, 0]], tides=TURNS, moves=[(0, 0, 10)]))["out"]
    assert len([a for a in late[1]["asked"] if "bbox" in a]) == 2


def test_a_beach_from_the_zoom_of_a_village_a_ski_area_from_a_towns_and_asked_again_only_out_of_the_box() -> None:
    out = run(PLACES, places(zoom=8, features=bayonne_alone(), moves=[(0.2, 0.1, 8), (0.2, 0.1, 10), (1.5, 0, 10)]))["out"]
    zoom8, moved, zoom10, far = out
    # at zoom 8 a village is not named: no beach is asked nor drawn, the ski area is
    assert zoom8["asked"][0] == {"bbox": [-2.5, 42.125, -0.5, 44.625], "kinds": ["ski_area"]}
    assert IRATY[0] in zoom8["ids"] and HENDAYE[0] not in zoom8["ids"]
    # a view moved inside the box asked: nothing asked again
    assert not [a for a in moved["asked"][len(zoom8["asked"]):] if "bbox" in a]
    # a kind more (the beaches, from zoom 9), then a view out of the box: asked again each time
    assert [a["kinds"] for a in zoom10["asked"][len(moved["asked"]):] if "bbox" in a] == [["ski_area", "beach"]]
    assert HENDAYE[0] in zoom10["ids"]
    again = [a for a in far["asked"][len(zoom10["asked"]):] if "bbox" in a]
    assert again == [{"bbox": [-4.0, 42.125, -2.0, 44.625], "kinds": ["ski_area", "beach"]}]


# Places whose pills touch, in four groups apart from each other (pixels are degrees, 400 to the degree), with their size as the
# integration gives it (its lifts and its drop, from `/v1/ski/snow-summary`): the ski areas of Chamonix of 2026-12-19, and others.
SIZED = [*FIELDS, "lifts", "drop_m"]
CHOSALETS = ["ski-les-chosalets-chamonix-b35b", "Les Chosalets (Chamonix)", 43.85, -1.5, "ski_area", 1, 57]
MONTETS = ["ski-les-grands-montets-2b69", "Les Grands Montets", 43.85, -1.49, "ski_area", 7, 1523]
MIDI = ["ski-aiguille-du-midi-chamonix-5b6c", "Aiguille du Midi (Chamonix)", 43.85, -1.51, "ski_area", 4, 2741]
ABRIES = ["ski-abries-ebfb", "Abriès", 43.6, -1.5, "ski_area", 6, 849]
ZED = ["ski-zed-0001", "Zed", 43.6, -1.49, "ski_area", 6, 1200]  # as many lifts as Abriès, a bigger drop
ZZ = ["ski-zz-0002", "Zz", 43.0, -1.5, "ski_area", 2, None]  # its drop unknown
AAA = ["beach-aaa-0003", "Aaa", 43.0, -1.49, "beach", None, None]


def test_a_place_never_takes_a_towns_room_and_the_biggest_ski_area_comes_first() -> None:
    # The website's order (vigie-web#378): the places after every town, the villages too; then the ski areas with the most lifts,
    # then the biggest drop, then by name; then the beaches. Before, a place came before the villages and they were taken by name:
    # Les Chosalets (1 lift) before Les Grands Montets (7), a beach before a ski area, the beach of Hendaye before Ciboure.
    sized = [*(p[:5] + [None, None] for p in (IRATY, CORSAIRES, HENDAYE)), CHOSALETS, MONTETS, MIDI, ABRIES, ZED, ZZ, AAA]
    first = run(PLACES, places(zoom=10, features=features()[1:], fields=SIZED, places=sized))["out"][0]
    ids = first["ids"]
    assert ids[0] == "Ciboure@43.380,-1.670" and HENDAYE[0] not in ids  # the village keeps its room
    assert [i for i in ids if i in {p[0] for p in sized}] == [MONTETS[0], ZED[0], ZZ[0], IRATY[0]]
    # An integration before the sizes: the ski areas by name, still after the villages.
    old = run(PLACES, places(zoom=10, features=features()[1:], places=[p[:5] for p in sized]))["out"][0]["ids"]
    assert old[0] == "Ciboure@43.380,-1.670" and [i for i in old if i.startswith("ski-")] == [ABRIES[0], MIDI[0], IRATY[0], ZZ[0]]


def test_an_older_integration_keeps_its_towns_and_is_not_asked_again() -> None:
    got = run(PLACES, places(zoom=10, old=True, moves=[(1.5, 0, 10)]))
    first, far = got["out"]
    assert got["off"] and first["ids"] == ["Baiona@43.520,-1.475", "Ciboure@43.380,-1.670"]
    assert len([a for a in far["asked"] if "bbox" in a]) == 1


def test_a_view_past_the_antimeridian_is_asked_once_within_the_worlds_edges() -> None:
    got = run(PLACES, places(zoom=10, bounds=[-170, 42.75, 185, 44], moves=[(0, 0, 10), (0, 0, 10)]))
    # the view as the box is, within -180 and 180: held by the box asked, so the answer does not ask again (it did, forever)
    assert [a for a in got["out"][-1]["asked"] if "bbox" in a] == [{"bbox": [-180, 42.125, 180, 44.625], "kinds": ["ski_area", "beach"]}]
    assert got["held"]["retryIn"] == 0


FAR_SKI = ["ski-loin-7a8b", "Loin", 43.5, -0.7, "ski_area"]  # in the box asked (twice the view), out of the view


def test_more_places_than_given_at_once_are_asked_again_for_the_view_alone() -> None:
    got = run(PLACES, places(zoom=10, features=bayonne_alone(), places=[IRATY, CORSAIRES, HENDAYE, FAR_SKI], limit=3, moves=[(0.2, 0.1, 10)]))
    first, moved = got["out"]
    # four places in the box, three given: the view alone, which holds the three of it
    assert [a["bbox"] for a in first["asked"] if "bbox" in a] == [[-2.5, 42.125, -0.5, 44.625], [-2, 42.75, -1, 44]]
    assert HENDAYE[0] in first["ids"] and IRATY[0] in first["ids"]
    # the box held is the view: a view moved out of it is asked again (four places in its box again, then its view: Iraty is east of it)
    assert len([a for a in moved["asked"] if "bbox" in a]) == 4 and got["held"] == {"box": [-2.2, 42.85, -1.2, 44.1], "n": 2, "retryIn": 0}


def test_places_that_could_not_be_read_are_asked_again_a_minute_later_or_when_the_integration_says() -> None:
    got = run(PLACES, places(zoom=10, fail=True, moves=[(1.5, 0, 10)]))
    # no answer: the towns drawn alone, nothing asked again before a minute, even for a view out of the box
    assert [t for t in got["out"][0]["ids"] if t.startswith(("beach-", "ski-"))] == []
    assert len([a for a in got["out"][-1]["asked"] if "bbox" in a]) == 1 and 59 <= got["held"]["retryIn"] <= 60
    said = run(PLACES, places(zoom=10, retry=30, moves=[(1.5, 0, 10)]))
    assert len([a for a in said["out"][-1]["asked"] if "bbox" in a]) == 1 and 29 <= said["held"]["retryIn"] <= 30


def hm(ts: int, offset: int) -> str:
    t = datetime.fromtimestamp(ts + offset, tz=UTC)
    return f"{t.hour} h {t.minute:02d}"


def beach(**more: Any) -> dict[str, Any]:
    return {"id": "beach-grande-plage-0a1b", "name": "Grande Plage", "lat": 43.4832, "lon": -1.5586, "kind": "beach", "weather": BIARRITZ, **more}


def test_the_sheet_of_a_beach_has_its_weather_its_sea_its_tide_its_uv_and_its_bathing_water() -> None:
    spot = {"id": "biarritz-grande-plage", "name": "Grande Plage de Biarritz", "lat": 43.4847, "lon": -1.5583, "km": 0.17}
    bathing = {"id": "b1", "type": "bathing", "name": "Grande Plage", "quality": "excellent", "lat": 43.4836, "lon": -1.5587, "km": 0.05}
    page = render(town=beach(extra=SEA, spot=spot, bathing=bathing), now_ms=SEA_NOW * 1000)["page"]
    words = text(page)
    point, tides = SEA["point"], SEA["tides"]
    offset, marine = point["utc_offset_s"], point["marine"]
    assert "Grande Plage Plage · Maintenant ·" in words  # what it is, then the weather of its cell as a town's
    sea = f"Vagues {marine['wave_height_m']:.1f} m · {round(marine['wave_period_s'])} s · eau {round(marine['sea_surface_temperature_c'])}° · peu agitée".replace(".", ",")
    today = next(d for d in point["daily"] if d["date"] == datetime.fromtimestamp(SEA_NOW + offset, tz=UTC).date().isoformat())
    assert f"{sea} · UV max {round(today['uv_max'])}" in words
    ahead = sorted((next(e for e in tides["extremes"] if e["kind"] == k and e["time_utc"] > SEA_NOW) for k in ("high", "low")), key=lambda e: e["time_utc"])
    high = ahead[0]["time_utc"] - (22_350 if ahead[0]["kind"] == "low" else 0)
    coef = max((k for k in tides["coefficients_estimated"] if -43_200 <= k["brest_high_water_utc"] - high <= 5_400), key=lambda k: k["brest_high_water_utc"])["value"]
    tide = " · ".join(("PM " if e["kind"] == "high" else "BM ") + hm(e["time_utc"], offset) for e in ahead)
    assert f"Marée : {tide} · coef. {coef} (estimé)" in words
    assert "Qualité de l’eau : Excellente · Grande Plage" in words
    # its button: the Sea page of the surf spot nearest to it, named with how far it is
    assert re.search(r'<button class="go" data-open-sea="biarritz-grande-plage" title="Page Mer : Grande Plage de Biarritz, à 0,2&nbsp;km"', page)
    assert ">Plage</span></button>" in page and "data-open-mountain" not in page


def test_the_sheet_of_a_beach_says_the_turns_of_its_pill_and_a_lake_has_neither_waves_nor_tide() -> None:
    point = SEA["point"]
    turns = [{"t": SEA_NOW + h * 3600, "kind": k, "h": m} for h, k, m in ((-5, "low", -1.2), (1, "high", 1.4), (7, "low", -1.3))]
    words = text(render(town=beach(extra=SEA, turns=turns, sea=True), now_ms=SEA_NOW * 1000)["page"])
    offset = point["utc_offset_s"]
    assert f"Marée : PM {hm(SEA_NOW + 3600, offset)} · BM {hm(SEA_NOW + 7 * 3600, offset)} · coef." in words
    # the coefficient is that of the first water said, not of the nearest high water: just after a low water, that of the tide that
    # rises (94 is the last tide's), and before it, that of the tide that falls
    coefs = [{"brest_high_water_utc": SEA_NOW + d, "value": value} for d, value in ((-19_900, 94), (23_280, 84), (67_680, 73))]
    tides = {**SEA["tides"], "coefficients_estimated": coefs}
    for low, coef in ((-1_200, 84), (1_200, 94)):
        around = [{"t": SEA_NOW + d, "kind": k, "h": m} for d, k, m in ((-21_300, "high", 1.4), (low, "low", -1.2), (21_900, "high", 1.4), (42_960, "low", -1.3))]
        said = text(render(town=beach(extra={**SEA, "tides": tides}, turns=around, sea=True), now_ms=SEA_NOW * 1000)["page"])
        assert f"PM {hm(SEA_NOW + 21_900, offset)}" in said and f"coef. {coef} (estimé)" in said
    # beside the sea, a lake: the API gives the waves and the tide of the sea near it
    lake = text(render(town=beach(extra=SEA, sea=False), now_ms=SEA_NOW * 1000)["page"])
    assert "Vagues" not in lake and "Marée" not in lake and "UV max" in lake
    # the French coefficient means nothing in the Mediterranean nor overseas
    nice = text(render(town={**beach(extra=SEA, turns=turns, sea=True), "lat": 43.69, "lon": 7.26}, now_ms=SEA_NOW * 1000)["page"])
    assert "Marée : PM" in nice and "coef." not in nice
    # nor the hours, where the sea hardly moves: its pill has the flag alone
    still = [{**turn, "h": turn["h"] / 20} for turn in turns]
    weak = text(render(town={**beach(extra=SEA, turns=still, sea=True), "lat": 43.69, "lon": 7.26}, now_ms=SEA_NOW * 1000)["page"])
    assert "Marée : faible" in weak and "PM" not in weak and "BM" not in weak and "Vagues" in weak


OPENED = r"""
  // From the answer of `vigie/card/town_places` to the sheets that open on its pills: the card alone, its map left out.
  const card = Object.create(VigieCard.prototype);
  let drawn = 0;
  Object.assign(card, { _lang: 'fr', _page: 'map', _config: { type: 'custom:vigie-card', entry_id: i.entry, _pages: ['map'] }, _mapData: { spots: [] }, _places: { list: [] },
    _saved: i.saved || [], _townsAttr: 'Weather: test.', _mapTowns() {}, _mapMineLayout() {}, _renderSoon() { drawn++; }, _render() {},
    _hass: { callWS: async (m) => (m.type === 'vigie/card/town_places' ? i.answer : m.type === 'vigie/card/mountain' ? i.mountain : i.sea) } });
  const c = makeContext('fr', true, 480, { point: null }, card._config), sheets = {}, credits = {};
  const open = async (sel) => {
    card._mapSel = sel;
    const t = card._sheetPlace();
    await card._fetchPlaceSheet(t);
    return mapTownSheet(c, { ...t, weather: null, ...card._placeSheetOf(t, t.id) });
  };
  await card._fetchTownPlaces([-180, -85, 180, 85], ['ski_area', 'beach']);
  for (const p of card._townPlaces.list) sheets[p.id] = await open({ kind: 'town', id: p.id, town: p });
  credits.layer = card._pillsCredit(true); credits.off = card._pillsCredit(false);
  drawn = 0;
  await card._askOwnMarks();
  const own = drawn;
  credits.own = card._pillsCredit(false); credits.both = card._pillsCredit(true);
  for (const p of card._saved) sheets[p.id] = await open({ kind: 'mine', id: p.id });
  clearTimeout(card._townPlacesTimer);
  for (const h of (card._placeSheetTimers || new Map()).values()) clearTimeout(h);
  return { sheets, credits, own };
"""
ALL_FIELDS = [*FIELDS, "lifts", "drop_m", "snow_fill", "snow_top_cm", "tide"]
# Low water two hours before the hour of the recorded sea, high four hours after it; then a sea that hardly moves.
OPENED_TIDES = {"start_utc": SEA_NOW - 2 * 3600, "curves": [[[0, 0, -190], [360, 1, 190], [720, 0, -190]], [[0, 0, -6], [360, 1, 8], [720, 0, -7]]]}


def opened(entry: str, places: list[list[Any]], tides: dict[str, Any] | None = OPENED_TIDES, **more: Any) -> dict[str, Any]:
    """Another ``entry`` each time: what is read for a sheet is kept for every card of the page."""
    answer = {"fields": ALL_FIELDS, "places": places, "count": len(places), "retry_s": None, "refresh_s": 10800, "tides": tides,
              "snow_day": "2026-11-28", "attribution": "Tide: test."}  # fmt: skip
    got = run(OPENED, {"now_ms": SEA_NOW * 1000, "entry": entry, "answer": answer, "sea": SEA, "mountain": MOUNTAIN, **more})
    return {**got, "sheets": {key: text(page) for key, page in got["sheets"].items()}}


def listed_beach(place_id: str, lat: float, lon: float, curve: int | None) -> list[Any]:
    return [place_id, place_id, lat, lon, "beach", None, None, None, None, curve]


def test_the_sheet_reads_the_answer_its_pill_is_drawn_from() -> None:
    listed = [listed_beach("sea", 43.483, -1.559, 0), listed_beach("lake", 43.09, -0.05, None), listed_beach("nice", 43.69, 7.26, 1),
              listed_beach("salines", 14.4, -60.88, 0), ["ski-chamonix-0c1d", "Chamonix", 45.96, 6.96, "ski_area", 5, 900, 0.6, 150, None]]  # fmt: skip
    got = opened("e1", listed)["sheets"]
    high, low = SEA_NOW + 4 * 3600, SEA_NOW + 10 * 3600
    offset = SEA["point"]["utc_offset_s"]
    assert f"Marée : PM {hm(high, offset)} · BM {hm(low, offset)} · coef." in got["sea"] and "Vagues" in got["sea"]
    assert "Vagues" not in got["lake"] and "Marée" not in got["lake"] and "UV max" in got["lake"]
    assert "Marée : faible" in got["nice"] and "PM" not in got["nice"] and "Vagues" in got["nice"]
    # the hours of a beach of Martinique are those of its own clock, four hours behind UTC
    assert f"Marée : PM {hm(high, -4 * 3600)} · BM {hm(low, -4 * 3600)}" in got["salines"] and "coef." not in got["salines"]
    # the snow of the sheet says the day of its model
    model = datetime.fromisoformat(SNOW["model_date"])
    assert "en haut" in got["ski-chamonix-0c1d"] and f"({model.day} nov." in got["ski-chamonix-0c1d"]
    # an answer without the tides (an older instance) does not say which beach is by the sea: the sheet keeps its sea and its tide
    old = opened("e2", [listed_beach("sea", 43.483, -1.559, None)], tides=None)["sheets"]["sea"]
    assert "Vagues" in old and "Marée : " in old


def test_a_beach_of_the_users_own_is_on_the_lake_it_is_near() -> None:
    def kept(place_id: str, lat: float, lon: float) -> dict[str, Any]:
        return {"id": place_id, "name": place_id, "lat": lat, "lon": lon, "icon": "waves"}

    lake = listed_beach("lake", 43.09, -0.05, None)
    near = opened("e3", [lake], saved=[kept("mine", 43.095, -0.05)])  # 0.6 km from it
    assert "Vagues" not in near["sheets"]["mine"] and "Marée" not in near["sheets"]["mine"]
    # 3 km from it, the place may be by the sea and not in the list: nothing is taken away
    assert "Vagues" in opened("e4", [lake], saved=[kept("mine", 43.117, -0.05)])["sheets"]["mine"]
    sea = opened("e5", [listed_beach("sea", 43.483, -1.559, 0)], saved=[kept("mine", 43.493, -1.559)])
    assert "Marée : PM" in sea["sheets"]["mine"]
    # the page is drawn again once its tide is read: who it comes from is under the map, the layer of the towns on or off
    assert sea["own"] == 1 and near["credits"]["own"] is None
    assert sea["credits"] == {"layer": "Weather: test. Tide: test.", "off": None, "own": "Tide: test.", "both": "Weather: test. Tide: test."}


def test_a_beach_without_a_surf_spot_near_has_no_button_and_says_while_its_sea_is_read() -> None:
    page = render(town=beach(extra=None))["page"]
    assert "data-open-sea" not in page and "Lecture de la mer de cette plage…" in text(page)
    page = render(town=beach(extra=None, extraFailed=True, weather=None))["page"]
    words = text(page)
    assert "Pas encore lu : nouvel essai dans une minute." in words and "Lecture de la météo de ce point…" in words and "ville" not in words


def ski(**more: Any) -> dict[str, Any]:
    return {"id": "ski-chamonix-0c1d", "name": "Les Grands Montets", "lat": 45.96, "lon": 6.96, "kind": "ski_area", "weather": BIARRITZ, **more}


MOUNTAIN = {"top_m": 3275, "base_m": 1235, "top": {"current": {"temp_c": -9.6}}, "base": {"current": {"temp_c": 1.2}}, "snow": SNOW,
            "area": {"id": "ski-chamonix-0c1d", "name": "Les Grands Montets"}}


def test_the_sheet_of_a_ski_area_has_its_altitudes_the_temperature_and_the_snow_there() -> None:
    page = render(town=ski(extra=MOUNTAIN, mountain=True))["page"]
    words = text(page)
    levels = sorted(SNOW["levels"], key=lambda level: level["elevation_m"])
    assert "Les Grands Montets Domaine skiable · Maintenant ·" in words
    assert "Sommet 3 275 m -10° · Pied 1 235 m 1°" in words.replace("−", "-")
    depth = lambda cm: f"{cm / 100:.2f} m".replace(".", ",") if cm >= 100 else f"{cm} cm"  # noqa: E731
    assert f"Neige : {depth(levels[-1]['depth_cm'])} en haut, {depth(levels[0]['depth_cm'])} en bas (" in words
    assert '<button class="go" data-open-mountain="ski-chamonix-0c1d">' in page and ">Montagne</span>" in page
    # without the Mountain page, no button; an area without an altitude says so
    assert "data-open-mountain" not in render(town=ski(extra=MOUNTAIN, mountain=False))["page"]
    assert "Ce domaine n’a pas d’altitude connue." in text(render(town=ski(extra={**MOUNTAIN, "top_m": None}, mountain=True))["page"])
    assert "Lecture des altitudes de ce domaine…" in text(render(town=ski(extra=None, mountain=True))["page"])


SHEET = r"""
  const card = Object.create(VigieCard.prototype);
  const asked = [];
  Object.assign(card, { _lang: 'fr', _page: 'map', _at: i.at || null, _station: i.station || 0, _config: { type: 'custom:vigie-card', entry_id: 'e1', _pages: i.pages, stations: i.stations || [] },
    _mapData: { spots: i.spots }, _places: { list: i.bathing }, _renderSoon() {}, _render() {}, _fetchMountain() { asked.push(stationAsk(this._stationNow())); },
    _hass: { callWS: async (m) => { asked.push(m); return i.answer; } } });
  const t = i.town;
  const more = card._placeSheetOf(t, t.id);
  await card._fetchPlaceSheet({ ...t });
  const kept = card._placeSheetOf(t, t.id);
  let mountain = null;
  if (t.kind === 'ski_area') {
    card._mapSel = { kind: 'town', id: t.id, town: t };
    card._mapOpenMountain(t.id);
    mountain = { page: card._page, station: card._station, stations: stationsOf(card._config).map((s) => s.ski_area || s.name) };
    if (i.switchTo !== undefined) card._station = i.switchTo; // another station chosen on the page (its tab)
    card._page = 'map';
    card._dropTemps();
  }
  for (const h of (card._placeSheetTimers || new Map()).values()) clearTimeout(h);
  return { more, kept: { extra: !!kept.extra, failed: kept.extraFailed }, asked, mountain, after: { temp: card._tempStation, station: card._station } };
"""


def test_the_sheet_of_a_beach_finds_its_surf_spot_and_its_bathing_site_and_reads_its_sea_once() -> None:
    spots = [{"id": "far", "name": "Loin", "lat": 43.53, "lon": -1.5586}, {"id": "near", "name": "Près", "lat": 43.47, "lon": -1.5586}]
    bathing = [{"id": "b-near", "type": "bathing", "name": "Près", "quality": "good", "lat": 43.48, "lon": -1.5586},
               {"id": "b-unknown", "type": "bathing", "name": "Sans classe", "quality": None, "lat": 43.4832, "lon": -1.5586},
               {"id": "b-port", "type": "port", "name": "Port", "quality": "excellent", "lat": 43.4832, "lon": -1.5586}]
    t = {"id": "beach-grande-plage-0a1b", "name": "Grande Plage", "lat": 43.4832, "lon": -1.5586, "kind": "beach"}
    got = run(SHEET, {"town": t, "pages": ["home", "sea", "map"], "spots": spots, "bathing": bathing, "answer": SEA})
    assert got["more"]["spot"]["id"] == "near" and 1.4 < got["more"]["spot"]["km"] < 1.5
    alone = run(SHEET, {"town": t, "pages": ["sea", "map"], "spots": spots[:1], "bathing": [], "answer": SEA})
    assert alone["more"]["spot"] is None  # the other alone, 5.2 km away: too far for the Beach button
    assert got["more"]["bathing"]["id"] == "b-near" and got["more"]["extra"] is None
    far = [{"id": "b-far", "type": "bathing", "name": "Loin", "quality": "excellent", "lat": 43.4724, "lon": -1.5586}]  # 1.2 km
    assert run(SHEET, {"town": t, "pages": ["map"], "spots": [], "bathing": far, "answer": SEA})["more"]["bathing"] is None
    assert got["asked"] == [{"type": "vigie/card/data_at", "lat": 43.4832, "lon": -1.5586, "entry_id": "e1"}]
    assert got["kept"] == {"extra": True, "failed": False}
    # a card without the Sea page has no spot for its beaches, nor one that shows a place chosen (it has no Sea page then)
    assert run(SHEET, {"town": t, "pages": ["home", "map"], "spots": spots, "bathing": [], "answer": SEA})["more"]["spot"] is None
    chosen = run(SHEET, {"town": t, "pages": ["home", "sea", "map"], "at": {"id": "p1", "name": "Ailleurs"}, "spots": spots, "bathing": [], "answer": SEA})
    assert chosen["more"]["spot"] is None
    # a sea that could not be read: said, and kept for nothing
    failed = run(SHEET, {"town": {**t, "id": "beach-other-0000"}, "pages": ["map"], "spots": [], "bathing": [], "answer": None})
    assert failed["kept"] == {"extra": False, "failed": True}


def test_a_ski_area_opens_the_mountain_page_on_itself_until_another_page_is_chosen() -> None:
    t = {"id": "ski-chamonix-0c1d", "name": "Les Grands Montets", "lat": 45.96, "lon": 6.96, "kind": "ski_area"}
    st = {"name": "Chez moi", "latitude": 45.1, "longitude": 6.1, "top_m": 2000}
    got = run(SHEET, {"town": t, "pages": ["home", "map", "mountain"], "stations": [st], "spots": [], "bathing": [], "answer": MOUNTAIN})
    assert got["more"] == {"id": t["id"], "extra": None, "extraFailed": False, "mountain": True}
    assert got["asked"][0] == {"type": "vigie/card/mountain", "lat": 45.96, "lon": 6.96, "ski_area": t["id"], "entry_id": "e1"}
    assert got["mountain"] == {"page": "mountain", "station": 1, "stations": ["Chez moi", t["id"]]}
    assert got["asked"][1] == {"lat": 45.96, "lon": 6.96, "ski_area": t["id"], "name": "Les Grands Montets"}  # its altitudes, those of the area
    assert got["after"] == {"temp": None, "station": 0}  # back on the Map page: the station shown before it
    second = {"name": "Ailleurs", "latitude": 44.9, "longitude": 6.6, "top_m": 2400}
    got = run(SHEET, {"town": t, "pages": ["map", "mountain"], "stations": [st, second], "station": 1, "spots": [], "bathing": [], "answer": MOUNTAIN})
    assert got["mountain"]["station"] == 2 and got["after"] == {"temp": None, "station": 1}  # the second one, shown before
    # another station chosen on the page while the area's was shown: it stays
    got = run(SHEET, {"town": t, "pages": ["map", "mountain"], "stations": [st, second], "station": 1, "switchTo": 0, "spots": [], "bathing": [], "answer": MOUNTAIN})
    assert got["after"] == {"temp": None, "station": 0}
    # a station of the card on that ski area is the one shown, without a station of its own
    own = {"name": "Grands Montets", "latitude": 45.95, "longitude": 6.97, "ski_area": t["id"]}
    got = run(SHEET, {"town": t, "pages": ["mountain", "map"], "stations": [st, own], "spots": [], "bathing": [], "answer": MOUNTAIN})
    assert got["mountain"] == {"page": "mountain", "station": 1, "stations": ["Chez moi", t["id"]]}
    assert got["after"] == {"temp": None, "station": 0}  # and back, the station shown before it
    assert run(SHEET, {"town": t, "pages": ["map"], "spots": [], "bathing": [], "answer": MOUNTAIN})["more"]["mountain"] is False


SHEETS = r"""
  // Two sheets opened one after the other: the first read slowly and well, the second not read.
  const card = Object.create(VigieCard.prototype);
  const asked = [];
  let release = null;
  Object.assign(card, { _lang: 'fr', _page: 'map', _config: { type: 'custom:vigie-card', entry_id: 'e1', _pages: ['map'] }, _mapData: { spots: [] },
    _places: { list: [] }, _renderSoon() {}, _render() {},
    _hass: { callWS: (m) => { asked.push(m.lat); return m.lat === i.a.lat ? new Promise((r) => { release = () => r(i.answer); }) : Promise.reject({ code: 'timeout' }); } } });
  const a = card._fetchPlaceSheet({ ...i.a });
  card._fetchPlaceSheet({ ...i.a }); // its sheet closed and opened again while it is read: not asked twice
  card._mapSel = { kind: 'town', id: i.b.id, town: i.b };
  await card._fetchPlaceSheet({ ...i.b });
  release();
  await a;
  const armed = [...card._placeSheetTimers.keys()];
  for (const h of card._placeSheetTimers.values()) clearTimeout(h);
  return { asked, armed };
"""


def test_a_sheet_read_late_leaves_the_retry_of_another_alone_and_a_place_is_read_once_at_a_time() -> None:
    a = {"id": "beach-a-0001", "name": "A", "lat": 43.48, "lon": -1.56, "kind": "beach"}
    b = {"id": "beach-b-0002", "name": "B", "lat": 43.39, "lon": -1.66, "kind": "beach"}
    got = run(SHEETS, {"a": a, "b": b, "answer": SEA})
    assert got["asked"] == [43.48, 43.39]
    assert [k.split("|")[-1] for k in got["armed"]] == [b["id"]]  # B's retry, still armed after A came


DISCONNECTED = r"""
  // A sheet that could not be read, on a card taken off the screen: not read again.
  const card = Object.create(VigieCard.prototype);
  let asks = 0;
  Object.assign(card, { _lang: 'fr', _page: 'map', _config: { type: 'custom:vigie-card', entry_id: 'e1', _pages: ['map'] }, _renderSoon() {}, _render() {},
    _unsubscribeForecast() {}, _unsubscribeKept() {}, _unsubscribeSaved() {}, _radarStop() {},
    _hass: { callWS: async () => { asks += 1; throw { code: 'timeout' }; } } });
  card._mapSel = { kind: 'town', id: i.t.id, town: i.t };
  await card._fetchPlaceSheet({ ...i.t });
  const armed = card._placeSheetTimers.size;
  globalThis.clearInterval = globalThis.clearInterval || (() => {}); // the page's timers, none here (Node's context has none)
  card.disconnectedCallback();
  return { asks, armed, left: card._placeSheetTimers.size };
"""


def test_a_card_off_the_screen_reads_no_sheet_again() -> None:
    t = {"id": "beach-a-0001", "name": "A", "lat": 43.48, "lon": -1.56, "kind": "beach"}
    assert run(DISCONNECTED, {"t": t}) == {"asks": 1, "armed": 1, "left": 0}  # and the script ends: no timer left behind


IN_FLIGHT = r"""
  // A sheet being read when the card leaves the screen, its read failing then; back on the screen, the sheet is read again.
  const card = Object.create(VigieCard.prototype);
  const asks = [];
  let fail = null;
  Object.assign(card, { _lang: 'fr', _page: 'map', _config: { type: 'custom:vigie-card', entry_id: 'e1', _pages: ['map'] }, _renderSoon() {}, _render() {},
    _unsubscribeForecast() {}, _unsubscribeKept() {}, _unsubscribeSaved() {}, _radarStop() {},
    _hass: { callWS: (m) => { asks.push(m.type); return new Promise((_, no) => { fail = () => no({ code: 'timeout' }); }); } } });
  globalThis.clearInterval = globalThis.clearInterval || (() => {}); // the page's timers, none here (Node's context has none)
  card._mapSel = { kind: 'town', id: i.t.id, town: { name: i.t.name, lat: i.t.lat, lon: i.t.lon, kind: i.t.kind } };
  const reading = card._fetchPlaceSheet({ ...i.t });
  card.disconnectedCallback();
  fail();
  await reading;
  const off = card._placeSheetTimers.size;
  card._offScreen = false; // what connectedCallback does last, then:
  const again = card._fetchPlaceSheet === undefined ? null : card._placeSheetAgain();
  fail();
  await again;
  const on = card._placeSheetTimers.size;
  for (const h of card._placeSheetTimers.values()) clearTimeout(h);
  return { asks, off, on };
"""


def test_a_sheet_read_while_the_card_leaves_the_screen_arms_no_retry_and_is_read_again_when_it_is_back() -> None:
    t = {"id": "ski-a-0001", "name": "A", "lat": 45.9, "lon": 6.9, "kind": "ski_area"}
    assert run(IN_FLIGHT, {"t": t}) == {"asks": ["vigie/card/mountain", "vigie/card/mountain"], "off": 0, "on": 1}
