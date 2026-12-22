// The online demo of the Home Assistant card: the card of the integration (`vigie-card.js`, copied next to this page when it is
// published), drawn without Home Assistant. The page plays the part of Home Assistant for it, as the widget page of vigie-web
// does: a `hass` object with the language and the theme, whose `callWS` answers the card's commands `vigie/card/data`,
// `vigie/card/mountain` (a station of the Mountain page), `vigie/card/beach` (a beach of the Sea page), `vigie/card/spots`
// (the spots near the place) and `vigie/card/place` (the Place page, in France) with answers recorded by `tools/record_card_demo.py` (`data/<place>.json`), and those of the Map
// page, the same for every place, `vigie/card/map` (every spot) and `vigie/card/places` (the places of the coast), from
// `data/map.json`, read when the page opens. The beaches kept by the Map page's star (`vigie/card/favorites`, `.../set` and
// `.../subscribe`) are a list of this page, for each place, kept until it is closed. The card's clock starts at the time of the
// record and runs from there, so "now", "the next hours" and "the rain in the hour" read as they did then. Nothing is asked of
// a Vigie instance from this page; the background of the Map page is OpenFreeMap's, as on the Vigie website (the page says it).
// The weather of the towns of the Map page (`vigie/card/towns`) comes from `data/towns.json`, read when the card asks for it:
// "now" for the towns of the API's summary (the main ones of the world), the coming hours and days for the towns around the
// three places. Its wind is not recorded: the card leaves that layer out, as with an older integration. Outside France the
// card shows the weather entity chosen in its editor: the page has one for such a place (`entity`), made from the weather of
// the same recorded answer, as Home Assistant would have one of its own.

const PLACES = [
  { id: 'biarritz', name: 'Biarritz', fr: 'plage', en: 'beach' },
  { id: 'chamonix', name: 'Chamonix', fr: 'montagne', en: 'mountains' },
  {
    id: 'tokyo',
    name: 'Tokyo',
    fr: 'monde',
    en: 'world',
    entity: 'weather.tokyo',
    // What the card does outside France, said beside the card.
    note: {
      fr: 'Hors de France, l’Accueil montre la météo d’une entité météo de Home Assistant, choisie dans l’éditeur : ici, une entité faite avec la même réponse enregistrée (météo : Open-Meteo). La page Détails vient de Météo-France : la carte la cache.',
      en: 'Outside France, the home page shows the weather of a Home Assistant weather entity, chosen in the editor: here, one made from the same recorded answer (weather: Open-Meteo). The Details page comes from Météo-France: the card hides it.',
    },
  },
];
// The styles of the forecasts of the home page, with the options of the card each is made of. The drawn sky first: it shows the
// most of the card. `clouds` is the card without any of these options.
const LOOKS = [
  {
    look: 'sky',
    fr: 'Ciel dessiné',
    en: 'Drawn sky',
    config: { days_style: 'sky', rain_style: 'ribbon', sky_animation: true, icon_style: 'badge', home_blocks: ['now', 'rain_hour', 'season', 'hours', 'days'] },
  },
  { look: 'clouds', fr: 'Nuages', en: 'Clouds', config: {} },
  { look: 'classic', fr: 'Classique', en: 'Classic', config: { hours_style: 'classic', days_style: 'classic' } },
];
const PAGES = ['home', 'details', 'place', 'sea', 'map', 'mountain'];
const CARD_HEIGHT = 824; // the size of the card in a sections view, at least (13 rows of the grid): it grows with a longer page
const MAP_RECORD = 'map'; // data/map.json
const TOWNS_RECORD = 'towns'; // data/towns.json
const MAX_BEACHES = 6; // the beaches kept at most, as the integration and the card (`MAX_BEACHES`)

// ---- the card's clock: the time of the record, running ----------------------------------------------------------------------
const RealDate = Date;
let shiftMs = 0;
class DemoDate extends RealDate {
  constructor(...args) {
    if (args.length === 0) super(RealDate.now() - shiftMs);
    else super(...args);
  }
  static now() {
    return RealDate.now() - shiftMs;
  }
}
globalThis.Date = DemoDate;

