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
      const towns = m.at.map(([lat, lon]) => {
        const row = i.rows[key(lat, lon)] || null, weather = i.weather[key(lat, lon)] || null, beside = row && (i.both || []).includes(key(lat, lon));
        const age = weather && i.age ? { age_s: i.age[key(lat, lon)] ?? 0 } : {};  // how old the integration's reading is
        return m.now ? { lat, lon, weather: row && !beside ? null : weather, now: row, ...(row && !beside ? {} : age) } : { lat, lon, weather, ...age };
      });
      // the integration's credit: the summary's for its rows, joined to the one of /v1/points when a forecast read in full is drawn
      const attribution = !m.now ? 'Points' : towns.some((t) => t.weather) ? 'Résumé | Points' : 'Résumé';
      return { language: 'fr', attribution, retry_s: 300, paused: false, towns };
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
    assert out["now"]["attribution"] == "Résumé | Points"  # Bayonne is drawn from its forecast: both credits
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


def test_the_rain_of_now_read_in_full_is_the_nowcast_then_the_model_as_on_the_website() -> None:
    # vigie-web `nowcastRainMm` (#332, #348): the 5-minute rates of the steps that end within the hour after now (a step not known
    # adds nothing), then the model's hours that start after the nowcast; without a step in that hour, the model's 3 hours alone.
    out = run("""
      const nowS = Math.floor(Date.now() / 1000), h0 = nowS - (nowS % 3600), s0 = nowS - (nowS % 300);
      const hours = [1.0, 1.0, 0.5].map((mm, k) => ({ time_utc: h0 + k * 3600, precipitation_mm: mm }));
      const w = (rn) => ({ rain_nowcast: rn }), r = (n, f) => Array.from({ length: n }, (_, k) => f(k));
      return {
        hour: townRain(w({ start_utc: s0, rate_5m_mm_h: r(12, () => 1.2) }), nowS, hours),
        half: townRain(w({ start_utc: nowS - 1800, rate_5m_mm_h: r(12, (k) => k) }), nowS, hours),
        two: townRain(w({ start_utc: s0, rate_5m_mm_h: r(24, (k) => k) }), nowS, hours),
        none: townRain(w(null), nowS, hours), empty: townRain(w({ start_utc: s0, rate_5m_mm_h: [] }), nowS, hours),
        hole: townRain(w({ start_utc: s0, rate_5m_mm_h: [1, null, ...r(10, () => 1)] }), nowS, hours),
        over: townRain(w({ start_utc: nowS - 3600 - 300, rate_5m_mm_h: r(12, () => 9) }), nowS, hours),
        late: townRain(w({ start_utc: s0 + 3900, rate_5m_mm_h: r(12, () => 9) }), nowS, hours),
        nostart: townRain(w({ rate_5m_mm_h: r(12, () => 9) }), nowS, hours),
        silent: townRain(w(null), nowS, hours.map((h) => ({ ...h, precipitation_mm: null }))),
        // the 3 hours by their time: 16 h missing is not replaced by 18 h; the hour of now missing, the hours after it
        gap: townReadAt({ current: { temp_c: 9 }, hourly: [hours[0], hours[2], { time_utc: h0 + 3 * 3600, precipitation_mm: 4 }] }, { kind: 'now' }, nowS).rain,
        nohour: townReadAt({ current: { temp_c: 9 }, hourly: hours.slice(1) }, { kind: 'now' }, nowS).rain };
    """, {})
    # 12 steps from the 5 minutes now is in (the clock is 4 min 56 s into it): all end within the hour, 1.2 mm/h for 5 minutes
    # each (0.1 mm); the nowcast ends at 16:45 UTC, so the model's 17 h (0.5 mm) follows, not its 15 and 16 h
    assert out["hour"] == pytest.approx(1.2 + 0.5)
    # started 30 minutes ago: the steps 6 to 11 end after now (6+7+...+11 = 51 mm/h of 5 minutes); then 17 h only
    assert out["half"] == pytest.approx(51 * 5 / 60 + 0.5)
    # two hours of nowcast: only the first twelve steps end within the hour (0+...+11 = 66); it outlasts the model's 3 hours
    assert out["two"] == pytest.approx(66 * 5 / 60)
    # a step not known adds nothing: 11 steps of 1 mm/h for 5 minutes, then 17 h
    assert out["hole"] == pytest.approx(11 * 5 / 60 + 0.5)
    for key in ("none", "empty", "over", "late", "nostart"):
        assert out[key] == pytest.approx(2.5), key  # the model's 3 hours
    assert out["silent"] is None  # no hour says the rain: none made up
    assert out["gap"] == pytest.approx(1.5) and out["nohour"] == pytest.approx(1.5)


