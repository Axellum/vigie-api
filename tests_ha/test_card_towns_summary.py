"""The pills of the card's Map page at the moment "now" from the API's summary of the towns (``GET /v1/towns/weather``, through
``vigie/card/towns`` with ``now``), as the website draws them (vigie-web ``townLayer.svelte.ts``): a cell the summary holds is drawn
from its row, the others and every other moment from the forecast read in full, and the sheet of a town reads its forecast.

The rows are what the integration makes (``towns.summary_rows``) of a real answer of the public instance
(``townsweather_2026-12-19.json``), their time moved to the clock of the recorded forecasts (``points_basque_2026-11-28.json``) so
that both can be drawn at one instant. The page is drawn by Node outside a browser, as in ``test_card_towns.py``.
"""

from __future__ import annotations

import re
import shutil

import pytest

from custom_components.vigie.towns import summary_rows

from .conftest import recorded
from .test_card_map import render
from .test_card_season import text
from .test_card_towns import NOW, WEATHER, run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

ROWS = {f"{lat:.2f},{lon:.2f}": {**row, "time_utc": NOW - 600} for (lat, lon), row in (summary_rows(recorded("townsweather_2026-12-19.json")) or {}).items()}

HARNESS = r"""
  // A map whose pixels are degrees, as in test_card_towns.py: x = (lon + 2) * 400, y = (44 - lat) * 400.
  const project = ([lon, lat]) => ({ x: (lon + 2) * 400, y: (44 - lat) * 400 });
  const features = i.features.map((f) => ({ properties: f.p, geometry: { type: 'Point', coordinates: [f.lon, f.lat] } }));
  const asked = [], sources = { pins: { data: null, setData(d) { this.data = d; } } }, images = {};
  const map = { getZoom: () => 10, project, getSource: (id) => sources[id], hasImage: (id) => id in images, addImage: (id) => { images[id] = 1; },
    getStyle: () => ({ layers: [{ id: 'label_village', type: 'symbol', source: 'openmaptiles', 'source-layer': 'place' }] }),
    querySourceFeatures: (source, o) => (source === 'openmaptiles' && o.sourceLayer === 'place' ? features : []) };
  let html = '';
  const kids = [];
  const box = { clientWidth: 400, clientHeight: 500, get children() { return kids; },
    set innerHTML(h) { html = h; kids.length = 0; for (let n = h.split('<button').length - 1; n > 0; n--) kids.push({ style: {} }); } };
  const card = Object.create(VigieCard.prototype);
  const key = (lat, lon) => `${lat.toFixed(2)},${lon.toFixed(2)}`;
  Object.assign(card, { _gl: map, _lang: 'fr', _page: 'map', _render() {}, _renderSoon() {}, _mapBox: { querySelector: (s) => (s === '.carte-towns' ? box : null) },
    _config: { type: 'custom:vigie-card', entry_id: 'e1' },
    _hass: { callWS: async (m) => {
      asked.push(m);
      if (m.now && i.old) { const err = new Error('extra keys not allowed'); err.code = 'invalid_format'; throw err; }
      return { language: 'fr', attribution: m.now ? 'Résumé' : 'Points', retry_s: 300, paused: false,
        towns: m.at.map(([lat, lon]) => {
          const row = i.rows[key(lat, lon)] || null, weather = i.weather[key(lat, lon)] || null;
          return m.now ? { lat, lon, weather: row ? null : weather, now: row } : { lat, lon, weather };
        }) };
    } } });
  card._mapC = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
  const settle = () => new Promise((r) => setTimeout(r, 0));
  const pills = () => [...html.matchAll(/aria-label="([^"]+)"/g)].map((x) => x[1]);
"""

FEATURES = [
    {"p": {"class": "city", "name": "Baiona", "name:fr": "Bayonne", "rank": 4}, "lon": -1.4748, "lat": 43.52},  # 43.5, -1.45: not in the summary
    {"p": {"class": "city", "name": "Dax", "rank": 5}, "lon": -1.0536, "lat": 43.676},  # 43.7, -1.05: in the summary
    {"p": {"class": "village", "name": "Ciboure", "rank": 12}, "lon": -1.67, "lat": 43.38},  # 43.4, -1.65: in the summary
]