// ---- what the viewer chose (kept for the next visit, when the browser allows it) ---------------------------------------------
const stored = (() => {
  try {
    return JSON.parse(localStorage.getItem('vigie-demo')) || {};
  } catch {
    return {};
  }
})();
// A visit from before the choice of a look kept every default as if it had been chosen: only its place and its language count.
const state = {
  place: PLACES.some((p) => p.id === stored.place) ? stored.place : 'biarritz',
  look: LOOKS.some((l) => l.look === stored.look) ? stored.look : LOOKS[0].look,
  theme: stored.look && stored.theme === 'light' ? 'light' : 'dark',
  lang: stored.lang === 'fr' || stored.lang === 'en' ? stored.lang : (navigator.language || 'fr').toLowerCase().startsWith('fr') ? 'fr' : 'en',
  width: stored.look && [360, 480, 720].includes(stored.width) ? stored.width : 480,
};
const keep = () => {
  try {
    localStorage.setItem('vigie-demo', JSON.stringify(state));
  } catch {
    /* private window, blocked storage: the choice is simply not kept */
  }
};

const records = new Map();
async function record(id) {
  if (!records.has(id)) {
    records.set(
      id,
      fetch(`data/${id}.json`).then((r) => {
        if (!r.ok) throw new Error(`data/${id}.json: HTTP ${r.status}`);
        return r.json();
      })
    );
  }
  return records.get(id);
}

/** What `vigie/card/data` answers, in the language of the page (only the warnings' texts depend on it). */
function answerOf(rec, lang) {
  const answer = structuredClone(rec.answer);
  answer.language = lang;
  if (answer.warnings) answer.warnings.vigilances = rec.vigilances?.[lang] ?? answer.warnings.vigilances;
  return answer;
}

// The record the card is shown: `callWS` reads it when the card asks, so a card set to another place reads the new one.
let current = null;

// ---- the beaches kept by the Map page's star, as the integration keeps them for an entry (`favorites.py`) ---------------------
// `null` until a star is touched: the card then shows the beaches of its configuration. Every card following the entry hears
// the new list, as every screen of a house does.
const kept = new Map(); // entry_id -> [spot ids]
const following = new Set(); // { entry, callback }
const entryOf = (message) => message?.entry_id || current.answer.entry_id;
const keptOf = (entry) => (kept.has(entry) ? [...kept.get(entry)] : null);

async function keepBeaches(message) {
  const spots = message?.spots;
  if (
    !Array.isArray(spots) ||
    spots.length > MAX_BEACHES ||
    new Set(spots).size !== spots.length ||
    spots.some((s) => typeof s !== 'string' || !s)
  )
    throw { code: 'invalid_format' };
  // Each must be a spot of the instance, as the integration checks.
  const known = new Set((await record(MAP_RECORD)).map.spots.map((s) => s.id));
  if (spots.some((s) => !known.has(s))) throw { code: 'not_found' };
  const entry = entryOf(message);
  kept.set(entry, [...spots]);
  for (const f of following) if (f.entry === entry) f.callback({ spots: keptOf(entry) });
  return { entry_id: entry, spots: keptOf(entry) };
}

// ---- the weather of the towns of the Map page, as the integration gives it (`towns.py`) ----------------------------------------
// Asked with `now`, a cell of the summary has its row and no forecast; asked without (another moment, the sheet of a town), the
// forecast recorded, else none: the card draws no figure there.
const cellOf = (lat, lon) => `${lat.toFixed(2)},${lon.toFixed(2)}`;
const cells = new Map(); // the two lists of the record by cell, made once

async function townsOf(message) {
  const rec = await record(TOWNS_RECORD);
  if (!cells.size) {
    for (const [lat, lon, ...values] of rec.now)
      cells.set(cellOf(lat, lon), { now: Object.fromEntries(rec.fields.slice(2).map((name, i) => [name, values[i]])) });
    for (const { lat, lon, weather } of rec.weather) cells.set(cellOf(lat, lon), { ...cells.get(cellOf(lat, lon)), weather });
  }
  const towns = (message.at || []).map(([lat, lon]) => {
    const held = cells.get(cellOf(lat, lon));
    if (!message.now) return { lat, lon, weather: held?.weather ?? null };
    return { lat, lon, now: held?.now ?? null, weather: held?.now ? null : (held?.weather ?? null) };
  });
  // The credit of what is given: the summary's for its rows, the forecasts' for a town with one (`join_credits`: each part once).
  const credits = [towns.some((t) => t.now) && rec.attribution, towns.some((t) => t.weather) && rec.attribution_forecast];
  const parts = credits.filter(Boolean).flatMap((credit) => credit.split(' | '));
  return { towns, attribution: [...new Set(parts)].join(' | ') || null, retry_s: 900, paused: false };
}