def test_a_pill_drawn_from_the_summary_takes_the_nowcast_once_its_cell_is_read_in_full() -> None:
    dax = WEATHER["43.70,-1.05"]
    h0 = NOW - NOW % 3600  # 15 h UTC: the hour of now, then 16 and 17 h
    rain = {h0: 1.0, h0 + 3600: 1.0, h0 + 7200: 0.5}
    hours = [{**h, "precipitation_mm": rain.get(h["time_utc"], 0.0)} for h in dax["hourly"]]
    assert sum(h["precipitation_mm"] for h in hours) == 2.5 and dax["rain_nowcast"]["start_utc"] == NOW - NOW % 300
    weather = {**WEATHER, "43.70,-1.05": {**dax, "hourly": hours,
                                          "rain_nowcast": {**dax["rain_nowcast"], "rate_5m_mm_h": [1.2] * 12}}}  # 0.1 mm a step
    out = run(HARNESS + """
      card._mapTowns(); await settle();
      const first = pills();
      card._townMoment = 1; card._fetchTowns(); await settle();  // another moment reads the cells in full
      card._townMoment = 0; card._pillKey = null; card._mapTownsLayout();
      return { first, back: pills() };
    """, {"features": FEATURES, "weather": weather, "rows": ROWS})
    row = ROWS["43.70,-1.05"]
    # first the model's 3 hours of the summary; then, read in full and fresh, the nowcast's hour (1.2 mm) and the model's 17 h
    # (0.5 mm), as on the website: neither the summary's figure nor the model's 2.5 mm
    assert out["first"][1] == f"Dax : {round(row['temp_c'])}°, pluie {str(row['rain_3h_mm']).replace('.', ',')} mm"
    assert out["back"][1] == f"Dax : {round(dax['current']['temp_c'])}°, pluie 1,7 mm"


def test_a_forecast_the_integration_kept_never_draws_now_over_the_summary() -> None:
    # The integration serves a cell it kept (from the disk after a restart, up to 3 hours) at once and reads it again behind,
    # saying how old it is (`age_s`): at "now" the summary's row stays drawn until a reading of less than 15 minutes comes, and
    # the sheet asks again meanwhile.
    dax = WEATHER["43.70,-1.05"]
    weather = {**WEATHER, "43.70,-1.05": {**dax, "rain_nowcast": {**dax["rain_nowcast"], "rate_5m_mm_h": [1.2] * 12}}}
    out = run(HARNESS + """
      const realTimeout = setTimeout, timers = [];   // the sheet's next ask is noted, not waited for
      setTimeout = (f, ms) => (ms ? (timers.push(ms), 0) : realTimeout(f, ms));
      card._mapTowns(); await settle();
      const t = { id: 'Dax@43.676,-1.054', name: 'Dax', lat: 43.676, lon: -1.0536 };
      card._mapSel = { kind: 'town', id: t.id, town: t };
      const seen = () => { card._pillKey = null; card._mapTownsLayout(); return pills()[1]; };
      const first = seen();
      await card._fetchTownSheet(t);                 // served what was kept, 50 minutes old
      const kept = seen(), sheet = !!townsKept.get(`${card._mapKey()}|${cellKey(townCell(t.lat, t.lon))}`)?.weather, later = [...timers];
      i.age['43.70,-1.05'] = 0;                      // read again behind
      await card._fetchTownSheet(t);                 // the sheet still open asks again: now a reading of now
      const fresh = seen(), n = asked.length;
      await card._fetchTownSheet(t);                 // fresh: not asked again
      return { first, kept, sheet, later, fresh, asked: asked.map((m) => !!m.now), again: asked.length - n, timers };
    """, {"features": FEATURES, "weather": weather, "rows": ROWS, "age": {"43.70,-1.05": 3000}})
    row = ROWS["43.70,-1.05"]
    from_row = f"Dax : {round(row['temp_c'])}°, pluie {str(row['rain_3h_mm']).replace('.', ',')} mm"
    assert out["first"] == from_row and out["sheet"] is True  # the sheet has the kept forecast to show
    assert out["kept"] == from_row  # not the older reading, though it was just received
    assert 60_000 in out["later"]  # asked again when the integration says (its 300 s, a minute at most while the sheet is open)
    assert out["fresh"] == f"Dax : {round(dax['current']['temp_c'])}°, pluie 1,2 mm"  # the nowcast's hour (the recorded hours are dry)
    assert out["asked"] == [True, False, False] and out["again"] == 0