def test_now_comes_from_the_summary_and_another_moment_from_the_forecast() -> None:
    out = run(HARNESS + """
      card._mapTowns(); await settle();
      const now = { asked: asked.map((m) => ({ now: !!m.now, at: m.at })), pills: pills(), attribution: card._townsAttr };
      card._mapTowns(); await settle();                          // the same towns in view: not asked again
      const again = asked.length;
      card._townMoment = 1; card._fetchTowns(); await settle();  // 3 hours later: the forecasts, read in full
      card._pillKey = null; card._mapTownsLayout();
      const later = { asked: asked.slice(again).map((m) => ({ now: !!m.now, at: m.at })), pills: pills() };
      card._townMoment = 0; card._pillKey = null; card._mapTownsLayout(); // back to "now": the forecasts read are fresh, they draw it
      return { now, again, later, back: pills() };
    """, {"features": FEATURES, "weather": WEATHER, "rows": ROWS})
    assert out["now"]["asked"] == [{"now": True, "at": [[43.5, -1.45], [43.7, -1.05], [43.4, -1.65]]}] and out["again"] == 1
    dax, ciboure = ROWS["43.70,-1.05"], ROWS["43.40,-1.65"]
    bayonne = WEATHER["43.50,-1.45"]["current"]
    # Bayonne from its forecast; Dax and Ciboure from their rows: the temperature, the model's rain of 3 hours, the gust
    assert out["now"]["pills"] == [
        f"Bayonne : {round(bayonne['temp_c'])}°",
        f"Dax : {round(dax['temp_c'])}°, pluie {str(dax['rain_3h_mm']).replace('.', ',')} mm",
        f"Ciboure : {round(ciboure['temp_c'])}°, pluie {str(ciboure['rain_3h_mm']).replace('.', ',')} mm, rafales {round(ciboure['gust_kmh'])} km/h",
    ]
    assert out["now"]["attribution"] == "Résumé"
    # another moment asks every cell in full, without `now`
    assert out["later"]["asked"] == [{"now": False, "at": [[43.5, -1.45], [43.7, -1.05], [43.4, -1.65]]}]
    assert [re.sub(r" :.*", "", p) for p in out["later"]["pills"]] == ["Bayonne", "Dax", "Ciboure"]
    assert "pluie" not in " ".join(out["later"]["pills"])  # the recorded forecasts are dry
    # back to "now", the fresh forecasts draw it: the same rule of rain (the model's 3 hours), from the forecast
    assert out["back"][1] == f"Dax : {round(WEATHER['43.70,-1.05']['current']['temp_c'])}°"


def test_an_integration_without_the_summary_is_asked_as_before() -> None:
    out = run(HARNESS + """
      card._mapTowns(); await settle(); await settle();
      return { asked: asked.map((m) => !!m.now), off: !!card._townsNowOff, pills: pills() };
    """, {"features": FEATURES, "weather": WEATHER, "rows": ROWS, "old": True})
    assert out["asked"] == [True, False] and out["off"] is True  # refused once, then asked as before
    assert [re.sub(r" :.*", "", p) for p in out["pills"]] == ["Bayonne", "Dax", "Ciboure"]


def test_a_row_draws_its_sky_by_night_and_nothing_once_too_old() -> None:
    out = run("""
      const nowS = Math.floor(Date.now() / 1000), row = { time_utc: nowS - 600, temp_c: 4.2, weather_code: 0, is_day: false, wind_kmh: 12,
        wind_deg: 250, gust_kmh: 52, rain_3h_mm: null };
      return { night: townReadNow(row, nowS), day: townReadNow({ ...row, is_day: true }, nowS),
        old: townReadNow({ ...row, time_utc: nowS - 2 * 3600 - 1 }, nowS), edge: townReadNow({ ...row, time_utc: nowS - 2 * 3600 }, nowS),
        cold: townReadNow({ ...row, temp_c: null }, nowS) };
    """, {})
    assert out["night"] == {"kind": "lune", "temp": 4.2, "low": None, "rain": None, "wind": 52, "deg": 250}  # a rain not given: no drop
    assert out["day"]["kind"] == "soleil" and out["edge"] is not None
    assert out["old"] is None and out["cold"] is None


def test_the_sheet_of_a_town_drawn_from_the_summary_reads_its_forecast() -> None:
    out = run(HARNESS + """
      const t = { id: 'Dax@43.676,-1.054', name: 'Dax', lat: 43.676, lon: -1.0536 };
      card._mapSel = { kind: 'town', id: t.id, town: t };
      await card._fetchTownSheet(t);
      const k = `${card._mapKey()}|${cellKey(townCell(t.lat, t.lon))}`;
      await card._fetchTownSheet(t);  // read and fresh: not asked again
      return { asked: asked.map((m) => ({ now: !!m.now, at: m.at })), read: !!townsKept.get(k)?.weather, failed: card._townSheetFailed };
    """, {"features": FEATURES, "weather": WEATHER, "rows": ROWS})
    assert out["asked"] == [{"now": False, "at": [[43.7, -1.05]]}] and out["read"] is True and out["failed"] is None
    loading = render(town={"name": "Dax", "lat": 43.676, "lon": -1.0536, "weather": None})["page"]
    assert "Dax Lecture de la météo de cette ville…" in text(loading) and "data-sheet-close" in loading
    failed = render(town={"name": "Dax", "lat": 43.676, "lon": -1.0536, "weather": None, "failed": True}, lang="en")["page"]
    assert "Dax The weather of this town could not be read." in text(failed)