// ---- the weather entity of a place outside France (`entity`), made from the weather of its record -----------------------------
// The WMO code of the answer as a condition of Home Assistant.
function conditionOf(code, night = false) {
  if (code <= 1) return night ? 'clear-night' : 'sunny';
  if (code === 2) return 'partlycloudy';
  if (code === 3) return 'cloudy';
  if (code <= 48) return 'fog';
  if ([56, 57, 66, 67].includes(code)) return 'snowy-rainy';
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return 'snowy';
  if (code === 65 || code === 82) return 'pouring';
  return code >= 95 ? 'lightning-rainy' : 'rainy';
}
const entityOf = (rec) => PLACES.find((p) => p.id === rec.place.id)?.entity;
const states = new Map(); // place -> the states of Home Assistant: the same object each time, as the card compares them
function statesOf(rec) {
  const id = entityOf(rec);
  if (!id) return {};
  if (!states.has(id)) {
    const { current: now, hourly } = rec.answer.point;
    const hour = hourly.filter((h) => h.time_utc <= rec.recorded_utc).pop() ?? hourly[0];
    states.set(id, {
      [id]: {
        entity_id: id,
        state: conditionOf(now.weather_code, hour?.is_day === false),
        attributes: {
          friendly_name: rec.place.name,
          temperature: now.temp_c,
          apparent_temperature: now.feels_like_c,
          humidity: now.humidity_pct,
          pressure: now.pressure_hpa,
          wind_speed: now.wind_kmh,
          wind_gust_speed: now.gust_kmh,
          wind_bearing: now.wind_deg,
          wind_speed_unit: 'km/h',
        },
      },
    });
  }
  return states.get(id);
}
const dailyOf = (rec) =>
  rec.answer.point.daily.map((d) => ({ datetime: `${d.date}T12:00:00+00:00`, condition: conditionOf(d.code), temperature: d.tmax, templow: d.tmin }));

const connection = {
  // Home Assistant's subscription: the result first, then the list as it is, then each change, until the card lets go.
  async subscribeMessage(callback, message) {
    if (message?.type === 'weather/subscribe_forecast' && current && message.entity_id === entityOf(current)) {
      const forecast = dailyOf(current);
      setTimeout(() => callback({ type: 'daily', forecast }), 0);
      return () => {};
    }
    if (message?.type !== 'vigie/card/favorites/subscribe') throw { code: 'unknown_command' };
    if (!current) throw { code: 'not_found' };
    const f = { entry: entryOf(message), callback };
    following.add(f);
    setTimeout(() => following.has(f) && callback({ spots: keptOf(f.entry) }), 0);
    return () => following.delete(f);
  },
};

function fakeHass() {
  return {
    language: state.lang,
    locale: { language: state.lang },
    themes: { darkMode: state.theme === 'dark' },
    states: current ? statesOf(current) : {},
    connection,
    async callWS(message) {
      if (!current) throw { code: 'not_found' };
      if (message?.type === 'vigie/card/data') return answerOf(current, state.lang);
      if (message?.type === 'vigie/card/map') return { language: state.lang, ...(await record(MAP_RECORD)).map };
      if (message?.type === 'vigie/card/places') return (await record(MAP_RECORD)).places;
      if (message?.type === 'vigie/card/towns') return townsOf(message);
      if (message?.type === 'vigie/card/favorites') return { entry_id: entryOf(message), spots: keptOf(entryOf(message)) };
      if (message?.type === 'vigie/card/favorites/set') return keepBeaches(message);
      if (message?.type === 'vigie/card/entries') return [{ entry_id: current.answer.entry_id, title: current.place.name }];
      if (message?.type === 'vigie/card/spots') {
        if (current.spots?.length) return current.spots;
        return current.answer.spot ? [current.answer.spot] : [];
      }
      if (message?.type === 'vigie/card/beach') {
        // A beach of the place's Sea page, found by its spot. Another one (kept by the Map page's star) was not recorded: the
        // card says its data do not answer, and the page says why (index.html).
        const i = (current.place.beaches || []).indexOf(message.spot);
        if (i < 0 || !current.beaches?.[i]) throw { code: 'not_found' };
        return { language: state.lang, ...current.beaches[i] };
      }
      if (message?.type === 'vigie/card/place') {
        // The Place page of the place (France only): its risks and its water, as recorded.
        return { language: state.lang, risks: current.place_page?.risks ?? null, water: current.place_page?.water ?? null };
      }
      if (message?.type === 'vigie/card/mountain') {
        // The station the card asks for, found by what it sends: its position and its altitudes.
        const stations = current.place.stations || [];
        const i = stations.findIndex(
          (s) =>
            s.latitude === message.lat &&
            s.longitude === message.lon &&
            s.top_m === message.top_m &&
            (s.base_m ?? null) === (message.base_m ?? null)
        );
        if (i < 0 || !current.mountain?.[i]) throw { code: 'not_found' };
        return { language: state.lang, ...current.mountain[i] };
      }
      throw { code: 'unknown_command' };
    },
  };
}