def test_a_second_card_served_by_what_the_first_one_read_wakes_up_when_it_is_old() -> None:
    # Two cards of a dashboard share what they read: the second one asks nothing, and still asks again once that is old (it
    # was never woken before: its pills stayed drawn from rows of two hours ago).
    out = run(HARNESS + """
      card._mapTowns(); await settle();
      const n = asked.length, two = Object.create(VigieCard.prototype);
      Object.assign(two, { _gl: map, _lang: 'fr', _page: 'map', _render() {}, _renderSoon() {}, _mapBox: card._mapBox, _config: card._config,
        _hass: card._hass, _mapC: card._mapC });
      two._mapTowns(); await settle();
      const next = two._townsNextAt ?? null, served = asked.length - n;
      __now += 15 * 60 * 1000 + 1;
      const due = Date.now() >= (two._townsNextAt || Infinity);   // what the card's minute (_idle) looks at
      if (due) { two._fetchTowns(true); await settle(); }
      return { next, served, due, after: asked.length - n };
    """, {"features": FEATURES, "weather": WEATHER, "rows": ROWS})
    assert out["served"] == 0 and out["next"] == NOW * 1000 + 15 * 60 * 1000
    assert out["due"] is True and out["after"] == 1


def test_a_sheet_the_integration_cannot_read_yet_says_so_and_is_not_asked_every_minute() -> None:
    # The hour's share of the public server used up: the sheet says the town could not be read, asks again when the integration
    # says (a quarter of an hour at most), and not once the screen has left the Map page.
    out = run(HARNESS + """
      const realTimeout = setTimeout, timers = [];
      setTimeout = (f, ms) => (ms ? (timers.push([ms, f]), 0) : realTimeout(f, ms));
      card._mapTowns(); await settle();
      const t = { id: 'Dax@43.676,-1.054', name: 'Dax', lat: 43.676, lon: -1.0536 };
      card._mapSel = { kind: 'town', id: t.id, town: t };
      card._hass.callWS = async (m) => { asked.push(m); return { towns: m.at.map(([lat, lon]) => ({ lat, lon, weather: null })), retry_s: 3000, paused: true }; };
      const n = asked.length;
      await card._fetchTownSheet(t);
      const failed = card._townSheetFailed === t.id, waits = timers.map(([ms]) => ms);
      card._page = 'home';                       // the screen went back to the Accueil
      for (const [, f] of timers.splice(0)) f();
      await settle();
      return { failed, waits, asked: asked.length - n, timers: timers.length };
    """, {"features": FEATURES, "weather": WEATHER, "rows": ROWS})
    assert out["failed"] is True and out["waits"] == [900_000]
    assert out["asked"] == 1 and out["timers"] == 0


def test_a_forecast_drawn_at_now_beside_a_row_is_drawn_again_once_it_is_fifteen_minutes_old() -> None:
    # The integration serves Dax's forecast beside its row while it is fresh, read 14 minutes ago: the pills are drawn again
    # when it turns 15 minutes old (the row draws "now" then), not at the next ask of the integration (its 300 s).
    dax = WEATHER["43.70,-1.05"]
    weather = {**WEATHER, "43.70,-1.05": {**dax, "rain_nowcast": {**dax["rain_nowcast"], "rate_5m_mm_h": [1.2] * 12}}}
    out = run(HARNESS + """
      card._mapTowns(); await settle();
      const seen = () => { card._pillKey = null; card._mapTownsLayout(); return pills()[1]; };
      const first = seen(), next = card._townsNextAt;
      __now = next;  // the card's minute (_idle) may fall right on it
      i.both = [];  // the integration serves the forecast beside the row only while it is fresh
      const due = Date.now() >= (card._townsNextAt || Infinity);  // what the card's minute (_idle) looks at
      if (due) { card._fetchTowns(true); await settle(); }
      return { first, next, due, later: seen() };
    """, {"features": FEATURES, "weather": weather, "rows": ROWS, "both": ["43.70,-1.05"], "age": {"43.70,-1.05": 840}})
    row = ROWS["43.70,-1.05"]
    assert out["first"] == f"Dax : {round(dax['current']['temp_c'])}°, pluie 1,2 mm"  # the fresh forecast and its nowcast
    assert out["next"] == (NOW + 60) * 1000 + 1 and out["due"] is True  # just past its 15 minutes
    assert out["later"] == f"Dax : {round(row['temp_c'])}°, pluie {str(row['rain_3h_mm']).replace('.', ',')} mm"