function configOf(rec) {
  const config = {
    type: 'custom:vigie-card',
    entry_id: rec.answer.entry_id,
    name: rec.place.name,
    pages: PAGES,
    spot: rec.place.spot,
    idle: 'none',
    ...LOOKS.find((l) => l.look === state.look).config,
  };
  if (entityOf(rec)) config.weather_entity = entityOf(rec);
  if (rec.place.beaches?.length) config.beaches = rec.place.beaches;
  if (rec.place.stations?.length) config.stations = rec.place.stations;
  return config;
}

// ---- the page's own words ---------------------------------------------------------------------------------------------------
function texts() {
  document.documentElement.lang = state.lang;
  document.documentElement.dataset.theme = state.theme;
  for (const el of document.querySelectorAll('[data-fr]')) el.textContent = el.dataset[state.lang];
  for (const el of document.querySelectorAll('[data-label-fr]')) {
    const label = state.lang === 'fr' ? el.dataset.labelFr : el.dataset.labelEn;
    el.setAttribute('aria-label', label);
    if (el.matches('button')) el.title = label;
  }
}

function pressed() {
  const mark = (id, value) => {
    for (const b of document.querySelectorAll(`#${id} button`)) b.setAttribute('aria-pressed', String(b.dataset.value === String(value)));
  };
  mark('places', state.place);
  mark('looks', state.look);
  mark('themes', state.theme);
  mark('languages', state.lang);
  mark('widths', state.width);
}

const NBSP = ' ';

function recordedLine(rec) {
  // In the time of Paris, where the answers were recorded; French writes the hour "13 h 44".
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat(state.lang === 'fr' ? 'fr-FR' : 'en-GB', {
      timeZone: 'Europe/Paris',
      day: 'numeric',
      month: 'long',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    })
      .formatToParts(new RealDate(rec.recorded_utc * 1000))
      .map((p) => [p.type, p.value])
  );
  document.getElementById('recorded').textContent =
    state.lang === 'fr'
      ? `Enregistré le ${parts.day} ${parts.month} à ${Number(parts.hour)}${NBSP}h${NBSP}${parts.minute} (Paris). Rien n’est en direct.`
      : `Recorded on ${parts.day} ${parts.month} at ${parts.hour}:${parts.minute} (Paris). Nothing here is live.`;
}

function yaml(config) {
  const lines = [
    'type: custom:vigie-card',
    `name: ${config.name}`,
    `pages: [${config.pages.join(', ')}]`,
    `spot: ${config.spot}`,
    `idle: ${config.idle}`,
  ];
  // The options of the look and the weather entity, whichever they are: what the card has and this text has not would mislead.
  const written = ['type', 'entry_id', 'name', 'pages', 'spot', 'idle', 'home_blocks', 'beaches', 'stations'];
  for (const [key, value] of Object.entries(config)) if (!written.includes(key)) lines.push(`${key}: ${value}`);
  if (config.home_blocks) lines.push(`home_blocks: [${config.home_blocks.join(', ')}]`);
  if (config.beaches) lines.push(`beaches: [${config.beaches.join(', ')}]`);
  if (config.stations) {
    lines.push('stations:');
    for (const s of config.stations) {
      lines.push(`  - name: ${s.name}`, `    latitude: ${s.latitude}`, `    longitude: ${s.longitude}`);
      if (s.base_m != null) lines.push(`    base_m: ${s.base_m}`);
      lines.push(`    top_m: ${s.top_m}`);
    }
  }
  document.getElementById('yaml').textContent = lines.join('\n');
}

// ---- the card -------------------------------------------------------------------------------------------------------------
const frame = document.getElementById('frame');
let card = null;
let defined = false; // the card's element, once its script is there

async function draw({ lookChanged = false } = {}) {
  texts();
  pressed();
  frame.style.setProperty('--card-width', `${state.width}px`);
  frame.style.setProperty('--card-height', `${CARD_HEIGHT}px`);
  const asked = state.place;
  let rec;
  try {
    rec = await record(asked);
  } catch (err) {
    if (asked !== state.place) return;
    console.error(err);
    document.getElementById('failed').hidden = false;
    return;
  }
  if (asked !== state.place) return; // another place chosen while this one was being read: that one is drawn, not this
  recordedLine(rec);
  const note = PLACES.find((p) => p.id === state.place)?.note;
  const noteBox = document.getElementById('note');
  noteBox.textContent = note ? note[state.lang] : '';
  noteBox.hidden = !note;
  const config = configOf(rec);
  yaml(config);
  // The styles are those of the hours and the days of Vigie's own home page: nothing of them shows with a weather entity.
  document.getElementById('looks').hidden = !!entityOf(rec);
  if (!defined) return;
  if (current !== rec) {
    // A few seconds after the record, as when one opens a dashboard just after Home Assistant read the instance.
    shiftMs = RealDate.now() - (rec.recorded_utc * 1000 + 5_000);
    current = rec;
    // Another place is another card, as each entry of the integration has its own on a dashboard: the card keeps the view of its
    // Map page while it is on the page, so the map of the place before stayed under the name of the new one.
    const next = document.createElement('vigie-card');
    // It opens on the page that was shown, where the new place has it (else its home page).
    const page = card?._page;
    if (card) card.replaceWith(next);
    else frame.append(next);
    card = next;
    // As Home Assistant does: the configuration first, then `hass`; a new configuration makes the card ask for its data.
    card.setConfig(page ? { ...config, start_page: page } : config);
  } else if (lookChanged) {
    card.setConfig(config);
  }
  card.hass = fakeHass();
}

function wire(id, key, parse = (v) => v) {
  document.getElementById(id).addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    const value = parse(button.dataset.value);
    if (state[key] === value) return;
    state[key] = value;
    keep();
    draw({ lookChanged: key === 'look' });
  });
}

/** A button of the page: its words in both languages, `texts` writes them. */
function choice(box, value, words) {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.value = value;
  button.append(...words);
  document.getElementById(box).append(button);
}
for (const place of PLACES) {
  const kind = document.createElement('span');
  kind.className = 'kind';
  kind.dataset.fr = place.fr;
  kind.dataset.en = place.en;
  choice('places', place.id, [place.name, kind]);
}
for (const { look, fr, en } of LOOKS) {
  const words = document.createElement('span');
  words.dataset.fr = fr;
  words.dataset.en = en;
  choice('looks', look, [words]);
}
wire('places', 'place');
wire('looks', 'look');
wire('themes', 'theme');
wire('languages', 'lang');
wire('widths', 'width', Number);

// The three weights of Roboto the card uses (demo.css), loaded before it is drawn: the card draws its home page again when the
// fonts that were loading as it was put on the page are there, not those it asks for afterwards (its weight 500, on a first
// visit), and a page measured in another font is drawn for that font. A font that does not load leaves the card in the
// machine's own.
const fonts = Promise.all(['400', '500', '700'].map((w) => document.fonts?.load(`${w} 14px Roboto`))).catch((err) =>
  console.warn('Roboto did not load:', err)
);

draw();
import('./vigie-card.js')
  .then(() => customElements.whenDefined('vigie-card'))
  .then(() => fonts)
  .then(() => {
    defined = true;
    return draw();
  })
  .catch((err) => {
    console.error(err);
    document.getElementById('failed').hidden = false;
  });