def test_a_sheet_opened_again_keeps_one_chain_of_asks() -> None:
    out = run(HARNESS + """
      const realTimeout = setTimeout, live = new Map(); let id = 0;   // the sheet's asks are noted, not waited for
      setTimeout = (f, ms) => { if (!ms) return realTimeout(f, ms); id += 1; live.set(id, ms); return id; };
      clearTimeout = (k) => { live.delete(k); };
      card._mapTowns(); await settle();
      const t = { id: 'Dax@43.676,-1.054', name: 'Dax', lat: 43.676, lon: -1.0536 };
      card._mapSel = { kind: 'town', id: t.id, town: t };
      card._hass.callWS = async (m) => ({ towns: m.at.map(([lat, lon]) => ({ lat, lon, weather: null })), retry_s: 3000, paused: true });
      for (let k = 0; k < 3; k++) await card._fetchTownSheet(t);  // opened three times
      return { waiting: [...live.values()] };
    """, {"features": FEATURES, "weather": WEATHER, "rows": ROWS})
    assert out["waiting"] == [900_000]


def test_a_reading_that_does_not_say_day_or_night_takes_the_sun_of_its_cell() -> None:
    # Biarritz on 2026-11-28: day at 15:50 UTC, night at 19:50 UTC.
    out = run("""
      const nowS = Math.floor(Date.now() / 1000), night = nowS + 4 * 3600, cell = { lat: 43.5, lon: -1.55 };
      const row = (t, said) => ({ temp_c: 9, weather_code: 0, time_utc: t - 600, ...cell, ...(said === undefined ? {} : { is_day: said }) });
      const kind = (t, said) => townReadNow(row(t, said), t).kind;
      const hour = (t, said) => ({ time_utc: t - (t % 3600), temp_c: 9, weather_code: 0, ...(said === undefined ? {} : { is_day: said }) });
      const full = (t, said) => townReadAt({ ...cell, current: { temp_c: 9, weather_code: 0 }, hourly: [hour(t, said)] }, { kind: 'now' }, t).kind;
      keepTowns('k', [{ lat: 43.5, lon: -1.55, weather: null, now: { temp_c: 9 } }], Date.now(), true);
      return { night: [kind(night), kind(night, false), kind(night, true)], day: [kind(nowS), kind(nowS, true)],
        fullNight: [full(night), full(night, false)], kept: townsNowKept.get('k|43.50,-1.55')?.row };
    """, {})
    assert out["night"][0] == out["night"][1] == out["night"][2] != out["day"][0]  # the Sun at now, whatever a reading before it said
    assert out["day"][0] == out["day"][1]
    assert out["fullNight"][0] == out["fullNight"][1]
    assert out["kept"]["lat"] == 43.5 and out["kept"]["lon"] == -1.55  # the row keeps its cell, for the Sun


def test_a_town_at_now_follows_its_sun_as_its_sheet_does() -> None:
    # The weather the integration gives of a town does not say where it is (`town_weather`): its pill showed a moon up to an hour
    # after the sunrise, and its sheet the sun. Biarritz on 2026-11-28, 19:50 UTC, in an hour that says day.
    out = run("""
      const nowS = Math.floor(Date.now() / 1000) + 4 * 3600, town = { lat: 43.48, lon: -1.56 };
      const weather = { ...i.weather, current: { ...i.weather.current, weather_code: 0 }, hourly: [{ time_utc: nowS - (nowS % 3600), temp_c: 9, weather_code: 0, is_day: true }] };
      const at = (w, row) => townAt(w && { weather: w, at: nowS * 1000 }, row && { row }, { kind: 'now' }, nowS, nowS * 1000, town).kind;
      return { place: 'lat' in weather, full: at(weather, null), row: at(null, { temp_c: 9, weather_code: 0, is_day: true, time_utc: nowS - 3600, ...town }),
        day: atNight(wmoKind(0), true), night: atNight(wmoKind(0), false) };
    """, {"weather": WEATHER})
    assert out["place"] is False
    assert out["full"] == out["row"] == out["night"] != out["day"]
