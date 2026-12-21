// The Vigie card for Home Assistant (ADR 0042 of the API): the weather, the warnings, the sea and the normals of one place, on
// pages one swipes or picks in the bar at the top. It is shipped inside the integration and registered by it (a dashboard resource
// where it can, ADR 0044), and it asks its data of Home Assistant (WebSocket command `vigie/card/data`), never of the instance; the
// last answer is kept, so the card draws at once while it asks again. A value the data does not give is not drawn:
// no empty box, no guess. The Mountain page asks for the stations chosen in the editor the same way (`vigie/card/mountain`),
// their altitudes, when none is typed, those of their ski area (the editor lists the areas near a station: `vigie/card/ski_areas`).
// The Sea page asks for its beaches the same way (`vigie/card/beach`). The Map page asks for the spots and the places of the coast
// (`vigie/card/map`, `vigie/card/places`), and its star keeps a beach for the Sea page of every screen (`vigie/card/favorites`).
// A double click or a long press on the map shows the weather of that point, to keep under a name for every screen
// (`vigie/card/saved_places`); the name of the place in the head then lists them, and the card shows one of them
// (`vigie/card/data_at`) until the place of Home Assistant is chosen again (ADR 0081).
// Colours: the "Sombre uni" and "Clair" themes of the Vigie family, chosen by the dark mode of Home
// Assistant (the background of the card stays the dashboard's own). Weather icons: the icon set of the Vigie family (ADR 0045), in
// the style chosen in the editor (`icon_style`), coloured by the same themes. The forecasts of the home page in one of three styles,
// chosen in the editor too, the hours and the days each their own (`hours_style`, `days_style`; `forecast_style` for both): the
// clouds of the Meridien screen (the default), classic tiles of icons and figures, or the sky of the Meridien screen drawn in a case
// for each hour and each day; and the blocks of the home page shown (`home_blocks`).

const TAG = 'vigie-card';
const EDITOR_TAG = 'vigie-card-editor';
const PAGE_IDS = ['home', 'details', 'place', 'sea', 'map', 'mountain'];
// The Place page ("Lieu", 2026-12-19) is Alerts, Place and Normal? in one page with a short menu (Summary, Water & Soil, Risks,
// Climate). A dashboard that still lists `alerts`, `place` or `normal` (in `pages` or `start_page`) opens it on the tab of that old
// page: the map of an old page to its tab.
const PAGE_ALIAS = { alerts: 'risks', place: 'summary', normal: 'climate' };
const placeId = (p) => (PAGE_ALIAS[p] ? 'place' : p);
// The pages of a configuration, the old ones read as the Place page, once, in the order of their first mention.
const pagesOf = (list) => [...new Set((Array.isArray(list) ? list : []).map(placeId))].filter((p) => PAGE_IDS.includes(p));
// Whether the card has the Place page (the warnings of the home page open its Risks tab: `data-go="alerts"`, the old name of the link).
const lieuOn = (c) => (c.config?._pages || []).some((p) => p === 'place' || p === 'alerts');
// The tab a card opens the Place page on when it is reached from the bar: the Summary, or, when the configuration lists the old
// pages and not the Place page, the tab of the first of them (a card of "alerts" opens on the alerts).
function lieuEntryTab(config) {
  const list = Array.isArray(config?.pages) ? config.pages : null;
  if (!list || list.includes('place')) return null;
  const old = list.find((p) => PAGE_ALIAS[p]);
  return old ? PAGE_ALIAS[old] : null;
}
// The styles of the strips of the hours and of the days of the home page (`forecast_style`): `clouds`, the drawing of the Meridien
// screen (columns tinted by the sun, the clouds by level, the light, one temperature curve), the default and the only style before
// 2026-12-12; `classic`, a tile of an icon and figures for each hour and each day. A style the card does not know draws `clouds`.
const FORECAST_STYLES = ['clouds', 'classic', 'sky'];
// The blocks of the home page in France, in their order (`home_blocks`, 2026-12-13, the owner: "choose what to show and how; only
// the hours or only the days, not the curve of the sun at the top"): now with its gauges, the band of the sky (the course of the
// sun, the day, the UV, the moon), the rain of the next hour (or the storm, or the rain within six hours), the line of the season,
// the hours, the days. All of them unless the card says which.
const HOME_BLOCKS = ['now', 'sky_band', 'rain_hour', 'season', 'hours', 'days'];
// The rain and the wind of the sky style (`sky_rain`, `sky_wind`): the veil and the band chosen on 2026-12-13 first, then the other
// ways of the same sketches (a ribbon under the sky or blue columns; pills or a curve).
// A card of the home page alone with only some of its blocks (`pages: [home]`, `home_blocks`; the owner, 2026-12-13: "the card
// shorter" rather than its strips stretched) is as high as what it shows, its strips at their own height; the others are
// 824 px high at least, and as high as a page that is longer once fitted (`cardGrid`, the `court` and `grand` classes of
// `_render`): a page is never cut nor scrolled inside the card (the owner, 2026-12-20).
function shortCard(config) {
  const pages = config?._pages || [], b = config?.home_blocks;
  return pages.length === 1 && pages[0] === 'home' && Array.isArray(b) && b.some((k) => HOME_BLOCKS.includes(k)) && HOME_BLOCKS.some((k) => !b.includes(k));
}
const cardGrid = () => ({ columns: 12, min_columns: 12, rows: 'auto' });
const SKY_RAINS = ['veil', 'ribbon', 'columns'];
const SKY_WINDS = ['band', 'pills', 'line'];
// The rain and the wind of the strips in the three styles (`rain_style`, `wind_style`; the owner, 2026-12-20: "2 shared
// settings"): `auto`, the drawing of each style (`OWN_WAYS`; for the drawn sky, `sky_rain` and `sky_wind` of the cards set up
// before them, still read), else the same way in every style; `figures`, the figures alone, the drawn sky's too.
const RAIN_STYLES = ['auto', 'veil', 'ribbon', 'columns', 'figures'];
const WIND_STYLES = ['auto', 'band', 'pills', 'line', 'figures'];
const OWN_WAYS = { sky: ['veil', 'band'], clouds: ['veil', 'figures'], classic: ['figures', 'figures'] };
// The rain and the wind the editor shows (`styles`: those of the hours and of the days): the card's ways, else for a card all in
// the drawn sky the ways of the sky it was set up with (`sky_rain`, `sky_wind`: the same drawing), else automatic. A card with
// another style keeps the sky's, read for the drawn sky alone, under "automatic".
// The styles of the hours and of the days in the editor: their own, else the one of both (`forecast_style`, the cards set up
// before them).
function formStyles(cf) {
  const both = FORECAST_STYLES.includes(cf.forecast_style) ? cf.forecast_style : FORECAST_STYLES[0];
  return ['hours_style', 'days_style'].map((k) => (FORECAST_STYLES.includes(cf[k]) ? cf[k] : both));
}
function formWays(cf, styles) {
  const sky = styles.every((s) => s === 'sky'), way = (key, old, list, olds) => (list.includes(cf[key]) ? cf[key] : sky && olds.includes(cf[old]) && cf[old] !== olds[0] ? cf[old] : 'auto');
  return { rain_style: way('rain_style', 'sky_rain', RAIN_STYLES, SKY_RAINS), wind_style: way('wind_style', 'sky_wind', WIND_STYLES, SKY_WINDS) };
}
// The integration reads the weather every 10 minutes, but the warnings of `vigie/card/data` as often as its option says (5
// minutes unless changed, 1 at least): asked again every 5 minutes, not 10, so a warning is not drawn up to 10 minutes late.
const REFRESH_MS = 5 * 60 * 1000;
const IDLE_RETURN_MS = 60 * 1000;
const CYCLE_MS = 20 * 1000;
const WIDE_PX = 640;

// ------------------------------------------------------------------------------------------------------------ last answer
// The last answer of each request (an entry and a spot), kept so the card draws at once, with the other cards, while it asks
// again: in memory for the open page, in the browser's storage for the next visit. Never older than LAST_MAX_MS, and a request
// that fails shows its error as before, not the answer kept.
// The browser's storage is shared with Home Assistant and every card of its address: the card keeps there LAST_KEEP answers and
// LAST_MAX_CHARS characters at most, the latest ones, removes those too old to be drawn when it loads and whenever it keeps
// one, and touches no key but its own (audit of 2026-12-20: each point picked added some 62,000 characters for good, and the
// storage was full at the 80th, for the other cards too). The answers in memory are bounded the same way.
const LAST_MAX_MS = 30 * 60 * 1000;
const LAST_PREFIX = 'vigie-card:last:';
const LAST_KEEP = 12;
const LAST_MAX_CHARS = 1000000;
const lastAnswers = new Map();

function lastKey(config) {
  return `${config.entry_id || ''}|${config.spot === 'none' ? '' : config.spot || 'auto'}`;
}

function lastAnswer(key) {
  let kept = lastAnswers.get(key);
  if (!kept) {
    try { kept = JSON.parse(window.localStorage.getItem(LAST_PREFIX + key) || 'null'); } catch (err) { kept = null; }
  }
  return kept && Date.now() - kept.at < LAST_MAX_MS ? kept.data : null;
}

function keepAnswer(key, data) {
  const kept = { at: Date.now(), data };
  lastAnswers.delete(key);
  lastAnswers.set(key, kept);
  // The oldest first (an answer kept again goes last): those beyond LAST_KEEP, or too old to be drawn.
  for (const [k, v] of lastAnswers) {
    if (lastAnswers.size > LAST_KEEP || kept.at - v.at >= LAST_MAX_MS) lastAnswers.delete(k);
    else break;
  }
  const name = LAST_PREFIX + key;
  try {
    const text = JSON.stringify(kept);
    if (name.length + text.length > LAST_MAX_CHARS) { window.localStorage.removeItem(name); return; } // never kept whole: not at all
    pruneAnswers(name.length + text.length, name);
    window.localStorage.setItem(name, text);
  } catch (err) { /* full or refused: the page keeps it */ }
}

// When an answer was kept, read from the head of its text (`{"at":`, as keepAnswer writes it) rather than the whole of it; 0 for
// a text the card did not write so, which goes first.
function keptAt(text) {
  const m = /^\{"at":(\d{1,15})[,}]/.exec(text || '');
  return m ? Number(m[1]) : 0;
}

// Makes room for `room` characters under the key `name` (an answer about to be kept; none when the card loads): removes the
// answers kept in the browser's storage that are too old to be drawn, then the oldest beyond LAST_KEEP answers or LAST_MAX_CHARS
// characters, keys included. Only the keys of LAST_PREFIX.
function pruneAnswers(room = 0, name = null) {
  try {
    const store = window.localStorage, now = Date.now(), kept = [];
    for (let i = 0; i < store.length; i += 1) {
      const key = store.key(i);
      if (typeof key !== 'string' || !key.startsWith(LAST_PREFIX) || key === name) continue;
      const text = store.getItem(key) || '';
      kept.push({ key, at: keptAt(text), size: key.length + text.length });
    }
    let count = room ? 1 : 0, size = room;
    const gone = kept.sort((a, b) => b.at - a.at).filter((e) => {
      const stay = Math.abs(now - e.at) < LAST_MAX_MS && count < LAST_KEEP && size + e.size <= LAST_MAX_CHARS;
      if (stay) { count += 1; size += e.size; }
      return !stay;
    });
    for (const e of gone) store.removeItem(e.key);
  } catch (err) { /* a browser without storage, or one that refuses it: nothing kept there, nothing to remove */ }
}
pruneAnswers();

// ------------------------------------------------------------------------------------------------------------------ colours
const PALETTES = {
  dark: {
    texte: '#F4F7FA', t2: '#CBD5DF', t3: '#A3B1C0', t4: '#7D8B9B', filet: '#2C3947', accent: '#3DDC97', sur: '#10151C',
    vert: '#6FE3B0', jaune: '#FFD25C', orange: '#FFA24D', rouge: '#FF6B5E', violet: '#C39BFF', inconnu: '#A3B1C0',
    cielDegage: '#F2C14E', cielEntre: '#6F8796', cielCouvert: '#3C4D58',
    vent: '#7FD1FF', pluie: '#58B4FF', pluieFaible: '#7FD1FF', pluieForte: '#3A8CF0',
    ramp: ['#7FB2FF', '#5CD6FF', '#7BE495', '#FFC94A', '#FF6B4A'],
    lueurNuit: '#6F8FE0', lueurCouvert: '#A9B6C4', lueurSoleil: '#FFC94A', lueurA: 1, creux: '#3A4654',
    // The nights of the days of the clouds style (Meridien's). In the light theme the same blue, stronger: at 7 % of the text it
    // could hardly be seen on the tiles (the owner, 2026-12-20: "darken it").
    nuitJours: '#0A1120', nuitJoursA: 0.3,
    icon: { soleil: '#FFC83D', lune: '#EFE9CF', nuage: '#E3EAF2', nuageSombre: '#8F9DB2', eau: '#58B4FF', neige: '#FFFFFF', eclair: '#FFD93D', brume: '#AAB6C4' },
  },
  light: {
    texte: '#12171C', t2: '#37424E', t3: '#4F5C6A', t4: '#5F6B78', filet: '#D5DBE2', accent: '#0E8F5F', sur: '#FFFFFF',
    vert: '#1B8A5A', jaune: '#8A6400', orange: '#B45309', rouge: '#C22F2F', violet: '#7C3AED', inconnu: '#4F5C6A',
    cielDegage: '#E9B949', cielEntre: '#A7B6C0', cielCouvert: '#5B6B76',
    vent: '#0F78B0', pluie: '#1E78D6', pluieFaible: '#4A9BE8', pluieForte: '#155DB0',
    ramp: ['#2F6FDB', '#0A88B8', '#2E9E55', '#C77A00', '#D0391E'],
    lueurNuit: '#4A68C4', lueurCouvert: '#8C9AAA', lueurSoleil: '#F0B400', lueurA: 0.8, creux: '#C9D1DA',
    nuitJours: '#0A1120', nuitJoursA: 0.14,
    icon: { soleil: '#F2A900', lune: '#B9A642', nuage: '#B8C3CF', nuageSombre: '#7D8B9B', eau: '#1E78D6', neige: '#7FA6CC', eclair: '#E0A800', brume: '#8C99A8' },
  },
};
const LEVEL_COLOUR = { yellow: 'jaune', orange: 'orange', red: 'rouge' };
const LEVEL_RANK = { yellow: 1, orange: 2, red: 3 };
const VERDICT_COLOUR = { good: 'vert', possible: 'jaune', poor: 'rouge' };

// --------------------------------------------------------------------------------------------------------------------- words
const TEXT = {
  fr: {
    page_home: 'Accueil', page_details: 'Détails', page_alerts: 'Alertes', page_sea: 'Mer', page_mountain: 'Montagne', page_normal: 'Normal ?',
    page_surf: 'Surf', page_plage: 'Plage', bf_none: 'Pas de plage à montrer ici',
    marine_time: 'Heure', marine_dir: 'Direction', marine_kn: 'nd', marine_diff: 'Écart des rafales', marine_profile: 'Profils du fond',
    marine_more: 'Infos plage et prévisions',
    ribbon_k: 'Marée, houle et vent \u00b7 72 h', ribbon_swell: 'Houle (m) \u00b7 note de Vigie', ribbon_wind: 'Vent et rafales (km/h)',
    marine_prev: 'Une heure plus tôt', marine_next: 'Une heure plus tard', coef_short: 'c.',
    marine_no_wind: 'Vent indisponible à cette heure', marine_sand: 'de sable à cette heure', marine_level: '{v} m à {t}', marine_water: 'eau actuelle',
    sf_faces: 'La plage regarde vers {d} · {deg}°', sf_key_swell: 'Houle de {d}', sf_key_wind: 'Vent de {d}', sf_score_of: 'sur {n}',
    sf_head_on: 'de face', sf_bias: 'de biais', sf_off: 'hors de l\u2019axe', sf_swell_chip: 'Houle {w} · {a}°', sf_wind_chip: 'Vent {w}',
    sf_rising: 'montante', sf_falling: 'descendante', sf_bottom_k: 'Fond', sf_b_sand: 'Sable', sf_b_rock: 'Roche', sf_b_gravel: 'Gravier', sf_b_mixed: 'Mixte', sf_b_mud: 'Vase',
    sf_survey_d: 'levé {y}', sf_survey_d_any: 'levé du fond', sf_cut_k: 'Coupe du fond', sf_calc: 'calculé', sf_cut_label: 'COUPE · LEVÉ {y}', sf_cut_label_any: 'COUPE DU FOND',
    sf_breaks_at: 'Déferle à \u2248\u00A0{m}\u00A0m', sf_breaks_line: 'La vague casse à environ {m}\u00A0m du spot, par {h}\u00A0m de fond (estimation).',
    sf_breaks_none: 'La houle ne trouve pas assez de fond pour déferler sur ce profil.', sf_breaks_unknown: 'Hauteur de la houle inconnue : pas de déferlement estimé.',
    sf_ind_k: 'Ce que dit le profil', sf_slope: 'Pente du haut de plage', sf_shore: 'Trait de côte (0 m IGN69)', sf_at_m: 'à {m}\u00A0m',
    sf_bar: 'Barre de sable', sf_bar_v: '{a}\u00A0m, crête à {d}\u00A0m', sf_bar_none: 'non repérée', sf_deep300: 'Profondeur à 300\u00A0m',
    sf_nofloor: 'Pas de levé du fond pour cette plage : la houle et le vent sont donnés, pas la coupe.',
    sf_out_k: 'Les prochaines heures', sf_out_d: 'houle, note de Vigie, marée', sf_best: 'Meilleur : {t}', sf_days_k: 'Jour par jour', sf_best_h: 'meilleur {t} · {p}/{n}',
    sf_note_floor: 'Le fond est celui d\u2019un levé de {y} : une barre de sable bouge en quelques jours après une tempête.', sf_note_floor_any: 'Le fond est celui d\u2019un levé : une barre de sable bouge en quelques jours après une tempête.', sf_note: 'Le déferlement est une estimation, la note est calculée par Vigie : ni l\u2019un ni l\u2019autre ne remplacent les consignes de sécurité.', sf_note_rating: 'La note est calculée par Vigie : elle ne remplace pas les consignes de sécurité.', sf_not_nav: 'pas pour la navigation',
    pl_sea: 'Mer {w}', pl_wind_sub: 'vent {w} de {v}\u00A0km/h', pl_wind_sub0: 'vent de {v}\u00A0km/h',
    pl_sand_now: 'de sable maintenant', pl_sand_high: 'à pleine mer', pl_sand_low: 'à basse mer', pl_cut_label: 'PLAGE EN COUPE · LEVÉ {y}', pl_cut_label_any: 'PLAGE EN COUPE',
    pl_sand_of: '\u2248\u00A0{m}\u00A0m de sable', pl_high_level: 'pleine mer {v}\u00A0m', pl_low_level: 'basse mer {v}\u00A0m', pl_tide_now: '{v}\u00A0m maintenant',
    pl_cut_survey: 'Le sable est celui du profil levé en {y}.', pl_cut_survey_any: 'Le sable est celui du profil levé.', pl_cut_note: 'La marée de Vigie est posée sur l\u2019IGN69 comme si c\u2019était le niveau moyen : l\u2019écart n\u2019est pas calculé. Pied de dune : repère à +4\u00A0m IGN69.',
    pl_rain_k: 'Pluie', pl_dry: 'Sec', pl_this_hour: 'cette heure', pl_dry_day: 'sec', pl_fish_d: 'marée basse', pl_baines_key: 'baïnes en orange',
    pl_hours_k: 'Les heures qui viennent', pl_hours_d: 'ciel, pluie, vent km/h', pl_days_k: 'Les jours qui viennent', pl_days_d: 'ciel, pluie, vent, mer',
    pl_note: 'Marée calculée par Vigie, pas pour la navigation. Les courants de baïne suivent la règle du site (de 3 h avant à 3 h après la basse mer) : ils ne sont pas observés. Vigie ne remplace ni les consignes des sauveteurs ni la vigilance officielle.',
    page_place: 'Lieu', pl_water: 'Eau &amp; Sols', pl_risks: 'Risques', pl_sargassum: 'Sargasses', pl_eclipse: 'Éclipse', pl_swipe: 'glisser', pl_groundwater: 'Nappe', pl_natural: 'Naturels', pl_technological: 'Technologiques',
    pl_summary: 'Synthèse', pl_climate: 'Climat', pl_rising_48: 'hausse 48&nbsp;h', pl_falling_48: 'baisse 48&nbsp;h', pl_steady_48: 'stable 48&nbsp;h',
    lieu_official: 'Vigilances officielles', lieu_official_short: 'Vigilances', lieu_floods: 'Crues&nbsp;: {level}', lieu_floods_none: 'Crues&nbsp;: RAS',
    lieu_massif: 'Massif', lieu_water: 'Rivières, nappe &amp; sécheresse', lieu_no_restr: '0 restr.', lieu_soils: 'Sols',
    lieu_soil_short: { extremely_dry: 'Extrêmement sec', very_dry: 'Très sec', moderately_dry: 'Modérément sec', normal: 'Normal',
      moderately_wet: 'Modérément humide', very_wet: 'Très humide', extremely_wet: 'Extrêmement humide' },
    lieu_risks: 'Risques à l\u2019adresse &amp; commune', lieu_in_commune: 'Dans la commune', lieu_icpe: '{n} ICPE (&lt;&nbsp;{r}&nbsp;km, {s} Seveso)',
    lieu_climate: 'Normales &amp; records {month}', lieu_normal_of: 'Normale {month}', lieu_yday: 'hier', lo_v: 'min {v}', hi_v: 'max {v}', lieu_yday2: 'avant-hier',
    lieu_rain_short: 'Pluie j.', lieu_record: 'record {v} ({y})', lieu_other_rivers: 'Autres rivières proches', lieu_clay: 'Argiles',
    pl_falling: 'baisse depuis avant-hier', pl_rising: 'hausse depuis avant-hier', pl_steady: 'stable depuis avant-hier',
    pl_falling_now: 'en baisse', pl_rising_now: 'en hausse', pl_steady_now: 'stable', pl_ago2: 'avant-hier', pl_yesterday: 'hier', pl_now: 'maintenant',
    pl_flow_below: 'Débit sous la normale de {m} ({q}&nbsp;m³/s)', pl_flow_above: 'Débit au-dessus de la normale de {m} ({q}&nbsp;m³/s)',
    pl_flow_near: 'Débit proche de la normale de {m} ({q}&nbsp;m³/s)', pl_vigicrues: 'Vigicrues&nbsp;: vigilance {level}', pl_vigicrues_none: 'Vigicrues&nbsp;: pas de vigilance',
    pl_read_at: 'relevé à {t}', pl_season_very_low: 'Très basse pour la saison', pl_season_low: 'Basse pour la saison', pl_season_normal: 'Normale pour la saison',
    pl_season_high: 'Haute pour la saison', pl_season_very_high: 'Très haute pour la saison', pl_season_none: 'Niveau de la nappe',
    pl_depth: '{d}&nbsp;m sous le sol', pl_level: '{l}&nbsp;m d\u2019altitude', pl_g_low: 'Très bas', pl_g_normal: 'Normal', pl_g_high: 'Très haut',
    pl_measured_on: 'relevé du {d}', pl_share: '{p}&nbsp;% des relevés de cette saison depuis {y} étaient plus bas',
    pl_at_place: 'à l\u2019adresse', pl_in_commune: 'dans la commune', pl_here_commune: '{a} ici, {b} dans la commune', pl_lv_here: '{a} à l\u2019adresse',
    pl_lv_very_low: 'très faible', pl_lv_low: 'faible', pl_lv_moderate: 'moyen', pl_lv_high: 'fort', pl_lv_very_high: 'très fort',
    pl_zone: '{w} (zone {n})', pl_zone_1: 'très faible', pl_zone_2: 'faible', pl_zone_3: 'modéré', pl_zone_4: 'moyen', pl_zone_5: 'fort',
    pl_class: '{w} (classe {n})', pl_radon_1: 'faible', pl_radon_2: 'faible', pl_radon_3: 'significatif',
    pl_sites: '{n} à moins de {r}&nbsp;km, aucune Seveso', pl_sites_seveso: '{n} à moins de {r}&nbsp;km, dont {s} Seveso', pl_report: 'Le rapport complet sur Géorisques',
    rk_flood: 'Inondation', rk_groundwater_flooding: 'Remontée de nappe', rk_coastal: 'Risques côtiers', rk_earthquake: 'Séisme', rk_ground_movement: 'Mouvements de terrain',
    rk_coastline_retreat: 'Recul du trait de côte', rk_clay_shrink_swell: 'Argiles (retrait-gonflement)', rk_avalanche: 'Avalanche', rk_forest_fire: 'Feux de forêt',
    rk_volcano: 'Éruption volcanique', rk_cyclone: 'Cyclone', rk_radon: 'Radon', rk_industrial_sites: 'Installations classées', rk_nuclear: 'Nucléaire',
    rk_hazardous_pipelines: 'Canalisations de matières dangereuses', rk_soil_pollution: 'Pollution des sols', rk_dam_failure: 'Rupture de barrage', rk_mining: 'Risques miniers',
    page_map: 'Carte', ma_surf: 'Surf', ma_kite: 'Kite', ma_boat: 'Bateau', ma_shore_fishing: 'Pêche', mp_swell: 'houle', mp_wind: 'vent',
    mp_rising: 'monte', mp_falling: 'descend', mp_stage_high: 'tiers haut', mp_stage_mid: 'mi-marée', mp_stage_low: 'tiers bas', mp_facing: 'tournée vers {d}°',
    mp_keep: 'Garder', mp_kept: 'Gardée', mp_keep_help: 'Garder cette plage dans la page Mer, sur tous les écrans', mp_unkeep_help: 'Retirer cette plage de la page Mer',
    mp_full: '6 plages au plus : retirez-en une pour garder celle-ci.', mp_keep_error: 'L\u2019étoile n\u2019a pas été enregistrée.', mp_open: 'Page Mer', mp_close: 'Fermer',
    mp_no_verdict: 'non évalué', mp_near: 'près de {n}', mp_place_note: 'Un lieu de la côte, sans prévision.', pl_port: 'Port', pl_slipway: 'Cale de mise à l\u2019eau',
    pl_anchorage: 'Mouillage', pl_dive: 'Site de plongée', pl_bathing: 'Site de baignade', mp_loading: 'Chargement de la carte\u2026',
    mp_no_gl: 'Carte indisponible sur cet appareil', mp_error: 'La carte ne s\u2019est pas chargée.',
    mp_layers: 'Calques', mp_l_towns: 'Météo des villes', mp_towns_paused: 'En pause : le serveur public limite les lectures de l\u2019heure.',
    mp_moment: 'Échéance', mp_now: 'Maintenant', mp_tomorrow: 'Demain {h}', mp_town_now: 'Maintenant · {t}', mp_today: 'Aujourd\u2019hui',
    mp_kind_beach: 'Plage', mp_kind_ski: 'Domaine skiable', mp_go_beach: 'Plage', mp_go_mountain: 'Montagne', mp_go_beach_about: 'Page Mer : {n}, à {km}&nbsp;km',
    mp_beach_loading: 'Lecture de la mer de cette plage\u2026', mp_ski_loading: 'Lecture des altitudes de ce domaine\u2026', mp_part_failed: 'Pas encore lu : nouvel essai dans une minute.',
    mp_uv_max: 'UV max {v}', mp_ski_top: 'Sommet', mp_ski_foot: 'Pied', mp_ski_snow: 'Neige : {top} en haut, {foot} en bas', mp_ski_snow_one: 'Neige : {v}',
    mp_ski_no_alt: 'Ce domaine n\u2019a pas d\u2019altitude connue.',
    mp_dry: 'sec', mp_humidity: 'humidité {n}&nbsp;%', mp_rain_mm: 'pluie {v} mm',
    mp_point: 'Point choisi', mp_saved_place: 'Lieu gardé', mp_point_loading: 'Lecture de la météo de ce point\u2026', mp_town_loading: 'Lecture de la météo de cette ville\u2026', mp_town_failed: 'La météo de cette ville n\u2019a pas pu être lue.',
    mp_point_failed: 'La météo de ce point n\u2019a pas pu être lue.', mp_keep_place: 'Garder ce lieu', mp_all_weather: 'Toute sa météo',
    mp_rename: 'Renommer', mp_remove: 'Retirer', mp_remove_ask: 'Retirer «&nbsp;{n}&nbsp;» de vos lieux&nbsp;?', mp_cancel: 'Annuler', mp_keep_ok: 'Garder',
    mp_name_label: 'Nom du lieu', mp_name_placeholder: 'Ex.&nbsp;: Maison de campagne', mp_icon: 'Icône',
    mp_name_ideas: ['Maison de campagne', 'Coin de pêche', 'Chalet'],
    mp_icon_pin: 'Repère', mp_icon_home: 'Maison', mp_icon_fish: 'Pêche', mp_icon_mountain: 'Montagne', mp_icon_waves: 'Mer', mp_icon_star: 'Étoile',
    mp_places: 'Lieux', mp_places_hint: 'Double-clic ou appui long sur la carte&nbsp;: la météo de ce point, à garder sous un nom.',
    mp_pick_hint: 'Double-clic ou appui long&nbsp;: la météo de ce point', mp_home_place: 'le lieu de Home Assistant',
    mp_saved_full: '{n} lieux au plus&nbsp;: retirez-en un pour en garder un autre.', mp_saved_error: 'Home Assistant n\u2019a pas gardé ce changement.',
    at_menu: 'Choisir le lieu affiché', at_add: 'Ajouter un lieu sur la carte', at_back: 'Revenir à {n}',
    mp_l_flow: 'Vent prévu (animé)', mp_l_wind: 'Vent mesuré', mp_flow_at: 'Vent prévu pour {t}',
    mp_flow_at_old: 'Vent prévu pour {t} (le suivant n\u2019est pas encore lu)', mp_flow_strong: '{s} et plus',
    mp_flow_loading: 'Chargement du vent prévu\u2026', mp_flow_failed: 'Le vent prévu n\u2019a pas pu être chargé.',
    mp_flow_off: 'Le vent prévu n\u2019est pas disponible pour le moment.', mp_wind_at: 'Vent mesuré à {t}',
    mp_wind_loading: 'Chargement du vent\u2026', mp_wind_failed: 'Le vent n\u2019a pas pu être chargé.',
    mp_wind_empty: 'Aucune mesure de vent dans cette zone.', mp_wind_from: 'Vent {s} {d}', mp_wind_calm: 'Vent {s}, sans direction',
    mp_wind_gusts: 'Rafales {s}', mp_station_at: 'Station à {a} m · mesure de {t}', mp_station_at_noalt: 'Station · mesure de {t}',
    mp_buoy_at: 'Bouée au large · mesure de {t}', mp_station: 'Station de Météo-France', mp_buoy_name: 'Bouée {name}',
    mp_wind_note: 'Mesuré, pas une prévision : la moyenne sur 10 minutes ; le bec montre où va le vent.',
    mp_l_radar: 'Pluie au radar', mp_radar_at: 'Radar de pluie · {t}', mp_radar_play: 'Lecture', mp_radar_pause: 'Pause',
    mp_radar_slider: 'Image du radar, de la plus ancienne à la plus récente', mp_radar_legend: 'Intensité de la pluie en millimètres par heure',
    mp_radar_note: 'Mesuré par radar, pas une prévision.', mp_radar_loading: 'Chargement du radar de pluie\u2026',
    mp_radar_failed: 'Le radar de pluie n\u2019a pas pu être chargé.', mp_radar_off: 'Le radar de pluie n\u2019est pas disponible pour le moment.',
    mp_radar_none: 'Pas de radar sur cette zone : France, Antilles, La Réunion et Nouvelle-Calédonie seulement.',
    station_n: 'Station {n}', mtn_now: 'en ce moment', mtn_from: 'dès {t}', mtn_snow_down: 'Neige {w} jusqu\u2019au pied',
    mtn_snow_top: 'Neige {w} en haut, pluie en bas', mtn_rain: 'Pluie {w} jusqu\u2019en haut', mtn_snow: 'Neige {w}', mtn_rain_only: 'Pluie {w}',
    mtn_dry: 'Sec pour 24&nbsp;h', mtn_fine: 'grand beau {d}', iso0: 'Iso 0', iso_up: 'jusqu\u2019à {v} {d}', iso_down: 'descend à {v} {d}',
    iso_steady: 'stable sur 3 jours',
    iso_below_base: '0&nbsp;°C sous le pied', iso_above_top: '0&nbsp;°C au-dessus du haut', iso_below_top: '0&nbsp;°C sous le haut',
    iso_above_base: '0&nbsp;°C au-dessus du pied', iso_said: '{w}, d\u2019après les températures', iso_vigie: 'calcul de Vigie entre pied et haut',
    iso_note_derived: 'Iso 0&nbsp;°C en pointillés (\u2248 dans le tableau)&nbsp;: placée par Vigie entre les températures du pied et du haut, là où celle du modèle les contredisait.',
    iso_note_marks: '{m}&nbsp;: ce que disent les températures du pied et du haut, là où l\u2019iso 0&nbsp;°C du modèle les contredisait.',
    iso_note_inversion: 'Plus froid au pied qu\u2019en haut (inversion)&nbsp;: l\u2019iso 0&nbsp;°C reste celle du modèle.',
    fresh_snow: 'Neige fraîche', snow_none: 'rien sur {n} jours', chance_p: 'chance {p}&nbsp;%',
    aval_no_bulletin: 'pas de bulletin', aval_not_covered: 'non couvert', aval_bulletin: 'Bulletin d\u2019avalanches',
    aval_above: 'au-dessus de {a}', aval_below: 'en dessous de {b}', aval_between: 'de {a} à {b}', aval_all: 'à toutes les altitudes',
    aval_treeline: 'la limite des arbres', aval_earlier: 'd\u2019abord, ', aval_later: 'puis, ', aval_peak: 'maximum du bulletin', aspects_all: 'toutes les pentes',
    aspects: 'pentes {l}', aspect_names: ['N', 'NE', 'E', 'SE', 'S', 'SO', 'O', 'NO'], trend: 'Tendance : {t}', trend_decreasing: 'en baisse',
    trend_steady: 'stable', trend_increasing: 'en hausse', next_bulletin: 'Ensuite : {t}',
    aval_none: 'Pas de bulletin d\u2019avalanche en cours pour ce lieu (hors saison, ou bulletin expiré).',
    aval_outside: 'Aucun bulletin d\u2019avalanche relayé par Vigie ne couvre ce lieu.', aval_unavailable: 'Le bulletin d\u2019avalanche ne répond pas pour le moment.',
    mtn_24h: '24&nbsp;h · en haut et en bas', mtn_top: 'en haut', mtn_base: 'en bas', snow_word: 'neige', rain_word: 'pluie',
    mtn_phase_note: 'Neige ou pluie estimée d\u2019après la température de l\u2019heure.', mtn_days: '{n} jours · en haut', mtn_days_legend: 'neige fraîche · max/min · vent 10&nbsp;m',
    mtn_days_legend_nosnow: 'max/min · vent 10&nbsp;m',
    snow_ground: 'Neige au sol · du pied au sommet', snow_none_here: 'pas de neige', snow_measured: 'mesuré&nbsp;: {v}',
    snow_day0: 'aujourd\u2019hui', snow_day1: 'hier',
    snow_note: 'Barres : modèle de Météo-France pour le massif {m}, terrain plat ({d}).', snow_note_any: 'Barres : modèle de Météo-France, terrain plat ({d}).',
    snow_note_between: 'Entre deux paliers de 300&nbsp;m, la hauteur est interpolée.',
    snow_note_scale: 'Une barre pleine = {s}, un pointillé par mètre.',
    snow_note_station: 'En bleu : hauteur mesurée {w} par le poste {n}.',
    mtn_old: 'L\u2019instance Vigie ne donne pas encore la météo à l\u2019altitude choisie : la page Montagne attend sa mise à jour.',
    mtn_no_area: 'Aucun domaine skiable du même nom ni à cette position : choisissez-le, ou saisissez l\u2019altitude du haut, dans l\u2019éditeur de la carte.',
    mtn_area_gone: 'Le domaine skiable choisi n\u2019est plus à moins de 30&nbsp;km de cette position : choisissez-en un autre dans l\u2019éditeur de la carte.',
    mtn_heights_of: 'Altitudes des remontées du domaine {n}',
    mtn_credit_snow: 'nivologie',
    mtn_tab_domain: 'Domaine', mtn_tab_aval: 'Avalanche', mtn_tab_alt: 'Altitude',
    mtn_ribbon_t: 'Frise 72&nbsp;h · iso 0&nbsp;°C et vent à 10&nbsp;m', mtn_ribbon_legend: 'iso 0&nbsp;°C · vent à 10&nbsp;m · rafales · précipitations',
    mtn_ribbon_k: 'Iso 0 °C, vent à 10 m du sol et précipitations · 72 h', mtn_ribbon_iso: 'Iso 0 °C (m)', mtn_ribbon_wind: 'Vent (10&nbsp;m), rafales (km/h) · précipitations',
    mtn_line_top: 'Sommet {m}', mtn_line_base: 'Pied {m}', mtn_row_sky: 'Ciel {a}', mtn_row_wind: 'Vent/raf.', mtn_row_mm: 'Précip.',
    mtn_sum_snow: 'Neige au sol&nbsp;: {p}', mtn_sum_snow_k: 'Neige au sol',
    loading: 'Chargement\u2026', not_found: 'Aucune entrée Vigie chargée dans Home Assistant.',
    weather_off: 'L\u2019option « Météo du lieu et carte du tableau de bord » de cette entrée est décochée.',
    error: 'Les données de Vigie ne répondent pas pour le moment.',
    updated: 'Mis à jour à {t}', feels: 'ressenti {t}', gusts: 'rafales', kmh: 'km/h',
    warning: 'Vigilance {level}', level_yellow: 'jaune', level_orange: 'orange', level_red: 'rouge',
    rain_in: 'Pluie dans {n}&nbsp;min', rain_now: 'Il pleut', rain_none: 'Pas de pluie dans l\u2019heure', rain_none_half: 'Pas de pluie dans la demi-heure',
    until: 'jusqu\u2019à {t}', from: 'dès {t}',
    no_warning: 'Aucune vigilance en cours', warnings_unknown: 'Vigilances inconnues', dry: 'sec',
    data: 'Données', relayed: 'relayées par Vigie', warning_of: '{p} {level}',
    gusts_abbr: 'raf.', updated_short: 'màj {t}', daylight: '{d} de jour', moon_lit: 'lune {n}&nbsp;%', moon_waxing: 'croissante', moon_waning: 'décroissante',
    air_k: 'air', clouds_k: 'nuages', freezing_k: 'isotherme 0', cloud_levels: ['H', 'M', 'B'], uv_words: ['faible', 'modéré', 'élevé', 'très élevé', 'extrême'],
    baro_words: ['tempête', 'pluie', 'variable', 'beau temps', 'très sec'], hum_words: ['sec', 'confort', 'humide', 'très humide'],
    aqi_word: ['bon', 'assez bon', 'moyen', 'dégradé', 'mauvais', 'très mauvais'],
    snow_in: 'Neige dans {n}&nbsp;min', snow_now: 'Il neige', rain_at: 'Pluie {d}à {t}', snow_at: 'Neige {d}à {t}', amount_until: '{mm} jusqu\u2019à {d}{t}', int_light: 'faible', int_moderate: 'modérée', int_heavy: 'forte',
    then: '{a}, puis {b}', then_on: 'puis {b}', next_rain: 'Prochaine pluie {d}vers {t}', dry_until: 'Sec jusqu\u2019à {d}{t}',
    hours_by: '{h}&nbsp;h · par {n}&nbsp;h', hours_each: '{h}&nbsp;h · heure par heure', night: 'nuit', sun: 'soleil',
    days_title: '{n} jours · max et min', days_title_short: '{n} jours', sun_days: 'Soleil · heures par jour', sun_h: '{n} h', sun_min: '{n} min', today_short: 'Auj.',
    rain_until: 'La pluie d\u2019ici {t}', noon: 'midi', dry_word: 'Sec', lull: 'Accalmie', light_kind: '{k} faible',
    in_hour: 'Dans l\u2019heure · toutes les {n}&nbsp;min', in_half_hour: 'Dans la demi-heure · toutes les {n}&nbsp;min', now_short: 'maint.', radar_piaf: 'radar PIAF',
    radar_extended: 'radar prolongé par Vigie',
    quarter_until: 'Jusqu\u2019à {t} · par quart d\u2019heure', in_all: '{mm} en tout', gusts_unit: 'rafales km/h', peak_at: '{v} à {t}',
    h48: '{n}&nbsp;h · heure par heure', h48_legend: 'mm · chance de pluie · vent', h48_legend_nop: 'mm · vent', chance: 'chance',
    h48_legend_sky: 'ciel · mm · vent', sky_rows: 'nuages hauts · moyens · bas', bolts_arome: 'éclairs AROME',
    storm_possible: 'Orage possible', storm_likely: 'Orage probable', storm_span: '{w} {d}de {a} à {b}', storm_until: '{w} jusqu\u2019à {d}{b}',
    storm_peak: 'Le plus fort vers {t} · {v} {w} / 100&nbsp;km²', storm_peak_now: 'Le plus fort maintenant · {v} {w} / 100&nbsp;km²', bolt_one: 'éclair', bolt_many: 'éclairs',
    hail: 'Grêle', hail_none: 'non', hail_small_hail: 'petite grêle', hail_hail: 'grêle',
    visibility: 'Visibilité', vis_none: 'bonne', vis_reduced: 'réduite', vis_very_reduced: 'très réduite',
    chances: 'Chances par {h}&nbsp;h', chances_src: '{n} scénarios PE-AROME · fin du créneau', chances_src_plain: 'PE-AROME · fin du créneau',
    pe_rain: 'Pluie \u2265&nbsp;1&nbsp;mm', pe_gust56: 'Rafales \u2265&nbsp;56', pe_gust93: 'Rafales \u2265&nbsp;93', pe_storm: 'Orage', pe_snow: 'Neige \u2265&nbsp;1&nbsp;mm', pe_hail: 'Grêle',
    kind_rain: 'Pluie', kind_drizzle: 'Bruine', kind_freezing: 'Pluie verglaçante', kind_snow: 'Neige', kind_wet_snow: 'Neige mouillée',
    kind_rain_snow: 'Pluie et neige', kind_ice_pellets: 'Granules de glace', kind_snow_pellets: 'Neige roulée', kind_hail: 'Grêle',
    kind_unknown: 'Précipitations',
    read_at: 'lue à {t}', bulletin: 'Le bulletin et les conseils de {issuer}', bulletin_plain: 'Le bulletin officiel',
    floods: 'Crues', no_river: 'Aucun tronçon de rivière en vigilance près du lieu.',
    no_coverage: 'Aucune source d\u2019alertes officielles relayée par Vigie ne couvre ce lieu.',
    nothing: 'Aucune vigilance en cours ni annoncée.', official_text: 'texte officiel tel quel',
    quakes: 'Séismes proches', quake: 'Séisme M&nbsp;{m} à {km}&nbsp;km', quake_dir: 'Séisme M&nbsp;{m} à {km}&nbsp;km {dir}',
    nothing_to_report: 'Rien à signaler', not_relayed: 'Alertes officielles non relayées ici',
    yesterday: 'hier', today_word: 'aujourd\u2019hui',
    sea_rising: 'La mer monte', sea_falling: 'La mer descend', tide: 'Marée', coef: 'coef. {c} (estimé)',
    high_short: 'PM', low_short: 'BM', waves: 'Vagues', water: 'eau',
    sea_CALM: 'calme', sea_SMOOTH: 'belle', sea_MODERATE: 'agitée', sea_ROUGH: 'forte', sea_VERY_ROUGH: 'très forte', sea_HIGH: 'grosse', sea_PHENOMENAL: 'énorme',
    spot_chosen: 'spot choisi', spot_nearest: 'spot le plus proche, à {km}&nbsp;km',
    act_surf: 'Surf', act_kite: 'Kite / wing', act_boat: 'Bateau', act_shore_fishing: 'Pêche à pied',
    verdict_good: 'Bon', verdict_possible: 'Possible', verdict_poor: 'Déconseillé', no_verdict: 'Pas de verdict', cannot_judge: 'Ne peut pas être jugé ici',
    rules_note: 'Règles de Vigie, pas pour la sécurité ni la navigation',
    tide_note: 'Marée du large calculée par Vigie, pas pour la navigation ; dans une baie, la marée réelle peut arriver plus d\u2019une heure après.',
    milder: 'Plus doux que la normale', cooler: 'Plus frais que la normale', near_normal: 'Proche des normales',
    gust_near_record: 'Rafales proches du record de {month}', gust_record: 'Rafales au niveau du record de {month}',
    today_vs: 'Aujourd\u2019hui, comparé à {month}', station_at: 'station à {km}&nbsp;km',
    gusts_kmh: 'Rafales, en km/h', measured_lbl: 'mesuré {v}', forecast_lbl: 'prévu {v}', record_lbl: 'record {v} ({y})',
    forecast_src: 'prévu : {src}', measured_wind: 'Vent mesuré', ago: 'il y a {n}&nbsp;min', station: 'Station {n}',
    normal_foot: 'Données : Météo-France (fiches climatologiques, observations) · comparaison calculée par Vigie',
    st_yesterday: 'Hier', st_ago2: 'Avant-hier', st_day_at: '{d} à {n}', st_rain: '{mm} de pluie', st_dry: 'sec', st_wind: 'vent moyen {v}&nbsp;km/h',
    st_normal: 'Normale de {month}&nbsp;: {a}° / {b}°', st_doubtful: 'Des mesures en cours de vérification ne sont pas montrées.',
    normal_foot_since: 'Données : Météo-France (fiches climatologiques, records depuis {y}, observations) · comparaison calculée par Vigie',
    heat_record: 'Au-dessus du record de chaleur de {month}', cold_record: 'Sous le record de froid de {month}',
    mostly_night: 'Surtout la nuit&nbsp;: minimum {d}° {where}', mostly_day: 'Surtout le jour&nbsp;: maximum {d}° {where}',
    above_normal: 'au-dessus de la normale', below_normal: 'sous la normale', month_span: '{month}, records et normales',
    heat_record_lbl: 'record de chaleur', cold_record_lbl: 'record de froid', day_max_lbl: 'maximum du jour', day_min_lbl: 'minimum du jour',
    normal_max_lbl: 'normale du maximum', normal_min_lbl: 'normale du minimum', rain_day: 'Pluie du jour', forecast_word: 'prévue',
    rain_month_normal: 'normale du mois {v}&nbsp;mm', record_on: 'record {v} · {d}',
    weather_title: 'Météo', home_entity: 'entité météo de la maison, pas Vigie',
    season: 'De saison', tomorrow: 'demain', day_after: 'après-demain',
    aval: 'Avalanches', aval_word: ['', 'faible', 'limité', 'marqué', 'fort', 'très fort'], aval_pill: 'Avalanches · risque {l} ({w})',
    aval_sector: 'Secteur : {n}', aval_until: 'Bulletin valable jusqu\u2019à {t}', aval_note: 'Risque du bulletin de montagne (BRA), distinct de la vigilance',
    aval_link: 'Le bulletin d\u2019avalanche de {issuer}',
    problem_new_snow: 'neige fraîche', problem_wind_slab: 'neige soufflée', problem_persistent_weak_layers: 'couches fragiles persistantes',
    problem_wet_snow: 'neige mouillée', problem_gliding_snow: 'avalanches de glissement', problem_cornices: 'corniches',
    problem_favourable_situation: 'situation favorable', problem_no_distinct_avalanche_problem: 'pas de problème avalancheux marqué',
    drought: 'Sécheresse', drought_vigilance: 'vigilance', drought_alerte: 'alerte', drought_alerte_renforcee: 'alerte renforcée', drought_crise: 'crise',
    restrictions: 'restrictions d\u2019eau', restrictions_long: 'Des restrictions d\u2019usage de l\u2019eau sont en vigueur.',
    water_AEP: 'Eau potable', water_SUP: 'Eaux de surface', water_SOU: 'Eaux souterraines', until_date: 'jusqu\u2019au {d}',
    drought_link: 'Les restrictions sur VigiEau',
    pollen: 'Pollens', pollen_pill: 'Pollens · {s}', pollen_det: 'jusqu\u2019à {p}&nbsp;grains/m³',
    pollen_note: 'Pic du jour en grains par m³ d\u2019air, prévision du modèle européen CAMS, pas un comptage.',
    species_alder: 'aulne', species_birch: 'bouleau', species_grass: 'graminées', species_mugwort: 'armoise', species_olive: 'olivier',
    species_ragweed: 'ambroisie',
    pollen_word: ['', 'très faible', 'faible', 'modéré', 'élevé', 'très élevé', 'extrêmement élevé'], today: 'aujourd\u2019hui',
    pollen_atmo_note: 'Indice d\u2019Atmo France pour la commune ({n}), sur {d} jours.',
    soil: 'Sols', soil_note: 'Humidité du sol sur 10 jours, comparée aux années 1991-2020 (Météo-France, maille de 8 km).',
    soil_class: { extremely_dry: 'Extrêmement sec', very_dry: 'Très sec', moderately_dry: 'Modérément sec', normal: 'Autour de la normale',
      moderately_wet: 'Modérément humide', very_wet: 'Très humide', extremely_wet: 'Extrêmement humide' },
    soil_dry: 'sec', soil_normal: 'normal', soil_wet: 'humide',
    soil_back_dry: 'Un sol aussi sec revient {p} en cette saison.', soil_back_wet: 'Un sol aussi humide revient {p} en cette saison.',
    soil_period: ['moins d\u2019une année sur 25', 'une année sur 10 à 25', 'une année sur 5 à 10'],
    sarg: 'Sargasses', sarg_word: ['', 'très faible', 'faible', 'moyen', 'élevé', 'très élevé'], sarg_pill: 'Sargasses · H2S {w}',
    sarg_line: 'Gaz des algues échouées, moyenne des 24 h publiée {d} à midi.', sarg_sensor: '{h} capteur sur {n} · {w}',
    sarg_sensors: '{h} capteurs sur {n} · {w}', sarg_note: 'Mesuré par Madininair près du rivage : une mesure, pas une prévision des échouements.',
    sarg_title: 'Gaz des sargasses échouées', sarg_when: '{d}, midi', sarg_sub: 'H2S, moyenne des 24 h, un point par capteur de Madininair.',
    sarg_view_note: 'Une mesure de l\u2019air près du rivage, pas une prévision des échouements.',
    ecl: 'Éclipse', ecl_kind: { total: 'totale', annular: 'annulaire', partial: 'partielle' }, ecl_today: 'aujourd\u2019hui', ecl_tomorrow: 'demain',
    ecl_pill: 'Éclipse {d} · {p}', ecl_pill_central: 'Éclipse {k} {d}', ecl_hidden: '{p} du Soleil caché à {t}', ecl_span: 'de {a} à {b}',
    ecl_sun_at: 'Soleil à {a}°', ecl_sun_down: 'Soleil couché', ecl_here: 'Éclipse {k} ici', ecl_here_hidden: '{p} du Soleil caché',
    ecl_total_for: '{d} de totalité', ecl_annular_for: '{d} d\u2019anneau', ecl_begin: 'Début', ecl_max: 'Maximum', ecl_end: 'Fin',
    ecl_rise: 'Le Soleil se lève éclipsé à {t}', ecl_set: 'Le Soleil se couche éclipsé à {t}', ecl_rise_short: 'lever', ecl_set_short: 'coucher',
    ecl_clouds: 'Les nuages à l\u2019heure du maximum', ecl_hourly: 'Prévision heure par heure', ecl_cover: '{p} de nuages',
    ecl_ens: 'Prévision · {n} scénarios ECMWF', ecl_ens_later: 'Prévision · scénarios ECMWF', ecl_ens_clear: '{k}/{n} dégagés', ecl_from: 'dès le {d}',
    ecl_past: 'Années passées · {y}', ecl_past_clear: '{p} dégagé', ecl_clear: 'dégagé (\u2264 25 %)', ecl_between: 'entre les deux', ecl_cloudy: 'couvert (\u2265 75 %)',
    ecl_later: 'La prévision d\u2019ensemble s\u2019ajoutera 14 jours avant l\u2019éclipse.',
    ecl_uncertain: 'Plusieurs jours avant, la prévision des nuages reste incertaine : les scénarios se contredisent souvent.',
    ecl_safety: 'Ne jamais regarder le Soleil sans lunettes d\u2019éclipse.', ecl_elsewhere: '{k} ailleurs sur sa bande',
    fire: 'Feux de forêt', fire_word: ['', 'faible', 'modéré', 'élevé', 'très élevé'], fire_pill: 'Feux de forêt · danger {w}',
    fire_note: 'Météo des forêts : un danger pour tout le département, publié de juin à septembre.', dept: 'Département : {n}',
    dir_from: ['du nord', 'du nord-est', 'd\u2019est', 'du sud-est', 'du sud', 'du sud-ouest', 'd\u2019ouest', 'du nord-ouest'],
    dir_to: ['au nord', 'au nord-est', 'à l\u2019est', 'au sud-est', 'au sud', 'au sud-ouest', 'à l\u2019ouest', 'au nord-ouest'],
    beach_n: 'Plage {n}', high_at: 'pleine mer {t}', low_at: 'basse mer {t}', swell_k: 'Houle', wind_k: 'Vent', wind_onshore: 'de mer',
    wind_offshore: 'de terre', wind_cross_shore: 'le long de la côte', baines: 'Baïnes', baines_now: 'En cours', baines_until: 'jusqu\u2019à {t}',
    baines_tip: 'Courant des baïnes le plus fort de {a} à {b} (basse mer à {low})', water_quality: 'Qualité de l\u2019eau', water_quality_short: 'Qualité',
    quality_excellent: 'Excellente', quality_good: 'Bonne', quality_sufficient: 'Suffisante', quality_poor: 'Insuffisante', quality_unclassified: 'Non classée',
    quality_d: 'classe sur 4 ans', quality_d_short: 'sur 4 ans', guard_k: 'Plage surveillée', guard_k_short: 'Surveillance', guard_v: 'En saison', guard_d: 'pas tous les jours', guard_d_short: 'selon les jours', sunset_k: 'Coucher du soleil',
    sunrise_k: 'Lever du soleil', sunrise_d: 'lever {t}', sunset_d: 'coucher {t}', activities: 'Activités', next_24h: 'dans les 24&nbsp;h',
    best_from: 'au mieux {a}\u2013{b}', best_until: 'au mieux jusqu\u2019à {b}', tide_24: 'Marée · 24&nbsp;h', tide_nav: 'pas pour la navigation',
    next_hours: 'Les prochaines heures', every_3h: 'toutes les 3&nbsp;h', row_waves: 'Vagues <small>m</small>', row_period: 'Période <small>s</small>',
    row_wind: 'Vent <small>km/h</small>', sea_at: 'La mer à {t}', part_swell1: 'Houle principale', part_swell2: 'Houle secondaire',
    part_wind: 'Mer du vent', part_long: 'longue, du large', part_medium: 'période moyenne', part_short: 'période courte', part_chop: 'clapot local', part_from: 'de {d}', part_dirs: ['N', 'NE', 'E', 'SE', 'S', 'SO', 'O', 'NO'],
    part_none: 'presque rien', wind_from: 'vent {d}', parts_note: 'Longueur des traits = hauteur ; la mer du vent suit le vent.',
    hmax_note: 'Vague max probable : {m} (une vague sur environ mille).', parts_note_short: 'Mer du vent : sens du vent · vague max probable {m}',
    parts_note_short_nomax: 'Mer du vent : dans le sens du vent', bathing_source: 'ministère de la Santé (data.gouv.fr)',
  },
  en: {
    page_home: 'Home', page_details: 'Details', page_alerts: 'Alerts', page_sea: 'Sea', page_mountain: 'Mountain', page_normal: 'Normal?',
    page_surf: 'Surf', page_plage: 'Beach', bf_none: 'No beach to show here',
    marine_time: 'Time', marine_dir: 'Direction', marine_kn: 'kn', marine_diff: 'Gust spread', marine_profile: 'Seabed profiles',
    marine_more: 'Beach details and forecast',
    ribbon_k: 'Tide, swell and wind \u00b7 72 h', ribbon_swell: 'Swell (m) \u00b7 Vigie score', ribbon_wind: 'Wind and gusts (km/h)',
    marine_prev: 'One hour earlier', marine_next: 'One hour later', coef_short: 'coef ',
    marine_no_wind: 'Wind unavailable at this hour', marine_sand: 'of sand at this hour', marine_level: '{v} m at {t}', marine_water: 'water now',
    sf_faces: 'The beach faces {d} · {deg}°', sf_key_swell: 'Swell from {d}', sf_key_wind: 'Wind from {d}', sf_score_of: 'out of {n}',
    sf_head_on: 'head-on', sf_bias: 'at an angle', sf_off: 'off the axis', sf_swell_chip: 'Swell {w} · {a}°', sf_wind_chip: 'Wind {w}',
    sf_rising: 'rising', sf_falling: 'falling', sf_bottom_k: 'Bottom', sf_b_sand: 'Sand', sf_b_rock: 'Rock', sf_b_gravel: 'Gravel', sf_b_mixed: 'Mixed', sf_b_mud: 'Mud',
    sf_survey_d: 'surveyed {y}', sf_survey_d_any: 'sea floor surveyed', sf_cut_k: 'Sea floor in section', sf_calc: 'worked out', sf_cut_label: 'SECTION · SURVEY {y}', sf_cut_label_any: 'SECTION OF THE SEA FLOOR',
    sf_breaks_at: 'Breaks at \u2248\u00A0{m}\u00A0m', sf_breaks_line: 'The wave breaks about {m}\u00A0m from the spot, in {h}\u00A0m of water (estimate).',
    sf_breaks_none: 'The swell finds too little depth to break on this profile.', sf_breaks_unknown: 'Swell height unknown: no breaking point estimated.',
    sf_ind_k: 'What the profile says', sf_slope: 'Slope of the upper beach', sf_shore: 'Shoreline (0 m IGN69)', sf_at_m: 'at {m}\u00A0m',
    sf_bar: 'Sand bar', sf_bar_v: '{a}\u00A0m, crest at {d}\u00A0m', sf_bar_none: 'none found', sf_deep300: 'Depth at 300\u00A0m',
    sf_nofloor: 'No survey of the sea floor for this beach: the swell and the wind are given, not the section.',
    sf_out_k: 'The coming hours', sf_out_d: 'swell, Vigie\u2019s rating, tide', sf_best: 'Best: {t}', sf_days_k: 'Day by day', sf_best_h: 'best {t} \u00B7 {p}/{n}',
    sf_note_floor: 'The sea floor is that of a survey of {y}: a sand bar moves within days of a storm.', sf_note_floor_any: 'The sea floor is that of a survey: a sand bar moves within days of a storm.', sf_note: 'The breaking point is an estimate and the rating is worked out by Vigie: neither replaces safety advice.', sf_note_rating: 'The rating is worked out by Vigie: it does not replace safety advice.', sf_not_nav: 'not for navigation',
    pl_sea: '{w} sea', pl_wind_sub: '{w} wind of {v}\u00A0km/h', pl_wind_sub0: 'wind of {v}\u00A0km/h',
    pl_sand_now: 'of sand now', pl_sand_high: 'at high water', pl_sand_low: 'at low water', pl_cut_label: 'BEACH IN SECTION \u00B7 SURVEY {y}', pl_cut_label_any: 'BEACH IN SECTION',
    pl_sand_of: '\u2248\u00A0{m}\u00A0m of sand', pl_high_level: 'high water {v}\u00A0m', pl_low_level: 'low water {v}\u00A0m', pl_tide_now: '{v}\u00A0m now',
    pl_cut_survey: 'The sand is that of the profile surveyed in {y}.', pl_cut_survey_any: 'The sand is that of the profile surveyed.', pl_cut_note: 'Vigie\u2019s tide is laid on IGN69 as if it were the mean level: the gap is not worked out. Dune foot: the mark at +4\u00A0m IGN69.',
    pl_rain_k: 'Rain', pl_dry: 'Dry', pl_this_hour: 'this hour', pl_dry_day: 'dry', pl_fish_d: 'low tide', pl_baines_key: 'rip currents in orange',
    pl_hours_k: 'The hours to come', pl_hours_d: 'sky, rain, wind km/h', pl_days_k: 'The days to come', pl_days_d: 'sky, rain, wind, sea',
    pl_note: 'Tide worked out by Vigie, not for navigation. The baine currents follow the site\u2019s rule (3 hours before to 3 hours after low water): they are not observed. Vigie replaces neither the lifeguards\u2019 advice nor the official warnings.',
    page_place: 'Place', pl_water: 'Water &amp; Soil', pl_risks: 'Risks', pl_sargassum: 'Sargassum', pl_eclipse: 'Eclipse', pl_swipe: 'swipe', pl_groundwater: 'Groundwater', pl_natural: 'Natural', pl_technological: 'Technological',
    pl_summary: 'Summary', pl_climate: 'Climate', pl_rising_48: 'rising 48&nbsp;h', pl_falling_48: 'falling 48&nbsp;h', pl_steady_48: 'steady 48&nbsp;h',
    lieu_official: 'Official warnings', lieu_official_short: 'Warnings', lieu_floods: 'Floods: {level}', lieu_floods_none: 'Floods: none',
    lieu_massif: 'Massif', lieu_water: 'Rivers, groundwater &amp; drought', lieu_no_restr: '0 restr.', lieu_soils: 'Soil',
    lieu_soil_short: { extremely_dry: 'Extremely dry', very_dry: 'Very dry', moderately_dry: 'Moderately dry', normal: 'Normal',
      moderately_wet: 'Moderately wet', very_wet: 'Very wet', extremely_wet: 'Extremely wet' },
    lieu_risks: 'Risks at the address &amp; commune', lieu_in_commune: 'In the commune', lieu_icpe: '{n} ICPE (&lt;&nbsp;{r}&nbsp;km, {s} Seveso)',
    lieu_climate: 'Normals &amp; records {month}', lieu_normal_of: '{month} normal', lieu_yday: 'yesterday', lo_v: 'low {v}', hi_v: 'high {v}', lieu_yday2: '2 days ago',
    lieu_rain_short: 'Rain d.', lieu_record: 'record {v} ({y})', lieu_other_rivers: 'Other rivers nearby', lieu_clay: 'Clay',
    pl_falling: 'falling for two days', pl_rising: 'rising for two days', pl_steady: 'steady for two days',
    pl_falling_now: 'falling', pl_rising_now: 'rising', pl_steady_now: 'steady', pl_ago2: '2 days ago', pl_yesterday: 'yesterday', pl_now: 'now',
    pl_flow_below: 'Flow below the {m} normal ({q}&nbsp;m³/s)', pl_flow_above: 'Flow above the {m} normal ({q}&nbsp;m³/s)',
    pl_flow_near: 'Flow near the {m} normal ({q}&nbsp;m³/s)', pl_vigicrues: 'Vigicrues: {level} warning', pl_vigicrues_none: 'Vigicrues: no warning',
    pl_read_at: 'read at {t}', pl_season_very_low: 'Very low for the season', pl_season_low: 'Low for the season', pl_season_normal: 'Normal for the season',
    pl_season_high: 'High for the season', pl_season_very_high: 'Very high for the season', pl_season_none: 'Groundwater level',
    pl_depth: '{d}&nbsp;m below ground', pl_level: '{l}&nbsp;m above sea level', pl_g_low: 'Very low', pl_g_normal: 'Normal', pl_g_high: 'Very high',
    pl_measured_on: 'measured on {d}', pl_share: '{p}&nbsp;% of the levels of this season since {y} were lower',
    pl_at_place: 'at the address', pl_in_commune: 'in the commune', pl_here_commune: '{a} here, {b} in the commune', pl_lv_here: '{a} at the address',
    pl_lv_very_low: 'very low', pl_lv_low: 'low', pl_lv_moderate: 'medium', pl_lv_high: 'high', pl_lv_very_high: 'very high',
    pl_zone: '{w} (zone {n})', pl_zone_1: 'very low', pl_zone_2: 'low', pl_zone_3: 'moderate', pl_zone_4: 'medium', pl_zone_5: 'strong',
    pl_class: '{w} (class {n})', pl_radon_1: 'low', pl_radon_2: 'low', pl_radon_3: 'significant',
    pl_sites: '{n} within {r}&nbsp;km, no Seveso', pl_sites_seveso: '{n} within {r}&nbsp;km, {s} Seveso', pl_report: 'The full report on Géorisques',
    rk_flood: 'Flooding', rk_groundwater_flooding: 'Groundwater flooding', rk_coastal: 'Coastal hazards', rk_earthquake: 'Earthquake', rk_ground_movement: 'Ground movement',
    rk_coastline_retreat: 'Coastline retreat', rk_clay_shrink_swell: 'Clays (shrink-swell)', rk_avalanche: 'Avalanche', rk_forest_fire: 'Forest fire',
    rk_volcano: 'Volcano', rk_cyclone: 'Cyclone', rk_radon: 'Radon', rk_industrial_sites: 'Classified installations', rk_nuclear: 'Nuclear',
    rk_hazardous_pipelines: 'Hazardous material pipelines', rk_soil_pollution: 'Soil pollution', rk_dam_failure: 'Dam failure', rk_mining: 'Mining',
    page_map: 'Map', ma_surf: 'Surf', ma_kite: 'Kite', ma_boat: 'Boat', ma_shore_fishing: 'Fishing', mp_swell: 'swell', mp_wind: 'wind',
    mp_rising: 'rising', mp_falling: 'falling', mp_stage_high: 'upper third', mp_stage_mid: 'mid-tide', mp_stage_low: 'lower third', mp_facing: 'facing {d}°',
    mp_keep: 'Keep', mp_kept: 'Kept', mp_keep_help: 'Keep this beach on the Sea page, on every screen', mp_unkeep_help: 'Remove this beach from the Sea page',
    mp_full: 'Six beaches at most: remove one to keep this one.', mp_keep_error: 'The star was not saved.', mp_open: 'Sea page', mp_close: 'Close',
    mp_no_verdict: 'not rated', mp_near: 'near {n}', mp_place_note: 'A place of the coast, without a forecast.', pl_port: 'Port', pl_slipway: 'Slipway',
    pl_anchorage: 'Anchorage', pl_dive: 'Dive site', pl_bathing: 'Bathing site', mp_loading: 'Loading the map\u2026',
    mp_no_gl: 'Map not available on this device', mp_error: 'The map did not load.',
    mp_layers: 'Layers', mp_l_towns: 'Weather in towns', mp_towns_paused: 'Paused: the public server limits the reads of the hour.',
    mp_moment: 'Time', mp_now: 'Now', mp_tomorrow: 'Tomorrow {h}', mp_town_now: 'Now · {t}', mp_today: 'Today',
    mp_kind_beach: 'Beach', mp_kind_ski: 'Ski area', mp_go_beach: 'Beach', mp_go_mountain: 'Mountain', mp_go_beach_about: 'Sea page: {n}, {km}&nbsp;km away',
    mp_beach_loading: 'Reading the sea of this beach\u2026', mp_ski_loading: 'Reading the altitudes of this ski area\u2026', mp_part_failed: 'Not read yet: trying again in a minute.',
    mp_uv_max: 'UV max {v}', mp_ski_top: 'Top', mp_ski_foot: 'Foot', mp_ski_snow: 'Snow: {top} at the top, {foot} at the foot', mp_ski_snow_one: 'Snow: {v}',
    mp_ski_no_alt: 'This ski area has no known altitude.',
    mp_dry: 'dry', mp_humidity: 'humidity {n}&nbsp;%', mp_rain_mm: 'rain {v} mm',
    mp_point: 'Point chosen', mp_saved_place: 'Kept place', mp_point_loading: 'Reading the weather of this point\u2026', mp_town_loading: 'Reading the weather of this town\u2026', mp_town_failed: 'The weather of this town could not be read.',
    mp_point_failed: 'The weather of this point could not be read.', mp_keep_place: 'Keep this place', mp_all_weather: 'All its weather',
    mp_rename: 'Rename', mp_remove: 'Remove', mp_remove_ask: 'Remove \u201C{n}\u201D from your places?', mp_cancel: 'Cancel', mp_keep_ok: 'Keep',
    mp_name_label: 'Name of the place', mp_name_placeholder: 'E.g. Country house', mp_icon: 'Icon',
    mp_name_ideas: ['Country house', 'Fishing spot', 'Chalet'],
    mp_icon_pin: 'Pin', mp_icon_home: 'House', mp_icon_fish: 'Fishing', mp_icon_mountain: 'Mountain', mp_icon_waves: 'Sea', mp_icon_star: 'Star',
    mp_places: 'Places', mp_places_hint: 'Double click or long press on the map: the weather of that point, to keep under a name.',
    mp_pick_hint: 'Double click or long press: the weather of that point', mp_home_place: 'the place of Home Assistant',
    mp_saved_full: 'At most {n} places: remove one to keep another.', mp_saved_error: 'Home Assistant did not keep this change.',
    at_menu: 'Choose the place shown', at_add: 'Add a place on the map', at_back: 'Back to {n}',
    mp_l_flow: 'Forecast wind (animated)', mp_l_wind: 'Measured wind', mp_flow_at: 'Forecast wind for {t}',
    mp_flow_at_old: 'Forecast wind for {t} (the next one not read yet)', mp_flow_strong: '{s} and more',
    mp_flow_loading: 'Loading the forecast wind\u2026', mp_flow_failed: 'The forecast wind could not be loaded.',
    mp_flow_off: 'The forecast wind is not available at the moment.', mp_wind_at: 'Wind measured at {t}',
    mp_wind_loading: 'Loading the wind\u2026', mp_wind_failed: 'The wind could not be loaded.',
    mp_wind_empty: 'No wind measure in this area.', mp_wind_from: 'Wind {s} {d}', mp_wind_calm: 'Wind {s}, no direction',
    mp_wind_gusts: 'Gusts {s}', mp_station_at: 'Station at {a} m · measured at {t}', mp_station_at_noalt: 'Station · measured at {t}',
    mp_buoy_at: 'Offshore buoy · measured at {t}', mp_station: 'Météo-France station', mp_buoy_name: '{name} buoy',
    mp_wind_note: 'Measured, not a forecast: the mean over 10 minutes; the beak shows where the wind goes.',
    mp_l_radar: 'Rain radar', mp_radar_at: 'Rain radar · {t}', mp_radar_play: 'Play', mp_radar_pause: 'Pause',
    mp_radar_slider: 'Radar image, from the oldest to the newest', mp_radar_legend: 'Rain intensity in millimetres per hour',
    mp_radar_note: 'Measured by radar, not a forecast.', mp_radar_loading: 'Loading the rain radar\u2026',
    mp_radar_failed: 'The rain radar could not be loaded.', mp_radar_off: 'The rain radar is not available at the moment.',
    mp_radar_none: 'No radar over this area: France, the Antilles, La Réunion and New Caledonia only.',
    station_n: 'Station {n}', mtn_now: 'now', mtn_from: 'from {t}', mtn_snow_down: 'Snow {w}, down to the base',
    mtn_snow_top: 'Snow {w} up high, rain at the base', mtn_rain: 'Rain {w}, up to the top', mtn_snow: 'Snow {w}', mtn_rain_only: 'Rain {w}',
    mtn_dry: 'Dry for 24&nbsp;h', mtn_fine: 'sunny {d}', iso0: 'Freezing level', iso_up: 'up to {v} {d}', iso_down: 'down to {v} {d}',
    iso_steady: 'steady for 3 days',
    iso_below_base: '0&nbsp;°C below the base', iso_above_top: '0&nbsp;°C above the top', iso_below_top: '0&nbsp;°C below the top',
    iso_above_base: '0&nbsp;°C above the base', iso_said: '{w}, from the temperatures', iso_vigie: 'Vigie\u2019s, between base and top',
    iso_note_derived: 'Dotted freezing level (\u2248 in the table): placed by Vigie between the temperatures of the base and of the top, where the model\u2019s contradicted them.',
    iso_note_marks: '{m}: what the temperatures of the base and of the top say, where the model\u2019s freezing level contradicted them.',
    iso_note_inversion: 'Colder at the base than at the top (inversion): the freezing level stays the model\u2019s.',
    fresh_snow: 'Fresh snow', snow_none: 'none in {n} days', chance_p: '{p}&nbsp;% chance',
    aval_no_bulletin: 'no bulletin', aval_not_covered: 'not covered', aval_bulletin: 'Avalanche bulletin',
    aval_above: 'above {a}', aval_below: 'below {b}', aval_between: 'from {a} to {b}', aval_all: 'at every altitude',
    aval_treeline: 'the treeline', aval_earlier: 'earlier, ', aval_later: 'later, ', aval_peak: 'bulletin maximum', aspects_all: 'every aspect',
    aspects: 'aspects {l}', aspect_names: ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'], trend: 'Trend: {t}', trend_decreasing: 'decreasing',
    trend_steady: 'steady', trend_increasing: 'increasing', next_bulletin: 'Next: {t}',
    aval_none: 'No avalanche bulletin in force for this place (off season, or the bulletin expired).',
    aval_outside: 'No avalanche bulletin relayed by Vigie covers this place.', aval_unavailable: 'The avalanche bulletin does not answer for now.',
    mtn_24h: '24&nbsp;h · top and base', mtn_top: 'top', mtn_base: 'base', snow_word: 'snow', rain_word: 'rain',
    mtn_phase_note: 'Snow or rain estimated from the temperature of the hour.', mtn_days: '{n} days · top', mtn_days_legend: 'fresh snow · high / low · wind 10&nbsp;m',
    mtn_days_legend_nosnow: 'high / low · wind 10&nbsp;m',
    snow_ground: 'Snow on the ground · base to top', snow_none_here: 'no snow', snow_measured: 'measured: {v}',
    snow_day0: 'today', snow_day1: 'yesterday',
    snow_note: 'Bars: Météo-France\u2019s model for the {m} massif, flat ground ({d}).', snow_note_any: 'Bars: Météo-France\u2019s model, flat ground ({d}).',
    snow_note_between: 'Between two 300&nbsp;m levels, the depth is interpolated.',
    snow_note_scale: 'A full bar = {s}, a dotted line per metre.',
    snow_note_station: 'In blue: depth measured {w} by the {n} station.',
    mtn_old: 'The Vigie instance does not give the weather at a chosen altitude yet: the Mountain page waits for its update.',
    mtn_no_area: 'No ski area of this name nor at this position: choose it, or type the altitude of the top, in the card\u2019s editor.',
    mtn_area_gone: 'The ski area chosen is no longer within 30&nbsp;km of this position: choose another in the card\u2019s editor.',
    mtn_heights_of: 'Altitudes of the lifts of the {n} area',
    mtn_credit_snow: 'snowpack',
    mtn_tab_domain: 'Area', mtn_tab_aval: 'Avalanche', mtn_tab_alt: 'Altitude',
    mtn_ribbon_t: '72&nbsp;h · freezing level and wind at 10&nbsp;m', mtn_ribbon_legend: 'freezing level · wind at 10&nbsp;m · gusts · precipitation',
    mtn_ribbon_k: 'Freezing level, wind 10 m above the ground and precipitation · 72 h', mtn_ribbon_iso: 'Freezing level (m)', mtn_ribbon_wind: 'Wind (10&nbsp;m), gusts (km/h) · precipitation',
    mtn_line_top: 'Top {m}', mtn_line_base: 'Base {m}', mtn_row_sky: 'Sky {a}', mtn_row_wind: 'Wind/gust', mtn_row_mm: 'Precip.',
    mtn_sum_snow: 'Snow on the ground: {p}', mtn_sum_snow_k: 'Snow on the ground',
    loading: 'Loading\u2026', not_found: 'No Vigie entry is loaded in Home Assistant.',
    weather_off: 'The option \u201CWeather of the place and dashboard card\u201D of this entry is unticked.',
    error: 'The data of Vigie do not answer for now.',
    updated: 'Updated at {t}', feels: 'feels like {t}', gusts: 'gusts', kmh: 'km/h',
    warning: '{level} warning', level_yellow: 'Yellow', level_orange: 'Orange', level_red: 'Red',
    rain_in: 'Rain in {n}&nbsp;min', rain_now: 'Raining', rain_none: 'No rain in the next hour', rain_none_half: 'No rain in the next half hour',
    until: 'until {t}', from: 'from {t}',
    no_warning: 'No warning in force', warnings_unknown: 'Warnings unknown', dry: 'dry',
    data: 'Data', relayed: 'relayed by Vigie', warning_of: '{level} {p}',
    gusts_abbr: 'gusts', updated_short: 'updated {t}', daylight: '{d} of daylight', moon_lit: 'moon {n}&nbsp;%', moon_waxing: 'waxing', moon_waning: 'waning',
    air_k: 'air', clouds_k: 'clouds', freezing_k: 'freezing level', cloud_levels: ['H', 'M', 'L'], uv_words: ['low', 'moderate', 'high', 'very high', 'extreme'],
    baro_words: ['stormy', 'rain', 'change', 'fair', 'very dry'], hum_words: ['dry', 'comfortable', 'humid', 'very humid'],
    aqi_word: ['good', 'fair', 'moderate', 'poor', 'very poor', 'extremely poor'],
    snow_in: 'Snow in {n}&nbsp;min', snow_now: 'Snowing', rain_at: 'Rain {d}at {t}', snow_at: 'Snow {d}at {t}', amount_until: '{mm} until {d}{t}', int_light: 'light', int_moderate: 'moderate', int_heavy: 'heavy',
    then: '{a}, then {b}', then_on: 'then {b}', next_rain: 'Next rain {d}around {t}', dry_until: 'Dry until {d}{t}',
    hours_by: '{h}&nbsp;h · every {n}&nbsp;h', hours_each: '{h}&nbsp;h · hour by hour', night: 'night', sun: 'sun',
    days_title: '{n} days · high and low', days_title_short: '{n} days', sun_days: 'Sunshine · hours a day', sun_h: '{n} h', sun_min: '{n} min', today_short: 'Today',
    rain_until: 'Rain until {t}', noon: 'noon', dry_word: 'Dry', lull: 'Lull', light_kind: 'Light {k}',
    in_hour: 'Within the hour · every {n}&nbsp;min', in_half_hour: 'Within the half hour · every {n}&nbsp;min', now_short: 'now', radar_piaf: 'PIAF radar',
    radar_extended: 'radar extended by Vigie',
    quarter_until: 'Until {t} · by quarter hour', in_all: '{mm} in all', gusts_unit: 'gusts km/h', peak_at: '{v} at {t}',
    h48: '{n}&nbsp;h · hour by hour', h48_legend: 'mm · chance of rain · wind', h48_legend_nop: 'mm · wind', chance: 'chance',
    h48_legend_sky: 'sky · mm · wind', sky_rows: 'high · middle · low clouds', bolts_arome: 'AROME lightning',
    storm_possible: 'Storm possible', storm_likely: 'Storm likely', storm_span: '{w} {d}from {a} to {b}', storm_until: '{w} until {d}{b}',
    storm_peak: 'Strongest about {t} · {v} {w} / 100&nbsp;km²', storm_peak_now: 'Strongest now · {v} {w} / 100&nbsp;km²', bolt_one: 'strike', bolt_many: 'strikes',
    hail: 'Hail', hail_none: 'no', hail_small_hail: 'small hail', hail_hail: 'hail',
    visibility: 'Visibility', vis_none: 'good', vis_reduced: 'reduced', vis_very_reduced: 'very reduced',
    chances: 'Chances per {h}&nbsp;h', chances_src: '{n} PE-AROME scenarios · end of the window', chances_src_plain: 'PE-AROME · end of the window',
    pe_rain: 'Rain \u2265&nbsp;1&nbsp;mm', pe_gust56: 'Gusts \u2265&nbsp;56', pe_gust93: 'Gusts \u2265&nbsp;93', pe_storm: 'Thunderstorm', pe_snow: 'Snow \u2265&nbsp;1&nbsp;mm', pe_hail: 'Hail',
    kind_rain: 'Rain', kind_drizzle: 'Drizzle', kind_freezing: 'Freezing rain', kind_snow: 'Snow', kind_wet_snow: 'Wet snow',
    kind_rain_snow: 'Rain and snow', kind_ice_pellets: 'Ice pellets', kind_snow_pellets: 'Snow pellets', kind_hail: 'Hail',
    kind_unknown: 'Precipitation',
    read_at: 'read at {t}', bulletin: 'The bulletin and advice of {issuer}', bulletin_plain: 'The official bulletin',
    floods: 'Floods', no_river: 'No river section under warning near the place.',
    no_coverage: 'No official warning source relayed by Vigie covers this place.',
    nothing: 'No warning in force or announced.', official_text: 'official text as issued',
    quakes: 'Earthquakes nearby', quake: 'Earthquake M&nbsp;{m}, {km}&nbsp;km away', quake_dir: 'Earthquake M&nbsp;{m}, {km}&nbsp;km {dir}',
    nothing_to_report: 'Nothing to report', not_relayed: 'Official warnings not relayed here',
    yesterday: 'yesterday', today_word: 'today',
    sea_rising: 'The tide is rising', sea_falling: 'The tide is falling', tide: 'Tide', coef: 'coef. {c} (estimated)',
    high_short: 'HW', low_short: 'LW', waves: 'Waves', water: 'water',
    sea_CALM: 'calm', sea_SMOOTH: 'smooth', sea_MODERATE: 'moderate', sea_ROUGH: 'rough', sea_VERY_ROUGH: 'very rough', sea_HIGH: 'high', sea_PHENOMENAL: 'phenomenal',
    spot_chosen: 'chosen spot', spot_nearest: 'nearest spot, {km}&nbsp;km away',
    act_surf: 'Surf', act_kite: 'Kite / wing', act_boat: 'Boat', act_shore_fishing: 'Shore fishing',
    verdict_good: 'Good', verdict_possible: 'Possible', verdict_poor: 'Not advised', no_verdict: 'No verdict', cannot_judge: 'Cannot be judged here',
    rules_note: 'Rules of Vigie, not for safety nor navigation',
    tide_note: 'Open-sea tide computed by Vigie, not for navigation; inside a bay the real tide can come an hour or more later.',
    milder: 'Milder than normal', cooler: 'Cooler than normal', near_normal: 'Close to normal',
    gust_near_record: 'Gusts close to the {month} record', gust_record: 'Gusts at the {month} record',
    today_vs: 'Today, compared with {month}', station_at: 'station {km}&nbsp;km away',
    gusts_kmh: 'Gusts, in km/h', measured_lbl: 'measured {v}', forecast_lbl: 'forecast {v}', record_lbl: 'record {v} ({y})',
    forecast_src: 'forecast: {src}', measured_wind: 'Measured wind', ago: '{n}&nbsp;min ago', station: 'Station {n}',
    normal_foot: 'Data: Météo-France (climate sheets, observations) · comparison computed by Vigie',
    st_yesterday: 'Yesterday', st_ago2: 'The day before yesterday', st_day_at: '{d} at {n}', st_rain: '{mm} of rain', st_dry: 'dry', st_wind: 'mean wind {v}&nbsp;km/h',
    st_normal: 'Normal for {month}: {a}° / {b}°', st_doubtful: 'Measures under verification are not shown.',
    normal_foot_since: 'Data: Météo-France (climate sheets, records since {y}, observations) · comparison computed by Vigie',
    heat_record: 'Above the {month} heat record', cold_record: 'Below the {month} cold record',
    mostly_night: 'Mostly at night: minimum {d}° {where}', mostly_day: 'Mostly by day: maximum {d}° {where}',
    above_normal: 'above normal', below_normal: 'below normal', month_span: '{month} records and normals',
    heat_record_lbl: 'heat record', cold_record_lbl: 'cold record', day_max_lbl: 'maximum of the day', day_min_lbl: 'minimum of the day',
    normal_max_lbl: 'normal maximum', normal_min_lbl: 'normal minimum', rain_day: 'Rain of the day', forecast_word: 'forecast',
    rain_month_normal: 'monthly normal {v}&nbsp;mm', record_on: 'record {v} · {d}',
    weather_title: 'Weather', home_entity: 'weather entity of the home, not Vigie',
    season: 'Seasonal', tomorrow: 'tomorrow', day_after: 'the day after',
    aval: 'Avalanches', aval_word: ['', 'low', 'moderate', 'considerable', 'high', 'very high'], aval_pill: 'Avalanches · danger {l} ({w})',
    aval_sector: 'Area: {n}', aval_until: 'Bulletin valid until {t}', aval_note: 'Danger of the mountain bulletin (BRA), not the warning',
    aval_link: 'The avalanche bulletin of {issuer}',
    problem_new_snow: 'new snow', problem_wind_slab: 'wind slab', problem_persistent_weak_layers: 'persistent weak layers',
    problem_wet_snow: 'wet snow', problem_gliding_snow: 'gliding snow', problem_cornices: 'cornices',
    problem_favourable_situation: 'favourable situation', problem_no_distinct_avalanche_problem: 'no distinct avalanche problem',
    drought: 'Drought', drought_vigilance: 'watch', drought_alerte: 'alert', drought_alerte_renforcee: 'reinforced alert', drought_crise: 'crisis',
    restrictions: 'water restrictions', restrictions_long: 'Restrictions on the use of water are in force.',
    water_AEP: 'Drinking water', water_SUP: 'Surface water', water_SOU: 'Groundwater', until_date: 'until {d}',
    drought_link: 'The restrictions on VigiEau',
    pollen: 'Pollen', pollen_pill: 'Pollen · {s}', pollen_det: 'up to {p}&nbsp;grains/m³',
    pollen_note: 'Peak of the day in grains per m³ of air, a forecast of the European CAMS model, not a count.',
    species_alder: 'alder', species_birch: 'birch', species_grass: 'grass', species_mugwort: 'mugwort', species_olive: 'olive',
    species_ragweed: 'ragweed',
    pollen_word: ['', 'very low', 'low', 'moderate', 'high', 'very high', 'extremely high'], today: 'today',
    pollen_atmo_note: 'Atmo France index for the commune ({n}), over {d} days.',
    soil: 'Soil', soil_note: 'Moisture of the soil over 10 days, compared with the years 1991-2020 (Météo-France, 8 km grid).',
    soil_class: { extremely_dry: 'Extremely dry', very_dry: 'Very dry', moderately_dry: 'Moderately dry', normal: 'Around normal',
      moderately_wet: 'Moderately wet', very_wet: 'Very wet', extremely_wet: 'Extremely wet' },
    soil_dry: 'dry', soil_normal: 'normal', soil_wet: 'wet',
    soil_back_dry: 'A soil this dry comes back {p} at this time of year.', soil_back_wet: 'A soil this wet comes back {p} at this time of year.',
    soil_period: ['less than one year in 25', 'one year in 10 to 25', 'one year in 5 to 10'],
    sarg: 'Sargassum', sarg_word: ['', 'very low', 'low', 'medium', 'high', 'very high'], sarg_pill: 'Sargassum · H2S {w}',
    sarg_line: 'Gases of the stranded seaweed, mean of the 24 hours published {d} at noon.', sarg_sensor: '{h} sensor of {n} · {w}',
    sarg_sensors: '{h} sensors of {n} · {w}', sarg_note: 'Measured by Madininair near the shore: a measure, not a forecast of strandings.',
    sarg_title: 'Gases of the stranded sargassum', sarg_when: '{d}, noon', sarg_sub: 'H2S, mean of the 24 hours, a dot per Madininair sensor.',
    sarg_view_note: 'A measure of the air near the shore, not a forecast of strandings.',
    ecl: 'Eclipse', ecl_kind: { total: 'total', annular: 'annular', partial: 'partial' }, ecl_today: 'today', ecl_tomorrow: 'tomorrow',
    ecl_pill: 'Eclipse {d} · {p}', ecl_pill_central: '{K} eclipse {d}', ecl_hidden: '{p} of the Sun hidden at {t}', ecl_span: 'from {a} to {b}',
    ecl_sun_at: 'Sun at {a}°', ecl_sun_down: 'Sun set', ecl_here: '{K} eclipse here', ecl_here_hidden: '{p} of the Sun hidden',
    ecl_total_for: '{d} of totality', ecl_annular_for: '{d} of ring', ecl_begin: 'Begins', ecl_max: 'Peak', ecl_end: 'Ends',
    ecl_rise: 'The Sun rises eclipsed at {t}', ecl_set: 'The Sun sets eclipsed at {t}', ecl_rise_short: 'sunrise', ecl_set_short: 'sunset',
    ecl_clouds: 'The clouds at the hour of the peak', ecl_hourly: 'Hourly forecast', ecl_cover: '{p} cloud cover',
    ecl_ens: 'Forecast · {n} ECMWF scenarios', ecl_ens_later: 'Forecast · ECMWF scenarios', ecl_ens_clear: '{k}/{n} clear', ecl_from: 'from {d}',
    ecl_past: 'Past years · {y}', ecl_past_clear: '{p} clear', ecl_clear: 'clear (\u2264 25 %)', ecl_between: 'in between', ecl_cloudy: 'cloudy (\u2265 75 %)',
    ecl_later: 'The ensemble forecast will be added 14 days before the eclipse.',
    ecl_uncertain: 'Several days ahead, the cloud forecast stays uncertain: the scenarios often disagree.',
    ecl_safety: 'Never look at the Sun without eclipse glasses.', ecl_elsewhere: '{k} elsewhere along its path',
    fire: 'Forest fires', fire_word: ['', 'low', 'moderate', 'high', 'very high'], fire_pill: 'Forest fires · {w} danger',
    fire_note: 'Météo des forêts: a danger for the whole department, published from June to September.', dept: 'Department: {n}',
    dir_from: ['from the north', 'from the north-east', 'from the east', 'from the south-east', 'from the south', 'from the south-west', 'from the west', 'from the north-west'],
    dir_to: ['to the north', 'to the north-east', 'to the east', 'to the south-east', 'to the south', 'to the south-west', 'to the west', 'to the north-west'],
    beach_n: 'Beach {n}', high_at: 'high water {t}', low_at: 'low water {t}', swell_k: 'Swell', wind_k: 'Wind', wind_onshore: 'onshore',
    wind_offshore: 'offshore', wind_cross_shore: 'cross-shore', baines: 'Rip currents', baines_now: 'Now', baines_until: 'until {t}',
    baines_tip: 'Strongest rip current from {a} to {b} (low water at {low})', water_quality: 'Water quality', water_quality_short: 'Quality',
    quality_excellent: 'Excellent', quality_good: 'Good', quality_sufficient: 'Sufficient', quality_poor: 'Poor', quality_unclassified: 'Unclassified',
    quality_d: 'class over 4 years', quality_d_short: 'over 4 years', guard_k: 'Lifeguarded beach', guard_k_short: 'Lifeguards', guard_v: 'In season', guard_d: 'not every day', guard_d_short: 'some days', sunset_k: 'Sunset',
    sunrise_k: 'Sunrise', sunrise_d: 'sunrise {t}', sunset_d: 'sunset {t}', activities: 'Activities', next_24h: 'next 24&nbsp;h',
    best_from: 'best {a}\u2013{b}', best_until: 'best until {b}', tide_24: 'Tide · 24&nbsp;h', tide_nav: 'not for navigation',
    next_hours: 'The next hours', every_3h: 'every 3&nbsp;h', row_waves: 'Waves <small>m</small>', row_period: 'Period <small>s</small>',
    row_wind: 'Wind <small>km/h</small>', sea_at: 'The sea at {t}', part_swell1: 'Primary swell', part_swell2: 'Secondary swell',
    part_wind: 'Wind sea', part_long: 'long, from offshore', part_medium: 'medium period', part_short: 'short period', part_chop: 'local chop', part_from: 'from {d}', part_dirs: ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'],
    part_none: 'next to nothing', wind_from: 'wind {d}', parts_note: 'Length of the lines = height; the wind sea follows the wind.',
    hmax_note: 'Likely highest wave: {m} (about one wave in a thousand).', parts_note_short: 'Wind sea: along the wind · likely highest wave {m}',
    parts_note_short_nomax: 'Wind sea: along the wind', bathing_source: 'French Ministry of Health (data.gouv.fr)',
  },
};
const PHENOMENON = {
  fr: { wind: 'Vent', rain: 'Pluie', thunderstorm: 'Orages', 'snow-ice': 'Neige-verglas', heat: 'Canicule', cold: 'Grand froid', flood: 'Crues',
    avalanche: 'Avalanches', coastal: 'Vagues-submersion', fire: 'Feux de forêt', fog: 'Brouillard', other: 'Autre phénomène' },
  en: { wind: 'Wind', rain: 'Rain', thunderstorm: 'Thunderstorms', 'snow-ice': 'Snow and ice', heat: 'Heat', cold: 'Cold', flood: 'Floods',
    avalanche: 'Avalanches', coastal: 'Waves and flooding', fire: 'Forest fires', fog: 'Fog', other: 'Other phenomenon' },
};
const PHENOMENON_GLYPH = { wind: 'vent', rain: 'parapluie', thunderstorm: 'eclair', 'snow-ice': 'flocon', heat: 'thermo', cold: 'thermo', flood: 'goutte',
  avalanche: 'montagne', coastal: 'vagues', fire: 'flamme', fog: 'brume', other: 'danger' };
// WMO weather codes (the API's) and Home Assistant's conditions (an entity of the home), in words.
const WMO = {
  fr: { 0: 'Ciel clair', 1: 'Peu nuageux', 2: 'Éclaircies', 3: 'Couvert', 45: 'Brouillard', 48: 'Brouillard givrant', 51: 'Bruine faible', 53: 'Bruine',
    55: 'Bruine forte', 56: 'Bruine verglaçante', 57: 'Bruine verglaçante', 61: 'Pluie faible', 63: 'Pluie', 65: 'Forte pluie', 66: 'Pluie verglaçante',
    67: 'Pluie verglaçante', 71: 'Neige faible', 73: 'Neige', 75: 'Forte neige', 77: 'Grains de neige', 80: 'Averses faibles', 81: 'Averses',
    82: 'Fortes averses', 85: 'Averses de neige', 86: 'Fortes averses de neige', 95: 'Orage', 96: 'Orage avec grêle', 99: 'Orage avec grêle' },
  en: { 0: 'Clear sky', 1: 'Mainly clear', 2: 'Partly cloudy', 3: 'Overcast', 45: 'Fog', 48: 'Freezing fog', 51: 'Light drizzle', 53: 'Drizzle',
    55: 'Dense drizzle', 56: 'Freezing drizzle', 57: 'Freezing drizzle', 61: 'Light rain', 63: 'Rain', 65: 'Heavy rain', 66: 'Freezing rain',
    67: 'Freezing rain', 71: 'Light snow', 73: 'Snow', 75: 'Heavy snow', 77: 'Snow grains', 80: 'Light showers', 81: 'Showers',
    82: 'Heavy showers', 85: 'Snow showers', 86: 'Heavy snow showers', 95: 'Thunderstorm', 96: 'Thunderstorm with hail', 99: 'Thunderstorm with hail' },
};
const CONDITION = {
  fr: { 'clear-night': 'Nuit claire', cloudy: 'Couvert', exceptional: 'Exceptionnel', fog: 'Brouillard', hail: 'Grêle', lightning: 'Orage',
    'lightning-rainy': 'Orage et pluie', partlycloudy: 'Éclaircies', pouring: 'Forte pluie', rainy: 'Pluie', snowy: 'Neige', 'snowy-rainy': 'Pluie et neige',
    sunny: 'Ensoleillé', windy: 'Venteux', 'windy-variant': 'Venteux' },
  en: { 'clear-night': 'Clear night', cloudy: 'Cloudy', exceptional: 'Exceptional', fog: 'Fog', hail: 'Hail', lightning: 'Lightning',
    'lightning-rainy': 'Lightning and rain', partlycloudy: 'Partly cloudy', pouring: 'Pouring', rainy: 'Rainy', snowy: 'Snowy', 'snowy-rainy': 'Snow and rain',
    sunny: 'Sunny', windy: 'Windy', 'windy-variant': 'Windy' },
};
// The icon of a condition of a Home Assistant weather entity. Hail without thunder: the pellets of the snow grains (the set has no
// other hail); rain and snow: the rain with ice of the freezing rain.
const CONDITION_ICON = { 'clear-night': 'lune', cloudy: 'couvert', exceptional: 'couvert', fog: 'brouillard', hail: 'grains_de_neige', lightning: 'orage',
  'lightning-rainy': 'orage', partlycloudy: 'eclaircies', pouring: 'pluie_forte', rainy: 'pluie', snowy: 'neige', 'snowy-rainy': 'pluie_verglacante',
  sunny: 'soleil', windy: 'couvert', 'windy-variant': 'couvert' };
// Why a verdict is not "good", `<criterion>.<state>` of the API: the words of the Vigie site.
const REASON = {
  fr: { criterion: { wind: 'Vent', gust_gap: 'Rafales', wind_direction: 'Vent', wind_force: 'Vent', gust_force: 'Rafales', sea_height: 'Vagues',
    low_water: 'Basse mer', coefficient: 'Coefficient', swell_height: 'Houle', swell_period: 'Période', swell_direction: 'Houle', tide: 'Marée', vigilance: 'Vigilance' },
    state: { 'swell_height.too_small': 'trop petite', 'swell_height.small': 'petite', 'swell_height.right': 'bonne', 'swell_height.big': 'forte',
      'swell_height.too_big': 'trop forte', 'swell_period.short': 'courte', 'swell_period.medium': 'moyenne', 'swell_period.long': 'longue',
      'swell_direction.facing': 'de face', 'swell_direction.oblique': 'de biais', 'swell_direction.off_axis': 'hors de l\u2019axe', 'wind.light': 'léger',
      'wind.offshore': 'de terre', 'wind.cross_shore': 'parallèle à la côte', 'wind.onshore': 'de mer', 'wind.strong': 'trop fort', 'wind.in_range': 'dans la plage voulue',
      'wind.a_bit_light': 'un peu faible', 'wind.a_bit_strong': 'un peu fort', 'wind.too_light': 'trop faible', 'wind.too_strong': 'trop fort',
      'tide.right_stage': 'bon moment', 'tide.wrong_stage': 'mauvais moment', 'gust_gap.steady': 'régulières', 'gust_gap.gusty': 'marquées',
      'gust_gap.very_gusty': 'très marquées', 'wind_direction.offshore': 'de terre', 'wind_direction.cross_shore': 'parallèle à la côte',
      'wind_direction.onshore': 'de mer', 'wind_force.up_to_moderate': 'modéré ou moins', 'wind_force.up_to_fresh': 'frais ou moins', 'wind_force.fresh': 'frais',
      'wind_force.strong': 'fort', 'wind_force.strong_or_more': 'fort ou plus', 'wind_force.near_gale_or_more': 'coup de vent ou plus',
      'gust_force.up_to_fresh': 'modérées', 'gust_force.strong': 'fortes', 'gust_force.gale_or_more': 'coup de vent ou plus', 'sea_height.low': 'faibles',
      'sea_height.moderate': 'modérées', 'sea_height.high': 'fortes', 'low_water.in_window': 'dans les 2 h avant', 'low_water.outside_window': 'loin de la basse mer',
      'coefficient.small': 'petit', 'coefficient.moderate': 'moyen', 'coefficient.large': 'grand', 'coefficient.very_large': 'très fort',
      'vigilance.red': 'rouge', 'vigilance.orange': 'orange' } },
  en: { criterion: { wind: 'Wind', gust_gap: 'Gusts', wind_direction: 'Wind', wind_force: 'Wind', gust_force: 'Gusts', sea_height: 'Waves',
    low_water: 'Low water', coefficient: 'Coefficient', swell_height: 'Swell', swell_period: 'Period', swell_direction: 'Swell', tide: 'Tide', vigilance: 'Warning' },
    state: { 'swell_height.too_small': 'too small', 'swell_height.small': 'small', 'swell_height.right': 'right', 'swell_height.big': 'big',
      'swell_height.too_big': 'too big', 'swell_period.short': 'short', 'swell_period.medium': 'medium', 'swell_period.long': 'long',
      'swell_direction.facing': 'facing', 'swell_direction.oblique': 'oblique', 'swell_direction.off_axis': 'off axis', 'wind.light': 'light',
      'wind.offshore': 'offshore', 'wind.cross_shore': 'cross-shore', 'wind.onshore': 'onshore', 'wind.strong': 'too strong', 'wind.in_range': 'in range',
      'wind.a_bit_light': 'a bit light', 'wind.a_bit_strong': 'a bit strong', 'wind.too_light': 'too light', 'wind.too_strong': 'too strong',
      'tide.right_stage': 'right stage', 'tide.wrong_stage': 'wrong stage', 'gust_gap.steady': 'steady', 'gust_gap.gusty': 'gusty',
      'gust_gap.very_gusty': 'very gusty', 'wind_direction.offshore': 'offshore', 'wind_direction.cross_shore': 'cross-shore', 'wind_direction.onshore': 'onshore',
      'wind_force.up_to_moderate': 'moderate or less', 'wind_force.up_to_fresh': 'fresh or less', 'wind_force.fresh': 'fresh', 'wind_force.strong': 'strong',
      'wind_force.strong_or_more': 'strong or more', 'wind_force.near_gale_or_more': 'near gale or more', 'gust_force.up_to_fresh': 'moderate',
      'gust_force.strong': 'strong', 'gust_force.gale_or_more': 'gale or more', 'sea_height.low': 'low', 'sea_height.moderate': 'moderate', 'sea_height.high': 'high',
      'low_water.in_window': 'within 2 h before', 'low_water.outside_window': 'far from low water', 'coefficient.small': 'small', 'coefficient.moderate': 'moderate',
      'coefficient.large': 'large', 'coefficient.very_large': 'very large', 'vigilance.red': 'red', 'vigilance.orange': 'orange' } },
};
const EDITOR_TEXT = {
  fr: { entry_id: 'Lieu (entrée Vigie)', name: 'Nom affiché', pages: 'Pages affichées et leur ordre', pages_help: 'Glisser une ligne ou utiliser les flèches pour changer l\u2019ordre. Une page sans donnée pour le lieu ne s\u2019affiche pas, même cochée.',
    start_page: 'Page d\u2019ouverture', idle: 'Écran qu\u2019on ne touche pas', idle_return: 'Retour à la page d\u2019ouverture après une minute', idle_cycle: 'Faire défiler les pages toutes les 20 secondes',
    idle_none: 'Rester sur la page choisie', beaches: 'Plages de la page Mer',
    beaches_help: 'Jusqu\u2019à 6 spots à moins de 60 km, chacun dans un onglet de la page Mer ; sans plage cochée, la page Mer montre le spot ci-dessous.',
    beaches_kept_help: 'Jusqu\u2019à 6 plages, chacune dans un onglet de la page Mer : les spots à moins de 60 km, et ceux gardés d\u2019une étoile sur la page Carte. La liste vaut pour tous les écrans de ce lieu et s\u2019enregistre tout de suite ; sans plage, la page Mer montre le spot ci-dessous.',
    spot: 'Sans plage cochée : spot de la page Mer', spot_auto: 'Le plus proche (moins de 20 km)', spot_none: 'Aucun',
    weather_entity: 'Hors de France : entité météo de la maison', weather_entity_help: 'Pour l\u2019accueil d\u2019un lieu hors de France ; sans elle, l\u2019accueil montre les alertes, les séismes et la marée.',
    icon_style: 'Style des icônes météo', icon_style_help: 'Les icônes de l\u2019écran Meridien, en quatre styles ; leurs couleurs suivent le thème clair ou sombre.',
    icons_meridien: 'Meridien (celles de l\u2019écran)', icons_line: 'Trait', icons_duo: 'Duo', icons_badge: 'Pastille',
    hours_style: 'Style des heures de l\u2019accueil', days_style: 'Style des jours de l\u2019accueil',
    home_blocks: 'Blocs de l\u2019accueil', home_blocks_help: 'Ce que l\u2019accueil montre, en France ; décocher un bloc le retire, les autres prennent sa place. Tout décocher revient à tout montrer.',
    block_now: 'Maintenant et ses jauges', block_sky_band: 'Course du soleil et lune', block_rain_hour: 'Pluie de l\u2019heure (ou orage)', block_season: 'Ligne de la saison', block_hours: 'Heures', block_days: 'Jours',
    rain_style: 'Pluie', rain_auto: 'Automatique (le dessin du style)', rain_veil: 'Voile bleu', rain_ribbon: 'Ruban', rain_columns: 'Colonnes bleues', rain_figures: 'Chiffres seuls',
    rain_style_help: 'Pour les trois styles. Automatique : un voile pour le ciel dessiné et les nuages, les chiffres seuls pour le classique.',
    wind_style: 'Vent', wind_auto: 'Automatique (le dessin du style)', wind_band: 'Bande teintée par sa force', wind_pills: 'Pastilles', wind_line: 'Courbe et rafales', wind_figures: 'Chiffres seuls',
    wind_style_help: 'Pour les trois styles. Automatique : une bande pour le ciel dessiné, les chiffres seuls pour les nuages et le classique.',
    sky_animation: 'Pluie et éclair animés', sky_animation_help: 'Dans les trois styles : les gouttes tombent (jusqu\u2019au sol dans le ciel dessiné, dans les icônes ailleurs), l\u2019éclair s\u2019allume de temps en temps ; rien ne bouge si le système demande moins d\u2019animations.',
    forecast_clouds: 'Nuages (comme l\u2019écran Meridien)', forecast_classic: 'Classique (icônes et chiffres)', forecast_sky: 'Ciel dessiné (comme l\u2019écran Meridien)',
    forecast_style_help: 'Les heures et les jours de l\u2019accueil. Nuages : le ciel par étage, la lumière et une courbe des températures, comme l\u2019écran Meridien. Classique : une tuile par heure et par jour, avec son icône, ses températures, sa pluie, son soleil et son vent. Ciel dessiné : le ciel de l\u2019écran Meridien dans une case par heure et par jour (à partir de demain), sous un en-tête doré selon l\u2019ensoleillement, les nuages en haut, les températures dessus, l\u2019arc du soleil rempli de sa lumière, la pluie en voile bleu à son pied et le vent dans une bande teintée par sa force.',
    stations: 'Stations de la page Montagne', stations_help: 'Le nom et la position (sur la carte) suffisent : les altitudes du bas et du haut sont celles des remontées de son domaine skiable, celui du même nom ou celui où est la position, ou celui choisi dans la liste. Une altitude saisie remplace celle du domaine ; sans domaine, le bas est l\u2019altitude de la maille du modèle et le haut est à saisir.',
    ski_area: 'Domaine skiable', ski_area_help: 'Les domaines à moins de 30 km de la position, le plus proche en premier.',
    area_auto: 'Automatique : {n}', area_auto_none: 'Automatique : aucun domaine du même nom ni à cette position', area_reading: 'Automatique (lecture des domaines proches\u2026)',
    area_unread: 'Automatique (la liste des domaines n\u2019a pas pu être lue)', area_gone: '{n} (plus dans les 30 km)',
    base_from: 'Vide : {a}, le pied du domaine {n}.', base_cell: 'Vide : l\u2019altitude de la maille du modèle.',
    top_from: 'Vide : {a}, le sommet du domaine {n}.', top_needed: 'À saisir : aucun domaine skiable trouvé pour cette station.',
    station_name: 'Nom de la station', location: 'Position', base_m: 'Altitude du bas (m)', top_m: 'Altitude du haut (m)', add_station: 'Ajouter une station', remove: 'Retirer',
    up: 'Monter', down: 'Descendre', no_form: 'L\u2019éditeur visuel ne s\u2019est pas chargé : la carte se règle aussi en YAML (voir la documentation).' },
  en: { entry_id: 'Place (Vigie entry)', name: 'Name shown', pages: 'Pages shown and their order', pages_help: 'Drag a row or use the arrows to change the order. A page with no data for the place is not shown, even ticked.',
    start_page: 'Opening page', idle: 'Screen nobody touches', idle_return: 'Back to the opening page after a minute', idle_cycle: 'Go through the pages every 20 seconds',
    idle_none: 'Stay on the page chosen', beaches: 'Beaches of the Sea page',
    beaches_help: 'Up to 6 spots within 60 km, each in a tab of the Sea page; with no beach ticked, the Sea page shows the spot below.',
    beaches_kept_help: 'Up to 6 beaches, each in a tab of the Sea page: the spots within 60 km, and those kept with a star on the Map page. The list is the same on every screen of this place and is saved at once; with no beach, the Sea page shows the spot below.',
    spot: 'With no beach ticked: spot of the Sea page', spot_auto: 'The nearest (within 20 km)', spot_none: 'None',
    weather_entity: 'Outside France: weather entity of the home', weather_entity_help: 'For the home page of a place outside France; without it the home page shows the warnings, the earthquakes and the tide.',
    icon_style: 'Style of the weather icons', icon_style_help: 'The icons of the Meridien screen, in four styles; their colours follow the light or dark theme.',
    icons_meridien: 'Meridien (the screen\u2019s)', icons_line: 'Line', icons_duo: 'Duo', icons_badge: 'Badge',
    hours_style: 'Style of the hours of the home page', days_style: 'Style of the days of the home page',
    home_blocks: 'Blocks of the home page', home_blocks_help: 'What the home page shows, in France; a block unticked goes, the others take its room. Nothing ticked shows them all.',
    block_now: 'Now and its gauges', block_sky_band: 'Course of the sun and moon', block_rain_hour: 'Rain of the hour (or storm)', block_season: 'Line of the season', block_hours: 'Hours', block_days: 'Days',
    rain_style: 'Rain', rain_auto: 'Automatic (the style\u2019s drawing)', rain_veil: 'Blue veil', rain_ribbon: 'Ribbon', rain_columns: 'Blue columns', rain_figures: 'Figures only',
    rain_style_help: 'For the three styles. Automatic: a veil for the drawn sky and the clouds, the figures only for the classic.',
    wind_style: 'Wind', wind_auto: 'Automatic (the style\u2019s drawing)', wind_band: 'Band tinted by its force', wind_pills: 'Pills', wind_line: 'Curve and gusts', wind_figures: 'Figures only',
    wind_style_help: 'For the three styles. Automatic: a band for the drawn sky, the figures only for the clouds and the classic.',
    sky_animation: 'Animated rain and lightning', sky_animation_help: 'In the three styles: the drops fall (to the ground in the drawn sky, in the icons elsewhere), the lightning flashes now and then; nothing moves when the system asks for less motion.',
    forecast_clouds: 'Clouds (like the Meridien screen)', forecast_classic: 'Classic (icons and figures)', forecast_sky: 'Drawn sky (like the Meridien screen)',
    forecast_style_help: 'The hours and the days of the home page. Clouds: the sky by level, the light and a temperature curve, as on the Meridien screen. Classic: a tile for each hour and each day, with its icon, its temperatures, its rain, its sunshine and its wind. Drawn sky: the sky of the Meridien screen in a case for each hour and each day (from tomorrow), under a header gilded by the sunshine, the clouds at the top, the temperatures on it, the arc of the sun filled with its light, the rain in a blue veil at its foot and the wind in a band tinted by its force.',
    stations: 'Stations of the Mountain page', stations_help: 'The name and the position (on the map) are enough: the altitudes of the base and of the top are those of the lifts of its ski area, the one of the same name or the one the position stands in, or the one chosen in the list. An altitude typed replaces the area\u2019s; without an area, the base is the altitude of the model\u2019s cell and the top is to be typed.',
    ski_area: 'Ski area', ski_area_help: 'The areas within 30 km of the position, the nearest first.',
    area_auto: 'Automatic: {n}', area_auto_none: 'Automatic: no area of the same name nor at this position', area_reading: 'Automatic (reading the areas nearby\u2026)',
    area_unread: 'Automatic (the list of the areas could not be read)', area_gone: '{n} (no longer within 30 km)',
    base_from: 'Empty: {a}, the foot of the {n} area.', base_cell: 'Empty: the altitude of the model\u2019s cell.',
    top_from: 'Empty: {a}, the top of the {n} area.', top_needed: 'To type: no ski area found for this station.',
    station_name: 'Station name', location: 'Position', base_m: 'Base altitude (m)', top_m: 'Top altitude (m)', add_station: 'Add a station', remove: 'Remove',
    up: 'Up', down: 'Down', no_form: 'The visual editor did not load: the card can also be set in YAML (see the documentation).' },
};

// ------------------------------------------------------------------------------------------------------------------ helpers
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const num = (v) => typeof v === 'number' && Number.isFinite(v);
const r1 = (v) => Math.round(v * 10) / 10;
const rad = (d) => (d * Math.PI) / 180;
const pad2 = (n) => String(n).padStart(2, '0');
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const hexRgb = (h) => [1, 3, 5].map((i) => parseInt(h.substr(i, 2), 16));
const mix = (a, b, t) => { const x = hexRgb(a), y = hexRgb(b); return '#' + x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, '0')).join(''); };
const alpha = (hex, a) => hex + Math.round(a * 255).toString(16).padStart(2, '0');
// The bounds of the steps of `SCALES.temp` (#393: its legend and tests_ha/test_card_table_colours.py); the colour of each degree
// is `TEMP_SCALE`'s (`tempColour`).
const REP = [-10, 0, 12, 24, 36];
// The colours of the temperature: ONE table for the whole card. Every figure, curve, gauge, pin and pill of every page takes the
// colour of its degree from it (`tempColour`), mixed between the two marks around it; change a colour here and every page follows,
// in both themes. The frost has its own colours, from 0 °C down, deeper as it gets colder, and a break at the freezing point: a
// value written "0°" or below is frost, one written "1°" is not (the owner, 2026-12-20: "a very distinct colour code below 0, the
// freezing point well marked, a gradient to show how cold"). `frost` and `above` are [°C, colour] marks, from the coldest.
const TEMP_SCALE = {
  dark: { frost: [[-30, '#FF6FB8'], [-20, '#D86BF2'], [-10, '#A57CFF'], [-5, '#B39BFF'], [0, '#D4C6FF']],
    above: [[0, '#5CD6FF'], [12, '#7BE495'], [24, '#FFC94A'], [36, '#FF6B4A']] },
  light: { frost: [[-30, '#B5176F'], [-20, '#9D1AA6'], [-10, '#7024B8'], [-5, '#6232C8'], [0, '#6D4FD1']],
    above: [[0, '#0A88B8'], [12, '#2E9E55'], [24, '#C77A00'], [36, '#D0391E']] },
};
// The grounds the colours are read on: the card (its own, Home Assistant's default, black) and, on each, a day's tile and a
// night's. Each degree is made to read at 4.5:1 or more on all of them (`readableOn`), once per theme. Not the columns of the
// clouds style, gold at the top of a sunny one up to 62 %: asking it of the table would wash every colour to a pastel; a figure
// written on a column is made to read where it is, on its own (`tempOnGlow`).
const TEMP_GROUNDS = { dark: ['#19232E', '#1c1c1c', '#000000'], light: ['#ffffff', '#fafafa'] };
const TEMP_FROM = -60, TEMP_TO = 60;
const tempDegrees = {};
// The colour of each whole degree from TEMP_FROM to TEMP_TO in a theme, worked out the first time it is asked for.
function tempTable(theme) {
  const P = PALETTES[theme], { frost, above } = TEMP_SCALE[theme];
  // The tiles as they are drawn (`tileBg`): `alpha` writes 0.06 and 0.14 as 15/255 and 36/255.
  const drawn = (a) => Math.round(a * 255) / 255;
  const grounds = TEMP_GROUNDS[theme].flatMap((g) => [g, mix(g, P.texte, drawn(0.06)), mix(g, P.lueurNuit, drawn(0.14))]);
  const at = (marks, d) => {
    if (d <= marks[0][0]) return marks[0][1];
    for (let i = 1; i < marks.length; i++) if (d <= marks[i][0]) return mix(marks[i - 1][1], marks[i][1], (d - marks[i - 1][0]) / (marks[i][0] - marks[i - 1][0]));
    return marks[marks.length - 1][1];
  };
  const out = [];
  for (let d = TEMP_FROM; d <= TEMP_TO; d++) out.push(readableOn(at(d <= 0 ? frost : above, d), grounds));
  return out;
}
// The colour of a temperature, as written with `digits` decimals: a look in the table of its theme, at its degree. Frost is what
// is written 0 or below: "0.4°" is not frost, it takes the colour of 1 °C; "-0.4°" and "0°" are.
function tempColour(P, t, digits = 0) {
  if (!num(t)) return P.t2;
  const theme = P.texte === PALETTES.light.texte ? 'light' : 'dark', v = digits ? Number(t.toFixed(digits)) : Math.round(t);
  return (tempDegrees[theme] ||= tempTable(theme))[clamp(v > 0 ? Math.max(1, Math.round(v)) : Math.round(v), TEMP_FROM, TEMP_TO) - TEMP_FROM];
}
// A temperature as written, with its degree sign, in its colour.
const tempSpan = (c, t, digits = 0) => `<span style="color:${tempColour(c.P, t, digits)}">${c.fmt(t, digits)}°</span>`;
// The freezing point on the curves of temperatures of a strip: a dashed line at 0 °C across it, in the colour of 0 °C, "0°" at its
// left end, where the curves go through 0 °C (`vals`, their temperatures: one below 0 and one above), not only their scale. It
// gives way, 2 px each side, to the figures written across it (`holes`, their boxes `figureBox`): in the colour of 0 °C, its dashes
// went through "-4\u00b0" at 1.6:1 (2026-12-20). Its "0\u00b0" in `label` where the strip makes its figures read on what is under
// them (the days of the clouds style: on the night of the light theme, its violet read at 3.7:1, 2026-12-20).
const crosses0 = (vals) => { const v = vals.filter(num); return v.some((x) => x < 0) && v.some((x) => x > 0); };
const freezeLine = (P, vals, y, x1, holes = [], label = null) => {
  if (!crosses0(vals)) return '';
  const col = tempColour(P, 0), gaps = holes.filter((b) => b.y <= y + 1 && y - 1 <= b.y + b.h).map((b) => [b.x - 2, b.x + b.w + 2]).sort((a, b) => a[0] - b[0]);
  let x = 0, d = '';
  for (const [a, b] of gaps) { if (a > x) d += `M${r1(x)} ${r1(y)}H${r1(a)}`; x = Math.max(x, b); }
  if (x < x1) d += `M${r1(x)} ${r1(y)}H${r1(x1)}`;
  return (gaps.length ? `<path d="${d}" fill="none"` : `<line x1="0" y1="${r1(y)}" x2="${r1(x1)}" y2="${r1(y)}"`) + ` stroke="${col}" stroke-width="1.3" stroke-dasharray="5 4"/>` +
    `<text x="3" y="${r1(y - 3)}" font-size="10" font-weight="700" fill="${label || col}">0\u00b0</text>`;
};
// The box of a temperature `txt` written `fs` px tall, its middle at `x`, the top of its label at `top` (Roboto: a digit 0.56 of the
// size, the minus 0.55, the degree 0.38, and 2 px; the line 1.2 of the size).
const figureBox = (txt, fs, x, top) => {
  const w = fs * (0.56 * txt.replace(/[^0-9]/g, '').length + (txt.startsWith('-') ? 0.55 : 0) + 0.38) + 2;
  return { x: x - w / 2, y: top, w, h: fs * 1.2 };
};
// The stops of a gradient through the temperatures from `lo` to `hi` (a gauge, a thermometer): one a degree, 48 at most, so the
// break at 0 °C shows.
const tempRamp = (P, lo, hi) => {
  const n = Math.min(48, Math.max(2, Math.ceil(hi - lo)));
  let s = '';
  for (let i = 0; i <= n; i++) s += `<stop offset="${r1((i / n) * 100)}%" stop-color="${tempColour(P, lo + ((hi - lo) * i) / n)}"/>`;
  return s;
};
// The bounds of the words of a rain rate in mm/h, as the API words the rain of now (ADR 0101 of the API; the owner's choice of
// 2026-12-20, "C : 2 et 8 mm/h"): light under 2, moderate under 8, heavy from 8. The words, colours and levels of the card follow.
const RAIN_MODERATE = 2, RAIN_HEAVY = 8;
const rainColour = (P, mmh) => (mmh >= RAIN_HEAVY ? P.pluieForte : mmh >= RAIN_MODERATE ? P.pluie : P.pluieFaible);
// The rain of the columns of the home page (sketch C of 2026-12-01), in the colours of the radar of the Vigie website: its classes
// in mm/h, each from its lower bound (`RAIN_LEGEND` of app/collectors/meteofrance_rain_field.py; its last one, 64 mm/h, is in
// "32+" here), the same in both themes.
const RAIN_SCALE = [[0.1, '#a6cee3'], [0.5, '#60a5fa'], [1, '#2563eb'], [2, '#22c55e'], [4, '#facc15'], [8, '#f97316'], [16, '#dc2626'], [32, '#a21caf']];
const radarColour = (r) => RAIN_SCALE.reduce((col, [m, k]) => (r >= m ? k : col), null);
// The colour of a value by its step, one table for the whole card: the tables of the Sea and Mountain pages, the hours and the days
// of the home page next. The owner's choice of 2026-12-20, "A, the digit coloured": only the digit takes the colour of its step,
// it is still written, and the first step keeps the colour of the text. From the Vigie website: the wind in its 5 steps
// (`WIND_STEPS` of src/lib/wind.ts and `--wind-1` to `--wind-5` of src/app.css; under 20 km/h, the first, no colour here), the
// gusts on the same steps, the rain of an hour in the classes of the radar (`RAIN_SCALE`), the temperature on its ramp (`tempColour`,
// the website's too). The waves in the classes of Douglas the API names (`seaState`: under 0.5 m, calm or slight, no colour) in the
// wind's colours, and the freezing level against the foot and the top of the station (under the foot, between them, above the top).
// Each colour is made readable where it is written, 4.5:1 at least (`toned`).
const WIND_TONES = { dark: ['#3a9bb5', '#4f7fd0', '#8d5fcf', '#d04a8c'], light: ['#3f9fb8', '#2f5fa8', '#6b3fa0', '#b0287a'] };
// The tones of the steps the strips of the home page add: three golds for the sunshine, three lavenders for the fresh snow (apart
// from the blues of the rain).
const SUN_TONES = ['#E8C873', '#F2C14E', '#FFB020'], SNOW_TONES = ['#c4b5fd', '#a78bfa', '#8b5cf6'];
// The classes of the radar as figures are coloured in the light theme: the first one from the owner's blue (2026-12-21, "A #356d8b":
// #a6cee3 made readable there was #536772, too pale), the others as on the radar. The chance of 30 % takes it too, the same class.
const RAIN_LIGHT = ['#356d8b', ...RAIN_SCALE.slice(1).map(([, k]) => k)];
const SCALES = {
  wind: { unit: 'km/h', from: [20, 30, 40, 60], ...WIND_TONES },
  gust: { unit: 'km/h', from: [20, 30, 40, 60], ...WIND_TONES },
  waves: { unit: 'm', from: [0.5, 1.25, 2.5, 4], ...WIND_TONES },
  rain: { unit: 'mm', from: RAIN_SCALE.map(([m]) => m), dark: RAIN_SCALE.map(([, k]) => k), light: RAIN_LIGHT },
  temp: { unit: '\u00b0C', from: REP, ramp: true }, // between two of its bounds, the mix of their colours (`tempColour`)
  iso0: { unit: 'm', station: true }, // the ramp's cold, cool and warm colours: under the foot, up to the top, above it
  // The steps of the strips of the home page (the owner, 2026-12-20: "steps yes"): the chance of rain at 30 and 60 % in the first
  // two classes of the radar, the sunshine of a day at 1, 3 and 6 hours, the fresh snow at 1, 5 and 20 cm.
  chance: { unit: '%', from: [30, 60], dark: [RAIN_SCALE[0][1], RAIN_SCALE[1][1]], light: RAIN_LIGHT.slice(0, 2) },
  sun: { unit: 'h', from: [1, 3, 6], dark: SUN_TONES, light: SUN_TONES },
  snow: { unit: 'cm', from: [1, 5, 20], dark: SNOW_TONES, light: SNOW_TONES },
};
// The colour of `v` on the scale `kind` in the palette `P`, or null (under the first step, unknown, no station for the freezing level).
function scaleColour(P, kind, v, station) {
  const s = SCALES[kind];
  if (!s || !num(v)) return null;
  if (s.ramp) return tempColour(P, v);
  if (s.station) {
    const foot = station?.base_m, top = station?.top_m;
    return num(foot) && num(top) ? (v <= foot ? P.ramp[0] : v <= top ? P.ramp[1] : P.ramp[3]) : null;
  }
  const i = s.from.reduce((k, m, j) => (v >= m ? j : k), -1);
  return i < 0 ? null : s[lightPalette(P) ? 'light' : 'dark'][i];
}
// The palette of the light theme (its text is dark): the card draws with a copy of a palette, not the palette itself.
const lightPalette = (P) => luminance(P.texte) < 0.2;
const luminance = (hex) => { const [r, g, b] = hexRgb(hex).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const contrast = (a, b) => { const x = luminance(a), y = luminance(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
// The backgrounds a coloured digit is read on: the table of each theme (its cells over the card, a little lighter than Home
// Assistant's own cards in the dark theme, to keep a margin), the chosen hour of the Mountain table (the accent at 20 % over it),
// worked out over the card's own background and Home Assistant's (tests_ha/test_card_table_colours.py works them out again from
// the track of the table and the mix of the accent), and the chosen hour of the Sea table, drawn in the colour of the text (so
// in the other theme's colours).
const TONE_GROUNDS = { dark: ['#262f39', '#2f4b43', '#284f4a', '#2a4a3c'], light: ['#f2f4f6', '#c8dcd4', '#f7f7f7', '#c9e3d9'] };
const tonesKept = new Map();
// `hex` lightened toward white (on a dark ground) or darkened toward black (on a light one) until it reads at `need`:1 (4.5) on
// each ground.
function readableOn(hex, grounds, need = 4.5) {
  const key = hex + grounds.join('') + need;
  if (tonesKept.has(key)) return tonesKept.get(key);
  // Toward white or toward black, whichever reads better on the worst of the grounds: chosen by the first ground alone, a dark card
  // under the gold of the top of a sunny tile (lighter than 0.18) sent the line of sunshine to black on the dark card (2026-12-20).
  const worst = (ink) => Math.min(...grounds.map((g) => contrast(ink, g)));
  const to = worst('#ffffff') >= worst('#000000') ? '#ffffff' : '#000000';
  let k = 0, out = hex;
  while (k < 1 && grounds.some((g) => contrast(out, g) < need)) { k = Math.min(1, k + 0.05); out = mix(hex, to, k); }
  tonesKept.set(key, out);
  return out;
}
// The grounds a figure of the strips of the home page is read on: each card (`TEMP_GROUNDS`) and, on it, a day's tile and a
// night's as they are drawn (`tileBg`), and a sunny column of the clouds style (the gold of the sun at 25 %, 35 % in the light theme).
const STRIP_GROUNDS = {};
function stripGrounds(theme) {
  if (STRIP_GROUNDS[theme]) return STRIP_GROUNDS[theme];
  const P = PALETTES[theme], drawn = (a) => Math.round(a * 255) / 255, gold = theme === 'light' ? 0.35 : 0.25;
  return (STRIP_GROUNDS[theme] = TEMP_GROUNDS[theme].flatMap((g) => [g, mix(g, P.texte, drawn(0.06)), mix(g, P.lueurNuit, drawn(0.14)), mix(g, '#FFC94A', gold)]));
}
// A figure of the strips in the colour of its step (the owner, 2026-12-20: "A, the digit coloured"), readable there at 4.5:1;
// null under the first step, where the figure keeps the colour of its text.
const stripTone = (P, kind, v, station) => { const col = scaleColour(P, kind, v, station); return col && readableOn(col, stripGrounds(lightPalette(P) ? 'light' : 'dark')); };
// The wettest hour of each local day, in mm in an hour (`rain_hourly`, else the hours of `hourly`), per answer: a day's rain takes
// the class of the radar of that hour, as its total in the classes of a rate would end violet (40 mm in a day).
const DAY_PEAKS = new WeakMap();
function dayRainPeak(c, date) {
  const p = c.point;
  if (!p) return null;
  let m = DAY_PEAKS.get(p);
  if (!m) {
    m = new Map();
    const rh = p.rain_hourly, s = (num(rh?.interval_minutes) && rh.interval_minutes > 0 ? rh.interval_minutes : 60) * 60;
    const steps = num(rh?.start_utc) && Array.isArray(rh.mm_per_step) ? rh.mm_per_step.map((mm, i) => ({ at: rh.start_utc + i * s, r: num(mm) ? mm / (s / 3600) : null }))
      : currentHours(c).map((h) => ({ at: h.time_utc, r: h.precipitation_mm }));
    for (const x of steps) if (num(x.at) && num(x.r)) { const d = c.dayKey(x.at); m.set(d, Math.max(m.get(d) || 0, x.r)); }
    DAY_PEAKS.set(p, m);
  }
  return m.get(date) ?? null;
}
const dayRainTone = (c, d, P = c.P) => stripTone(P, 'rain', Math.max(dayRainPeak(c, d.date) ?? 0, 0.1));
// `text` in the colour of its step (`scaleColour`), readable on its table (`--t`) and on the chosen hour of the Sea table (`--ti`),
// in an element `tag`; as it is when the step has no colour.
function toned(c, text, kind, v, station, tag = 'span') {
  const col = scaleColour(c.P, kind, v, station);
  if (text === null || text === undefined || !col) return text;
  const light = lightPalette(c.P), other = light ? PALETTES.dark : PALETTES.light;
  const t = readableOn(col, TONE_GROUNDS[light ? 'light' : 'dark']), ti = readableOn(scaleColour(other, kind, v, station), [c.P.texte]);
  return `<${tag} class="ton" style="--t:${t};--ti:${ti}">${text}</${tag}>`;
}
// The height of a column of rain, logarithmic: from 0.5 mm/h each class (they double) one notch higher, 32 mm/h and more the
// whole zone; under 0.1 mm/h (no colour on the radar) nothing, 3 px at least.
const rainHeight = (r, full) => (r >= 0.1 ? Math.max(3, clamp(Math.log2(r / 0.05) / Math.log2(32 / 0.05), 0, 1) * full) : 0);
// Monotone curve (Fritsch-Carlson): never a bump that is not in the data between two points.
function smooth(p) {
  const n = p.length, dx = [], m = [], t = new Array(n).fill(0);
  if (n < 2) return n ? `M${r1(p[0].x)} ${r1(p[0].y)}` : '';
  for (let i = 0; i < n - 1; i++) { dx[i] = p[i + 1].x - p[i].x; m[i] = (p[i + 1].y - p[i].y) / dx[i]; }
  t[0] = m[0]; t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
  for (let i = 0; i < n - 1; i++) {
    if (m[i] === 0) { t[i] = 0; t[i + 1] = 0; } else {
      const a = t[i] / m[i], b = t[i + 1] / m[i], s = a * a + b * b;
      if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m[i]; t[i + 1] = k * b * m[i]; }
    }
  }
  let d = `M${r1(p[0].x)} ${r1(p[0].y)}`;
  for (let i = 0; i < n - 1; i++) { const h = dx[i] / 3; d += ` C${r1(p[i].x + h)} ${r1(p[i].y + t[i] * h)} ${r1(p[i + 1].x - h)} ${r1(p[i + 1].y - t[i + 1] * h)} ${r1(p[i + 1].x)} ${r1(p[i + 1].y)}`; }
  return d;
}
// The height of the sun at a place and a time, in degrees (the almanac's short formulas: about 0.1°).
function sunElevation(lat, lon, ts) {
  const d = ts / 86400 - 10957.5;
  const g = rad(357.529 + 0.98560028 * d), q = 280.459 + 0.98564736 * d;
  const L = rad(q + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)), e = rad(23.439 - 0.00000036 * d);
  const ra = Math.atan2(Math.cos(e) * Math.sin(L), Math.cos(L)), dec = Math.asin(Math.sin(e) * Math.sin(L));
  const gmst = (18.697374558 + 24.06570982441908 * d) % 24, ha = rad(gmst * 15 + lon) - ra;
  return Math.asin(Math.sin(rad(lat)) * Math.sin(dec) + Math.cos(rad(lat)) * Math.cos(dec) * Math.cos(ha)) / rad(1);
}
// Is the sun up at a place (refraction and the sun's radius: -0.833°)? Enough to draw a moon instead of a sun.
const sunUp = (lat, lon, ts) => sunElevation(lat, lon, ts) > -0.833;

// ---------------------------------------------------------------------------------------------------------- weather icons
// <icons: drawn by scripts/card_icons.py, edit the script and run it, never this block by hand>
const ICON_STYLES = ['meridien', 'line', 'duo', 'badge'];
const ICON_SETS = {
  meridien: { box: '0 0 128 128', icons: {
    soleil: '<g class="vs"><circle cx="64" cy="64" r="24"/><g fill="none" stroke="currentColor" stroke-width="8"><path d="M100 64L117 64"/><path d="M89.5 89.5L101.5 101.5"/><path d="M64 100L64 117"/><path d="M38.5 89.5L26.5 101.5"/><path d="M28 64L11 64"/><path d="M38.5 38.5L26.5 26.5"/><path d="M64 28L64 11"/><path d="M89.5 38.5L101.5 26.5"/></g></g>',
    lune: '<mask id="@0" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><circle cx="81.9" cy="49.5" r="31"/></g></mask><g class="vl"><g mask="url(#@0)"><circle cx="60" cy="68" r="36"/></g><polygon points="97 29 99 36 106 38 99 40 97 47 95 40 88 38 95 36"/><polygon points="104 60.5 105.2 64.8 109.5 66 105.2 67.2 104 71.5 102.8 67.2 98.5 66 102.8 64.8"/></g>',
    eclaircies: '<mask id="@0" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><rect x="19.9" y="77" width="102.1" height="35.5" rx="17.7"/><circle cx="49.4" cy="82.9" r="23.6"/><circle cx="75.9" cy="74.1" r="29.5"/><circle cx="100.4" cy="90.8" r="21.7"/></g></mask><g class="vs"><g mask="url(#@0)"><circle cx="46" cy="45" r="19"/><g fill="none" stroke="currentColor" stroke-width="6.5"><path d="M25.5 65.5L17 74"/><path d="M17 45L5 45"/><path d="M25.5 24.5L17 16"/><path d="M46 16L46 4"/><path d="M66.5 24.5L75 16"/></g></g></g><g class="vn"><rect x="24.9" y="82" width="92.1" height="25.5" rx="12.7"/><circle cx="49.4" cy="82.9" r="18.6"/><circle cx="75.9" cy="74.1" r="24.5"/><circle cx="100.4" cy="90.8" r="16.7"/></g>',
    nuit_nuageuse: '<mask id="@0" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><circle cx="62.4" cy="32.1" r="23.2"/><rect x="19.9" y="77" width="102.1" height="35.5" rx="17.7"/><circle cx="49.4" cy="82.9" r="23.6"/><circle cx="75.9" cy="74.1" r="29.5"/><circle cx="100.4" cy="90.8" r="21.7"/></g></mask><mask id="@1" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><rect x="19.9" y="77" width="102.1" height="35.5" rx="17.7"/><circle cx="49.4" cy="82.9" r="23.6"/><circle cx="75.9" cy="74.1" r="29.5"/><circle cx="100.4" cy="90.8" r="21.7"/></g></mask><g class="vl"><g mask="url(#@0)"><circle cx="46" cy="46" r="27"/></g><g mask="url(#@1)"><polygon points="76 17 77.5 22.5 83 24 77.5 25.5 76 31 74.5 25.5 69 24 74.5 22.5"/></g></g><g class="vn"><rect x="24.9" y="82" width="92.1" height="25.5" rx="12.7"/><circle cx="49.4" cy="82.9" r="18.6"/><circle cx="75.9" cy="74.1" r="24.5"/><circle cx="100.4" cy="90.8" r="16.7"/></g>',
    couvert: '<mask id="@0" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><rect x="5" y="67" width="104" height="36" rx="18"/><circle cx="35" cy="73" r="24"/><circle cx="62" cy="64" r="30"/><circle cx="87" cy="81" r="22"/></g></mask><g class="vm"><g mask="url(#@0)"><rect x="49.2" y="43.6" width="75.2" height="20.8" rx="10.4"/><circle cx="69.2" cy="44.4" r="15.2"/><circle cx="90.8" cy="37.2" r="20"/><circle cx="110.8" cy="50.8" r="13.6"/></g></g><g class="vn"><rect x="10" y="72" width="94" height="26" rx="13"/><circle cx="35" cy="73" r="19"/><circle cx="62" cy="64" r="25"/><circle cx="87" cy="81" r="17"/></g>',
    brouillard: '<g class="vn"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="vb"><g fill="none" stroke="currentColor" stroke-width="7.5"><path d="M26 86L96 86"/><path d="M40 100L108 100"/><path d="M28 114L84 114"/></g></g>',
    bruine: '<g class="vn"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="ve"><circle cx="40" cy="94" r="4.2"/><circle cx="64" cy="94" r="4.2"/><circle cx="88" cy="94" r="4.2"/><circle cx="52" cy="108" r="4.2"/><circle cx="76" cy="108" r="4.2"/></g>',
    pluie: '<g class="vm"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="7.5"><path d="M48.9 88.5L43.1 107.5"/><path d="M68.8 96.5L63.1 115.5"/><path d="M88.8 88.5L83.2 107.5"/></g></g>',
    pluie_forte: '<g class="vm"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="8"><path d="M42.7 83L37.3 101"/><path d="M64.7 83L59.3 101"/><path d="M86.7 83L81.3 101"/><path d="M54.7 103L49.3 121"/><path d="M76.7 103L71.3 121"/><path d="M98.7 103L93.3 121"/></g></g>',
    pluie_verglacante: '<g class="vm"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="7.5"><path d="M48.9 88.5L43.1 107.5"/><path d="M84.8 88.5L79.2 107.5"/></g></g><g class="vg"><circle cx="64" cy="94" r="5.2"/><circle cx="56" cy="112" r="5.2"/><circle cx="74" cy="112" r="5.2"/></g>',
    averses: '<mask id="@0" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><rect x="25.6" y="48.8" width="94.6" height="33.4" rx="16.7"/><circle cx="53.1" cy="54.7" r="22.1"/><circle cx="77.4" cy="46.6" r="27.5"/><circle cx="99.9" cy="61.9" r="20.3"/></g></mask><g class="vs"><g mask="url(#@0)"><circle cx="47" cy="34" r="17"/><g fill="none" stroke="currentColor" stroke-width="6"><path d="M29.3 51.7L21.5 59.5"/><path d="M22 34L11 34"/><path d="M29.3 16.3L21.5 8.5"/><path d="M47 9L47 -2"/></g></g></g><g class="vm"><rect x="30.6" y="53.8" width="84.6" height="23.4" rx="11.7"/><circle cx="53.1" cy="54.7" r="17.1"/><circle cx="77.4" cy="46.6" r="22.5"/><circle cx="99.9" cy="61.9" r="15.3"/></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="7.5"><path d="M54.9 89.5L49.1 108.5"/><path d="M74.8 97.5L69.2 116.5"/></g></g>',
    averses_nuit: '<mask id="@0" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><circle cx="60" cy="22.2" r="19.8"/><rect x="25.6" y="48.8" width="94.6" height="33.4" rx="16.7"/><circle cx="53.1" cy="54.7" r="22.1"/><circle cx="77.4" cy="46.6" r="27.5"/><circle cx="99.9" cy="61.9" r="20.3"/></g></mask><g class="vl"><g mask="url(#@0)"><circle cx="46" cy="34" r="23"/></g></g><g class="vm"><rect x="30.6" y="53.8" width="84.6" height="23.4" rx="11.7"/><circle cx="53.1" cy="54.7" r="17.1"/><circle cx="77.4" cy="46.6" r="22.5"/><circle cx="99.9" cy="61.9" r="15.3"/></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="7.5"><path d="M54.9 89.5L49.1 108.5"/><path d="M74.8 97.5L69.2 116.5"/></g></g>',
    averses_violentes: '<g class="vm"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="8"><path d="M46.7 87L41.3 105"/><path d="M66.7 87L61.3 105"/><path d="M86.7 87L81.3 105"/><path d="M56.7 105L51.3 123"/><path d="M76.7 105L71.3 123"/></g></g>',
    neige: '<g class="vn"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M42 89.5L42 110.5"/><path d="M51.1 94.8L32.9 105.2"/><path d="M51.1 105.2L32.9 94.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M42 106.5L44.4 108.5"/><path d="M42 106.5L39.6 108.5"/><path d="M36.4 103.3L35.8 106.4"/><path d="M36.4 103.3L33.4 102.2"/><path d="M36.4 96.7L33.4 97.8"/><path d="M36.4 96.7L35.8 93.6"/><path d="M42 93.5L39.6 91.5"/><path d="M42 93.5L44.4 91.5"/><path d="M47.6 96.7L48.2 93.6"/><path d="M47.6 96.7L50.6 97.8"/><path d="M47.6 103.3L50.6 102.2"/><path d="M47.6 103.3L48.2 106.4"/></g><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M64 97.5L64 118.5"/><path d="M73.1 102.8L54.9 113.2"/><path d="M73.1 113.2L54.9 102.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M64 114.5L66.4 116.5"/><path d="M64 114.5L61.6 116.5"/><path d="M58.4 111.3L57.8 114.4"/><path d="M58.4 111.3L55.4 110.2"/><path d="M58.4 104.7L55.4 105.8"/><path d="M58.4 104.7L57.8 101.6"/><path d="M64 101.5L61.6 99.5"/><path d="M64 101.5L66.4 99.5"/><path d="M69.6 104.7L70.2 101.6"/><path d="M69.6 104.7L72.6 105.8"/><path d="M69.6 111.3L72.6 110.2"/><path d="M69.6 111.3L70.2 114.4"/></g><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M86 89.5L86 110.5"/><path d="M95.1 94.8L76.9 105.2"/><path d="M95.1 105.2L76.9 94.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M86 106.5L88.4 108.5"/><path d="M86 106.5L83.6 108.5"/><path d="M80.4 103.3L79.8 106.4"/><path d="M80.4 103.3L77.4 102.2"/><path d="M80.4 96.7L77.4 97.8"/><path d="M80.4 96.7L79.8 93.6"/><path d="M86 93.5L83.6 91.5"/><path d="M86 93.5L88.4 91.5"/><path d="M91.6 96.7L92.2 93.6"/><path d="M91.6 96.7L94.6 97.8"/><path d="M91.6 103.3L94.6 102.2"/><path d="M91.6 103.3L92.2 106.4"/></g></g>',
    neige_forte: '<g class="vn"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M38 83.5L38 104.5"/><path d="M47.1 88.8L28.9 99.2"/><path d="M47.1 99.2L28.9 88.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M38 100.5L40.4 102.5"/><path d="M38 100.5L35.6 102.5"/><path d="M32.4 97.3L31.8 100.4"/><path d="M32.4 97.3L29.4 96.2"/><path d="M32.4 90.7L29.4 91.8"/><path d="M32.4 90.7L31.8 87.6"/><path d="M38 87.5L35.6 85.5"/><path d="M38 87.5L40.4 85.5"/><path d="M43.6 90.7L44.2 87.6"/><path d="M43.6 90.7L46.6 91.8"/><path d="M43.6 97.3L46.6 96.2"/><path d="M43.6 97.3L44.2 100.4"/></g><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M64 83.5L64 104.5"/><path d="M73.1 88.8L54.9 99.2"/><path d="M73.1 99.2L54.9 88.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M64 100.5L66.4 102.5"/><path d="M64 100.5L61.6 102.5"/><path d="M58.4 97.3L57.8 100.4"/><path d="M58.4 97.3L55.4 96.2"/><path d="M58.4 90.7L55.4 91.8"/><path d="M58.4 90.7L57.8 87.6"/><path d="M64 87.5L61.6 85.5"/><path d="M64 87.5L66.4 85.5"/><path d="M69.6 90.7L70.2 87.6"/><path d="M69.6 90.7L72.6 91.8"/><path d="M69.6 97.3L72.6 96.2"/><path d="M69.6 97.3L70.2 100.4"/></g><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M90 83.5L90 104.5"/><path d="M99.1 88.8L80.9 99.2"/><path d="M99.1 99.2L80.9 88.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M90 100.5L92.4 102.5"/><path d="M90 100.5L87.6 102.5"/><path d="M84.4 97.3L83.8 100.4"/><path d="M84.4 97.3L81.4 96.2"/><path d="M84.4 90.7L81.4 91.8"/><path d="M84.4 90.7L83.8 87.6"/><path d="M90 87.5L87.6 85.5"/><path d="M90 87.5L92.4 85.5"/><path d="M95.6 90.7L96.2 87.6"/><path d="M95.6 90.7L98.6 91.8"/><path d="M95.6 97.3L98.6 96.2"/><path d="M95.6 97.3L96.2 100.4"/></g><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M51 103.5L51 124.5"/><path d="M60.1 108.8L41.9 119.2"/><path d="M60.1 119.2L41.9 108.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M51 120.5L53.4 122.5"/><path d="M51 120.5L48.6 122.5"/><path d="M45.4 117.3L44.8 120.4"/><path d="M45.4 117.3L42.4 116.2"/><path d="M45.4 110.7L42.4 111.8"/><path d="M45.4 110.7L44.8 107.6"/><path d="M51 107.5L48.6 105.5"/><path d="M51 107.5L53.4 105.5"/><path d="M56.6 110.7L57.2 107.6"/><path d="M56.6 110.7L59.6 111.8"/><path d="M56.6 117.3L59.6 116.2"/><path d="M56.6 117.3L57.2 120.4"/></g><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M77 103.5L77 124.5"/><path d="M86.1 108.8L67.9 119.2"/><path d="M86.1 119.2L67.9 108.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M77 120.5L79.4 122.5"/><path d="M77 120.5L74.6 122.5"/><path d="M71.4 117.3L70.8 120.4"/><path d="M71.4 117.3L68.4 116.2"/><path d="M71.4 110.7L68.4 111.8"/><path d="M71.4 110.7L70.8 107.6"/><path d="M77 107.5L74.6 105.5"/><path d="M77 107.5L79.4 105.5"/><path d="M82.6 110.7L83.2 107.6"/><path d="M82.6 110.7L85.6 111.8"/><path d="M82.6 117.3L85.6 116.2"/><path d="M82.6 117.3L83.2 120.4"/></g></g>',
    grains_de_neige: '<g class="vn"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="vg"><circle cx="40" cy="96" r="5.4"/><circle cx="62" cy="96" r="5.4"/><circle cx="84" cy="96" r="5.4"/><circle cx="51" cy="112" r="5.4"/><circle cx="73" cy="112" r="5.4"/></g>',
    averses_neige: '<mask id="@0" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><rect x="25.6" y="48.8" width="94.6" height="33.4" rx="16.7"/><circle cx="53.1" cy="54.7" r="22.1"/><circle cx="77.4" cy="46.6" r="27.5"/><circle cx="99.9" cy="61.9" r="20.3"/></g></mask><g class="vs"><g mask="url(#@0)"><circle cx="47" cy="34" r="17"/><g fill="none" stroke="currentColor" stroke-width="6"><path d="M29.3 51.7L21.5 59.5"/><path d="M22 34L11 34"/><path d="M29.3 16.3L21.5 8.5"/><path d="M47 9L47 -2"/></g></g></g><g class="vn"><rect x="30.6" y="53.8" width="84.6" height="23.4" rx="11.7"/><circle cx="53.1" cy="54.7" r="17.1"/><circle cx="77.4" cy="46.6" r="22.5"/><circle cx="99.9" cy="61.9" r="15.3"/></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M52 89.5L52 110.5"/><path d="M61.1 94.8L42.9 105.2"/><path d="M61.1 105.2L42.9 94.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M52 106.5L54.4 108.5"/><path d="M52 106.5L49.6 108.5"/><path d="M46.4 103.3L45.8 106.4"/><path d="M46.4 103.3L43.4 102.2"/><path d="M46.4 96.7L43.4 97.8"/><path d="M46.4 96.7L45.8 93.6"/><path d="M52 93.5L49.6 91.5"/><path d="M52 93.5L54.4 91.5"/><path d="M57.6 96.7L58.2 93.6"/><path d="M57.6 96.7L60.6 97.8"/><path d="M57.6 103.3L60.6 102.2"/><path d="M57.6 103.3L58.2 106.4"/></g><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M76 97.5L76 118.5"/><path d="M85.1 102.8L66.9 113.2"/><path d="M85.1 113.2L66.9 102.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M76 114.5L78.4 116.5"/><path d="M76 114.5L73.6 116.5"/><path d="M70.4 111.3L69.8 114.4"/><path d="M70.4 111.3L67.4 110.2"/><path d="M70.4 104.7L67.4 105.8"/><path d="M70.4 104.7L69.8 101.6"/><path d="M76 101.5L73.6 99.5"/><path d="M76 101.5L78.4 99.5"/><path d="M81.6 104.7L82.2 101.6"/><path d="M81.6 104.7L84.6 105.8"/><path d="M81.6 111.3L84.6 110.2"/><path d="M81.6 111.3L82.2 114.4"/></g></g>',
    averses_neige_nuit: '<mask id="@0" maskUnits="userSpaceOnUse" x="-64" y="-64" width="256" height="256"><rect x="-64" y="-64" width="256" height="256" fill="#fff"/><g fill="#000"><circle cx="60" cy="22.2" r="19.8"/><rect x="25.6" y="48.8" width="94.6" height="33.4" rx="16.7"/><circle cx="53.1" cy="54.7" r="22.1"/><circle cx="77.4" cy="46.6" r="27.5"/><circle cx="99.9" cy="61.9" r="20.3"/></g></mask><g class="vl"><g mask="url(#@0)"><circle cx="46" cy="34" r="23"/></g></g><g class="vn"><rect x="30.6" y="53.8" width="84.6" height="23.4" rx="11.7"/><circle cx="53.1" cy="54.7" r="17.1"/><circle cx="77.4" cy="46.6" r="22.5"/><circle cx="99.9" cy="61.9" r="15.3"/></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M52 89.5L52 110.5"/><path d="M61.1 94.8L42.9 105.2"/><path d="M61.1 105.2L42.9 94.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M52 106.5L54.4 108.5"/><path d="M52 106.5L49.6 108.5"/><path d="M46.4 103.3L45.8 106.4"/><path d="M46.4 103.3L43.4 102.2"/><path d="M46.4 96.7L43.4 97.8"/><path d="M46.4 96.7L45.8 93.6"/><path d="M52 93.5L49.6 91.5"/><path d="M52 93.5L54.4 91.5"/><path d="M57.6 96.7L58.2 93.6"/><path d="M57.6 96.7L60.6 97.8"/><path d="M57.6 103.3L60.6 102.2"/><path d="M57.6 103.3L58.2 106.4"/></g><g fill="none" stroke="currentColor" stroke-width="4.8"><path d="M76 97.5L76 118.5"/><path d="M85.1 102.8L66.9 113.2"/><path d="M85.1 113.2L66.9 102.8"/></g><g fill="none" stroke="currentColor" stroke-width="3.5"><path d="M76 114.5L78.4 116.5"/><path d="M76 114.5L73.6 116.5"/><path d="M70.4 111.3L69.8 114.4"/><path d="M70.4 111.3L67.4 110.2"/><path d="M70.4 104.7L67.4 105.8"/><path d="M70.4 104.7L69.8 101.6"/><path d="M76 101.5L73.6 99.5"/><path d="M76 101.5L78.4 99.5"/><path d="M81.6 104.7L82.2 101.6"/><path d="M81.6 104.7L84.6 105.8"/><path d="M81.6 111.3L84.6 110.2"/><path d="M81.6 111.3L82.2 114.4"/></g></g>',
    orage: '<g class="vm"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="vx"><g stroke="currentColor" stroke-width="3.2"><polygon points="80 64 52 100 65 100 56 124 84 86 70 86"/></g></g>',
    orage_grele: '<g class="vm"><rect x="18" y="48" width="94" height="26" rx="13"/><circle cx="43" cy="49" r="19"/><circle cx="70" cy="40" r="25"/><circle cx="95" cy="57" r="17"/></g><g class="vx"><g stroke="currentColor" stroke-width="3.2"><polygon points="80 64 52 100 65 100 56 124 84 86 70 86"/></g></g><g class="vg"><circle cx="36" cy="100" r="5.4"/><circle cx="47" cy="117" r="5.4"/><circle cx="94" cy="100" r="5.4"/><circle cx="83" cy="117" r="5.4"/></g>',
  } },
  line: { box: '0 0 24 24', icons: {
    soleil: '<g class="vs"><g fill="none" stroke="currentColor" stroke-width="1.75"><circle cx="12" cy="12" r="4.4"/><path d="M19.4 12L21.9 12"/><path d="M17.23 17.23L19 19"/><path d="M12 19.4L12 21.9"/><path d="M6.77 17.23L5 19"/><path d="M4.6 12L2.1 12"/><path d="M6.77 6.77L5 5"/><path d="M12 4.6L12 2.1"/><path d="M17.23 6.77L19 5"/></g></g>',
    lune: '<g class="vl"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M10.2 5.44A7.6 7.6 0 1 0 18.32 15.05A6.54 6.54 0 0 1 10.2 5.44Z"/></g><polygon points="18.6 4.1 19.15 5.85 20.9 6.4 19.15 6.95 18.6 8.7 18.05 6.95 16.3 6.4 18.05 5.85"/><polygon points="20.3 11 20.64 12.06 21.7 12.4 20.64 12.74 20.3 13.8 19.96 12.74 18.9 12.4 19.96 12.06"/></g>',
    eclaircies: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><circle cx="9.1" cy="9.6" r="3.7"/><path d="M15 9.6L17 9.6"/><path d="M13.27 13.77L14.69 15.19"/><path d="M9.1 15.5L9.1 17.5"/><path d="M4.93 13.77L3.51 15.19"/><path d="M3.2 9.6L1.2 9.6"/><path d="M4.93 5.43L3.51 4.01"/><path d="M9.1 3.7L9.1 1.7"/><path d="M13.27 5.43L14.69 4.01"/></g></g></g><g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></g>',
    nuit_nuageuse: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M8.61 4.23A5.6 5.6 0 1 0 14.59 11.31A4.82 4.82 0 0 1 8.61 4.23Z"/></g><polygon points="16.4 2.5 16.83 3.87 18.2 4.3 16.83 4.73 16.4 6.1 15.97 4.73 14.6 4.3 15.97 3.87"/></g></g><g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></g>',
    couvert: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><path d="M5.04 19.26H15.49A3.8 3.8 0 0 0 15.61 11.66A5.22 5.22 0 0 0 5.59 12.66A3.32 3.32 0 1 0 5.04 19.26Z"/></g></mask><g class="vm"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M11.46 12.94H19.38A2.88 2.88 0 0 0 19.47 7.18A3.96 3.96 0 0 0 11.88 7.94A2.52 2.52 0 1 0 11.46 12.94Z"/></g></g></g><g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M5.04 19.26H15.49A3.8 3.8 0 0 0 15.61 11.66A5.22 5.22 0 0 0 5.59 12.66A3.32 3.32 0 1 0 5.04 19.26Z"/></g></g>',
    brouillard: '<g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.06H16.99A3.8 3.8 0 0 0 17.11 6.46A5.22 5.22 0 0 0 7.09 7.46A3.32 3.32 0 1 0 6.54 14.06Z"/></g></g><g class="vb"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M4.6 17.4L16.8 17.4"/><path d="M7.6 20.8L19.6 20.8"/></g></g>',
    bruine: '<g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><circle cx="7.8" cy="18.4" r="1"/><circle cx="12" cy="18.4" r="1"/><circle cx="16.2" cy="18.4" r="1"/><circle cx="9.9" cy="21.5" r="1"/><circle cx="14.1" cy="21.5" r="1"/></g>',
    pluie: '<g class="vm"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M8.94 17.5L7.86 20.9"/><path d="M12.84 18.9L11.76 22.3"/><path d="M16.74 17.5L15.66 20.9"/></g></g>',
    pluie_forte: '<g class="vm"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.93"><path d="M7.6 17.3L6.2 21.7"/><path d="M11.3 18.3L9.9 22.7"/><path d="M15 17.3L13.6 21.7"/><path d="M18.7 18.3L17.3 22.7"/></g></g>',
    pluie_verglacante: '<g class="vm"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M8.74 17.7L7.66 21.1"/><path d="M16.94 17.7L15.86 21.1"/></g></g><g class="vg"><circle cx="12.3" cy="18.2" r="1.15"/><circle cx="10.5" cy="21.6" r="1.15"/><circle cx="14.1" cy="21.6" r="1.15"/></g>',
    averses: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><circle cx="8" cy="8" r="3.2"/><path d="M13.1 8L14.9 8"/><path d="M11.61 11.61L12.88 12.88"/><path d="M8 13.1L8 14.9"/><path d="M4.39 11.61L3.12 12.88"/><path d="M2.9 8L1.1 8"/><path d="M4.39 4.39L3.12 3.12"/><path d="M8 2.9L8 1.1"/><path d="M11.61 4.39L12.88 3.12"/></g></g></g><g class="vm"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M12.14 17.6L11.06 21"/><path d="M16.14 18.9L15.06 22.3"/></g></g>',
    averses_nuit: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M7.71 2.93A4.7 4.7 0 1 0 12.73 8.87A4.04 4.04 0 0 1 7.71 2.93Z"/></g></g></g><g class="vm"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M12.14 17.6L11.06 21"/><path d="M16.14 18.9L15.06 22.3"/></g></g>',
    averses_violentes: '<g class="vm"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.93"><path d="M7.98 16.9L7.22 19.3"/><path d="M11.98 16.9L11.22 19.3"/><path d="M15.98 16.9L15.22 19.3"/><path d="M9.98 20.1L9.22 22.5"/><path d="M13.98 20.1L13.22 22.5"/></g></g>',
    neige: '<g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.4"><path d="M7.2 17.25L7.2 20.55"/><path d="M8.63 18.07L5.77 19.72"/><path d="M8.63 19.72L5.77 18.07"/><path d="M12 19.45L12 22.75"/><path d="M13.43 20.28L10.57 21.93"/><path d="M13.43 21.93L10.57 20.28"/><path d="M16.8 17.25L16.8 20.55"/><path d="M18.23 18.07L15.37 19.72"/><path d="M18.23 19.72L15.37 18.07"/></g></g>',
    neige_forte: '<g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.22"><path d="M7.1 16.8L7.1 19.4"/><path d="M8.23 17.45L5.97 18.75"/><path d="M8.23 18.75L5.97 17.45"/><path d="M12 16.8L12 19.4"/><path d="M13.13 17.45L10.87 18.75"/><path d="M13.13 18.75L10.87 17.45"/><path d="M16.9 16.8L16.9 19.4"/><path d="M18.03 17.45L15.77 18.75"/><path d="M18.03 18.75L15.77 17.45"/><path d="M9.55 20.1L9.55 22.7"/><path d="M10.68 20.75L8.42 22.05"/><path d="M10.68 22.05L8.42 20.75"/><path d="M14.45 20.1L14.45 22.7"/><path d="M15.58 20.75L13.32 22.05"/><path d="M15.58 22.05L13.32 20.75"/></g></g>',
    grains_de_neige: '<g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><circle cx="7.6" cy="18.4" r="1.1"/><circle cx="12" cy="18.4" r="1.1"/><circle cx="16.4" cy="18.4" r="1.1"/><circle cx="9.8" cy="21.5" r="1.1"/><circle cx="14.2" cy="21.5" r="1.1"/></g>',
    averses_neige: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><circle cx="8" cy="8" r="3.2"/><path d="M13.1 8L14.9 8"/><path d="M11.61 11.61L12.88 12.88"/><path d="M8 13.1L8 14.9"/><path d="M4.39 11.61L3.12 12.88"/><path d="M2.9 8L1.1 8"/><path d="M4.39 4.39L3.12 3.12"/><path d="M8 2.9L8 1.1"/><path d="M11.61 4.39L12.88 3.12"/></g></g></g><g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.4"><path d="M11.3 17.6L11.3 20.8"/><path d="M12.69 18.4L9.91 20"/><path d="M12.69 20L9.91 18.4"/><path d="M16 19.2L16 22.4"/><path d="M17.39 20L14.61 21.6"/><path d="M17.39 21.6L14.61 20"/></g></g>',
    averses_neige_nuit: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M7.71 2.93A4.7 4.7 0 1 0 12.73 8.87A4.04 4.04 0 0 1 7.71 2.93Z"/></g></g></g><g class="vn"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.4"><path d="M11.3 17.6L11.3 20.8"/><path d="M12.69 18.4L9.91 20"/><path d="M12.69 20L9.91 18.4"/><path d="M16 19.2L16 22.4"/><path d="M17.39 20L14.61 21.6"/><path d="M17.39 21.6L14.61 20"/></g></g>',
    orage: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></mask><g class="vm"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g></g><g class="vx"><g fill="none" stroke="currentColor" stroke-width="1.75"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></g>',
    orage_grele: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.55"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></mask><g class="vm"><g mask="url(#@0)"><g fill="none" stroke="currentColor" stroke-width="1.75"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g></g><g class="vx"><g fill="none" stroke="currentColor" stroke-width="1.75"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></g><g class="vg"><circle cx="6.4" cy="19" r="1.1"/><circle cx="7.8" cy="22" r="1.1"/><circle cx="17.9" cy="19.3" r="1.1"/><circle cx="16.5" cy="22.2" r="1.1"/></g>',
  } },
  duo: { box: '0 0 24 24', icons: {
    soleil: '<g class="vs"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><circle cx="12" cy="12" r="4.4"/></g><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M19.4 12L21.9 12"/><path d="M17.23 17.23L19 19"/><path d="M12 19.4L12 21.9"/><path d="M6.77 17.23L5 19"/><path d="M4.6 12L2.1 12"/><path d="M6.77 6.77L5 5"/><path d="M12 4.6L12 2.1"/><path d="M17.23 6.77L19 5"/></g></g>',
    lune: '<g class="vl"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M10.2 5.44A7.6 7.6 0 1 0 18.32 15.05A6.54 6.54 0 0 1 10.2 5.44Z"/></g><polygon points="18.6 4.1 19.15 5.85 20.9 6.4 19.15 6.95 18.6 8.7 18.05 6.95 16.3 6.4 18.05 5.85"/><polygon points="20.3 11 20.64 12.06 21.7 12.4 20.64 12.74 20.3 13.8 19.96 12.74 18.9 12.4 19.96 12.06"/></g>',
    eclaircies: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><circle cx="9.1" cy="9.6" r="3.7"/></g><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M15 9.6L17 9.6"/><path d="M13.27 13.77L14.69 15.19"/><path d="M9.1 15.5L9.1 17.5"/><path d="M4.93 13.77L3.51 15.19"/><path d="M3.2 9.6L1.2 9.6"/><path d="M4.93 5.43L3.51 4.01"/><path d="M9.1 3.7L9.1 1.7"/><path d="M13.27 5.43L14.69 4.01"/></g></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></g>',
    nuit_nuageuse: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M8.61 4.23A5.6 5.6 0 1 0 14.59 11.31A4.82 4.82 0 0 1 8.61 4.23Z"/></g><polygon points="16.4 2.5 16.83 3.87 18.2 4.3 16.83 4.73 16.4 6.1 15.97 4.73 14.6 4.3 15.97 3.87"/></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></g>',
    couvert: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><path d="M5.04 19.26H15.49A3.8 3.8 0 0 0 15.61 11.66A5.22 5.22 0 0 0 5.59 12.66A3.32 3.32 0 1 0 5.04 19.26Z"/></g></mask><g class="vm"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M11.46 12.94H19.38A2.88 2.88 0 0 0 19.47 7.18A3.96 3.96 0 0 0 11.88 7.94A2.52 2.52 0 1 0 11.46 12.94Z"/></g></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M5.04 19.26H15.49A3.8 3.8 0 0 0 15.61 11.66A5.22 5.22 0 0 0 5.59 12.66A3.32 3.32 0 1 0 5.04 19.26Z"/></g></g>',
    brouillard: '<g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.06H16.99A3.8 3.8 0 0 0 17.11 6.46A5.22 5.22 0 0 0 7.09 7.46A3.32 3.32 0 1 0 6.54 14.06Z"/></g></g><g class="vb"><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M4.6 17.4L16.8 17.4"/><path d="M7.6 20.8L19.6 20.8"/></g></g>',
    bruine: '<g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><circle cx="7.8" cy="18.4" r="1"/><circle cx="12" cy="18.4" r="1"/><circle cx="16.2" cy="18.4" r="1"/><circle cx="9.9" cy="21.5" r="1"/><circle cx="14.1" cy="21.5" r="1"/></g>',
    pluie: '<g class="vm"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M8.94 17.5L7.86 20.9"/><path d="M12.84 18.9L11.76 22.3"/><path d="M16.74 17.5L15.66 20.9"/></g></g>',
    pluie_forte: '<g class="vm"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.76"><path d="M7.6 17.3L6.2 21.7"/><path d="M11.3 18.3L9.9 22.7"/><path d="M15 17.3L13.6 21.7"/><path d="M18.7 18.3L17.3 22.7"/></g></g>',
    pluie_verglacante: '<g class="vm"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M8.74 17.7L7.66 21.1"/><path d="M16.94 17.7L15.86 21.1"/></g></g><g class="vg"><circle cx="12.3" cy="18.2" r="1.15"/><circle cx="10.5" cy="21.6" r="1.15"/><circle cx="14.1" cy="21.6" r="1.15"/></g>',
    averses: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><circle cx="8" cy="8" r="3.2"/></g><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M13.1 8L14.9 8"/><path d="M11.61 11.61L12.88 12.88"/><path d="M8 13.1L8 14.9"/><path d="M4.39 11.61L3.12 12.88"/><path d="M2.9 8L1.1 8"/><path d="M4.39 4.39L3.12 3.12"/><path d="M8 2.9L8 1.1"/><path d="M11.61 4.39L12.88 3.12"/></g></g></g><g class="vm"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M12.14 17.6L11.06 21"/><path d="M16.14 18.9L15.06 22.3"/></g></g>',
    averses_nuit: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M7.71 2.93A4.7 4.7 0 1 0 12.73 8.87A4.04 4.04 0 0 1 7.71 2.93Z"/></g></g></g><g class="vm"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M12.14 17.6L11.06 21"/><path d="M16.14 18.9L15.06 22.3"/></g></g>',
    averses_violentes: '<g class="vm"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="1.76"><path d="M7.98 16.9L7.22 19.3"/><path d="M11.98 16.9L11.22 19.3"/><path d="M15.98 16.9L15.22 19.3"/><path d="M9.98 20.1L9.22 22.5"/><path d="M13.98 20.1L13.22 22.5"/></g></g>',
    neige: '<g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.28"><path d="M7.2 17.25L7.2 20.55"/><path d="M8.63 18.07L5.77 19.72"/><path d="M8.63 19.72L5.77 18.07"/><path d="M12 19.45L12 22.75"/><path d="M13.43 20.28L10.57 21.93"/><path d="M13.43 21.93L10.57 20.28"/><path d="M16.8 17.25L16.8 20.55"/><path d="M18.23 18.07L15.37 19.72"/><path d="M18.23 19.72L15.37 18.07"/></g></g>',
    neige_forte: '<g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.12"><path d="M7.1 16.8L7.1 19.4"/><path d="M8.23 17.45L5.97 18.75"/><path d="M8.23 18.75L5.97 17.45"/><path d="M12 16.8L12 19.4"/><path d="M13.13 17.45L10.87 18.75"/><path d="M13.13 18.75L10.87 17.45"/><path d="M16.9 16.8L16.9 19.4"/><path d="M18.03 17.45L15.77 18.75"/><path d="M18.03 18.75L15.77 17.45"/><path d="M9.55 20.1L9.55 22.7"/><path d="M10.68 20.75L8.42 22.05"/><path d="M10.68 22.05L8.42 20.75"/><path d="M14.45 20.1L14.45 22.7"/><path d="M15.58 20.75L13.32 22.05"/><path d="M15.58 22.05L13.32 20.75"/></g></g>',
    grains_de_neige: '<g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><circle cx="7.6" cy="18.4" r="1.1"/><circle cx="12" cy="18.4" r="1.1"/><circle cx="16.4" cy="18.4" r="1.1"/><circle cx="9.8" cy="21.5" r="1.1"/><circle cx="14.2" cy="21.5" r="1.1"/></g>',
    averses_neige: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><circle cx="8" cy="8" r="3.2"/></g><g fill="none" stroke="currentColor" stroke-width="1.6"><path d="M13.1 8L14.9 8"/><path d="M11.61 11.61L12.88 12.88"/><path d="M8 13.1L8 14.9"/><path d="M4.39 11.61L3.12 12.88"/><path d="M2.9 8L1.1 8"/><path d="M4.39 4.39L3.12 3.12"/><path d="M8 2.9L8 1.1"/><path d="M11.61 4.39L12.88 3.12"/></g></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.28"><path d="M11.3 17.6L11.3 20.8"/><path d="M12.69 18.4L9.91 20"/><path d="M12.69 20L9.91 18.4"/><path d="M16 19.2L16 22.4"/><path d="M17.39 20L14.61 21.6"/><path d="M17.39 21.6L14.61 20"/></g></g>',
    averses_neige_nuit: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M7.71 2.93A4.7 4.7 0 1 0 12.73 8.87A4.04 4.04 0 0 1 7.71 2.93Z"/></g></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.28"><path d="M11.3 17.6L11.3 20.8"/><path d="M12.69 18.4L9.91 20"/><path d="M12.69 20L9.91 18.4"/><path d="M16 19.2L16 22.4"/><path d="M17.39 20L14.61 21.6"/><path d="M17.39 21.6L14.61 20"/></g></g>',
    orage: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></mask><g class="vm"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g></g><g class="vx"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></g>',
    orage_grele: '<mask id="@0" maskUnits="userSpaceOnUse" x="-12" y="-12" width="48" height="48"><rect x="-12" y="-12" width="48" height="48" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="4.4"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></mask><g class="vm"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g></g><g class="vx"><g stroke="currentColor" stroke-width="1.6" fill-opacity=".32"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></g><g class="vg"><circle cx="6.4" cy="19" r="1.1"/><circle cx="7.8" cy="22" r="1.1"/><circle cx="17.9" cy="19.3" r="1.1"/><circle cx="16.5" cy="22.2" r="1.1"/></g>',
  } },
  badge: { box: '-4 -4 32 32', icons: {
    soleil: '<g class="vs"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vs"><g stroke="currentColor" stroke-width="1.1"><circle cx="12" cy="12" r="4.4"/></g><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M19.4 12L21.9 12"/><path d="M17.23 17.23L19 19"/><path d="M12 19.4L12 21.9"/><path d="M6.77 17.23L5 19"/><path d="M4.6 12L2.1 12"/><path d="M6.77 6.77L5 5"/><path d="M12 4.6L12 2.1"/><path d="M17.23 6.77L19 5"/></g></g>',
    lune: '<g class="vl"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vl"><g stroke="currentColor" stroke-width="1.1"><path d="M10.2 5.44A7.6 7.6 0 1 0 18.32 15.05A6.54 6.54 0 0 1 10.2 5.44Z"/></g><polygon points="18.6 4.1 19.15 5.85 20.9 6.4 19.15 6.95 18.6 8.7 18.05 6.95 16.3 6.4 18.05 5.85"/><polygon points="20.3 11 20.64 12.06 21.7 12.4 20.64 12.74 20.3 13.8 19.96 12.74 18.9 12.4 19.96 12.06"/></g>',
    eclaircies: '<g class="vs"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><circle cx="9.1" cy="9.6" r="3.7"/></g><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M15 9.6L17 9.6"/><path d="M13.27 13.77L14.69 15.19"/><path d="M9.1 15.5L9.1 17.5"/><path d="M4.93 13.77L3.51 15.19"/><path d="M3.2 9.6L1.2 9.6"/><path d="M4.93 5.43L3.51 4.01"/><path d="M9.1 3.7L9.1 1.7"/><path d="M13.27 5.43L14.69 4.01"/></g></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></g>',
    nuit_nuageuse: '<g class="vl"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><path d="M8.61 4.23A5.6 5.6 0 1 0 14.59 11.31A4.82 4.82 0 0 1 8.61 4.23Z"/></g><polygon points="16.4 2.5 16.83 3.87 18.2 4.3 16.83 4.73 16.4 6.1 15.97 4.73 14.6 4.3 15.97 3.87"/></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M8.93 20.77H18.82A3.6 3.6 0 0 0 18.94 13.58A4.95 4.95 0 0 0 9.45 14.52A3.15 3.15 0 1 0 8.93 20.77Z"/></g></g>',
    couvert: '<g class="vm"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><path d="M5.04 19.26H15.49A3.8 3.8 0 0 0 15.61 11.66A5.22 5.22 0 0 0 5.59 12.66A3.32 3.32 0 1 0 5.04 19.26Z"/></g></mask><g class="vm"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><path d="M11.46 12.94H19.38A2.88 2.88 0 0 0 19.47 7.18A3.96 3.96 0 0 0 11.88 7.94A2.52 2.52 0 1 0 11.46 12.94Z"/></g></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M5.04 19.26H15.49A3.8 3.8 0 0 0 15.61 11.66A5.22 5.22 0 0 0 5.59 12.66A3.32 3.32 0 1 0 5.04 19.26Z"/></g></g>',
    brouillard: '<g class="vb"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.06H16.99A3.8 3.8 0 0 0 17.11 6.46A5.22 5.22 0 0 0 7.09 7.46A3.32 3.32 0 1 0 6.54 14.06Z"/></g></g><g class="vb"><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M4.6 17.4L16.8 17.4"/><path d="M7.6 20.8L19.6 20.8"/></g></g>',
    bruine: '<g class="ve"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><circle cx="7.8" cy="18.4" r="1"/><circle cx="12" cy="18.4" r="1"/><circle cx="16.2" cy="18.4" r="1"/><circle cx="9.9" cy="21.5" r="1"/><circle cx="14.1" cy="21.5" r="1"/></g>',
    pluie: '<g class="ve"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vm"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M8.94 17.5L7.86 20.9"/><path d="M12.84 18.9L11.76 22.3"/><path d="M16.74 17.5L15.66 20.9"/></g></g>',
    pluie_forte: '<g class="ve"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vm"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="2.31"><path d="M7.6 17.3L6.2 21.7"/><path d="M11.3 18.3L9.9 22.7"/><path d="M15 17.3L13.6 21.7"/><path d="M18.7 18.3L17.3 22.7"/></g></g>',
    pluie_verglacante: '<g class="vg"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vm"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M8.74 17.7L7.66 21.1"/><path d="M16.94 17.7L15.86 21.1"/></g></g><g class="vg"><circle cx="12.3" cy="18.2" r="1.15"/><circle cx="10.5" cy="21.6" r="1.15"/><circle cx="14.1" cy="21.6" r="1.15"/></g>',
    averses: '<g class="ve"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><circle cx="8" cy="8" r="3.2"/></g><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M13.1 8L14.9 8"/><path d="M11.61 11.61L12.88 12.88"/><path d="M8 13.1L8 14.9"/><path d="M4.39 11.61L3.12 12.88"/><path d="M2.9 8L1.1 8"/><path d="M4.39 4.39L3.12 3.12"/><path d="M8 2.9L8 1.1"/><path d="M11.61 4.39L12.88 3.12"/></g></g></g><g class="vm"><g stroke="currentColor" stroke-width="1.1"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M12.14 17.6L11.06 21"/><path d="M16.14 18.9L15.06 22.3"/></g></g>',
    averses_nuit: '<g class="ve"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><path d="M7.71 2.93A4.7 4.7 0 1 0 12.73 8.87A4.04 4.04 0 0 1 7.71 2.93Z"/></g></g></g><g class="vm"><g stroke="currentColor" stroke-width="1.1"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M12.14 17.6L11.06 21"/><path d="M16.14 18.9L15.06 22.3"/></g></g>',
    averses_violentes: '<g class="ve"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vm"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="ve"><g fill="none" stroke="currentColor" stroke-width="2.31"><path d="M7.98 16.9L7.22 19.3"/><path d="M11.98 16.9L11.22 19.3"/><path d="M15.98 16.9L15.22 19.3"/><path d="M9.98 20.1L9.22 22.5"/><path d="M13.98 20.1L13.22 22.5"/></g></g>',
    neige: '<g class="vg"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.68"><path d="M7.2 17.25L7.2 20.55"/><path d="M8.63 18.07L5.77 19.72"/><path d="M8.63 19.72L5.77 18.07"/><path d="M12 19.45L12 22.75"/><path d="M13.43 20.28L10.57 21.93"/><path d="M13.43 21.93L10.57 20.28"/><path d="M16.8 17.25L16.8 20.55"/><path d="M18.23 18.07L15.37 19.72"/><path d="M18.23 19.72L15.37 18.07"/></g></g>',
    neige_forte: '<g class="vg"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.47"><path d="M7.1 16.8L7.1 19.4"/><path d="M8.23 17.45L5.97 18.75"/><path d="M8.23 18.75L5.97 17.45"/><path d="M12 16.8L12 19.4"/><path d="M13.13 17.45L10.87 18.75"/><path d="M13.13 18.75L10.87 17.45"/><path d="M16.9 16.8L16.9 19.4"/><path d="M18.03 17.45L15.77 18.75"/><path d="M18.03 18.75L15.77 17.45"/><path d="M9.55 20.1L9.55 22.7"/><path d="M10.68 20.75L8.42 22.05"/><path d="M10.68 22.05L8.42 20.75"/><path d="M14.45 20.1L14.45 22.7"/><path d="M15.58 20.75L13.32 22.05"/><path d="M15.58 22.05L13.32 20.75"/></g></g>',
    grains_de_neige: '<g class="vg"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g><g class="vg"><circle cx="7.6" cy="18.4" r="1.1"/><circle cx="12" cy="18.4" r="1.1"/><circle cx="16.4" cy="18.4" r="1.1"/><circle cx="9.8" cy="21.5" r="1.1"/><circle cx="14.2" cy="21.5" r="1.1"/></g>',
    averses_neige: '<g class="vg"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vs"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><circle cx="8" cy="8" r="3.2"/></g><g fill="none" stroke="currentColor" stroke-width="2.1"><path d="M13.1 8L14.9 8"/><path d="M11.61 11.61L12.88 12.88"/><path d="M8 13.1L8 14.9"/><path d="M4.39 11.61L3.12 12.88"/><path d="M2.9 8L1.1 8"/><path d="M4.39 4.39L3.12 3.12"/><path d="M8 2.9L8 1.1"/><path d="M11.61 4.39L12.88 3.12"/></g></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.68"><path d="M11.3 17.6L11.3 20.8"/><path d="M12.69 18.4L9.91 20"/><path d="M12.69 20L9.91 18.4"/><path d="M16 19.2L16 22.4"/><path d="M17.39 20L14.61 21.6"/><path d="M17.39 21.6L14.61 20"/></g></g>',
    averses_neige_nuit: '<g class="vg"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></mask><g class="vl"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><path d="M7.71 2.93A4.7 4.7 0 1 0 12.73 8.87A4.04 4.04 0 0 1 7.71 2.93Z"/></g></g></g><g class="vn"><g stroke="currentColor" stroke-width="1.1"><path d="M9.29 15.91H18.3A3.28 3.28 0 0 0 18.41 9.36A4.51 4.51 0 0 0 9.76 10.22A2.87 2.87 0 1 0 9.29 15.91Z"/></g></g><g class="vg"><g fill="none" stroke="currentColor" stroke-width="1.68"><path d="M11.3 17.6L11.3 20.8"/><path d="M12.69 18.4L9.91 20"/><path d="M12.69 20L9.91 18.4"/><path d="M16 19.2L16 22.4"/><path d="M17.39 20L14.61 21.6"/><path d="M17.39 21.6L14.61 20"/></g></g>',
    orage: '<g class="vx"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></mask><g class="vm"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g></g><g class="vx"><g stroke="currentColor" stroke-width="1.1"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></g>',
    orage_grele: '<g class="vx"><g fill-opacity=".2"><rect x="-4" y="-4" width="32" height="32" rx="9"/></g></g><mask id="@0" maskUnits="userSpaceOnUse" x="-20" y="-20" width="64" height="64"><rect x="-20" y="-20" width="64" height="64" fill="#fff"/><g fill="#000" stroke="#000" stroke-width="3.9"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></mask><g class="vm"><g mask="url(#@0)"><g stroke="currentColor" stroke-width="1.1"><path d="M6.54 14.76H16.99A3.8 3.8 0 0 0 17.11 7.16A5.22 5.22 0 0 0 7.09 8.16A3.32 3.32 0 1 0 6.54 14.76Z"/></g></g></g><g class="vx"><g stroke="currentColor" stroke-width="1.1"><polygon points="15.16 10.9 9.84 17.74 12.31 17.74 10.6 22.3 15.92 15.08 13.26 15.08"/></g></g><g class="vg"><circle cx="6.4" cy="19" r="1.1"/><circle cx="7.8" cy="22" r="1.1"/><circle cx="17.9" cy="19.3" r="1.1"/><circle cx="16.5" cy="22.2" r="1.1"/></g>',
  } },
};
// </icons>
// The colour of each role of the drawings above (their classes), from the palette of the theme.
const ICON_ROLE = { vs: 'soleil', vl: 'lune', vn: 'nuage', vm: 'nuageSombre', ve: 'eau', vg: 'neige', vx: 'eclair', vb: 'brume' };
// The names of the icons before the icon set (ADR 0045), still understood.
const ICON_ALIAS = { peuNuageux: 'eclaircies', nuitNuageuse: 'nuit_nuageuse', nuage: 'couvert', averse: 'averses', brume: 'brouillard' };
const ICON_ROOT = 'fill="currentColor" stroke-linecap="round" stroke-linejoin="round"';
const iconsColoured = new WeakMap(); // palette of the icons -> style:name -> the drawing with its colours
let iconSeq = 0;
// The drawing of an icon in the style of the context (P.iconStyle), coloured by its palette; null for a name it does not have.
// Each drawing gets ids of its own for its masks.
function iconDrawing(P, kind) {
  const style = ICON_SETS[P.iconStyle] ? P.iconStyle : 'meridien', set = ICON_SETS[style];
  const name = set.icons[kind] ? kind : ICON_ALIAS[kind];
  if (!name || !set.icons[name]) return null;
  let done = iconsColoured.get(P.icon);
  if (!done) iconsColoured.set(P.icon, (done = new Map()));
  const key = `${style}:${name}`;
  if (!done.has(key)) done.set(key, set.icons[name].replace(/ class="(v[a-z])"/g, (m, role) => `${m} color="${P.icon[ICON_ROLE[role]]}"`));
  const body = done.get(key);
  iconSeq = (iconSeq + 1) % 1e9;
  return { box: set.box, body: body.includes('@') ? body.replaceAll('@', `vi${iconSeq}-`) : body };
}
// The icon of a WMO weather code, as the Meridien screen chooses it; atNight gives the night one.
function wmoKind(code) {
  if (!num(code)) return null;
  if (code === 0) return 'soleil';
  if (code <= 2) return 'eclaircies';
  if (code === 45 || code === 48) return 'brouillard';
  if (code >= 51 && code <= 55) return 'bruine';
  if (code === 56 || code === 57 || code === 66 || code === 67) return 'pluie_verglacante';
  if (code === 65) return 'pluie_forte';
  if (code >= 51 && code <= 67) return 'pluie';
  if (code === 75) return 'neige_forte';
  if (code === 77) return 'grains_de_neige';
  if (code >= 71 && code <= 77) return 'neige';
  if (code === 80 || code === 81) return 'averses';
  if (code === 82) return 'averses_violentes';
  if (code === 85 || code === 86) return 'averses_neige';
  if (code === 96 || code === 99) return 'orage_grele';
  if (code >= 95) return 'orage';
  return 'couvert';
}
const NIGHT_ICON = { soleil: 'lune', eclaircies: 'nuit_nuageuse', averses: 'averses_nuit', averses_neige: 'averses_neige_nuit' };
const atNight = (kind, isDay) => (isDay === false && NIGHT_ICON[kind]) || kind;
const icon = (P, kind, s) => {
  const d = kind ? iconDrawing(P, kind) : null;
  return d ? `<svg width="${s}" height="${s}" viewBox="${d.box}" ${ICON_ROOT} aria-hidden="true">${d.body}</svg>` : `<span style="display:inline-block;width:${s}px;height:${s}px"></span>`;
};
// The same, inside a drawing (the curve of the hours), centred on (cx, cy).
const iconAt = (P, kind, cx, cy, s) => {
  const d = kind ? iconDrawing(P, kind) : null;
  return d ? `<svg x="${r1(cx - s / 2)}" y="${r1(cy - s / 2)}" width="${s}" height="${s}" viewBox="${d.box}" ${ICON_ROOT}>${d.body}</svg>` : '';
};
const GLYPHS = {
  repere: '<path d="M12 21 s-7 -6.5 -7 -11 a7 7 0 0 1 14 0 c0 4.5 -7 11 -7 11 Z"/><circle cx="12" cy="10" r="2.5"/>',
  parapluie: '<path d="M3 12 a9 9 0 0 1 18 0 Z"/><path d="M12 12 v6 a2 2 0 0 1 -4 0"/>',
  danger: '<path d="M12 3 L22 20 H2 Z"/><line x1="12" y1="9" x2="12" y2="14"/><circle cx="12" cy="17" r="0.6"/>',
  vent: '<path d="M3 8 h10 a3 3 0 1 0 -3 -3"/><path d="M3 13 h15 a3 3 0 1 1 -3 3"/><path d="M3 18 h6"/>',
  vagues: '<path d="M3 8 q2.25 -3 4.5 0 t4.5 0 t4.5 0 t4.5 0"/><path d="M3 13 q2.25 -3 4.5 0 t4.5 0 t4.5 0 t4.5 0"/><path d="M3 18 q2.25 -3 4.5 0 t4.5 0 t4.5 0 t4.5 0"/>',
  maree: '<path d="M3 15 q2.25 -3 4.5 0 t4.5 0 t4.5 0 t4.5 0"/><line x1="12" y1="3" x2="12" y2="11"/><polyline points="9,6 12,3 15,6"/>',
  planche: '<ellipse cx="12" cy="12" rx="3.6" ry="10" transform="rotate(35 12 12)"/><line x1="7" y1="7" x2="17" y2="17"/>',
  voilier: '<path d="M12 3 V17"/><path d="M12 3 L19 14 H12"/><path d="M10 6 L5 14 H10"/><path d="M3 18 H21 L19 21 H5 Z"/>',
  cerfVolant: '<polygon points="12,2 19,10 12,22 5,10"/><line x1="12" y1="2" x2="12" y2="22"/><line x1="5" y1="10" x2="19" y2="10"/>',
  seau: '<path d="M5 9 h14 l-1.6 11 H6.6 Z"/><path d="M8 9 a4 4 0 0 1 8 0"/>',
  horloge: '<circle cx="12" cy="12" r="9"/><polyline points="12,7 12,12 15.5,14"/>',
  jauge: '<path d="M4 17 a8 8 0 1 1 16 0"/><line x1="12" y1="17" x2="16" y2="10"/>',
  accueil: '<path d="M3 11 L12 3 L21 11"/><path d="M5 10 V20 H19 V10"/>',
  lieu: '<path d="M3 11 L12 3 L21 11"/><path d="M5 10 V20 H19 V10"/><path d="M8.5 16 c1.2 -1.3 2.3 -1.3 3.5 0 s2.3 1.3 3.5 0"/>',
  goutte: '<path d="M12 3 C12 3 5 11 5 15 a7 7 0 0 0 14 0 C19 11 12 3 12 3 Z"/>',
  ok: '<circle cx="12" cy="12" r="9"/><polyline points="8,12.5 11,15.5 16,9"/>',
  info: '<circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="16.5"/><circle cx="12" cy="7.8" r="0.6"/>',
  onde: '<polyline points="2,12 6,12 8,6 11,19 14,4 16,15 18,12 22,12"/>',
  eclair: '<polygon points="13,2 5,14 11,14 10,22 19,9 13,9"/>',
  lien: '<path d="M14 4 h6 v6"/><line x1="20" y1="4" x2="11" y2="13"/><path d="M18 14 v5 a1 1 0 0 1 -1 1 H5 a1 1 0 0 1 -1 -1 V7 a1 1 0 0 1 1 -1 h5"/>',
  flocon: '<line x1="12" y1="3" x2="12" y2="21"/><line x1="4.2" y1="7.5" x2="19.8" y2="16.5"/><line x1="4.2" y1="16.5" x2="19.8" y2="7.5"/>',
  thermo: '<path d="M10 14 V5 a2 2 0 0 1 4 0 v9 a4 4 0 1 1 -4 0 Z"/>',
  montagne: '<path d="M2 20 L9 7 L13 13 L16 9 L22 20 Z"/>',
  flamme: '<path d="M12 3 c1 4 6 6 6 11 a6 6 0 0 1 -12 0 c0 -3 2 -4 2 -6 c1.5 1 2 2 2 3 c0 -3 1 -5 2 -8 Z"/>',
  feuille: '<path d="M5 19 C5 10 11 4 20 4 C20 13 14 19 5 19 Z"/><line x1="5" y1="19" x2="13" y2="11"/>',
  secheresse: '<path d="M12 3 C12 3 5 11 5 15 a7 7 0 0 0 14 0 C19 11 12 3 12 3 Z"/><line x1="4" y1="4" x2="20" y2="20"/>',
  fleur: '<circle cx="12" cy="7" r="3"/><circle cx="17" cy="12" r="3"/><circle cx="12" cy="17" r="3"/><circle cx="7" cy="12" r="3"/><circle cx="12" cy="12" r="1.4"/>',
  brume: '<line x1="4" y1="9" x2="20" y2="9"/><line x1="3" y1="13" x2="21" y2="13"/><line x1="5" y1="17" x2="19" y2="17"/>',
  carte: '<path d="M3 6.5 L9 4 L15 6.5 L21 4 V17.5 L15 20 L9 17.5 L3 20 Z"/><line x1="9" y1="4" x2="9" y2="17.5"/><line x1="15" y1="6.5" x2="15" y2="20"/>',
  croix: '<line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/>',
  calques: '<path d="M12 3 L21 8 L12 13 L3 8 Z"/><path d="M3 12.5 L12 17.5 L21 12.5"/><path d="M3 16.5 L12 21.5 L21 16.5"/>',
  coche: '<polyline points="5,12.5 10,17 19,7"/>',
  poisson: '<path d="M2.5 12 C5.5 7 12 7 16 12 C12 17 5.5 17 2.5 12 Z"/><path d="M16 12 L21 8 V16 Z"/><circle cx="7" cy="11" r="0.6"/>',
  etoile: '<path d="M12 3.2 l2.7 5.6 6.1 .8 -4.5 4.2 1.1 6.1 -5.4 -3 -5.4 3 1.1 -6.1 -4.5 -4.2 6.1 -.8 Z"/>',
  crayon: '<path d="M4 20 l1 -4.5 L15.5 5 a2.1 2.1 0 0 1 3 3 L8 18.5 Z"/><line x1="13.5" y1="7" x2="16.5" y2="10"/>',
  poubelle: '<path d="M4 7 H20"/><path d="M9 7 V4.5 H15 V7"/><path d="M6 7 L7 20 H17 L18 7"/><line x1="10" y1="11" x2="10" y2="16.5"/><line x1="14" y1="11" x2="14" y2="16.5"/>',
  chevron: '<polyline points="6,9.5 12,15.5 18,9.5"/>',
  // The Sun's ring and the Moon over it, a disc drawn as a thick stroke (the glyphs have only the stroke's colour).
  eclipse: '<circle cx="11" cy="13" r="8"/><circle cx="15" cy="9.5" r="3.25" stroke-width="6.5"/>',
};
const glyph = (name, s, c, sw = 2) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="${c}" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round" style="flex:none" aria-hidden="true">${GLYPHS[name] || ''}</svg>`;
// Wind arrow: it points where the wind GOES.
const arrow = (s, fromDeg, c) => `<svg width="${s}" height="${s}" viewBox="-1.1 -1.1 2.2 2.2" style="flex:none" aria-hidden="true"><g transform="rotate(${(fromDeg + 180) % 360})"><path d="M0 -1 L0.62 0.85 L0 0.42 L-0.62 0.85 Z" fill="${c}"/></g></svg>`;
const ACTIVITY_GLYPH = { surf: 'planche', kite: 'cerfVolant', boat: 'voilier', shore_fishing: 'seau' };
const PAGE_GLYPH = { home: 'accueil', details: 'horloge', place: 'lieu', sea: 'vagues', map: 'carte', mountain: 'montagne' };

// The providers named in the credits the data give, in the order of the list: the pages say who the values are from.
const PROVIDERS = ['Météo-France', 'Vigicrues', 'VigiEau', 'Atmo France', 'MeteoAlarm', 'Open-Meteo', 'Copernicus', 'SLF', 'Avalanche.report', 'EOT20', 'OpenStreetMap', 'USGS', 'EMSC', 'NOAA', 'ECMWF', 'DWD', "Hub'Eau", 'Géorisques', 'Madininair', 'NASA'];
function providers(...credits) {
  const text = credits.filter((c) => typeof c === 'string').join(' ');
  return PROVIDERS.filter((p) => text.includes(p));
}

// ---------------------------------------------------------------------------------------------------------- the context
// Everything a page needs to draw: the words, the colours, the width, the clock and the time zone of the place.
function makeContext(lang, dark, width, data, config) {
  const P = { ...(dark ? PALETTES.dark : PALETTES.light), iconStyle: config?.icon_style }; // the icons drawn in the style chosen
  const wide = width >= WIDE_PX;
  const pad = wide ? 22 : 16;
  const W = Math.max(240, Math.floor(width - 2 * pad));
  const point = data?.point || null;
  const offset = num(point?.utc_offset_s) ? point.utc_offset_s : -new Date().getTimezoneOffset() * 60;
  const now = Math.floor(Date.now() / 1000);
  const t = (key, vars = {}) => {
    const s = TEXT[lang]?.[key] ?? TEXT.en[key] ?? key;
    return typeof s === 'string' ? s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? '')) : s;
  };
  // An unknown value is written as nothing, never a dash (the owner, 2026-12-20: "enlève le tiret"): its callers leave out its words.
  const fmt = (v, digits = 0) => {
    if (!num(v)) return '';
    const s = digits ? String(Math.round(v * 10 ** digits) / 10 ** digits) : String(Math.round(v));
    return lang === 'fr' ? s.replace('.', ',') : s;
  };
  const local = (ts) => new Date((ts + offset) * 1000); // read with the getUTC* methods
  const hm = (ts) => {
    const d = local(ts), h = d.getUTCHours(), m = d.getUTCMinutes();
    return lang === 'fr' ? (m ? `${h}&nbsp;h&nbsp;${pad2(m)}` : `${h}&nbsp;h`) : `${pad2(h)}:${pad2(m)}`;
  };
  const hourOnly = (ts) => { const h = local(ts).getUTCHours(); return lang === 'fr' ? `${h} h` : `${pad2(h)}:00`; };
  const dayKey = (ts) => local(ts).toISOString().slice(0, 10);
  const dayName = (iso) => {
    const s = new Intl.DateTimeFormat(lang, { weekday: 'short', timeZone: 'UTC' }).format(new Date(`${iso}T12:00:00Z`)).replace('.', '');
    return s.charAt(0).toUpperCase() + s.slice(1);
  };
  const monthName = (m) => new Intl.DateTimeFormat(lang, { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2001, m - 1, 15)));
  const sector = (deg) => Math.round((((deg % 360) + 360) % 360) / 45) % 8;
  const k = wide ? clamp(W / 937, 0.72, 1.1) : clamp(W / 327, 0.86, 1.12);
  const normals = data?.normals || null;
  const inFrance = normals?.status === 'available' || (typeof point?.weather_provider === 'string' && point.weather_provider.startsWith('Météo-France'));
  const pick = (v, list, d) => (list.includes(v) ? v : d);
  const style = pick(config?.forecast_style, FORECAST_STYLES, FORECAST_STYLES[0]);
  const styles = { hours: pick(config?.hours_style, FORECAST_STYLES, style), days: pick(config?.days_style, FORECAST_STYLES, style) };
  const asked = Array.isArray(config?.home_blocks) ? HOME_BLOCKS.filter((b) => config.home_blocks.includes(b)) : [];
  const blocks = asked.length ? asked : HOME_BLOCKS, rainSet = pick(config?.rain_style, RAIN_STYLES, 'auto'), windSet = pick(config?.wind_style, WIND_STYLES, 'auto');
  // The rain and the wind a style draws: the card's way, else its own.
  const rainOf = (s) => (rainSet !== 'auto' ? rainSet : s === 'sky' ? pick(config?.sky_rain, SKY_RAINS, SKY_RAINS[0]) : (OWN_WAYS[s] || OWN_WAYS.clouds)[0]);
  const windOf = (s) => (windSet !== 'auto' ? windSet : s === 'sky' ? pick(config?.sky_wind, SKY_WINDS, SKY_WINDS[0]) : (OWN_WAYS[s] || OWN_WAYS.clouds)[1]);
  const skyRain = rainOf('sky'), skyWind = windOf('sky');
  // The drops fall and the bolts light up (`sky_animation`): in the drawn sky to the ground (`signsIn`), in the icons of the
  // other two styles (`.anim`).
  const skyMotion = config?.sky_animation === true;
  return { lang, dark, width, P, wide, pad, W, k, now, offset, point, data, config, normals, inFrance, style, styles, blocks, rainOf, windOf, skyRain, skyWind, skyMotion, short: shortCard(config), t, fmt, local, hm, hourOnly, dayKey, dayName, monthName, sector };
}

// ------------------------------------------------------------------------------------------------------------------ blocks
const sep = (m = '14px 0') => `<div class="sep" style="margin:${m}"></div>`;
const title = (c, g, text, src = '') => `<div class="titre">${g ? glyph(g, 15, c.P.t3) : ''}<span>${text}</span>${src ? `<span class="src">${src}</span>` : ''}</div>`;
function foot(c, names, extra = '') {
  if (!names.length) return extra ? `<div class="pied">${extra}</div>` : '';
  const colon = c.lang === 'fr' ? '&nbsp;: ' : ': ';
  return `<div class="pied">${c.t('data')}${colon}${names.map(esc).join(', ')}${extra} · ${c.t('relayed')}</div>`;
}

function sortedWarnings(c) {
  const list = c.data?.warnings?.vigilances;
  if (!Array.isArray(list)) return [];
  return list.filter((v) => LEVEL_RANK[v.level]).sort((a, b) => LEVEL_RANK[b.level] - LEVEL_RANK[a.level] || String(a.onset || '').localeCompare(String(b.onset || '')));
}
const isoTs = (s) => { const v = Date.parse(s); return Number.isFinite(v) ? Math.floor(v / 1000) : null; };
// One group per phenomenon: the highest level, the earliest start and the latest end.
function warningGroups(c) {
  const groups = new Map();
  for (const v of sortedWarnings(c)) {
    const key = v.phenomenon || 'other';
    const g = groups.get(key) || { phenomenon: key, level: v.level, onset: null, expires: null, open: false, items: [] };
    g.items.push(v);
    if (LEVEL_RANK[v.level] > LEVEL_RANK[g.level]) g.level = v.level;
    const on = isoTs(v.onset), ex = isoTs(v.expires);
    if (on !== null && (g.onset === null || on < g.onset)) g.onset = on;
    if (ex === null) g.open = true; else if (g.expires === null || ex > g.expires) g.expires = ex;
    groups.set(key, g);
  }
  return [...groups.values()].sort((a, b) => LEVEL_RANK[b.level] - LEVEL_RANK[a.level]);
}

function header(c, onAlerts) {
  const w = c.data?.warnings;
  const level = w?.max_level;
  const fs = r1((c.wide ? 24 : 18) * Math.min(c.k, 1));
  const name = esc(c.config.name || placeName(c.data?.title));
  let right;
  if (LEVEL_COLOUR[level]) {
    const col = c.P[LEVEL_COLOUR[level]], top = warningGroups(c)[0], phen = top && top.level === level ? PHENOMENON[c.lang][top.phenomenon] : null;
    const words = phen ? c.t('warning_of', { p: c.lang === 'fr' ? phen : phen.toLowerCase(), level: c.t(`level_${level}`) }) : c.t('warning', { level: c.t(`level_${level}`) });
    right = `<button class="pastille" data-go="alerts" style="background:${col};color:${c.P.sur};font-size:${c.wide ? 17 : 14}px">${glyph('danger', 16, c.P.sur, 2.4)}${words}</button>`;
  } else {
    const read = c.data?.read_utc;
    right = num(read) ? `<span class="maj">${c.t('updated', { t: c.hm(read) })}</span>` : '';
  }
  const at = c.config._at, g = at ? savedIcon(at) : 'repere', col = at ? c.P.accent : c.P.t3;
  if (!c.atMenuOn) return { name: `<span class="lieu" style="font-size:${fs}px">${glyph(g, fs, col)}<span>${name}</span></span>`, right };
  return { name: `<button class="lieu choix" data-at-menu aria-expanded="${!!c.atMenuOpen}" aria-label="${c.t('at_menu')}" title="${c.t('at_menu')}" style="font-size:${fs}px">` +
    `${glyph(g, fs, col)}<span>${name}</span>${glyph('chevron', Math.round(fs * 0.8), c.P.t3, 2.4)}</button>`, right };
}
const placeName = (title) => (typeof title === 'string' ? title.replace(/^Vigie\s+/i, '') || title : 'Vigie');

// `iconsOnly`: the names do not fit (six pages on a phone, measured in `_render`): the icons, the name of each in its title;
// 'names': the names without their icons (a wide card whose names do not fit beside their icons).
function nav(c, pages, current, iconsOnly = false) {
  const fs = c.wide ? 15 : 13, h = c.wide ? 38 : 30;
  return `<div class="nav" role="tablist">` + pages.map((p) => {
    const on = p === current, name = c.t(`page_${p}`);
    if (iconsOnly === true) return `<button role="tab" aria-selected="${on}" aria-label="${esc(name)}" title="${esc(name)}" data-go="${p}" class="${on ? 'actif' : ''}" style="height:${h}px">${glyph(PAGE_GLYPH[p], fs + 5, on ? c.P.sur : c.P.t3, 2.2)}</button>`;
    return `<button role="tab" aria-selected="${on}" data-go="${p}" class="${on ? 'actif' : ''}" style="font-size:${fs}px;height:${h}px">${c.wide && iconsOnly !== 'names' ? glyph(PAGE_GLYPH[p], fs + 3, on ? c.P.sur : c.P.t3, 2.2) : ''}<span>${name}</span></button>`;
  }).join('') + `</div>`;
}

// The moment: icon, temperature in its colour of the ramp, the condition, the feeling and the wind.
function moment(c, m, scale = 1) {
  const k = c.k * scale, ic = Math.round((c.wide ? 128 : 84) * k), ts = Math.round((c.wide ? 124 : 76) * k);
  const l1 = Math.max(17, Math.round((c.wide ? 27 : 20) * k)), l2 = Math.max(13, Math.round((c.wide ? 19 : 15) * k));
  const wind = num(m.wind) ? `<span class="vent" style="font-size:${l2}px">${num(m.deg) ? arrow(l2 + 3, m.deg, c.P.vent) : ''}<span><b style="color:${c.P.vent}">${c.fmt(m.wind)}</b>&nbsp;${esc(m.windUnit || 'km/h')}${num(m.gust) ? ` · ${c.t('gusts')}&nbsp;<b style="color:${c.P.vent}">${c.fmt(m.gust)}</b>` : ''}</span></span>` : '';
  return `<div class="moment">${icon(c.P, m.kind, ic)}` +
    (num(m.temp) ? `<span class="temp" style="font-size:${ts}px;color:${tempColour(c.P, m.temp)}">${c.fmt(m.temp)}°</span>` : '') +
    `<div class="txt">${m.label ? `<span class="l1" style="font-size:${l1}px">${esc(m.label)}</span>` : ''}` +
    (num(m.feels) ? `<span class="t2" style="font-size:${l2}px">${c.t('feels', { t: tempSpan(c, m.feels) })}</span>` : '') + wind + `</div></div>`;
}
function momentOfPoint(c) {
  const cur = c.point?.current || {};
  const hourly = currentHours(c);
  const coords = c.point?.coordinates;
  let isDay = hourly.length && typeof hourly[0].is_day === 'boolean' ? hourly[0].is_day : null;
  if (isDay === null && num(coords?.lat) && num(coords?.lon)) isDay = sunUp(coords.lat, coords.lon, c.now);
  const kind = atNight(wmoKind(cur.weather_code), isDay);
  let label = WMO[c.lang]?.[cur.weather_code] ?? null;
  if (isDay === false && cur.weather_code === 0) label = c.lang === 'fr' ? 'Nuit claire' : 'Clear night';
  return { kind, temp: cur.temp_c, feels: cur.feels_like_c, label, wind: cur.wind_kmh, gust: cur.gust_kmh, deg: cur.wind_deg };
}
// The hours of the answer from the current hour (API ADR 0040); none when the instance does not give them.
function currentHours(c) {
  const hours = c.point?.hourly;
  if (!Array.isArray(hours)) return [];
  const from = c.now - (c.now % 3600);
  return hours.filter((h) => h && num(h.time_utc) && h.time_utc >= from);
}

// The rain of the next hour by the nowcast of the place (PIAF in France: 5-minute rates, or 15-minute amounts): the minutes
// to the first rain, 0 when it rains now, -1 for none in the hour, null without a nowcast. The home page and the sentence of
// the Details page both read it, so that they never say two different things about the hour.
// The steps start at `rain_nowcast.start_utc`: a step already over is skipped (with Open-Meteo the first one always is) and the
// minutes count from now. An answer without it (an older API) counts from its first step.
// Whether the nowcast covers only the next half hour (`horizon_minutes` 30: Météo-France's radar extended by Vigie in
// Martinique and Guadeloupe), which says nothing of the rain after it; an older API without the field covers the hour.
const halfHour = (rn) => num(rn?.horizon_minutes) && rn.horizon_minutes < 60;
// Whether it rains now as the radar measured it (`rain_nowcast.wet_now` from the `radar`, ADR 0082 of the API), while its image is
// at most 20 minutes old: it says the step of now, which in the forecast is a forecast made a quarter of an hour before; null when
// the radar was not read (the forecast's steps say it all).
const MEASURED_FOR_S = 1200;
function measuredNow(c) {
  const rn = c.point?.rain_nowcast;
  if (rn?.wet_now_source !== 'radar' || typeof rn.wet_now !== 'boolean' || !num(rn.radar_utc)) return null;
  return c.now - rn.radar_utc <= MEASURED_FOR_S ? rn.wet_now : null;
}
function nowcastFirst(c) {
  const rn = c.point?.rain_nowcast;
  const rates = Array.isArray(rn?.rate_5m_mm_h) && rn.rate_5m_mm_h.length && rn.rate_5m_mm_h.every(num) ? rn.rate_5m_mm_h : null;
  const steps = Array.isArray(rn?.mm_per_step) && rn.mm_per_step.length && rn.mm_per_step.every(num) ? rn.mm_per_step : null;
  const series = rates || steps;
  const measured = measuredNow(c);
  if (measured === true) return 0;
  if (!series) return null;
  const minutes = rates ? 5 : rn.interval_minutes || 15;
  const start = num(rn.start_utc) ? rn.start_utc : null;
  for (let i = 0; i < series.length; i++) {
    if (!(series[i] > 0)) continue;
    if (start === null) return i * minutes;
    const from = start + i * minutes * 60;
    if (from + minutes * 60 <= c.now) continue;
    // The radar measured no rain now: the step of now is not rain, whatever the forecast said; the rain to come is after it.
    if (measured === false && from <= c.now) continue;
    return Math.max(0, Math.ceil((from - c.now) / 60));
  }
  return -1;
}

function warningPill(c, fs, g, inline) {
  const w = c.data?.warnings;
  const groups = warningGroups(c);
  const go = lieuOn(c) ? ' data-go="alerts"' : '';
  if (!groups.length) {
    const unknown = !w || !w.max_level || w.max_level === 'unknown';
    const words = unknown ? (w?.note ? c.t('no_coverage') : c.t('warnings_unknown')) : c.t('no_warning');
    return `<button class="puce"${go} style="font-size:${fs}px;background:transparent;border-color:${c.P.filet}">${glyph(unknown ? 'info' : 'ok', g, unknown ? c.P.t3 : c.P.vert, 2.2)}<span class="tx">${words}</span></button>`;
  }
  const top = groups[0], col = c.P[LEVEL_COLOUR[top.level]];
  const more = groups.length > 1 ? ` <span class="plus" style="background:${alpha(col, 0.25)};color:${col}">+${groups.length - 1}</span>` : '';
  const when = top.onset !== null && top.onset > c.now ? c.t('from', { t: c.hm(top.onset) }) : top.expires !== null && !top.open ? c.t('until', { t: c.hm(top.expires) }) : '';
  const det = when ? (inline ? ` <span class="det" style="font-size:${fs - 1}px">· ${when}</span>` : `<small>${when}</small>`) : '';
  return `<button class="puce"${go} style="font-size:${fs}px;background:${alpha(col, 0.2)};border-color:${alpha(col, 0.65)}">${glyph(PHENOMENON_GLYPH[top.phenomenon] || 'danger', g, col, 2.2)}<span class="tx">${esc(PHENOMENON[c.lang][top.phenomenon] || top.phenomenon)} · ${c.t(`level_${top.level}`).toLowerCase()}${more}${det}</span></button>`;
}

function days(c, list, n, o = {}) {
  const fs = Math.round((c.wide ? 18 : 14) * Math.min(c.k, 1.05)), ic = Math.round((c.wide ? 48 : 34) * Math.min(c.k, 1.05));
  const items = list.slice(0, n);
  if (!items.length) return '';
  return `<div class="jours" style="grid-template-columns:repeat(${items.length},1fr)">` + items.map((d, i) =>
    `<div class="jour${i === 0 ? ' auj' : ''}"><span class="n" style="font-size:${fs}px">${esc(d.name)}</span>${icon(c.P, d.kind, ic)}` +
    `<span style="font-size:${fs + 2}px"><span class="mx" style="color:${tempColour(c.P, d.max)}">${c.fmt(d.max)}°</span> <span class="mn" style="font-size:${fs}px">${c.fmt(d.min)}°</span></span>` +
    (o.noRain ? '' : num(d.mm) ? (d.mm >= 0.5 ? `<span class="gel" style="background:${rainColour(c.P, d.mm / 6)};color:${c.P.sur}">${c.fmt(d.mm)}&nbsp;mm</span>` : `<span class="gel" style="color:${c.P.t3}">${c.t('dry')}</span>`) : '') +
    `</div>`).join('') + `</div>`;
}

// ----------------------------------------------------------------------------------------------------------------- season
// Avalanches, drought, pollen and forest fires: a line only when there is something to say (thresholds below). The strongest
// line is a pill of the home page ("+n" for the others) that opens Alerts, where each one has its block.
const SEASON = { droughtFrom: 'alerte', fireFrom: 2, pollenFrom: 1 }; // pollen: the rule of the site, in grains per m³
const DROUGHT_RANK = { vigilance: 1, alerte: 2, alerte_renforcee: 3, crise: 4 };
// The colours of the site for these native levels (none of them is an official warning level of Vigie).
const DROUGHT_TONE = { vigilance: 'jaune', alerte: 'orange', alerte_renforcee: 'orange', crise: 'rouge' };
const avalancheTone = (l) => (l <= 1 ? 'vert' : l === 2 ? 'jaune' : l === 3 ? 'orange' : 'rouge');
const fireTone = (l) => (l <= 1 ? 'vert' : l === 2 ? 'jaune' : l === 3 ? 'orange' : 'rouge');
const TONE_RANK = { neutre: 0, vert: 0, jaune: 1, orange: 2, rouge: 3 };
const POLLEN_SPECIES = ['alder', 'birch', 'grass', 'mugwort', 'olive', 'ragweed'];
// The official index of Atmo France (metropolitan France and Corsica, ADR 0058 of the API): six levels, the colours of the site.
const pollenTone = (l) => (l <= 2 ? 'vert' : l === 3 ? 'jaune' : l === 4 ? 'orange' : 'rouge');
// Météo-France's seven classes of the standardized soil index, driest first: the colour, and the return period of the class.
const SOIL = [
  ['extremely_dry', 'rouge', 0], ['very_dry', 'orange', 1], ['moderately_dry', 'jaune', 2], ['normal', 'neutre', -1],
  ['moderately_wet', 'pluieFaible', 2], ['very_wet', 'pluie', 1], ['extremely_wet', 'pluieForte', 0],
];
const AVALANCHE_ISSUER = { meteofrance_bra: 'Météo-France', slf_avalanche: 'SLF', euregio_avalanche: 'Avalanche.report' };
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const httpUrl = (u) => typeof u === 'string' && /^https?:\/\//.test(u);

// "demain", "après-demain", a day name, or nothing for today; then the hour when asked.
function dayWord(c, ts, withHour) {
  const d = Math.round((Date.parse(`${c.dayKey(ts)}T00:00:00Z`) - Date.parse(`${c.dayKey(c.now)}T00:00:00Z`)) / 86400000);
  const day = d === 0 ? '' : d === 1 ? c.t('tomorrow') : d === 2 ? c.t('day_after') : c.dayName(c.dayKey(ts)).toLowerCase();
  return [day, withHour ? c.hm(ts) : ''].filter(Boolean).join(' ');
}
const dateWord = (c, iso) => {
  const v = Date.parse(iso);
  return Number.isFinite(v) ? new Intl.DateTimeFormat(c.lang, { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(v)) : '';
};

// The index of Atmo France from today: its days, the highest, and the taxa of that day above "very low", the highest first.
function pollenOfficial(c) {
  const pi = c.data?.pollen_index;
  if (!pi || pi.status !== 'available' || !Array.isArray(pi.days)) return null;
  const today = c.dayKey(c.now);
  const days = pi.days.filter((d) => d && typeof d.date === 'string' && d.date >= today && num(d.level) && d.level >= 1 && d.level <= 6).slice(0, 3);
  if (!days.length) return null;
  const top = days.reduce((a, d) => (d.level > a.level ? d : a), days[0]);
  const taxa = Object.entries(top.taxa || {}).filter(([s, v]) => POLLEN_SPECIES.includes(s) && num(v?.level) && v.level >= 2 && v.level <= 6)
    .sort((a, b) => b[1].level - a[1].level);
  return { pi, days, top, taxa };
}
// The species whose peak reaches the threshold over the days from today, the highest first.
function pollenPeaks(c, p) {
  const today = c.dayKey(c.now);
  const days = Array.isArray(p?.daily) ? p.daily.filter((d) => d && typeof d.date === 'string' && d.date >= today) : [];
  const out = [];
  for (const s of POLLEN_SPECIES) {
    const peak = Math.max(0, ...days.map((d) => d[`${s}_max_grains_m3`]).filter(num), num(p?.current?.[`${s}_grains_m3`]) ? p.current[`${s}_grains_m3`] : 0);
    if (peak >= SEASON.pollenFrom) out.push({ s, peak });
  }
  return { days: days.slice(0, 4), peaks: out.sort((a, b) => b.peak - a.peak) };
}

// The gases of the stranded sargassum (API ADR 0060, Madininair, Martinique): the bulletin of the day before noon there, its sites
// grouped by commune (the distance is the commune centre's), the highest H2S level of each commune and its site that measured the
// most. Madininair's five levels: 1-2 green, 3 yellow, 4 orange, 5 red.
const SARG_NEAR_KM = 10;  // the communes said in the season: within this distance of the place
const SARG_FROM = 3;      // and only from "medium"
const sargTone = (l) => (l <= 2 ? 'vert' : l === 3 ? 'jaune' : l === 4 ? 'orange' : 'rouge');
const sargColour = (c, l) => (l === 1 ? alpha(c.P.vert, 0.55) : c.P[sargTone(l)]);
const sargLevel = (g) => (num(g?.level) && g.level >= 1 && g.level <= 5 ? g.level : null);
function sargPpm(c, g) {
  if (typeof g?.shown === 'string' && g.shown.startsWith('<') && Number.isFinite(Number(g.shown.slice(1)))) return `&lt;&nbsp;${c.fmt(Number(g.shown.slice(1)), 2)}`;
  return num(g?.ppm) ? c.fmt(g.ppm, g.ppm < 1 ? 2 : 1) : '';
}
const sargPlace = (s) => esc(String(s.name).split(' - ')[0]);
function sargassum(c) {
  const g = c.data?.sargassum_gases;
  if (!g || g.status !== 'available' || !Array.isArray(g.sites) || !g.sites.length) return null;
  const byCommune = new Map();
  for (const s of g.sites) {
    if (!s || typeof s.name !== 'string') continue;
    const k = s.commune?.code || s.commune?.name || s.name;
    if (!byCommune.has(k)) byCommune.set(k, { name: s.commune?.name || '', km: num(s.commune?.distance_km) ? s.commune.distance_km : null, sites: [] });
    byCommune.get(k).sites.push(s);
  }
  const communes = [...byCommune.values()].map((x) => {
    const levels = x.sites.map((s) => sargLevel(s.h2s)).filter(num);
    const peak = x.sites.reduce((a, s) => (num(s.h2s?.ppm) && (!a || s.h2s.ppm > a.h2s.ppm) ? s : a), null);
    return { ...x, top: levels.length ? Math.max(...levels) : null, peak };
  }).sort((a, b) => (a.km ?? 999) - (b.km ?? 999));
  const near = communes.filter((x) => x.km !== null && x.km <= SARG_NEAR_KM);
  const nearTop = Math.max(0, ...near.map((x) => x.top || 0));
  const when = Date.parse(`${g.date}T12:00:00-04:00`);
  const day = Number.isFinite(when) ? new Intl.DateTimeFormat(c.lang, { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'America/Martinique' }).format(new Date(when)) : '';
  return { g, communes, near, nearTop, day };
}
// Madininair's scale of five, the level of the place full.
function sargScale(c, level, w) {
  const gap = 4, n = 5, cw = (w - gap * (n - 1)) / n, h = 10, words = c.t('sarg_word');
  let s = `<svg width="${w}" height="${h + 16}" viewBox="0 0 ${w} ${h + 16}" style="display:block;margin-top:6px" aria-hidden="true">`;
  for (let i = 1; i <= n; i++) s += `<rect x="${r1((i - 1) * (cw + gap))}" y="1" width="${r1(cw)}" height="${h}" rx="${h / 2}" fill="${sargColour(c, i)}" opacity="${i === level ? 1 : 0.22}"/>`;
  const label = (x, a, t) => `<text x="${r1(x)}" y="${h + 14}" font-size="11" font-weight="700" fill="${c.P.t3}" text-anchor="${a}">${t}</text>`;
  return s + label(0, 'start', words[1]) + label(w / 2, 'middle', words[3]) + label(w, 'end', words[5]) + '</svg>';
}
const sargDot = (c, l) => `<i style="display:inline-block;width:10px;height:10px;border-radius:5px;flex:none;background:${num(l) ? sargColour(c, l) : c.P.creux}"></i>`;
// The line of the season (sketch A): from "medium" in a commune within 10 km, the nearest communes and their sensors.
function sargassumItem(c) {
  const d = sargassum(c);
  if (!d || d.nearTop < SARG_FROM) return null;
  const words = c.t('sarg_word'), w = words[d.nearTop];
  const rows = d.near.slice(0, 4).map((x) => {
    const hit = x.sites.filter((s) => (sargLevel(s.h2s) || 0) >= SARG_FROM).length;
    return {
      tone: x.top >= SARG_FROM ? sargTone(x.top) : 'vert', a: esc(x.name),
      b: x.top >= SARG_FROM ? c.t(hit > 1 ? 'sarg_sensors' : 'sarg_sensor', { h: hit, n: x.sites.length, w: words[x.top] }) : (num(x.top) ? words[x.top] : ''),
      c: x.peak && sargPpm(c, x.peak.h2s) ? `${sargPpm(c, x.peak.h2s)}&nbsp;ppm` : '',
    };
  });
  return {
    id: 'sargassum', tone: sargTone(d.nearTop), glyph: 'vagues', name: c.t('sarg'), word: `H2S ${w}`, pill: c.t('sarg_pill', { w }),
    det: d.near[0] ? esc(d.near[0].name) : '', sarg: d.nearTop, lines: [d.day ? c.t('sarg_line', { d: d.day }) : ''], rows,
    note: c.t('sarg_note'), attribution: d.g.attribution,
  };
}

// ---------------------------------------------------------------------------------------------------------------- the eclipse
// The next solar eclipse seen from the place (API ADR 0061; sketches A and C chosen on 2026-11-29), read by the integration every
// 3 hours (`eclipse`: NASA's eclipse, what the place sees of it, the frame of its maximum, the clouds). A: a line of the season
// the month before. C: an "Eclipse" view of the Place page until it is over, the Sun drawn at the maximum. The clouds of the
// maximum as the website says them (vigie-web's EclipseClouds): a bar for the same hours of the ten past years, one for the 51
// scenarios of the ECMWF ensemble (within about 14 days, dashed before), clear (25 % or less), in between, cloudy (75 % or
// more); within 48 hours the hourly forecast's cover too. No single "chance" is made up.
const ECLIPSE_SEASON_S = 30 * 86400;   // the line of the season: the month before
const ECLIPSE_ENSEMBLE_S = 14 * 86400; // how far the ensemble forecast reaches
const eclOdds = (o) => (o && num(o.clear_share) && num(o.cloudy_share) && num(o.samples) && o.samples > 0 ? o : null);
function eclipse(c) {
  const e = c.data?.eclipse, h = e?.here;
  if (!e || !h || h.visible !== true || !num(e.greatest_utc) || typeof e.id !== 'string') return null;
  const end = num(e.end_utc) ? e.end_utc : e.greatest_utc + 3 * 3600;
  if (end <= c.now) return null;
  const contacts = (Array.isArray(h.contacts) ? h.contacts : []).filter((x) => x && num(x.time_utc));
  const at = (n) => contacts.find((x) => x.name === n) || null;
  const max = at('maximum'), kind = ['total', 'annular', 'partial'].includes(h.kind) ? h.kind : 'partial';
  return { e, h, kind, max, peak: max ? max.time_utc : e.greatest_utc, begin: at('partial_begin'), finish: at('partial_end'),
    past: eclOdds(h.clouds_past_years), ens: eclOdds(h.clouds_ensemble), cover: num(h.clouds?.cloud_cover_pct) ? h.clouds.cloud_cover_pct : null };
}
const eclPct = (c, share) => `${c.fmt(share * 100)}&nbsp;%`;
// The clocks of the place on the day of the eclipse, months away (summer time may have started or ended since): the offset the
// integration gives (`utc_offset_s`, from Home Assistant's time zone when it is the place's); without it, UTC, said.
const eclOffset = (x) => (num(x.e.utc_offset_s) ? x.e.utc_offset_s : 0);
const eclDate = (x, ts) => new Date((ts + eclOffset(x)) * 1000); // read with the getUTC* methods
function eclHm(c, x, ts) {
  const d = eclDate(x, ts), h = d.getUTCHours(), m = d.getUTCMinutes();
  const s = c.lang === 'fr' ? (m ? `${h}&nbsp;h&nbsp;${pad2(m)}` : `${h}&nbsp;h`) : `${pad2(h)}:${pad2(m)}`;
  return num(x.e.utc_offset_s) ? s : `${s}&nbsp;UTC`;
}
// "aujourd'hui", "demain", else "lundi 2 août" (with the year when asked, or when it is not this year's).
function eclDay(c, x, ts, year = false) {
  const key = (v) => eclDate(x, v).toISOString().slice(0, 10);
  const d = Math.round((Date.parse(`${key(ts)}T00:00:00Z`) - Date.parse(`${key(c.now)}T00:00:00Z`)) / 86400000);
  if (d === 0) return c.t('ecl_today');
  if (d === 1) return c.t('ecl_tomorrow');
  const other = eclDate(x, ts).getUTCFullYear() !== eclDate(x, c.now).getUTCFullYear();
  return new Intl.DateTimeFormat(c.lang, { weekday: 'long', day: 'numeric', month: 'long', ...(year || other ? { year: 'numeric' } : {}), timeZone: 'UTC' }).format(eclDate(x, ts));
}
const eclDuration = (s) => (s >= 60 ? `${Math.floor(s / 60)}&nbsp;min&nbsp;${pad2(Math.round(s % 60))}&nbsp;s` : `${Math.round(s)}&nbsp;s`);
// What the place sees, in one line: the share hidden at the maximum and when, from when to when, the Sun's height then.
function eclLine(c, x) {
  const h = x.h, parts = [];
  if (num(h.obscuration)) parts.push(`<b style="color:${c.P.texte}">${c.t('ecl_hidden', { p: eclPct(c, h.obscuration), t: eclHm(c, x, x.peak) })}</b>`);
  if (x.begin && x.finish) parts.push(c.t('ecl_span', { a: eclHm(c, x, x.begin.time_utc), b: eclHm(c, x, x.finish.time_utc) }));
  if (x.max?.sun_up && num(x.max.sun_altitude_deg)) parts.push(c.t('ecl_sun_at', { a: c.fmt(x.max.sun_altitude_deg) }));
  return parts.join(' · ');
}
function eclBar(c, o) {
  const P = c.P, clear = clamp(o.clear_share, 0, 1), cloudy = clamp(o.cloudy_share, 0, 1 - clear), between = 1 - clear - cloudy;
  const part = (share, col) => (share > 0 ? `<span style="width:${r1(share * 100)}%;background:${col}"></span>` : '');
  return `<div class="ebar">${part(clear, P.cielDegage)}${part(between, P.cielEntre)}${part(cloudy, P.cielCouvert)}</div>`;
}
const eclRow = (left, right, inner) => `<div class="erow"><div class="lig" style="font-size:13px;margin:0"><span class="t2">${left}</span><b style="margin-left:auto;white-space:nowrap">${right}</b></div>${inner}</div>`;
// The clouds of the maximum (sketch B of the website): the past years, the ensemble (dashed until it reaches the eclipse), the hour.
function eclClouds(c, x) {
  const P = c.P, rows = [];
  if (x.cover !== null) rows.push(eclRow(c.t('ecl_hourly'), c.t('ecl_cover', { p: `${c.fmt(x.cover)}&nbsp;%` }), ''));
  if (x.past) rows.push(eclRow(c.t('ecl_past', { y: esc(x.past.years || '') }), c.t('ecl_past_clear', { p: eclPct(c, x.past.clear_share) }), eclBar(c, x.past)));
  const later = !x.ens && x.peak - c.now > ECLIPSE_ENSEMBLE_S;
  if (x.ens) {
    const n = x.ens.samples;
    rows.push(eclRow(c.t('ecl_ens', { n }), c.t('ecl_ens_clear', { k: Math.round(x.ens.clear_share * n), n }), eclBar(c, x.ens)));
  } else if (later) {
    const from = new Intl.DateTimeFormat(c.lang, { day: 'numeric', month: 'long', timeZone: 'UTC' }).format(eclDate(x, x.peak - ECLIPSE_ENSEMBLE_S));
    rows.push(eclRow(c.t('ecl_ens_later'), `<span class="t3" style="font-weight:500">${c.t('ecl_from', { d: from })}</span>`, `<div class="ebar" style="border:1px dashed ${P.t4};box-sizing:border-box"></div>`));
  }
  if (!rows.length) return '';
  const key = (col, w) => `<span><i style="background:${col}"></i>${c.t(w)}</span>`;
  const legend = x.past || x.ens ? `<div class="eleg">${key(P.cielDegage, 'ecl_clear')}${key(P.cielEntre, 'ecl_between')}${key(P.cielCouvert, 'ecl_cloudy')}</div>` : '';
  const note = later ? c.t('ecl_later') : x.ens && x.cover === null ? c.t('ecl_uncertain') : '';
  return `<div class="eclouds"><div class="st"><b>${c.t('ecl_clouds')}</b></div>${rows.join('')}${legend}${note ? `<div class="note">${note}</div>` : ''}</div>`;
}
// The line of the season (sketch A): the month before, neutral (an eclipse is not a danger).
function eclipseItem(c) {
  const x = eclipse(c);
  if (!x || x.peak - c.now > ECLIPSE_SEASON_S) return null;
  const k = c.t('ecl_kind')[x.kind], day = eclDay(c, x, x.peak);
  const pill = x.kind === 'partial' && num(x.h.obscuration) ? c.t('ecl_pill', { d: day, p: eclPct(c, x.h.obscuration) }) : c.t('ecl_pill_central', { k, K: cap(k), d: day });
  const det = x.cover !== null ? c.t('ecl_cover', { p: `${c.fmt(x.cover)}&nbsp;%` })
    : x.ens ? c.t('ecl_ens_clear', { k: Math.round(x.ens.clear_share * x.ens.samples), n: x.ens.samples })
      : x.past ? c.t('ecl_past_clear', { p: eclPct(c, x.past.clear_share) }) : '';
  return {
    id: 'eclipse', tone: 'neutre', glyph: 'eclipse', name: c.t('ecl'), word: day, pill, det, lines: [eclLine(c, x)], ecl: x,
    note: c.t('ecl_safety'), attribution: x.e.attribution,
  };
}
// The Sun at the maximum as the place sees it (the frame of the API: the Sun's radius 1, east to the left, north up, turned so
// that the zenith is up), the Moon in the colour of the card.
function eclDisc(c, x, size) {
  const f = x.h.frame_max, P = c.P, m = size / 2, r = m / 1.12;
  if (!f || !num(f.moon_east) || !num(f.moon_north) || !num(f.moon_radius)) return '';
  const id = `es${String(x.e.id).replace(/\D/g, '')}`, turn = num(f.zenith_angle_deg) ? -f.zenith_angle_deg : 0;
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" style="flex:none" aria-hidden="true"><defs><clipPath id="${id}"><circle cx="${m}" cy="${m}" r="${r1(r)}"/></clipPath></defs>` +
    `<g transform="rotate(${r1(turn)} ${m} ${m})"><circle cx="${m}" cy="${m}" r="${r1(r)}" fill="${P.icon.soleil}"/>` +
    `<circle cx="${r1(m - f.moon_east * r)}" cy="${r1(m - f.moon_north * r)}" r="${r1(f.moon_radius * r)}" fill="${P.sur}" clip-path="url(#${id})"/></g></svg>`;
}
// The Eclipse view of the Place page (sketch C): the Sun at the maximum, the day, what the place sees, the three times, the clouds.
function eclipseView(c, chips) {
  const x = eclipse(c);
  if (!x) return '';
  const P = c.P, h = x.h, k = c.t('ecl_kind')[x.kind], K = cap(k), disc = eclDisc(c, x, c.W < 340 ? 84 : 104);
  let sub = '';
  if (x.kind === 'total' && num(h.central_duration_s)) sub = c.t('ecl_total_for', { d: eclDuration(h.central_duration_s) });
  else if (x.kind === 'annular' && num(h.central_duration_s)) sub = c.t('ecl_annular_for', { d: eclDuration(h.central_duration_s) });
  else if (num(h.obscuration)) sub = c.t('ecl_here_hidden', { p: `<b style="color:${P.texte}">${eclPct(c, h.obscuration)}</b>` });
  const other = c.t('ecl_kind')[x.e.kind];
  const wider = x.kind === 'partial' && x.e.kind !== 'partial' && other ? c.t('ecl_elsewhere', { k: cap(other) }) : '';
  const head = `<div class="ehead">${disc}<div class="eh-t"><b>${cap(eclDay(c, x, x.peak, true))}</b>` +
    `<span class="t2">${c.t('ecl_here', { k, K })}${sub ? ` · ${sub}` : ''}</span>${wider ? `<span class="t3" style="font-size:12px">${wider}</span>` : ''}</div></div>`;
  const rise = num(h.sunrise_utc) ? { t: h.sunrise_utc, w: 'ecl_rise_short' } : null, set = num(h.sunset_utc) ? { t: h.sunset_utc, w: 'ecl_set_short' } : null;
  const col = (label, ct, edge, main) => {
    if (!ct && !edge) return '<div class="ecol"></div>';  // a time unknown: its column empty, with its words
    const time = ct ? eclHm(c, x, ct.time_utc) : eclHm(c, x, edge.t);
    const below = ct ? (ct.sun_up && num(ct.sun_altitude_deg) ? c.t('ecl_sun_at', { a: c.fmt(ct.sun_altitude_deg) }) : c.t('ecl_sun_down')) : edge ? c.t(edge.w) : '';
    return `<div class="ecol"><span class="k">${c.t(label)}</span><b style="font-size:${main ? 20 : 17}px">${time}</b><span class="t3">${below}</span></div>`;
  };
  const times = `<div class="ecols">${col('ecl_begin', x.begin, x.begin ? null : rise)}${col('ecl_max', x.max, null, true)}${col('ecl_end', x.finish, x.finish ? null : set)}</div>`;
  const edges = [rise && !x.begin ? c.t('ecl_rise', { t: eclHm(c, x, rise.t) }) : '', set && !x.finish ? c.t('ecl_set', { t: eclHm(c, x, set.t) }) : ''].filter(Boolean)
    .map((l) => `<div class="t2" style="font-size:13px">${l}</div>`).join('');
  return `<div class="pile" style="gap:12px">${chips}${head}${times}${edges}${eclClouds(c, x)}<div class="eprudence">${c.t('ecl_safety')}</div></div>` +
    foot(c, providers(x.e.attribution));
}

// The avalanche bulletin in force for the place (the massif of the position), or null: its level, words, end, issuer and problems.
function avalancheOf(c) {
  const av = c.point?.avalanche, until = isoTs(av?.valid_until);
  if (!(av && av.status === 'active' && num(av.max_danger_level) && av.max_danger_level >= 1 && av.max_danger_level <= 5 && (until === null || until > c.now))) return null;
  const l = av.max_danger_level;
  return { av, l, word: c.t('aval_word')[l], until, issuer: AVALANCHE_ISSUER[av.covered_by],
    problems: (Array.isArray(av.problem_types) ? av.problem_types : []).map((p) => TEXT[c.lang][`problem_${p}`]).filter(Boolean) };
}
// The line of the drought of VigiEau from the level `from` up (the season line: from "alert"; the Water & Soil tab: from "watch"), with
// the zones of that level or above, one per kind of water and level.
function droughtItem(c, from) {
  const dr = c.point?.drought;
  if (!(dr && dr.status === 'available' && DROUGHT_RANK[dr.max_level] >= DROUGHT_RANK[from])) return null;
  const seen = new Set();
  const zones = (Array.isArray(dr.zones) ? dr.zones : []).filter((z) => z && DROUGHT_RANK[z.level] >= DROUGHT_RANK[from] && TEXT.en[`water_${z.water_type}`])
    .filter((z) => { const k = `${z.water_type}|${z.level}`; if (seen.has(k)) return false; seen.add(k); return true; });
  const mixed = new Set(zones.map((z) => z.level)).size > 1;
  return {
    id: 'drought', tone: DROUGHT_TONE[dr.max_level], glyph: 'secheresse', name: c.t('drought'), word: c.t(`drought_${dr.max_level}`),
    pill: `${c.t('drought')} · ${c.t(`drought_${dr.max_level}`)}`, det: dr.restrictions_in_force === true ? c.t('restrictions') : '', attribution: dr.attribution,
    lines: [dr.restrictions_in_force === true ? c.t('restrictions_long') : ''], zones, level: dr.max_level, restrictions: dr.restrictions_in_force,
    rows: zones.slice(0, 3).map((z) => ({ tone: DROUGHT_TONE[z.level], a: c.t(`water_${z.water_type}`), b: mixed ? c.t(`drought_${z.level}`) : '',
      c: z.decree_valid_until ? c.t('until_date', { d: dateWord(c, z.decree_valid_until) }) : '' })),
    link: ['https://vigieau.gouv.fr', c.t('drought_link')],
  };
}
// The line of the soil moisture (SIM2): out of the season line while it is around the normal, unless `all` (the Water & Soil tab).
function soilItem(c, all) {
  const sm = c.data?.soil_moisture, k = SOIL.find((x) => x[0] === sm?.sswi_class);
  if (!(sm && sm.status === 'available' && k && (all || k[0] !== 'normal'))) return null;
  return {
    id: 'soil', tone: ['rouge', 'orange', 'jaune'].includes(k[1]) ? k[1] : 'neutre', glyph: 'secheresse', name: c.t('soil'),
    word: c.t('soil_class')[k[0]], pill: `${c.t('soil')} · ${c.t('soil_class')[k[0]].toLowerCase()}`, det: '', soil: k,
    note: c.t('soil_note'), attribution: sm.attribution,
  };
}

// The lines worth saying, the strongest first. Nothing is shown from an answer that is not there or not in season.
function seasonItems(c) {
  const pt = c.point || {}, out = [];
  const A = avalancheOf(c);
  if (A) {
    const { av, l, word, until, issuer, problems } = A;
    out.push({
      id: 'avalanche', tone: avalancheTone(l), glyph: 'montagne', name: c.t('aval'), word: `${l} · ${word}`,
      pill: c.t('aval_pill', { l, w: word }), det: av.region_name ? esc(av.region_name) : '', scale: l, attribution: av.attribution,
      lines: [[av.region_name ? c.t('aval_sector', { n: esc(av.region_name) }) : '', problems.length ? cap(problems.join(', ')) : ''].filter(Boolean).join(' · '),
        until !== null ? c.t('aval_until', { t: dayWord(c, until, true) }) : ''],
      note: av.covered_by === 'meteofrance_bra' ? c.t('aval_note') : '',
      link: httpUrl(av.bulletin_url) ? [av.bulletin_url, issuer ? c.t('aval_link', { issuer }) : c.t('bulletin_plain')] : null,
    });
  }
  const drought = droughtItem(c, SEASON.droughtFrom);
  if (drought) out.push(drought);
  const atmo = pollenOfficial(c);
  if (atmo && atmo.top.level >= 2) {
    const w = c.t('pollen_word')[atmo.top.level], lead = atmo.taxa[0] ? c.t(`species_${atmo.taxa[0][0]}`) : '';
    out.push({
      id: 'pollen', tone: pollenTone(atmo.top.level), glyph: 'fleur', name: c.t('pollen'), word: cap(w), pill: c.t('pollen_pill', { s: w }),
      det: lead, atmo, note: c.t('pollen_atmo_note', { n: esc(atmo.pi.commune?.name || ''), d: atmo.days.length }), attribution: atmo.pi.attribution,
    });
  }
  const pollens = pt.air_quality?.pollens;
  const pol = atmo ? { peaks: [] } : pollenPeaks(c, pollens); // where Atmo answers, its index says it, not CAMS
  if (pol.peaks.length) {
    const top = pol.peaks[0], name = c.t(`species_${top.s}`);
    out.push({
      id: 'pollen', tone: 'neutre', glyph: 'fleur', name: c.t('pollen'), word: cap(name), pill: c.t('pollen_pill', { s: name }),
      det: c.t('pollen_det', { p: c.fmt(top.peak, 1) }), pollen: { peaks: pol.peaks.slice(0, 3), days: pol.days }, note: c.t('pollen_note'),
      attribution: pollens.attribution,
    });
  }
  const soil = soilItem(c, false);
  if (soil) out.push(soil);
  const ff = c.data?.forest_fire;
  if (ff && ff.status === 'available') {
    // day1 and day2 are the two days after the publication; a day already past is left out.
    const pub = isoTs(ff.reference_time), today = c.dayKey(c.now);
    const days = [ff.day1, ff.day2].map((d, i) => (d && num(d.level) && d.level >= 1 && d.level <= 4 ? { level: d.level, ts: pub !== null ? pub + (i + 1) * 86400 : null } : null))
      .filter((d) => d && (d.ts === null || c.dayKey(d.ts) >= today));
    const top = days.reduce((a, d) => (d.level > (a?.level || 0) ? d : a), null);
    if (top && top.level >= SEASON.fireFrom) {
      out.push({
        id: 'fire', tone: fireTone(top.level), glyph: 'flamme', name: c.t('fire'), word: c.t('fire_word')[top.level],
        pill: c.t('fire_pill', { w: c.t('fire_word')[top.level] }), det: top.ts !== null ? dayWord(c, top.ts, false) : '', fire: days,
        lines: [ff.department?.name ? c.t('dept', { n: esc(ff.department.name) }) : ''], note: c.t('fire_note'), attribution: ff.attribution,
      });
    }
  }
  const sarg = sargassumItem(c);
  if (sarg) out.push(sarg);
  const ecl = eclipseItem(c);
  if (ecl) out.push(ecl);
  return out.sort((a, b) => TONE_RANK[b.tone] - TONE_RANK[a.tone]);
}

const toneColour = (c, tone) => (tone === 'neutre' ? c.P.t2 : c.P[tone]);
// The home page: the strongest line, "+n" for the others; it opens Alerts. On a phone the detail goes when "+n" is there.
function seasonPill(c, fs, g, inline, pad = '') {
  const items = seasonItems(c);
  if (!items.length) return '';
  const it = items[0], col = toneColour(c, it.tone), neutral = it.tone === 'neutre', more = items.length - 1;
  const plus = more ? ` <span class="plus" style="background:${alpha(neutral ? c.P.t3 : col, 0.25)};color:${col}">+${more}</span>` : '';
  const det = it.det && !(more && inline) ? (inline ? ` <span class="det" style="font-size:${fs - 1}px">· ${it.det}</span>` : `<small>${it.det}</small>`) : '';
  const go = lieuOn(c) ? ' data-go="alerts"' : '';
  const bg = neutral ? 'transparent' : alpha(col, 0.2), bd = neutral ? c.P.filet : alpha(col, 0.65);
  return `<button class="puce"${go} style="font-size:${fs}px;${pad ? `padding:${pad};` : ''}background:${bg};border-color:${bd}">${glyph(it.glyph, g, col, 2.2)}<span class="tx">${it.pill}${plus}${det}</span></button>`;
}

function dangerScale(c, level, w) {
  const gap = 4, n = 5, cw = (w - gap * (n - 1)) / n, h = 10;
  let s = `<svg width="${w}" height="${h + 2}" viewBox="0 0 ${w} ${h + 2}" style="margin-top:6px" aria-hidden="true">`;
  for (let i = 1; i <= n; i++) s += `<rect x="${r1((i - 1) * (cw + gap))}" y="1" width="${r1(cw)}" height="${h}" rx="${h / 2}" fill="${c.P[avalancheTone(i)]}" opacity="${i === level ? 1 : 0.22}"/>`;
  return s + '</svg>';
}
// The peaks of the day per species, in a neutral colour: the model gives no health threshold and none is made up here.
function pollenDays(c, p, w) {
  if (!p.days.length) return '';
  const top = Math.max(...p.peaks.map((x) => x.peak)), nameW = c.wide ? 110 : 92, cw = (w - nameW) / p.days.length, fs = 12, bh = 22;
  const h = 18 + p.peaks.length * (bh + 18);
  let s = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="margin-top:6px" aria-hidden="true">`;
  p.days.forEach((d, i) => { s += `<text x="${r1(nameW + i * cw + cw / 2)}" y="12" font-size="${fs}" font-weight="700" fill="${i === 0 && d.date === c.dayKey(c.now) ? c.P.accent : c.P.t3}" text-anchor="middle">${c.dayName(d.date)}</text>`; });
  p.peaks.forEach((x, j) => {
    const y0 = 22 + j * (bh + 18);
    s += `<text x="0" y="${y0 + bh - 4}" font-size="${fs + 1}" font-weight="700" fill="${c.P.texte}">${cap(c.t(`species_${x.s}`))}</text>`;
    p.days.forEach((d, i) => {
      const v = d[`${x.s}_max_grains_m3`], bw = Math.min(cw - 14, 34), cx = nameW + i * cw + cw / 2;
      if (!num(v)) return;
      const on = v >= SEASON.pollenFrom, hh = on ? Math.max(3, (v / top) * bh) : 2;
      s += `<rect x="${r1(cx - bw / 2)}" y="${r1(y0 + bh - hh)}" width="${r1(bw)}" height="${r1(hh)}" rx="3" fill="${c.P.t3}" opacity="${on ? 0.85 : 0.3}"/>` +
        `<text x="${r1(cx)}" y="${y0 + bh + 13}" font-size="${fs - 1}" font-weight="700" fill="${c.P.t3}" text-anchor="middle">${c.fmt(v, 1)}</text>`;
    });
  });
  return s + '</svg>';
}
// Six boxes of the index, the level of the day full; then the level of each day and the taxa of the highest.
function pollenScale(c, level, w) {
  const gap = 4, n = 6, cw = (w - gap * (n - 1)) / n, h = 10;
  let s = `<svg width="${w}" height="${h + 2}" viewBox="0 0 ${w} ${h + 2}" style="margin-top:6px" aria-hidden="true">`;
  for (let i = 1; i <= n; i++) s += `<rect x="${r1((i - 1) * (cw + gap))}" y="1" width="${r1(cw)}" height="${h}" rx="${h / 2}" fill="${c.P[pollenTone(i)]}" opacity="${i === level ? 1 : 0.22}"/>`;
  return s + '</svg>';
}
function pollenAtmo(c, o, w) {
  let s = pollenScale(c, o.top.level, Math.min(w, 300)) + `<div class="chips" style="margin-top:8px">` + o.days.map((d) => {
    const col = c.P[pollenTone(d.level)], when = dayWord(c, Date.parse(`${d.date}T12:00:00Z`) / 1000 - c.offset, false) || c.t('today');
    return `<span class="chip" style="font-size:13px;border-color:${alpha(col, 0.65)};background:${alpha(col, 0.16)}">${cap(when)}${c.lang === 'fr' ? '&nbsp;: ' : ': '}<b>${c.t('pollen_word')[d.level]}</b></span>`;
  }).join('') + `</div>`;
  if (o.taxa.length) s += `<div class="t2" style="font-size:13px;margin-top:6px">${cap(o.taxa.slice(0, 3).map(([k, v]) => `${c.t(`species_${k}`)} ${c.t('pollen_word')[v.level]}`).join(', '))}</div>`;
  return s;
}
// Météo-France's seven classes, the class of the day full, dry on the left; then how often a soil like this comes back.
function soilScale(c, k, w) {
  const gap = 3, n = SOIL.length, cw = (w - gap * (n - 1)) / n, h = 10;
  const col = (tone) => (tone === 'neutre' ? c.P.t3 : c.P[tone]);
  let s = `<svg width="${w}" height="${h + 16}" viewBox="0 0 ${w} ${h + 16}" style="margin-top:6px" aria-hidden="true">`;
  SOIL.forEach((x, i) => { s += `<rect x="${r1(i * (cw + gap))}" y="1" width="${r1(cw)}" height="${h}" rx="${h / 2}" fill="${col(x[1])}" opacity="${x[0] === k[0] ? 1 : 0.22}"/>`; });
  const label = (x, a, t) => `<text x="${r1(x)}" y="${h + 14}" font-size="11" font-weight="700" fill="${c.P.t3}" text-anchor="${a}">${t}</text>`;
  s += label(0, 'start', c.t('soil_dry')) + label(w / 2, 'middle', c.t('soil_normal')) + label(w, 'end', c.t('soil_wet')) + '</svg>';
  if (k[2] >= 0) s += `<div class="t2" style="font-size:13px;margin-top:5px">${c.t(k[0].endsWith('dry') ? 'soil_back_dry' : 'soil_back_wet', { p: c.t('soil_period')[k[2]] })}</div>`;
  return s;
}
function fireDays(c, days) {
  return `<div class="chips" style="margin-top:8px">` + days.map((d) => {
    const col = c.P[fireTone(d.level)], when = d.ts !== null ? dayWord(c, d.ts, false) : '';
    return `<span class="chip" style="font-size:13px;border-color:${alpha(col, 0.65)};background:${alpha(col, 0.16)}">${when ? `${cap(when)}${c.lang === 'fr' ? '&nbsp;: ' : ': '}` : ''}<b>${c.t('fire_word')[d.level]}</b></span>`;
  }).join('') + `</div>`;
}
// One line in full: its name and level in colour, what it is, and the official page.
function seasonEntry(c, it, w) {
  const col = toneColour(c, it.tone);
  let s = `<div class="frise-l" style="font-size:15px;margin-top:0">${glyph(it.glyph, 19, col, 2.2)}<span>${it.name}</span><span class="fin" style="font-weight:700;color:${col};font-size:14px">${it.word}</span></div>`;
  if (it.scale) s += dangerScale(c, it.scale, Math.min(w, 300));
  if (it.fire) s += fireDays(c, it.fire);
  if (it.atmo) s += pollenAtmo(c, it.atmo, w);
  if (it.soil) s += soilScale(c, it.soil, Math.min(w, 300));
  if (it.sarg) s += sargScale(c, it.sarg, Math.min(w, 300));
  for (const l of (it.lines || []).filter(Boolean)) s += `<div class="t2" style="font-size:13px;margin-top:5px">${l}</div>`;
  if (it.ecl) s += `<div style="margin-top:10px">${eclClouds(c, it.ecl)}</div>`;
  for (const r of it.rows || []) s += `<div class="lig" style="padding:3px 0;font-size:13px"><b style="color:${c.P[r.tone]}">${r.a}</b>${r.b ? `<span>${r.b}</span>` : ''}${r.c ? `<span class="t3" style="margin-left:auto">${r.c}</span>` : ''}</div>`;
  if (it.pollen) s += pollenDays(c, it.pollen, Math.min(w, 420));
  if (it.note) s += `<div class="note" style="margin-top:5px">${it.note}</div>`;
  if (it.link) s += `<div style="height:8px"></div><a class="lien" href="${esc(it.link[0])}" target="_blank" rel="noopener noreferrer">${glyph('lien', 15, c.P.t2, 2.2)}${it.link[1]}</a>`;
  return s;
}
function seasonBlock(c, items, w) {
  if (!items.length) return '';
  // The sources go on the line of the title only when they fit there whole; each line names its own source anyway, and the
  // foot of the page credits them all.
  const src = providers(...items.map((it) => it.attribution)).join(', ');
  return title(c, 'feuille', c.t('season'), src.length * 6.6 + 120 <= w ? src : '') +
    items.map((it, i) => (i ? sep('12px 0') : '') + seasonEntry(c, it, w)).join('');
}

// ------------------------------------------------------------------------------------------------------ hours, days, glow
// The columns of the hours and of the days are the Meridien screen's, tinted by their sun ("Lueur", chosen on the sketches of
// 2026-11-27): the tint of the sky at the top of the column, fading downwards; grey to gold with the share of sun, navy at night.
// The share of sun is 1 - the cloud cover of the hours of daylight, else a guess from the weather code.
const sunOfCode = (code) => (!num(code) ? 0.3 : code === 0 ? 0.9 : code === 1 ? 0.75 : code === 2 ? 0.5 : code === 3 ? 0.12 : code <= 48 ? 0.1 : 0.06);
// Its paint: a colour and its opacity at the top, at 38 % of the height and at the foot.
function glowPaint(P, sun, day) {
  const s = clamp(num(sun) ? sun : 0.3, 0, 1), a = (day ? 0.11 + 0.21 * s : 0.16) * P.lueurA;
  return { col: day ? mix(P.lueurCouvert, P.lueurSoleil, s) : P.lueurNuit, stops: [[0, Math.min(0.62, a * 2.3)], [38, a * 0.9], [100, 0.03]] };
}
const glowCss = (g) => `linear-gradient(to bottom,${g.stops.map(([o, a]) => `${alpha(g.col, a)} ${o}%`).join(',')})`;
const glow = (P, sun, day) => glowCss(glowPaint(P, sun, day));
// The colour of a temperature written on a column of the clouds style (`paint`, its `glowPaint`; a list of them for a figure astride
// two columns, and it reads on each), the middle of the figure `y` px
// down the column `h` px tall: its colour (`tempColour`) made to read at 4.5:1 there, on each card of its theme, through the paint
// of the column at the top and at the foot of its figures (7 px above and below: the paint is stronger at the top; as drawn, its
// stops at x/255) and the `sets` of layers over it there (each a list of [colour, opacity]: the band of a night, the veil under the
// curve of the days; two when the figure stands astride the edge of a band, and it reads on both). The table's colours are made for
// the tiles of the classic style; on the gold top of a sunny column or the deeper blue of a night, some fell under 4.5 (the review
// of 2026-12-20).
const glowInks = new Map();
const tempOnGlow = (P, t, paint, y, h, sets) => inkOnGlow(P, tempColour(P, t), paint, [y - 7, y + 7], h, sets);
// Any colour `base` made to read so on a column of the clouds style, written from `ys[0]` to `ys[1]` px down it (the line of the
// sunshine of the days, under the name and the icon of each: in the colour of its step, it fell to 2.9:1 on the gold of a sunny
// column, the review of 2026-12-20).
function inkOnGlow(P, base, paint, ys, h, sets = [[]]) {
  const theme = P.texte === PALETTES.light.texte ? 'light' : 'dark', overs = sets.map((s) => s.filter((l) => l && l[1] > 0));
  const at = (st, yy) => {
    const f = clamp((yy / h) * 100, 0, 100);
    for (let i = 1; i < st.length; i++) if (f <= st[i][0]) return st[i - 1][1] + ((st[i][1] - st[i - 1][1]) * (f - st[i - 1][0])) / (st[i][0] - st[i - 1][0]);
    return st[st.length - 1][1];
  };
  // Each paint at the top and at the foot of the figure.
  const ends = (Array.isArray(paint) ? paint : [paint]).map((pt) => {
    const st = pt.stops.map(([o, a]) => [o, Math.round(a * 255) / 255]);
    return [pt.col, ...ys.map((yy) => at(st, yy))];
  });
  const key = theme + base + ends.map(([col, ...as]) => col + as.map((a) => Math.round(a * 255)).join(',')).join(';') + overs.map((over) => over.map(([k, o]) => k + Math.round(o * 255)).join('')).join('|');
  if (!glowInks.has(key)) {
    const grounds = TEMP_GROUNDS[theme].flatMap((g) => ends.flatMap(([col, ...as]) => overs.flatMap((over) => as.map((a) => [[col, a], ...over].reduce((under, [k, o]) => mix(under, k, o), g)))));
    glowInks.set(key, readableOn(base, grounds, 4.55)); // 4.55: the grounds here are worked out to the unit of each channel, as the page draws them
  }
  return glowInks.get(key);
}
// A column of a strip, `gap` px off each of its sides (the strips of the home page: 2, the gaps of Meridien's columns).
const column = (c, left, width, height, bg, ring, radius, gap = 1) => `<div class="cl" style="left:${r1(left + gap)}px;width:${r1(Math.max(1, width - 2 * gap))}px;height:${height}px;border-radius:${radius}px;background:${bg}${ring ? `;box-shadow:inset 0 0 0 1.5px ${alpha(c.P.accent, 0.75)}` : ''}"></div>`;
const cells = (n, top, list, style = '') => `<div class="gr" style="top:${top}px;grid-template-columns:repeat(${n},minmax(0,1fr));${style}">${list.join('')}</div>`;
const section = (left, right = '') => `<div class="st"><b>${left}</b>${right ? `<span>${right}</span>` : ''}</div>`;
const uid = () => `v${Math.random().toString(36).slice(2, 8)}`;
// The stops of a gradient from a list of [offset %, the paint of the stop], in the order of their offsets; a stop between two of the
// same paint is left out: the gradient is that paint all the way between them, so it is drawn the same with fewer elements (the sky
// of a night or of a sunny day, the arc of the moon by day, a run of rain of one class: half the stops of the drawn sky).
const leanStops = (list) => list.filter(([, paint], i) => i === 0 || i === list.length - 1 || paint !== list[i - 1][1] || paint !== list[i + 1][1])
  .map(([at, paint]) => `<stop offset="${at}%" ${paint}/>`).join('');
const sum = (l) => l.reduce((a, b) => a + b, 0);
const vals = (list, key) => list.map((x) => x[key]).filter(num);
const gustColour = (P, v) => (v >= 80 ? P.orange : v >= 60 ? P.jaune : null);
const colonOf = (c) => (c.lang === 'fr' ? '&nbsp;: ' : ': ');
// A horizontal gradient through the colours of a list of temperatures, one stop in the middle of each column.
const tempStops = (P, id, temps, w) => `<linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" x2="${r1(w)}" y1="0" y2="0">` +
  temps.map((t, i) => `<stop offset="${r1(((i + 0.5) / temps.length) * 100)}%" stop-color="${tempColour(P, t)}"/>`).join('') + '</linearGradient>';
// Where the wind of some hours comes from: the mean of their vectors, weighted by the speed.
function windFrom(hours) {
  let x = 0, y = 0;
  for (const h of hours) if (num(h.wind_deg) && num(h.wind_kmh)) { x += Math.sin(rad(h.wind_deg)) * h.wind_kmh; y += Math.cos(rad(h.wind_deg)) * h.wind_kmh; }
  return x || y ? ((Math.atan2(x, y) * 180) / Math.PI + 360) % 360 : null;
}
function sunOfHours(hours) {
  const lit = hours.filter((h) => h.is_day !== false && num(h.cloud_cover_pct));
  return lit.length ? lit.reduce((a, h) => a + 1 - h.cloud_cover_pct / 100, 0) / lit.length : null;
}
function isDayAt(c, h, mid = 1800) {
  if (typeof h.is_day === 'boolean') return h.is_day;
  const co = c.point?.coordinates;
  return num(co?.lat) && num(co?.lon) ? sunUp(co.lat, co.lon, h.time_utc + mid) : true;
}

// The hours from now, as far as the answer gives them (72 hours), a column each, at least HOUR_COL_PX wide: the card shows 5 to
// 18 of them (`shown` slots: 7 on a phone, 18 on a wide card) and the others are scrolled to (`.defil`, see `_render`). Until
// 2026-12-12 it showed 24 hours, by 2 or 3 hours on a phone in columns of 28 to 34 px: too crowded to read (Axel, 2026-12-12,
// "a little clearer, like Meridien"). A slot: the temperature at its start, its most significant weather (the highest WMO
// code), its highest chance of rain, its rain, its mean wind and its highest gust.
const HOUR_COL_PX = 52;
function hourSlots(c, w) {
  const hours = currentHours(c).filter((h) => num(h.temp_c));
  const step = 1;
  const n = Math.floor(hours.length / step);
  if (n < 4) return null;
  const slots = [];
  for (let i = 0; i < n; i++) {
    const g = hours.slice(i * step, (i + 1) * step), codes = vals(g, 'weather_code'), code = codes.length ? Math.max(...codes) : null;
    const day = isDayAt(c, g[0], step * 1800);
    const p = vals(g, 'precipitation_probability_pct'), wind = vals(g, 'wind_kmh'), gust = vals(g, 'wind_gust_kmh'), mm = vals(g, 'precipitation_mm');
    slots.push({
      ts: g[0].time_utc, t: g[0].temp_c, kind: atNight(wmoKind(code), day), day, sun: day ? (sunOfHours(g) ?? sunOfCode(code)) : null,
      p: p.length ? Math.max(...p) : null, mm: mm.length ? sum(mm) : null, wind: wind.length ? sum(wind) / wind.length : null,
      gust: gust.length ? Math.max(...gust) : null, deg: windFrom(g),
    });
  }
  return { step, slots, shown: Math.min(n, clamp(Math.floor(w / HOUR_COL_PX), 5, 18)) };
}
// The days in view on the home page, as for the hours: a column of at least DAY_COL_PX (5 on a phone, 9 on a wide card; 7 and 10
// before 2026-12-12), the others scrolled to.
const DAY_COL_PX = 72;
const dayCols = (w) => clamp(Math.floor(w / DAY_COL_PX), 4, 9);

// The legend of the glow: night, then grey to gold.
const glowLegend = (c) => `${c.t('night')}<span class="ramp" style="background:linear-gradient(to right,${alpha(c.P.lueurNuit, 0.55)} 0%,${alpha(c.P.lueurNuit, 0.55)} 22%,${alpha(c.P.lueurCouvert, 0.45)} 30%,${alpha(c.P.lueurSoleil, 0.85)} 100%)"></span>${c.t('sun')}`;
// The scale of the columns of rain, in the title of the days (sketch C of 2026-12-01, no line of its own): a swatch per class of
// the radar, every other bound written, and the unit.
const rainScale = (c, tighter, scale = RAIN_SCALE) => `<span class="rli${tighter ? ' serree' : ''}">${scale.map(([m, col], i) => `<i style="background:${col}"></i>` +
  (i % 2 === 0 || i === scale.length - 1 ? `<small>${i === scale.length - 1 ? `${c.fmt(m)}+` : c.fmt(m, m < 1 ? 1 : 0)}</small>` : '')).join('')}<small class="u">mm/h</small></span>`;
// A strip that goes on past its left or right side fades there (`fg`, `fd`): there is more to scroll to.
const defilEdges = (strip) => {
  strip.classList.toggle('fg', strip.scrollLeft > 1);
  strip.classList.toggle('fd', strip.scrollLeft + strip.clientWidth < strip.scrollWidth - 1);
};

// The clouds by level and the light of the hours and of the days (sketch C, "Traits", chosen on 2026-12-01 with a card one row
// higher, 824 px): under the icons, three rows of small strokes, the high clouds on top, the middle ones, the low ones, one per
// step as for the rain (an hour, 3 hours in the days), more opaque as the sky is more covered, the strokes of covered hours
// joined; under the lowest temperatures, a dotted line of the solar radiation to come, grey to gold with its strength, its
// scale a clear sky (full: the sun of a cloudless noon of the season), for the peaks of light of each day (solar panels); the
// hours write each day's peak in W/m². Nothing is drawn where the answer gives none (no row, no line, no room taken).
// The sky of each hour from the current one, by the time it starts: its clouds by level (0 to 1, the forecast at its start) and
// its mean solar radiation over it (W/m²). `sky_hourly` of the answer (up to 14 days); else the hours of `hourly` (72 hours: an
// API from before it, a recorded answer), whose radiation at a time is the mean of the hour before it (Open-Meteo's rule, read
// in Biarritz on 2026-12-01: 6 W/m² at 18:00 with the sun set at about 17:30).
function skyHours(c) {
  const from = c.now - (c.now % 3600), out = new Map(), sh = c.point?.sky_hourly;
  const cover = (v) => (num(v) ? clamp(v, 0, 100) / 100 : null), wm2 = (v) => (num(v) ? Math.max(0, v) : null);
  if (num(sh?.start_utc) && Array.isArray(sh.cloud_low_pct)) {
    const s = (num(sh.interval_minutes) && sh.interval_minutes > 0 ? sh.interval_minutes : 60) * 60;
    const at = (key, i) => (Array.isArray(sh[key]) ? sh[key][i] : null);
    const n = Math.max(...['cloud_low_pct', 'cloud_mid_pct', 'cloud_high_pct', 'shortwave_wm2'].map((k) => (Array.isArray(sh[k]) ? sh[k].length : 0)));
    for (let i = 0; i < n; i++) {
      const t = sh.start_utc + i * s;
      if (t + s > from) out.set(t, { high: cover(at('cloud_high_pct', i)), mid: cover(at('cloud_mid_pct', i)), low: cover(at('cloud_low_pct', i)), sw: wm2(at('shortwave_wm2', i)) });
    }
    return out;
  }
  const hours = new Map();
  for (const h of Array.isArray(c.point?.hourly) ? c.point.hourly : []) if (h && num(h.time_utc)) hours.set(h.time_utc, h);
  for (const [t, h] of hours) {
    if (t >= from) out.set(t, { high: cover(h.cloud_high_pct), mid: cover(h.cloud_mid_pct), low: cover(h.cloud_low_pct), sw: wm2(hours.get(t + 3600)?.shortwave_wm2) });
  }
  return out;
}
// The radiation of a clear sky (Haurwitz's formula, W/m²) averaged over [a, b), by 10 minutes: the top of the scale of the light.
function clearSky(c, a, b) {
  const co = c.point?.coordinates;
  if (!num(co?.lat) || !num(co?.lon)) return 0;
  let s = 0, n = 0;
  for (let t = a + 300; t < b; t += 600, n++) {
    const z = Math.sin(rad(sunElevation(co.lat, co.lon, t)));
    if (z > 0) s += 1098 * z * Math.exp(-0.057 / z);
  }
  return n ? s / n : 0;
}
// The three rows of clouds of a step centred on x, `wd` wide (the strokes of two covered steps meet), in an svg whose rows start
// at y 3, 4.8 px apart; a level the answer does not give draws nothing.
const CLOUD_ROWS = 16;
const cloudStrokes = (P, x, wd, sky) => [sky.high, sky.mid, sky.low].map((v, r) => (v === null ? ''
  : `<rect class="nu" x="${r1(x - wd / 2)}" y="${r1(1.4 + r * 4.8)}" width="${r1(Math.max(1, wd))}" height="3.2" rx="1.6" fill="${P.texte}" fill-opacity="${r1((0.07 + v * 0.78) * 100) / 100}"/>`)).join('');
// The dotted line of the light through points {x, v} (W/m²), `top` the full height of the band (`hb` px from y0), grey to gold
// with its strength; `peaks`: the indexes of the points to mark.
function lightLine(P, pts, top, y0, hb, wa, id, peaks = []) {
  const xy = pts.map((p) => ({ x: p.x, y: y0 + hb - clamp(p.v / top, 0, 1.08) * hb }));
  const gold = P.lueurSoleil;
  return `<defs><linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" x2="${r1(wa)}" y1="0" y2="0">` +
    leanStops(pts.map((p) => [r1(clamp(p.x / wa, 0, 1) * 100), `stop-color="${mix(P.t4, gold, clamp(p.v / top, 0, 1) ** 0.7)}"`])) + '</linearGradient></defs>' +
    `<path class="lum" d="${smooth(xy)}" fill="none" stroke="url(#${id})" stroke-width="2.3" stroke-dasharray="0.1 4.2" stroke-linecap="round" opacity=".95"/>` +
    peaks.map((i) => `<circle cx="${r1(xy[i].x)}" cy="${r1(xy[i].y)}" r="2.8" fill="${gold}"/>`).join('');
}
const LIGHT_ROWS = 17;

// The hours from now (72 hours), 5 to 18 of them in view (`hourSlots`) and the others scrolled to, by a finger or the mouse: a
// column per slot under a tinted header (the hour, the time of now, a new day's name; the owner, 2026-12-20: tinted headers "yes,
// in both"), its icon, the temperature curve (its scale over all the hours: it does not change while scrolling), the rain, its
// amount or else its chance, the wind and its gust 5 km/h or more above it, in the colours of their steps. The rain is a veil at
// the finest step of the answer, as the drawn sky's ("the veil", 2026-12-20): the minutes of the nowcast, AROME-PI's quarter
// hours, then the hours. The clouds by level under the icons and the dotted line of the light under the temperatures, an hour
// each (see `skyHours`), the peak of each day written in W/m² (not the peak of a day already lit when the strip starts: its
// light is already there). `cut`: a flatter curve, that many px less (the card has a fixed size; at most 26). Since 2026-12-12
// ("less crowded, like Meridien"): an hour a column of 52 px or more, 2 px between the columns, a larger icon (28 px),
// temperature (15 px) and wind (13 px).
function hoursBlock(c, w, cut = 0) {
  const S = hourSlots(c, w);
  if (!S) return '';
  const P = c.P, list = S.slots, n = list.length, cw = w / S.shown, wa = cw * n, hh = 22;
  const L = S.step * 3600, t0 = list[0].ts, t1 = t0 + n * L, sky = skyHours(c);
  // The light of each hour of the strip at the middle of that hour, its scale the clear sky of the brightest of them.
  const lit = [];
  for (let t = t0; t < t1; t += 3600) if (num(sky.get(t)?.sw)) lit.push({ t, x: ((t + 1800 - t0) / L) * cw, v: sky.get(t).sw });
  const hasC = list.some((x) => { for (let j = 0; j < S.step; j++) { const k = sky.get(x.ts + j * 3600); if (k && (k.high !== null || k.mid !== null || k.low !== null)) return true; } return false; });
  const dC = hasC ? CLOUD_ROWS : 0, dL = lit.length > 2 ? LIGHT_ROWS : 0, D = dC + (dL ? dL - 4 : 0);
  // The rain: a veil slice by slice at the finest step of the answer, as the drawn sky (the owner, 2026-12-20: "the veil"), its
  // amount under each hour in the class of the radar of its wettest slice, else its chance from 10 %; hours with neither (dry,
  // with no chance in the answer, the demo of Chamonix) leave out that line, as the line of the chance before them.
  const sl = rainSlices(c).filter((q) => q.to > t0 && q.from < t1).map((q) => ({ from: Math.max(q.from, t0), to: Math.min(q.to, t1), r: q.wet ? Math.max(q.r, 0.1) : 0 }));
  const said = list.map((x) => {
    const mine = sl.filter((q) => q.r > 0 && q.to > x.ts && q.from < x.ts + L);
    const mm = sum(mine.map((q) => (q.r * (Math.min(q.to, x.ts + L) - Math.max(q.from, x.ts))) / 3600));
    if (mm >= 0.05) return `<span class="pc" style="color:${stripTone(P, 'rain', Math.max(0.1, ...mine.map((q) => q.r)))};font-weight:700">${mmText(c, mm)}</span>`;
    return num(x.p) && x.p >= 10 ? `<span class="pc" style="color:${stripTone(P, 'chance', x.p) || P.t3}">${x.p}&nbsp;%</span>` : '';
  });
  const hasA = said.some(Boolean);
  // Under the header (`hh`) the body of the strip: the rain (`zone`), its amount or its chance (`yA`), the wind (`yWind`).
  // The rain and the wind in the ways of the card (`rain_style`, `wind_style`): the veil and the figures unless it says others.
  const RW = c.rainOf('clouds'), WW = c.windOf('clouds');
  const zone = CLOUD_ZONE[RW] === 1 ? 30 : CLOUD_ZONE[RW], yR = 108 - cut + D, yA = yR + zone + 3, yWind = yA + (hasA ? 16 : 1), Hb = yWind + (WW === 'figures' ? 32 : WIND_H[WW] + 4), H = hh + Hb;
  const temps = list.map((x) => x.t), mn = Math.min(...temps), mx = Math.max(...temps);
  const amp = Math.max(4, mx - mn), low = (mn + mx) / 2 - amp / 2; // at least 4 °C from top to bottom: 2° must not look like a fall
  const pts = temps.map((t, i) => ({ x: cw * (i + 0.5), y: 66 - cut - ((t - low) / amp) * (44 - cut) }));
  const id = uid();
  let s = section(c.t(S.step === 1 ? 'hours_each' : 'hours_by', { n: S.step, h: n * S.step }), glowLegend(c)) +
    `<div class="defil" data-defil="h"><div class="cols" style="width:${r1(wa)}px;height:${H}px">` +
    list.map((x, i) => stripTile(cw * i, cw, hh, Hb, glow(P, x.sun, x.day), 9)).join('') + stripRing(c, cw, H, 10);
  s += stripHeads(c, n, cw, hh, hourSuns(c, list), hourHeads(c, list), hourHeadInks(c, list));
  let b = cells(n, 2, list.map((x) => icon(P, x.kind, 28)));
  list.forEach((x, i) => {
    const r = stormLevel(c, x.ts, x.ts + L);
    if (r) b += `<div class="bo" style="left:${r1(cw * (i + 1) - 15)}px;top:3px">${bolt(13, stormColour(P, r))}</div>`;
  });
  // The clouds: an hour at its place in its slot, 4 px off the sides of the column, as the rain.
  if (dC) {
    let cl = `<svg class="ov nuages" style="top:32px" width="${r1(wa)}" height="${dC}" viewBox="0 0 ${r1(wa)} ${dC}" aria-hidden="true">`;
    list.forEach((x, i) => {
      const lo = cw * i + 4, hw = (cw - 8) / S.step;
      for (let j = 0; j < S.step; j++) { const k = sky.get(x.ts + j * 3600); if (k) cl += cloudStrokes(P, lo + (j + 0.5) * hw, hw, k); }
    });
    b += `${cl}</svg>`;
  }
  b += `<svg class="ov" style="top:${30 + dC}px" width="${r1(wa)}" height="${74 - cut}" viewBox="0 0 ${r1(wa)} ${74 - cut}" aria-hidden="true"><defs>${tempStops(P, id, temps, wa)}</defs>${freezeLine(P, temps, 66 - cut + (low / amp) * (44 - cut), wa, list.map((x, i) => figureBox(`${c.fmt(x.t)}\u00b0`, 15, pts[i].x, pts[i].y - 21)))}` +
    `<path d="${smooth(pts)}" fill="none" stroke="url(#${id})" stroke-width="4" stroke-linecap="round"/></svg>`;
  // Each temperature read on its tile where it is written (the tile starts under the header, as the body: `Hb` high).
  b += list.map((x, i) => `<span class="lb" style="left:${r1(pts[i].x - 22)}px;top:${r1(pts[i].y + 9 + dC)}px;width:44px;font-size:15px;color:${tempOnGlow(P, x.t, glowPaint(P, x.sun, x.day), pts[i].y + 18 + dC, Hb)}">${c.fmt(x.t)}°</span>`).join('');
  // The light: its band reaches 4 px into the top of the zone of the rain.
  if (dL) {
    const yL = 98 - cut + dC, hb = dL + 6, top = Math.max(60, ...lit.map((p) => clearSky(c, p.t, p.t + 3600)));
    const best = new Map(), day = (p) => c.dayKey(p.t);
    lit.forEach((p, i) => { if (!best.has(day(p)) || p.v > lit[best.get(day(p))].v) best.set(day(p), i); });
    const peaks = [...best.values()].filter((i) => lit[i].v >= 25 && i > 0 && !(day(lit[0]) === day(lit[i]) && lit[0].v >= 10));
    b += `<svg class="ov lumiere" style="top:${yL}px" width="${r1(wa)}" height="${hb + 4}" viewBox="0 0 ${r1(wa)} ${hb + 4}" aria-hidden="true">${lightLine(P, lit, top, 2, hb, wa, `${id}l`, peaks)}</svg>`;
    b += peaks.map((i) => {
      const p = lit[i], y = yL + 2 + hb - clamp(p.v / top, 0, 1.08) * hb;
      return `<span class="lb2 wm" style="left:${r1(clamp(p.x - 28, 0, wa - 56))}px;top:${r1(y - 13)}px;color:${P.lueurSoleil}">${c.fmt(p.v)}&nbsp;W/m²</span>`;
    }).join('');
  }
  const xOf = (t) => ((t - t0) / L) * cw, clip = colClip(n, cw, 4, zone + 2);
  if (RW !== 'figures') b += `<svg class="ov" style="top:${yR}px" width="${r1(wa)}" height="${zone + 2}" viewBox="0 0 ${r1(wa)} ${zone + 2}" aria-hidden="true">${rainWay(c, RW, sl, xOf, zone, `${id}r`, clip, 1)}</svg>`;
  if (hasA) b += cells(n, yA, said.map((s) => s || '<span class="pc"></span>'));
  // The wind and its gust 5 km/h or more above it, in the colours of their steps; an unknown wind left out. Else in its way.
  if (WW !== 'figures') b += windOver(c, WW, list.map((x) => ({ v: x.wind, g: x.gust, deg: x.deg })), cw, wa, yWind, Hb);
  else b += cells(n, yWind, list.map((x) => {
    const wc = num(x.wind) ? stripTone(P, 'wind', x.wind) : null, gc = num(x.gust) ? stripTone(P, 'gust', x.gust) : null;
    const gust = num(x.gust) && num(x.wind) && x.gust >= x.wind + 5 ? `<small style="color:${gc || P.t3};font-weight:700">${c.t('gusts_abbr')}&nbsp;${c.fmt(x.gust)}</small>` : '';
    return `<div class="vt"><span${wc ? ` style="color:${wc}"` : ''}>${num(x.wind) ? `${num(x.deg) ? arrow(11, x.deg, wc || P.t3) : ''}${c.fmt(x.wind)}` : ''}</span>${gust}</div>`;
  }));
  s += `<div class="pv-b" style="top:${hh}px;width:${r1(wa)}px;height:${Hb}px">${b}</div>`;
  return `<div class="bloc aere${c.skyMotion ? ' anim' : ''}">${s}</div></div></div>`;
}

// The hours of daylight of a local day, counted by 10 minutes (a day's share of sun is its hours of sunshine over them).
function daylightHours(c, date) {
  const co = c.point?.coordinates;
  if (!num(co?.lat) || !num(co?.lon)) return null;
  const start = Date.parse(`${date}T00:00:00Z`) / 1000 - c.offset;
  let n = 0;
  for (let k = 0; k < 144; k++) if (sunUp(co.lat, co.lon, start + k * 600 + 300)) n++;
  return n / 6;
}
// The hours of sunshine of a day as the sketches say them: "7 h", "30 min" ("0,5 h" in a narrow column), "0 h".
function sunHoursText(c, h, tight) {
  if (h === 0 || h >= 0.95) return c.t('sun_h', { n: c.fmt(Math.round(h)) });
  return tight ? c.t('sun_h', { n: c.fmt(Math.max(0.1, h), 1) }) : c.t('sun_min', { n: Math.max(10, Math.round(h * 6) * 10) });
}

// The rain of the hours to come, for the columns of the days: `rain_hourly` of the answer (the hours of the API, then Open-Meteo's,
// up to 14 days; null an hour unknown), else the hours of `hourly` (72 hours: an API from before it, a recorded answer). The known
// steps from the current hour: {at, s, mm}, `s` their length in seconds.
function rainAhead(c) {
  const from = c.now - (c.now % 3600), rh = c.point?.rain_hourly;
  if (num(rh?.start_utc) && Array.isArray(rh.mm_per_step)) {
    const s = (num(rh.interval_minutes) && rh.interval_minutes > 0 ? rh.interval_minutes : 60) * 60;
    return rh.mm_per_step.map((mm, i) => ({ at: rh.start_utc + i * s, s, mm })).filter((x) => num(x.mm) && x.at + x.s > from);
  }
  return currentHours(c).filter((h) => num(h.precipitation_mm)).map((h) => ({ at: h.time_utc, s: 3600, mm: h.precipitation_mm }));
}

// The one temperature curve of the days (the Meridien screen's, chosen by the owner on 2026-12-10 and asked for here on
// 2026-12-11): `temp_hourly` of the answer, the temperature at the start of each hour over 14 days, so that the days say WHEN
// they are coldest and warmest, which their low and high do not. The known hours from the hour under way, linked up to the first
// hole of more than 3 unknown hours in a row (a curve over it would make up hours); the days from today it goes through WHOLE
// (their end at most 3 unknown hours after its last hour), each hour placed in its day at its share of the day; the days after
// keep their high and low. Its peaks and dips (zigzag: kept once the curve has moved 1.5 °C away from them; never the first
// point, the temperature of now, nor the last extreme, which nothing confirms yet); the nights of its days at the place. Nothing
// is made up from a day's low and high (Paris on 2026-12-10: up to 3.9 °C off, 3 days of 7 at their extreme at midnight or
// 11 pm). null without a series (an answer from before 2026-12-10) or when it covers no day: then the days are as before.
const CURVE_GAP_H = 3, CURVE_TURN_C = 1.5;
function dayCurve(c, list) {
  const th = c.point?.temp_hourly;
  if (!num(th?.start_utc) || !Array.isArray(th.temp_c) || !list.length) return null;
  const s = (num(th.interval_minutes) && th.interval_minutes > 0 ? th.interval_minutes : 60) * 60, gap = (CURVE_GAP_H + 1) * 3600;
  const start = Date.parse(`${list[0].date}T00:00:00Z`) / 1000 - c.offset;
  let n = 1;  // the days one after the other from today (a day the answer left out stops the curve there)
  while (n < list.length && Date.parse(`${list[n].date}T00:00:00Z`) / 1000 - c.offset === start + n * 86400) n++;
  const from = Math.max(c.now, start), known = [];
  th.temp_c.forEach((v, i) => { const t = th.start_utc + i * s; if (num(v) && t + s > from && t < start + n * 86400) known.push({ t, v }); });
  if (known.length < 2 || known[0].t - from > CURVE_GAP_H * 3600) return null;
  let m = 1;
  while (m < known.length && known[m].t - known[m - 1].t <= gap) m++;
  let k = 0;
  while (k < n && known[m - 1].t >= start + (k + 1) * 86400 - gap) k++;
  const pts = known.slice(0, m).filter((p) => p.t < start + k * 86400);
  if (pts.length < 2) return null;
  // The low and high of the hours of each day it goes through; a day with none of them (a series that starts after it) keeps
  // its high and low.
  const ext = Array.from({ length: k }, (_, j) => {
    const v = pts.filter((p) => p.t >= start + j * 86400 && p.t < start + (j + 1) * 86400).map((p) => p.v);
    return v.length ? { lo: Math.min(...v), hi: Math.max(...v) } : null;
  });
  const turns = [];
  let hi = 0, lo = 0, dir = 0;  // 1: looking for a peak; -1: for a dip; 0: not yet
  for (let i = 1; i < pts.length; i++) {
    if (pts[i].v > pts[hi].v) hi = i;
    if (pts[i].v < pts[lo].v) lo = i;
    if (dir >= 0 && pts[hi].v - pts[i].v >= CURVE_TURN_C) { if (hi) turns.push({ i: hi, top: true }); dir = -1; hi = i; lo = i; }
    else if (dir <= 0 && pts[i].v - pts[lo].v >= CURVE_TURN_C) { if (lo) turns.push({ i: lo, top: false }); dir = 1; hi = i; lo = i; }
  }
  // The high and the low of each day, at their hour (the first of the hours that reach it), for the same two figures every day.
  const daily = [];
  for (let j = 0; j < k; j++) {
    const day = pts.map((p, i) => i).filter((i) => pts[i].t >= start + j * 86400 && pts[i].t < start + (j + 1) * 86400);
    if (!day.length) continue;
    const top = day.reduce((a, i) => (pts[i].v > pts[a].v ? i : a)), dip = day.reduce((a, i) => (pts[i].v < pts[a].v ? i : a));
    daily.push({ i: top, top: true, day: j });
    if (dip !== top) daily.push({ i: dip, top: false, day: j });  // a day of a single hour (the series ends with it): its figure once
  }
  const co = c.point?.coordinates, nights = [];
  if (num(co?.lat) && num(co?.lon)) for (let j = 0; j < k; j++) if (ext[j]) nights.push(...nightsOf(co.lat, co.lon, start + j * 86400, start + (j + 1) * 86400));
  return { start, k, pts, ext, turns, daily, nights };
}
// The parts of [a, b) when the sun is down at a place (its centre under -0.833°), by 5 minutes then to 20 s: before sunrise and
// after sunset, the whole of it in a polar night, nothing in a polar day.
function nightsOf(lat, lon, a, b) {
  const up = (ts) => sunElevation(lat, lon, ts) > -0.833, edge = (x, y, was) => { while (y - x > 20) { const m = (x + y) / 2; if (up(m) === was) x = m; else y = m; } return Math.round(y); };
  const out = [];
  let was = up(a), from = was ? null : a;
  for (let t = a + 300; t <= b; t += 300) {
    const u = up(Math.min(t, b - 1));
    if (u === was) continue;
    const at = edge(t - 300, Math.min(t, b - 1), was);
    if (u) { out.push([from, at]); from = null; } else from = at;
    was = u;
  }
  if (from !== null) out.push([from, b]);
  return out;
}

// The temperatures of the days over the one curve (`dayCurve`), the drawing chosen on 2026-12-10 for Meridien: the nights in dark
// bands behind it (from under the clouds to the bottom of the zone of the temperatures), a veil of its colour under it, the curve
// in the colours of its temperatures, a circled point and the temperature at each peak (above, as the highs were) and each dip
// (below, as the lows were), at their hour. The labels are laid in the order of the hours, kept inside the strip; one that would
// overlap one already laid is left out, with its point. The days after the curve keep their two curves, their band and their
// points, as before. `g`: the geometry of `daysBlock` (`veil: false` leaves out the veil, `halo` draws a dark rim under the
// curve, for the sky style; `clear` ({ lines, boxes }) gets the path of each curve and the box of each figure, for `fallMask`;
// `daily`, for the sky style too: the high and the low of each day at their hour, in its column, rather than the peaks and dips \u2014
// the owner, 2026-12-13: "three temperatures one day, none the next: harmonise").
function oneCurve(c, C, list, g) {
  const P = c.P, { cw, wa, cut, dC, yOf, mx, mn, id, dot, on, lo, hi } = g, H = 176 - cut + dC;
  const xOf = (t) => (cw * (t - C.start)) / 86400, xy = C.pts.map((p) => ({ x: xOf(p.t), y: yOf(p.v) }));
  const meanT = sum(C.pts.map((p) => p.v)) / C.pts.length, base = yOf(Math.min(...C.pts.map((p) => p.v))) + 26, top = Math.min(...xy.map((p) => p.y));
  // The colour of a figure, the middle of it at (x, y): `g.ink` with what is drawn under it there (the band of a night; the veil
  // under the curve, for a figure under it), else its colour in the table. The band is read over the whole figure, 13 px each side
  // ("-18\u00b0") and 7 px up and down (two nights meet at midnight: they cover it together); a figure astride its edge reads on both
  // grounds, with and without it (the review of 2026-12-20: "-18\u00b0" read at 3.6:1 on the night half of it).
  const nTop = g.nightSpan ? g.nightSpan[0] : 56 + dC, nBot = g.nightSpan ? g.nightSpan[1] : H;
  const nightsAt = (x, y) => {
    const hit = y + 7 < nTop || y - 7 > nBot ? [] : C.nights.map(([a, b]) => [xOf(a), xOf(b)]).filter(([a, b]) => a <= x + 13 && x - 13 <= b).sort((p, q) => p[0] - q[0]);
    if (!hit.length) return [null];
    let reach = x - 13;
    for (const [a, b] of hit) if (a <= reach) reach = Math.max(reach, b);
    const band = [P.nuitJours, P.nuitJoursA];
    return reach >= x + 13 && y - 7 >= nTop && y + 7 <= nBot ? [band] : [band, null];
  };
  const veilAt = (y) => (g.veil === false ? null : [tempColour(P, meanT), 0.26 * (1 - clamp((y - top) / (base - top), 0, 1))]);
  // The veil is read at the top and at the foot of the figure, as the paint of the column.
  const ink = (v, x, y, under) => (g.ink ? g.ink(v, x, y, nightsAt(x, y).flatMap((night) => (under ? [veilAt(y - 7), veilAt(y + 7)] : [null]).map((veil) => [night, veil]))) : tempColour(P, v));
  const every = Math.ceil(C.pts.length / 112);
  let defs = `<linearGradient id="${id}v" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${r1(top)}" y2="${r1(base)}"><stop offset="0" stop-color="${tempColour(P, meanT)}" stop-opacity=".26"/><stop offset="1" stop-color="${tempColour(P, meanT)}" stop-opacity="0"/></linearGradient>` +
    `<linearGradient id="${id}c" gradientUnits="userSpaceOnUse" x1="0" x2="${r1(wa)}" y1="0" y2="0">` +
    C.pts.filter((p, i) => i % every === 0 || i === C.pts.length - 1).map((p) => `<stop offset="${r1(clamp(xOf(p.t) / wa, 0, 1) * 100)}%" stop-color="${tempColour(P, p.v)}"/>`).join('') + '</linearGradient>';
  const nights = g.nightSpan ? '' : C.nights.map(([a, b]) => `<rect x="${r1(xOf(a))}" y="${56 + dC}" width="${r1(xOf(b) - xOf(a))}" height="${H - 56 - dC}" fill="${P.nuitJours}" fill-opacity="${P.nuitJoursA}"/>`).join('');
  const holes = []; // the boxes of the figures, for the line of 0 to give way to them
  let s = '';
  const line = smooth(xy);
  g.clear?.lines.push(line);
  s += (g.veil === false ? '' : `<path d="${line} L${r1(xy[xy.length - 1].x)} ${r1(base)} L${r1(xy[0].x)} ${r1(base)} Z" fill="url(#${id}v)"/>`) +
    (g.halo ? `<path d="${line}" fill="none" stroke="${g.halo}" stroke-opacity=".55" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>` : '') +
    `<path d="${line}" fill="none" stroke="url(#${id}c)" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>`;
  // The days off the curve, in runs of days one after the other: their two curves and their band, as before.
  const runs = [];
  list.forEach((d, i) => { if (on(i)) return; if (runs.length && runs[runs.length - 1][runs[runs.length - 1].length - 1] === i - 1) runs[runs.length - 1].push(i); else runs.push([i]); });
  if (runs.length) {
    defs += tempStops(P, `${id}x`, list.map((d) => d.tmax), wa) + tempStops(P, `${id}n`, list.map((d) => d.tmin), wa);
    runs.forEach((r, k) => {
      const a = r.map((i) => mx[i]), b = r.map((i) => mn[i]), m = (key) => sum(r.map((i) => list[i][key])) / r.length;
      if (r.length > 1) {
        defs += `<linearGradient id="${id}b${k}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${tempColour(P, m('tmax'))}" stop-opacity=".2"/><stop offset="1" stop-color="${tempColour(P, m('tmin'))}" stop-opacity=".16"/></linearGradient>`;
        s += `<path d="${smooth(a)}${smooth(b.slice().reverse()).replace(/^M/, ' L')} Z" fill="url(#${id}b${k})"/><path d="${smooth(a)}" fill="none" stroke="url(#${id}x)" stroke-width="4" stroke-linecap="round"/>` +
          `<path d="${smooth(b)}" fill="none" stroke="url(#${id}n)" stroke-width="3" stroke-linecap="round"/>`;
        g.clear?.lines.push(smooth(a), smooth(b));
      }
      s += r.map((i) => dot(mx[i], tempColour(P, list[i].tmax)) + dot(mn[i], tempColour(P, list[i].tmin))).join('');
    });
  }
  // The peaks and dips: their label as wide as its characters (Roboto: a digit 0.56 of the size, the minus 0.55, the degree 0.38,
  // and 2 px), inside the strip, never over another.
  const laid = [];
  let labels = '';
  for (const tp of g.daily ? C.daily : C.turns) {
    const p = xy[tp.i], v = C.pts[tp.i].v, txt = `${c.fmt(v)}°`, fs = tp.top ? 16 : 14, h = fs + 3;
    const w = fs * (0.56 * txt.replace(/[^0-9]/g, '').length + (txt.startsWith('-') ? 0.55 : 0) + 0.38) + 2;
    const box = { x: g.daily ? clamp(p.x - w / 2, cw * tp.day + 2, cw * (tp.day + 1) - 2 - w) : clamp(p.x - w / 2, 0, wa - w), y: tp.top ? p.y - 27 : p.y + 7, w, h };
    if (laid.some((q) => box.x < q.x + q.w && q.x < box.x + box.w && box.y < q.y + q.h && q.y < box.y + box.h)) continue;
    laid.push(box);
    holes.push(box);
    g.clear?.boxes.push(box);
    s += dot(p, tempColour(P, v));
    labels += `<span class="lb" style="left:${r1(box.x + w / 2 - 22)}px;top:${r1(box.y)}px;width:44px;font-size:${fs}px;${tp.top ? '' : 'font-weight:500;'}color:${ink(v, box.x + w / 2, box.y + fs * 0.6, !tp.top)}">${txt}</span>`;
  }
  for (const r of runs) for (const i of r) {
    const d = list[i];
    g.clear?.boxes.push({ x: mx[i].x - 16, y: mx[i].y - 26, w: 32, h: 19 }, { x: mn[i].x - 16, y: mn[i].y + 8, w: 32, h: 17 });
    holes.push(figureBox(`${c.fmt(d.tmax)}\u00b0`, 16, mx[i].x, mx[i].y - 27), figureBox(`${c.fmt(d.tmin)}\u00b0`, 14, mn[i].x, mn[i].y + 7));
    labels += `<span class="lb" style="left:${r1(mx[i].x - 22)}px;top:${r1(mx[i].y - 27)}px;width:44px;font-size:16px;color:${ink(d.tmax, mx[i].x, mx[i].y - 17.4, false)}">${c.fmt(d.tmax)}°</span>` +
      `<span class="lb" style="left:${r1(mn[i].x - 22)}px;top:${r1(mn[i].y + 7)}px;width:44px;font-size:14px;font-weight:500;color:${ink(d.tmin, mn[i].x, mn[i].y + 15.4, false)}">${c.fmt(d.tmin)}°</span>`;
  }
  // The "0\u00b0" of the freezing line, its middle 8 px from the left and 7 px above the line, read on the night and the veil there.
  const z = yOf(0) - 7, zeroInk = g.ink ? g.ink(0, 8, z, nightsAt(8, z).flatMap((night) => [null, veilAt(z - 7), veilAt(z + 7)].map((veil) => [night, veil]))) : null;
  const zero = freezeLine(P, [...C.pts.map((p) => p.v), ...list.flatMap((d, i) => (on(i) ? [] : [d.tmax, d.tmin]))], yOf(0), wa, holes, zeroInk);
  return `<svg class="ov" style="top:0" width="${r1(wa)}" height="${H}" viewBox="0 0 ${r1(wa)} ${H}" aria-hidden="true"><defs>${defs}</defs>${nights}${zero}${s}</svg>${labels}`;
}

// The days, as far as the answer gives them (14 days), 7 in view (10 on a wide card) and the others scrolled to: a column per
// day, tinted by its sun (its hours of sunshine over its daylight where the answer gives them, else the cloud cover of its hours,
// then its weather code); one temperature curve through the hours of the days the answer gives them for (`dayCurve`: a veil under
// it, the nights in dark bands behind it, its peaks and dips written at their hour), the highest and lowest of the other days as
// two curves around a band (their scale over all the days); the rain in a veil hour by hour, as in the hours and the drawn sky,
// its scale in the title in the colours of the veil. The day and its bolt in a tinted header since 2026-12-20. Since 2026-12-12 (Axel's choice: "1 oui 2 oui"), the hours of sunshine of each day under its icon ("\u25CF 6 h",
// the dot golden for a day of sun, see `sunTint`) and its amount of rain under its columns ("2 mm" from 0.5 mm, else "dry", as the
// classic style), on every day the answer gives them, so that a day without hours of rain never looks dry. Then the strongest wind with its unit (and its direction where the hours of the answer cover the day), the gusts
// below it, in their colour when strong. The clouds by level and the light by 3 hours, as the rain (see `skyHours`; no peak
// written). `cut`: flatter curves, that many px less (at most 52); `rest`: px still missing with the curves at their flattest,
// which leaves out the line of the gusts. Since 2026-12-12 ("less crowded, like Meridien"): wider columns (`dayCols`), 2 px
// between them, a larger day (15 px), icon (34 px) and temperatures (16 and 14 px).
// The days of the answer from today that have a high and a low (both styles of the days draw these).
function forecastDays(c) {
  const today = c.dayKey(c.now);
  return (Array.isArray(c.point?.daily) ? c.point.daily : []).filter((d) => d && typeof d.date === 'string' && d.date >= today && num(d.tmax) && num(d.tmin));
}
// What the hours of the answer (72 hours) say of each day they cover whole: its strongest gust (none when it is not above the
// day's wind) and where its wind comes from; and its share of sun (its hours of sunshine over its daylight where the answer gives
// them, else the cloud cover of its hours by day, then its weather code).
function dayFacts(c, list) {
  const hourly = Array.isArray(c.point?.hourly) ? c.point.hourly.filter((h) => h && num(h.time_utc)) : [];
  return list.map((d) => {
    const hrs = hourly.filter((h) => c.dayKey(h.time_utc) === d.date && h.time_utc >= c.now - (c.now % 3600));
    const start = Date.parse(`${d.date}T00:00:00Z`) / 1000 - c.offset, need = Math.round((start + 86400 - Math.max(start, c.now - (c.now % 3600))) / 3600);
    const whole = need > 0 && hrs.length >= need - 1; // an hour of slack for the change of time
    // Today the gust is the one of the hours still to come, sometimes below the wind of the whole day: then none (not "33/24").
    // Where the hours do not cover the day (from the fourth day on), the day's own direction and strongest gust (`wind_deg`,
    // `gust_max` of the answer, worked out by the API from its 14 days of hours): the same rule, no gust that is not above the wind.
    const gusts = vals(hrs, 'wind_gust_kmh'), gust = whole ? (gusts.length ? Math.max(...gusts) : null) : (num(d.gust_max) ? d.gust_max : null);
    const light = num(d.sunshine_h) ? daylightHours(c, d.date) : null, share = light > 0 ? clamp(d.sunshine_h / light, 0, 1) : null;
    return { sun: share ?? sunOfHours(hrs.filter((h) => h.is_day === true)) ?? sunOfCode(d.code), gust: num(gust) && !(num(d.wind_max) && gust <= d.wind_max) ? gust : null, deg: whole ? windFrom(hrs) : (num(d.wind_deg) ? d.wind_deg : null) };
  });
}
// Where the line of sunshine of a day of the clouds style is written down the body of its column, the icons at full size: under
// the icon (3 px down, 34 px tall, then 1 px), 14 px tall, so 38 to 52 px, and 2 px either side; the icons 4 px smaller (`k`)
// lift it as much (34 to 48 px, measured in Chromium at 412 px). It was read 32 to 50 px less `k`: 4 px above it (2026-12-20).
const SUN_LINE = [36, 54];
function daysBlock(c, w, nMax, cut = 0, rest = 0) {
  const P = c.P, list = forecastDays(c);
  const n = list.length;
  if (n < 2) return '';
  // Under 50 px a column has no room for "Mar 24" nor "0,5 mm" beside its neighbour: the day name alone, smaller amounts.
  // "\u2196 28 km/h" is 50 px wide (57 with three digits): its arrow only where it stays 4 px off the ring of today's column (a
  // 412 px phone has 54 px columns); else the wind with its unit alone (its direction is in the hours and on Details).
  const cw = w / Math.min(n, nMax), wa = cw * n, tight = cw < 50;
  const roomy = (v) => cw >= (v >= 100 ? 66 : 58);
  const info = dayFacts(c, list);
  const steps = rainAhead(c);
  // The sky of each day by 3 hours from the current hour: the mean of the clouds of its hours, the mean of their light.
  const sky = skyHours(c), from = c.now - (c.now % 3600), xIn = (i, hour) => cw * i + 6 + (hour / 24) * (cw - 12);
  const mean3 = (l, key) => { const v = vals(l, key); return v.length ? sum(v) / v.length : null; };
  const bins = list.map((d, i) => {
    const start = Date.parse(`${d.date}T00:00:00Z`) / 1000 - c.offset, out = [];
    for (let k = 0; k < 8; k++) {
      const a = start + k * 10800, hs = [];
      for (let t = Math.max(a, from); t < a + 10800; t += 3600) if (sky.has(t)) hs.push(sky.get(t));
      if (hs.length) out.push({ x: xIn(i, k * 3 + 1.5), a, high: mean3(hs, 'high'), mid: mean3(hs, 'mid'), low: mean3(hs, 'low'), sw: mean3(hs, 'sw') });
    }
    return out;
  });
  const lit = bins.flat().filter((b) => num(b.sw)).map((b) => ({ x: b.x, v: b.sw, a: b.a }));
  const hasC = bins.some((B) => B.some((b) => b.high !== null || b.mid !== null || b.low !== null));
  const dC = hasC ? CLOUD_ROWS : 0, dL = lit.length > 2 ? LIGHT_ROWS : 0, D = dC + (dL ? dL - 2 : 0);
  // The line of the gusts under the wind (14 px and its gap) where a day has some: without it, it went past the bottom of the
  // columns (seen on 2026-11-27 in Biarritz, 5 px past, the ring of today's column across it).
  // The line of sunshine under the icons (`sh`, 15 px) and the line of the amounts under the rain (`am`, 16 px), where a day has one.
  // A page still too tall with the band of the sky on one line (`snug`, see `pageHome`): the icons 4 px smaller (`k`, all that is
  // under them goes up), the wind right under the amount and the foot of the columns 6 px shorter (9 px less in all).
  const sh = list.some((d) => num(d.sunshine_h)) ? 15 : 0, am = list.some((d) => num(d.rain_mm)) ? 16 : 0;
  const snug = rest > 52, k = snug ? 4 : 0;
  // Under the header of the day (`hh`), the body of the strip, 20 px higher than when the name of the day was in it (`top0`).
  // The rain and the wind in the ways of the card (`rain_style`, `wind_style`): the veil and the figures unless it says others; a
  // way of the wind has the gusts in it, under the amounts.
  const RW = c.rainOf('clouds'), WW = c.windOf('clouds');
  // A way of the wind has no line of gusts to leave out nor a foot to shorten when the page is tight (`snug`): its veil is 8 px
  // lower and its gaps closer instead (the clouds with the curve of the wind went 11 px past the card, 2026-12-20).
  const tightWay = WW !== 'figures' && snug, hh = 26, top0 = -20, zone = CLOUD_ZONE[RW] === 1 ? (tightWay ? 16 : 24) : CLOUD_ZONE[RW];
  const yR = 182 - cut + D + sh - k + top0, yW = yR + zone + 3 + am + (tightWay ? 0 : 2);
  const hasG = WW === 'figures' && rest <= 0 && info.some((x) => num(x.gust));
  const Hb = WW === 'figures' ? 241 + top0 + sh + am + (hasG ? 16 : 0) - cut + D - k - (snug ? 9 : 0) - (24 - zone) : yW + WIND_H[WW] + (tightWay ? 1 : 4), H = hh + Hb;
  // The one curve through the hours of the days it goes through whole, their scale the low and high of those hours.
  const C = dayCurve(c, list), on = (i) => !!C && i < C.k && !!C.ext[i];
  // The nights of the curve's days (the owner, 2026-12-20: "A"): from the top of the clouds down to just above the amounts of
  // the rain, behind the clouds, the curve, the light and the veil, inside the tiles. The icon and the line of sunshine above
  // them and the amounts, the wind and the gusts under them stay on the tile alone.
  const nTop = 56 + sh - k + top0, nBot = yR + zone + 2, nX = (t) => (cw * (t - (C ? C.start : 0))) / 86400;
  // The nights under a line written from y0 to y1 across the column i, `hw` px each side of its middle: none, the one it is in, or
  // for a line astride the edge of one, both grounds (as the figures of the curve, `oneCurve`).
  const nightSets = (i, y0, y1, hw) => {
    if (!C || y1 < nTop || y0 > nBot) return [[]];
    const x = cw * (i + 0.5), hit = C.nights.map(([a, z]) => [nX(a), nX(z)]).filter(([a, z]) => a <= x + hw && x - hw <= z).sort((p, q) => p[0] - q[0]);
    if (!hit.length) return [[]];
    let reach = x - hw;
    for (const [a, z] of hit) if (a <= reach) reach = Math.max(reach, z);
    const band = [P.nuitJours, P.nuitJoursA];
    return reach >= x + hw && y0 >= nTop && y1 <= nBot ? [[band]] : [[band], []];
  };
  const lows = list.map((d, i) => (on(i) ? C.ext[i].lo : d.tmin)), highs = list.map((d, i) => (on(i) ? C.ext[i].hi : d.tmax));
  const lo = Math.floor(Math.min(...lows)) - 1, hi = Math.ceil(Math.max(...highs)) + 1;
  const yOf = (t) => 156 - cut - ((t - lo) / (hi - lo)) * (76 - cut) + dC + sh - k + top0;
  const mx = list.map((d, i) => ({ x: cw * (i + 0.5), y: yOf(d.tmax) })), mn = list.map((d, i) => ({ x: cw * (i + 0.5), y: yOf(d.tmin) }));
  const maxD = smooth(mx), minD = smooth(mn), band = `${maxD}${smooth(mn.slice().reverse()).replace(/^M/, ' L')} Z`, id = uid();
  const mean = (key) => sum(list.map((d) => d[key])) / n;
  // The title and the scale on one line: the title without "max and min" where they do not fit beside each other (measured 344 px
  // in French, 352 in English, Roboto), then the scale tighter (`c.daysTitle`, raised by `_render` when it measures the line cut);
  // never "max and min" over the one curve.
  const level = Math.max(c.daysTitle || 0, w < 352 || C ? 1 : 0);
  // The paint of each day's tile (`glowPaint`). With a line of sunshine: at the top of the tile, the gold the column had there
  // before the headers took the name of the day out of it (it started `hh` higher: 0.54 at the top of a sunny day instead of 0.62),
  // down to the line, and behind the line (`SUN_LINE`) the paint of its foot; under the line the tile is drawn as before. On the
  // top of the tile, the line of a sunny day read at 4.3:1 at most in the dark theme, even white (2026-12-20).
  const [lineY0, lineY1] = SUN_LINE.map((y) => y - k), lineTop = r1((lineY0 / Hb) * 100), foot = r1((lineY1 / Hb) * 100);
  const paints = info.map((x) => {
    const g = glowPaint(P, x.sun, true), [[, a0], [o1, a1]] = g.stops, at = (f) => a0 + ((a1 - a0) * f) / o1;
    return sh && foot < o1 ? { col: g.col, stops: [[0, at((hh / H) * 100)], [lineTop, at(foot)], [foot, at(foot)], ...g.stops.slice(1)] } : g;
  });
  let s = section(c.t(level ? 'days_title_short' : 'days_title', { n }), rainScale(c, level >= 2, SKY_RAIN)) + `<div class="defil" data-defil="d"><div class="cols" style="width:${r1(wa)}px;height:${H}px">` +
    list.map((d, i) => stripTile(cw * i, cw, hh, Hb, glowCss(paints[i]), 10)).join('') + stripRing(c, cw, H, 11);
  s += stripHeads(c, n, cw, hh, list.map((d) => dayShare(c, d)), list.map((d, i) => `${i === 0 ? c.t('today_short') : tight ? c.dayName(d.date) : `${c.dayName(d.date)} ${Number(d.date.slice(8))}`}${stormOfDay(c, d.date) ? boltInline(13, stormColour(P, stormOfDay(c, d.date))) : ''}`),
    list.map((d, i) => (i === 0 && !c.dark ? P.accent : stripHeadInk(c))));
  // The line of sunshine of a day, in the colour of its step (the text's under the first, the faintest for none) made to read on
  // the paint of its column there (`SUN_LINE`) and on the top of a night where it reaches it. "0 h" in the faintest read at 3.3:1
  // on the top of its column.
  const sunLine = (d, i) => {
    if (!num(d.sunshine_h)) return '<span class="ds"></span>';
    const tone = d.sunshine_h >= 0.05 ? stripTone(P, 'sun', d.sunshine_h) || P.t3 : P.t4;
    const col = inkOnGlow(P, tone, paints[i], [lineY0, lineY1], Hb, nightSets(i, lineY0, lineY1, 24));
    return `<span class="ds" style="color:${col}"><i style="background:${col}"></i>${sunHoursText(c, d.sunshine_h, tight)}</span>`;
  };
  let b = C ? `<svg class="ov" style="top:0" width="${r1(wa)}" height="${Hb}" viewBox="0 0 ${r1(wa)} ${Hb}" aria-hidden="true"><defs><clipPath id="${id}k">${colClip(n, cw, 2, Hb)}</clipPath></defs>` +
    `<g clip-path="url(#${id}k)">${C.nights.map(([a, z]) => `<rect x="${r1(nX(a))}" y="${r1(nTop)}" width="${r1(nX(z) - nX(a))}" height="${r1(nBot - nTop)}" fill="${P.nuitJours}" fill-opacity="${P.nuitJoursA}"/>`).join('')}</g></svg>` : '';
  b += cells(n, 3, list.map((d, i) => `<div class="dh">${icon(P, wmoKind(d.code), 34 - k)}${sh ? sunLine(d, i) : ''}</div>`));
  // The clouds: a bin of 3 hours at its place in the day, 6 px off the sides of the column, as the rain.
  if (dC) b += `<svg class="ov nuages" style="top:${56 + sh - k + top0}px" width="${r1(wa)}" height="${dC}" viewBox="0 0 ${r1(wa)} ${dC}" aria-hidden="true">${bins.map((B) => B.map((b) => cloudStrokes(P, b.x, (cw - 12) / 8, b)).join('')).join('')}</svg>`;
  const dot = (p, col) => `<circle cx="${r1(p.x)}" cy="${r1(p.y)}" r="3.75" fill="var(--vc-carte)" stroke="${col}" stroke-width="2.5"/>`;
  // The curve's nights start under the clouds, under the line of sunshine: for it, that line is a part of the clouds' height.
  // A figure written across the edge of a day (the curve goes on from one day to the next) reads on the columns of both.
  const dayInk = (v, x, y, sets) => tempOnGlow(P, v, [...new Set([x - 13, x + 13].map((e) => clamp(Math.floor(e / cw), 0, n - 1)))].map((i) => paints[i]), y, Hb, sets);
  if (C) b += oneCurve(c, C, list, { cw, wa, n, cut, dC: dC + sh - k + top0, yOf, mx, mn, id, dot, on, lo, hi, ink: dayInk, nightSpan: [nTop, nBot] });
  else b += `<svg class="ov" style="top:0" width="${r1(wa)}" height="${176 - cut + dC + sh - k + top0}" viewBox="0 0 ${r1(wa)} ${176 - cut + dC + sh - k + top0}" aria-hidden="true"><defs>` +
    `<linearGradient id="${id}b" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${tempColour(P, mean('tmax'))}" stop-opacity=".2"/><stop offset="1" stop-color="${tempColour(P, mean('tmin'))}" stop-opacity=".16"/></linearGradient>` +
    tempStops(P, `${id}x`, list.map((d) => d.tmax), wa) + tempStops(P, `${id}n`, list.map((d) => d.tmin), wa) + '</defs>' +
    freezeLine(P, list.flatMap((d) => [d.tmax, d.tmin]), yOf(0), wa, list.flatMap((d, i) => [figureBox(`${c.fmt(d.tmax)}\u00b0`, 16, mx[i].x, mx[i].y - 27), figureBox(`${c.fmt(d.tmin)}\u00b0`, 14, mn[i].x, mn[i].y + 7)])) +
    `<path d="${band}" fill="url(#${id}b)"/><path d="${maxD}" fill="none" stroke="url(#${id}x)" stroke-width="4" stroke-linecap="round"/>` +
    `<path d="${minD}" fill="none" stroke="url(#${id}n)" stroke-width="3" stroke-linecap="round"/>` +
    list.map((d, i) => dot(mx[i], tempColour(P, d.tmax)) + dot(mn[i], tempColour(P, d.tmin))).join('') + '</svg>';
  if (!C) b += list.map((d, i) => `<span class="lb" style="left:${r1(mx[i].x - 22)}px;top:${r1(mx[i].y - 27)}px;width:44px;font-size:16px;color:${dayInk(d.tmax, mx[i].x, mx[i].y - 17.4)}">${c.fmt(d.tmax)}°</span>` +
    `<span class="lb" style="left:${r1(mn[i].x - 22)}px;top:${r1(mn[i].y + 7)}px;width:44px;font-size:14px;font-weight:500;color:${dayInk(d.tmin, mn[i].x, mn[i].y + 15.4)}">${c.fmt(d.tmin)}°</span>`).join('');
  // The light: its band reaches 2 px into the top of the zone of the rain.
  if (dL) {
    const yL = 179 - cut + dC + sh - k + top0, hb = dL - 1, top = Math.max(60, ...lit.map((p) => clearSky(c, p.a, p.a + 10800)));
    b += `<svg class="ov lumiere" style="top:${yL}px" width="${r1(wa)}" height="${hb + 4}" viewBox="0 0 ${r1(wa)} ${hb + 4}" aria-hidden="true">${lightLine(P, lit, top, 2, hb, wa, `${id}l`)}</svg>`;
  }
  // The rain: a veil hour by hour, as the drawn sky (the owner, 2026-12-20: "the veil"), inside each day's column; its amount
  // under it in the class of the radar of its wettest hour, then the wind and the gusts.
  const start0 = Date.parse(`${list[0].date}T00:00:00Z`) / 1000 - c.offset;
  const xDay = (t) => { const i = Math.floor((t - start0) / 86400), h = ((t - start0) % 86400) / 3600; return xIn(i, h); };
  const hourly = steps.map((x) => ({ from: Math.max(x.at, c.now), to: x.at + x.s, r: x.mm / (x.s / 3600) })).filter((q) => q.to > q.from && q.from < start0 + n * 86400);
  const clip = colClip(n, cw, 6, zone + 2);
  if (RW !== 'figures') b += `<svg class="ov" style="top:${yR}px" width="${r1(wa)}" height="${zone + 2}" viewBox="0 0 ${r1(wa)} ${zone + 2}" aria-hidden="true">${rainWay(c, RW, hourly, xDay, zone, `${id}r`, clip, 2, start0)}</svg>`;
  b += cells(n, yR + zone + 3, list.map((d, i) => {
    const mm = num(d.rain_mm) ? d.rain_mm : null, wet = mm !== null && mm >= 0.5;
    const txt = mm === null ? '' : wet ? `${mm < 1 ? c.fmt(mm, 1) : c.fmt(mm)}&nbsp;mm` : c.t('dry');
    const gc = num(info[i].gust) ? stripTone(P, 'gust', info[i].gust) : null, wc = num(d.wind_max) ? stripTone(P, 'wind', d.wind_max) : null;
    return `<div class="db">${am ? `<b class="dm" style="color:${wet ? dayRainTone(c, d) : P.t3}">${txt}</b>` : ''}` +
      (WW !== 'figures' ? '' : `<span class="vt2"${wc ? ` style="color:${wc}"` : ''}>${num(info[i].deg) && num(d.wind_max) && roomy(d.wind_max) ? arrow(9, info[i].deg, wc || P.t3) : ''}${num(d.wind_max) ? `${c.fmt(d.wind_max)}<small>${c.t('kmh')}</small>` : ''}</span>`) +
      (hasG && num(info[i].gust) ? `<span class="pc rf" style="color:${gc || P.t3};font-weight:700">${c.t('gusts_abbr')} ${c.fmt(info[i].gust)}</span>` : '') + '</div>';
  }));
  // The wind in its way under the amounts, without its unit ("18 km/h" and its gust went past a column of 54 px, 2026-12-20), its
  // direction where the column has the room.
  if (WW !== 'figures') b += windOver(c, WW, list.map((d, i) => ({ v: d.wind_max, g: info[i].gust, deg: num(d.wind_max) && roomy(d.wind_max) ? info[i].deg : null })), cw, wa, yW, Hb);
  s += `<div class="pv-b" style="top:${hh}px;width:${r1(wa)}px;height:${Hb}px">${b}</div>`;
  return `<div class="bloc aere${tight ? ' serre' : ''}${snug ? ' tasse' : ''}${c.skyMotion ? ' anim' : ''}">${s}</div></div></div>`;
}

// ---------------------------------------------------------------------------------------------------------- classic style
// The strips of the home page in the classic style (`forecast_style: classic`, asked on 2026-12-12: "with icons, closer to the
// first versions, a little more classic but with a good deal of information"): a tile for each hour and each day, its icon and
// its figures; no curve, no clouds by level, no light, no columns of rain (the style `clouds` draws them). They scroll as the
// strips of the clouds do (`.defil`, the same keys) and show as many hours and days at a time. Colour only where it says
// something: the temperatures, the rain, the snow, the sunshine, a strong gust.
const drop = (s, col) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" style="flex:none" aria-hidden="true"><path d="${'M12 3 C12 3 5 11 5 15 a7 7 0 0 0 14 0 C19 11 12 3 12 3 Z'}" fill="${col}"/></svg>`;
const sunDot = (s, col) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" style="flex:none" aria-hidden="true"><circle cx="12" cy="12" r="4.6" fill="${col}"/>` +
  `<g stroke="${col}" stroke-width="2.2" stroke-linecap="round">${[0, 45, 90, 135, 180, 225, 270, 315].map((a) => `<line x1="12" y1="2.6" x2="12" y2="5" transform="rotate(${a} 12 12)"/>`).join('')}</g></svg>`;
// A tile's background: a little lighter than the card, a little blue at night.
const tileBg = (P, day) => (day === false ? alpha(P.lueurNuit, 0.14) : alpha(P.texte, 0.06));

// The headers of the strips of the classic and clouds styles (the owner, 2026-12-20: tinted headers "yes, in both"), as in the
// drawn sky: a tile over each column, its glass in the dark theme (`headGlass`), grey to gold in the light one, by the sun of its
// hour or its day; the hour or the day in it.
const stripHead = (c, k) => (c.dark ? headGlass(k) : num(k) && k > 0 ? mix('#E2E8EF', '#F2C75A', clamp(k, 0, 1)) : '#E2E8EF');
const stripHeadInk = (c) => (c.dark ? SKY.text : c.P.texte);
function stripHeads(c, n, cw, hh, suns, labels, colours) {
  // Each header is its label, its tint as its background (its line as high as the header, 2 px off the sides of its column): one
  // element a column.
  // Its ink made to read on its own tint (`readableOn`): in the light theme the accent of now and today darkened on the grey and the
  // gold; white stays on the glass and the gold of the dark theme, dark enough for it (the review of 2026-12-20: white read at
  // 3.7:1 on the gold of the dark theme, the accent at 2.2:1; the owner's choice C, 2026-12-20).
  return cells(n, 0, labels.map((x, i) => { const bg = stripHead(c, suns[i]); return `<span class="ph${hh > 24 ? ' phd' : ''}" style="color:${readableOn(colours[i], [bg], 4.5)};background:${bg}">${x}</span>`; }));
}
// A tile of a strip under its header, 2 px off each side; the ring of the first (now, today) round its header and its tile.
const stripTile = (left, width, top, height, bg, radius) => `<div class="cl" style="left:${r1(left + 2)}px;top:${top}px;width:${r1(Math.max(1, width - 4))}px;height:${height}px;border-radius:${radius}px;background:${bg}"></div>`;
const stripRing = (c, width, height, radius) => `<div class="cl" style="left:1px;top:0;width:${r1(width - 2)}px;height:${height}px;border-radius:${radius}px;box-shadow:inset 0 0 0 1.5px ${alpha(c.P.accent, 0.8)}"></div>`;
// The sun of each hour of a strip, as the headers of the drawn sky (`hourSun` on its model), else the share of its slot; of a day,
// its hours of sunshine over its daylight.
function hourSuns(c, list) {
  const M = skyModel(c, list[0].ts, list[list.length - 1].ts + 3600);
  return list.map((x) => (M ? hourSun(M, x.ts) : x.day ? x.sun : 0));
}
const dayShare = (c, d) => { const light = num(d.sunshine_h) ? daylightHours(c, d.date) : null; return light > 0 ? clamp(d.sunshine_h / light, 0, 1) : null; };
// The labels of the headers of the hours: the time of now, the name of a new day, else the hour.
const hourHeads = (c, list) => list.map((x, i) => (i === 0 ? c.hm(Math.max(c.now, x.ts)) : i > 0 && c.dayKey(x.ts) !== c.dayKey(list[i - 1].ts) ? c.dayName(c.dayKey(x.ts)) : c.hourOnly(x.ts)));
// White on the glass and the gold of the dark theme (`SKY.sunGlass` dark enough for it: 4.85:1 at the most gold), the time of now
// too, which its ring says; in the light theme the time of now in the accent made to read; the name of a new day as the hours.
const hourHeadInks = (c, list) => list.map((x, i) => (i === 0 && !c.dark ? c.P.accent : stripHeadInk(c)));
// The UV of the hours of the answer, by their start; its chip from 3 in the WHO's colours (`UV_TONE`), readable on the strips.
function uvHours(c) {
  const m = new Map();
  for (const h of Array.isArray(c.point?.hourly) ? c.point.hourly : []) if (h && num(h.time_utc) && num(h.uv_index)) m.set(h.time_utc, h.uv_index);
  return m;
}
const uvChip = (c, u) => {
  if (!(num(u) && u >= 3)) return '';
  const col = readableOn(c.P[UV_TONE[notch(UV_FROM, u)]], stripGrounds(lightPalette(c.P) ? 'light' : 'dark'));
  return `<span class="kuv" style="color:${col};border-color:${alpha(col, 0.55)}">UV&nbsp;${c.fmt(u)}</span>`;
};
// The veil of the rain of a strip of the clouds style (the owner, 2026-12-20: "the veil"), as the drawn sky's, inside its columns.
// The columns of a strip as one path, each `inset` px off its sides and `h` high: the clip of its veil in one element.
const colClip = (n, cw, inset, h) => `<path d="${Array.from({ length: n }, (_, i) => `M${r1(cw * i + inset)} 0h${r1(cw - 2 * inset)}v${h}h-${r1(cw - 2 * inset)}Z`).join('')}"/>`;
// The veil of the rain of a strip, inside its columns (`clip`): drawn as the drawn sky's (`rainCurtain`), with one gradient of the
// colours of its steps and one stroke for all its runs (the stops at their places across the strip), each run under the fade of
// its own height: fewer elements for the same drawing.
function stripVeil(slices, xOf, zone, id, clip) {
  const base = zone + 1, runs = rainRuns(slices, xOf, base, zone);
  if (!runs.length) return '';
  const all = runs.flat(), x0 = all[0].x, x1 = all[all.length - 1].x, span = Math.max(1, x1 - x0);
  let defs = `<clipPath id="${id}k">${clip}</clipPath><linearGradient id="${id}c" gradientUnits="userSpaceOnUse" x1="${r1(x0)}" x2="${r1(x1)}" y1="0" y2="0">` +
    leanStops(all.map((p) => [Math.round(clamp((p.x - x0) / span, 0, 1) * 1e5) / 1e3, `stop-color="${skyRainColour(p.r)}"`])) + '</linearGradient>';
  let fills = '', lines = '';
  runs.forEach((pts, k) => {
    const g = `${id}${k}`, a = pts[0].x, b = pts[pts.length - 1].x, line = smooth(pts), top = Math.min(...pts.map((p) => p.y));
    defs += veilFade(g, a, b, top, base);
    fills += `<path d="${line} L${r1(b)} ${r1(base)} L${r1(a)} ${r1(base)}Z" fill="url(#${id}c)" mask="url(#${g}m)"/>`;
    lines += line;
  });
  return `<defs>${defs}</defs><g clip-path="url(#${id}k)">${fills}<path d="${lines}" fill="none" stroke="url(#${id}c)" stroke-width="1.6" stroke-linejoin="round"/></g>`;
}

// The rain of a strip of the clouds or classic style in its way (`rain_style`), inside its columns (`clip`), `zone` px high: the
// veil, the columns of the drawn sky (the days by 3 hours from `three`), or its ribbon, 7 px at the foot of the zone on a track of
// the text at 8 %.
function rainWay(c, way, list, xOf, zone, id, clip, gap, three) {
  if (way === 'veil') return stripVeil(list, xOf, zone, id, clip);
  const inner = way === 'columns' ? rainColumns(three ? byThree(list, three) : list, xOf, zone + 1, zone, gap)
    : `<rect x="0" y="${zone - 8}" width="100%" height="7" fill="${alpha(c.P.texte, 0.08)}"/>${rainRibbon(list, xOf, zone - 8, 7)}`;
  return `<defs><clipPath id="${id}k">${clip}</clipPath></defs><g clip-path="url(#${id}k)">${inner}</g>`;
}
// The zone of the rain of the clouds style in each way: the figures alone keep 4 px under the light.
const CLOUD_ZONE = { veil: 1, columns: 1, ribbon: 11, figures: 4 };
// The room under the tiles of the classic style for the rain drawn there, and its height drawn.
const CLASSIC_ZONE = { veil: [24, 20], columns: [24, 20], ribbon: [11, 9], figures: [0, 0] };
// A drawing of the wind over a strip (`windWay` on the tiles) and its figures, `y` px down the body `h` px high.
const windOver = (c, way, list, cw, wa, y, h) => {
  const W = windWay(c, way, list, (i) => cw * i, () => cw, y, (i) => cw * (i + 0.5), true);
  return (W.svg ? `<svg class="ov" style="top:0" width="${r1(wa)}" height="${h}" viewBox="0 0 ${r1(wa)} ${h}" aria-hidden="true">${W.svg}</svg>` : '') + cells(list.length, y + W.at, W.cells);
};

// The hours (72 hours, as many in view as in the clouds): the hour in a tinted header (the time of now, the day's name at its
// first hour; the owner, 2026-12-20: tinted headers "yes, in both"), then in the tile, its figures in the colours of their steps
// ("coloured figures"): the icon, the temperature (in the colour of its scale, `tempColour`), the rain of the hour (its amount from 0.1 mm, else its chance from 10 % when
// the forecast gives one, nothing when dry or unknown), the UV from 3, the wind from where it comes, the gust 5 km/h or more above
// it, and the bolt of a storm. `cut`: px the card is over (at most 26): the tiles give them back from their gaps, then leave out
// the line of the gusts; below 0, px the page leaves under the strips (see `_render`), which the tiles take.
function hoursClassic(c, w, cut = 0) {
  const S = hourSlots(c, w);
  if (!S) return '';
  const P = c.P, list = S.slots, n = list.length, cw = w / S.shown, wa = cw * n, L = S.step * 3600, hh = 22;
  const uv = uvHours(c), hasUv = list.some((x) => x.day && uv.get(x.ts) >= 3);
  // The rain and the wind in the ways of the card (`rain_style`, `wind_style`): the figures unless it says others, drawn at the foot
  // of the tiles (`H0` the tiles' figures, then the rain, then the wind, which has the gusts in it).
  const RW = c.rainOf('classic'), WW = c.windOf('classic'), [RZ, rz] = CLASSIC_ZONE[RW], WZ = WW === 'figures' ? 0 : WIND_H[WW] + 4;
  const gusty = (x) => num(x.gust) && num(x.wind) && x.gust >= x.wind + 5, hasG = WW === 'figures' && cut <= 14 && list.some(gusty);
  const base = (hasG ? 156 : 142) + (hasUv ? 14 : 0) - (WZ ? 16 : 0), H0 = Math.max(base - 26, base - cut), H = H0 + RZ + WZ;
  const legend = `<span class="klg">${drop(10, stripTone(P, 'rain', 1))}mm<i class="sw" style="background:linear-gradient(to right,${SCALES.wind.from.map((v) => stripTone(P, 'wind', v)).join(',')})"></i>km/h</span>`;
  let s = section(c.t('hours_each', { n: 1, h: n * S.step }), legend) + `<div class="defil" data-defil="h"><div class="cols" style="width:${r1(wa)}px;height:${H}px">` +
    list.map((x, i) => stripTile(cw * i, cw, hh, H - hh, tileBg(P, x.day), 10)).join('') + stripRing(c, cw, H, 11);
  s += stripHeads(c, n, cw, hh, hourSuns(c, list), hourHeads(c, list), hourHeadInks(c, list));
  list.forEach((x, i) => {
    const r = stormLevel(c, x.ts, x.ts + L);
    if (r) s += `<div class="bo" style="left:${r1(cw * (i + 1) - 17)}px;top:${hh + 4}px">${bolt(12, stormColour(P, r))}</div>`;
  });
  s += `<div class="gr kl" style="top:${hh}px;height:${H0 - hh}px;grid-template-columns:repeat(${n},minmax(0,1fr))">` + list.map((x) => {
    const wet = num(x.mm) && x.mm >= 0.1, col = wet ? stripTone(P, 'rain', x.mm) : null;
    const rain = wet ? `<span class="kp" style="color:${col}">${drop(10, col)}${c.fmt(x.mm, x.mm < 9.95 ? 1 : 0)}</span>`
      : num(x.p) && x.p >= 10 ? `<span class="kp" style="color:${stripTone(P, 'chance', x.p) || P.t3};font-weight:500">${x.p}&nbsp;%</span>` : '<span class="kp"></span>';
    const u = x.day ? uv.get(x.ts) : null, uvs = hasUv ? `<span class="kuvl">${uvChip(c, u)}</span>` : '';
    const gc = num(x.gust) ? stripTone(P, 'gust', x.gust) : null, wc = num(x.wind) ? stripTone(P, 'wind', x.wind) : null;
    const gust = hasG ? `<small class="kg"${gc ? ` style="color:${gc};font-weight:700"` : ''}>${gusty(x) ? `${c.t('gusts_abbr')} ${c.fmt(x.gust)}` : ''}</small>` : '';
    // An unknown value is left out, never a dash (the owner, 2026-12-20: "take the dash away").
    return `<div class="kc kce">${icon(P, x.kind, 30)}<span class="kt" style="color:${tempColour(P, x.t)}">${num(x.t) ? `${c.fmt(x.t)}°` : ''}</span>${rain}${uvs}` +
      (WZ ? '' : `<span class="kv"${wc ? ` style="color:${wc}"` : ''}>${num(x.wind) ? `${num(x.deg) ? arrow(11, x.deg, wc || P.t3) : ''}${c.fmt(x.wind)}` : ''}</span>`) + `${gust}</div>`;
  }).join('') + '</div>';
  if (RZ) {
    const t0 = list[0].ts, t1 = t0 + n * L, id = uid(), sl = rainSlices(c).filter((q) => q.to > t0 && q.from < t1).map((q) => ({ from: Math.max(q.from, t0), to: Math.min(q.to, t1), r: q.wet ? Math.max(q.r, 0.1) : 0 }));
    s += `<svg class="ov" style="top:${H0}px" width="${r1(wa)}" height="${rz + 2}" viewBox="0 0 ${r1(wa)} ${rz + 2}" aria-hidden="true">${rainWay(c, RW, sl, (t) => ((t - t0) / L) * cw, rz, `${id}r`, colClip(n, cw, 6, rz + 2), 1)}</svg>`;
  }
  if (WZ) s += windOver(c, WW, list.map((x) => ({ v: x.wind, g: x.gust, deg: x.deg })), cw, wa, H0 + RZ, H);
  return `<div class="bloc aere${c.skyMotion ? ' anim' : ''}">${s}</div></div></div>`;
}

// The days (14 days, as many in view as in the clouds): the day and its date ("Today") in a tinted header, then the icon, the high
// and the low in their colours, the rain of the day (its amount from 0.5 mm in the colour of its wettest hour, "dry" under it when the answer gives the
// amount; the fresh snow in its place from 1 cm; the chance of a wet day beside it where the tile has the room), the sunshine, the
// strongest wind (with its direction where the hours cover the day) and the gusts above it, each figure in the colour of its step
// (`stripTone`; no bar of the day since 2026-12-20, the owner: "take the dash away"). `cut` and `rest`: px the card is over: the
// tiles give them back from their gaps, then leave out the line of the gusts; below 0, px the page leaves under the strips, which
// the tiles take. The UV of the day from 3, under its sunshine.
function daysClassic(c, w, nMax, cut = 0, rest = 0) {
  const P = c.P, list = forecastDays(c), n = list.length;
  if (n < 2) return '';
  const cw = w / Math.min(n, nMax), wa = cw * n, info = dayFacts(c, list), roomy = cw >= 96, hh = 26;
  // The rain and the wind in the ways of the card, at the foot of the tiles, as in the hours.
  const RW = c.rainOf('classic'), WW = c.windOf('classic'), [RZ, rz] = CLASSIC_ZONE[RW], WZ = WW === 'figures' ? 0 : WIND_H[WW] + 4;
  const over = cut + rest, hasG = WW === 'figures' && over <= 30 && info.some((x) => num(x.gust)), hasUv = list.some((d) => num(d.uv_max) && d.uv_max >= 3);
  const base = (hasG ? 214 : 200) + (hasUv ? 16 : 0) - (WZ ? 18 : 0), H0 = Math.max(base - 52, base - over), H = H0 + RZ + WZ;
  let s = section(c.t(w < 352 ? 'days_title_short' : 'days_title', { n })) + `<div class="defil" data-defil="d"><div class="cols" style="width:${r1(wa)}px;height:${H}px">` +
    list.map((d, i) => stripTile(cw * i, cw, hh, H - hh, tileBg(P, true), 12)).join('') + stripRing(c, cw, H, 13);
  s += stripHeads(c, n, cw, hh, list.map((d) => dayShare(c, d)), list.map((d, i) => {
    const lv = stormOfDay(c, d.date);
    return `${i === 0 ? c.t('today_short') : `${c.dayName(d.date)} ${Number(d.date.slice(8))}`}${lv ? boltInline(13, stormColour(P, lv)) : ''}`;
  }), list.map((d, i) => (i === 0 && !c.dark ? P.accent : stripHeadInk(c))));
  s += `<div class="gr kl" style="top:${hh}px;height:${H0 - hh}px;grid-template-columns:repeat(${n},minmax(0,1fr))">` + list.map((d, i) => {
    const deg = (v, b) => (num(v) ? (b ? `<b style="color:${tempColour(P, v)}">${c.fmt(v)}°</b>` : `<span style="color:${tempColour(P, v)}">${c.fmt(v)}°</span>`) : '');
    const temps = `<span class="kx">${deg(d.tmax, true)}${deg(d.tmin, false)}</span>`;
    let rain = '<span class="kr"></span>';
    if (num(d.snowfall_cm) && d.snowfall_cm >= 1) {
      const col = stripTone(P, 'snow', d.snowfall_cm);
      rain = `<span class="kr" style="color:${col}">${glyph('flocon', 11, col, 2.4)}${c.fmt(d.snowfall_cm)}&nbsp;cm</span>`;
    } else if (num(d.rain_mm)) {
      const wet = d.rain_mm >= 0.5, col = wet ? dayRainTone(c, d) : null;
      const chance = wet && roomy && num(d.rain_probability_pct) ? `<small style="color:${stripTone(P, 'chance', d.rain_probability_pct) || P.t3}">${d.rain_probability_pct}&nbsp;%</small>` : '';
      rain = wet ? `<span class="kr" style="color:${col}">${drop(10, col)}${d.rain_mm < 1 ? c.fmt(d.rain_mm, 1) : c.fmt(d.rain_mm)}&nbsp;mm${chance}</span>`
        : `<span class="kr" style="color:${P.t3};font-weight:500">${c.t('dry')}</span>`;
    }
    // A day without sun in the muted grey of the theme, made to read at 4.5:1 on the tiles (its grey read at 3.9 in the dark theme).
    const sc = num(d.sunshine_h) ? (d.sunshine_h >= 0.05 ? stripTone(P, 'sun', d.sunshine_h) || P.t3 : readableOn(P.t4, stripGrounds(lightPalette(P) ? 'light' : 'dark'))) : null;
    const sun = sc ? `<span class="ks" style="color:${sc}">${sunDot(12, sc)}${sunHoursText(c, d.sunshine_h, cw < 64)}</span>` : '<span class="ks"></span>';
    const uvs = hasUv ? `<span class="kuvl">${uvChip(c, d.uv_max)}</span>` : '';
    const wc = num(d.wind_max) ? stripTone(P, 'wind', d.wind_max) : null;
    const wind = WZ ? '' : `<span class="vt2"${wc ? ` style="color:${wc}"` : ''}>${num(d.wind_max) ? `${num(info[i].deg) ? arrow(9, info[i].deg, wc || P.t3) : ''}${c.fmt(d.wind_max)}<small>${c.t('kmh')}</small>` : ''}</span>`;
    const gc = num(info[i].gust) ? stripTone(P, 'gust', info[i].gust) : null;
    const gust = hasG ? `<small class="kg"${gc ? ` style="color:${gc};font-weight:700"` : ''}>${num(info[i].gust) ? `${c.t('gusts_abbr')} ${c.fmt(info[i].gust)}` : ''}</small>` : '';
    return `<div class="kc kce">${icon(P, wmoKind(d.code), 38)}${temps}${rain}${sun}${uvs}${wind}${gust}</div>`;
  }).join('') + '</div>';
  if (RZ) {
    const id = uid(), start0 = Date.parse(`${list[0].date}T00:00:00Z`) / 1000 - c.offset, xIn = (i, h) => cw * i + 6 + (h / 24) * (cw - 12);
    const xDay = (t) => { const i = Math.floor((t - start0) / 86400), h = ((t - start0) % 86400) / 3600; return xIn(i, h); };
    const hourly = rainAhead(c).map((x) => ({ from: Math.max(x.at, c.now), to: x.at + x.s, r: x.mm / (x.s / 3600) })).filter((q) => q.to > q.from && q.from < start0 + n * 86400);
    s += `<svg class="ov" style="top:${H0}px" width="${r1(wa)}" height="${rz + 2}" viewBox="0 0 ${r1(wa)} ${rz + 2}" aria-hidden="true">${rainWay(c, RW, hourly, xDay, rz, `${id}r`, colClip(n, cw, 6, rz + 2), 2, start0)}</svg>`;
  }
  // The wind in its way without its unit, its direction where the tile has the room (as the clouds).
  if (WZ) s += windOver(c, WW, list.map((d, i) => ({ v: d.wind_max, g: info[i].gust, deg: cw >= 58 ? info[i].deg : null })), cw, wa, H0 + RZ, H);
  return `<div class="bloc aere${c.skyMotion ? ' anim' : ''}">${s}</div></div></div>`;
}

// ------------------------------------------------------------------------------------------------------------- sky style
// The strips of the home page in the sky style (`forecast_style: sky`, asked on 2026-12-13: "the look of Meridien as it is
// today, with the sky drawn, the curve of the sun from sunrise to sunset that fills with the sunshine"; sketch C chosen the same
// day, with the owner's changes: "pack the clouds; the sky goes down over the temperatures and stops before the rain columns,
// which go under the temperature curve with the sunshine; a wider case for the first hour with all its details, at the finest
// step of our API; the aim is to gain in legibility, room and looks"). The drawn sky of the home page of the Meridien screen
// (its ADR 0033, 0039 and 0040), ported from its painter of pixels to SVG, in a case for each hour and each day: a sky that goes
// from night to day with the sunrise and the sunset, grey under the clouds and blue in the sun, darker at the top and lighter at
// its foot; the stars at night, veiled by the clouds; the glow of the dawn and of the dusk; the three layers of clouds (high,
// middle, low), packed in its top, as thick as they cover, white by day and slate at night; under the low clouds what falls, from
// the weather code and the rain of each hour (drops, drizzle, snow, hail, a bolt, fog); the temperatures on it. Under the sky the
// arc of the sun from sunrise to sunset, filled with the light forecast (full in full sun, empty under a covered sky; only where
// the answer gives the light, never guessed from the clouds), and the rain in columns. No weather icon: the sky tells the weather.
// The colours are the screen's: the sky is a picture, the same in the light and the dark themes. The owner's second changes, the
// same day: "the hours at the top, in a small header, as the days; the headers of the hours and the days coloured by their
// sunshine; the sky goes down to just over the wind and covers the bubbles of sunshine, a little larger and more legible; the
// days without today (the hours have it) and one day less in view, for larger cases". The third, after sketches of the rain
// and the wind (A and C chosen): "the rain in shades of blue, orange and red only for very strong rain, without hiding the
// sunshine; the hours of sunshine out of the headers of the days (their colour says them); the wind better integrated, as
// precise".
const SKY = {
  night: '#131D36', grey: '#46566E', blue: '#5FA0E0', shade: '#060A18', veil: '#FFFFFF', star: '#EAF0FF', dawn: '#FF9A4A',
  pale: '#D3DBE6', gold: '#FFC94A', cloudTop: '#FFFFFF', cloudFoot: '#AEBBCB', cloudNight: '#7E8CA6', ground: '#0E1624',
  halo: '#13203A', rainVeil: '#4FA8FF', past: '#0D131D', glass: '#22304A', drop: '#62BCFF', snow: '#FFFFFF', bolt: '#FFD93D',
  mist: '#B4C0CE', text: '#F6F8FB', accent: '#3DDC97', sunGlass: '#8A680F',
  layer: [107 / 255, 148 / 255, 219 / 255], // the opacity of the high, the middle and the low layer
};
// The rows of the two skies, in px from the top of the sky (2026-12-13, the owner's changes to sketch C: "pack the clouds"): the
// middle of the high, the middle and the low layer and their thickness under a full cover, the zone of the signs under them; the
// stars of an hour, the hours a layer is averaged over (an hour is 3 px in the days), the width of the arc of the sun and the scale
// of the symbols (px per unit of the screen).
const SKY_HOURS = { centre: [7, 16, 27], thick: [9, 12, 16], signs: [37, 48], stars: 4, smooth: 1, line: 2.2, u: 0.85 };
const SKY_DAYS = { centre: [8, 19, 32], thick: [11, 15, 20], signs: [44, 57], stars: 1, smooth: 3, line: 2.4, u: 0.9 };
// The height of the arc of the sun at noon, px (2026-12-13, "the bubbles of sunshine a little larger, more legible": 26 and 24 before).
// The band of the sun at the foot of a case, in px (asked on 2026-12-14: the arc is the real height of the sun, so the hours'
// band is taller to read it, down to the 34 px it had (`hoursLeast`) when the page is too tall; the moon's arc, a measure too since
// 2026-12-15, is on the same band).
const SKY_SUN = { hours: 62, hoursLeast: 34, days: 36 };
// The two heights of reference drawn dotted behind the arc: the sun of the highest day of the year here (golden) and of the
// lowest (blue), on the same clock, so that a day reads between its two seasons.
const SKY_SUN_REF = { high: '#FFD27A', low: '#8FB4FF' };
const SUN_REF_CACHE = new Map();
// The heights of those two days (the solstices) every quarter of an hour from midnight, 0 to 1 as `M.height`.
function sunReferences(c, M) {
  const co = c.point.coordinates, key = `${co.lat.toFixed(2)}|${co.lon.toFixed(2)}|${c.offset}`;
  if (!SUN_REF_CACHE.has(key)) {
    if (SUN_REF_CACHE.size > 16) SUN_REF_CACHE.clear();
    const curve = (month) => { const t0 = Date.UTC(2026, month, 21) / 1000 - c.offset, v = []; for (let k = 0; k <= 96; k++) v.push(M.height(t0 + k * 900)); return v; };
    const june = curve(5), december = curve(11), north = co.lat >= 0;
    SUN_REF_CACHE.set(key, { high: north ? june : december, low: north ? december : june });
  }
  return SUN_REF_CACHE.get(key);
}

// The hashes of the screen: the stars of an hour are the same whether the strip is scrolled or not (its trame), the symbols
// under a cloud the same at each drawing (its sous_nuage).
function skyHash(k) {
  k >>>= 0; k ^= k >>> 16; k = Math.imul(k, 0x7FEB352D) >>> 0; k ^= k >>> 15; k = Math.imul(k, 0x846CA68B) >>> 0; k ^= k >>> 16;
  return k >>> 0;
}
function seedHash(a, b, c) {
  let k = (Math.imul(a, 0x9E3779B1) + Math.imul(b, 0x85EBCA6B) + Math.imul(c, 0xC2B2AE35) + 0x27D4EB2F) >>> 0;
  k ^= k >>> 15; k = Math.imul(k, 0x2C1B3C6D) >>> 0; k ^= k >>> 12; k = Math.imul(k, 0x297A2D39) >>> 0; k ^= k >>> 15;
  return k >>> 0;
}
// The sunrise and the sunset of the local day that starts at `start` (to 20 s): {rise, set, up}; `up` says whether the sun is up
// at all that day (a polar day: up without a rise nor a set).
function sunTimes(lat, lon, start) {
  const up = (ts) => sunElevation(lat, lon, ts) > -0.833;
  const edge = (a, b, was) => { while (b - a > 20) { const m = (a + b) / 2; if (up(m) === was) a = m; else b = m; } return Math.round(b); };
  let rise = null, set = null, was = up(start), any = was;
  for (let t = start + 600; t <= start + 86400; t += 600) {
    const u = up(t);
    if (u !== was) { const at = edge(t - 600, t, was); if (u) { if (rise === null) rise = at; } else set = at; }
    was = u; any = any || u;
  }
  return { rise, set, up: any };
}
// The radiation of a clear sky at a height of the sun, as the screen counts it (Haurwitz; nothing under 5°).
const clearAt = (el) => { if (el < 5) return 0; const m = Math.sin(rad(el)); return 1098 * m * Math.exp(-0.059 / m); };

// What the sky of [t0, t1) is made of, hour by hour from the hour before t0 to the hour after t1 (the edges are drawn whole): the
// clouds by level (0 to 1; unknown: 0, nothing drawn), the share of sun (the light of the hour over a clear sky's where the answer
// gives it, else 1 - 0.85 × the middle or low clouds, else a half), whether the light is known, the cover that veils the stars;
// and the local days around, with their sunrise and sunset. The screen's rules (its visuel_ciel72.hpp). null without a place.
function skyModel(c, t0, t1) {
  const co = c.point?.coordinates;
  if (!num(co?.lat) || !num(co?.lon)) return null;
  const sky = skyHours(c), T0 = Math.floor(t0 / 3600) * 3600 - 3600, n = Math.ceil((t1 - T0) / 3600) + 1, hours = [];
  for (let i = 0; i < n; i++) {
    const t = T0 + i * 3600, k = sky.get(t), clear = clearAt(sunElevation(co.lat, co.lon, t + 1800));
    const layer = [k?.high ?? null, k?.mid ?? null, k?.low ?? null];
    const lit = num(k?.sw) && clear > 0, low = Math.max(layer[1] ?? -1, layer[2] ?? -1);
    const share = lit ? clamp(k.sw / clear, 0, 1) : low >= 0 ? clamp(1 - 0.85 * low, 0, 1) : 0.5;
    hours.push({ t, layer: layer.map((v) => v ?? 0), share, lit, cover: Math.max(0, low) });
  }
  const dayOf = (ts) => Date.parse(`${c.dayKey(ts)}T00:00:00Z`) / 1000 - c.offset, days = [];
  for (let d = dayOf(T0 - 43200); d <= T0 + n * 3600 + 86400; d += 86400) days.push({ start: d, ...sunTimes(co.lat, co.lon, d) });
  // Between the middles of two hours: their indexes and the weight of the second (eased, as the screen: an edge has no corner).
  const at = (t) => {
    const x = (t - T0 - 1800) / 3600;
    if (x <= 0) return { i0: 0, i1: 0, f: 0 };
    if (x >= n - 1) return { i0: n - 1, i1: n - 1, f: 0 };
    const i0 = Math.floor(x), f = x - i0;
    return { i0, i1: i0 + 1, f: f * f * (3 - 2 * f) };
  };
  const share = (t) => { const e = at(t); return hours[e.i0].share + (hours[e.i1].share - hours[e.i0].share) * e.f; };
  // The share of sun for the area of the light: only the hours whose light is known; one beside an unknown one holds its half.
  const light = (t) => {
    const e = at(t), a = hours[e.i0], b = hours[e.i1];
    if (a.lit && b.lit) return a.share + (b.share - a.share) * e.f;
    if (a.lit && e.f < 0.5) return a.share;
    if (b.lit && e.f >= 0.5) return b.share;
    return -1;
  };
  // The dawn and the dusk: from night (0) to day (1) in 1 h 24 around the sunrise and the sunset.
  const dawn = (t) => {
    let best = 0;
    for (const d of days) {
      if (d.rise === null || d.set === null) { if (d.up && t >= d.start && t < d.start + 86400) return 1; continue; }
      if (t > d.rise - 2520 && t < d.set + 2520) best = Math.max(best, Math.min(1, (Math.min(t - d.rise, d.set - t) + 2520) / 5040));
    }
    return best;
  };
  const dark = (t) => !days.some((d) => d.rise !== null && d.set !== null && t > d.rise - 1440 && t < d.set + 1440);
  // Whether the sun is up: 0 to 1 (a parabola from the sunrise to the sunset, the same every day: a picture, not a measure; the arc
  // is drawn with `height`, below); -1 down.
  const arc = (t) => { for (const d of days) if (d.rise !== null && d.set !== null && d.set > d.rise && t > d.rise && t < d.set) { const x = (t - d.rise) / (d.set - d.rise); return 4 * x * (1 - x); } return -1; };
  // The real height of the sun (`elev`, in degrees) and its share of the highest it ever goes here (`ref`, the solstice's), 0 to 1,
  // 0 under the horizon: the arc of the sun is drawn with it, a measure (the parabola `arc` only says whether the sun is up).
  const ref = Math.min(90, 90 - Math.abs(co.lat) + 23.44), elev = (t) => sunElevation(co.lat, co.lon, t), height = (t) => clamp(elev(t) / ref, 0, 1);
  return { T0, n, hours, days, at, share, light, dawn, dark, arc, ref, elev, height };
}

// What falls under the cloud in an hour, the screen's rules (its sous_nuage::classer): what the weather code says, at least as
// strong as the rain measured (0.1, 0.43 and 3.7 mm/h); a rain without a code is rain; fog from the code; a storm's bolt.
// {p: rain|drizzle|snow|mix|hail|'' , n: 0 to 3, fog: 0 or 1, bolt}; for the drops of the sky style (`skyDrops`), `k`, the level of
// the rain on the scale of the legend (0 drizzle, 1 light under 1 mm/h, 2 moderate under 4, 3 heavy under 16, 4 very heavy; at
// least the one of its code), and `tone`, its colour (`skyRainColour` of the rain, or of the least of its level).
function signOf(code, mm) {
  const s = { p: '', n: 0, fog: 0, bolt: false };
  const by = { 51: ['drizzle', 1], 56: ['drizzle', 1], 53: ['drizzle', 2], 55: ['drizzle', 3], 57: ['drizzle', 3], 61: ['rain', 1], 66: ['rain', 1],
    80: ['rain', 1], 63: ['rain', 2], 81: ['rain', 2], 65: ['rain', 3], 67: ['rain', 3], 82: ['rain', 3], 71: ['snow', 1], 77: ['snow', 1],
    85: ['snow', 1], 73: ['snow', 2], 75: ['snow', 3], 86: ['snow', 3], 95: ['rain', 2], 96: ['hail', 2], 97: ['rain', 3], 99: ['hail', 3] }[code];
  if (code === 45 || code === 48) s.fog = 1;
  if (code >= 95 && code <= 99) s.bolt = true;
  const lvl = !num(mm) || mm < 0.1 ? 0 : mm < 0.43 ? 1 : mm < 3.7 ? 2 : 3;
  if (by) { s.p = by[0]; s.n = Math.max(by[1], lvl); } else if (lvl) { s.p = 'rain'; s.n = lvl; }
  if (s.p === 'drizzle') { s.k = 0; s.tone = DRIZZLE; }
  if (s.p === 'rain') {
    const r = num(mm) ? mm : 0, k = Math.max(DROP_FROM.reduce((v, m, i) => (i && r >= m ? i : v), 1), by ? Math.min(3, by[1]) : 1);
    s.k = k; s.tone = mix(skyRainColour(Math.max(r, DROP_FROM[k])), '#FFFFFF', k < 4 ? 0.12 : 0);
  }
  return s;
}
const sameSign = (a, b) => a.p === b.p && a.n === b.n && a.fog === b.fog && a.bolt === b.bolt && a.k === b.k && a.tone === b.tone;
// The weather code of each hour (`code_hourly`) and its rain (`rain_hourly`, mm in the hour = mm/h), by the start of the hour.
function hourCodes(c) {
  const out = new Map(), ch = c.point?.code_hourly, rh = c.point?.rain_hourly;
  const series = (s, key) => (num(s?.start_utc) && Array.isArray(s[key]) ? { at: s.start_utc, step: (num(s.interval_minutes) && s.interval_minutes > 0 ? s.interval_minutes : 60) * 60, v: s[key] } : null);
  const code = series(ch, 'code'), rain = series(rh, 'mm_per_step');
  if (code) code.v.forEach((v, i) => { if (num(v)) { const t = code.at + i * code.step; out.set(t, { ...(out.get(t) || {}), code: v }); } });
  if (rain) rain.v.forEach((v, i) => { if (num(v)) { const t = rain.at + i * rain.step; out.set(t, { ...(out.get(t) || {}), mm: v / (rain.step / 3600) }); } });
  if (!code) for (const h of currentHours(c)) if (num(h.time_utc)) out.set(h.time_utc, { code: h.weather_code, mm: h.precipitation_mm, ...(out.get(h.time_utc) || {}) });
  return out;
}
// The symbols of a zone under the cloud, w × h px (the screen's sous_nuage::pour_chaque_symbole): rows half a step apart one row
// in two, a share of their places drawn by a stable seed (45, 70, 95 % by strength), each symbol whole inside the zone; at least
// one when one fits. `u`: px per unit of the screen.
const SIGN_GRID = { rain: [8.5, 8, 2.5, 4, 3.8], drizzle: [6.5, 8, 1.6, 1.6, 1.6], snow: [11, 10, 3.7, 3.7, 3.7], hail: [8.5, 8, 2.8, 2.8, 2.8] };
function signSeeds(p, strength, w, h, u, seed) {
  const g = SIGN_GRID[p] || SIGN_GRID.rain, [sx, sy, dl, dh, db] = g.map((v) => v * u), dens = [0, 450, 700, 950][strength] || 0;
  if (!dens || w < 2 * dl || h < dh + db) return [];
  const rows = Math.floor((h - dh - db) / sy) + 1, y0 = dh + (h - dh - db - (rows - 1) * sy) / 2;
  const free = w - 2 * dl, places = Math.floor(free / sx) + 1, x0 = dl + (free - (places - 1) * sx) / 2, out = [];
  for (let r = 0; r < rows; r++) {
    for (let j = 0; j < places; j++) {
      let x = x0 + j * sx + (r % 2) * (sx / 2);
      if (x > w - dl || seedHash(seed, r, j) % 1000 >= dens) continue;
      x = clamp(x + (((seedHash(seed + 7, j, r) % 1000) - 500) * sx * 3) / 10000, dl, w - dl);
      out.push({ r, x, y: y0 + r * sy });
    }
  }
  if (!out.length) out.push({ r: 0, x: w / 2, y: y0 + Math.floor(rows / 2) * sy });
  return out;
}
// One symbol, centred on (x, y): a drop, a dot of drizzle, a flake, a grain of hail.
function signSymbol(kind, x, y, u) {
  if (kind === 'drop') {
    const r = 2.6 * u, yc = y + 1.4 * u;
    return `<path d="M${r1(x)} ${r1(y - 4.2 * u)}L${r1(x - r)} ${r1(yc)}A${r1(r)} ${r1(r)} 0 0 0 ${r1(x + r)} ${r1(yc)}Z" fill="${SKY.drop}"/>`;
  }
  if (kind === 'dot') return `<circle cx="${r1(x)}" cy="${r1(y)}" r="${r1(Math.max(0.8, 1.5 * u))}" fill="${mix(SKY.drop, SKY.snow, 0.5)}"/>`;
  if (kind === 'flake') {
    const r = 3.4 * u, a = r * 0.866, b = r / 2;
    return `<path d="M${r1(x)} ${r1(y - r)}V${r1(y + r)}M${r1(x - a)} ${r1(y - b)}L${r1(x + a)} ${r1(y + b)}M${r1(x - a)} ${r1(y + b)}L${r1(x + a)} ${r1(y - b)}" stroke="${SKY.snow}" stroke-width="${r1(Math.max(1, 1.5 * u))}" stroke-linecap="round"/>`;
  }
  const r = 2 * u;
  return `<circle cx="${r1(x)}" cy="${r1(y)}" r="${r1(r + 0.8)}" fill="${SKY.drop}"/><circle cx="${r1(x)}" cy="${r1(y)}" r="${r1(r)}" fill="${SKY.snow}"/>`;
}
// The rain under the clouds of the sky style (sketch A of 2026-12-13, the owner: "more graphic, prettier, that tells the amount"):
// drops that grow, crowd and darken with the rain, in the colours of the legend (blues, orange from 16 mm/h, red from 32), a dark
// rim and a light glint on each; the drizzle in fine pale dots. By level (`signOf`'s `k`): from what rain (mm/h), the size of a
// drop and the room between two (in units of the screen), the share of the places drawn (%), the time of its fall to the ground
// when the sky moves (s; the owner: "slower, classy", then on the same day "and if the drops went down to the ground?": sketch A of
// drawing 13, the row kept still, the fall from it to the ground when moving).
const DROP_FROM = [0, 0.1, 1, 4, 16], DROP_SIZE = [0, 2, 2.5, 3, 3.5], DROP_STEP = [0, 11, 9, 8, 7], DROP_SHARE = [0, 55, 75, 95, 100];
// The time of a fall, by level: slow, slower when it rains less (the owner, 2026-12-13: "slower animations"; 1.6 times the first).
const DROP_DOWN = [5.4, 4.8, 4.2, 3.5, 3], DRIZZLE = '#BFE0FF', DROP_RIM = '#0B1426';
// The places of a zone w × h px: rows half a step apart one in two, a share of them drawn by a stable seed, at least one; each
// with a phase (0 to 1) for its fall.
function dropPlaces(w, h, sx, sy, share, seed, mx, my) {
  const out = [], rows = Math.max(1, Math.floor((h - 2 * my) / sy) + 1), free = w - 2 * mx;
  if (free < 0) return out;
  const n = Math.floor(free / sx) + 1, x0 = mx + (free - (n - 1) * sx) / 2, y0 = my + (h - 2 * my - (rows - 1) * sy) / 2;
  for (let r = 0; r < rows; r++) for (let j = 0; j < n; j++) {
    const x = x0 + j * sx + (r % 2 ? sx / 2 : 0);
    if (x > w - mx || seedHash(seed, r, j) % 1000 >= share * 10) continue;
    out.push({ x: x + (((seedHash(seed + 3, j, r) % 100) - 50) * sx) / 400, y: y0 + r * sy, d: (seedHash(seed + 9, r, j) % 1000) / 1000 });
  }
  if (!out.length) out.push({ x: w / 2, y: h / 2, d: 0 });
  return out;
}
// One drop, its point up at (x, y - 1.75 r), its belly of radius r.
function skyDrop(x, y, r, col) {
  const yc = y + r * 0.55, top = y - r * 1.75;
  return `<path d="M${r1(x)} ${r1(top)}C${r1(x + r * 0.35)} ${r1(top + r * 0.9)} ${r1(x + r)} ${r1(yc - r * 0.55)} ${r1(x + r)} ${r1(yc)}A${r1(r)} ${r1(r)} 0 0 1 ${r1(x - r)} ${r1(yc)}C${r1(x - r)} ${r1(yc - r * 0.55)} ${r1(x - r * 0.35)} ${r1(top + r * 0.9)} ${r1(x)} ${r1(top)}Z" fill="${col}" stroke="${DROP_RIM}" stroke-opacity=".45" stroke-width=".7"/>` +
    (r >= 2 ? `<ellipse cx="${r1(x - r * 0.38)}" cy="${r1(yc - r * 0.15)}" rx="${r1(r * 0.24)}" ry="${r1(r * 0.42)}" fill="#FFFFFF" fill-opacity=".6"/>` : '');
}
// The rain or the drizzle of a zone (x, y, w, h) in drops of its level. `gy` (the sky moving): each drop leaves its place in the
// row and falls to the ground at `gy`, where it fades, in the time of its level and at its own phase (`vcfall`, in the style of the
// card); null (still): the drops stay in their row.
function skyDrops(s, x, y, w, h, u, seed, gy = null) {
  const T = DROP_DOWN[s.k];
  const fall = (py, d, el) => (gy === null ? el : `<g style="--d:${r1(gy - 3 - py)}px;animation:vcfall ${T}s linear ${r1(-d * T * 10) / 10}s infinite">${el}</g>`);
  if (s.k === 0) return dropPlaces(w, h, 6 * u, 5 * u, 55, seed, 2, 2).map((q) => fall(y + q.y, q.d, `<circle cx="${r1(x + q.x)}" cy="${r1(y + q.y)}" r="${r1(1.05 * u)}" fill="${DRIZZLE}" fill-opacity=".85"/>`)).join('');
  const r = DROP_SIZE[s.k] * u;
  return dropPlaces(w, h + 2, DROP_STEP[s.k] * u, 6.5 * u, DROP_SHARE[s.k], seed, r + 1, r * 1.1).map((q) => fall(y + q.y, q.d, skyDrop(x + q.x, y + q.y, r, s.tone))).join('');
}
// Where the falling drops give way (sketch A of drawing 13): a mask over the drawing (`wa` × `H` px), clear but for a soft lane
// along each curve of the temperatures (`lines`, path data) and a soft box on each figure and each time written on the sky
// (`boxes`), so that no drop runs through them.
function fallMask(id, wa, H, lines, boxes) {
  const lane = (d) => `<path d="${d}" fill="none" stroke="#000" stroke-opacity=".5" stroke-width="22" stroke-linecap="round" stroke-linejoin="round"/><path d="${d}" fill="none" stroke="#000" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"/>`;
  const box = (q) => `<rect x="${r1(q.x - 3)}" y="${r1(q.y - 3)}" width="${r1(q.w + 6)}" height="${r1(q.h + 6)}" rx="6" fill="#000" fill-opacity=".5"/><rect x="${r1(q.x)}" y="${r1(q.y)}" width="${r1(q.w)}" height="${r1(q.h)}" rx="4" fill="#000"/>`;
  return `<defs><mask id="${id}" maskUnits="userSpaceOnUse" x="0" y="0" width="${r1(wa)}" height="${r1(H)}"><rect width="${r1(wa)}" height="${r1(H)}" fill="#fff"/>` +
    lines.map(lane).join('') + boxes.map(box).join('') + '</mask></defs>';
}
const BOLT_X = [15, -40, -4, -20, 42, 6, 26], BOLT_Y = [-80, 10, 10, 80, -14, -14, -80];
const boltAt = (x, y, k, col = SKY.bolt) => `<polygon points="${BOLT_X.map((v, i) => `${r1(x + (v / 10) * k)},${r1(y + (BOLT_Y[i] / 10) * k)}`).join(' ')}" fill="${col}" stroke="${mix(col, '#000000', 0.6)}" stroke-width="1" stroke-linejoin="round"/>`;
// The signs of a run of hours with the same sign in a zone (x, y, w, h); fog as a veil and dashes on the horizon (`fy`, `fh`);
// the rain and the drizzle in drops of their level (`skyDrops`); the bolt of a storm in the clouds, around `cy` (the owner,
// 2026-12-13: "the lightning in the clouds"), else in the zone. `motion` (`sky_animation`): the bolt lights its cloud now and
// then, and the drops fall to the ground, into `falls` ({ s, gy }: the drops, the ground; drawn under the arcs, see `skyPaint`'s
// `fall`) rather than here.
// The flash of a bolt (`sky_animation`): a soft glow of the cloud around it, now and then.
function boltFlash(x, y, seed) {
  const gid = uid();
  return `<defs><radialGradient id="${gid}"><stop offset="0" stop-color="#FFF3B0"/><stop offset=".45" stop-color="#FFF3B0" stop-opacity=".55"/><stop offset="1" stop-color="#FFF3B0" stop-opacity="0"/></radialGradient></defs>` +
    `<circle cx="${r1(x)}" cy="${r1(y)}" r="20" fill="url(#${gid})" opacity="0" style="animation:vcflash 10s ease-out ${r1(-(seed % 11) * 0.9)}s infinite"/>`;
}
function signsIn(s, x, y, w, h, u, seed, fy, fh, motion = false, falls = null, cy = null) {
  let out = '';
  if (s.fog) {
    out += `<rect x="${r1(x)}" y="${r1(fy)}" width="${r1(w)}" height="${r1(fh)}" rx="3" fill="${SKY.mist}" fill-opacity=".17"/>`;
    const dash = Math.max(3, 7 * u), gap = Math.max(2, 4 * u), m = 2 * u;
    for (let r = 0; r < 2; r++) {
      const ly = fy + fh - fh * (0.25 + 0.27 * r);
      for (let a = m + (r % 2) * 4 * u; a + 1 <= w - m; a += dash + gap) out += `<line x1="${r1(x + a)}" y1="${r1(ly)}" x2="${r1(x + Math.min(a + dash, w - m))}" y2="${r1(ly)}" stroke="${mix(SKY.mist, SKY.text, 0.5)}" stroke-opacity=".74" stroke-width="${r1(Math.max(1, 1.5 * u))}" stroke-linecap="round"/>`;
    }
  }
  if ((s.p === 'rain' || s.p === 'drizzle') && motion && falls) falls.s += skyDrops(s, x, y, w, h, u, seed, falls.gy);
  else if (s.p === 'rain' || s.p === 'drizzle') out += skyDrops(s, x, y, w, h, u, seed);
  else if (s.p && s.n) {
    const shape = (r) => (s.p === 'drizzle' ? 'dot' : s.p === 'snow' ? 'flake' : s.p === 'hail' ? 'hail' : s.p === 'mix' && r % 2 ? 'flake' : 'drop');
    for (const q of signSeeds(s.p === 'mix' ? 'snow' : s.p, s.n, w, h, u, seed)) out += signSymbol(shape(q.r), x + q.x, y + q.y, u);
  }
  const by = cy ?? y + h / 2;
  if (s.bolt && motion) out += boltFlash(x + w / 2, by, seed);
  if (s.bolt) out += boltAt(x + w / 2, by, (cy === null ? Math.min(u * 1.15, h / 18) : u) * SKY_BOLT_K, skyBoltColour(s.lv));
  return out;
}

// The sky of [t0, t1) in an SVG, in the cases of `clip`: x = `x0` + (t - t0) × `pps` (px per second); the sky from `top` down to
// its foot `hs` px lower (the temperatures, then the arc of the sun on the line `sun.base`, `sun.h` px high at noon, and the rain
// beside it are drawn on it), the ground under it to `bottom`. `g`: the rows of the clouds and the signs (SKY_HOURS,
// SKY_DAYS); `past`: today's past, dimmed, before that time; `under`: the rain at the foot of the sky (`rainCurtain`). The
// drawing order is the screen's: the sky and its two veils, the stars, the glow of the dawn and the dusk on the foot of the sky,
// the veil of the rain, the three layers, the foot, then the ground, the drops falling to it (`fall`, the sky moving), the light
// in the arc of the sun, the rain over it and the strokes of the arc over the rain, the past.
// The path of the moon in the sky style, as the sun's (asked on 2026-12-13; sketch B, "moonlight"): from its rise to its set, an arc
// a little lower than the sun's with its top at the transit (two half parabolas: the transit is not always halfway), filled in silver
// dots with the moonlight to expect (its lit part, less the middle and low clouds, at night only); at the top, the disc in its phase,
// lit on the side seen from the place. From the passes the API computes (`moon.passes`): nothing is drawn without them, nor for a
// pass without a rise or a set (far north or south).
const MOON = { lit: '#EFE9CF', dark: '#202A44', line: '#A3B6FF', glow: '#DCE6FF' };
function moonPasses(c) {
  const list = c.point?.moon?.passes;
  if (!Array.isArray(list)) return [];
  return list
    .filter((p) => num(p?.rise_utc) && num(p.transit_utc) && num(p.set_utc) && num(p.illuminated) && p.rise_utc < p.transit_utc && p.transit_utc < p.set_utc)
    .map((p) => ({ rise: p.rise_utc, top: p.transit_utc, set: p.set_utc, alt: num(p.altitude_deg) && p.altitude_deg > 0 ? Math.min(90, p.altitude_deg) : null, lit: clamp(p.illuminated, 0, 1), psi: num(p.bright_limb_deg) ? p.bright_limb_deg : p.waxing ? 90 : 270 }));
}
const moonShape = (p, t) => {
  if (t <= p.rise || t >= p.set) return 0;
  const k = t < p.top ? (p.top - t) / (p.top - p.rise) : (t - p.top) / (p.set - p.top);
  return 1 - k * k;
};
// The real height of the moon, 0 to 1 of the highest the sun goes here in the year (`M.ref`, the same scale as the sun's arc, so that
// the two are read against each other), 0 at its rise and its set. The API gives its height at the transit (`altitude_deg`); between,
// the sine of its height is the one of the transit times (cos H - cos H0) / (1 - cos H0), H its hour angle, which turns 14.49 degrees
// an hour, H0 its value at the rise and at the set (half the time from one to the other): the height of a body of a fixed
// declination, to 0.75 degree of astronomy-engine's on four passes of Lorient (24/12, 30/06, 10/12, 03/09). A pass of an answer
// without `altitude_deg` keeps the old picture (two half parabolas, four fifths of the band). It is not held at the top of the band:
// the moon goes up to 28.6 degrees from the equator against the sun's 23.44, so a high moon (a full moon in winter) goes a tenth
// over the band, and its disc stays on its arc (held in the band, it sat under the arc's top: asked by the owner, 2026-12-15).
const MOON_TURN = (14.49 * Math.PI) / 180 / 3600; // radians a second
function moonHeight(M, p, t) {
  if (t <= p.rise || t >= p.set) return 0;
  const up = t < p.top, half = up ? p.top - p.rise : p.set - p.top, k = (up ? p.top - t : t - p.top) / half;
  if (p.alt === null) return moonShape(p, t) * 0.8;
  const h0 = Math.min(Math.PI * 0.999, MOON_TURN * half), den = 1 - Math.cos(h0);
  if (den < 1e-3) return moonShape(p, t) * (p.alt / M.ref);
  const u = (Math.cos(h0 * k) - Math.cos(h0)) / den;
  return clamp((Math.asin(clamp(Math.sin(rad(p.alt)) * u, 0, 1)) * 180) / Math.PI / M.ref, 0, 1.2);
}
// The disc in its phase: the lit part turned to `psi` (degrees clockwise from the top), the rest dark; a halo as bright as `glow`.
function moonFace(cx, cy, r, p, glow, gid) {
  const k = 1 - 2 * p.lit, rx = Math.abs(k) * r;
  const d = `M${r1(cx)} ${r1(cy - r)} A${r1(r)} ${r1(r)} 0 0 1 ${r1(cx)} ${r1(cy + r)} A${r1(rx)} ${r1(r)} 0 0 ${k > 0 ? 0 : 1} ${r1(cx)} ${r1(cy - r)}Z`;
  const halo = glow > 0.02 ? `<circle cx="${r1(cx)}" cy="${r1(cy)}" r="${r1(r * 2.8)}" fill="url(#${gid})" opacity="${r1(glow * 100) / 100}"/>` : '';
  return `<g class="sk-moon">${halo}<circle cx="${r1(cx)}" cy="${r1(cy)}" r="${r1(r)}" fill="${MOON.dark}" fill-opacity=".9"/>` +
    `<path d="${d}" fill="${MOON.lit}" transform="rotate(${r1(p.psi - 90)} ${r1(cx)} ${r1(cy)})"/>` +
    `<circle cx="${r1(cx)}" cy="${r1(cy)}" r="${r1(r)}" fill="none" stroke="${MOON.lit}" stroke-opacity=".5" stroke-width=".8"/></g>`;
}
// The moon of one call of `skyPaint`: its gradients and pattern, its arcs (under the fill of the sun), the dots of its rise and set
// (over the arc of the sun) and the discs (over the cases, outside their clip: a disc at the edge of a case is not cut in half).
function moonPaint(c, M, o, v) {
  const passes = moonPasses(c).filter((p) => v.xOf(p.set) >= v.X1 && v.xOf(p.rise) <= v.X2);
  if (!passes.length) return { defs: '', arcs: '', dots: '', discs: '' };
  const { xOf, x0, pps, wa, u, id, hourPx } = v, base = o.sun.base, Hm = o.sun.h, rD = hourPx > 10 ? 7 : 5.5, step = clamp(4 / pps, 300, 1800);
  const cover = (t) => { const e = M.at(t); return M.hours[e.i0].cover + (M.hours[e.i1].cover - M.hours[e.i0].cover) * e.f; };
  const seen = (p, t) => p.lit * (1 - 0.95 * cover(t)) * (1 - M.dawn(t));
  let defs = `<radialGradient id="${id}mg"><stop offset="0" stop-color="${MOON.glow}" stop-opacity=".75"/><stop offset=".45" stop-color="${MOON.glow}" stop-opacity=".22"/><stop offset="1" stop-color="${MOON.glow}" stop-opacity="0"/></radialGradient>` +
    `<pattern id="${id}mp" width="4" height="4" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".8" fill="${MOON.lit}"/><circle cx="3" cy="3" r=".8" fill="${MOON.lit}" fill-opacity=".7"/></pattern>`;
  let arcs = '', dots = '', discs = '';
  passes.forEach((p, j) => {
    const ts = [];
    for (let t = p.rise; t < p.set; t += Math.min(step, (p.set - p.rise) / 16)) ts.push(t);
    ts.push(p.top, p.set);
    ts.sort((a, b) => a - b);
    const at = (t) => r1(clamp((t - p.rise) / (p.set - p.rise), 0, 1) * 100);
    const fill = smooth(ts.map((t) => ({ x: xOf(t), y: base - moonHeight(M, p, t) * Hm * seen(p, t) })));
    arcs += `<path d="M${r1(xOf(p.rise))} ${r1(base)} ${fill.replace(/^M/, 'L')} L${r1(xOf(p.set))} ${r1(base)}Z" fill="url(#${id}mp)" opacity=".9"/>`;
    // The arc brighter where the moon is seen, fainter under the clouds and by day.
    defs += `<linearGradient id="${id}mb${j}" gradientUnits="userSpaceOnUse" x1="${r1(xOf(p.rise))}" x2="${r1(xOf(p.set))}" y1="0" y2="0">` +
      leanStops(ts.map((t) => [at(t), `stop-color="${MOON.line}" stop-opacity="${r1((0.4 + 0.6 * clamp(seen(p, t) / Math.max(p.lit, 0.01), 0, 1)) * 100) / 100}"`])) + '</linearGradient>';
    arcs += `<path class="sk-moon" d="${smooth(ts.map((t) => ({ x: xOf(t), y: base - moonHeight(M, p, t) * Hm })))}" fill="none" stroke="url(#${id}mb${j})" stroke-width="${r1(1.6 * u)}" stroke-linecap="round"/>`;
    for (const e of [p.rise, p.set]) dots += `<circle cx="${r1(xOf(e))}" cy="${r1(base)}" r="2.4" fill="${MOON.lit}" stroke="${SKY.halo}" stroke-width="1"/>`;
    const xt = xOf(p.top);
    if (xt >= x0 - 0.5 && xt <= x0 + wa + 0.5) {
      // The disc on the top of its arc, whatever its height (over the band for a moon higher than the sun's highest day).
      const yd = base - moonHeight(M, p, p.top) * Hm;
      discs += moonFace(xt, yd, rD, p, seen(p, p.top), `${id}mg`);
      // Its height at the transit in degrees, beside the disc, where the hours write the sun's (`o.sun.marks`).
      if (o.sun.marks && p.alt !== null) discs += `<text x="${r1(xt + rD + 3)}" y="${r1(yd + 3.2 * u)}" font-size="${r1(9 * u)}" font-weight="700" fill="${MOON.line}" fill-opacity=".95">${Math.round(p.alt)}\u00b0</text>`;
    }
  });
  return { defs, arcs, dots, discs };
}

// The degrees of the graduations of the arc of the sun in the hours of the drawn sky.
const SKY_MARKS = [30, 60];
// The figures of those graduations, in the case of now (the first, `w1` wide) only, each just over its line: 4 px inside the left
// edge of the case (it starts 2 px in), else inside its right one where a figure written on the sky (`taken`: the light of the hour,
// the temperature, the rain) or the figure before it is there, else none (its line says it). They were written at the start of the
// lines, an hour and 40 px left of the case, and never seen (on the owner's card, 2026-12-20).
function skyMarks(M, base, band, w1, u, taken) {
  const fs = 7.5 * u, fw = 3 * 0.6 * fs; // two digits and the degree sign, at most
  let s = '';
  for (const deg of SKY_MARKS) {
    if (deg >= M.ref - 2) continue;
    const yy = base - (deg / M.ref) * band, box = (x) => ({ x: x - 2, y: yy - 2 - fs - 2, w: fw + 4, h: fs + 7 }); // 5 px under its foot
    const free = (x) => { const a = box(x); return !taken.some((b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h); };
    const x = [6, w1 - 6 - fw].find(free);
    if (x === undefined) continue;
    s += `<text x="${r1(x)}" y="${r1(yy - 2)}" font-size="${r1(fs)}" fill="#fff" fill-opacity=".6">${deg}\u00b0</text>`;
    taken.push(box(x));
  }
  return s;
}
function skyPaint(c, M, o) {
  const { id, t0, pps, wa, top, hs, g } = o, x0 = o.x0 || 0, u = g.u, yh = top + hs, xOf = (t) => x0 + (t - t0) * pps;
  const hourPx = 3600 * pps, pad = hourPx + 40, X1 = x0 - pad, X2 = x0 + wa + pad, off = (x) => r1(clamp((x - X1) / (X2 - X1), 0, 1) * 100);
  const inView = (t) => { const x = xOf(t); return x > X1 && x < X2; };
  // The colour of the sky at each moment: grey to blue with the share of sun, night to day with the dawn and the dusk; its stops at
  // the middle of each hour and around each sunrise and sunset (the dawn is straight from one to the next).
  const marks = M.hours.map((h) => h.t + 1800).filter(inView);
  for (const d of M.days) for (const e of [d.rise, d.set]) if (e !== null) for (const k of [-2520, -1260, 0, 1260, 2520]) if (inView(e + k)) marks.push(e + k);
  marks.sort((a, b) => a - b);
  const tint = (t) => mix(SKY.night, mix(SKY.grey, SKY.blue, clamp(M.share(t), 0, 1)), M.dawn(t));
  const stops = (f) => leanStops(marks.map((t) => [off(xOf(t)), f(t)]));
  const band = (y, h, fill, more = '') => `<rect x="${r1(X1)}" y="${r1(y)}" width="${r1(X2 - X1)}" height="${r1(Math.max(0, h))}" fill="${fill}"${more}/>`;
  let defs = `<linearGradient id="${id}bg" gradientUnits="userSpaceOnUse" x1="${r1(X1)}" x2="${r1(X2)}" y1="0" y2="0">${stops((t) => `stop-color="${tint(t)}"`)}</linearGradient>` +
    `<linearGradient id="${id}sh" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${SKY.shade}" stop-opacity=".4"/><stop offset=".62" stop-color="${SKY.shade}" stop-opacity="0"/><stop offset=".62" stop-color="${SKY.veil}" stop-opacity="0"/><stop offset="1" stop-color="${SKY.veil}" stop-opacity=".12"/></linearGradient>` +
    `<linearGradient id="${id}dy" gradientUnits="userSpaceOnUse" x1="${r1(X1)}" x2="${r1(X2)}" y1="0" y2="0">${stops((t) => `stop-color="#fff" stop-opacity="${r1(M.dawn(t) * 100) / 100}"`)}</linearGradient>` +
    `<mask id="${id}dm" maskUnits="userSpaceOnUse" x="${r1(X1)}" y="${r1(top - 2)}" width="${r1(X2 - X1)}" height="${r1(hs + 4)}" style="mask-type:alpha">${band(top - 2, hs + 4, `url(#${id}dy)`)}</mask>` +
    `<radialGradient id="${id}gl"><stop offset="0" stop-color="${SKY.dawn}"/><stop offset="1" stop-color="${SKY.dawn}" stop-opacity="0"/></radialGradient>` +
    `<linearGradient id="${id}li" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${r1(o.sun.base - o.sun.h)}" y2="${r1(o.sun.base)}"><stop offset="0" stop-color="${SKY.gold}" stop-opacity=".74"/><stop offset="1" stop-color="${SKY.gold}" stop-opacity=".23"/></linearGradient>` +
    `<linearGradient id="${id}su" gradientUnits="userSpaceOnUse" x1="${r1(X1)}" x2="${r1(X2)}" y1="0" y2="0">${stops((t) => `stop-color="${mix(SKY.pale, SKY.gold, clamp(M.share(t), 0, 1) ** 0.6)}"`)}</linearGradient>` +
    [['rv', SKY.rainVeil], ['rn', SKY.shade]].map(([k, col]) => `<linearGradient id="${id}${k}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".15"/><stop offset=".35" stop-color="${col}"/><stop offset="1" stop-color="${col}" stop-opacity=".55"/></linearGradient>`).join('');
  let s = band(top, hs, `url(#${id}bg)`) + band(top, hs, `url(#${id}sh)`);
  // The stars of the dark hours, veiled by the middle and low clouds.
  M.hours.forEach((h, i) => {
    const mid = h.t + 1800, veil = 1 - 0.95 * h.cover;
    if (!inView(mid) || veil < 0.12 || !M.dark(mid)) return;
    const abs = ((M.T0 / 3600 + i) & 0xffffff) >>> 0;
    for (let k = 0; k < g.stars; k++) {
      const key = (abs * 16 + k * 4) >>> 0, xf = skyHash(key) & 255, yf = skyHash(key + 1) & 255, rf = skyHash(key + 2) & 255, af = skyHash(key + 3) & 255;
      s += `<circle cx="${r1(xOf(h.t + (xf * 3600) / 256))}" cy="${r1(top + 3 + (yf / 255) * (hs - 10))}" r="${r1((0.8 + (0.9 * rf) / 255) * u)}" fill="${SKY.star}" fill-opacity="${r1((0.3 + (0.55 * af) / 255) * veil * 100) / 100}"/>`;
    }
  });
  // The glow of the dawn and the dusk: half an ellipse on the foot of the sky, paler under the clouds.
  for (const d of M.days) for (const e of [d.rise, d.set]) {
    if (e === null || d.rise === null || d.set === null) continue;
    const rx = Math.max(hourPx * 1.6, 14), x = xOf(e);
    if (x < X1 - rx || x > X2 + rx) continue;
    const h = M.hours[M.at(e).i0], op = (0.2 + 0.6 * (1 - 0.8 * h.cover)) * 0.547;
    s += `<ellipse cx="${r1(x)}" cy="${r1(yh)}" rx="${r1(rx)}" ry="${r1(Math.min(rx * 0.45, hs * 0.6))}" fill="url(#${id}gl)" opacity="${r1(op * 100) / 100}"/>`;
  }
  // The veil of the rain under the low cloud, 13 to 40 % with its strength: blue by day, as the screen's; at night the shade of the
  // sky (2026-12-13, the owner: "when it rains at night, the sky clears up?"), so that a rainy night is darker, not lighter; in
  // between, the two by the dawn.
  for (const b of o.rain || []) {
    if (!(b.r >= 0.1)) continue;
    const k = clamp(Math.log2(b.r / 0.05) / Math.log2(640), 0, 1), xa = xOf(b.from), xb = xOf(b.to);
    if (xb < X1 || xa > X2) continue;
    const op = 0.13 + 0.27 * k, day = clamp(M.dawn((b.from + b.to) / 2), 0, 1);
    for (const [key, f] of [['rv', day], ['rn', 1 - day]]) {
      if (f * op >= 0.01) s += `<rect x="${r1(xa)}" y="${r1(top + g.centre[2])}" width="${r1(xb - xa)}" height="${r1(hs - g.centre[2])}" fill="url(#${id}${key})" opacity="${r1(op * f * 100) / 100}"/>`;
    }
  }
  const MP = moonPaint(c, M, o, { xOf, X1, X2, x0, pps, wa, u, id, hourPx });
  defs += MP.defs;
  // The three layers: as thick as they cover (half of it each side of their row), eased from the middle of one hour to the next;
  // averaged over `g.smooth` hours (the days: an hour is 3 px there).
  for (let k = 0; k < 3; k++) {
    const v = M.hours.map((h, i) => { let a = 0, m = 0; for (let j = i - (g.smooth >> 1); j <= i + (g.smooth >> 1); j++) if (j >= 0 && j < M.n) { a += M.hours[j].layer[k]; m++; } return m ? a / m : 0; });
    const dem = v.map((x) => (x > 0.03 ? 0.6 : (x / 0.03) * 0.6) + (x * g.thick[k]) / 2), most = Math.max(...dem);
    if (most <= 0) continue;
    const cy = top + g.centre[k], xs = M.hours.map((h) => xOf(h.t + 1800));
    let d = '';
    for (let a = 0; a < M.n - 1; a++) {
      if (!(dem[a] > 0 || dem[a + 1] > 0)) continue;
      let b = a;
      while (b < M.n - 1 && (dem[b] > 0 || dem[b + 1] > 0)) b++;
      if (xs[b] >= X1 && xs[a] <= X2) {
        let p = `M${r1(xs[a])} ${r1(cy - dem[a])}`;
        for (let i = a; i < b; i++) { const h3 = (xs[i + 1] - xs[i]) / 3; p += `C${r1(xs[i] + h3)} ${r1(cy - dem[i])} ${r1(xs[i + 1] - h3)} ${r1(cy - dem[i + 1])} ${r1(xs[i + 1])} ${r1(cy - dem[i + 1])}`; }
        p += `L${r1(xs[b])} ${r1(cy + dem[b])}`;
        for (let i = b; i > a; i--) { const h3 = (xs[i] - xs[i - 1]) / 3; p += `C${r1(xs[i] - h3)} ${r1(cy + dem[i])} ${r1(xs[i - 1] + h3)} ${r1(cy + dem[i - 1])} ${r1(xs[i - 1])} ${r1(cy + dem[i - 1])}`; }
        d += `${p}Z`;
      }
      a = b - 1;
    }
    if (!d) continue;
    defs += `<path id="${id}n${k}" d="${d}"/><linearGradient id="${id}c${k}" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${r1(cy - most)}" y2="${r1(cy + most)}"><stop offset="0" stop-color="${SKY.cloudTop}"/><stop offset="1" stop-color="${SKY.cloudFoot}"/></linearGradient>`;
    s += `<g opacity="${r1(SKY.layer[k] * 100) / 100}"><use href="#${id}n${k}" fill="${SKY.cloudNight}"/><use href="#${id}n${k}" fill="url(#${id}c${k})" mask="url(#${id}dm)"/></g>`;
  }
  // The ground under the sky, its edge golden; on it the light forecast in the arc of the sun (its ADR 0040), then the arc, pale
  // under the clouds and golden in the sun.
  s += band(yh, o.bottom - yh, SKY.ground) + band(yh, 1, SKY.gold, ' fill-opacity=".45"');
  const base = o.sun.base, H = o.sun.h, step = clamp(4 / pps, 300, 1800);
  let fills = '', strokes = '', refs = '', peaks = '';
  // The graduations (30\u00b0 and 60\u00b0 when the sun gets there); their figures are the hours' (`skyMarks`), in the case of now.
  if (o.sun.marks) {
    for (const deg of SKY_MARKS) {
      if (deg >= M.ref - 2) continue;
      const yy = base - (deg / M.ref) * H;
      strokes += `<rect x="${r1(X1)}" y="${r1(yy)}" width="${r1(X2 - X1)}" height=".7" fill="#fff" fill-opacity=".2"/>`;
    }
  }
  for (const d of M.days) {
    if (d.rise === null || d.set === null || d.set <= d.rise || xOf(d.set) < X1 || xOf(d.rise) > X2) continue;
    const pts = [];
    for (let t = d.rise; t <= d.set + 1; t += Math.min(step, (d.set - d.rise) / 12)) { const tt = Math.min(t, d.set); pts.push({ t: tt, x: xOf(tt), a: M.height(tt), l: M.light(tt) }); if (tt === d.set) break; }
    if (pts[pts.length - 1].t < d.set) pts.push({ t: d.set, x: xOf(d.set), a: 0, l: M.light(d.set) });
    let run = [];
    const flush = () => {
      if (run.length > 1) {
        const line = smooth(run.map((p) => ({ x: p.x, y: base - Math.max(0, p.l) * Math.max(0, p.a) * H })));
        fills += `<path d="M${r1(run[0].x)} ${r1(base)} ${line.replace(/^M/, 'L')} L${r1(run[run.length - 1].x)} ${r1(base)}Z" fill="url(#${id}li)"/>`;
        strokes += `<path d="${line}" fill="none" stroke="${SKY.gold}" stroke-width="${r1(1.6 * u)}" stroke-linejoin="round"/>`;
      }
      run = [];
    };
    for (const p of pts) { if (p.l > 0) run.push(p); else flush(); }
    flush();
    strokes += `<path d="${smooth(pts.map((p) => ({ x: p.x, y: base - Math.max(0, p.a) * H })))}" fill="none" stroke="url(#${id}su)" stroke-width="${r1(g.line)}" stroke-linecap="round"/>`;
    // The two days of reference, dotted behind the arc, over the whole day.
    if (o.sun.refs) {
      const R = sunReferences(c, M);
      for (const [v, col] of [[R.low, SKY_SUN_REF.low], [R.high, SKY_SUN_REF.high]]) {
        const q = [];
        v.forEach((e, k) => { if (e > 0.004) q.push({ x: xOf(d.start + k * 900), y: base - e * H }); });
        if (q.length > 1) refs += `<path d="${smooth(q)}" fill="none" stroke="${col}" stroke-opacity=".6" stroke-width="${r1(1.1 * u)}" stroke-dasharray="${r1(2 * u)} ${r1(3 * u)}"/>`;
      }
    }
    // The highest the sun goes that day, in degrees, over its arc (inside it when the arc is high), where its top is in view.
    if (o.sun.marks) {
      const pk = pts.reduce((m, q) => (q.a > m.a ? q : m), pts[0]);
      if (pk.a > 0.03 && pk.x > X1 + 10 && pk.x < X2 - 10) {
        let best = -90;
        for (let t = pk.t - step; t <= pk.t + step; t += step / 12) best = Math.max(best, M.elev(t));
        peaks += `<text x="${r1(pk.x)}" y="${r1(pk.a > 0.62 ? base - pk.a * H + 12 * u : base - pk.a * H - 3)}" text-anchor="middle" font-size="${r1(9.5 * u)}" font-weight="700" fill="#fff" fill-opacity=".95">${Math.round(best)}\u00b0</text>`;
      }
    }
  }
  s += (o.fall || '') + MP.arcs + refs + fills + (o.under || '') + strokes + MP.dots;
  s += `<rect x="${r1(X1)}" y="${r1(base)}" width="${r1(X2 - X1)}" height="1" fill="#fff" fill-opacity=".14"/>`;
  if (o.past && o.past > t0) s += `<rect x="${r1(X1)}" y="${r1(top)}" width="${r1(xOf(o.past) - X1)}" height="${r1(o.bottom - top)}" fill="${SKY.past}" fill-opacity=".42"/>`;
  return `<defs>${defs}<clipPath id="${id}k">${o.clip}</clipPath></defs><g clip-path="url(#${id}k)">${s}</g>${MP.discs}${peaks}`;
}

// The glass of a header coloured by its sunshine (0 to 1: the share of the possible sun; null, unknown: plain glass).
const headGlass = (k) => (num(k) && k > 0 ? mix(SKY.glass, SKY.sunGlass, clamp(k, 0, 1)) : SKY.glass);
// The sunshine of an hour, by 10 minutes while the sun is up (an hour of sunrise is half lit at most): the light forecast over a
// clear sky's read as sun, none under 30 % (a covered sky still lets a third of the light through), full from 80 %. On the answer
// recorded at Biarritz on 2026-12-13, the hours of a day add up to near its hours of sunshine (2.5 h for 2.4 h, 3.4 h for 2.5 h).
// null where the answer does not give the light.
function hourSun(M, ts) {
  let k = 0, known = false;
  for (let j = 0; j < 6; j++) {
    const t = ts + 300 + j * 600, l = M.light(t);
    if (M.arc(t) > 0 && l >= 0) { known = true; k += clamp((l - 0.3) / 0.5, 0, 1) / 6; }
  }
  return known ? k : M.arc(ts + 1800) > 0 ? null : 0;
}
// The text drawn on the picture of the sky: light, with the screen's dark rim.
const onSky = (c) => ({ ...c, P: PALETTES.dark });
const darkVars = `;--vc-t2:${PALETTES.dark.t2};--vc-t3:${PALETTES.dark.t3};--vc-t4:${PALETTES.dark.t4}`;
const roundedRect = (x, y, w, h, r) => `<rect x="${r1(x)}" y="${r1(y)}" width="${r1(Math.max(0, w))}" height="${r1(Math.max(0, h))}" rx="${r}"/>`;
// The rain of the sky style in shades of blue (sketch A of the rain, 2026-12-13: "shades of blue, orange and red only for very
// strong rain"), on the classes of the radar (mm/h, each from its lower bound): orange from 16 mm/h, red from 32.
const SKY_RAIN = [[0.1, '#CFE6FF'], [0.5, '#A0CCFF'], [1, '#70B0FF'], [2, '#4A94FF'], [4, '#2F78F2'], [8, '#3A5BDD'], [16, '#FF8C42'], [32, '#EF4452']];
const skyRainColour = (r) => SKY_RAIN.reduce((col, [m, k]) => (r >= m ? k : col), SKY_RAIN[0][1]);
// The rain of a strip at the foot of its sky, at the finest step given: a veil smoothed through the middle of its steps, as high as
// the columns were (`rainHeight`), in the colour of each step, more opaque at its top; drawn under the strokes of the arc of the
// sun, which stays legible over it. A run of wet steps rises from the start of its first and falls to the end of its last.
// The runs of wet steps of a veil (0.1 mm/h or more, each step starting where the one before ends), each as its points: from the
// start of its first step at the base, through the middle of each step at the height of its rain, to the end of its last.
function rainRuns(list, xOf, base, full) {
  const runs = [];
  let run = [];
  const flush = () => {
    if (!run.length) return;
    const a = run[0], b = run[run.length - 1];
    runs.push([{ x: xOf(a.from), y: base, r: a.r }, ...run.map((x) => ({ x: xOf((x.from + x.to) / 2), y: base - rainHeight(x.r, full), r: x.r })), { x: xOf(b.to), y: base, r: b.r }]);
    run = [];
  };
  for (const x of list) {
    if (x.r >= 0.1 && (!run.length || Math.abs(run[run.length - 1].to - x.from) < 1)) run.push(x);
    else { flush(); if (x.r >= 0.1) run.push(x); }
  }
  flush();
  return runs;
}
// The fade of a run of the veil, more opaque at its top: a mask over the run, `g` its id.
const veilFade = (g, x0, x1, top, base) =>
  `<linearGradient id="${g}f" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="${r1(top)}" y2="${r1(base)}"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity=".35"/></linearGradient>` +
  `<mask id="${g}m" maskUnits="userSpaceOnUse" x="${r1(x0 - 2)}" y="${r1(top - 2)}" width="${r1(x1 - x0 + 4)}" height="${r1(base - top + 4)}" style="mask-type:alpha"><rect x="${r1(x0 - 2)}" y="${r1(top - 2)}" width="${r1(x1 - x0 + 4)}" height="${r1(base - top + 4)}" fill="url(#${g}f)"/></mask>`;
function rainCurtain(list, xOf, base, full, id) {
  let out = '', defs = '', k = 0;
  for (const pts of rainRuns(list, xOf, base, full)) {
    const g = `${id}${k++}`, x0 = pts[0].x, x1 = pts[pts.length - 1].x, line = smooth(pts), top = Math.min(...pts.map((p) => p.y));
    defs += `<linearGradient id="${g}" gradientUnits="userSpaceOnUse" x1="${r1(x0)}" x2="${r1(x1)}" y1="0" y2="0">` +
      leanStops(pts.map((p) => [r1(clamp((p.x - x0) / Math.max(1, x1 - x0), 0, 1) * 100), `stop-color="${skyRainColour(p.r)}"`])) + '</linearGradient>' + veilFade(g, x0, x1, top, base);
    out += `<path d="${line} L${r1(x1)} ${r1(base)} L${r1(x0)} ${r1(base)}Z" fill="url(#${g})" mask="url(#${g}m)"/><path d="${line}" fill="none" stroke="url(#${g})" stroke-width="1.6" stroke-linejoin="round"/>`;
  }
  return (defs ? `<defs>${defs}</defs>` : '') + out;
}
// The wind of the sky style (sketch C of the wind, 2026-12-13: "better integrated, as precise"): a band under each case, coloured
// by the force of the wind (or of 60 % of its gust, when stronger), with no green nor blue (the blue is the rain's): slate to
// 30 km/h, ochre, orange, red from 60, crimson from 80. On it, in white: where the wind comes from, its speed and, 5 km/h or more
// above it, its gust in a small chip after it ("11 21": 11 km/h, gusts at 21, no dash since 2026-12-20; "km/h" and "gusts" in full
// in the case of now and in the days).
const WIND_FORCE = [[0, '#2E3A4E'], [10, '#3A4861'], [20, '#4D5A74'], [30, '#7C6C3C'], [40, '#A6732B'], [50, '#BF612F'], [60, '#C24A37'], [80, '#A8305A']];
const windForce = (v) => WIND_FORCE.reduce((col, [m, k]) => (v >= m ? k : col), WIND_FORCE[0][1]);
// `list`: {v, g, deg, first, day} for each case (v and g in km/h, null unknown); `x`, `w`: the left and the width of a case.
// Returns what is drawn, the content of each case of the grid, its height and how far down its figures are.
function windBand(c, list, x, w, y) {
  let svg = '';
  const cells = list.map((e, i) => {
    const v = num(e.v) ? e.v : null, g = num(e.g) ? e.g : null;
    svg += `<rect x="${r1(x(i) + 3)}" y="${y}" width="${r1(w(i) - 6)}" height="22" rx="6" fill="${windForce(Math.max(v ?? 0, (g ?? 0) * 0.6))}"/>`;
    if (v === null) return '<div class="wf"></div>';
    const gust = g !== null && g >= v + 5 ? (e.first ? `<small class="wg">&nbsp;${c.t('gusts_abbr')}&nbsp;${c.fmt(g)}</small>` : `<small class="wg gch">${c.fmt(g)}</small>`) : '';
    return `<div class="wf">${num(e.deg) ? arrow(11, e.deg, '#FFFFFF') : ''}${c.fmt(v)}${e.first || e.day ? `<small>&nbsp;${c.t('kmh')}</small>` : ''}${gust}</div>`;
  });
  return { svg, cells, h: 24, at: 0 };
}
// The gust after the speed, in a small chip ("gusts 21" in the case of now), in its colour when strong (`gustColour`), else grey;
// without its dark chip on the tiles of the light theme (`flat`), where its grey read on it at less than 4.5:1.
const gustAfter = (c, e, I, flat = false, tone = (x) => x) => (num(e.g) && num(e.v) && e.g >= e.v + 5 ? `<small class="wg${e.first ? '' : flat ? ' gfl' : ' gch'}" style="color:${tone(gustColour(I, e.g) || I.t3)}">${e.first ? `&nbsp;${c.t('gusts_abbr')}&nbsp;` : ''}${c.fmt(e.g)}</small>` : '');
// The inks of a way of the wind on the tiles of the classic and clouds styles, made to read at 4.5:1 on `grounds`: the arrow in the
// ink of the figures, the unit, the gust (`tone`). In the drawn sky, the inks of its palette as they were.
const tilesInks = (I, onTiles, grounds) => {
  const tone = onTiles ? (hex) => readableOn(hex, grounds) : (hex) => hex;
  return { tone, arrow: onTiles ? tone(I.t2) : I.t3, unit: onTiles ? ` style="color:${tone(I.t3)}"` : '' };
};
// The wind in pills (`wind_style: pills`): a pill under each case, its arrow, its speed and its gust in grey; in the drawn sky of
// glass, in the other styles of the grey of the headers of the light theme there (`onTiles`: the theme's palette, not the sky's).
function windPills(c, list, x, w, y, onTiles = false) {
  const I = onTiles ? c.P : PALETTES.dark, pill = onTiles && !c.dark ? '#E2E8EF' : SKY.glass, K = tilesInks(I, onTiles, [pill]);
  let svg = '';
  const cells = list.map((e, i) => {
    svg += `<rect x="${r1(x(i) + 4)}" y="${y}" width="${r1(w(i) - 8)}" height="24" rx="12" fill="${pill}"/>`;
    return num(e.v) ? `<div class="wp">${num(e.deg) ? arrow(11, e.deg, K.arrow) : ''}${c.fmt(e.v)}${e.first || e.day ? `<small${K.unit}>&nbsp;${c.t('kmh')}</small>` : ''}${gustAfter(c, e, I, onTiles && !c.dark, K.tone)}</div>` : '<div class="wp"></div>';
  });
  return { svg, cells, h: 26, at: 0 };
}
// The wind in a curve (`wind_style: line`): the line of the wind through the middles of the cases over the band of its gusts (a
// dot in its colour on a strong one), the figures under it. On the tiles of the other styles (`onTiles`) in the text of the theme
// made to read at 4.5:1 on their grounds: the line of the sky, nearly white, could hardly be seen on them (2026-12-20).
function windLine(c, list, x, w, y, mid, onTiles = false) {
  const I = onTiles ? c.P : PALETTES.dark, vals = list.flatMap((e) => [e.v, e.g]).filter(num);
  const K = tilesInks(I, onTiles, stripGrounds(c.dark ? 'dark' : 'light')), ink = onTiles ? K.tone(I.t2) : '#E8EEF6', shade = onTiles ? I.t3 : '#9FB4CC';
  if (!vals.length) return { svg: '', cells: list.map(() => '<div class="wl"></div>'), h: 32, at: 15 };
  const lo = Math.min(...vals), top = Math.max(lo + 10, ...vals), yy = (v) => y + 14 - ((v - lo) / (top - lo)) * 12;
  const pw = list.map((e, i) => ({ x: mid(i), y: yy(num(e.v) ? e.v : lo) })), pg = list.map((e, i) => ({ x: mid(i), y: yy(num(e.g) ? e.g : num(e.v) ? e.v : lo) }));
  let svg = `<path d="${smooth(pg)}${smooth(pw.slice().reverse()).replace(/^M/, ' L')} Z" fill="${shade}" fill-opacity=".3"/>` +
    `<path d="${smooth(pw)}" fill="none" stroke="${ink}" stroke-width="2.2" stroke-linecap="round"/>` + pw.map((p) => `<circle cx="${r1(p.x)}" cy="${r1(p.y)}" r="2.2" fill="${ink}"/>`).join('');
  list.forEach((e, i) => { const k = num(e.g) ? gustColour(I, e.g) : null; if (k) svg += `<circle cx="${r1(pg[i].x)}" cy="${r1(pg[i].y)}" r="2" fill="${K.tone(k)}"/>`; });
  const cells = list.map((e) => (num(e.v) ? `<div class="wl">${num(e.deg) ? arrow(10, e.deg, K.arrow) : ''}${c.fmt(e.v)}${e.first ? `<small${K.unit}>&nbsp;${c.t('kmh')}</small>` : ''}${gustAfter(c, e, I, onTiles && !c.dark, K.tone)}</div>` : '<div class="wl"></div>'));
  return { svg, cells, h: 32, at: 15 };
}
// The wind alone in figures (`wind_style: figures` in the drawn sky): its arrow and its speed in the colour of its step, its gust 5
// km/h or more above it in a small chip after it, in its colour.
function windFigures(c, list, x, w, y, I = PALETTES.dark) {
  const cells = list.map((e) => {
    if (!num(e.v)) return '<div class="wn"></div>';
    const wc = stripTone(I, 'wind', e.v) || I.t2, g = num(e.g) && e.g >= e.v + 5 ? e.g : null, gc = g === null ? null : stripTone(I, 'gust', g) || I.t3;
    return `<div class="wn" style="color:${wc}">${num(e.deg) ? arrow(11, e.deg, wc) : ''}${c.fmt(e.v)}${e.first || e.day ? `<small>&nbsp;${c.t('kmh')}</small>` : ''}` +
      `${g === null ? '' : `<small class="wg${e.first ? '' : ' gch'}" style="color:${gc}">${e.first ? `&nbsp;${c.t('gusts_abbr')}&nbsp;` : ''}${c.fmt(g)}</small>`}</div>`;
  });
  return { svg: '', cells, h: 24, at: 3 };
}
// The heights of the ways of the wind, its figures included.
const WIND_H = { band: 24, pills: 26, line: 32, figures: 24 };
// The wind in a way (`wind_style`), its figures in the palette of the drawn sky, or of the theme on the tiles of the other styles.
const windWay = (c, way, list, x, w, y, mid, onTiles = false) => (way === 'pills' ? windPills(c, list, x, w, y, onTiles) : way === 'line' ? windLine(c, list, x, w, y, mid, onTiles)
  : way === 'figures' ? windFigures(c, list, x, w, y, onTiles ? c.P : PALETTES.dark) : windBand(c, list, x, w, y));
// The wind under the sky, in the way of the card (`c.skyWind`).
const skyWind = (c, list, x, w, y, mid) => windWay(c, c.skyWind, list, x, w, y, mid);
// The rain of the sky in thin blue columns under the arc (`sky_rain: columns`), the days by 3 hours (`byThree`).
const rainColumns = (list, xOf, base, full, gap) => list.map((b) => {
  const xa = xOf(b.from), xb = xOf(b.to), bw = xb - xa - gap, bh = b.r >= 0.1 ? rainHeight(b.r, full) : 0;
  return bw > 0.3 && bh ? `<rect x="${r1(xa + gap / 2)}" y="${r1(base - bh)}" width="${r1(bw)}" height="${r1(bh)}" rx="${r1(Math.min(2, bw / 2))}" fill="${skyRainColour(b.r)}" fill-opacity=".85"/>` : '';
}).join('');
function byThree(list, start) {
  const bins = new Map();
  for (const b of list) {
    const k = Math.floor((b.from - start) / 10800), e = bins.get(k) || { from: start + k * 10800, to: start + (k + 1) * 10800, a: 0, n: 0 };
    e.a += b.r; e.n++; bins.set(k, e);
  }
  return [...bins.values()].map((e) => ({ from: e.from, to: e.to, r: e.a / e.n }));
}
// The rain of the sky in a ribbon under it (`sky_rain: ribbon`): a step of rain in its blue, the arc of the sun left free.
const rainRibbon = (list, xOf, y, h) => list.map((b) => {
  const xa = xOf(b.from), xb = xOf(b.to);
  return b.r >= 0.1 && xb - xa > 0.2 ? `<rect x="${r1(xa)}" y="${r1(y)}" width="${r1(xb - xa + 0.4)}" height="${h}" fill="${skyRainColour(b.r)}"/>` : '';
}).join('');
// What the rain of the sky draws under the strokes of the arc (`skyPaint`'s `under`): the veil or the columns; the ribbon is under
// the sky instead.
const skyRainUnder = (c, list, xOf, base, full, id, gap) => (c.skyRain === 'columns' ? rainColumns(list, xOf, base, full * 0.6, gap) : c.skyRain === 'veil' ? rainCurtain(list, xOf, base, full, id) : '');
const RIBBON = 11; // the room of the ribbon under the sky: 7 px and its gaps

// The hours from now (72 hours) in the sky style, a case per hour (sketch C of 2026-12-13, with the owner's changes: "pack the
// clouds; a wider case for the first hour with all its details"; then "the hours at the top, in a small header; the sky down to
// just over the wind, over the bubbles of sunshine"; then the rain in a blue veil and the wind in a band of its force): a header
// for each hour (its time, the name of a new day), coloured by its sunshine; then its sky, the clouds packed in its top, what
// falls under them, the temperature of each hour over its curve, and at its foot the arc of the sun filled with its light, the
// sunrise and the sunset with their time, and the rain in a veil under the strokes of the arc; under the sky the band of the
// wind (`windBand`). The hour of now in a case twice as wide, at the finest step of the answer: the time, the
// temperature of now to a tenth, the cover of each layer, the light, the rain by 5 minutes with its amount, the strongest gust of
// its quarter hours. `cut`: px the card is over (the curve flatter), below 0 the px the page leaves (the curve taller).
function hoursSky(c, w, cut = 0, give = 0) {
  const S = hourSlots(c, w);
  if (!S) return '';
  const I = PALETTES.dark, P = c.P, g = SKY_HOURS, list = S.slots, n = list.length, cw = w / S.shown, w1 = Math.round(2 * cw), wa = w1 + cw * (n - 1);
  const h0 = list[0].ts, t1 = h0 + n * 3600, M = skyModel(c, h0, t1);
  if (!M) return hoursBlock(c, w, cut);
  const grow = cut < 0 ? Math.min(40, -cut) : 0, flat = Math.max(0, cut);
  // What the page leaves goes half to the curve, half over it: the strip grows as much as `cut` is below 0, shrinks as much as it
  // is above (to a curve 8 px high), so that the page fits in one more drawing. The header, then the sky from `hh` to just over
  // the wind, the arc of the sun `band` px high at its foot.
  const hh = 22, gT = Math.round(grow / 2), yT = hh + g.signs[1] + 22 + grow - gT, hT = Math.max(8, 18 + gT - flat), band = SKY_SUN.hours - give;
  const WH = WIND_H[c.skyWind], rib = c.skyRain === 'ribbon' ? RIBBON : 0;
  const base = yT + hT + 6 + band, hs = base + 3 - hh, yWind = base + 5 + rib, H = yWind + WH, id = uid();
  const left = (i) => (i ? w1 + cw * (i - 1) : 0), width = (i) => (i ? cw : w1), mid = (i) => left(i) + width(i) / 2;
  const x1 = (t) => (t - h0) * (w1 / 3600), xR = (t) => w1 + (t - h0 - 3600) * (cw / 3600), xAt = (t) => (t < h0 + 3600 ? x1(t) : xR(t));
  const cases = (from) => list.map((x, i) => (i < from ? '' : roundedRect(left(i) + 2, hh, width(i) - 4, H - hh, 9))).join('');
  // The veil and the ribbon of the rain: the same slices as the drops and the bar, a wet slice at least at the first class.
  const all = rainSlices(c), veil = (q) => ({ from: q.from, to: q.to, r: q.wet ? Math.max(q.r, 0.1) : 0 });
  const slots = all.filter((q) => q.from < h0 + 3600).map((q) => ({ ...veil(q), to: Math.min(q.to, h0 + 3600) }));
  const steps = all.filter((q) => q.to > h0 + 3600).map((q) => ({ ...veil(q), from: Math.max(q.from, h0 + 3600) }));
  const common = { t0: h0, top: hh, hs, g, sun: { base, h: band, refs: true, marks: true }, bottom: H, past: c.now };
  // The sign of each hour, in its case (laid over the headers, below); the sky moving, its drops fall to the ground under the
  // arcs, the first case's in its own sky. The rain is drawn slice by slice at the finest step the answer gives (`rainSlices`:
  // the nowcast by 5 minutes, AROME-PI by quarter hour, then the hours; the owner, 2026-12-13: "I can't see the showers by 5
  // minutes", then sketch B of drawing 15): the drops of each wet slice over its own minutes, drizzle where AROME-PI or the
  // hour's code says drizzle, flakes where AROME-PI says snow, a slice too narrow for its drops widened to them. A case wholly in
  // the hours keeps the sign of its code, and any case its fog and its bolt. Under each case but the first (which says its own
  // rain), the amount of its slices; at the foot of the sky, a bar of the slices in the colours of the rain.
  const codes = hourCodes(c), falls = [{ s: '', gy: base }, { s: '', gy: base }], amounts = [], bar = [];
  let signs = '';
  list.forEach((x, i) => {
    const k = codes.get(x.ts), sg = skyStorm(c, k ? signOf(k.code, k.mm) : null, x.ts, x.ts + 3600), seed = (x.ts / 3600) >>> 0, X = i ? xR : x1, t2 = x.ts + 3600;
    const lo = left(i) + 4, hi = left(i) + width(i) - 4;
    const at = (sign, x0, w, n = 0) => signsIn(sign, x0, hh + g.signs[0], w, g.signs[1] - g.signs[0], g.u, seed + n, base - 13, 16, c.skyMotion, falls[i ? 1 : 0], hh + (g.centre[1] + g.centre[2]) / 2 + 1);
    const mine = all.filter((q) => q.to > x.ts && q.from < t2);
    if (i) {
      const mm = sum(mine.filter((q) => q.wet).map((q) => (q.r * (Math.min(q.to, t2) - Math.max(q.from, x.ts))) / 3600));
      if (mm >= 0.05) amounts.push({ x: mid(i), mm });
    }
    for (const q of mine) bar.push({ a: clamp(X(Math.max(q.from, x.ts)), left(i) + 2, left(i) + width(i) - 2), b: clamp(X(Math.min(q.to, t2)), left(i) + 2, left(i) + width(i) - 2), r: q.wet ? Math.max(q.r, 0.1) : 0 });
    if (mine.some((q) => q.to - q.from < 3600) && (!sg || sg.p === '' || sg.p === 'rain' || sg.p === 'drizzle')) {
      if (sg && (sg.fog || sg.bolt)) signs += at({ ...sg, p: '', n: 0 }, lo, hi - lo);
      let run = null, n = 0;
      const flush = () => {
        if (!run) return;
        const need = run.s.k === 0 ? 5 : 2 * (DROP_SIZE[run.s.k] * g.u + 1) + 1;
        let a = run.a, b = run.b;
        if (b - a < need) { a = clamp((a + b) / 2 - need / 2, lo, hi - need); b = a + need; }
        signs += at(run.s, a, b - a, ++n);
        run = null;
      };
      for (const q of mine) {
        const kind = SNOWY.includes(q.kind) ? 71 : q.kind === 'drizzle' || (!q.kind && sg?.p === 'drizzle') ? 53 : 61;
        const a = clamp(X(Math.max(q.from, x.ts)), lo, hi), b = clamp(X(Math.min(q.to, t2)), lo, hi), wet = q.wet ? signOf(kind, q.r) : null;
        if (run && wet && sameSign(run.s, wet) && Math.abs(run.b - a) < 0.5) { run.b = b; continue; }
        flush();
        if (wet && b > a) run = { s: wet, a, b };
      }
      flush();
      return;
    }
    if (sg && (sg.p || sg.fog || sg.bolt)) signs += at(sg, lo, hi - lo);
  });
  const fall = (f) => (f.s ? `<g mask="url(#${id}fm)">${f.s}</g>` : '');
  let svg = skyPaint(c, M, { ...common, id: `${id}a`, pps: w1 / 3600, wa: w1, clip: roundedRect(2, hh, w1 - 4, H - hh, 10), rain: slots, under: skyRainUnder(c, slots, x1, base, band - 13, `${id}ua`, 1), fall: fall(falls[0]) }) +
    skyPaint(c, M, { ...common, id: `${id}b`, t0: h0 + 3600, pps: cw / 3600, wa: wa - w1, x0: w1, clip: cases(1), rain: steps, under: skyRainUnder(c, steps, xR, base, band - 6, `${id}ub`, 1), fall: fall(falls[1]) });
  if (rib) svg += list.map((x, i) => `<rect x="${r1(left(i) + 2)}" y="${r1(base + 6)}" width="${r1(width(i) - 4)}" height="7" fill="#1B2537"/>`).join('') +
    `<g clip-path="url(#${id}ak)">${rainRibbon(slots, x1, base + 6, 7)}</g><g clip-path="url(#${id}bk)">${rainRibbon(steps, xR, base + 6, 7)}</g>`;
  // The headers, coloured by the sunshine of their hour.
  svg += list.map((x, i) => `<rect x="${r1(left(i) + 2)}" y="0" width="${r1(width(i) - 4)}" height="${hh - 3}" rx="7" fill="${headGlass(hourSun(M, x.ts))}"/>`).join('');
  // Under the cloud: the sign of each hour, in its case; the bolt of Classique at the top right of a stormy hour.
  svg += signs;
  list.forEach((x, i) => { const r = stormLevel(c, x.ts, x.ts + 3600); if (r) svg += `<g transform="translate(${r1(left(i) + width(i) - 19)},${hh + 3}) scale(${r1(14 / 24)})"><path d="M13 2 L4 14 H11 L10 22 L20 9 H13 Z" fill="${stormColour(I, r)}" stroke="#000" stroke-opacity=".45" stroke-width="1.5"/></g>`; });
  // The sunrise and the sunset: a point on the line of the sun at the start and the end of the arc, without their time (the owner,
  // 2026-12-13: "do not write the times of the sun and the moon, it will look less crowded"; the moon's arc says its rise and set).
  // `clear`: where the falling drops give way (`fallMask`), each figure written on the sky.
  let labels = '';
  const clear = [];
  for (const d of M.days) for (const e of [d.rise, d.set]) {
    if (e === null || e <= Math.max(c.now, h0) || e >= t1) continue;
    svg += `<circle cx="${r1(xAt(e))}" cy="${r1(base)}" r="3" fill="${SKY.gold}" stroke="${SKY.halo}" stroke-width="1"/>`;
  }
  // A new day: a dashed line between the cases (its name is in the header of its first hour).
  const newDay = list.map((x, i) => i > 0 && c.dayKey(x.ts) !== c.dayKey(list[i - 1].ts));
  newDay.forEach((d, i) => {
    if (d) svg += `<line x1="${r1(left(i))}" y1="${hh + 4}" x2="${r1(left(i))}" y2="${r1(H - 4)}" stroke="#fff" stroke-opacity=".35" stroke-dasharray="3 3"/>`;
  });
  svg += `<rect x="2.75" y=".75" width="${r1(w1 - 5.5)}" height="${r1(H - 1.5)}" rx="10" fill="none" stroke="${alpha(P.accent, 0.8)}" stroke-width="1.5"/>`;
  // On the sky: the curve of the temperatures (now's to a tenth in the first case), the temperature over it.
  const cur = c.point?.current, tNow = num(cur?.temp_c) ? cur.temp_c : list[0].t, temps = list.map((x, i) => (i ? x.t : tNow));
  const mn = Math.min(...temps), mx = Math.max(...temps), amp = Math.max(4, mx - mn), low = (mn + mx) / 2 - amp / 2;
  const pts = temps.map((t, i) => ({ x: mid(i), y: yT + hT - ((t - low) / amp) * hT }));
  const grad = `<linearGradient id="${id}t" gradientUnits="userSpaceOnUse" x1="0" x2="${r1(wa)}" y1="0" y2="0">${temps.map((t, i) => `<stop offset="${r1((pts[i].x / wa) * 100)}%" stop-color="${tempColour(I, t)}"/>`).join('')}</linearGradient>`;
  const figs = temps.map((t, i) => figureBox(`${c.fmt(t, i ? 0 : 1)}\u00b0`, i ? 15 : 18, pts[i].x, pts[i].y - (i ? 21 : 24)));
  svg += `<defs>${grad}</defs>${freezeLine(I, temps, yT + hT + (low / amp) * hT, wa, figs)}<path d="${smooth(pts)}" fill="none" stroke="${SKY.halo}" stroke-opacity=".55" stroke-width="7" stroke-linecap="round"/>` +
    `<path d="${smooth(pts)}" fill="none" stroke="url(#${id}t)" stroke-width="3.2" stroke-linecap="round"/>`;
  labels += temps.map((t, i) => `<span class="lb" style="left:${r1(pts[i].x - 30)}px;top:${r1(pts[i].y - (i ? 21 : 24))}px;width:60px;font-size:${i ? 15 : 18}px;color:${tempColour(I, t, i ? 0 : 1)}">${c.fmt(t, i ? 0 : 1)}°</span>`).join('');
  pts.forEach((p, i) => clear.push({ x: p.x - (i ? 16 : 26), y: p.y - (i ? 19 : 22), w: i ? 32 : 52, h: i ? 18 : 22 }));
  // The first case: the light of the hour and its rain at the foot of its sky (the cover of each layer is no longer written beside
  // its cloud, the owner on 2026-12-13: "I do not understand the M 100 %, the B 100 %"; the cloud itself says it).
  const k0 = skyHours(c).get(h0);
  if (num(k0?.sw) && k0.sw >= 1) {
    labels += `<span class="lb2 sk-t" style="left:7px;top:${r1(base - 15)}px;color:${SKY.gold}">${Math.round(k0.sw)}&nbsp;W/m²</span>`;
    clear.push({ x: 7, y: base - 14, w: 52, h: 14 });
  }
  const mm0 = sum(slots.filter((s) => s.to > c.now).map((s) => (s.r * (s.to - s.from)) / 3600));
  if (mm0 >= 0.05) {
    labels += `<span class="lb2 sk-t" style="left:${r1(w1 - 66)}px;width:60px;text-align:right;top:${r1(base - band + 1)}px;color:${stripTone(I, 'rain', Math.max(0.1, ...slots.filter((s) => s.to > c.now).map((s) => s.r)))}">${mmText(c, mm0)}</span>`;
    clear.push({ x: w1 - 50, y: base - band + 2, w: 44, h: 14 });
  }
  for (const q of amounts) {
    labels += `<span class="lb2 sk-t" style="left:${r1(q.x - 30)}px;width:60px;text-align:center;top:${r1(base - 15)}px;color:${stripTone(I, 'rain', Math.max(q.mm, 0.1))}">${mmText(c, q.mm)}</span>`;
    clear.push({ x: q.x - 20, y: base - 14, w: 40, h: 14 });
  }
  svg += bar.filter((q) => q.b - q.a > 1.5).map((q) => `<rect x="${r1(q.a + 0.5)}" y="${r1(base + 1)}" width="${r1(q.b - q.a - 1)}" height="3" rx="1" fill="${q.r > 0 ? skyRainColour(q.r) : '#FFFFFF'}" fill-opacity="${q.r > 0 ? 0.95 : 0.12}"/>`).join('');
  // The figures of the graduations of 30\u00b0 and 60\u00b0 in the case of now, clear of the figures on its sky (the bolt of a stormy
  // hour is drawn in its clouds, 45 px over the highest of them).
  svg += skyMarks(M, base, band, w1, g.u, [...clear]);
  if (falls[0].s || falls[1].s) svg += fallMask(`${id}fm`, wa, H, [smooth(pts)], clear);
  // Under the sky: the band of the wind (the first case: now's wind and the strongest gust of its quarter hours).
  const st = c.point?.short_term, qg = (Array.isArray(st?.steps) ? st.steps : []).filter((q) => num(q.time_utc) && q.time_utc > h0 && q.time_utc <= h0 + 3600 && num(q.wind_gust_kmh)).map((q) => q.wind_gust_kmh);
  const gust0 = qg.length ? Math.max(...qg) : num(cur?.gust_kmh) ? cur.gust_kmh : list[0].gust;
  const wind = skyWind(c, list.map((x, i) => (i ? { v: x.wind, g: x.gust, deg: x.deg } : { v: num(cur?.wind_kmh) ? cur.wind_kmh : x.wind, g: gust0, deg: num(cur?.wind_deg) ? cur.wind_deg : x.deg, first: true })), left, width, yWind, mid);
  svg += wind.svg;
  const grid = `grid-template-columns:${r1(w1)}px repeat(${n - 1},${r1(cw)}px)`;
  let s = section(c.t('hours_each', { n: 1, h: n })) + `<div class="defil" data-defil="h"><div class="cols sk-i" style="width:${r1(wa)}px;height:${H}px${darkVars}">` +
    `<svg class="ov" style="top:0" width="${r1(wa)}" height="${H}" viewBox="0 0 ${r1(wa)} ${H}" aria-hidden="true">${svg}</svg>${labels}`;
  // The headers in white on their glass, the time of now too (its ring says it) and the name of a new day (4.85:1 on the most gold).
  s += cells(n, 2, list.map((x, i) => (i === 0 ? `<span class="hr" style="color:${SKY.text}">${c.hm(Math.max(c.now, h0))}</span>`
    : newDay[i] ? `<span class="hr jr" style="color:${SKY.text}">${c.dayName(c.dayKey(x.ts))}</span>` : `<span class="hr" style="color:${SKY.text}">${c.hourOnly(x.ts)}</span>`)), grid);
  s += cells(n, yWind + wind.at, wind.cells, grid);
  return `<div class="bloc aere peint">${s}</div></div></div>`;
}

// The days in the sky style, a case per day from tomorrow (sketch C of 2026-12-13, with the owner's changes; then "the days
// without today, the hours have it, and one day less in view, for larger cases"; then the hours of sunshine out of the headers,
// the rain in a blue veil and the wind in a band of its force): a header for each day (its name), coloured by its share of sun;
// then its sky from midnight to midnight, the clouds packed in its top and what falls under them by the hour, the one
// temperature curve on it (`dayCurve`: its peaks and dips at their hour; the days after it their high and low), and at its foot
// the arc of the day filled with its light and the rain of its hours in a veil under the strokes of the arc; under the sky the
// rain of the day ("2 mm", else "dry") and the band of its strongest wind (`windBand`). `nMax`: the days in view of the other styles, one less here.
// `cut`: px the card is over; `rest`: what is still over with the curve at its flattest; below 0, px the page leaves (the curve
// taller).
function daysSky(c, w, nMax, cut = 0, rest = 0) {
  const I = PALETTES.dark, g = SKY_DAYS, today = c.dayKey(c.now), list = forecastDays(c).filter((d) => d.date > today), n = list.length;
  if (n < 2) return '';
  const cw = w / Math.max(2, Math.min(n, nMax - 1)), wa = cw * n, tight = cw < 50, info = dayFacts(c, list);
  const start = Date.parse(`${list[0].date}T00:00:00Z`) / 1000 - c.offset, t1 = start + n * 86400, M = skyModel(c, start, t1);
  if (!M) return daysBlock(c, w, nMax, cut, rest);
  const over = Math.max(0, cut) + rest, grow = cut < 0 ? Math.min(64, -cut) : 0, gT = Math.round(grow / 2);
  // The header, then the sky from `hh` to just over the rain and the wind of the day, the arc of the sun `band` px high at its
  // foot, under the lows of the curve.
  const hh = 26, yT = hh + g.signs[1] + 29 + grow - gT, hT = Math.max(8, 26 + gT - over), band = SKY_SUN.days;
  const WH = WIND_H[c.skyWind], rib = c.skyRain === 'ribbon' ? RIBBON : 0;
  const base = yT + hT + 18 + band, yh = base + 3, hs = yh - hh, yRain = base + 6 + rib, yWind = yRain + 19, H = yWind + WH, id = uid(), pps = cw / 86400, xOf = (t) => (t - start) * pps;
  const clip = list.map((d, i) => roundedRect(cw * i + 2, hh, cw - 4, H - hh, 10)).join('');
  const steps = rainAhead(c).map((x) => ({ from: Math.max(x.at, c.now, start), to: x.at + x.s, r: x.mm / (x.s / 3600) })).filter((b) => b.to > b.from);
  const shown = steps.filter((b) => b.from < t1);
  // Under the cloud, by the hour: the runs of hours with the same sign in their day (laid over the headers, below); the sky moving,
  // their drops fall to the ground under the arcs.
  const codes = hourCodes(c), [sy0, sy1] = g.signs.map((v) => hh + v), from = c.now - (c.now % 3600), falls = { s: '', gy: base };
  let signs = '';
  list.forEach((d, i) => {
    const a = Math.max(start + i * 86400, from), b = start + (i + 1) * 86400;
    let run = null;
    const flush = (end) => { if (run && (run.s.p || run.s.fog || run.s.bolt)) signs += signsIn(run.s, xOf(run.t) + 0.5, sy0, xOf(end) - xOf(run.t) - 1, sy1 - sy0, g.u, (run.t / 3600) >>> 0, yh - 16, 16, c.skyMotion, falls, hh + (g.centre[1] + g.centre[2]) / 2 + 1); run = null; };
    for (let t = a - (a % 3600); t < b; t += 3600) {
      const k = codes.get(t), sg = k ? { ...signOf(k.code, k.mm), bolt: false } : { p: '', n: 0, fog: 0, bolt: false };
      if (run && sameSign(run.s, sg)) continue;
      flush(t); run = { t: Math.max(t, a), s: sg };
    }
    flush(b);
    const pk = stormPeakIn(c, a, b);
    if (pk) {
      const bx = clamp(xOf(pk.t), xOf(a) + 9, xOf(b) - 9), by = hh + (g.centre[1] + g.centre[2]) / 2 + 1;
      if (c.skyMotion) signs += boltFlash(bx, by, (pk.t / 3600) >>> 0);
      signs += boltAt(bx, by, g.u * SKY_BOLT_K, skyBoltColour(pk.lv));
    }
  });
  let svg = skyPaint(c, M, { id, t0: start, pps, wa, top: hh, hs, g, clip, rain: steps, sun: { base, h: band, refs: true }, bottom: H, under: skyRainUnder(c, c.skyRain === 'columns' ? byThree(shown, start) : shown, xOf, base, band - 6, `${id}u`, 2), fall: falls.s ? `<g mask="url(#${id}fm)">${falls.s}</g>` : '' });
  if (rib) svg += list.map((d, i) => `<rect x="${r1(cw * i + 2)}" y="${r1(base + 6)}" width="${r1(cw - 4)}" height="7" fill="#1B2537"/>`).join('') + `<g clip-path="url(#${id}k)">${rainRibbon(shown, xOf, base + 6, 7)}</g>`;
  const share = list.map((d) => { const light = num(d.sunshine_h) ? daylightHours(c, d.date) : null; return light > 0 ? clamp(d.sunshine_h / light, 0, 1) : null; });
  svg += list.map((d, i) => `<rect x="${r1(cw * i + 2)}" y="0" width="${r1(cw - 4)}" height="${hh - 4}" rx="8" fill="${headGlass(share[i])}"/>`).join('');
  const wind = skyWind(c, list.map((d, i) => ({ v: d.wind_max, g: info[i].gust, deg: info[i].deg, day: true })), (i) => cw * i, () => cw, yWind, (i) => cw * (i + 0.5));
  svg += wind.svg;
  // Under the cloud, by the hour: the runs of hours with the same sign in their day.
  svg += signs;
  // On the sky: the one curve of the days (or their high and low), on the picture's colours.
  const C = dayCurve(c, list), on = (i) => !!C && i < C.k && !!C.ext[i], cI = onSky(c);
  const lows = list.map((d, i) => (on(i) ? C.ext[i].lo : d.tmin)), highs = list.map((d, i) => (on(i) ? C.ext[i].hi : d.tmax));
  const lo = Math.floor(Math.min(...lows)) - 1, hi = Math.ceil(Math.max(...highs)) + 1, yOf = (t) => yT + hT - ((t - lo) / (hi - lo)) * hT;
  const mx = list.map((d, i) => ({ x: cw * (i + 0.5), y: yOf(d.tmax) })), mnp = list.map((d, i) => ({ x: cw * (i + 0.5), y: yOf(d.tmin) }));
  const dot = (p, col) => `<circle cx="${r1(p.x)}" cy="${r1(p.y)}" r="3.5" fill="${SKY.halo}" stroke="${col}" stroke-width="2.3"/>`;
  let curve = '';
  const clear = { lines: [], boxes: [] }; // where the falling drops give way (`fallMask`): the curves, their figures
  if (C) curve = oneCurve(cI, { ...C, nights: [] }, list, { cw, wa, n, cut: 0, dC: H - 176, yOf, mx, mn: mnp, id: `${id}x`, dot, on, lo, hi, veil: false, halo: SKY.halo, clear, daily: true });
  else curve = `<svg class="ov" style="top:0" width="${r1(wa)}" height="${H}" viewBox="0 0 ${r1(wa)} ${H}" aria-hidden="true"><defs>${tempStops(I, `${id}a`, list.map((d) => d.tmax), wa)}${tempStops(I, `${id}b`, list.map((d) => d.tmin), wa)}</defs>${freezeLine(I, list.flatMap((d) => [d.tmax, d.tmin]), yOf(0), wa, list.flatMap((d, i) => [figureBox(`${c.fmt(d.tmax)}\u00b0`, 15, mx[i].x, mx[i].y - 23), figureBox(`${c.fmt(d.tmin)}\u00b0`, 13, mnp[i].x, mnp[i].y + 6)]))}` +
    `<path d="${smooth(mx)}" fill="none" stroke="url(#${id}a)" stroke-width="3.5" stroke-linecap="round"/><path d="${smooth(mnp)}" fill="none" stroke="url(#${id}b)" stroke-width="3" stroke-linecap="round"/>` +
    list.map((d, i) => dot(mx[i], tempColour(I, d.tmax)) + dot(mnp[i], tempColour(I, d.tmin))).join('') + '</svg>' +
    list.map((d, i) => `<span class="lb" style="left:${r1(mx[i].x - 22)}px;top:${r1(mx[i].y - 23)}px;width:44px;font-size:15px;color:${tempColour(I, d.tmax)}">${c.fmt(d.tmax)}°</span>` +
      `<span class="lb" style="left:${r1(mnp[i].x - 22)}px;top:${r1(mnp[i].y + 6)}px;width:44px;font-size:13px;font-weight:500;color:${tempColour(I, d.tmin)}">${c.fmt(d.tmin)}°</span>`).join('');
  if (!C) {
    clear.lines.push(smooth(mx), smooth(mnp));
    list.forEach((d, i) => clear.boxes.push({ x: mx[i].x - 15, y: mx[i].y - 21, w: 30, h: 18 }, { x: mnp[i].x - 15, y: mnp[i].y + 8, w: 30, h: 16 }));
  }
  if (falls.s) svg += fallMask(`${id}fm`, wa, H, clear.lines, clear.boxes);
  const head = list.map((d) => `<div class="dh"><b style="color:${SKY.text}">${tight ? c.dayName(d.date) : `${c.dayName(d.date)} ${Number(d.date.slice(8))}`}${stormOfDay(c, d.date) ? boltInline(13, stormColour(I, stormOfDay(c, d.date))) : ''}</b></div>`);
  let s = section(c.t(w < 352 || C ? 'days_title_short' : 'days_title', { n }), rainScale(c, (c.daysTitle || 0) >= 2, SKY_RAIN)) +
    `<div class="defil" data-defil="d"><div class="cols sk-i" style="width:${r1(wa)}px;height:${H}px${darkVars}">` +
    `<svg class="ov" style="top:0" width="${r1(wa)}" height="${H}" viewBox="0 0 ${r1(wa)} ${H}" aria-hidden="true">${svg}</svg>${curve}`;
  s += cells(n, 2, head);
  s += cells(n, yRain, list.map((d) => {
    const mm = num(d.rain_mm) ? d.rain_mm : null, wet = mm !== null && mm >= 0.5;
    const txt = mm === null ? '' : wet ? `${mm < 1 ? c.fmt(mm, 1) : c.fmt(mm)}&nbsp;mm` : c.t('dry');
    return `<div class="db"><b class="dm" style="color:${wet ? dayRainTone(c, d, I) : I.t3}">${txt}</b></div>`;
  }));
  s += cells(n, yWind + wind.at, wind.cells);
  return `<div class="bloc aere peint${tight ? ' serre' : ''}">${s}</div></div></div>`;
}

// ------------------------------------------------------------------------------------------------------------------ now
// The trend of the pressure, the rule of the Vigie site: a change of 1 hPa or more in 3 hours, read on the history of the answer.
function pressureTrend(c) {
  const ph = (Array.isArray(c.point?.pressure_history) ? c.point.pressure_history : []).filter((x) => x && num(x.time_utc) && num(x.pressure_hpa)).sort((a, b) => a.time_utc - b.time_utc);
  if (ph.length < 2) return '';
  const last = ph[ph.length - 1];
  if (c.now - last.time_utc > 3 * 3600) return '';
  const old = ph.reduce((a, x) => (Math.abs(x.time_utc - (last.time_utc - 10800)) < Math.abs(a.time_utc - (last.time_utc - 10800)) ? x : a));
  const hours = (last.time_utc - old.time_utc) / 3600;
  if (hours < 1.5) return '';
  const per3 = ((last.pressure_hpa - old.pressure_hpa) * 3) / hours;
  return per3 >= 1 ? '\u2197' : per3 <= -1 ? '\u2198' : '\u2192';
}
// The European air quality index in the bands of the site, and their colours.
const AQI_FROM = [20, 40, 60, 80, 100];
const AQI_TONE = ['vert', 'vert', 'jaune', 'orange', 'rouge', 'rouge'];

// ---------------------------------------------------------------------------------------------------- the sky, the gauges
// The home page in France since 2026-12-01 (sketch A, "arc and gauges", chosen by the author with its colours): the clock and
// the date head the card, four gauges stand beside now (the wind, the pressure, the humidity, the air; in a row on a wide card,
// with the clouds by level and the freezing level), and a band of the sky draws the course of the sun over the day, the UV and
// the moon. The bands of colour of the gauges (the UV's are the WHO's, the air's the site's):
const WIND_FROM = [20, 40, 60, 80], WIND_TONE = ['vert', 'vent', 'jaune', 'orange', 'rouge'];
const BARO_FROM = [990, 1005, 1020, 1035], BARO_TONE = ['rouge', 'pluie', 't2', 'jaune', 'orange'];
const HUM_FROM = [30, 60, 80], HUM_TONE = ['orange', 'vert', 'vent', 'pluie'];
const UV_FROM = [3, 6, 8, 11], UV_TONE = ['vert', 'jaune', 'orange', 'rouge', 'violet'];
const notch = (from, v) => from.filter((b) => v >= b).length;
const windTone = (P, v) => P[WIND_TONE[notch(WIND_FROM, v)]];
const capital = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

// The local day of now (`back` days before): its start, sunrise, sunset and length to 20 s (none in a polar day or night), the
// highest the sun goes, and the height of the sun at any time.
function sunDay(c, back = 0) {
  const co = c.point?.coordinates;
  if (!num(co?.lat) || !num(co?.lon)) return null;
  const start = Date.parse(`${c.dayKey(c.now - back * 86400)}T00:00:00Z`) / 1000 - c.offset;
  const el = (ts) => sunElevation(co.lat, co.lon, ts), up = (ts) => el(ts) > -0.833;
  let rise = null, set = null, prev = up(start), top = -90;
  for (let ts = start + 300; ts <= start + 86400; ts += 300) {
    const e = el(ts), u = e > -0.833;
    top = Math.max(top, e);
    if (u !== prev) {
      let a = ts - 300, b = ts;
      while (b - a > 20) { const m = (a + b) / 2; if (up(m) === prev) a = m; else b = m; }
      if (u && rise === null) rise = Math.round(b);
      if (!u && set === null) set = Math.round(b);
    }
    prev = u;
  }
  return { start, rise, set, top, el, len: rise !== null && set !== null && set > rise ? set - rise : null };
}
// The moon at a time: the part of it lit and whether it grows (Meeus, Astronomical Algorithms, ch. 48, its short series: about
// 1 % of the disc), and its phase angle to draw the disc.
function moonPhase(ts) {
  const T = (ts / 86400 + 2440587.5 - 2451545) / 36525;
  const D = 297.8501921 + 445267.1114034 * T, M = 357.5291092 + 35999.0502909 * T, Mp = 134.9633964 + 477198.8675055 * T;
  const s = (deg) => Math.sin(rad(deg));
  const i = 180 - D - 6.289 * s(Mp) + 2.1 * s(M) - 1.274 * s(2 * D - Mp) - 0.658 * s(2 * D) - 0.214 * s(2 * Mp) - 0.11 * s(D);
  return { lit: (1 + Math.cos(rad(i))) / 2, waxing: ((D % 360) + 360) % 360 < 180, cos: Math.cos(rad(i)) };
}
// The disc of the moon, its lit part in the colour of the moon icon, the rest faint.
// Whether the moon is lit on its right as seen from the place: the side the API gives at the transit nearest to now while the moon
// grows or wanes as now; without it, a waxing moon is lit on the right north of the equator, on the left south of it.
function moonRight(c, m) {
  const p = moonPasses(c).reduce((a, b) => (!a || Math.abs(b.top - c.now) < Math.abs(a.top - c.now) ? b : a), null);
  const raw = c.point?.moon?.passes?.find((x) => x?.transit_utc === p?.top);
  if (p && raw?.waxing === m.waxing && num(raw.bright_limb_deg)) return p.psi < 180;
  return m.waxing !== (c.point?.coordinates?.lat < 0);
}
function moonDisc(P, s, m, right = m.waxing) {
  const r = s / 2 - 1, cx = s / 2, cy = s / 2, k = -m.cos, rx = Math.abs(k) * r;
  const d = `M${cx} ${r1(cy - r)} A${r1(r)} ${r1(r)} 0 0 ${right ? 1 : 0} ${cx} ${r1(cy + r)} A${r1(rx)} ${r1(r)} 0 0 ${(k > 0) === right ? 0 : 1} ${cx} ${r1(cy - r)}Z`;
  return `<svg width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" aria-hidden="true" style="flex:none"><circle cx="${cx}" cy="${cy}" r="${r1(r)}" fill="${alpha(P.t4, 0.35)}"/><path d="${d}" fill="${P.icon.lune}"/></svg>`;
}
const dayLength = (c, s) => { const m = Math.round(s / 60), h = Math.floor(m / 60); return c.lang === 'fr' ? `${h}&nbsp;h&nbsp;${pad2(m % 60)}` : `${h}h&nbsp;${pad2(m % 60)}m`; };

// The band of the sky: the height of the sun over the local day (gold above the horizon, dotted at night), the sun (or the moon
// below the horizon) at the time it is, sunrise and sunset where the curve crosses the horizon, the length of the day and what it
// gained on yesterday, the UV now and its highest of the day, and the moon. `h`: its height, border included. A narrow band
// leaves out the highest UV, then the word of the UV and what the day gained (300 px: they ran into each other).
function skyBand(c, w, h) {
  const P = c.P, D = sunDay(c);
  if (!D) return '';
  if (h === 'ligne') return skyLine(c, w, D);
  const Y = sunDay(c, 1), id = uid(), m = moonPhase(c.now);
  const gw = w - 18 - 70, sh = h - 8, base = Math.round(sh * 0.64), up = base - 6, down = sh - base - 14;
  const scale = Math.max(50, D.top);
  const X = (ts) => 4 + ((ts - D.start) / 86400) * (gw - 8);
  const Yv = (e) => (e >= 0 ? base - Math.min(e / scale, 1) * up : base + Math.min(-e / 40, 1) * down);
  const pts = [];
  for (let k = 0; k <= 96; k++) { const ts = D.start + k * 900; pts.push([X(ts), Yv(D.el(ts))]); }
  const path = pts.map((p, i) => `${i ? 'L' : 'M'}${r1(p[0])} ${r1(p[1])}`).join('');
  const nowX = X(c.now), nowE = D.el(c.now), nowY = Yv(nowE);
  let s = `<svg width="${gw}" height="${sh}" viewBox="0 0 ${gw} ${sh}" aria-hidden="true" style="flex:none;overflow:visible"><defs>` +
    `<clipPath id="${id}u"><rect x="0" y="-20" width="${gw}" height="${base + 20}"/></clipPath><clipPath id="${id}d"><rect x="0" y="${base}" width="${gw}" height="${sh}"/></clipPath>` +
    `<linearGradient id="${id}g" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${P.lueurSoleil}" stop-opacity=".55"/><stop offset="1" stop-color="${P.lueurSoleil}" stop-opacity=".04"/></linearGradient></defs>` +
    `<path d="${path} L${r1(pts[pts.length - 1][0])} ${base} L${r1(pts[0][0])} ${base}Z" fill="url(#${id}g)" clip-path="url(#${id}u)"/>` +
    `<path class="course" d="${path}" fill="none" stroke="${P.lueurSoleil}" stroke-width="2.5" clip-path="url(#${id}u)"/>` +
    `<path d="${path}" fill="none" stroke="${alpha(P.lueurNuit, 0.8)}" stroke-width="1.6" stroke-dasharray="3 3" clip-path="url(#${id}d)"/>` +
    `<line x1="0" x2="${gw}" y1="${base}" y2="${base}" stroke="${P.t4}" stroke-width="1"/>`;
  for (const hh of [6, 12, 18]) {
    const x = r1(X(D.start + hh * 3600));
    s += `<line x1="${x}" x2="${x}" y1="${base - 3}" y2="${base + 3}" stroke="${P.t4}"/><text x="${x}" y="${sh - 1}" font-size="9.5" fill="${P.t4}" text-anchor="middle">${c.lang === 'fr' ? `${hh}&#8239;h` : `${pad2(hh)}:00`}</text>`;
  }
  if (nowE > -0.833) s += `<circle cx="${r1(nowX)}" cy="${r1(nowY)}" r="11" fill="${alpha(P.icon.soleil, 0.22)}"/><circle class="astre" cx="${r1(nowX)}" cy="${r1(nowY)}" r="6.5" fill="${P.icon.soleil}"/>`;
  else s += `<circle class="astre" cx="${r1(nowX)}" cy="${r1(nowY)}" r="5" fill="${P.icon.lune}" stroke="${alpha(P.lueurNuit, 0.9)}" stroke-width="1.5"/>`;
  const label = (ts, txt, anchor, dx) => `<text x="${r1(X(ts) + dx)}" y="${base - 5}" font-size="11.5" font-weight="700" fill="${P.texte}" text-anchor="${anchor}">${txt}</text>`;
  if (D.rise !== null) s += `<circle cx="${r1(X(D.rise))}" cy="${base}" r="3.2" fill="${P.jaune}"/>` + label(D.rise, `\u2191&nbsp;${c.hm(D.rise)}`, 'end', -5);
  if (D.set !== null) s += `<circle cx="${r1(X(D.set))}" cy="${base}" r="3.2" fill="${P.orange}"/>` + label(D.set, `\u2193&nbsp;${c.hm(D.set)}`, 'start', 5);
  const uv = c.point?.current?.uv_index, uvMax = c.point?.daily?.[0]?.uv_max;
  if (num(uv)) {
    const n = notch(UV_FROM, uv), col = P[UV_TONE[n]];
    s += `<rect x="${gw - 22}" y="1" width="20" height="16" rx="5" fill="${col}"/><text x="${gw - 12}" y="13" font-size="11" font-weight="800" fill="${P.sur}" text-anchor="middle">${c.fmt(uv)}</text>` +
      `<text x="${gw - 26}" y="13" font-size="10.5" fill="${P.t2}" text-anchor="end">UV${gw >= 220 ? ` <tspan font-weight="700" fill="${col}">${c.t('uv_words')[n]}</tspan>` : ''}${num(uvMax) && gw >= 270 ? ` · max ${c.fmt(uvMax)}` : ''}</text>`;
  }
  if (D.len) {
    const gain = Y?.len ? Math.round((D.len - Y.len) / 60) : 0;
    s += `<text x="2" y="13" font-size="11" fill="${P.t2}">${c.t('daylight', { d: `<tspan font-weight="700" fill="${P.texte}">${dayLength(c, D.len)}</tspan>` })}${gain && gw >= 200 ? ` · ${gain > 0 ? '+' : '\u2212'}${Math.abs(gain)}&nbsp;min` : ''}</text>`;
  }
  const moon = `<div class="lune">${moonDisc(P, 30, m, moonRight(c, m))}<b>${c.t('moon_lit', { n: c.fmt(m.lit * 100) })}</b><small>${c.t(m.waxing ? 'moon_waxing' : 'moon_waning')}</small></div>`;
  return `<div class="ciel" style="height:${h}px">${s}</svg>${moon}</div>`;
}

// The band of the sky on one line, when the home page would not fit the card otherwise: the course of the day in small, sunrise
// and sunset, the length of the day where there is room, the UV and the moon. On the narrowest cards (under 320 px inside) the
// course is shorter, the blocks closer and the two times without their dot: at 300 px the line was 11 px too wide for the band
// (measured in Roboto, 2026-12-01). Should the times still not fit, they are cut rather than the moon pushed past the edge.
function skyLine(c, w, D) {
  const P = c.P, m = moonPhase(c.now), tight = w < 320, aw = tight ? 40 : 54, ah = 18, cur = c.point?.current || {};
  const X = (ts) => 2 + ((ts - D.start) / 86400) * (aw - 4), Yv = (e) => ah - 2 - Math.max(0, e / Math.max(50, D.top)) * (ah - 6);
  const pts = [];
  for (let k = 0; k <= 48; k++) { const ts = D.start + k * 1800; pts.push(`${k ? 'L' : 'M'}${r1(X(ts))} ${r1(Yv(D.el(ts)))}`); }
  const up = D.el(c.now) > -0.833;
  const arc = `<svg width="${aw}" height="${ah}" viewBox="0 0 ${aw} ${ah}" aria-hidden="true" style="flex:none"><line x1="0" x2="${aw}" y1="${ah - 2}" y2="${ah - 2}" stroke="${P.t4}"/>` +
    `<path class="course" d="${pts.join('')}" fill="none" stroke="${P.lueurSoleil}" stroke-width="2"/><circle cx="${r1(X(c.now))}" cy="${r1(up ? Yv(D.el(c.now)) : ah - 2)}" r="3.5" fill="${up ? P.icon.soleil : P.icon.lune}"/></svg>`;
  const times = [D.rise !== null ? `\u2191&nbsp;${c.hm(D.rise)}` : '', D.set !== null ? `\u2193&nbsp;${c.hm(D.set)}` : ''].filter(Boolean).join(tight ? ' ' : ' · ');
  const len = D.len && w >= 420 ? `<span class="dj">${c.t('daylight', { d: dayLength(c, D.len) })}</span>` : '';
  const uv = num(cur.uv_index) ? `<span class="uvb" style="background:${P[UV_TONE[notch(UV_FROM, cur.uv_index)]]};color:${P.sur}">UV&nbsp;${c.fmt(cur.uv_index)}</span>` : '';
  return `<div class="ciel ligne${tight ? ' serre' : ''}">${arc}<b>${times}</b>${len}${uv}<span class="ml2">${moonDisc(P, 16, m, moonRight(c, m))}${c.fmt(m.lit * 100)}&nbsp;%</span></div>`;
}

// The gauges. The compass: a ring in the colour of the wind's strength, the arrow going where the wind goes, the north up.
function compass(P, s, deg, v) {
  const col = windTone(P, v), r = s / 2 - 2;
  let t = `<svg width="${s}" height="${s}" viewBox="${-s / 2} ${-s / 2} ${s} ${s}" aria-hidden="true" style="flex:none"><circle r="${r}" fill="${alpha(col, 0.14)}" stroke="${col}" stroke-width="1.8"/>`;
  for (let a = 0; a < 360; a += 45) t += `<line x1="0" y1="${-r}" x2="0" y2="${-r + (a % 90 ? 2 : 4)}" stroke="${alpha(P.t3, 0.9)}" transform="rotate(${a})"/>`;
  t += `<text y="${r1(-r + 10.5)}" font-size="7.5" font-weight="700" fill="${P.t3}" text-anchor="middle">N</text>`;
  if (num(deg)) t += `<g transform="rotate(${(deg + 180) % 360})"><path d="M0 ${r1(-r + 5)} L${r1(r * 0.32)} ${r1(r * 0.55)} L0 ${r1(r * 0.3)} L${r1(-r * 0.32)} ${r1(r * 0.55)}Z" fill="${col}"/></g>`;
  return `${t}</svg>`;
}
// The barometer: a half dial from 970 to 1050 hPa in its five bands, and the needle.
function baroDial(P, w, hpa) {
  const h = Math.round(w * 0.58), cx = w / 2, cy = h - 3, r = w / 2 - 4, lo = 970, hi = 1050;
  const ang = (v) => Math.PI * (1 - (clamp(v, lo, hi) - lo) / (hi - lo)), pt = (v, rr) => [cx + rr * Math.cos(ang(v)), cy - rr * Math.sin(ang(v))];
  let s = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true" style="flex:none">`;
  [lo, ...BARO_FROM].forEach((from, i) => {
    const to = BARO_FROM[i] ?? hi, [x0, y0] = pt(from, r), [x1, y1] = pt(to, r), key = BARO_TONE[i];
    s += `<path d="M${r1(x0)} ${r1(y0)} A${r} ${r} 0 0 1 ${r1(x1)} ${r1(y1)}" fill="none" stroke="${key === 't2' ? alpha(P.t3, 0.7) : P[key]}" stroke-width="5"/>`;
  });
  const [nx, ny] = pt(hpa, r - 7);
  return `${s}<line x1="${cx}" y1="${cy}" x2="${r1(nx)}" y2="${r1(ny)}" stroke="${P.texte}" stroke-width="2.2" stroke-linecap="round"/><circle cx="${cx}" cy="${cy}" r="3" fill="${P.texte}"/></svg>`;
}
// A drop filled to the humidity.
function dropGauge(P, s, pct, col) {
  const id = uid(), y = r1(s * (1 - clamp(pct, 0, 100) / 100));
  const d = `M${s / 2} 1 C${s / 2} 1 ${r1(s * 0.12)} ${r1(s * 0.46)} ${r1(s * 0.12)} ${r1(s * 0.64)} A${r1(s * 0.38)} ${r1(s * 0.36)} 0 0 0 ${r1(s * 0.88)} ${r1(s * 0.64)} C${r1(s * 0.88)} ${r1(s * 0.46)} ${s / 2} 1 ${s / 2} 1Z`;
  return `<svg width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" aria-hidden="true" style="flex:none"><defs><clipPath id="${id}"><path d="${d}"/></clipPath></defs>` +
    `<path d="${d}" fill="${alpha(col, 0.14)}" stroke="${col}" stroke-width="1.5"/><rect x="0" y="${y}" width="${s}" height="${s}" fill="${col}" clip-path="url(#${id})" opacity=".85"/></svg>`;
}
// The ring of the air: the six bands of the European index, the one of now full.
function airRing(P, s, i) {
  const r = s / 2 - 3, cx = s / 2, cy = s / 2, a0 = 135, span = 270, n = 6, gap = 6;
  let t = `<svg width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" aria-hidden="true" style="flex:none">`;
  for (let k = 0; k < n; k++) {
    const a = rad(a0 + (span / n) * k + gap / 2), b = rad(a0 + (span / n) * (k + 1) - gap / 2), col = P[AQI_TONE[k]];
    t += `<path d="M${r1(cx + r * Math.cos(a))} ${r1(cy + r * Math.sin(a))} A${r} ${r} 0 0 1 ${r1(cx + r * Math.cos(b))} ${r1(cy + r * Math.sin(b))}" fill="none" stroke="${k === i ? col : alpha(col, 0.28)}" stroke-width="${k === i ? 5 : 3.5}" stroke-linecap="round"/>`;
  }
  return `${t}<circle cx="${cx}" cy="${cy}" r="${r1(r * 0.35)}" fill="${P[AQI_TONE[i]]}"/></svg>`;
}
// The clouds by level, high, middle and low, in three bars.
function cloudBars(c, w, low, mid, high) {
  const P = c.P, h = 30;
  let s = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true" style="flex:none">`;
  [high, mid, low].forEach((v, i) => {
    const y = i * 10 + 1;
    s += `<text x="0" y="${y + 7.5}" font-size="8" font-weight="700" fill="${P.t4}">${c.t('cloud_levels')[i]}</text><rect x="10" y="${y}" width="${w - 10}" height="7" rx="3.5" fill="${alpha(P.t4, 0.25)}"/>` +
      (num(v) ? `<rect x="10" y="${y}" width="${r1(((w - 10) * clamp(v, 0, 100)) / 100)}" height="7" rx="3.5" fill="${P.icon.nuage}" opacity=".9"/>` : '');
  });
  return `${s}</svg>`;
}
// The freezing level: a mountain, the line of the frost at its height (0 to 4 000 m).
function frostLine(P, s, m) {
  const y = r1(s - 2 - (clamp(m, 0, 4000) / 4000) * (s - 6));
  return `<svg width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" aria-hidden="true" style="flex:none"><path d="M1 ${s - 1} L${r1(s * 0.42)} ${r1(s * 0.12)} L${r1(s * 0.62)} ${r1(s * 0.45)} L${r1(s * 0.74)} ${r1(s * 0.3)} L${s - 1} ${s - 1}Z" fill="${alpha(P.t3, 0.35)}" stroke="${P.t3}" stroke-width="1"/>` +
    `<line x1="0" x2="${s}" y1="${y}" y2="${y}" stroke="${P.vent}" stroke-width="1.6" stroke-dasharray="3 2"/></svg>`;
}
// The gauges of now: the wind, the pressure and its trend, the humidity, the air; with `row` (a wide card) the clouds and the
// freezing level of the hour too. 2 x 2 beside now on a phone, in a row under it when there is no room beside.
function gauges(c, row, width = 0) {
  const P = c.P, cur = c.point?.current || {}, h0 = currentHours(c)[0] || {}, g = [], z = row === 'petites mini' ? 0.7 : row === 'petites' ? 0.82 : 1, sz = (n) => Math.round(n * z);
  const one = (key, gfx, v, sub, col) => `<div class="jauge" data-g="${key}" style="border-color:${alpha(col, 0.4)};background:${alpha(col, 0.08)}">${gfx}<span><b style="color:${col}">${v}</b><small>${sub}</small></span></div>`;
  if (num(cur.wind_kmh)) {
    const dir = num(cur.wind_deg) ? c.t('part_dirs')[c.sector(cur.wind_deg)] : '';
    const gust = num(cur.gust_kmh) ? `${c.t('gusts_abbr')} ${c.fmt(cur.gust_kmh)}` : '';
    g.push(one('wind', compass(P, sz(28), cur.wind_deg, cur.wind_kmh), `${c.fmt(cur.wind_kmh)}<small> km/h</small>`, [dir, gust].filter(Boolean).join(' · '), windTone(P, cur.wind_kmh)));
  }
  if (num(cur.pressure_hpa)) {
    const n = notch(BARO_FROM, cur.pressure_hpa), tr = pressureTrend(c);
    g.push(one('pressure', baroDial(P, sz(30), cur.pressure_hpa), `${c.fmt(cur.pressure_hpa)}${tr ? `&nbsp;${tr}` : ''}`, c.t('baro_words')[n], P[BARO_TONE[n]]));
  }
  if (num(cur.humidity_pct)) {
    const n = notch(HUM_FROM, cur.humidity_pct), col = P[HUM_TONE[n]];
    g.push(one('humidity', dropGauge(P, sz(24), cur.humidity_pct, col), `${c.fmt(cur.humidity_pct)}&nbsp;%`, c.t('hum_words')[n], col));
  }
  if (num(cur.aqi_eu)) {
    const n = notch(AQI_FROM, cur.aqi_eu);
    g.push(one('air', airRing(P, sz(26), n), capital(c.t('aqi_word')[n]), c.t('air_k'), P[AQI_TONE[n]]));
  }
  if (row === 'rang') {
    if (num(h0.cloud_cover_pct)) g.push(one('clouds', cloudBars(c, 40, h0.cloud_low_pct, h0.cloud_mid_pct, h0.cloud_high_pct), `${c.fmt(h0.cloud_cover_pct)}&nbsp;%`, c.t('clouds_k'), P.t2));
    if (num(h0.freezing_level_m)) g.push(one('freezing', frostLine(P, 24, h0.freezing_level_m), `${c.fmt(h0.freezing_level_m)}&nbsp;m`, c.t('freezing_k'), P.vent));
  }
  return g.length ? `<div class="jauges${row ? ` ${row}` : ''}"${width ? ` style="width:${width}px"` : ''}>${g.join('')}</div>` : '';
}

// Now on the home page: icon, temperature in its colour, the weather (on two lines at most) and the feeling; the gauges beside
// it, 2 x 2. A phone's card (under 448 px inside) puts now in a column, icon and temperature over the words, to leave the gauges
// the room of their words; when a text is still cut (measured in `_render`, `c.nowLess`), the gauges go under now, in a row.
function homeNow(c, w, withGauges = true) {
  const P = c.P, m = momentOfPoint(c), less = c.nowLess || 0;
  c.nowLevel = less; // what the card measures after drawing starts from (_render)
  const words = (k) => `${m.label ? `<b class="wx" style="font-size:${Math.round(15 * Math.min(k, 1.1))}px">${esc(m.label)}</b>` : ''}${num(m.feels) ? `<span>${c.t('feels', { t: tempSpan(c, m.feels) })}</span>` : ''}`;
  const temp = (fs) => (num(m.temp) ? `<span class="temp" style="font-size:${fs}px;color:${tempColour(P, m.temp)}">${c.fmt(m.temp)}°</span>` : '');
  if (withGauges && !less && !c.wide && w < 448) {
    const tiny = w < 308, col = tiny ? 90 : clamp(Math.round(w * 0.32), 100, 128); // under 340 px, all a little smaller
    return `<div class="now col"><div class="now-t" style="width:${col}px"><div class="nt">${icon(P, m.kind, tiny ? 30 : 34)}${temp(tiny ? 32 : 36)}</div>${words(tiny ? 0.8 : 0.87)}</div>` +
      `${gauges(c, tiny ? 'petites mini' : 'petites', w - col - 8)}</div>`;
  }
  const k = clamp(w / 448, 0.8, c.wide ? 1.25 : 1);
  const beside = withGauges && !less ? gauges(c, '', 212) : '';
  const now = `<div class="now" style="min-height:${Math.round(64 * k)}px">${icon(P, m.kind, Math.round(54 * k))}${temp(Math.round(52 * k))}<div class="now-t">${words(k)}</div>${beside}</div>`;
  return withGauges && less ? `${now}${gauges(c, 'quatre')}` : now;
}

// The head of the home page: the clock (the time of the place, kept by `_clockSync`) and the date, the place and the time of the
// answer smaller (or the pill of the warning, the place under it). Narrower, measured in `_render` (`c.clockLess`): without the
// time of the answer, then a smaller clock and a short date.
function clockTop(c, head, bar) {
  const P = c.P, less = c.clockLess || 0, d = c.local(c.now), day = d.getUTCDate();
  const wd = new Intl.DateTimeFormat(c.lang, { weekday: less >= 2 ? 'short' : 'long', timeZone: 'UTC' }).format(d).replace('.', '');
  const mo = new Intl.DateTimeFormat(c.lang, { month: less >= 2 ? 'short' : 'long', timeZone: 'UTC' }).format(d).replace('.', '');
  const date = c.lang === 'fr' ? `${day === 1 ? '1<sup>er</sup>' : day}&nbsp;${mo}` : `${mo}&nbsp;${day}`;
  const big = Math.round((c.wide ? 46 : 40) * (less >= 2 ? 0.85 : 1));
  const clock = `<div class="horloge"><span class="hh" data-tz="${c.offset}" data-day="${c.dayKey(c.now)}" style="font-size:${big}px">${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}</span>` +
    `<span class="jd"><b>${esc(capital(wd))}</b><span>${date}</span></span></div>`;
  const warn = LEVEL_COLOUR[c.data?.warnings?.max_level] ? (c.wide ? head.right : head.right.replace('class="pastille"', 'class="pastille petite"')) : '';
  const read = c.data?.read_utc, upd = num(read) && !warn && less < 1 ? `<small> · ${c.t('updated_short', { t: c.hm(read) })}</small>` : '';
  const name = esc(c.config.name || placeName(c.data?.title));
  const at = c.config._at, g = at ? savedIcon(at) : 'repere', col = at ? P.accent : P.t3;
  const place = c.atMenuOn
    ? `<button class="lh choix" data-at-menu aria-expanded="${!!c.atMenuOpen}" aria-label="${c.t('at_menu')}" title="${c.t('at_menu')}">${glyph(g, 13, col)}<b>${name}</b>${upd}${glyph('chevron', 12, P.t3, 2.4)}</button>`
    : `<span class="lh">${glyph(g, 13, col)}<b>${name}</b>${upd}</span>`;
  const side = `<div class="cote">${warn}${place}</div>`;
  return c.wide ? `<div class="entete mur horloge-tete">${clock}${side}${bar}</div><div style="height:16px"></div>`
    : `<div class="entete horloge-tete">${clock}${side}</div>${bar || '<div style="height:12px"></div>'}`;
}

// ----------------------------------------------------------------------------------------------------------------- rain
// The steps of the nowcast still to come (the one in progress included), in mm/h: twelve 5-minute rates (PIAF) or four
// 15-minute amounts. `at` is the start of a step; an older API without `start_utc` counts from now (`known` false).
function nowcastBars(c) {
  const rn = c.point?.rain_nowcast;
  const rates = Array.isArray(rn?.rate_5m_mm_h) && rn.rate_5m_mm_h.length && rn.rate_5m_mm_h.every(num) ? rn.rate_5m_mm_h : null;
  const steps = Array.isArray(rn?.mm_per_step) && rn.mm_per_step.length && rn.mm_per_step.every(num) ? rn.mm_per_step : null;
  if (!rates && !steps) return [];
  const minutes = rates ? 5 : rn.interval_minutes || 15, start = num(rn.start_utc) ? rn.start_utc : null;
  // The step of now is the radar's when it was read (measuredNow): the strongest class of the place and of 1 km around it, as
  // the API reads it for the weather of now (ADR 0101 of the API): a shower beside a nearly dry pixel of the place is said.
  // Wet with no class the radar gives (neither on the place nor within 1 km) over a dry step of the forecast, the step has no
  // rate known (`noRate`): drawn at the first class, said with no strength (« Il pleut » alone, as the website).
  const measured = measuredNow(c);
  const radar = measured ? Math.max(num(rn.radar_mm_h) ? rn.radar_mm_h : 0, num(rn.radar_near_mm_h) ? rn.radar_near_mm_h : 0) : 0;
  return (rates || steps.map((v) => (v * 60) / minutes)).map((r, i) => ({ r, minutes, known: start !== null, at: (start ?? c.now) + i * minutes * 60 }))
    .filter((b) => !b.known || b.at + b.minutes * 60 > c.now)
    .map((b) => {
      if (measured === null || !b.known || b.at > c.now) return b;
      if (!measured) return { ...b, r: 0 };
      const r = Math.max(b.r, radar);
      return r > 0 ? { ...b, r } : { ...b, r: 0.1, noRate: true };
    });
}
const SNOWY = ['snow', 'wet_snow', 'snow_pellets'];
// The kind of precipitation of a WMO code, in the words of AROME-PI.
function wmoPrecip(code) {
  if (!num(code)) return 'rain';
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return 'snow';
  if (code === 56 || code === 57 || code === 66 || code === 67) return 'freezing';
  return code >= 51 && code <= 55 ? 'drizzle' : 'rain';
}
// Whether a WMO code says a precipitation (51 and over): 0 to 3, 45 and 48 say none, so nothing of its kind.
const precipCode = (code) => num(code) && code >= 50;
// The kind of precipitation at a time: AROME-PI's step there, else the hour of the answer, else the weather now. An hour whose
// code says no precipitation leaves the kind to the weather now: under an overcast hour (3), the snow the API sets now (71)
// is snow, not rain.
function kindAt(c, ts) {
  const st = c.point?.short_term, m = (st?.interval_minutes || 15) * 60;
  const s = (Array.isArray(st?.steps) ? st.steps : []).find((x) => num(x.time_utc) && x.time_utc - m <= ts && ts < x.time_utc && typeof x.precipitation === 'string' && x.precipitation !== 'none');
  if (s) return s.precipitation;
  const h = currentHours(c).find((x) => x.time_utc <= ts && ts < x.time_utc + 3600);
  return wmoPrecip([h?.weather_code, c.point?.current?.weather_code].find(precipCode));
}
// The rain from now on, as one list of slots: the nowcast first, then AROME-PI by 15 minutes, then the hours; each source only
// after the end of the one before. A slot: {from, to, wet, kind, r} (r in mm per hour, null when unknown).
function rainSlots(c) {
  const out = [];
  let end = c.now;
  const push = (from, to, wet, kind, r) => { if (to <= end) return; out.push({ from: Math.max(from, end), to, wet, kind, r }); end = to; };
  for (const b of nowcastBars(c)) push(b.at, b.at + b.minutes * 60, b.r > 0, null, b.noRate ? null : b.r);
  const st = c.point?.short_term, m = (st?.interval_minutes || 15) * 60;
  for (const s of Array.isArray(st?.steps) ? st.steps : []) {
    if (num(s.time_utc) && typeof s.precipitation === 'string') push(s.time_utc - m, s.time_utc, rainsAt(s), s.precipitation === 'none' ? null : s.precipitation, num(s.rain_mm) ? s.rain_mm * 3600 / m : null);
  }
  for (const h of currentHours(c)) if (num(h.precipitation_mm)) push(h.time_utc, h.time_utc + 3600, h.precipitation_mm >= 0.1, wmoPrecip(h.weather_code), h.precipitation_mm);
  return out;
}
// The rain from now slice by slice at the finest step the answer gives, for the cases of the drawn sky ({from, to, r, kind,
// wet}, r in mm per hour): the nowcast's steps (5 minutes over its hour, the step of now as the radar measured it:
// `nowcastBars`), then AROME-PI's quarter hours (about 5 hours; each ends at its `time_utc`), then the hours of `rain_hourly`
// (`rainAhead`); each source from where the one before ends. `wet` is the one rule of the card for "it rains" (`rainsAt`); the
// drops, the bar of the slices, the veil and the amount of a case all follow it (the owner, 2026-12-13: "why don't we have the
// same thing on the detection of the rain?": the bar marked 0.01 mm that AROME-PI calls no rain, the veil missed its light rain).
function rainSlices(c) {
  const out = [];
  let end = c.now;
  const push = (from, to, r, kind, wet) => { if (to <= end || !num(r)) return; out.push({ from: Math.max(from, end), to, r: Math.max(0, r), kind, wet }); end = to; };
  for (const b of nowcastBars(c)) push(b.at, b.at + b.minutes * 60, b.r, null, b.r > 0);
  const st = c.point?.short_term, m = (st?.interval_minutes || 15) * 60;
  for (const s of Array.isArray(st?.steps) ? st.steps : []) {
    if (!num(s.time_utc) || typeof s.precipitation !== 'string') continue;
    const wet = rainsAt(s);
    push(s.time_utc - m, s.time_utc, num(s.rain_mm) ? (s.rain_mm * 3600) / m : wet ? 0.1 : 0, s.precipitation !== 'none' ? s.precipitation : null, wet);
  }
  for (const h of rainAhead(c)) push(h.at, h.at + h.s, (h.mm * 3600) / h.s, null, h.mm >= 0.1);
  return out;
}
// Whether a quarter hour of AROME-PI rains: its kind, or an amount of 0.05 mm at least (as the rain tile says it, `nextShower`).
const rainsAt = (s) => (typeof s.precipitation === 'string' && s.precipitation !== 'none') || (num(s.rain_mm) && s.rain_mm >= 0.05);
const intensity = (r) => (r >= RAIN_HEAVY ? 'int_heavy' : r >= RAIN_MODERATE ? 'int_moderate' : 'int_light');
const dayAndHour = (c, ts) => { const d = dayWord(c, ts, false); return { d: d ? `${d} ` : '', t: c.hm(ts) }; };
// After a dry hour: when the next rain comes, or until when it stays dry.
function nextRain(c, after) {
  const slots = rainSlots(c), wet = slots.find((s) => s.wet && s.to > after);
  if (wet) return c.t('next_rain', dayAndHour(c, Math.max(wet.from, after)));
  const last = slots[slots.length - 1];
  return last && last.to > after ? c.t('dry_until', dayAndHour(c, last.to)) : '';
}
// The first rain of AROME-PI's quarter hours that goes on after `after`, with its amount: {from, to, mm, kind, steps, m}; null
// when the answer gives no amounts (an API from before them) or AROME-PI sees no rain in its six hours. A step ends at its
// `time_utc` (the API's, the gateway's: the end of its 15 minutes).
function nextShower(c, after) {
  const st = c.point?.short_term, m = (st?.interval_minutes || 15) * 60;
  const steps = (Array.isArray(st?.steps) ? st.steps : []).filter((x) => num(x.time_utc) && x.time_utc > c.now);
  if (!steps.some((x) => num(x.rain_mm))) return null;
  const wet = rainsAt;
  const i0 = steps.findIndex((x) => x.time_utc > after && wet(x));
  if (i0 < 0) return null;
  let i1 = i0, mm = 0;
  for (; i1 < steps.length && wet(steps[i1]); i1++) mm += num(steps[i1].rain_mm) ? steps[i1].rain_mm : 0;
  const kind = steps[i0].precipitation && steps[i0].precipitation !== 'none' ? steps[i0].precipitation : 'rain';
  return { from: Math.max(steps[i0].time_utc - m, after, c.now), to: steps[i1 - 1].time_utc, mm, kind, steps, m };  // not before `after` (the nowcast's hour, the finer)
}
const mmText = (c, v) => `${c.fmt(v, v < 10 ? 1 : 0)}&nbsp;mm`;
// The lightning that AROME forecasts around the place (`storms` of the answer, France only, ADR 0055): the hours not past, each
// with its level. A model forecast, never a warning: the words say "possible" and "likely".
const STORM_RANK = { possible: 1, likely: 2, strong: 3 };
function stormHours(c) {
  const st = c.point?.storms;
  return (Array.isArray(st?.hours) ? st.hours : []).filter((h) => h && num(h.to_utc) && h.to_utc > c.now && num(h.lightning_per_100km2));
}
const stormRank = (h) => STORM_RANK[h.level] || 0;
// The highest level of the hours that overlap [from, to).
const stormRankIn = (list, from, to) => list.reduce((r, h) => (h.to_utc > from && h.to_utc - 3600 < to ? Math.max(r, stormRank(h)) : r), 0);
const stormColour = (P, rank) => (rank >= 3 ? P.orange : rank === 2 ? P.jaune : alpha(P.jaune, 0.45));
const bolt = (s, col) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" style="display:block;flex:none" aria-hidden="true"><path d="M13 2 L4 14 H11 L10 22 L20 9 H13 Z" fill="${col}"/></svg>`;
// The storm, one rule for the three styles, their hours and their days (the owner, 2026-12-20: "on one strip I see the storms, on
// the other I do not"): over the hours AROME covers (`storms`, France, ADR 0055), its level (1 possible from 0.1 strike per
// 100 km2 in the hour, 2 likely from 1, 3 strong from 5); past them, or where the answer has no `storms`, the hour's weather code,
// 95 to 99, as likely. Never a bolt the sources do not give. By the start of the hour, the hours not past; worked out once per
// answer and minute.
const STORMS = new WeakMap();
function stormByHour(c) {
  const p = c.point, kept = p && STORMS.get(p);
  if (!p) return new Map();
  if (kept && kept.now === c.now) return kept.map;
  const map = new Map(), arome = new Set(), from = c.now - (c.now % 3600);
  for (const h of Array.isArray(p.storms?.hours) ? p.storms.hours : []) {
    if (!h || !num(h.to_utc) || !num(h.lightning_per_100km2)) continue;
    arome.add(h.to_utc - 3600);
    if (h.to_utc > c.now && stormRank(h)) map.set(h.to_utc - 3600, stormRank(h));
  }
  for (const [t, k] of hourCodes(c)) {
    const h = t - (t % 3600);
    if (h >= from && !arome.has(h) && num(k.code) && k.code >= 95 && k.code <= 99) map.set(h, Math.max(map.get(h) || 0, 2));
  }
  STORMS.set(p, { now: c.now, map });
  return map;
}
// The highest level over [from, to), and of a day by its date; 0: none.
function stormLevel(c, from, to) {
  let r = 0;
  for (const [t, v] of stormByHour(c)) if (t + 3600 > from && t < to) r = Math.max(r, v);
  return r;
}
function stormOfDay(c, date) {
  let r = 0;
  for (const [t, v] of stormByHour(c)) if (c.dayKey(t) === date) r = Math.max(r, v);
  return r;
}
// The sign of the sky for an hour, its bolt by the rule (no longer by its code alone) and `lv`, its level, for its colour.
function skyStorm(c, sg, from, to) {
  const lv = stormLevel(c, from, to);
  if (!sg) return lv ? { p: '', n: 0, fog: 0, bolt: true, lv } : null;
  return { ...sg, bolt: lv > 0, lv };
}
// The bolt of the sky by level: possible paler, likely in the bolt's yellow, strong in orange.
const skyBoltColour = (lv) => (lv >= 3 ? PALETTES.dark.orange : lv === 1 ? mix(SKY.bolt, SKY.glass, 0.45) : SKY.bolt);
const boltInline = (s, col) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" style="display:inline-block;vertical-align:-2px;margin-left:3px" aria-hidden="true"><path d="M13 2 L4 14 H11 L10 22 L20 9 H13 Z" fill="${col}"/></svg>`;
const SKY_BOLT_K = 1;
// The bolt of a day in the sky style, one a day (by the hour they stood side by side in its narrow case): at its strongest hour.
function stormPeakIn(c, a, b) {
  let best = null;
  for (const [t, v] of stormByHour(c)) if (t + 3600 > a && t < b && (!best || v > best.lv)) best = { t: Math.max(t, a) + 1800, lv: v };
  return best;
}

// The storm of the next 24 hours, for the home tile: its first and last hours at "possible" or above, the peak; null when none.
function nextStorm(c) {
  const list = stormHours(c).filter((h) => h.to_utc - 3600 < c.now + 24 * 3600), on = list.filter((h) => stormRank(h) > 0);
  if (!on.length) return null;
  const peak = on.reduce((a, h) => (h.lightning_per_100km2 > a.lightning_per_100km2 ? h : a));
  return { from: on[0].to_utc - 3600, to: on[on.length - 1].to_utc, peak, rank: Math.max(...on.map(stormRank)) };
}
// The storm tile (sketch C of 2026-11-29): when, how strong at the peak. It takes the place of the rain tile when a storm is
// forecast now, or within 24 hours when no rain comes within the hour.
function stormTile(c, sm) {
  const P = c.P, col = sm.rank >= 3 ? P.orange : P.jaune, w = c.t(sm.rank >= 2 ? 'storm_likely' : 'storm_possible');
  const b = dayAndHour(c, sm.to);
  const head = sm.from <= c.now ? c.t('storm_until', { w, d: b.d, b: b.t }) : c.t('storm_span', { w, d: dayAndHour(c, sm.from).d, a: c.hm(sm.from), b: c.hm(sm.to) });
  const v = sm.peak.lightning_per_100km2, vt = v >= 1 ? c.fmt(Math.round(v)) : c.fmt(v, 1), pk = sm.peak.to_utc - 3600;
  // « 0,4 éclair », « 1 éclair », « 2 éclairs »: the singular under 2 in French; « 1 strike », « 0.4 strikes » in English. On the
  // value as written (1.5 is written 2).
  const shown = v >= 1 ? Math.round(v) : Math.round(v * 10) / 10, wd = c.t((c.lang === 'fr' ? shown < 2 : shown === 1) ? 'bolt_one' : 'bolt_many');
  const sub = pk <= c.now ? c.t('storm_peak_now', { v: vt, w: wd }) : c.t('storm_peak', { t: c.hm(pk), v: vt, w: wd });
  const go = c.config._pages.includes('details') ? ' data-go="details"' : '';
  return `<button class="tuile"${go} style="background:${alpha(col, 0.1)};border-color:${alpha(col, 0.7)}">${bolt(24, col)}` +
    `<span class="tt" style="flex:1 1 auto"><b>${head}</b><small>${sub}</small></span></button>`;
}
// The rain of the next hour (the nowcast of the place, PIAF in France): when it comes, how strong, a bar per step, and the amount
// of that rain when AROME-PI gives it. When the hour stays dry but AROME-PI sees rain within its six hours, the tile says when it
// comes and how much, a bar per quarter hour up to the six hours. It opens Details. The words of the hour are the ones the Details
// page reads too (nowcastFirst), so the two never say two things about the hour.
function rainTile(c, w) {
  const first = nowcastFirst(c), sm = nextStorm(c);
  if (sm && (sm.from <= c.now || !(first >= 0))) return stormTile(c, sm);
  if (first === null) return '';
  const P = c.P, hour = nowcastBars(c), wet = hour.filter((b) => b.r > 0);
  const snow = first >= 0 && SNOWY.includes(kindAt(c, c.now + first * 60));
  const half = halfHour(c.point?.rain_nowcast);
  let head = first < 0 ? c.t(half ? 'rain_none_half' : 'rain_none') : first === 0 ? c.t(snow ? 'snow_now' : 'rain_now') : c.t(snow ? 'snow_in' : 'rain_in', { n: first });
  let sub, bars = hour;
  const hourEnd = hour.length && hour[0].known ? hour[hour.length - 1].at + hour[hour.length - 1].minutes * 60 : c.now + 3600;
  if (wet.length) {
    // The strengths are read on the steps whose rate is known, by the usual rule (the first, then the strongest if stronger). A
    // first step wet with none (`noRate`) says no strength: « Il pleut » alone, then the strengths from the first step known
    // (« Il pleut, puis forte »).
    const rated = wet.filter((x) => !x.noRate);
    sub = '';
    if (rated.length) {
      const a = intensity(rated[0].r), b = intensity(Math.max(...rated.map((x) => x.r)));
      sub = a === b ? c.t(a) : c.t('then', { a: c.t(a), b: c.t(b) });
      if (wet[0].noRate) sub = c.t('then_on', { b: sub });
    }
    const sh = nextShower(c, c.now);
    if (sh && sh.mm >= 0.05) sub = [sub, mmText(c, sh.mm)].filter(Boolean).join(' · ');
  } else {
    const sh = nextShower(c, hourEnd);
    if (sh) {
      head = c.t(SNOWY.includes(sh.kind) ? 'snow_at' : 'rain_at', dayAndHour(c, sh.from));
      sub = sh.mm >= 0.05 ? c.t('amount_until', { mm: mmText(c, sh.mm), ...dayAndHour(c, sh.to) }) : '';
      // A bar lit for a quarter hour that rains only (`rainsAt`, the rule of the whole card), at least at the first class; dark
      // for one that ends within the hour of the nowcast, which the radar, the fresher, sees dry (as the head and the cases do).
      bars = sh.steps.map((x) => ({ r: x.time_utc > hourEnd && rainsAt(x) ? Math.max(num(x.rain_mm) ? (x.rain_mm * 3600) / sh.m : 0, 0.1) : 0, at: x.time_utc - sh.m, known: true, minutes: sh.m / 60 }));
    } else sub = nextRain(c, half ? hourEnd : c.now + 3600);
  }
  const marks = bars.length && bars[0].known ? [...new Set([0, Math.floor((bars.length - 1) / 2), bars.length - 1])] : [];
  const go = c.config._pages.includes('details') ? ' data-go="details"' : '';
  return `<button class="tuile"${go} style="background:${alpha(P.pluie, 0.12)};border-color:${alpha(P.pluie, 0.45)}">${glyph('parapluie', 22, P.pluie, 2.2)}` +
    `<span class="tt" style="max-width:${Math.round(w * 0.6)}px"><b>${head}</b>${sub ? `<small>${sub}</small>` : ''}</span>` +
    `<span class="tb"><span class="bars"${bars.length > 14 ? ' style="gap:2px"' : ''}>${bars.map((x) => (x.noRate ? noRateMark(P) : `<i style="height:${x.r > 0 ? r1(5 + Math.sqrt(Math.min(x.r, 4) / 4) * 25) : 3}px;background:${x.r > 0 ? rainColour(P, x.r) : P.creux}"></i>`)).join('')}</span>` +
    (marks.length > 1 ? `<span class="tl">${marks.map((i) => `<span>${c.hm(bars[i].at)}</span>`).join('')}</span>` : '') + '</span></button>';
}

// ------------------------------------------------------------------------------------------------------------- details
// The first local noon at least 12 hours ahead ("tomorrow noon" in the evening).
function nextNoon(c) {
  let ts = Date.parse(`${c.dayKey(c.now)}T12:00:00Z`) / 1000 - c.offset;
  while (ts - c.now < 12 * 3600) ts += 86400;
  return ts;
}
// The rain until then, said in a few periods: "Dry \u2192 14:50", "Rain \u2192 16:15", "Lull \u2192 17:30"... A dry gap of 30 minutes or
// less between two rains is part of the rain, and a rain whose known rates all stay under 2 mm/h (`RAIN_MODERATE`) is light.
function rainChips(c, until) {
  const P = c.P, runs = [];
  for (const s of rainSlots(c)) {
    if (s.from >= until) break;
    const to = Math.min(s.to, until), last = runs[runs.length - 1];
    if (last && last.wet === s.wet) { last.to = to; last.kind = last.kind || s.kind; if (num(s.r)) last.rs.push(s.r); } else runs.push({ wet: s.wet, from: s.from, to, kind: s.kind, rs: num(s.r) ? [s.r] : [] });
  }
  for (let i = 1; i < runs.length - 1; i++) {
    if (!runs[i].wet && runs[i].to - runs[i].from <= 1800 && runs[i - 1].wet && runs[i + 1].wet) {
      const a = runs[i - 1], b = runs[i + 1];
      runs.splice(i - 1, 3, { wet: true, from: a.from, to: b.to, kind: a.kind || b.kind, rs: a.rs.concat(b.rs) });
      i -= 1;
    }
  }
  if (!runs.length) return '';
  const rain = { bg: alpha(P.pluie, 0.16), bd: alpha(P.pluie, 0.55), dot: P.pluie }, dry = { bg: alpha(P.vert, 0.1), bd: alpha(P.vert, 0.45), dot: P.vert };
  return '<div class="chipsr">' + runs.slice(0, 8).map((r, i) => {
    let what;
    if (r.wet) {
      const k = kindWord(c, r.kind || 'rain');
      what = r.rs.length && Math.max(...r.rs) < RAIN_MODERATE ? c.t('light_kind', { k: c.lang === 'fr' ? k : k.toLowerCase() }) : k;
    } else what = i > 0 && i < runs.length - 1 && r.to - r.from < 3 * 3600 ? c.t('lull') : c.t('dry_word');
    const st = r.wet ? rain : dry;
    return `<span class="pp" style="background:${st.bg};border-color:${st.bd}"><i style="background:${st.dot}"></i>${what}<span>\u2192 ${c.hm(r.to)}</span></span>`;
  }).join('') + '</div>';
}
// The height of a bar of the hour (a rate in mm/h) over its foot, 50 px down its block: 3 when dry, else 36 px at a heavy rain
// (8 mm/h) and by the square root of the rate under and over it, 5 to 48, as the app: a moderate rain (2 mm/h) half as tall,
// a light one still seen.
const MINUTES_FOOT = 50;
const minuteBar = (r) => (r > 0 ? Math.min(48, Math.max(5, 36 * Math.sqrt(r / RAIN_HEAVY))) : 3);
// A step wet with no rate known (`noRate`: the radar says wet, with no class): a dashed outline in the colour of a light rain, not
// filled, as tall as the smallest bar of a rain (5 px in the tile and in the minutes), so it is never taken for a rain measured.
const noRateMark = (P) => `<i class="nr" style="height:5px;border-color:${P.pluieFaible}"></i>`;
// Within the hour: a bar per step of the nowcast, the levels of a moderate and a heavy rain dashed (14 and 32 px).
function minutesBlock(c, w) {
  const bars = nowcastBars(c);
  if (!bars.length || nowcastFirst(c) === null) return '';
  const P = c.P, rn = c.point.rain_nowcast, n = bars.length, bw = w - 52, firstWet = bars.findIndex((b) => b.r > 0);
  const half = halfHour(rn);
  const src = half ? c.t('radar_extended') : typeof rn.attribution === 'string' && rn.attribution.includes('PIAF') ? c.t('radar_piaf') : 'Open-Meteo';
  let s = section(c.t(half ? 'in_half_hour' : 'in_hour', { n: bars[0].minutes }), `${src} · mm/h`) + `<div class="cols" style="width:${r1(w)}px;height:72px">`;
  [[MINUTES_FOOT - minuteBar(RAIN_HEAVY), 'int_heavy'], [MINUTES_FOOT - minuteBar(RAIN_MODERATE), 'int_moderate']].forEach(([y, key]) => { s += `<div class="dl" style="top:${y}px;width:${bw}px"></div><span class="lb2" style="left:${bw + 4}px;top:${y - 7}px">${c.t(key)}</span>`; });
  s += `<div class="bars5" style="width:${bw}px">${bars.map((b) => (b.noRate ? noRateMark(P) : `<i style="height:${r1(minuteBar(b.r))}px;background:${b.r > 0 ? rainColour(P, b.r) : P.creux}"></i>`)).join('')}</div>`;
  s += `<div class="bars5 lbl" style="width:${bw}px;top:56px">` + bars.map((b, i) => {
    const show = i === 0 || i === firstWet || (n <= 6 || (i % 2 === 0 && Math.abs(i - firstWet) > 1));
    const txt = !show ? '' : i === 0 && (!b.known || b.at <= c.now) ? c.t('now_short') : b.known ? c.hm(b.at) : '';
    const on = i === 0 || i === firstWet;
    return `<span style="color:${i === 0 ? P.accent : i === firstWet ? P.pluieFaible : P.t3};font-weight:${on ? 700 : 500}">${txt}</span>`;
  }).join('') + '</div></div>';
  return `<div class="bloc">${s}</div>`;
}
// Until the evening by quarter hour (AROME-PI): the gusts as a curve with their peak, the rain (a bar per quarter hour and the
// amount of each rain when the answer gives the amounts, else its periods), hail and visibility. A step ends at its `time_utc`:
// its column says its start, the title the end of the last.
function quarterBlock(c, w) {
  const st = c.point?.short_term, m = (st?.interval_minutes || 15) * 60;
  const steps = (Array.isArray(st?.steps) ? st.steps : []).filter((s) => num(s.time_utc) && s.time_utc > c.now).slice(0, 20);
  if (steps.length < 2) return '';
  const P = c.P, n = steps.length, cw = w / n, colon = colonOf(c), amounts = steps.some((x) => num(x.rain_mm));
  const gy = amounts ? 42 : 46, gh = amounts ? 34 : 36;  // with the amounts the curve leaves them room under it
  const said = (level) => level && (level !== 'none' || w >= 420);
  const right = [said(st.hail?.level) ? `${c.t('hail').toLowerCase()}${colon}${c.t(`hail_${st.hail.level}`)}` : '', said(st.visibility?.level) ? `${c.t('visibility').toLowerCase()}${colon}${c.t(`vis_${st.visibility.level}`)}` : ''].filter(Boolean).join(' · ');
  let s = section(c.t('quarter_until', { t: c.hm(steps[n - 1].time_utc) }), right) + `<div class="cols" style="width:${r1(w)}px;height:92px">`;
  const g = steps.map((x) => (num(x.wind_gust_kmh) ? x.wind_gust_kmh : null)), gv = g.filter(num);
  if (gv.length >= 2) {
    const lo = Math.max(0, Math.floor((Math.min(...gv) - 5) / 10) * 10), hi = Math.max(lo + 30, Math.ceil((Math.max(...gv) + 5) / 10) * 10);
    const Y = (v) => gy - ((v - lo) / (hi - lo)) * gh;
    const pts = g.map((v, i) => (num(v) ? { x: cw * (i + 0.5), y: Y(v), v, ts: steps[i].time_utc - m } : null)).filter(Boolean);
    const d = smooth(pts), best = pts.reduce((a, b) => (b.v > a.v ? b : a)), hot = gustColour(P, best.v) || P.texte;
    s += `<span class="lb2" style="${best.x > w / 2 ? 'left:0' : 'right:0'};top:0">${c.t('gusts_unit')}</span>` +
      `<svg class="ov" style="top:0" width="${r1(w)}" height="${gy + 2}" viewBox="0 0 ${r1(w)} ${gy + 2}" aria-hidden="true">` +
      (lo < 80 && 80 < hi ? `<line x1="0" x2="${r1(w)}" y1="${r1(Y(80))}" y2="${r1(Y(80))}" stroke="${P.orange}" stroke-width="1" stroke-dasharray="4 4" opacity=".6"/>` : '') +
      `<path d="${d} L${r1(pts[pts.length - 1].x)} ${gy + 2} L${r1(pts[0].x)} ${gy + 2} Z" fill="${alpha(P.vent, 0.14)}"/><path d="${d}" fill="none" stroke="${P.vent}" stroke-width="2.5" stroke-linecap="round"/>` +
      `<circle cx="${r1(best.x)}" cy="${r1(best.y)}" r="4.5" fill="var(--vc-carte)" stroke="${hot}" stroke-width="2.5"/></svg>` +
      `<span class="lb2 pk" style="${best.x > w - 100 ? `right:${r1(w - best.x - 6)}px` : `left:${r1(Math.max(0, best.x - 6))}px`};top:${r1(best.y >= 22 ? best.y - 22 : best.y + 7)}px;color:${hot}">${c.t('peak_at', { v: c.fmt(best.v), t: c.hm(best.ts) })}</span>`;
  }
  const wetAt = rainsAt, mmOf = (x) => (num(x.rain_mm) ? x.rain_mm : 0);
  const runs = [];
  steps.forEach((x, i) => {
    const wet = wetAt(x), r = runs[runs.length - 1];
    if (r && r.wet === wet) { r.n += 1; r.mm += mmOf(x); } else runs.push({ wet, n: 1, i0: i, kind: wet && x.precipitation !== 'none' ? x.precipitation : null, mm: mmOf(x) });
  });
  if (amounts) {
    // A bar per quarter hour: its height by the amount (the mean of AROME-PI over the few km around the place), its colour by
    // the rate; over each rain its amount, with its kind when it is not rain. A label that would touch the one before is left out.
    s += steps.map((x, i) => {
      const v = mmOf(x), wet = wetAt(x), h = wet ? r1(3 + Math.sqrt(Math.min(v, 2) / 2) * 13) : 2;
      return `<i class="q15" style="left:${r1(i * cw + 1.5)}px;width:${r1(Math.max(1, cw - 3))}px;top:${r1(74 - h)}px;height:${h}px;background:${wet ? rainColour(P, (v * 3600) / m) : P.creux}"></i>`;
    }).join('');
    let end = -Infinity;
    for (const r of runs) {
      if (!r.wet) continue;
      const amount = r.mm >= 0.05 ? `${c.fmt(r.mm, r.mm < 10 ? 1 : 0)} mm` : '', kind = kindWord(c, r.kind || 'rain').toLowerCase();
      const txt = r.kind && r.kind !== 'rain' && amount ? `${kind} · ${amount}` : amount || kind, tw = txt.length * 6;
      const x = clamp(r.i0 * cw + 1.5, 0, Math.max(0, w - tw));
      if (x < end) continue;
      // An amount in the colour of the class of the radar of its mean rate over its quarter hours, at least the first, as the
      // website writes every amount (vigie-web#430): 0.8 mm in two quarter hours is 1.6 mm/h. The kind alone in the ink of rain.
      const ink = amount ? stripTone(P, 'rain', Math.max(0.1, (r.mm * 3600) / (r.n * m))) || P.pluie : P.pluie;
      s += `<span class="lb2 qmm" style="left:${r1(x)}px;top:45px;color:${ink}">${txt}</span>`;
      end = x + tw + 6;
    }
  } else {
    s += runs.map((r) => {
      const wd = r.n * cw - 2, txt = wd >= 34 ? (r.wet ? kindWord(c, r.kind).toLowerCase() : c.t('dry')) : '';
      return `<div class="run" style="left:${r1(r.i0 * cw + 1)}px;width:${r1(wd)}px;${r.wet ? `background:${P.pluie};border-color:${P.pluie};color:${P.sur}` : `border-color:${P.filet};color:${P.t4}`}">${txt}</div>`;
    }).join('');
  }
  const marks = [];
  steps.forEach((x, i) => { if ((i === 0 || c.local(x.time_utc - m).getUTCMinutes() === 0) && (!marks.length || i - marks[marks.length - 1] >= 3)) marks.push(i); });
  s += marks.map((i) => `<span class="lb2 tk" style="left:${r1(clamp(cw * (i + 0.5) - 22, 0, w - 44))}px;top:76px;width:44px">${c.hm(steps[i].time_utc - m)}</span>`).join('');
  return `<div class="bloc">${s}</div></div>`;
}
// The next 48 hours hour by hour: a column per hour tinted by its sun, the days apart, the rain, its chance when the forecast
// gives one, the wind every few hours.
function hours48Block(c, w) {
  const hrs = currentHours(c).slice(0, 48);
  if (hrs.length < 12) return '';
  const P = c.P, n = hrs.length, cw = w / n, hasP = hrs.some((h) => num(h.precipitation_probability_pct));
  const sky = hrs.some((h) => num(h.cloud_low_pct) || num(h.cloud_mid_pct) || num(h.cloud_high_pct));
  let s = section(c.t('h48', { n }), c.t(sky ? 'h48_legend_sky' : hasP ? 'h48_legend' : 'h48_legend_nop'));
  if (sky) {
    // The sky by level (sketch A of 2026-11-29): a row per level of clouds, high on top, denser as it is covered; under it a bolt
    // on each hour of lightning of AROME, by level (France only).
    const storms = c.point?.storms ? stormHours(c) : null;
    s += `<div class="skyl"><span>${c.t('sky_rows')}</span>${storms ? `<span style="color:${P.jaune}">\u26A1 ${c.t('bolts_arome')}</span>` : ''}</div>` +
      `<div class="cols" style="width:${r1(w)}px;height:${storms ? 42 : 31}px;margin-bottom:4px">`;
    ['cloud_high_pct', 'cloud_mid_pct', 'cloud_low_pct'].forEach((k, r) => {
      s += hrs.map((h, i) => `<i class="sk" style="left:${r1(i * cw + 0.5)}px;top:${r * 11}px;width:${r1(Math.max(1, cw - 1))}px;background:${alpha(P.texte, 0.06 + (num(h[k]) ? clamp(h[k], 0, 100) / 100 : 0) * 0.8)}"></i>`).join('');
    });
    if (storms) {
      hrs.forEach((h, i) => {
        const r = stormRankIn(storms, h.time_utc, h.time_utc + 3600);
        if (r) s += `<div class="bo" style="left:${r1(i * cw + cw / 2 - 5)}px;top:32px">${bolt(10, stormColour(P, r))}</div>`;
      });
    }
    s += '</div>';
  }
  s += `<div class="cols" style="width:${r1(w)}px;height:122px">`;
  s += hrs.map((h, i) => {
    const day = isDayAt(c, h);
    return `<div class="cl" style="left:${r1(i * cw + 0.5)}px;width:${r1(Math.max(1, cw - 1))}px;height:92px;border-radius:3px;background:${glow(P, day ? (sunOfHours([h]) ?? sunOfCode(h.weather_code)) : null, day)}"></div>`;
  }).join('');
  hrs.forEach((h, i) => {
    if (i > 0 && c.local(h.time_utc).getUTCHours() === 0) s += `<div class="ml" style="left:${r1(i * cw)}px"></div><span class="lb2 dn" style="left:${r1(i * cw + 3)}px;top:0">${c.dayName(c.dayKey(h.time_utc))}</span>`;
  });
  if (hasP) {
    const pts = hrs.map((h, i) => (num(h.precipitation_probability_pct) ? { x: cw * (i + 0.5), y: 40 - (h.precipitation_probability_pct / 100) * 32 } : null)).filter(Boolean);
    s += `<svg class="ov" style="top:0" width="${r1(w)}" height="44" viewBox="0 0 ${r1(w)} 44" aria-hidden="true"><path d="${smooth(pts)}" fill="none" stroke="${P.t2}" stroke-width="1.5" stroke-dasharray="3 3" opacity=".8"/></svg>` +
      `<span class="lb2" style="left:4px;top:30px;font-size:9px;color:${P.t3}">${c.t('chance')}</span>`;
  }
  const bw = r1(Math.min(6, cw * 0.7));
  s += cells(n, 44, hrs.map((h) => {
    const v = num(h.precipitation_mm) && h.precipitation_mm >= 0.1 ? h.precipitation_mm : 0;
    return `<i class="b48" style="width:${bw}px;height:${v ? r1(Math.max(3, (Math.min(v, 2) / 2) * 44)) : 0}px;background:${rainColour(P, v)}"></i>`;
  }), 'height:48px;align-items:end');
  const every = cw * 3 >= 30 ? 3 : cw * 4 >= 30 ? 4 : 6;
  hrs.forEach((h, i) => {
    if (i % every || !num(h.wind_kmh)) return;
    s += `<span class="w3" style="left:${r1(clamp(cw * (i + 0.5) - 15, 0, w - 30))}px;top:94px;width:30px">${num(h.wind_deg) ? arrow(9, h.wind_deg, P.vent) : ''}${c.fmt(h.wind_kmh)}</span>`;
  });
  hrs.forEach((h, i) => {
    if (i % 6) return;
    s += `<span class="lb2 tk" style="left:${r1(clamp(cw * (i + 0.5) - 15, 0, w - 30))}px;top:108px;width:30px;color:${i === 0 ? P.accent : P.t3}">${c.hourOnly(h.time_utc)}</span>`;
  });
  return `<div class="bloc">${s}</div></div>`;
}
// The chances per 3-hour window of the ensembles (PE-AROME), a cell per window shaded by its chance: rain of 1 mm or more,
// gusts of 56 km/h (30 kt) or more and thunderstorms always; gusts of 93 km/h (50 kt), snow and hail when one window has some.
function chancesBlock(c, w) {
  const sr = c.point?.probabilities?.short_range;
  const all = (Array.isArray(sr?.windows) ? sr.windows : []).filter((x) => x && num(x.to_utc) && x.to_utc > c.now);
  if (!all.length) return '';
  const P = c.P, lab = c.wide ? 104 : 84, win = all.slice(0, clamp(Math.floor((w - lab) / 34), 4, 16));
  const ROWS = [['rain_1mm_pct', 'pe_rain', P.pluie, true], ['gust_30kt_pct', 'pe_gust56', P.orange, true], ['gust_50kt_pct', 'pe_gust93', P.rouge, false],
    ['storm_pct', 'pe_storm', P.jaune, true], ['snow_1mm_pct', 'pe_snow', P.t2, false], ['hail_pct', 'pe_hail', P.t2, false]];
  const rows = ROWS.filter(([key, , , always]) => win.some((x) => num(x[key])) && (always || win.some((x) => x[key] > 0)));
  const src = num(sr.members) ? c.t('chances_src', { n: sr.members }) : c.t('chances_src_plain');
  let s = section(c.t('chances', { h: sr.window_hours || 3 }), src) + `<div class="pe" style="grid-template-columns:${lab}px repeat(${win.length},minmax(0,1fr))"><span></span>`;
  s += win.map((x) => `<span class="h">${c.hourOnly(x.to_utc)}</span>`).join('');
  for (const [key, label, col] of rows) {
    s += `<span class="r" style="color:${col}">${c.t(label)}</span>` + win.map((x) => {
      const v = x[key];
      return num(v) ? `<span class="v" style="background:${alpha(col, 0.08 + (v / 100) * 0.82)};color:${v >= 55 ? P.sur : P.t2}">${v}</span>` : '<span class="v"></span>';
    }).join('');
  }
  return `<div class="bloc">${s}</div></div>`;
}

// ------------------------------------------------------------------------------------------------------------------- pages
// The home page in France: the clock and the date at the top (clockTop), now with its gauges (sketch A of 2026-12-01; the rain tile
// is the one of piste A of 2026-11), the band of the sky, the rain of the hour, the strongest line of the season, the hours and the
// days (they scroll sideways). The credits are on the other pages; since 2026-12-01 the strip of AROME-PI's quarter hours is on the
// Details page only, and the gust to come with it (the hours of sunshine of the days are under them again since 2026-12-12). It has to fit the card: with the pill
// of the season on a narrow card, or when the card measures it too tall (`c.squeeze`, px, see `_render`), the curves of the hours
// and of the days are flattened, a third and two thirds of what is missing: 78 px at most. Past that (the line of the gusts of the
// days on top, 16 px), the days leave out that line: the gusts stay on the Details page; past that again, the band of the sky
// goes on one line (36 px less) and the blocks 2 px closer; past that again (`snug`, since the days say their sunshine and their
// rain again, 2026-12-12: 31 px more, 10 to 24 px past the card), the blocks 2 px closer still (4 on a wide card), the pill of the
// season 6 px thinner, the icons of the days 4 px smaller and the foot of their columns 9 px shorter; past that again (`deep`:
// the rain of the hour and the pill of the season at once on a phone's card, 5 to 10 px over, seen in the demo recorded on
// 2026-12-15), the blocks closer still, 2 px apart at least (not on a wide card), then the curve of the days flatter, 18 px at
// most (12 until the headers of the strips, 2026-12-20, left a card of 640 px with the longest pill of a warning 5 px over; the
// clouds' days: the classic and the sky's are at their least height by then, only the gaps give back). A wide card has its gauges
// in a row under the band of the sky, with the clouds and the freezing level. The hours and the days each in their style
// (`c.styles`), only the blocks the card shows (`c.blocks`): a strip alone takes what the other gave back or left (the clouds keep
// their height when the page leaves room, and so does the sky since 2026-12-13: only the classic grows).
function pageHome(c) {
  if (!c.inFrance) return pageHomeWorld(c);
  const W = c.W, on = (b) => c.blocks.includes(b), sH = c.styles.hours, sD = c.styles.days, hoursOn = on('hours'), daysOn = on('days');
  const season = on('season') ? seasonPill(c, 13, 18, true, '7px 12px') : '';
  const less = c.short ? 0 : (season && !c.wide ? 38 : 0) + (c.squeeze || 0); // a short card cuts nothing
  let cutH = hoursOn ? Math.max(-32, Math.min(sH === 'sky' ? 10 : 26, daysOn ? Math.round(less / 3) : less)) : 0;
  if (cutH < 0 && sH !== 'classic') cutH = 0;  // only the classic grows into the room left
  let cutD = daysOn ? Math.max(-64, Math.min(sD === 'sky' ? 18 : 52, less - cutH)) : 0;
  if (cutD < 0 && sD !== 'classic') cutD = 0;
  // What is still missing after the two curves is taken first from the hours' band of the sun, down to the 34 px it had before it
  // drew the real height of the sun (2026-12-14); then the days leave out the line of the gusts, and so on.
  const over = Math.max(0, less - cutH - cutD), give = sH === 'sky' && hoursOn ? Math.min(SKY_SUN.hours - SKY_SUN.hoursLeast, over) : 0;
  const rest = over - give, line = rest > 16; // past the line of the gusts of the days, the band of the sky on one line
  const snug = rest > 52; // past the band of the sky on one line (it gives back 36 to 46 px), tighter still
  // What the card measures still missing once the page is `snug` (`c.snugFrom`: the squeeze it was first drawn so with, in this
  // drawing of the card): the gaps between the blocks first, then the curve of the days. The words of the blocks stay as they are.
  if (snug && c.snugFrom === undefined) c.snugFrom = rest;
  const deep = snug ? Math.max(0, rest - c.snugFrom) : 0;
  const pill = snug && season ? seasonPill(c, 13, 18, true, '4px 12px') : season;
  const tile = on('rain_hour') ? rainTile(c, W) : '';
  const gaps = [on('now'), on('sky_band'), !!tile, !!pill, hoursOn, daysOn].filter(Boolean).length - 1;
  const closer = c.wide || !deep ? 0 : Math.min(2, Math.ceil(deep / Math.max(1, gaps)));
  const flat = Math.min(18, Math.max(0, deep - closer * gaps));
  const H = { clouds: hoursBlock, classic: hoursClassic, sky: hoursSky }[sH] || hoursBlock, D = { clouds: daysBlock, classic: daysClassic, sky: daysSky }[sD] || daysBlock;
  const hours = hoursOn ? H(c, W, cutH, give) : '', days = daysOn ? D(c, W, dayCols(W), cutD + flat, rest) : '';
  const band = on('sky_band') ? skyBand(c, W, line ? 'ligne' : c.wide ? 64 : 60) : '';
  if (c.wide) {
    // The rain of the hour keeps 300 px beside now: "Pas de pluie dans l\u2019heure" was cut on a card of 660 to 700 px (its column
    // 275 to 294 px, the bars keeping 60), unseen until the home page was measured that wide (2026-12-20).
    const left = Math.round(Math.min(W * 0.52, W - 320)), right = W - left - 20;
    const side = (w) => (on('rain_hour') || pill ? `<div class="pile" style="gap:8px">${on('rain_hour') ? rainTile(c, w) : ''}${pill}</div>` : '');
    const top = on('now') ? `<div class="duo" style="grid-template-columns:${left}px ${right}px">${homeNow(c, left, false)}${side(right)}</div>` : side(W);
    return `<div class="pile" style="gap:${snug ? 6 : 10}px">${top}${band}${on('now') ? gauges(c, 'rang') : ''}${hours}${days}</div>`;
  }
  return `<div class="pile" style="gap:${snug ? 4 - closer : line ? 6 : 8}px">${on('now') ? homeNow(c, W) : ''}${band}${tile}${pill}${hours}${days}</div>`;
}

// Outside France: the weather of the home's own entity when one is chosen; else the warnings, the earthquakes and the tide.
function pageHomeWorld(c) {
  const ent = c.config._weatherState;
  const quakes = c.data?.earthquakes;
  const q = quakes?.earthquakes?.[0];
  const quakePill = q ? `<div class="puce" style="font-size:14px;background:transparent;border-color:${c.P.filet}">${glyph('onde', 20, c.P.texte, 2.2)}<span class="tx">${quakeText(c, q)}<span class="det" style="font-size:13px"> · ${quakeWhen(c, q)}</span></span></div>` : '';
  if (ent) {
    const a = ent.attributes || {};
    const m = moment(c, { kind: CONDITION_ICON[ent.state] || null, temp: a.temperature, feels: a.apparent_temperature, label: CONDITION[c.lang][ent.state] || null,
      wind: a.wind_speed, gust: a.wind_gust_speed, deg: a.wind_bearing, windUnit: a.wind_speed_unit });
    const list = (c.config._forecast || []).map((f) => ({ name: c.dayName(String(f.datetime).slice(0, 10)), kind: CONDITION_ICON[f.condition] || null, max: f.temperature, min: f.templow }));
    const season = seasonPill(c, 14, 20, true);
    return title(c, 'accueil', c.t('weather_title'), c.t('home_entity')) + m + (quakePill ? `<div style="height:12px"></div>${quakePill}` : '') +
      (season ? `<div style="height:8px"></div>${season}` : '') + sep() +
      days(c, list, c.wide ? 7 : 5, { noRain: true }) + foot(c, providers(quakes?.attribution, seasonItems(c)[0]?.attribution), '');
  }
  const answer = q ? `<div class="rep"><div class="ligne" style="font-size:20px">${glyph('onde', 24, c.P.texte, 2.3)}<span>${quakeText(c, q)}</span></div></div>`
    : `<div class="rep"><div class="ligne" style="font-size:20px">${glyph('ok', 24, c.P.vert, 2.3)}<span>${c.t('nothing_to_report')}</span></div></div>`;
  const season = seasonPill(c, 14, 20, true);
  return answer + `<div style="height:12px"></div>${officialPill(c)}` + (season ? `<div style="height:8px"></div>${season}` : '') + (c.data?.tides ? sep() + tideBlock(c, c.wide ? Math.min(c.W, 640) : c.W) : '') + foot(c, providers(c.data?.warnings?.attribution, quakes?.attribution, c.data?.tides?.attribution, seasonItems(c)[0]?.attribution));
}
function officialPill(c) {
  const groups = warningGroups(c);
  if (groups.length) return warningPill(c, 15, 22, false);
  const w = c.data?.warnings;
  if (w?.note && !(w.vigilances || []).length) return `<div class="puce" style="font-size:15px;background:transparent;border-color:${c.P.filet}">${glyph('info', 22, c.P.t3, 2.2)}<span class="tx">${c.t('not_relayed')}<small>${c.t('no_coverage')}</small></span></div>`;
  return warningPill(c, 15, 22, false);
}
const quakeText = (c, q) => {
  const dir = typeof q.bearing_cardinal === 'string' ? cardinalTo(c, q.bearing_cardinal) : '';
  return dir ? c.t('quake_dir', { m: c.fmt(q.magnitude, 1), km: c.fmt(q.distance_km), dir }) : c.t('quake', { m: c.fmt(q.magnitude, 1), km: c.fmt(q.distance_km) });
};
const CARDINALS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
function cardinalTo(c, card) {
  const i = CARDINALS.indexOf(card.toUpperCase().replace('O', 'W'));
  return i < 0 ? '' : TEXT[c.lang].dir_to[i];
}
function quakeWhen(c, q) {
  const ts = isoTs(q.time_utc) ?? (num(q.time_utc) ? q.time_utc : null);
  if (ts === null) return '';
  const today = c.dayKey(c.now), day = c.dayKey(ts), yesterday = c.dayKey(c.now - 86400);
  // A weekday alone only within the week; an older one says its date.
  const word = day === today ? c.t('today_word') : day === yesterday ? c.t('yesterday') : c.now - ts < 6 * 86400 ? c.dayName(day)
    : new Intl.DateTimeFormat(c.lang, { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(`${day}T12:00:00Z`));
  return `${word}, ${c.hm(ts)}`;
}

// The word of a kind of precipitation of AROME-PI ("rain", "snow"...); an unknown kind is said as such, never as its code.
const kindWord = (c, kind) => c.t(`kind_${kind}` in TEXT.en ? `kind_${kind}` : 'kind_unknown');

// The Details page (piste A of the sketches, "three magnifiers"): the rain until tomorrow noon in a few periods, then the hour by
// 5 minutes (the nowcast), the evening by quarter hour (AROME-PI), 48 hours hour by hour, and the chances per 3 hours (PE-AROME).
function pageDetails(c) {
  const W = c.W, st = c.point?.short_term, pr = c.point?.probabilities, rn = c.point?.rain_nowcast;
  const until = nextNoon(c), chips = rainChips(c, until), day = dayWord(c, until, false);
  const chipsBlock = chips ? `<div class="bloc">${section(c.t('rain_until', { t: `${day ? `${day} ` : ''}${c.t('noon')}` }))}${chips}</div>` : '';
  const models = [halfHour(rn) ? c.t('radar_extended') : typeof rn?.attribution === 'string' && rn.attribution.includes('PIAF') ? 'PIAF' : '', st?.steps?.length ? 'AROME-PI' : '', pr?.short_range?.windows?.length ? 'PE-AROME' : ''].filter(Boolean);
  const credit = foot(c, providers(rn?.attribution, st?.attribution, pr?.attribution, c.point?.weather_attribution), models.length ? ` (${models.join(', ')})` : '');
  if (c.wide) {
    const half = Math.floor((W - 28) / 2);
    return `<div class="pile" style="gap:14px">${chipsBlock}<div class="duo" style="grid-template-columns:${half}px ${half}px;align-items:start;gap:28px">` +
      `<div class="pile" style="gap:14px">${minutesBlock(c, half)}${quarterBlock(c, half)}</div><div class="pile" style="gap:14px">${hours48Block(c, half)}${sunDaysBlock(c, half)}${chancesBlock(c, half)}</div></div></div>${credit}`;
  }
  return `<div class="pile" style="gap:14px">${chipsBlock}${minutesBlock(c, W)}${quarterBlock(c, W)}${hours48Block(c, W)}${sunDaysBlock(c, W)}${chancesBlock(c, W)}</div>${credit}`;
}
// The colour of a day's hours of sunshine: golden for a day of sun (its share of the daylight from 45 %), half golden from 20 %,
// grey under that.
function sunTint(c, d) {
  const P = c.P, light = daylightHours(c, d.date), k = light > 0 ? clamp(d.sunshine_h / light, 0, 1) : d.sunshine_h / 9;
  return k >= 0.45 ? P.icon.soleil : k >= 0.2 ? mix(P.t3, P.icon.soleil, 0.55) : P.t3;
}
// The hours of sunshine of the days (`daily[].sunshine_h`), here since 2026-12-01 (the home page has them under its days again
// since 2026-12-12): the name of each day and "\u25CF 4 h", in the colour of `sunTint`.
function sunDaysBlock(c, w) {
  const P = c.P, today = c.dayKey(c.now);
  const list = (Array.isArray(c.point?.daily) ? c.point.daily : []).filter((d) => d && typeof d.date === 'string' && d.date >= today && num(d.sunshine_h)).slice(0, 7);
  if (list.length < 2) return '';
  const tight = w / list.length < 52; // "30 min" beside its neighbour: "0,5 h"
  return `<div class="bloc">${section(c.t('sun_days'))}<div class="sund" style="grid-template-columns:repeat(${list.length},minmax(0,1fr))">` + list.map((d) => {
    const col = sunTint(c, d), on = d.date === today;
    return `<span><b style="color:${on ? P.accent : P.t2}">${on ? c.t('today_short') : c.dayName(d.date)}</b><span class="ds" style="color:${col}"><i style="background:${col}"></i>${sunHoursText(c, d.sunshine_h, tight)}</span></span>`;
  }).join('') + '</div></div>';
}

// What the old Alerts page showed, now the first half of the Risks tab of the Place page (`pageAlerts` is kept for it): the official
// warnings and their friezes, the rivers of Vigicrues, the lines of the season, the earthquakes. `skip`: lines of the season the
// Water & Soil tab says instead (the drought, the soil moisture). Gives the markup, the sources to credit and the words after them.
function alertsParts(c, skip = []) {
  const w = c.data?.warnings, groups = warningGroups(c), P = c.P;
  const quakes = c.data?.earthquakes, qs = Array.isArray(quakes?.earthquakes) ? quakes.earthquakes : [];
  let main = '';
  if (groups.length) {
    const top = groups[0], first = top.items[0] || {};
    const where = [first.area, first.issuer].filter((x) => typeof x === 'string' && x).map(esc).join(' · ');
    const read = num(w?.server_utc) ? c.t('read_at', { t: c.hm(w.server_utc) }) : '';
    main = `<div class="b" style="font-size:${c.wide ? 28 : 24}px;line-height:1.1;color:${P[LEVEL_COLOUR[w?.max_level] || LEVEL_COLOUR[top.level]]}">${c.t('warning', { level: c.t(`level_${w?.max_level && LEVEL_COLOUR[w.max_level] ? w.max_level : top.level}`) })}</div>` +
      `<div class="t2" style="font-size:14px;margin-top:4px">${[where, read].filter(Boolean).join(', ')}</div>` +
      frieze(c, groups, !c.wide ? c.W : c.inFrance || qs.length ? Math.floor(((c.W - 26) * 1.2) / 2.2) : Math.min(c.W, 760));
    const web = groups.flatMap((g) => g.items).find((v) => typeof v.web === 'string' && /^https?:\/\//.test(v.web));
    if (web) main += `<div style="height:14px"></div><a class="lien" href="${esc(web.web)}" target="_blank" rel="noopener noreferrer">${glyph('lien', 15, P.t2, 2.2)}${web.issuer ? c.t('bulletin', { issuer: esc(web.issuer) }) : c.t('bulletin_plain')}</a>`;
  } else {
    const none = w && !(w.vigilances || []).length && w.note ? c.t('no_coverage') : w && w.max_level === 'none' ? c.t('nothing') : c.t('warnings_unknown');
    main = `<div class="rep"><div class="ligne" style="font-size:${c.wide ? 24 : 20}px">${glyph(w?.max_level === 'none' ? 'ok' : 'info', 24, w?.max_level === 'none' ? P.vert : P.t3, 2.3)}<span>${none}</span></div></div>`;
  }
  let side = '';
  if (c.inFrance) {
    const rivers = (w?.vigilances || []).filter((v) => v.source === 'vigicrues' && LEVEL_RANK[v.level]);
    side += title(c, 'goutte', c.t('floods'), 'Vigicrues') + (rivers.length
      ? rivers.slice(0, 4).map((v) => `<div class="lig"><b style="color:${P[LEVEL_COLOUR[v.level]]}">${c.t(`level_${v.level}`)}</b><span>${esc(v.area || v.headline || '')}</span>${num(v.distance_km) ? `<span class="t3" style="margin-left:auto">${c.fmt(v.distance_km, 1)}&nbsp;km</span>` : ''}</div>`).join('')
      : `<div class="t2" style="font-size:14px">${c.t('no_river')}</div>`);
  }
  // The lines of the season: under the warnings on a wall screen (the side keeps the rivers), after the rivers on a phone.
  const items = seasonItems(c).filter((it) => !skip.includes(it.id));
  if (items.length && c.wide) main += sep('18px 0 14px') + seasonBlock(c, items, Math.floor(((c.W - 26) * 1.2) / 2.2));
  else if (items.length) side += (side ? sep() : '') + seasonBlock(c, items, c.W);
  if (qs.length) {
    side += (side ? sep() : '') + title(c, 'onde', c.t('quakes'), providers(quakes?.attribution).join(', ')) +
      qs.slice(0, 3).map((q) => `<div class="lig"><span>${quakeText(c, q)}</span><span class="t3" style="margin-left:auto;font-size:13px">${quakeWhen(c, q)}</span></div>`).join('');
  }
  const names = providers(w?.attribution, ...(w?.vigilances || []).map((v) => v.source === 'vigicrues' ? 'Vigicrues' : ''), ...items.map((it) => it.attribution)), extra = groups.length ? ` · ${c.t('official_text')}` : '';
  if (c.wide && side) return { html: `<div class="grille" style="grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);align-items:start"><div>${main}</div><div>${side}</div></div>`, names, extra };
  return { html: main + (side ? sep() + side : ''), names, extra };
}
function pageAlerts(c) {
  const a = alertsParts(c);
  return a.html + foot(c, a.names, a.extra);
}
// One row per phenomenon, from its start (or now) to its end; the accent line is now.
function frieze(c, groups, w) {
  const P = c.P, fs = 13, hb = 12;
  const starts = groups.map((g) => g.onset ?? c.now), ends = groups.map((g) => (g.open || g.expires === null ? c.now + 12 * 3600 : g.expires));
  const t0 = Math.min(c.now, ...starts), t1 = Math.max(c.now + 3600, ...ends);
  const X = (t) => 4 + ((t - t0) / (t1 - t0)) * (w - 8);
  let s = '';
  groups.forEach((g, i) => {
    const col = P[LEVEL_COLOUR[g.level]];
    const end = g.open || g.expires === null ? '' : c.t('until', { t: c.hm(g.expires) });
    const head = g.items[0]?.headline;
    s += `<div class="frise-l" style="font-size:${fs + 2}px">${glyph(PHENOMENON_GLYPH[g.phenomenon] || 'danger', fs + 6, col, 2.2)}<span>${esc(PHENOMENON[c.lang][g.phenomenon] || g.phenomenon)}</span><span class="fin">${end}</span></div>`;
    s += `<svg width="${w}" height="${hb + 8}" viewBox="0 0 ${w} ${hb + 8}" style="margin-top:6px" aria-hidden="true"><rect x="${r1(X(t0))}" y="4" width="${r1(X(t1) - X(t0))}" height="${hb}" rx="${hb / 2}" fill="${P.filet}"/>` +
      `<rect x="${r1(X(starts[i]))}" y="4" width="${r1(Math.max(hb, X(ends[i]) - X(starts[i])))}" height="${hb}" rx="${hb / 2}" fill="${col}"${g.open ? ' opacity=".75"' : ''}/>` +
      `<line x1="${r1(X(c.now))}" y1="0" x2="${r1(X(c.now))}" y2="${hb + 8}" stroke="${P.accent}" stroke-width="2.5"/></svg>`;
    if (typeof head === 'string' && head) s += `<div class="t2" style="font-size:13px;margin-top:4px">${esc(head)}</div>`;
  });
  const span = t1 - t0, every = span > 36 * 3600 ? 12 : span > 18 * 3600 ? 6 : span > 9 * 3600 ? 3 : 2;
  let ax = `<svg width="${w}" height="${fs + 8}" viewBox="0 0 ${w} ${fs + 8}" style="margin-top:4px" aria-hidden="true">`;
  ax += `<text x="${r1(X(c.now))}" y="${fs + 3}" font-size="${fs - 1}" font-weight="700" fill="${P.accent}" text-anchor="${X(c.now) < 30 ? 'start' : 'middle'}">${c.hourOnly(c.now)}</text>`;
  const firstTick = Math.ceil((t0 + c.offset) / (every * 3600)) * every * 3600 - c.offset;
  for (let t = firstTick; t <= t1; t += every * 3600) {
    if (Math.abs(X(t) - X(c.now)) < 34) continue;
    ax += `<text x="${r1(X(t))}" y="${fs + 3}" font-size="${fs - 1}" font-weight="700" fill="${P.t3}" text-anchor="${X(t) > w - 20 ? 'end' : 'middle'}">${c.hourOnly(t)}</text>`;
  }
  return `<div style="max-width:${w}px">${s}${ax}</svg></div>`;
}

// ------------------------------------------------------------------------------------------------------------------ the sea
// The Sea page (sketch "Mer · sous-menu des plages" of 2026-11-27, without the flag of the beach, which no open source gives):
// the beaches kept (a star of the Map page or the editor, `vigie/card/favorites`; before any, the `beaches` of the configuration),
// and the one a sheet of the Map page opened without keeping it, or without them the spot of `spot` (the nearest within
// 20 km by default), each asked with `vigie/card/beach`: its name, the tide and the water, six tiles (waves, swell, wind, the
// baïnes, the class of the water, the lifeguards or the sun), the verdicts of the activities hour by hour, the tide of 24 hours
// and the next hours by 3 hours. A tile without its value is not drawn. Without a beach, while the spot of `spot` is asked, or
// with an integration that does not answer `vigie/card/beach` (the online demo): the page of before, the tide of the place, its
// sea and the verdicts of its spot.
const MAX_BEACHES = 6;
// The beaches kept: the list of the entry once one was written (`_kept`, followed by the card), else the configuration's.
const keptOf = (config) => [...new Set((Array.isArray(config?._kept) ? config._kept : Array.isArray(config?.beaches) ? config.beaches : [])
  .filter((b) => typeof b === 'string' && b))].slice(0, MAX_BEACHES);
// The tabs of the Sea page: the beaches kept, and last the spot a sheet of the Map page opened without keeping it (`_temp`).
const beachesOf = (config) => {
  const kept = keptOf(config), temp = config?._temp;
  return typeof temp === 'string' && temp && !kept.includes(temp) ? [...kept, temp] : kept;
};
// The beaches of the page, with the names the card knows of them (the spots of the editor's list, or the spot of the data).
function beachList(config, data, spots) {
  const ids = beachesOf(config), known = Array.isArray(spots) ? spots : [];
  if (ids.length) return ids.map((id) => ({ id, name: known.find((s) => s && s.id === id)?.name || null }));
  if (config?.spot === 'none') return [];
  const s = data?.spot;
  return s && typeof s.id === 'string' ? [{ id: s.id, name: s.name || null }] : [];
}
const beachKey = (config, id) => `b|${config?.entry_id || ''}|${id}`;
// "Plage des Corsaires" -> "Corsaires" in the chips; the whole name under them.
function shortBeach(name) {
  if (typeof name !== 'string' || !name.trim()) return null;
  const s = name.trim().replace(/^(plages?|beach)\s+(de\s+la\s+|de\s+l['\u2019]\s*|des\s+|du\s+|de\s+|d['\u2019]\s*)?/i, '').trim();
  return s ? cap(s) : name.trim();
}
const beachName = (c, b, i) => b?.name || c.t('beach_n', { n: i + 1 });

// The Douglas scale of the API (`classify_sea_state_douglas`), from the height of the waves at the spot.
const seaState = (m) => (m < 0.1 ? 'CALM' : m < 0.5 ? 'SMOOTH' : m < 1.25 ? 'MODERATE' : m < 2.5 ? 'ROUGH' : m < 4 ? 'VERY_ROUGH' : m < 6 ? 'HIGH' : 'PHENOMENAL');
const QUALITY_TONE = { excellent: 'vert', good: 'vert', sufficient: 'jaune', poor: 'rouge', unclassified: 't3' };
// Credited by the spot's own data (its lifeguards, the nature of its bottom), on this page only.
const SEA_PROVIDERS = ['GIP Littoral', 'Shom'];

// The baïnes (the rule of the Vigie site, vigie-web `src/lib/sea/bathing.ts`; no official text draws where they are): the ocean
// beaches from Charente-Maritime to the Basque Country, facing the open Atlantic and not on rock; their current runs the
// strongest from three hours before to three hours after low water (the prefecture of Charente-Maritime: "the first three
// hours of the rising tide and the last three hours of the falling tide").
function onBaineCoast(s) {
  if (!(num(s?.lat) && num(s?.lon) && s.lat >= 43.35 && s.lat <= 46.4 && s.lon <= -1)) return false;
  if (!num(s.facing_deg) || s.facing_deg < 200 || s.facing_deg > 340) return false;
  return s.bottom !== 'rock';
}
function baineWindow(extremes, now, horizon = 24 * 3600) {
  const lows = (Array.isArray(extremes) ? extremes : []).filter((e) => e && e.kind === 'low' && num(e.time_utc)).sort((a, b) => a.time_utc - b.time_utc);
  for (const low of lows) {
    const from = low.time_utc - 3 * 3600, to = low.time_utc + 3 * 3600;
    if (to <= now) continue;
    return from - now > horizon ? null : { low, from, to, now: from <= now };
  }
  return null;
}

const hourFrom = (c) => c.now - (c.now % 3600);
// The hour an item of the forecast or of the verdicts stands for: the nearest whole hour (the API gives whole hours; a replay
// moves them by the seconds the clock moved, and a slot is then found all the same).
const hourOf = (t) => Math.round(t / 3600) * 3600;
function beachHours(c, B) {
  const from = hourFrom(c);
  return (Array.isArray(B?.forecast?.hours) ? B.forecast.hours : []).filter((h) => h && num(h.time_utc) && hourOf(h.time_utc) >= from).sort((a, b) => a.time_utc - b.time_utc);
}
const extremesOf = (B) => (Array.isArray(B?.activities?.tide?.extremes) ? B.activities.tide.extremes : [])
  .filter((e) => e && num(e.time_utc) && (e.kind === 'high' || e.kind === 'low')).sort((a, b) => a.time_utc - b.time_utc);

// The name, the tide (rising or falling, the next high or low water, the coefficient where there is one) and the water. The star
// of the beach is in its tab (`pageSea`): beside the water, it cut "Plage de la Côte des Basques" on a phone (2026-11-28).
// The tide may turn partway through the current forecast hour.
function marineTrend(next, hour) {
  if (next) return next.kind === 'high' ? 'rising' : 'falling';
  const trend = hour?.tide?.trend;
  return trend === 'rising' || trend === 'falling' ? trend : null;
}
function beachTideWords(c, B, H0) {
  const next = extremesOf(B).find((e) => e.time_utc > c.now);
  const trend = marineTrend(next, H0);
  const parts = [];
  if (trend) parts.push(c.t(trend === 'rising' ? 'sea_rising' : 'sea_falling'));
  if (next) parts.push(c.t(next.kind === 'high' ? 'high_at' : 'low_at', { t: c.hm(next.time_utc) }));
  const coefs = (Array.isArray(B?.activities?.tide?.coefficients_estimated) ? B.activities.tide.coefficients_estimated : []).filter((k) => k && num(k.brest_high_water_utc) && num(k.value));
  if (coefs.length) parts.push(c.t('coef', { c: [...coefs].sort((a, b) => Math.abs(a.brest_high_water_utc - c.now) - Math.abs(b.brest_high_water_utc - c.now))[0].value }));
  return parts;
}
function beachHead(c, B, name, H0) {
  const parts = beachTideWords(c, B, H0);
  const sst = B?.water?.sea_surface_temperature_c;
  const water = num(sst) ? `<div class="beau"><small>${c.t('water')}</small><b style="color:${tempColour(c.P, sst)}">${c.fmt(sst)}°</b></div>` : '';
  return `<div class="bh"><div class="bht"><b>${esc(name)}</b>${parts.length ? `<span>${parts.join(' · ')}</span>` : ''}</div>${water}</div>`;
}

// The six tiles: what the sea, the swell and the wind do in the hour under way, then the baïnes, the class of the water and the
// lifeguards, the sun on the tiles left. `level`: the shorter words, when the card measured a word cut (1: without the
// directions in words, the arrows keep them; 2: without the state of the sea either, and the shorter names). `pad`: the padding
// above and below the words of a tile (less on a phone's card that is over, see `pageSea`).
function beachTiles(c, B, H0, level = 0, pad = 6, toParts = false) {
  const P = c.P, tiles = [], tight = level >= 2;
  // `toParts`: the waves and the swell open what the sea is made of in place of the activities (a phone, `pageSea`).
  const open = toParts ? ` data-sea-parts role="button" tabindex="0" aria-pressed="${!!c.seaParts}"` : '';
  const dir = (deg) => (level < 1 && num(deg) ? c.t('dir_from')[c.sector(deg)] : '');
  const line = (...parts) => parts.filter(Boolean).join(' · ');
  const tile = (k, v, d, col = P.texte, deg = null, tip = '', attr = '') => `<div class="bt${attr ? ' bto' : ''}${attr && c.seaParts ? ' on' : ''}"${attr}${pad < 6 ? ` style="padding-block:${pad}px"` : ''}${tip ? ` title="${tip}"` : ''}><span class="k">${k}</span>` +
    `<b class="v" style="color:${col}">${num(deg) ? arrow(13, deg, col) : ''}<span>${v}</span></b>${d ? `<span class="d">${d}</span>` : ''}</div>`;
  const wv = H0?.waves;
  if (num(wv?.height_m)) {
    tiles.push(tile(tight ? c.t('waves') : `${c.t('waves')} · ${c.t(`sea_${seaState(wv.height_m)}`)}`, `${c.fmt(wv.height_m, 1)}&nbsp;m`,
      line(num(wv.period_s) && `${c.fmt(wv.period_s)}&nbsp;s`, dir(wv.from_deg)), P.texte, wv.from_deg, '', open));
  }
  const sw = H0?.swell;
  if (num(sw?.height_m)) {
    tiles.push(tile(open ? `${c.t('swell_k')} <span class="chev">\u203A</span>` : c.t('swell_k'), `${c.fmt(sw.height_m, 1)}&nbsp;m`,
      line(num(sw.period_s) && `${c.fmt(sw.period_s)}&nbsp;s`, dir(sw.from_deg)), P.texte, sw.from_deg, '', open));
  }
  const wd = H0?.wind;
  if (num(wd?.speed_kmh)) {
    // The API says `cross-shore` (app/models/surf.py); the words of the card are keyed `cross_shore`.
    const rk = typeof wd.relative === 'string' ? wd.relative.replace('-', '_') : null;
    const rel = { onshore: ['wind_onshore', P.orange], offshore: ['wind_offshore', P.vert], cross_shore: ['wind_cross_shore', P.t2] }[rk];
    const k = rel && !(tight && rk === 'cross_shore') ? `${c.t('wind_k')} <b style="color:${rel[1]}">${c.t(rel[0])}</b>` : c.t('wind_k');
    const gc = num(wd.gust_kmh) ? gustColour(P, wd.gust_kmh) : null;
    const g = num(wd.gust_kmh) ? `${c.t('gusts')} <b${gc ? ` style="color:${gc}"` : ''}>${c.fmt(wd.gust_kmh)}</b>` : '';
    tiles.push(tile(k, `${c.fmt(wd.speed_kmh)}&nbsp;${c.t('kmh')}`, line(g, dir(wd.from_deg)), P.vent, wd.from_deg));
  }
  if (onBaineCoast(B?.spot)) {
    const w = baineWindow(extremesOf(B), c.now);
    if (w) {
      tiles.push(tile(c.t('baines'), w.now ? c.t('baines_now') : c.t('from', { t: c.hm(w.from) }), c.t('baines_until', { t: c.hm(w.to) }), w.now ? P.orange : P.jaune, null,
        c.t('baines_tip', { a: c.hm(w.from), b: c.hm(w.to), low: c.hm(w.low.time_utc) })));
    }
  }
  const q = B?.bathing?.quality;
  if (QUALITY_TONE[q]) {
    tiles.push(tile(tight ? c.t('water_quality_short') : c.t('water_quality'), c.t(`quality_${q}`), c.t(tight ? 'quality_d_short' : 'quality_d'), P[QUALITY_TONE[q]], null,
      esc([B.bathing.name, B.bathing.commune].filter((x) => typeof x === 'string' && x).join(', '))));
  }
  if (B?.spot?.lifeguarded === true) tiles.push(tile(c.t(tight ? 'guard_k_short' : 'guard_k'), c.t('guard_v'), c.t(tight ? 'guard_d_short' : 'guard_d')));
  if (tiles.length < 6) {
    const days = (Array.isArray(B?.activities?.sun) ? B.activities.sun : []).filter((d) => d && num(d.sunrise_utc) && num(d.sunset_utc)).sort((a, b) => a.sunrise_utc - b.sunrise_utc);
    const today = days.find((d) => d.sunrise_utc <= c.now && c.now < d.sunset_utc), next = days.find((d) => d.sunrise_utc > c.now);
    if (today) tiles.push(tile(c.t('sunset_k'), c.hm(today.sunset_utc), next ? c.t('sunrise_d', { t: c.hm(next.sunrise_utc) }) : '', P.icon.soleil));
    else if (next) tiles.push(tile(c.t('sunrise_k'), c.hm(next.sunrise_utc), c.t('sunset_d', { t: c.hm(next.sunset_utc) }), P.icon.soleil));
  }
  return tiles.length ? `<div class="bts" data-level="${level}">${tiles.join('')}</div>` : '';
}

// The verdicts of the activities: each verdict with its best slot or why it is not good, and the 24 hours from the one under way,
// the night dark (the verdicts are for the daylight). `rowH`: the height of a row (the card has a fixed size).
function beachActivities(c, B, w, rowH) {
  const P = c.P, acts = (Array.isArray(B?.activities?.activities) ? B.activities.activities : []).filter((a) => a && MAP_ACTS.includes(a.id));
  if (!acts.length) return '';
  const from = hourFrom(c), nameW = Math.round(clamp(w * 0.24, 88, 120)), verdW = Math.round(clamp(w * 0.27, 100, 150));
  const grid = `grid-template-columns:${nameW + 8 + verdW}px minmax(0,1fr)`, pair = `grid-template-columns:${nameW}px ${verdW}px`;
  // An hour every quarter of the strip (what the row leaves after its words and its gap of 8 px). Under 30 px a quarter has no
  // room for "13:00" (English), which went past the edge of a 340 px card on Linux (2026-11-27): the hour alone, as the next
  // hours do in narrow columns.
  const quarter = (w - nameW - 8 - verdW - 8) / 4;
  const ticks = [0, 6, 12, 18].map((i) => {
    const h = c.hourOnly(from + i * 3600);
    return `<span style="left:${r1((i / 24) * 100)}%">${quarter < 30 ? h.replace(/:00$/, '') : h}</span>`;
  }).join('');
  const rows = acts.map((a) => {
    let word, col, why = '';
    const byTs = new Map((Array.isArray(a.hours) ? a.hours : []).filter((h) => h && num(h.time_utc)).map((h) => [hourOf(h.time_utc), h]));
    // A chosen hour (the selection is in the future) is judged by its own hour, and by nothing when the activity does not judge it
    // (an hour past its hours): the global verdict and its best slot are for now.
    const at = c.future ? byTs.get(hourOf(c.now)) : null, verdict = c.future ? at?.verdict ?? null : a.verdict, reason = c.future ? at?.reason ?? null : a.reason;
    if (!a.available) { word = c.t('cannot_judge'); col = P.t3; } else if (!verdict) { word = c.t('no_verdict'); col = P.t3; } else {
      word = c.t(`verdict_${verdict}`); col = P[VERDICT_COLOUR[verdict]] || P.t3;
      const s = a.best_slot;
      // A slot that is over is not shown.
      if (verdict === 'good' && num(s?.start_utc) && num(s?.end_utc)) { if (s.end_utc > c.now) why = s.start_utc <= c.now ? c.t('best_until', { b: c.hm(s.end_utc) }) : c.t('best_from', { a: c.hm(s.start_utc), b: c.hm(s.end_utc) }); }
      else if (verdict !== 'good') why = reasonText(c, reason);
    }
    const strip = a.available ? Array.from({ length: 24 }, (_, i) => {
      const h = byTs.get(from + i * 3600), tone = h && h.daylight !== false ? VERDICT_COLOUR[h.verdict] : null;
      return `<i style="background:${tone ? P[tone] : P.filet}"></i>`;
    }).join('') : '';
    // Not judged here: no hours, the words on the whole row.
    const words = `<span class="bw"${why ? ` title="${why}"` : ''}${a.available ? '' : ' style="grid-column:1 / -1"'}>` +
      `<span class="bl" style="${a.available ? pair : `grid-template-columns:${nameW}px minmax(0,1fr)`}"><span class="an">${esc(c.t(`act_${a.id}`))}</span>` +
      `<b style="color:${col}">${word}</b></span>${why ? `<small>${why}</small>` : ''}</span>`;
    return `<div class="bact" style="${grid};height:${rowH}px">${words}${a.available ? `<span class="bstrip">${strip}</span>` : ''}</div>`;
  }).join('');
  return `<div class="bloc" style="gap:0"><div class="bact hd" style="${grid}"><span class="bl" style="${pair}"><b>${c.t('activities')}</b>` +
    `<span>${c.t('next_24h')}</span></span><span class="bticks">${ticks}</span></div>${rows}<div class="note" style="margin-top:4px">${c.t('rules_note')}</div></div>`;
}

// The tide of the next 24 hours at the beach: its height hour by hour (the forecast) and its high and low waters (the verdicts').
function beachTide(c, B, w, h) {
  const heights = beachHours(c, B).filter((x) => num(x.tide?.height_m)).map((x) => ({ time_utc: x.time_utc, height_m: x.tide.height_m }));
  const curve = tideCurve(c, { heights, extremes: extremesOf(B) }, w, h);
  return curve ? `<div class="bloc">${section(c.t('tide_24'), c.t('tide_nav'))}${curve}</div>` : '';
}

// The next hours by 3 hours: the waves, their period and the wind, coloured by their strength.
function beachTable(c, B, cellH) {
  const P = c.P, from = hourFrom(c), byTs = new Map(beachHours(c, B).map((h) => [hourOf(h.time_utc), h]));
  const slots = Array.from({ length: 8 }, (_, i) => from + i * 3 * 3600).filter((t) => byTs.has(t)), list = slots.map((t) => byTs.get(t));
  if (list.length < 4) return '';
  const tone = (col, a) => `background:${alpha(col, a)}`;
  const waveBg = (m) => (m >= 4 ? tone(P.rouge, 0.42) : m >= 3 ? tone(P.orange, 0.4) : m >= 2 ? tone(P.jaune, 0.34) : m >= 1 ? tone(P.pluie, 0.3) : tone(P.pluie, 0.14));
  const windBg = (v) => (v >= 80 ? tone(P.rouge, 0.42) : v >= 60 ? tone(P.orange, 0.4) : v >= 40 ? tone(P.jaune, 0.34) : v >= 20 ? tone(P.vent, 0.28) : tone(P.vent, 0.12));
  const cell = (style, inner) => `<span class="c" style="height:${cellH}px;${style}">${inner}</span>`;
  let s = '<span></span>' + slots.map((t, i) => `<span class="h"${i === 0 ? ` style="color:${P.accent}"` : ''}>${c.hourOnly(t)}</span>`).join('');
  s += `<span class="l">${c.t('row_waves')}</span>` + list.map((x) => (num(x.waves?.height_m) ? cell(waveBg(x.waves.height_m), c.fmt(x.waves.height_m, 1)) : cell('', ''))).join('');
  s += `<span class="l">${c.t('row_period')}</span>` + list.map((x) => (num(x.waves?.period_s) ? cell(tone(P.t4, 0.12), c.fmt(x.waves.period_s)) : cell('', ''))).join('');
  s += `<span class="l">${c.t('row_wind')}</span>` + list.map((x) => (num(x.wind?.speed_kmh)
    ? cell(windBg(x.wind.speed_kmh), `${num(x.wind.from_deg) ? arrow(9, x.wind.from_deg, P.texte) : ''}${c.fmt(x.wind.speed_kmh)}`) : cell('', ''))).join('');
  return `<div class="bloc">${section(c.t('next_hours'), c.t('every_3h'))}<div class="btab" style="grid-template-columns:62px repeat(${list.length},minmax(0,1fr))">${s}</div></div>`;
}

// What the sea is made of in the hour under way (sketch B "La mer décomposée", chosen on 2026-11-29): the primary swell, the
// secondary swell and the wind sea, each with its height, its period and where it comes from, and a rose where each is a line
// from the centre towards where it goes, as long as it is high. The model gives no direction nor period of the wind sea: it is
// drawn along the wind, and said so. The likely highest wave is the one of a thousand of a Rayleigh sea, 1.86 times the
// significant height (sqrt(ln(1000) / 2)). On a phone (`bodyH`, the height of the rows of the activities it stands in for, chosen
// on 2026-11-29 so that the page does not scroll) the rose and the three rows fill that height, the head has the way back to the
// activities and the note is one line.
const PART_MIN_M = 0.1;  // lower, a part is "next to nothing" and has no line
const HMAX_FACTOR = 1.86;
function beachParts(c, B, H0, w, bodyH = 0) {
  const P = c.P, sw1 = H0?.swell, sw2 = H0?.secondary_swell, ww = H0?.wind_wave_height_m, wd = H0?.wind;
  if (!num(sw1?.height_m) || !num(sw2?.height_m) || !num(ww)) return '';
  const kind = (s) => (s >= 10 ? 'part_long' : s >= 7 ? 'part_medium' : 'part_short');
  const from = (deg) => (num(deg) ? c.t('part_from', { d: c.t('part_dirs')[c.sector(deg)] }) : '');
  const parts = [
    { k: 'part_swell1', m: sw1.height_m, d: num(sw1.period_s) ? c.t(kind(sw1.period_s)) : '', s: sw1.period_s, deg: sw1.from_deg, col: P.pluie },
    { k: 'part_swell2', m: sw2.height_m, d: num(sw2.period_s) ? c.t(kind(sw2.period_s)) : '', s: sw2.period_s, deg: sw2.from_deg, col: P.lueurNuit },
    { k: 'part_wind', m: ww, d: c.t('part_chop'), s: null, deg: wd?.from_deg, wind: true, col: P.jaune },
  ];
  const R = bodyH ? Math.round(clamp(Math.min(bodyH / 2 - 14, w * 0.2 - 30), 28, 66)) : Math.round(clamp(w * 0.2 - 26, 38, 66)), S = R * 2 + 28, o = S / 2, top = Math.max(3, Math.ceil(Math.max(...parts.map((p) => p.m)))), len = (m) => (m / top) * R;
  let g = `<circle cx="${o}" cy="${o}" r="${R}" fill="none" stroke="${P.filet}" stroke-width="1.2"/>` +
    `<circle cx="${o}" cy="${o}" r="${R / 2}" fill="none" stroke="${P.filet}" stroke-width="1" stroke-dasharray="2 3"/>`;
  [0, 2, 4, 6].forEach((k) => {
    const l = c.t('part_dirs')[k], a = k * 45;
    const x = o + Math.sin((a * Math.PI) / 180) * (R + 9), y = o - Math.cos((a * Math.PI) / 180) * (R + 9) + 4;
    g += `<text x="${r1(x)}" y="${r1(y)}" font-size="10" fill="${P.t3}" text-anchor="middle">${l}</text>`;
  });
  parts.forEach((p) => {
    if (p.m < PART_MIN_M || !num(p.deg)) return;
    const a = (((p.deg + 180) % 360) * Math.PI) / 180, x = o + Math.sin(a) * len(p.m), y = o - Math.cos(a) * len(p.m);
    g += `<line x1="${o}" y1="${o}" x2="${r1(x)}" y2="${r1(y)}" stroke="${p.col}" stroke-width="5" stroke-linecap="round"/><circle cx="${r1(x)}" cy="${r1(y)}" r="5" fill="${p.col}"/>`;
  });
  const rows = parts.map((p) => {
    const none = p.m < PART_MIN_M;
    const right = none ? '' : [num(p.s) && `${c.fmt(p.s)}&nbsp;s`, p.wind ? num(p.deg) && c.t('wind_from', { d: from(p.deg) }) : from(p.deg)].filter(Boolean).join(' · ');
    return `<div class="bpr${bodyH ? '' : ' free'}"${bodyH ? ` style="height:${r1(bodyH / 3)}px;padding:0"` : ''}><i class="bpd" style="background:${none ? P.filet : p.col}"></i><span class="bpn"><b>${c.t(p.k)}</b><small>${none ? c.t('part_none') : p.d}</small></span>` +
      `<span class="bpv"><b>${none ? '' : `${c.fmt(p.m, 1)}&nbsp;m`}</b>${right ? `<small>${right}</small>` : ''}</span></div>`;
  }).join('');
  const hs = H0?.waves?.height_m, hmax = num(hs) && hs >= PART_MIN_M ? `${c.fmt(hs * HMAX_FACTOR, 1)}&nbsp;m` : null;
  const notes = bodyH ? [c.t(hmax ? 'parts_note_short' : 'parts_note_short_nomax', { m: hmax })] : [c.t('parts_note'), ...(hmax ? [c.t('hmax_note', { m: hmax })] : [])];
  const model = typeof B?.forecast?.swell_model === 'string' && /MFWAM/.test(B.forecast.swell_model) ? 'Météo-France' : '';
  const right = bodyH ? `<button class="bback" data-sea-parts aria-pressed="true">${c.t('activities')} \u203A</button>` : model;
  return `<div class="bloc bmer">${section(c.t('sea_at', { t: c.hourOnly(H0.time_utc) }), right)}<div class="bparts"${bodyH ? ` style="height:${bodyH}px"` : ''}>` +
    `<svg viewBox="0 0 ${S} ${S}" width="${S}" height="${S}" role="img" aria-label="${c.t('sea_at', { t: c.hourOnly(H0.time_utc) })}" style="flex:none">${g}</svg>` +
    `<div class="bprs">${rows}</div></div><div class="note${bodyH ? ' one' : ''}" style="margin-top:4px">${notes.join(' ')}</div></div>`;
}

function pageSea(c) {
  const list = beachList(c.config, c.data, c.spots), chosen = beachesOf(c.config).length > 0;
  const B = c.beach, ready = !!(B && (B.forecast || B.activities));
  if (!list.length || c.beachError === 'unknown_command' || (!chosen && !ready)) return pageSeaHome(c);
  const i = clamp(c.config._beach || 0, 0, list.length - 1), name = (ready && B.spot?.name) || beachName(c, list[i], i);
  const chipName = (x, j) => (j === i && ready && B.spot?.name ? shortBeach(B.spot.name) : shortBeach(x.name)) || c.t('beach_n', { n: j + 1 });
  // The tabs of the beaches. The tab of the one shown carries its star (sketch B "dans l'onglet", chosen on 2026-11-28): one pill
  // of two buttons, as high as the other tabs. In the head of the beach, beside the water, the star cut a long name on a phone
  // and on a wide card (job "fit"). With the star, a beach alone has its tab too.
  const starred = !!(c.keptReady && list[i]?.id);
  const tab = (x, j, cut) => `<button role="tab" aria-selected="${j === i}" class="sch${j === i ? ' on' : ''}" data-beach="${j}"${cut ? ` style="padding-block:${5 - cut}px"` : ''}>${esc(chipName(x, j))}</button>`;
  const tabs = (cut = 0) => (list.length > 1 || starred ? `<div class="schs" role="tablist">${list.map((x, j) => (j === i && starred
    ? `<span class="schx">${tab(x, j, cut)}${keepButton(c, x.id, true)}</span>` : tab(x, j, cut))).join('')}</div>` : '');
  if (!ready) {
    const chips = tabs();
    const words = c.beachError || B ? c.t('error') : c.t('loading');
    return `<div class="pile" style="gap:10px">${chips}<div class="bh"><div class="bht"><b>${esc(name)}</b></div></div><div class="vide">${words}</div></div>`;
  }
  const H0 = beachHours(c, B)[0] || null;
  // The card has a fixed size: on a phone, the tide, the rows of the activities (two lines need 30 px), the cells of the table,
  // the gaps between the blocks, and last the tabs of the beaches and the tiles (their padding) give back what the page is over
  // (`c.squeeze`, measured by the card). With two beaches, the row of their tabs left a phone's card 10 px over (2026-11-27).
  const nActs = Array.isArray(B.activities?.activities) ? B.activities.activities.filter(a => MAP_ACTS.includes(a?.id)).length : 0;
  let over = c.wide ? 0 : c.squeeze || 0;
  const tideCut = clamp(over, 0, 24);
  over -= tideCut;
  const rowCut = nActs ? clamp(Math.ceil(over / nActs), 0, 4) : 0;
  over -= rowCut * nActs;
  const cellCut = clamp(Math.ceil(over / 3), 0, 4);
  over -= cellCut * 3;
  const gapCut = clamp(Math.ceil(over / 5), 0, 2);
  over -= gapCut * 5;
  const gap = 8 - gapCut;
  const tabCut = list.length > 1 || starred ? clamp(Math.ceil(over / 2), 0, 3) : 0;
  over -= tabCut * 2;
  const tilePad = 6 - clamp(Math.ceil(over / 4), 0, 2);  // two rows of tiles: 4 px for each px of padding
  const chips = tabs(tabCut);
  const rowH = c.wide ? 44 : 34 - rowCut, tideH = c.wide ? 190 : 84 - tideCut, cellH = c.wide ? 30 : 20 - cellCut;
  const names = providers(B.forecast?.attribution, B.activities?.attribution, B.water?.attribution);
  const spotCredit = [B.forecast?.attribution, B.activities?.attribution].filter((x) => typeof x === 'string').join(' ');
  names.push(...SEA_PROVIDERS.filter((p) => spotCredit.includes(p)));
  if (QUALITY_TONE[B.bathing?.quality]) names.push(c.t('bathing_source'));
  const credit = foot(c, names);
  // On a phone what the sea is made of stands in for the activities, at their height, when a tile of the waves or the swell asks for
  // it (`c.seaParts`); on a wide card it is at the top of the right column, the tide 20 px lower to keep the page in the card.
  const bodyH = Math.max(3 * rowH, nActs * rowH), partsAt = (w) => beachParts(c, B, H0, w, c.wide ? 0 : bodyH);
  const hasParts = !!partsAt(c.W), toParts = hasParts && !c.wide;
  c.beachTilesAt = (level) => beachTiles(c, B, H0, level, tilePad, toParts);  // drawn again by the card when a word of the tiles is cut
  const tiles = beachTiles(c, B, H0, c.tilesLevel || 0, tilePad, toParts);
  // The parts of the sea under the tiles on a phone; on a wide card at the top of the right column, which has the room (the left one
  // would scroll), the next hours still under them.
  const lower = (w) => (toParts && c.seaParts ? partsAt(w) : beachActivities(c, B, w, rowH));
  const left = (w) => beachHead(c, B, name, H0) + tiles + lower(w);
  const right = (w) => (c.wide && hasParts ? partsAt(w) + beachTide(c, B, w, tideH - 20) : beachTide(c, B, w, tideH)) + beachTable(c, B, cellH);
  if (c.wide) {
    const half = Math.floor((c.W - 28) / 2);
    return `<div class="pile" style="gap:12px">${chips}<div class="duo" style="grid-template-columns:${half}px ${half}px;align-items:start;gap:28px">` +
      `<div class="pile" style="gap:12px">${left(half)}</div><div class="pile" style="gap:16px">${right(half)}</div></div></div>${credit}`;
  }
  return `<div class="pile" style="gap:${gap}px">${chips}${left(c.W)}${right(c.W)}</div>${credit}`;
}

// The page of before: the tide of the place, its sea and the verdicts of its spot.
function pageSeaHome(c) {
  const P = c.P, tides = c.data?.tides, marine = c.point?.marine;
  const left = (w) => (tides ? tideBlock(c, w) : '') + seaLine(c, marine);
  const spot = spotBlock(c);
  const credit = foot(c, providers(tides?.attribution, marine?.attribution, c.data?.activities?.attribution));
  if (c.wide && spot) return `<div class="grille" style="grid-template-columns:minmax(0,1fr) minmax(0,1fr);align-items:start"><div>${left(Math.floor((c.W - 28) / 2))}</div><div>${spot}</div></div>${credit}`;
  return left(c.W) + (spot ? sep() + spot : '') + credit;
}
function tideBlock(c, w) {
  const tides = c.data?.tides;
  const trend = tides?.now?.trend === 'rising' ? c.t('sea_rising') : tides?.now?.trend === 'falling' ? c.t('sea_falling') : c.t('tide');
  let coef = '';
  if (c.inFrance && Array.isArray(tides?.coefficients_estimated) && tides.coefficients_estimated.length) {
    const best = tides.coefficients_estimated.filter((k) => num(k.brest_high_water_utc) && num(k.value)).sort((a, b) => Math.abs(a.brest_high_water_utc - c.now) - Math.abs(b.brest_high_water_utc - c.now))[0];
    if (best) coef = `<span class="t2" style="font-size:14px">${c.t('coef', { c: best.value })}</span>`;
  }
  const curve = tideCurve(c, tides, w, c.wide ? 150 : 116);
  return `<div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap"><span class="b" style="font-size:${c.wide ? 28 : 24}px">${trend}</span>${coef}</div>` +
    (curve ? `<div style="height:6px"></div>${curve}` : '') + `<div class="note" style="margin-top:6px">${c.t('tide_note')}</div>`;
}
// The next 24 hours of tide, the high and low waters marked, the accent line now.
function tideCurve(c, tides, w, h) {
  const all = Array.isArray(tides?.heights) ? tides.heights.filter((x) => num(x.time_utc) && num(x.height_m)) : [];
  const pts0 = all.filter((x) => x.time_utc >= c.now - 1800 && x.time_utc <= c.now + 24 * 3600);
  if (pts0.length < 6) return '';
  const P = c.P, fs = 12, y0 = 24, y1 = h - 20, pad = 4, t0 = pts0[0].time_utc, t1 = pts0[pts0.length - 1].time_utc;
  const amp = Math.max(0.2, ...pts0.map((x) => Math.abs(x.height_m))) * 1.12, id = `m${Math.random().toString(36).slice(2, 8)}`;
  const X = (t) => pad + ((t - t0) / (t1 - t0)) * (w - 2 * pad), Y = (v) => y1 - ((v + amp) / (2 * amp)) * (y1 - y0);
  const pts = pts0.map((x) => ({ x: X(x.time_utc), y: Y(x.height_m) })), d = smooth(pts);
  let s = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${P.pluie}" stop-opacity=".35"/><stop offset="1" stop-color="${P.pluie}" stop-opacity=".04"/></linearGradient></defs>`;
  s += `<path d="${d} L${r1(pts[pts.length - 1].x)} ${y1 + 4} L${r1(pts[0].x)} ${y1 + 4} Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${P.pluie}" stroke-width="3"/>`;
  s += `<line x1="${r1(X(c.now))}" y1="${y0 - 8}" x2="${r1(X(c.now))}" y2="${y1 + 4}" stroke="${P.accent}" stroke-width="2.5"/>`;
  const half = (txt) => txt.replace(/&nbsp;/g, ' ').length * (fs + 1) * 0.29, fit = (x, txt) => Math.max(half(txt), Math.min(w - half(txt), x));
  const taken = [];
  (Array.isArray(tides.extremes) ? tides.extremes : []).filter((e) => num(e.time_utc) && e.time_utc >= t0 && e.time_utc <= t1 && num(e.height_m)).forEach((e) => {
    const x = X(e.time_utc), y = Y(e.height_m), txt = `${c.t(e.kind === 'high' ? 'high_short' : 'low_short')} ${c.hm(e.time_utc)}`, xt = fit(x, txt);
    s += `<circle cx="${r1(x)}" cy="${r1(y)}" r="4.5" fill="${P.texte}"/>`;
    if (e.kind === 'low') taken.push([xt - half(txt), xt + half(txt)]);
    s += `<text x="${r1(xt)}" y="${e.kind === 'low' ? h - 3 : r1(y - 9)}" font-size="${fs + 1}" font-weight="700" fill="${P.texte}" text-anchor="middle">${txt}</text>`;
  });
  [[t0, 'start'], [(t0 + t1) / 2, 'middle'], [t1, 'end']].forEach(([t, a], k) => {
    const txt = c.hourOnly(t), l = txt.length * fs * 0.6, x = X(t), g = a === 'start' ? x : a === 'end' ? x - l : x - l / 2;
    if (taken.some(([p0, p1]) => g - 8 < p1 && p0 < g + l + 8)) return;
    s += `<text x="${r1(x)}" y="${h - 3}" font-size="${fs}" font-weight="700" fill="${k === 0 ? P.accent : P.t3}" text-anchor="${a}">${txt}</text>`;
  });
  return s + '</svg>';
}
function seaLine(c, marine) {
  const parts = num(marine?.wave_height_m) ? seaParts(c, marine) : [];
  return parts.length ? `<div class="t2" style="font-size:14px;margin:10px 0 4px">${parts.join(' · ')}</div>` : '';
}
// The sea of a point in words: its waves (their height, their period), its water, its state.
function seaParts(c, marine) {
  const parts = [];
  if (!marine) return parts;
  if (num(marine.wave_height_m)) parts.push(`${c.t('waves')} <b>${c.fmt(marine.wave_height_m, 1)}&nbsp;m</b>`);
  if (num(marine.wave_height_m) && num(marine.wave_period_s)) parts.push(`${c.fmt(marine.wave_period_s)}&nbsp;s`);
  if (num(marine.sea_surface_temperature_c)) parts.push(`${c.t('water')} ${tempSpan(c, marine.sea_surface_temperature_c)}`);
  if (marine.sea_state_label && TEXT[c.lang][`sea_${marine.sea_state_label}`]) parts.push(c.t(`sea_${marine.sea_state_label}`));
  return parts;
}
function spotBlock(c) {
  const spot = c.data?.spot, act = c.data?.activities;
  if (!spot || !act || !Array.isArray(act.activities)) return '';
  const chosen = c.config.spot && c.config.spot !== 'auto';
  const src = chosen ? c.t('spot_chosen') : c.t('spot_nearest', { km: c.fmt(spot.distance_km, 1) });
  const cols = c.wide ? 2 : 2, fs = c.wide ? 17 : 16;
  const tiles = act.activities.filter(a => MAP_ACTS.includes(a?.id)).map((a) => {
    const name = c.t(`act_${a.id}`);
    let word, col, why = '';
    if (!a.available) { word = c.t('cannot_judge'); col = c.P.t3; } else if (!a.verdict) { word = c.t('no_verdict'); col = c.P.t3; } else {
      word = c.t(`verdict_${a.verdict}`); col = c.P[VERDICT_COLOUR[a.verdict]];
      why = a.verdict !== 'good' ? reasonText(c, a.reason) : '';
    }
    return `<div class="vd"><div class="nom">${glyph(ACTIVITY_GLYPH[a.id] || 'vagues', 16, c.P.t2)}${esc(name)}</div><div class="v" style="font-size:${fs}px;color:${col}">${word}</div>${why ? `<div class="r">${why}</div>` : ''}</div>`;
  }).join('');
  return title(c, 'planche', esc(spot.name || spot.id), src) + `<div class="verd" style="grid-template-columns:repeat(${cols},1fr)">${tiles}</div>` +
    `<div class="note" style="margin-top:8px">${c.t('rules_note')}</div>`;
}
function reasonText(c, reason) {
  if (typeof reason !== 'string') return '';
  const R = REASON[c.lang], [name] = reason.split('.');
  const state = R.state[reason];
  if (!state) return ''; // a code the card does not know is never shown raw
  const crit = R.criterion[name];
  return esc(crit ? `${crit}${c.lang === 'fr' ? ' : ' : ': '}${state}` : state);
}

// The Normal? page (sketch D "le thermomètre du mois", chosen by Axel on 2026-11-29): a thermometer of the month, from the cold
// record of the station to its heat record, the band of the normals in grey and the day forecast in colour, each mark named;
// then the rain of the day against the record of rain in one day, and the gusts against their record. Météo-France's sheets
// give the records of a month, never of a day: the page says "record of November", not "record of the day".
function pageNormal(c) {
  const P = c.P, N = c.normals, day = Array.isArray(c.point?.daily) ? c.point.daily[0] : null;
  if (!N || N.status !== 'available') return '';
  const month = num(N.month) ? c.monthName(N.month) : '';
  const nMax = N.normals?.tmax_mean_c?.value, nMin = N.normals?.tmin_mean_c?.value;
  const dMax = day?.tmax, dMin = day?.tmin;
  const rec = N.records || {};
  const hot = num(rec.tmax_c?.value) ? rec.tmax_c : null, cold = num(rec.tmin_c?.value) ? rec.tmin_c : null;
  // The records of a station that stopped measuring do not move any more: a value past them beats nothing.
  const active = N.station?.active !== false;
  const big = c.wide ? 26 : 22;
  const line = (g, colour, words) => `<div class="ligne" style="font-size:${big}px">${glyph(g, 26, colour, 2.3)}<span>${words}</span></div>`;
  const lines = [];
  if (active && hot && num(dMax) && dMax > hot.value) lines.push(line('thermo', tempColour(P, dMax), c.t('heat_record', { month })));
  if (active && cold && num(dMin) && dMin < cold.value) lines.push(line('thermo', tempColour(P, dMin), c.t('cold_record', { month })));
  const upMax = num(dMax) && num(nMax) ? dMax - nMax : null, upMin = num(dMin) && num(nMin) ? dMin - nMin : null;
  const diffs = [upMax, upMin].filter(num);
  // A rule of the card, not of Météo-France: more than 1 °C on average from the normals is "milder" or "cooler".
  let mostly = '';
  if (diffs.length) {
    const mean = diffs.reduce((a, b) => a + b, 0) / diffs.length;
    lines.push(line('jauge', tempColour(P, num(dMax) ? dMax : nMax), mean > 1 ? c.t('milder') : mean < -1 ? c.t('cooler') : c.t('near_normal')));
    // Said only when the night and the day differ by a degree or more, the larger of the two past the degree.
    if (Math.abs(mean) > 1 && num(upMax) && num(upMin) && Math.abs(Math.abs(upMin) - Math.abs(upMax)) >= 1) {
      const night = Math.abs(upMin) > Math.abs(upMax), d = night ? upMin : upMax;
      mostly = `<div class="sous">${c.t(night ? 'mostly_night' : 'mostly_day', { d: c.fmt(Math.abs(d), 1), where: c.t(d >= 0 ? 'above_normal' : 'below_normal') })}</div>`;
    }
  }
  const recordMs = N.records?.gust_ms?.value, record = num(recordMs) ? recordMs * 3.6 : null;
  const st = c.point?.short_term, forecast = num(st?.gusts?.max_kmh) ? st.gusts.max_kmh : null;
  const fcSrc = 'AROME-PI';
  if (num(record) && num(forecast) && forecast >= 0.85 * record) {
    lines.push(line('vent', P.vent, c.t(forecast >= record ? 'gust_record' : 'gust_near_record', { month })));
  }
  const answer = lines.length ? `<div class="rep">${lines.join('')}${mostly}</div>` : '';
  const stationAt = num(N.station?.distance_km) ? c.t('station_at', { km: c.fmt(N.station.distance_km, 1) }) : '';
  const thermoBlock = (w, h) => ([dMax, dMin, nMax, nMin, hot?.value, cold?.value].some(num)
    ? title(c, '', c.t(hot && cold ? 'month_span' : 'today_vs', { month: hot && cold ? month.charAt(0).toUpperCase() + month.slice(1) : month }), stationAt) +
      monthThermometer(c, w, h, { dMax, dMin, nMax, nMin, hot, cold })
    : '');
  const rainRec = num(rec.rain_day_mm?.value) ? rec.rain_day_mm : null, rainToday = num(day?.rain_mm) ? day.rain_mm : null;
  const nRain = N.normals?.rain_mm?.value;
  const rainBlock = (w) => (rainRec && num(rainToday)
    ? `<div class="ligne2">${c.t('rain_day')}<span style="color:${P.pluie}">${c.fmt(rainToday, 1)}&nbsp;mm</span><span class="ecart t3" style="font-size:13px">${c.wide && num(nRain) ? c.t('rain_month_normal', { v: c.fmt(nRain) }) : c.t('forecast_word')}</span></div>` +
      recordRuler(c, w, rainToday, rainRec.value, c.t('record_on', { v: `${c.fmt(rainRec.value, 1)}&nbsp;mm`, d: recordDay(c, rainRec.date, w < 260) }), P.pluie)
    : '');
  const sw = c.data?.station_wind;
  const measured = sw && num(sw.wind_gust_kmh) ? sw.wind_gust_kmh : null;
  const gustBlock = (w) => (num(record) || num(forecast) ? title(c, 'vent', c.t('gusts_kmh'), num(forecast) ? c.t('forecast_src', { src: fcSrc }) : '') + gustRuler(c, w, forecast, measured, record, N.records?.gust_ms?.date) : '');
  let windBlock = '';
  if (sw && num(sw.wind_speed_kmh)) {
    const age = num(sw.measured_utc) ? Math.max(0, Math.round((c.now - sw.measured_utc) / 60)) : null;
    const dir = num(sw.wind_from_deg) ? TEXT[c.lang].dir_from[c.sector(sw.wind_from_deg)] : '';
    windBlock = title(c, 'vent', c.t('measured_wind'), num(age) ? c.t('ago', { n: age }) : '') +
      `<div style="display:flex;align-items:center;gap:8px;font-size:16px">${num(sw.wind_from_deg) ? arrow(18, sw.wind_from_deg, P.vent) : ''}<span><b style="color:${P.vent}">${c.fmt(sw.wind_speed_kmh)}</b>&nbsp;km/h${num(sw.wind_gust_kmh) ? ` · ${c.t('gusts')} <b style="color:${P.vent}">${c.fmt(sw.wind_gust_kmh)}</b>` : ''}${dir ? ` · ${dir}` : ''}</span></div>` +
      (sw.name ? `<div class="t3" style="font-size:13px;margin-top:4px">${c.t('station', { n: esc(titleCase(sw.name)) })}</div>` : '');
  }
  const since = [hot, cold].map((r) => (typeof r?.since === 'string' ? r.since.slice(0, 4) : '')).find((y) => /^\d{4}$/.test(y));
  const credit = `<div class="pied">${since ? c.t('normal_foot_since', { y: since }) : c.t('normal_foot')}</div>`;
  const parts = (...xs) => xs.filter(Boolean).join(sep());
  const past = yesterdayBlock(c, c.wide ? Math.floor((c.W - 28) / 2) : c.W);
  if (c.wide) {
    const half = Math.floor((c.W - 28) / 2);
    return `<div class="grille" style="grid-template-columns:minmax(0,1fr) minmax(0,1fr);align-items:start"><div>${parts(answer, thermoBlock(half, 430))}</div><div>${parts(rainBlock(half), gustBlock(half), windBlock, past)}</div></div>${credit}`;
  }
  // On a phone the gusts and the measured wind leave their room to the thermometer, as on the sketch (a gust near its record
  // is still said by the answer). The thermometer is shorter when the answer takes more lines.
  // What the station measured yesterday goes under the rain, the thermometer shorter by its height. Measured too tall by the card
  // (`c.squeeze`, see `_render`: a narrower card wraps the answer and the credit on more lines), it is shorter again.
  const h = Math.max(90, (lines.length + (mostly ? 1 : 0) > 2 ? 270 : 310) - (past ? (c.W < 320 ? 140 : c.W < 360 ? 130 : 90) : 0) - (c.squeeze || 0));
  return parts(answer, thermoBlock(c.W, h), rainBlock(c.W), past) + credit;
}
// "1er nov. 2020" (French), "Nov 1, 2020" (English) of a date of the sheet; its year only when `short`. A year alone (a record of
// the whole year) stays a year.
function recordDay(c, iso, short) {
  if (typeof iso !== 'string') return '';
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!m) return /^\d{4}$/.test(iso) ? iso : '';
  if (short) return m[1];
  const s = new Intl.DateTimeFormat(c.lang, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])));
  return c.lang === 'fr' && +m[3] === 1 ? s.replace(/^1 /, '1er ') : s;
}
// The thermometer of the month: a tube from below the cold record to above the heat record (a scale on its left), the normals as
// a grey band, the day as a bar from its minimum to its maximum, and on its right a name for each mark, pushed apart when two
// are close (a short line joins a name to its mark). On a narrow card the date of a record goes on a line of its own.
function monthThermometer(c, w, h, m) {
  const P = c.P, fs = c.wide ? 13 : 12;
  const all = [m.dMax, m.dMin, m.nMax, m.nMin, m.hot?.value, m.cold?.value].filter(num);
  const lo = Math.floor(Math.min(...all) - 2), hi = Math.ceil(Math.max(...all) + 2);
  const top = 8, bot = h - 8, Y = (v) => bot - ((v - lo) / (hi - lo)) * (bot - top), x = 44, id = `m${Math.random().toString(36).slice(2, 8)}`;
  const step = hi - lo > 45 ? 10 : 5;
  let s = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><defs>` +
    `<linearGradient id="${id}" x1="0" y1="1" x2="0" y2="0">${tempRamp(P, lo, hi)}</linearGradient>` +
    (num(m.dMax) && num(m.dMin) ? `<linearGradient id="${id}d" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="${tempColour(P, m.dMin)}"/><stop offset="1" stop-color="${tempColour(P, m.dMax)}"/></linearGradient>` : '') + '</defs>';
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
    s += `<text x="${x - 14}" y="${r1(Y(v) + 4)}" font-size="11" fill="${v === 0 ? tempColour(P, 0) : P.t4}"${v === 0 ? ' font-weight="700"' : ''} text-anchor="end">${c.fmt(v)}°</text>`;
  }
  s += `<rect x="${x - 7}" y="${top}" width="14" height="${bot - top}" rx="7" fill="url(#${id})" opacity=".35"/>`;
  if (num(m.nMax) && num(m.nMin)) s += `<rect x="${x - 7}" y="${r1(Y(m.nMax))}" width="14" height="${r1(Math.max(2, Y(m.nMin) - Y(m.nMax)))}" rx="3" fill="${P.t3}" opacity=".55"/>`;
  if (num(m.dMax) && num(m.dMin)) s += `<rect x="${x - 5}" y="${r1(Y(m.dMax))}" width="10" height="${r1(Math.max(4, Y(m.dMin) - Y(m.dMax)))}" rx="5" fill="url(#${id}d)"/>`;
  else for (const v of [m.dMax, m.dMin].filter(num)) s += `<circle cx="${x}" cy="${r1(Y(v))}" r="6" fill="${tempColour(P, v)}" stroke="var(--vc-carte)" stroke-width="2"/>`;
  const deg = (v) => `<tspan font-weight="700" fill="${tempColour(P, v, 1)}">${c.fmt(v, 1)}°</tspan>`;
  const signed = (d) => `${d >= 0 ? '+' : '\u2212'}${c.fmt(Math.abs(d), 1)}°`;
  const marks = [];
  if (m.hot) marks.push({ v: m.hot.value, colour: tempColour(P, m.hot.value), text: `${deg(m.hot.value)} ${c.t('heat_record_lbl')}`, date: recordDay(c, m.hot.date, false) });
  if (num(m.dMax)) marks.push({ v: m.dMax, colour: P.texte, text: `${deg(m.dMax)} ${c.t('day_max_lbl')}${num(m.nMax) ? ` · ${signed(m.dMax - m.nMax)}` : ''}` });
  if (num(m.nMax)) marks.push({ v: m.nMax, colour: P.t3, text: `${c.fmt(m.nMax, 1)}° ${c.t('normal_max_lbl')}` });
  if (num(m.dMin)) marks.push({ v: m.dMin, colour: P.texte, text: `${deg(m.dMin)} ${c.t('day_min_lbl')}${num(m.nMin) ? ` · ${signed(m.dMin - m.nMin)}` : ''}` });
  if (num(m.nMin)) marks.push({ v: m.nMin, colour: P.t3, text: `${c.fmt(m.nMin, 1)}° ${c.t('normal_min_lbl')}` });
  if (m.cold) marks.push({ v: m.cold.value, colour: tempColour(P, m.cold.value), text: `${deg(m.cold.value)} ${c.t('cold_record_lbl')}`, date: recordDay(c, m.cold.date, false) });
  for (const k of marks) k.plain = k.text.replace(/<[^>]+>/g, '');
  // From the top down, each name at least a line below the one above; then up from the bottom, so that none leaves the picture.
  marks.sort((a, b) => b.v - a.v);
  const gap = fs + 4, two = (k) => !!k.date && x + 30 + (k.plain.length + k.date.length + 3) * fs * 0.56 > w, tall = (k) => (two(k) ? gap - 2 : 0);
  let below = -Infinity;
  for (const k of marks) { k.y = Math.max(Y(k.v), below + gap); below = k.y + tall(k); }
  let floor = h - 4 - fs / 3;
  for (let i = marks.length - 1; i >= 0; i--) {
    const k = marks[i];
    if (k.y + tall(k) > floor) k.y = floor - tall(k);
    floor = k.y - gap;
  }
  const tx = x + 30;
  for (const k of marks) {
    s += `<path d="M${x + 10} ${r1(Y(k.v))} H${x + 18} L${tx - 4} ${r1(k.y)}" fill="none" stroke="${k.colour}" stroke-width="1.6"/>`;
    s += `<text x="${tx}" y="${r1(k.y + fs / 3)}" font-size="${fs}" fill="${k.colour}">${k.text}${k.date && !two(k) ? ` · ${k.date}` : ''}</text>`;
    if (two(k)) s += `<text x="${tx}" y="${r1(k.y + fs / 3 + gap - 2)}" font-size="${fs - 1}" fill="${P.t3}">${k.date}</text>`;
  }
  return s + '</svg>';
}
// A bar from 0 to a value of the day, the record of the month as a tick, and its label under the bar on the right.
function recordRuler(c, w, value, record, label, colour) {
  const P = c.P, top = Math.max(record, value) * 1.08, X = (v) => 6 + (Math.max(0, v) / top) * (w - 12);
  return `<svg width="${w}" height="44" viewBox="0 0 ${w} 44" aria-hidden="true"><rect x="6" y="14" width="${w - 12}" height="8" rx="4" fill="${P.filet}"/>` +
    `<rect x="6" y="14" width="${r1(Math.max(8, X(value) - 6))}" height="8" rx="4" fill="${colour}"/>` +
    `<line x1="${r1(X(record))}" y1="7" x2="${r1(X(record))}" y2="29" stroke="${P.t2}" stroke-width="3" stroke-linecap="round"/>` +
    `<text x="${w - 2}" y="42" font-size="12" fill="${P.t3}" text-anchor="end" font-weight="700">${label}</text></svg>`;
}
// What the nearest Météo-France station measured yesterday (`climate_recent`, sketch A of the station readings, 2026-11-29): its
// lowest and highest, its rain and its mean wind in a line, and the normals of the month at that station. Yesterday is published
// from 11:30 UTC: until then the day before yesterday, said as such; an older day is not shown. A measure Météo-France marks as
// under verification is left out by the API (null) and named: a line says some are not shown.
function yesterdayBlock(c, w) {
  const R = c.data?.climate_recent, P = c.P, days = Array.isArray(R?.days) ? R.days : [];
  if (R?.status !== 'available' || !days.length) return '';
  const d = days[days.length - 1], ago = d?.date === c.dayKey(c.now - 86400) ? 1 : d?.date === c.dayKey(c.now - 2 * 86400) ? 2 : 0;
  if (!ago || !(num(d.tmin_c) || num(d.tmax_c))) return '';
  const name = stationPlace(R.station?.name), word = c.t(ago === 1 ? 'st_yesterday' : 'st_ago2');
  const temp = (v) => `<span style="color:${tempColour(P, v)}">${c.fmt(v)}°</span>`;
  const said = [num(d.rain_mm) ? (d.rain_mm >= 0.1 ? c.t('st_rain', { mm: mmText(c, d.rain_mm) }) : c.t('st_dry')) : '',
    num(d.wind_mean_ms) ? c.t('st_wind', { v: c.fmt(d.wind_mean_ms * 3.6) }) : ''].filter(Boolean).join(' · ');
  const N = R.normals_month, normal = num(N?.tmin_mean_c) && num(N?.tmax_mean_c) && num(N?.month)
    ? c.t('st_normal', { month: c.monthName(N.month), a: c.fmt(N.tmin_mean_c), b: c.fmt(N.tmax_mean_c) }) : '';
  const notes = [normal, Array.isArray(d.doubtful) && d.doubtful.length ? c.t('st_doubtful') : ''].filter(Boolean).join(' ');
  // In a narrow column the distance of the station is left out, so that its name keeps to one line; and where the card measures
  // it cut beside a longer title (`c.stationLess`, see `_render`: "station 6.4 km away" in English at 390 px, 2026-12-19).
  return title(c, 'thermo', name ? c.t('st_day_at', { d: word, n: esc(name) }) : word, num(R.station?.distance_km) && w >= 330 && !c.stationLess ? c.t('station_at', { km: c.fmt(R.station.distance_km, 1) }) : '') +
    `<div class="hier"><b>${loHi(c, d.tmin_c, d.tmax_c, temp)}</b>${said ? `<span>${said}</span>` : ''}</div>` +
    (notes ? `<div class="t3" style="font-size:13px;margin-top:4px">${notes}</div>` : '');
}
// The low and the high of a day, "3° / 12°", each by `say`; one alone with its word ("max 12°"), as a dash said nothing.
function loHi(c, lo, hi, say) {
  if (num(lo) && num(hi)) return `${say(lo)} / ${say(hi)}`;
  return num(lo) ? c.t('lo_v', { v: say(lo) }) : num(hi) ? c.t('hi_v', { v: say(hi) }) : '';
}
// The name of a Météo-France station as its files write it ("HOUCHES (LES) (74)") said as a place: "Les Houches" (the casing of
// mfStationName, without the department and with the article first).
const stationPlace = (s) => {
  if (typeof s !== 'string' || !s.trim()) return '';
  const bare = s.trim().replace(/\s*\((\d{2,3}|2[AB])\)$/i, ''), m = bare.match(/^(.*?)\s*\((LE|LA|LES|L')\)$/i);
  return mfStationName(m ? `${m[2]}${m[2].endsWith("'") ? '' : ' '}${m[1]}` : bare);
};
const titleCase = (s) => String(s).toLowerCase().replace(/(^|[\s-])(\p{L})/gu, (m, a, b) => a + b.toUpperCase());
function gustRuler(c, w, forecast, measured, record, recordDate) {
  const P = c.P, fs = 12, top = Math.max(60, ...[forecast, measured, record].filter(num)) * 1.1, X = (v) => 6 + (v / top) * (w - 12), id = `q${Math.random().toString(36).slice(2, 8)}`;
  let s = `<svg width="${w}" height="50" viewBox="0 0 ${w} 50" aria-hidden="true"><defs><linearGradient id="${id}"><stop offset="0" stop-color="${P.filet}"/><stop offset="1" stop-color="${P.vent}"/></linearGradient></defs>` +
    `<rect x="6" y="22" width="${w - 12}" height="8" rx="4" fill="url(#${id})" opacity=".6"/>`;
  if (num(record)) {
    const year = typeof recordDate === 'string' ? recordDate.slice(0, 4) : '';
    s += `<line x1="${r1(X(record))}" y1="15" x2="${r1(X(record))}" y2="37" stroke="${P.t2}" stroke-width="3" stroke-linecap="round"/>` +
      `<text x="${w - 2}" y="49" font-size="${fs}" fill="${P.t3}" text-anchor="end" font-weight="700">${c.t('record_lbl', { v: c.fmt(record), y: year })}</text>`;
  }
  if (num(measured)) s += `<circle cx="${r1(X(measured))}" cy="26" r="6" fill="${P.t2}" stroke="var(--vc-carte)" stroke-width="3"/><text x="${r1(clamp(X(measured), 40, w - 150))}" y="49" font-size="${fs}" fill="${P.t2}" text-anchor="middle" font-weight="700">${c.t('measured_lbl', { v: c.fmt(measured) })}</text>`;
  if (num(forecast)) s += `<circle cx="${r1(X(forecast))}" cy="26" r="8" fill="${P.vent}" stroke="var(--vc-carte)" stroke-width="3"/><text x="${r1(clamp(X(forecast), 70, w - 4))}" y="11" font-size="${fs + 1}" fill="${P.texte}" text-anchor="end" font-weight="700">${c.t('forecast_lbl', { v: c.fmt(forecast) })}</text>`;
  return s + '</svg>';
}

// --------------------------------------------------------------------------------------------------------------- mountain
// The Mountain page (sketch "Montagne · sous-menu des stations" of 2026-11-27, without the tiles of SkiRadar nor the "open"
// pill, which Vigie does not have): the stations chosen in the editor, each read at its top and at its base and with its
// avalanche bulletin (WebSocket command `vigie/card/mountain`). Snow or rain is told by the temperature of the hour (snow at
// 1 °C or below, or with a snow code up to 3 °C): an estimate, and the legend says so.
const MAX_STATIONS = 6;
const AREA_AUTO = 'auto';  // the editor's "ski area" left to the integration: the one of the same name, or the one of the position
const MIN_ALTITUDE_M = -500;
const MAX_ALTITUDE_M = 9000;
const SNOW_CODES = new Set([71, 73, 75, 77, 85, 86]);
const FRESH_CM = 0.5;  // the fresh snow a day shows: what rounds to 1 cm
const ASPECTS = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
const altitude = (v) => num(v) && v >= MIN_ALTITUDE_M && v <= MAX_ALTITUDE_M;

// The stations of the configuration that can be read: a position, at most MAX_STATIONS. An altitude not typed (or out of bounds)
// is the one of the station's ski area, which the integration finds: `ski_area`, chosen in the editor, else the area of the same
// name, else the one the position stands in; its highest lift end is the top, its lowest the base. Without an area the base is
// the altitude of the model's cell, and without a top the page says how to give one.
const shortText = (v) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, 80) : null);
function stationsOf(config) {
  const list = Array.isArray(config?.stations) ? config.stations : [];
  const st = list.filter((s) => s && num(s.latitude) && num(s.longitude) && Math.abs(s.latitude) <= 90 && Math.abs(s.longitude) <= 180)
    .slice(0, MAX_STATIONS)
    .map((s) => ({ name: shortText(s.name), latitude: s.latitude, longitude: s.longitude, ski_area: shortText(s.ski_area),
      top_m: altitude(s.top_m) ? Math.round(s.top_m) : null, base_m: altitude(s.base_m) ? Math.round(s.base_m) : null }));
  // Last, the ski area a sheet of the Map page opened, until another page is chosen (`_tempStation`), when no station is it.
  const temp = config?._tempStation;
  if (temp && num(temp.latitude) && num(temp.longitude) && !st.some((s) => s.ski_area && s.ski_area === temp.ski_area)) {
    st.push({ name: shortText(temp.name), latitude: temp.latitude, longitude: temp.longitude, ski_area: shortText(temp.ski_area), top_m: null, base_m: null });
  }
  return st;
}
// What the integration needs to find the altitudes of a station: those typed, and, when one is missing, its area and its name.
function stationAsk(s) {
  const ask = { lat: s.latitude, lon: s.longitude };
  if (s.top_m !== null) ask.top_m = s.top_m;
  if (s.base_m !== null) ask.base_m = s.base_m;
  if (s.top_m === null || s.base_m === null) {
    if (s.ski_area) ask.ski_area = s.ski_area;
    if (s.name) ask.name = s.name;
  }
  return ask;
}
const stationKey = (config, s) => { const a = stationAsk(s); return `m|${config?.entry_id || ''}|${s.latitude.toFixed(4)},${s.longitude.toFixed(4)}|${a.base_m ?? ''}|${a.top_m ?? ''}|${a.ski_area ?? ''}|${a.name ?? ''}`; };
const stationName = (c, s, i) => s.name || c.t('station_n', { n: i + 1 });
// The station with the altitudes of the answer where none was typed, and the ski area they come from (null when both were typed).
function stationRead(S, M) {
  const top = S.top_m ?? (altitude(M?.top_m) ? Math.round(M.top_m) : null), base = S.base_m ?? (altitude(M?.base_m) ? Math.round(M.base_m) : null);
  const area = M?.area && typeof M.area.name === 'string' && (S.top_m === null || S.base_m === null) ? M.area : null;
  return { ...S, top_m: top, base_m: base, area, name: S.name || (area ? area.name : null) };
}

const snowAt = (h) => (num(h.temp_c) ? h.temp_c <= 1 || (SNOW_CODES.has(h.weather_code) && h.temp_c <= 3) : SNOW_CODES.has(h.weather_code));
function hoursFrom(c, pt) {
  const from = c.now - (c.now % 3600);
  return (Array.isArray(pt?.hourly) ? pt.hourly : []).filter((h) => h && num(h.time_utc) && h.time_utc >= from);
}
// "1 600 m" (French) or "1,600 m".
const metres = (c, v) => `${String(Math.round(v)).replace(/\B(?=(\d{3})+(?!\d))/g, c.lang === 'fr' ? '&nbsp;' : ',')}&nbsp;m`;
// An altitude bound of the bulletins: metres (a number or a string of digits) or the treeline.
function boundText(c, b) {
  if (b === 'treeline') return c.t('aval_treeline');
  const v = typeof b === 'string' && /^\d+$/.test(b) ? Number(b) : b;
  return num(v) ? metres(c, v) : null;
}
// "aujourd'hui", "demain", or the day in full ("mardi"), for the sentences of the page.
function dayLong(c, ts) {
  const d = Math.round((Date.parse(`${c.dayKey(ts)}T00:00:00Z`) - Date.parse(`${c.dayKey(c.now)}T00:00:00Z`)) / 86400000);
  if (d === 0) return c.t('today_word');
  if (d === 1) return c.t('tomorrow');
  const s = new Intl.DateTimeFormat(c.lang, { weekday: 'long', timeZone: 'UTC' }).format(new Date(`${c.dayKey(ts)}T12:00:00Z`));
  return c.lang === 'fr' ? s : cap(s);
}
const dayTs = (c, iso) => Date.parse(`${iso}T12:00:00Z`) / 1000 - c.offset;

// The sentence under the name: the next rain or snow of the 24 hours at the top, down to the base or not, then the next fine day.
function mountainSentence(c, top, base) {
  const parts = [], hours = hoursFrom(c, top).slice(0, 24);
  const wet = hours.find((h) => num(h.precipitation_mm) && h.precipitation_mm >= 0.2);
  if (hours.length >= 12) {
    if (wet) {
      const when = wet.time_utc <= c.now ? c.t('mtn_now') : c.t('mtn_from', { t: dayWord(c, wet.time_utc, true) });
      const low = hoursFrom(c, base).find((h) => h.time_utc === wet.time_utc && num(h.temp_c));
      const key = snowAt(wet) ? (!low ? 'mtn_snow' : snowAt(low) ? 'mtn_snow_down' : 'mtn_snow_top') : low ? 'mtn_rain' : 'mtn_rain_only';
      parts.push(c.t(key, { w: when }));
    } else parts.push(c.t('mtn_dry'));
  }
  const today = c.dayKey(c.now);
  const days = (Array.isArray(top?.daily) ? top.daily : []).filter((d) => d && typeof d.date === 'string' && d.date >= today).slice(0, 7);
  const fine = days.find((d, i) => num(d.code) && d.code <= 1 && (i > 0 || !wet));
  if (fine) parts.push(c.t('mtn_fine', { d: dayLong(c, dayTs(c, fine.date)) }));
  return parts.length ? cap(parts.join(' · ')) : '';
}

// The freezing level of an hour, against the two temperatures the page shows (the study of 2026-12-21, ADR 0103 of the API): a
// level above an altitude where the air is below 0 °C, or under one where it is above, contradicts them and is not drawn. What
// the temperatures say is drawn instead, and said under the table: 0 °C under the foot (both below 0 °C), above the top (both
// above), or between them, placed by Vigie on a straight line between the two temperatures (`derived`); with one temperature only,
// under or above its altitude. { kind: 'model' | 'derived', m } or { kind: 'below' | 'above', at: 'base' | 'top', m: the altitude
// of that end }; null without a level.
function isoOfHour(top, base, S) {
  const iso = top?.freezing_level_m;
  if (!num(iso)) return null;
  const tt = num(S.top_m) && num(top.temp_c) ? top.temp_c : null, tb = num(S.base_m) && num(base?.temp_c) ? base.temp_c : null;
  // An inversion (below 0 °C at the foot, above it at the top): the air does not cool going up, so the rule below, which supposes it
  // does, says nothing, and no level is placed between the two temperatures. The model's level stays, and the page says why.
  if (tt !== null && tb !== null && tb < 0 && tt > 0) return { kind: 'model', m: iso, inversion: true };
  const wrong = (t, m) => t !== null && ((t < 0 && iso > m) || (t > 0 && iso < m));
  if (!wrong(tt, S.top_m) && !wrong(tb, S.base_m)) return { kind: 'model', m: iso };
  if (tt !== null && tb !== null) {
    if (tt < 0 && tb < 0) return { kind: 'below', at: 'base', m: S.base_m };
    if (tt > 0 && tb > 0) return { kind: 'above', at: 'top', m: S.top_m };
    if (S.top_m > S.base_m) return { kind: 'derived', m: S.base_m + ((S.top_m - S.base_m) * tb) / (tb - tt) };
  }
  const [t, at, m] = tb !== null && tb !== 0 ? [tb, 'base', S.base_m] : [tt, 'top', S.top_m];
  return { kind: t < 0 ? 'below' : 'above', at, m };
}
const isoBeyond = (g) => g.kind === 'below' || g.kind === 'above';
// The figure a level is written with: Vigie's to the nearest 50 m, half up (two temperatures and a straight line do not give the
// metre: 1 455 is written 1 450, 1 475 is written 1 500), the others to the metre.
const isoFigure = (g) => (g.kind === 'derived' ? Math.floor(g.m / 50 + 0.5) * 50 : Math.round(g.m));
// A level of the table: the model's, Vigie's (after an approximately-equal sign) or the end it is beyond (< the foot, > the top).
const isoCell = (c, g, S) => (g ? toned(c, `${{ derived: '\u2248', below: '&lt;', above: '&gt;' }[g.kind] || ''}${isoFigure(g)}`, 'iso0',
  g.kind === 'below' ? g.m - 1 : g.kind === 'above' ? g.m + 1 : g.m, S) : null);
// The words under the table of the Area tab, when the level of an hour was not the model's: what replaced it, and why.
function isoNote(c, isos) {
  const kinds = new Set(isos.filter(Boolean).map((g) => (isoBeyond(g) ? `${g.kind}_${g.at}` : g.kind)));
  const marks = [['below_base', '\u25BC', '&lt;'], ['below_top', '\u25BC', '&lt;'], ['above_base', '\u25B2', '&gt;'], ['above_top', '\u25B2', '&gt;']]
    .filter(([k]) => kinds.has(k)).map(([k, glyph, sign]) => `${glyph} ${c.t(`iso_${k}`)} (${sign})`);
  const notes = [kinds.has('derived') ? c.t('iso_note_derived') : '', marks.length ? c.t('iso_note_marks', { m: marks.join(', ') }) : '',
    isos.some((g) => g?.inversion) ? c.t('iso_note_inversion') : ''].filter(Boolean);
  return notes.length ? `<div class="note" style="margin-top:2px">${notes.join(' ')}</div>` : '';
}

// The three tiles: the avalanche danger, the freezing level now and where it goes, the next fresh snow at the top.
function mountainTiles(c, M, S, narrowAsked = false) {
  const P = c.P, top = M.top, tiles = [];
  const A = M.avalanches, l = A?.status === 'active' && num(A.max_danger_level) ? A.max_danger_level : null;
  if (A) {
    const col = l ? P[avalancheTone(l)] : P.t3;
    tiles.push(`<div class="mt mtav">${l ? `<span class="sq" style="background:${col};color:${P.sur};border-color:${col}">${l}</span>` : ''}` +
      `<div class="mtt"><span class="k">${c.t('aval')}</span><b class="v" style="color:${col}">${l ? c.t('aval_word')[l] : c.t(A.status === 'confirmed_none' ? 'aval_no_bulletin' : 'aval_not_covered')}</b></div></div>`);
  }
  // The level of each hour checked against the temperatures of the top and of the base (`isoOfHour`).
  const byTs = new Map(hoursFrom(c, M.base).map((h) => [h.time_utc, h]));
  const iso = hoursFrom(c, top).slice(0, MOUNTAIN_HOURS).map((h) => ({ t: h.time_utc, g: isoOfHour(h, byTs.get(h.time_utc), S) })).filter((x) => x.g);
  if (iso.length) {
    const g = iso[0].g;
    let v, det, col;
    if (isoBeyond(g)) {
      // Beyond the foot or the top: that end, and what the temperatures say.
      v = `${g.kind === 'below' ? '&lt;' : '&gt;'}&nbsp;${metres(c, g.m)}`;
      det = c.t('iso_said', { w: c.t(`iso_${g.kind}_${g.at}`) });
      col = g.kind === 'below' ? (g.at === 'base' ? P.ramp[0] : P.ramp[1]) : g.at === 'top' ? P.jaune : P.ramp[1];
    } else {
      // Where it goes, from the model's levels the temperatures agree with alone, in the 72 hours of the Area tab: never a level Vigie
      // placed, nor an end a level is beyond. Vigie's level now: what it is, as the note of the Area tab says it, and no extreme.
      const line = iso.filter((x) => x.g.kind === 'model'), now = g.m;
      if (g.kind === 'derived' || !line.length) det = c.t('iso_vigie');
      else {
        const hi = line.reduce((a, x) => (x.g.m > a.g.m ? x : a), line[0]), lo = line.reduce((a, x) => (x.g.m < a.g.m ? x : a), line[0]);
        const up = hi.g.m - now, down = now - lo.g.m;
        det = up >= 100 && up >= down ? c.t('iso_up', { v: metres(c, hi.g.m), d: dayLong(c, hi.t) })
          : down >= 100 ? c.t('iso_down', { v: metres(c, lo.g.m), d: dayLong(c, lo.t) }) : c.t('iso_steady');
      }
      v = `${g.kind === 'derived' ? '\u2248&nbsp;' : ''}${metres(c, isoFigure(g))}`;
      // Its colour against the station: below the base, between, above the top (rain likely up there).
      col = num(S.base_m) && now <= S.base_m ? P.ramp[0] : now >= S.top_m ? P.jaune : P.ramp[1];
    }
    tiles.push(`<div class="mt"><span class="k">${c.t('iso0')}</span><b class="v" style="color:${col}">${v}</b><span class="d">${det}</span></div>`);
  }
  const today = c.dayKey(c.now);
  // The days of the page (seven), with the threshold of their pills: a day 11 days ahead would be named like this week's.
  const days = (Array.isArray(top?.daily) ? top.daily : []).filter((d) => d && typeof d.date === 'string' && d.date >= today).slice(0, 7).filter((d) => num(d.snowfall_cm));
  if (days.length) {
    const next = days.find((d) => d.snowfall_cm >= FRESH_CM);
    const det = next ? [dayLong(c, dayTs(c, next.date)), num(next.rain_probability_pct) ? c.t('chance_p', { p: next.rain_probability_pct }) : ''].filter(Boolean).join(' · ')
      : c.t('snow_none', { n: days.length });
    tiles.push(`<div class="mt"><span class="k">${c.t('fresh_snow')}</span><b class="v" style="color:${next ? P.icon.neige : P.t3}">${next ? c.fmt(next.snowfall_cm) : 0}&nbsp;cm</b><span class="d">${cap(det)}</span></div>`);
  }
  // On a narrow card three tiles cut their words: the avalanches on the whole width, the others under them (also when the
  // card measured a word cut, `narrowAsked`).
  const narrow = !!A && tiles.length >= 2 && ((c.W < 380 && tiles.length === 3) || narrowAsked);
  if (narrow) tiles[0] = tiles[0].replace('class="mt mtav"', 'class="mt mtav" style="grid-column:1 / -1"');
  const cols = narrow ? tiles.length - 1 : tiles.length;
  return tiles.length ? `<div class="mts"${narrow ? ' data-narrow="1"' : ''} style="grid-template-columns:repeat(${cols},minmax(0,1fr))">${tiles.join('')}</div>` : '';
}

// The aspects of the problems on a rose of eight wedges, the north at the top.
function aspectRose(c, on, col, size) {
  const r = size / 2, r0 = r * 0.3, cx = r, cy = r + 12, at = (a, rr) => `${r1(cx + rr * Math.sin(rad(a)))} ${r1(cy - rr * Math.cos(rad(a)))}`;
  let s = `<svg width="${size}" height="${size + 12}" viewBox="0 0 ${size} ${size + 12}" style="flex:none" aria-hidden="true">` +
    `<text x="${cx}" y="9" font-size="10" font-weight="700" fill="${c.P.t3}" text-anchor="middle">${c.t('aspect_names')[0]}</text>`;
  ASPECTS.forEach((a, i) => {
    const a1 = i * 45 - 22.5, a2 = i * 45 + 22.5;
    s += `<path d="M${at(a1, r0)} L${at(a1, r)} A${r} ${r} 0 0 1 ${at(a2, r)} L${at(a2, r0)} A${r1(r0)} ${r1(r0)} 0 0 0 ${at(a1, r0)} Z" fill="${on.has(a) ? col : c.P.creux}" stroke="var(--vc-carte)" stroke-width="1.5"/>`;
  });
  return s + '</svg>';
}
// A band and, when its level changes during the day, which part of the day: "earlier" and "later" of CAAML, said as such, never as
// a morning and an afternoon (Météo-France gives no hour for "limité évoluant en marqué", nor does the standard).
function bandText(c, e, period) {
  const lo = e ? boundText(c, e.lower_bound) : null, hi = e ? boundText(c, e.upper_bound) : null;
  const when = period === 'earlier' ? c.t('aval_earlier') : period === 'later' ? c.t('aval_later') : '';
  return when + (lo && hi ? c.t('aval_between', { a: lo, b: hi }) : lo ? c.t('aval_above', { a: lo }) : hi ? c.t('aval_below', { b: hi }) : c.t('aval_all'));
}
function aspectsText(c, list) {
  const set = ASPECTS.filter((a) => list.includes(a));
  if (set.length === 8) return c.t('aspects_all');
  return c.t('aspects', { l: set.map((a) => c.t('aspect_names')[ASPECTS.indexOf(a)]).join(', ') });
}

// The name of the area of a bulletin, never its code (Euregio gives its code as its name: "AT-07-14-03").
const avalArea = (A) => (typeof A.region_name === 'string' && A.region_name !== A.region_id && !/^[A-Z]{2}(-[0-9A-Z]+)+$/.test(A.region_name) ? A.region_name : null);
// What a bulletin says: its levels by altitude (three at most: the highest kept, shown from the upper bands down and each band in the order of
// its day; the same level earlier and later in a band is that level all day), its problems (two at most) and the aspects they share. Bands
// that stay under the maximum of the bulletin (a level dropped on the way) end with that maximum, so the page never says less than its square.
const PERIOD_ORDER = { earlier: 0, later: 2 };
function avalParts(c, b) {
  const kept = new Map();
  for (const r of (Array.isArray(b.danger_ratings) ? b.danger_ratings : []).filter((x) => x && num(x.level) && x.level >= 1 && x.level <= 5)) {
    const where = bandText(c, r.elevation, null), period = PERIOD_ORDER[r.valid_time_period] ?? 1, had = kept.get(`${r.level}|${where}`);
    if (had) { if (had.period !== period) { had.period = 1; had.text = where; } continue; }
    kept.set(`${r.level}|${where}`, { level: r.level, text: bandText(c, r.elevation, r.valid_time_period), period, up: r.elevation && r.elevation.lower_bound != null ? 0 : r.elevation && r.elevation.upper_bound != null ? 1 : 2 });
  }
  const bands = [...kept.values()].sort((a, b2) => b2.level - a.level).slice(0, 3)
    .sort((a, b2) => a.up - b2.up || a.period - b2.period || b2.level - a.level);
  const top = num(b.max_danger_level) && b.max_danger_level >= 1 && b.max_danger_level <= 5 ? b.max_danger_level : null;
  if (top && bands.length && Math.max(...bands.map((x) => x.level)) < top) bands.push({ level: top, text: c.t('aval_peak'), period: 1, up: 3, peak: true });
  const problems = (Array.isArray(b.avalanche_problems) ? b.avalanche_problems : []).filter((p) => p && typeof p.problem_type === 'string').slice(0, 2);
  const on = new Set(problems.flatMap((p) => (Array.isArray(p.aspects) ? p.aspects : []).map((a) => String(a).toUpperCase())));
  return { bands, problems, on };
}
// The level of the square: the maximum the bulletin gives, never under one of its own bands.
const avalTop = (b, A, bands) => {
  const said = num(b.max_danger_level) ? b.max_danger_level : num(A.max_danger_level) ? A.max_danger_level : null;
  const most = bands.length ? Math.max(...bands.map((x) => x.level)) : null;
  return said != null && most != null ? Math.max(said, most) : said ?? most ?? undefined;
};
const problemName = (c, p) => TEXT[c.lang][`problem_${p.problem_type}`] || p.problem_type.replace(/_/g, ' ');

// The bulletin in force: its levels by altitude, the aspects of its problems on a rose, the problems and what comes next.
function bulletinBlock(c, A, w) {
  if (!A) return '';
  const b = (Array.isArray(A.bulletins) ? A.bulletins : [])[0], issuer = AVALANCHE_ISSUER[b?.source || A.covered_by];
  const area = avalArea(A);
  const head = section(c.t('aval_bulletin'), [issuer, area].filter(Boolean).map(esc).join(' · '));
  if (A.status !== 'active' || !b) {
    const words = A.status === 'outside_coverage' ? c.t('aval_outside') : A.status === 'confirmed_none' ? c.t('aval_none') : c.t('aval_unavailable');
    return `<div class="bloc">${head}<div class="t2" style="font-size:13px">${words}</div></div>`;
  }
  const { bands, problems, on } = avalParts(c, b);
  const level = avalTop(b, A, bands), col = level ? c.P[avalancheTone(level)] : c.P.t3;
  const rows = bands.map((x) => { const k = c.P[avalancheTone(x.level)]; return `<div class="bd" style="background:${alpha(k, 0.16)};border-color:${alpha(k, 0.5)}"><b style="color:${k}">${x.level}</b><span>${x.text}</span></div>`; }).join('');
  const size = w >= 360 ? 78 : 66, three = w >= 520;
  const texts = [];
  for (const p of problems) {
    const name = problemName(c, p);
    const where = [Array.isArray(p.aspects) && p.aspects.length ? aspectsText(c, p.aspects.map((a) => String(a).toUpperCase())) : '', p.elevation && (p.elevation.lower_bound != null || p.elevation.upper_bound != null) ? bandText(c, p.elevation) : ''].filter(Boolean).join(', ');
    texts.push(`<div class="pb"><b>${esc(cap(name))}</b>${where ? `<span>${three ? cap(where) : where}</span>` : ''}</div>`);
  }
  const rose = on.size ? aspectRose(c, on, col, size) : '';
  let s = `<div class="bloc">${head}<div class="bul${three ? ' b3' : ''}">${rows ? `<div class="bds">${rows}</div>` : '<div></div>'}${rose}${three ? `<div>${texts.join('')}</div>` : ''}</div>`;
  if (!three) s += texts.join('');
  const tend = (Array.isArray(b.tendency) ? b.tendency : [])[0];
  const next = tend && ['decreasing', 'steady', 'increasing'].includes(tend.tendency_type) ? c.t('trend', { t: c.t(`trend_${tend.tendency_type}`) })
    : tend && typeof tend.highlights === 'string' && tend.highlights.trim() ? c.t('next_bulletin', { t: esc(tend.highlights.trim()) }) : '';
  const until = isoTs(b.valid_until);
  const lines = [next, until !== null ? c.t('aval_until', { t: dayWord(c, until, true) }) : ''].filter(Boolean);
  if (lines.length) s += `<div class="t2" style="font-size:12px;margin-top:4px">${lines.join(' · ')}</div>`;
  const url = httpUrl(b.bulletin_url) ? b.bulletin_url : null;
  if (url) s += `<div style="height:6px"></div><a class="lien" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${glyph('lien', 15, c.P.t2, 2.2)}${issuer ? c.t('aval_link', { issuer }) : c.t('bulletin_plain')}</a>`;
  return s + '</div>';
}

// The next 24 hours at the top and at the base: the icon of the top, the two temperatures as curves around 0°, and the rain or
// snow of the slot (snow above, rain below when it snows up high and rains down low).
function mountainHours(c, top, base, w) {
  const P = c.P, T = hoursFrom(c, top).filter((h) => num(h.temp_c)), byTs = new Map(hoursFrom(c, base).filter((h) => num(h.temp_c)).map((h) => [h.time_utc, h]));
  const step = w / 24 >= 34 ? 1 : w / 12 >= 26 ? 2 : 3, n = Math.min(Math.floor(T.length / step), 24 / step);
  if (n < 4) return '';
  const list = [];
  for (let i = 0; i < n; i++) {
    const g = T.slice(i * step, (i + 1) * step), gb = g.map((h) => byTs.get(h.time_utc)).filter(Boolean);
    const codes = vals(g, 'weather_code'), code = codes.length ? Math.max(...codes) : null, day = isDayAt(c, g[0], step * 1800);
    const wetT = g.find((h) => num(h.precipitation_mm) && h.precipitation_mm >= 0.1) || g[0], wetB = gb.find((h) => num(h.precipitation_mm) && h.precipitation_mm >= 0.1) || gb[0];
    const mmT = sum(vals(g, 'precipitation_mm')), mmB = gb.length ? sum(vals(gb, 'precipitation_mm')) : null;
    list.push({ ts: g[0].time_utc, kind: atNight(wmoKind(code), day), day, sun: day ? (sunOfHours(g) ?? sunOfCode(code)) : null, t: g[0].temp_c,
      b: gb.length && gb[0].time_utc === g[0].time_utc ? gb[0].temp_c : null, mm: Math.max(mmT, mmB ?? 0), snowT: snowAt(wetT), snowB: wetB ? snowAt(wetB) : null });
  }
  const cw = w / n, hasB = list.filter((x) => num(x.b)).length >= 2, all = [...list.map((x) => x.t), ...list.map((x) => x.b).filter(num), 0];
  let lo = Math.min(...all) - 1, hi = Math.max(...all) + 1;
  if (hi - lo < 8) { const m = (hi + lo) / 2; lo = m - 4; hi = m + 4; }
  const yOf = (t) => 44 + ((hi - t) / (hi - lo)) * 60, H = 176, cTop = P.ramp[0], cBase = P.ramp[2];
  const ptsT = list.map((x, i) => ({ x: cw * (i + 0.5), y: yOf(x.t) })), ptsB = hasB ? list.map((x, i) => (num(x.b) ? { x: cw * (i + 0.5), y: yOf(x.b) } : null)).filter(Boolean) : [];
  const snowC = P.icon.neige, rainC = P.pluie, cap2 = 2.5 * step;
  const legend = `<i class="sw" style="background:${snowC}"></i>${c.t('snow_word')} <i class="sw" style="background:${rainC}"></i>${c.t('rain_word')}`;
  let s = section(c.t('mtn_24h'), legend) + `<div class="cols" style="width:${r1(w)}px;height:${H}px">` + list.map((x, i) => column(c, cw * i, cw, H, glow(P, x.sun, x.day), i === 0, 9)).join('');
  s += cells(n, 2, list.map((x) => icon(P, x.kind, 24)));
  const y0 = yOf(0);
  s += `<svg class="ov" style="top:0" width="${r1(w)}" height="${H}" viewBox="0 0 ${r1(w)} ${H}" aria-hidden="true">` +
    `<line x1="0" x2="${r1(w)}" y1="${r1(y0)}" y2="${r1(y0)}" stroke="${tempColour(P, 0)}" stroke-width="1.3" stroke-dasharray="5 4"/>` +
    `<text x="${r1(w - 2)}" y="${r1(y0 - 3)}" font-size="10" fill="${P.t4}" text-anchor="end">0°</text>` +
    (ptsB.length >= 2 ? `<path d="${smooth(ptsB)}" fill="none" stroke="${cBase}" stroke-width="3" stroke-linecap="round"/>` : '') +
    `<path d="${smooth(ptsT)}" fill="none" stroke="${cTop}" stroke-width="3.5" stroke-linecap="round"/></svg>`;
  // The names of the curves at their start: the higher one above its line, the lower one under it.
  const first = list[0], topHigher = !num(first.b) || first.t >= first.b;
  const label = (txt, col, y, above) => `<span class="lb2 dn" style="left:2px;top:${r1(above ? y - 15 : y + 4)}px;color:${col}">${txt}</span>`;
  s += label(`${c.t('mtn_top')} ${c.fmt(first.t)}°`, cTop, ptsT[0].y, topHigher);
  if (num(first.b)) s += label(`${c.t('mtn_base')} ${c.fmt(first.b)}°`, cBase, yOf(first.b), !topHigher);
  s += cells(n, 112, list.map((x) => {
    const mm = x.mm >= 0.1 ? x.mm : 0, bh = mm ? Math.max(5, Math.sqrt(Math.min(mm, cap2) / cap2) * 34) : 0;
    if (!mm) return '<div class="mb"></div>';
    const upper = x.snowT ? snowC : rainC, lower = x.snowB === null ? upper : x.snowB ? snowC : rainC;
    const bg = upper === lower ? upper : `linear-gradient(to bottom,${upper} 0 50%,${lower} 50% 100%)`;
    return `<div class="mb"><i style="height:${r1(bh)}px;background:${bg}"></i></div>`;
  }));
  s += cells(n, H - 17, list.map((x, i) => `<span class="hr" style="color:${i === 0 ? P.accent : P.t2}">${cw < 36 ? c.hourOnly(x.ts).replace(/:00$/, '') : c.hourOnly(x.ts)}</span>`));
  const wet = list.some((x) => x.mm >= 0.1);
  return `<div class="bloc">${s}</div></div>${wet ? `<div class="note" style="margin-top:2px">${c.t('mtn_phase_note')}</div>` : ''}`;
}

// The days at the top: the icon, the fresh snow, the highest and lowest, the strongest wind (its direction where the hours of the
// answer cover the day).
function mountainDays(c, top, w) {
  const P = c.P, today = c.dayKey(c.now);
  const list = (Array.isArray(top?.daily) ? top.daily : []).filter((d) => d && typeof d.date === 'string' && d.date >= today && num(d.tmax) && num(d.tmin)).slice(0, 7);
  if (list.length < 2) return '';
  const hourly = hoursFrom(c, top), tight = w / list.length < 40, hasSnow = list.some((d) => num(d.snowfall_cm));
  const cellsHtml = list.map((d, i) => {
    const hrs = hourly.filter((h) => c.dayKey(h.time_utc) === d.date);
    const start = Date.parse(`${d.date}T00:00:00Z`) / 1000 - c.offset, need = Math.round((start + 86400 - Math.max(start, c.now - (c.now % 3600))) / 3600);
    const deg = need > 0 && hrs.length >= need - 1 ? windFrom(hrs) : null;
    const snow = !hasSnow ? '' : num(d.snowfall_cm) && d.snowfall_cm >= FRESH_CM ? `<span class="sn" style="background:${P.icon.neige};color:${P.sur}">${c.fmt(d.snowfall_cm)}${tight ? '' : '&nbsp;cm'}</span>` : '<span class="sn"></span>';  // a day without fresh snow: its place kept, no dash
    return `<div class="mj"><b style="color:${i === 0 ? P.accent : P.texte}">${i === 0 ? c.t('today_short') : c.dayName(d.date)}</b>${icon(P, wmoKind(d.code), 28)}${snow}` +
      `<span class="tt"><b style="color:${tempColour(P, d.tmax)}">${c.fmt(d.tmax)}°</b><span style="color:${tempColour(P, d.tmin)}">${c.fmt(d.tmin)}°</span></span>` +
      `<span class="vt2">${num(deg) ? arrow(11, deg, P.vent) : ''}${num(d.wind_max) ? c.fmt(d.wind_max) : ''}</span></div>`;
  }).join('');
  return `<div class="bloc">${section(c.t('mtn_days', { n: list.length }), c.t(hasSnow ? 'mtn_days_legend' : 'mtn_days_legend_nosnow'))}` +
    `<div class="mjs" style="grid-template-columns:repeat(${list.length},minmax(0,1fr))">${cellsHtml}</div></div>`;
}

// The snow on the ground from the top down (ADR 0053): one bar per level of Météo-France's snow model, the base and the top included,
// and the nearest snow station that measured on a row of its own, in blue, at its place among the altitudes.
const snowDepth = (c, cm) => (cm >= 100 ? `${c.fmt(cm / 100, 2)}&nbsp;m` : `${c.fmt(cm)}&nbsp;cm`);
function snowDayWord(c, ts) {
  const d = Math.round((Date.parse(`${c.dayKey(c.now)}T00:00:00Z`) - Date.parse(`${c.dayKey(ts)}T00:00:00Z`)) / 86400000);
  return d === 0 ? c.t('snow_day0') : d === 1 ? c.t('snow_day1') : dateWord(c, new Date(ts * 1000).toISOString());
}
const SNOW_SCALE_CM = 200;  // the full width of a bar of the snow on the ground, unless deeper

// Whether the block of the snow on the ground is drawn: two levels at least, and the day of the model.
const snowShown = (N) => N?.status === 'available' && /^\d{4}-\d{2}-\d{2}$/.test(N.model_date || '') && Array.isArray(N.levels) &&
  N.levels.filter((l) => l && num(l.elevation_m) && num(l.depth_cm)).length >= 2;
function snowBlock(c, N, w) {
  if (!snowShown(N)) return '';
  const L = N.levels.filter((l) => l && num(l.elevation_m) && num(l.depth_cm));
  const P = c.P, S = N.station && num(N.station.elevation_m) && num(N.station.depth_cm) ? N.station : null;
  const rows = L.map((l) => ({ ...l, measured: false }));
  if (S) {
    const at = rows.findIndex((r) => r.elevation_m < S.elevation_m);
    rows.splice(at < 0 ? rows.length : at, 0, { elevation_m: S.elevation_m, depth_cm: S.depth_cm, measured: true });
  }
  const rowH = 26, pad = 10, labW = 66, right = 92, W = Math.max(240, Math.round(w)), H = pad * 2 + rowH * (rows.length - 1);
  // A fixed scale, so that 11 cm looks small and 1.5 m deep (owner's choice, 2026-11-29): 2 m, or the next whole metre above the deepest.
  const max = Math.max(SNOW_SCALE_CM, Math.ceil(Math.max(...rows.map((r) => r.depth_cm)) / 100) * 100), x = (cm) => labW + (cm / max) * (W - labW - right);
  let g = '';
  for (let m = 100; m <= max; m += 100) g += `<line x1="${r1(x(m))}" x2="${r1(x(m))}" y1="${pad - 9}" y2="${H - pad + 9}" stroke="${P.filet}" stroke-width="1" stroke-dasharray="2 3"/>`;
  rows.forEach((r, i) => {
    const y = pad + i * rowH, col = r.measured ? P.pluie : P.icon.neige, words = r.measured ? c.t('snow_measured', { v: snowDepth(c, r.depth_cm) }) : snowDepth(c, r.depth_cm);
    g += `<line x1="${labW}" x2="${W - 4}" y1="${y}" y2="${y}" stroke="${P.filet}" stroke-width="1"/>` +
      `<text x="${labW - 8}" y="${y + 4}" font-size="11" fill="${r.measured ? P.pluie : P.t2}" text-anchor="end">${metres(c, r.elevation_m)}</text>`;
    if (r.depth_cm > 0) {
      g += `<rect x="${labW}" y="${y - 7}" width="${r1(Math.max(3, x(r.depth_cm) - labW))}" height="14" rx="4" fill="${col}"/>` +
        `<text x="${r1(x(r.depth_cm) + 6)}" y="${y + 4}" font-size="12" font-weight="700" fill="${r.measured ? P.pluie : P.texte}">${words}</text>`;
    } else {
      g += r.measured ? `<circle cx="${labW + 6}" cy="${y}" r="5" fill="${P.pluie}"/><text x="${labW + 16}" y="${y + 4}" font-size="12" font-weight="700" fill="${P.pluie}">${words}</text>`
        : `<text x="${labW + 4}" y="${y + 4}" font-size="12" fill="${P.t4}">${c.t('snow_none_here')}</text>`;
    }
  });
  const day = Date.parse(`${N.model_date}T12:00:00Z`) / 1000, when = snowDayWord(c, day);
  const notes = [N.massif?.name ? c.t('snow_note', { m: esc(N.massif.name), d: when }) : c.t('snow_note_any', { d: when }), c.t('snow_note_scale', { s: snowDepth(c, max) })];
  if (L.some((l) => l.interpolated)) notes.push(c.t('snow_note_between'));
  if (S && num(S.observed_utc)) notes.push(c.t('snow_note_station', { w: `${snowDayWord(c, S.observed_utc)} ${c.hm(S.observed_utc)}`, n: esc(S.name), a: metres(c, S.elevation_m) }));
  return `<div class="bloc">${section(c.t('snow_ground'), when)}<div class="mt" style="padding:10px 12px;gap:6px">` +
    `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${c.t('snow_ground')}">${g}</svg>` +
    `<div style="font-size:11px;color:${P.t4};line-height:1.35">${notes.join(' ')}</div></div></div>`;
}

// Who gives the altitudes of a ski area: its lifts and their ground, the IGN's in France; elsewhere OpenStreetMap's lifts and the
// ground of Copernicus; its outline is OpenStreetMap's everywhere.
const areaCredit = (area) => (area ? (area.country === 'FR' ? ['IGN', 'OpenStreetMap'] : ['OpenStreetMap', 'Copernicus']) : []);
// The line under every tab of the page (the licences of its sources ask for it: the Licence Ouverte of Meteo-France's models, of
// its bulletins and of its snow) names the sources of what the page draws, as the Sea and Place pages do: the weather of the top
// and of the base without the air quality their credit also carries (CAMS of Copernicus, read with the weather of a point: not
// drawn here), the bulletin, the snow, then the ground of the area. What of Meteo-France the page draws is said beside its name,
// as on the sketch of 2026-12-19: its models, its bulletin and its snow (the model and the measures of its network). The snow is named
// only under a tab that draws it (`snowDrawn`): the Avalanche tab draws the bulletin, not the snow on the ground.
const AIR_CREDIT = 'Air quality:'; // how the API starts the credit of the air (app/attribution.py, "cams")
const weatherCredit = (text) => (typeof text === 'string' ? text.split(' | ').filter((part) => !part.startsWith(AIR_CREDIT)).join(' | ') : null);
function mountainCredit(c, M, S, snowDrawn) {
  const weather = [weatherCredit(M.top?.weather_attribution), weatherCredit(M.base?.weather_attribution)].filter(Boolean).join(' | ');
  const bulletin = typeof M.avalanches?.attribution === 'string' ? M.avalanches.attribution : '';
  const snow = snowDrawn && typeof M.snow?.attribution === 'string' ? M.snow.attribution : '';
  const names = providers(weather, bulletin, snow);
  const what = [/\bAROME\b/.test(weather) && 'AROME', /\bARPEGE\b/.test(weather) && 'ARPEGE', /Météo-France[^|]*\(BRA\b/.test(bulletin) && 'BRA',
    /Météo-France[^|]*nivolog/.test(snow) && c.t('mtn_credit_snow')].filter(Boolean);
  const named = names.map((n) => (n === 'Météo-France' && what.length ? `${n} (${what.join(', ')})` : n));
  return [...named, ...areaCredit(S.area).filter((n) => !names.includes(n))];
}

// ---- the Area tab: the summary of the bulletin and of the snow, the ribbon of 72 hours under one cursor, and the table of the hours.
// The same grammar as the Sea page (`marineRibbon`): a range laid over the ribbon moves the one cursor, whose hour is in a pill with
// its two arrows, and the table is centred on that hour. Only what the answer gives is drawn: no webcam, no limit between rain and
// snow, no slope angle (nothing serves them), and the precipitation of the hour is not the snow of the hour (no source gives it).
const MOUNTAIN_HOURS = 72;
const MOUNTAIN_TABS = [['domain', 'mtn_tab_domain'], ['avalanche', 'mtn_tab_aval'], ['altitude', 'mtn_tab_alt']];

// The hours of the top, from the hour under way, each with the hour of the base at the same time (joined by UTC, never by position).
function mountainRows(c, M) {
  const byTs = new Map(hoursFrom(c, M.base).map((h) => [h.time_utc, h]));
  const top = hoursFrom(c, M.top).slice(0, MOUNTAIN_HOURS);
  // The ribbon places its hours by their time, the range and the table by their rank: they agree while the hours follow each
  // other, so a gap between two (none served today: 72 hours one after the other, read on 2026-12-19) ends the ribbon there.
  const gap = top.findIndex((h, k) => k > 0 && h.time_utc - top[k - 1].time_utc !== 3600);
  return (gap > 0 ? top.slice(0, gap) : top).map((h) => ({ t: h.time_utc, top: h, base: byTs.get(h.time_utc) || null }));
}
const mountainTime = (c, row) => `${c.dayName(c.dayKey(row.t))} ${c.hourOnly(row.t)}`;

// The levels of the snow on the ground the summary draws (two at least, from the lowest), none when the model gave none.
const summarySnow = (snow) => {
  const L = snow?.status === 'available' && Array.isArray(snow.levels) ? snow.levels.filter((l) => l && num(l.elevation_m) && num(l.depth_cm)).sort((x, y) => x.elevation_m - y.elevation_m) : [];
  return L.length >= 2 ? L : [];
};

// The level of the bulletin and its bands, its problems and its aspects on a rose, then the snow on the ground at the base, at the
// nearest station that measures it and at the top.
function mountainSummary(c, M, S) {
  const P = c.P, A = M.avalanches, b = A?.status === 'active' ? (Array.isArray(A.bulletins) ? A.bulletins : [])[0] : null, snow = M.snow;
  let sq = '', title = '', lines = [], rose = '', col = P.t3;
  if (A && b) {
    const { bands, problems, on } = avalParts(c, b), area = avalArea(A);
    const level = avalTop(b, A, bands);
    col = level ? P[avalancheTone(level)] : P.t3;
    const high = bands.reduce((a, x) => (!a || x.level > a.level ? x : a), null);
    const word = level ? cap(c.t('aval_word')[level]) : '';
    // The band of the maximum in the title when it holds all day; else it stays with the others, with its part of the day.
    const inTitle = high && high.level === level && high.period === 1 && !high.peak;
    title = [area ? esc(area) : '', `${word}${inTitle ? ` ${high.text}` : ''}`.trim()].filter(Boolean).join(' \u00b7 ');
    sq = level ? `<span class="sq" style="background:${col};color:${P.sur};border-color:${col}">${level}</span>` : '';
    const others = bands.filter((x) => !(inTitle && x === high) && !x.peak).map((x) => `${x.level} ${x.text}`);
    const names = problems.map((p) => problemName(c, p));
    const sub = [others.join(', '), names.length ? cap(names.join(', ')) : ''].filter(Boolean).join(' \u00b7 ');
    if (sub) lines.push(sub);
    if (on.size) rose = aspectRose(c, on, col, c.W >= 360 ? 78 : 66);
  } else if (A) {
    title = c.t(A.status === 'outside_coverage' ? 'aval_outside' : A.status === 'confirmed_none' ? 'aval_none' : 'aval_unavailable');
  }
  const L = summarySnow(snow);
  if (L.length) {
    const st = snow.station && num(snow.station.depth_cm) ? snow.station : null;
    const parts = [`${snowDepth(c, L[0].depth_cm)} ${c.t('mtn_base')}`, st ? `<b style="color:${P.pluie}">${snowDepth(c, st.depth_cm)}</b> ${esc(st.name)}` : '', `${snowDepth(c, L[L.length - 1].depth_cm)} ${c.t('mtn_top')}`].filter(Boolean);
    lines.push(c.t('mtn_sum_snow', { p: parts.join(' \u00b7 ') }));
  }
  if (!sq && !title && !lines.length) return '';
  return `<div class="mt mtav mtsum">${sq}<div class="mtt">${title ? `<b class="v" style="color:${col}">${title}</b>` : ''}${lines.map((l) => `<span class="d">${l}</span>`).join('')}</div>${rose}</div>`;
}

// The ribbon: at the top the freezing level of every hour (a line, with the top and the base of the area as dashed lines; the levels
// checked against the temperatures, `isoOfHour`), under it the wind and its gusts, 10 m above the ground of the model's cell (not
// the wind of the summit: the wind does not follow the altitude asked), with the precipitation of the hour in bars, the nights as
// bands, the cursor over all.
function mountainRibbon(c, rows, index, S) {
  const n = rows.length, P = c.P, w = c.W, wide = c.wide, fs = wide ? 12 : 11;
  const a0 = rows[0].t - 1800, span = n * 3600, X = (t) => ((t - a0) / span) * w, bw = (3600 / span) * w;
  const isos = rows.map((r) => isoOfHour(r.top, r.base, S)), iso = isos.map((g) => (g && !isoBeyond(g) ? g.m : null));
  const winds = rows.map((r) => r.top.wind_kmh), gusts = rows.map((r) => r.top.wind_gust_kmh), mm = rows.map((r) => r.top.precipitation_mm);
  const hasIso = isos.filter(Boolean).length >= 6, hasWind = winds.some(num) || gusts.some(num), hasRain = mm.some((v) => num(v) && v >= 0.1);
  const dayH = 15, isoH = hasIso ? (wide ? 110 : 96) : 0, windH = hasWind || hasRain ? (wide ? 92 : 84) : 0, axisH = 14;
  const iTop = dayH, wTop = iTop + isoH, bottom = wTop + windH, H = bottom + axisH;
  const halo = 'stroke="var(--vc-carte)" stroke-width="3" paint-order="stroke"';
  // The words on the left start past the cursor at the first hour, where it stands when the page opens (its line crossed them).
  const lx = X(rows[0].t) + 4;
  // A word centred on x (or started or ended at x). The words are drawn after the lines (`words`, last but the dots of the cursor):
  // their halo keeps them read where the line of the cursor or of now crosses them (the cursor's was drawn over them).
  const word = (t, x, y, size, weight, fill, anchor = 'middle') => `<text x="${r1(x)}" y="${r1(y)}" text-anchor="${anchor}" font-size="${size}" font-weight="${weight}" fill="${fill}" ${halo}>${t}</text>`;
  // About the width of a word of n letters in bold at this size (a little more than Roboto's): what decides where it has room.
  const wide1 = (t, size) => String(t).replace(/&nbsp;/g, ' ').length * size * 0.6;
  let s = '', words = '';
  // Each day from its first hour, its name where its hours leave it room (an evening's last hour or two at the start, a day's
  // first hours at the end: its name crossed the next one's, or went past the ribbon).
  const starts = rows.map((r, i) => (i === 0 || c.local(r.t).getUTCHours() === 0 ? i : -1)).filter((i) => i >= 0);
  starts.forEach((i, k) => {
    const r = rows[i], x = i === 0 ? 0 : X(r.t), at = i === 0 ? lx : x + 3, end = k + 1 < starts.length ? X(rows[starts[k + 1]].t) : w, name = c.dayName(c.dayKey(r.t));
    if (i) s += `<line x1="${r1(x)}" x2="${r1(x)}" y1="0" y2="${bottom}" stroke="${P.filet}"/>`;
    if (end - at >= wide1(name, fs) + 3) words += word(name, at, dayH - 4, fs, 700, c.dayKey(r.t) === c.dayKey(c.now) ? P.accent : P.t2, 'start');
  });
  rows.forEach((r) => { if (r.top.is_day === false) s += `<rect x="${r1(X(r.t - 1800))}" y="${iTop}" width="${r1(bw + 0.4)}" height="${bottom - iTop}" fill="${P.t3}" fill-opacity=".13"/>`; });
  let isoY = null;
  if (hasIso) {
    const marks = [S.top_m, S.base_m].filter(num), vs = [...iso.filter(num), ...marks], lo = Math.min(...vs), hi = Math.max(...vs), top = iTop + 22, bot = wTop - 14;
    const Y = (v) => bot - ((v - lo) / Math.max(hi - lo, 300)) * (bot - top);
    words += word(c.t('mtn_ribbon_iso'), lx, iTop + 12, fs - 1, 700, P.t2, 'start');
    // the hours whose level is beyond the foot or the top by the temperatures: triangles on the outer side of that end's line,
    // pointing out of the area: one for a run of up to 6 hours, then one more for each 6 hours past its first hour
    const beyond = [];
    rows.forEach((r, i) => {
      const g = isos[i];
      if (!g || !isoBeyond(g)) return;
      const run = beyond[beyond.length - 1];
      if (run && run.kind === g.kind && run.at === g.at && r.t - run.t === 3600) run.t = r.t; else beyond.push({ kind: g.kind, at: g.at, m: g.m, t0: r.t, t: r.t });
    });
    const marksOut = beyond.flatMap((b) => {
      const n = Math.floor((b.t - b.t0) / 21600) + 1;
      return Array.from({ length: n }, (_, k) => ({ m: b.m, down: b.kind === 'below', x: n === 1 ? (X(b.t0) + X(b.t)) / 2 : X(b.t0) + ((X(b.t) - X(b.t0)) * k) / (n - 1) }));
    });
    [[S.top_m, 'mtn_line_top', 'end'], [S.base_m, 'mtn_line_base', 'start']].forEach(([m, key, anchor]) => {
      if (!num(m)) return;
      // The base's words above its line, or under it when there they would touch the words of the freezing level or be crossed by
      // the line of the top (an area of 200 m under a freezing level far below: "Pied 1 800 m" stuck under "Iso 0 °C (m)").
      const y = Y(m), said = c.t(key, { m: metres(c, m) }), x0 = anchor === 'end' ? w - 3 - wide1(said, fs - 1) : lx, x1 = x0 + wide1(said, fs - 1);
      let under = anchor === 'start' && (y - 4 - (fs - 1) < iTop + 16 || (num(S.top_m) && y - Y(S.top_m) < fs + 5));
      // Triangles of this end on the side of its words, under them (the last hours of a warm day above the top: three were drawn
      // under "Sommet 2 400 m"): the words go to the other side of the line, if none stand there.
      const hit = (down) => marksOut.some((d) => d.m === m && d.down === down && d.x + 4.5 >= x0 - 2 && d.x - 4.5 <= x1 + 2);
      if (hit(under) && !hit(!under)) under = !under;
      s += `<line x1="0" x2="${w}" y1="${r1(y)}" y2="${r1(y)}" stroke="${P.t3}" stroke-dasharray="4 4"/>`;
      words += word(said, anchor === 'end' ? w - 3 : lx, under ? y + fs : y - 4, fs - 1, 600, P.t2, anchor);
    });
    // runs of hours in a row, the model's level in a full line and Vigie's in a dotted one (the line goes on from one to the other):
    // a gap in the freezing level is a gap in the line
    const runs = [];
    rows.forEach((r, i) => {
      if (!num(iso[i])) return;
      const run = runs[runs.length - 1], p = { x: X(r.t), y: Y(iso[i]) }, kind = isos[i].kind, next = run && r.t - run.t === 3600;
      if (next && run.kind === kind) { run.pts.push(p); run.t = r.t; } else runs.push({ kind, pts: next ? [run.pts[run.pts.length - 1], p] : [p], t: r.t });
    });
    runs.filter((r) => r.pts.length > 1).forEach((r) => {
      s += `<path d="${smooth(r.pts)}" fill="none" stroke="${P.pluie}" ${r.kind === 'model' ? 'stroke-width="2.6"' : 'stroke-width="2.2" stroke-dasharray="2 5"'} stroke-linecap="round"/>`;
    });
    marksOut.forEach(({ m, down, x }) => {
      const y = Y(m) + (down ? 3 : -3), tip = y + (down ? 6 : -6);
      s += `<path d="M${r1(x - 4.5)} ${r1(y)}L${r1(x + 4.5)} ${r1(y)}L${r1(x)} ${r1(tip)}Z" fill="${P.pluie}"/>`;
    });
    s += `<line x1="0" x2="${w}" y1="${wTop}" y2="${wTop}" stroke="${P.filet}"/>`;
    isoY = Y;
  }
  let windY = null;
  if (windH) {
    const top = wTop + 20, bot = bottom - 4, max = Math.max(1, ...winds.filter(num), ...gusts.filter(num));
    windY = (v) => bot - (v / max) * (bot - top);
    words += word(c.t('mtn_ribbon_wind'), lx, wTop + 12, fs - 1, 700, P.t2, 'start');
    // the precipitation of the hour, a bar an hour wide, from the bottom (square root: a drizzle is seen, a downpour does not fill the panel)
    const cap2 = 2.5, room = Math.min(30, bot - top);
    rows.forEach((r, i) => {
      if (!num(mm[i]) || mm[i] < 0.1) return;
      const bh = Math.max(3, Math.sqrt(Math.min(mm[i], cap2) / cap2) * room);
      s += `<rect x="${r1(X(r.t - 1800) + 0.5)}" y="${r1(bottom - 2 - bh)}" width="${r1(Math.max(bw - 1, 1))}" height="${r1(bh)}" rx="1.5" fill="${snowAt(r.top) ? P.icon.neige : P.pluie}" fill-opacity=".85"/>`;
    });
    [[gusts, P.orange, ' stroke-dasharray="3 3" stroke-width="1.6"'], [winds, P.vent, ' stroke-width="2.2"']].forEach(([values, colour, extra]) => {
      let d = '', prev = null;
      rows.forEach((r, i) => {
        if (!num(values[i])) { prev = null; return; }
        d += `${prev !== null && r.t - prev === 3600 ? 'L' : 'M'}${r1(X(r.t))} ${r1(windY(values[i]))}`;
        prev = r.t;
      });
      if (d) s += `<path d="${d}" fill="none" stroke="${colour}"${extra} stroke-linejoin="round"/>`;
    });
  }
  const every = (3600 * 6 / span) * w >= 44 ? 6 : 12;
  // The hours under the ribbon, centred on theirs, and held inside it at its ends ("06:00" went 0.9 px past it at 720 px).
  rows.forEach((r) => {
    if (c.local(r.t).getUTCHours() % every) return;
    const h = c.hourOnly(r.t), half = wide1(h, fs - 1) / 2 + 1;
    words += word(h, clamp(X(r.t), half, w - half), H - 3, fs - 1, 700, P.t3);
  });
  const nowX = c.now >= a0 && c.now <= a0 + span ? X(c.now) : null, cx = X(rows[index].t);
  if (nowX !== null) s += `<line x1="${r1(nowX)}" x2="${r1(nowX)}" y1="${iTop - 2}" y2="${bottom}" stroke="${P.t2}" stroke-width="1.5" stroke-dasharray="2 3"/>`;
  s += `<line x1="${r1(cx)}" x2="${r1(cx)}" y1="0" y2="${bottom}" stroke="${P.accent}" stroke-width="2.2"/>` + words;
  if (isoY && num(iso[index])) s += `<circle cx="${r1(cx)}" cy="${r1(isoY(iso[index]))}" r="5" fill="${P.accent}" stroke="${P.sur}" stroke-width="2"/>`;
  if (windY && num(winds[index])) s += `<circle cx="${r1(cx)}" cy="${r1(windY(winds[index]))}" r="4" fill="${P.vent}" stroke="${P.sur}" stroke-width="2"/>`;
  return `<svg viewBox="0 0 ${r1(w)} ${H}" width="${r1(w)}" height="${H}" role="img" aria-label="${esc(c.t('mtn_ribbon_k'))}">${s}</svg>`;
}
// The ribbon with its pill (the chosen hour and its two arrows, one hour each) and the native range laid over it, as the Sea page's.
function mountainRibbonView(c, rows, index, S) {
  const n = rows.length, time = mountainTime(c, rows[index]), pill = c.wide ? 142 : 132, cx = ((rows[index].t - (rows[0].t - 1800)) / (n * 3600)) * c.W;
  const arrow = (step, glyph, key, off) => `<button type="button" data-mtn-step="${step}" aria-label="${c.t(key)}"${off ? ' disabled' : ''}>${glyph}</button>`;
  const left = clamp(cx - pill / 2, 0, Math.max(0, c.W - pill - NOW_BUTTON));
  return `<div class="mc-cur" style="left:${r1(left)}px;width:${pill}px">${arrow(-1, '\u25C0', 'marine_prev', index === 0)}<output>${time}</output>${arrow(1, '\u25B6', 'marine_next', index === n - 1)}</div>${mountainRibbon(c, rows, index, S)}`;
}
function mountainRibbonBox(c, rows, index, S) {
  const n = rows.length, inset = r1(50 / n), time = mountainTime(c, rows[index]);
  return `<div class="mc-time"><button type="button" class="mc-now" data-mtn-hour="0">${c.t('mp_now')}</button>` +
    `<div class="mc-rv">${mountainRibbonView(c, rows, index, S)}</div>` +
    `<input class="mc-rin" type="range" min="0" max="${n - 1}" step="1" value="${index}" data-mtn-range aria-label="${c.t('marine_time')}" aria-valuetext="${time}" style="left:${inset}%;right:${inset}%;width:auto">` +
    `</div>`;
}

// The table of the hours, centred on the chosen one: the sky at the top, the temperature at the top and at the base, the wind and its
// gusts, the precipitation of the hour at the top (the bars of the ribbon in figures: rain in its blue, snow in the colour of the text,
// as white as its bars in the dark theme, where the pale blue of its bars in the light one is too pale for a figure; 0 under 0.1 mm,
// where the ribbon draws no bar), the freezing level. 8 columns on a wide card, 5 on a phone, stopped at the ends of the 72 hours.
function mountainTable(c, rows, index, S) {
  // Each figure in the colour of its step (`SCALES`); the snow in the colour of the text, as its bar on the ribbon.
  const P = c.P, mmCell = (h) => { const mm = c.fmt(h.precipitation_mm, h.precipitation_mm < 10 ? 1 : 0); return h.precipitation_mm >= 0.1 ? (snowAt(h) ? `<b style="color:${P.texte}">${mm}</b>` : toned(c, mm, 'rain', h.precipitation_mm, null, 'b')) : '0'; }, top = num(S.top_m) ? metres(c, S.top_m) : c.t('mtn_top'), base = num(S.base_m) ? metres(c, S.base_m) : c.t('mtn_base');
  const val = (v) => (num(v) ? c.fmt(v) : null), temp = (v) => (num(v) ? toned(c, `${c.fmt(v)}\u00b0`, 'temp', v, null, 'b') : null);
  const own = (tag, html) => (html.startsWith(`<${tag} `) ? html : `<${tag}>${html}</${tag}>`); // bold, coloured or not
  const lines = [
    [c.t('mtn_row_sky', { a: top }), '', (r) => (num(r.top.weather_code) ? icon(P, atNight(wmoKind(r.top.weather_code), r.top.is_day), 24) : null), 'mc-sky'],
    [top, '\u00b0C', (r) => temp(r.top.temp_c), ''],
    [base, '\u00b0C', (r) => (r.base ? temp(r.base.temp_c) : null), ''],
    [c.t('mtn_row_wind'), c.t('kmh'), (r) => (num(r.top.wind_kmh) ? own('b', toned(c, val(r.top.wind_kmh), 'wind', r.top.wind_kmh, null, 'b')) + (num(r.top.wind_gust_kmh) ? own('i', toned(c, `/${val(r.top.wind_gust_kmh)}`, 'gust', r.top.wind_gust_kmh, null, 'i')) : '') : null), ''],
    [c.t('mtn_row_mm'), 'mm', (r) => (num(r.top.precipitation_mm) ? mmCell(r.top) : null), ''],
    [c.t('iso0'), 'm', (r) => isoCell(c, isoOfHour(r.top, r.base, S), S), ''],
  ].filter(([, , read]) => rows.some((r) => read(r) !== null));
  if (!lines.length) return '';
  const n = Math.min(rows.length, clamp(Math.floor((c.W - 100) / 52), 3, 8)), start = clamp(index - Math.floor(n / 2), 0, Math.max(0, rows.length - n));
  const col = (r, i) => `<button type="button" data-mtn-hour="${i + start}" aria-pressed="${i + start === index}" aria-label="${mountainTime(c, r)}"><b>${c.hourOnly(r.t)}</b>${lines.map(([, , read, cls]) => `<span${cls ? ` class="${cls}"` : ''}>${read(r) ?? ''}</span>`).join('')}</button>`;
  return `<div class="mc-hours mtn-hours" style="grid-template-columns:max-content repeat(${n},minmax(0,1fr))"><div><b>${c.t('marine_time')}</b>${lines.map(([k, u]) => `<span>${k}${u ? ` <small>${u}</small>` : ''}</span>`).join('')}</div>${rows.slice(start, start + n).map(col).join('')}</div>`;
}

// The Mountain page: the stations as chips and three tabs (Area, Avalanche, Altitude), as the Sea page has its own (sketch B of
// 2026-12-19). The tab and the hour of the ribbon are kept while the page stays (`_mtnTab`, `_mtnTime`).
function pageMountain(c) {
  const st = stationsOf(c.config);
  if (!st.length) return '';
  const i = clamp(c.config._station || 0, 0, st.length - 1), M = c.mountain, S = stationRead(st[i], M);
  const chips = st.length > 1 ? `<div class="schs" role="tablist">${st.map((s, j) => `<button role="tab" aria-selected="${j === i}" class="sch${j === i ? ' on' : ''}" data-station="${j}">${esc(stationName(c, j === i ? S : s, j))}</button>`).join('')}</div>` : '';
  const alt = S.top_m === null ? '' : `${num(S.base_m) ? `${metres(c, S.base_m)} \u2013 ` : ''}${metres(c, S.top_m)}`;
  const from = S.area ? `<div class="t3 mts2" style="font-size:12px">${c.t('mtn_heights_of', { n: esc(S.area.name) })}</div>` : '';
  const head = (sentence) => `<div class="mth"><b>${esc(stationName(c, S, i))}</b><span>${alt}</span></div>${from}${sentence ? `<div class="t2 mts2">${sentence}</div>` : ''}`;
  // The answer came without a top: no altitude typed, and no ski area found for the station.
  if (M && !c.mountainError && S.top_m === null && !M.top && !M.base) {
    return `<div class="pile" style="gap:10px">${chips}${head('')}<div class="vide">${c.t(st[i].ski_area ? 'mtn_area_gone' : 'mtn_no_area')}</div></div>`;
  }
  if (!M || M.elevation_ignored || (!M.top && !M.base && !M.avalanches)) {
    const said = M?.elevation_ignored ? c.t('mtn_old') : c.mountainError ? c.t('error') : M ? c.t('error') : c.t('loading');
    return `<div class="pile" style="gap:10px">${chips}${head('')}<div class="vide">${said}</div></div>`;
  }
  // The station's own clock and place (its answer), for the hours, the days and the night.
  const mc = makeContext(c.lang, c.dark, c.width, { ...c.data, point: M.top || M.base }, c.config);
  const top = M.top || null, base = M.base || null;
  const tab = MOUNTAIN_TABS.some(([id]) => id === c.mtnTab) ? c.mtnTab : 'domain';
  // The snow on the ground is drawn in the summary of the Area tab and in the block of the Altitude tab, never in the Avalanche tab.
  const credit = foot(c, mountainCredit(c, M, S, tab === 'domain' ? summarySnow(M.snow).length > 0 : tab === 'altitude' && snowShown(M.snow)));
  const switcher = `<div class="mc-switch mtn-tabs">${MOUNTAIN_TABS.map(([id, key]) => `<button type="button" data-mtn-tab="${id}" aria-pressed="${id === tab}">${c.t(key)}</button>`).join('')}</div>`;
  const headRow = `<div class="mc-head">${chips}${switcher}</div>`;
  const sentence = head(top ? mountainSentence(mc, top, base) : '');
  let body = '';
  if (tab === 'avalanche') {
    body = bulletinBlock(mc, M.avalanches, c.W) || `<div class="vide">${c.t('aval_unavailable')}</div>`;
  } else if (tab === 'altitude') {
    const left = (w) => [mountainTiles(mc, M, S), snowBlock(mc, M.snow, w)].join('');
    c.mountainTilesNarrow = () => mountainTiles(mc, M, S, true);  // drawn again by the card when a word of the tiles is cut
    const right = (w) => (top ? mountainHours(mc, top, base, w) + mountainDays(mc, top, w) : '');
    if (c.wide) {
      const half = Math.floor((c.W - 28) / 2);
      body = `<div class="duo" style="grid-template-columns:${half}px ${half}px;align-items:start;gap:28px"><div class="pile" style="gap:12px">${left(half)}</div><div class="pile" style="gap:12px">${right(half)}</div></div>`;
    } else body = `<div class="pile" style="gap:12px">${left(c.W)}${right(c.W)}</div>`;
  } else {
    const rows = top ? mountainRows(mc, M) : [];
    const summary = mountainSummary(mc, M, S);
    let ribbon = '';
    if (rows.length >= 6) {
      const index = Math.max(0, rows.findIndex((r) => r.t === c.mtnTime));
      // What the events redraw without drawing the page again (a finger moving the range must keep the range in the page).
      c.mountainView = { rows, view: (k) => ({ ribbon: mountainRibbonView(mc, rows, k, S), table: mountainTable(mc, rows, k, S), time: mountainTime(mc, rows[k]) }) };
      ribbon = `<div class="bloc">${section(c.t('mtn_ribbon_t'), c.wide ? c.t('mtn_ribbon_legend') : '')}${mountainRibbonBox(mc, rows, index, S)}</div>` +
        `<div class="mtn-body">${mountainTable(mc, rows, index, S)}</div>${rows.some((r) => num(r.top.precipitation_mm) && r.top.precipitation_mm >= 0.1) ? `<div class="note" style="margin-top:2px">${c.t('mtn_phase_note')}</div>` : ''}` +
        isoNote(mc, rows.map((r) => isoOfHour(r.top, r.base, S)));
    }
    body = `<div class="pile" style="gap:12px">${summary}${ribbon}${!summary && !ribbon ? `<div class="vide">${c.t('error')}</div>` : ''}</div>`;
  }
  return `<div class="pile mtn" style="gap:12px">${headRow}${sentence}${body}</div>${credit}`;
}

// ------------------------------------------------------------------------------------------------------------- Place page
// The Place page (ADR 0057 of the API, sketch D "page Lieu" chosen on 2026-11-29): two views swiped left and right, Water (the
// river station nearest the place that measures a flow, its 48 hours, and the groundwater) then Risks (what Géorisques knows of
// the place). France only: the answers come from `vigie/card/place`.
const RISK_GLYPH = {
  flood: 'goutte', groundwater_flooding: 'goutte', coastal: 'vagues', earthquake: 'onde', ground_movement: 'montagne',
  coastline_retreat: 'vagues', clay_shrink_swell: 'secheresse', avalanche: 'flocon', forest_fire: 'flamme', volcano: 'flamme',
  cyclone: 'vent', radon: 'info',
};
const LEVEL_TONE = { very_low: 'vert', low: 'vert', moderate: 'orange', high: 'rouge', very_high: 'rouge' };
const SEISMIC_TONE = { 1: 'vert', 2: 'vert', 3: 'orange', 4: 'rouge', 5: 'rouge' };
const RADON_TONE = { 1: 'vert', 2: 'jaune', 3: 'orange' };
const SEASON_TONE = { very_low: 'orange', low: 'jaune', normal: 'vert', high: 'pluie', very_high: 'pluieForte' };
// Months of a flow against the median of its month: a rule of the card, not of Hub'Eau (a fifth under or a quarter over).
const FLOW_BELOW = 0.8, FLOW_ABOVE = 1.25;
// A height that moved by 2 cm or more over the 48 hours is rising or falling (the API's own rule for its trend).
const TREND_M = 0.02;

const placeWanted = (config, data) => (config?._pages || []).includes('place') &&
  (data?.normals?.status === 'available' || (typeof data?.point?.weather_provider === 'string' && data.point.weather_provider.startsWith('Météo-France')));
const placeKey = (config) => `p|${config?.entry_id || ''}`;
const placeHasRisks = (r) => r?.status === 'available' && ((r.natural || []).length + (r.technological || []).length) > 0;
const placeHasWater = (w) => w?.status === 'available' && ((w.rivers || []).length > 0 || !!w.groundwater);
// The tabs of the Place page that have something to show, in their order: the Summary, Water & Soil, Risks, Climate, then the
// gases of the sargassum (Martinique) and the next eclipse, which come with the weather. The place of Home Assistant (rivers,
// Géorisques) is France only and not the one of a place chosen in the head of the card (`c.place` is then null).
const lieuPlace = (c) => (c.inFrance && c.placeAvailable !== false ? c.place || null : null);
const lieuHasWater = (c) => placeHasWater(lieuPlace(c)?.water) || !!droughtItem(c, 'vigilance') || !!soilItem(c, true);
const OF_WATER = ['drought', 'soil']; // the lines of the season that the Water & Soil tab says in full
// The Risks tab is there always, as the old Alerts page was: it says "Warnings unknown" when the warnings are not read (the link of
// the home page's warnings opens it).
const lieuHasRisks = () => true;
// The Climate tab is the old Normal? page, there when the normals are read and give it something to draw (a figure of the month or of
// the records, the gusts forecast or their record, the wind the station measures, the days it measured); the gauge of the Summary
// needs a figure of the month or of the records.
const lieuHasGauge = (c) => {
  const N = c.normals;
  return N?.status === 'available' && [N.normals?.tmax_mean_c?.value, N.normals?.tmin_mean_c?.value, N.records?.tmax_c?.value, N.records?.tmin_c?.value, N.records?.rain_day_mm?.value].some(num);
};
const lieuHasClimate = (c) => lieuHasGauge(c) || (c.normals?.status === 'available' && (num(c.normals.records?.gust_ms?.value) ||
  num(c.point?.short_term?.gusts?.max_kmh) || num(c.data?.station_wind?.wind_speed_kmh) || (c.data?.climate_recent?.status === 'available' && (c.data.climate_recent.days || []).length > 0)));
const lieuHasSummary = (c) => !!c.data?.warnings || !!avalancheOf(c) || lieuHasWater(c) || placeHasRisks(lieuPlace(c)?.risks) || lieuHasGauge(c);
const lieuTabs = (c) => [lieuHasSummary(c) ? 'summary' : null, lieuHasWater(c) ? 'water' : null, lieuHasRisks(c) ? 'risks' : null, lieuHasClimate(c) ? 'climate' : null,
  sargassum(c) ? 'sargassum' : null, eclipse(c) ? 'eclipse' : null].filter(Boolean);

function placeChips(c, views, view, right = '') {
  const chips = views.map((v) => `<button role="tab" aria-selected="${v === view}" class="sch${v === view ? ' on' : ''}" data-pview="${v}">${c.t(`pl_${v}`)}</button>`).join('');
  const hint = views.length > 1 && (c.wide || views.length <= 3) ? `<span class="glisse">\u2039 ${c.t('pl_swipe')} \u203A</span>` : '';
  return `<div class="vues"><div class="schs lieu${c.wide ? '' : c.W < 340 ? ' s xs' : ' s'}" role="tablist">${chips}</div>${right || hint}</div>`;
}

// The 48 hours of the main station: its height, a point an hour, the last one marked.
function riverCurve(c, series, w, h) {
  const pts = series.filter((p) => num(p.t) && num(p.height_m));
  if (pts.length < 2) return '';
  const P = c.P, t0 = pts[0].t, t1 = pts[pts.length - 1].t;
  let lo = Math.min(...pts.map((p) => p.height_m)), hi = Math.max(...pts.map((p) => p.height_m));
  const span = Math.max(hi - lo, 0.05);  // a flat river is drawn flat in the middle, not stretched
  lo -= span * 0.15; hi = lo + span * 1.3;
  const x = (t) => 2 + ((t - t0) / Math.max(t1 - t0, 1)) * (w - 8), y = (v) => 4 + (1 - (v - lo) / (hi - lo)) * (h - 8);
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)} ${y(p.height_m).toFixed(1)}`).join(' ');
  const last = pts[pts.length - 1];
  const svg = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true" style="display:block">` +
    `<path d="${line} L${x(last.t).toFixed(1)} ${h} L${x(t0).toFixed(1)} ${h} Z" fill="${alpha(P.pluie, 0.22)}"/>` +
    `<path d="${line}" fill="none" stroke="${P.pluie}" stroke-width="2" stroke-linejoin="round"/>` +
    `<circle cx="${x(last.t).toFixed(1)}" cy="${y(last.height_m).toFixed(1)}" r="3.5" fill="${P.pluie}"/></svg>`;
  return `${svg}<div class="axe"><span>${c.t('pl_ago2')}</span><span>${c.t('pl_yesterday')}</span><span>${c.t('pl_now')}</span></div>`;
}

// A height to the centimetre, its zeros kept ("1,00 m").
const fixed = (c, v, d) => (c.lang === 'fr' ? v.toFixed(d).replace('.', ',') : v.toFixed(d));

// A station named as Hub'Eau names it, without the bridge in brackets nor the part after a dash ("L'Arve à Chamonix-Mont-Blanc
// [Pont de l'Aiguille] - Station amont"): the river and the town, as on the sketch.
const riverName = (s) => String(s || '').replace(/\s*\[[^\]]*\]/g, '').replace(/\s+-\s+.*$/, '').trim();
const kmText = (c, km) => (km < 10 ? c.fmt(km, 1) : c.fmt(km));

// The station of the main river (`main`, else the first), its 48 hours, and the arrow of its trend: over the 48 hours when there
// are enough of them, else the API's own trend of the station; `short`: "rise 48 h" for the Summary of the Place page.
function riverOf(W) {
  const main = W?.main, rivers = W?.rivers || [];
  const R = (main && rivers.find((r) => r.code === main.code)) || rivers[0];
  if (!R) return null;
  return { R, main, series: Array.isArray(main?.series) && main.code === R.code ? main.series.filter((p) => num(p.height_m)) : [] };
}
function riverTrend(c, R, series, short = false) {
  const P = c.P;
  if (series.length >= 2) {
    const d = series[series.length - 1].height_m - series[0].height_m;
    const [key, col, sign] = d <= -TREND_M ? ['pl_falling', P.vert, '\u2198'] : d >= TREND_M ? ['pl_rising', P.orange, '\u2197'] : ['pl_steady', P.t2, '\u2192'];
    return `<span class="tend" style="color:${col}">${sign} ${c.t(short ? `${key}_48` : key)}</span>`;
  }
  if (R.trend) {
    const [key, col, sign] = R.trend === 'falling' ? ['pl_falling_now', P.vert, '\u2198'] : R.trend === 'rising' ? ['pl_rising_now', P.orange, '\u2197'] : ['pl_steady_now', P.t2, '\u2192'];
    return `<span class="tend" style="color:${col}">${sign} ${c.t(key)}</span>`;
  }
  return '';
}

// The flow of the station against the mean of its month: a rule of the card, not of Hub'Eau (a fifth under or a quarter over).
function riverFlowNote(c, R, main) {
  const q = R.flow_m3s, m = main?.code === R.code ? main.month_mean_flow_m3s : null;
  if (!(num(q) && num(m) && m > 0 && num(main.month))) return '';
  const key = q < m * FLOW_BELOW ? 'pl_flow_below' : q > m * FLOW_ABOVE ? 'pl_flow_above' : 'pl_flow_near';
  return c.t(key, { m: c.monthName(main.month), q: c.fmt(m, m < 10 ? 1 : 0) });
}

function riverBlock(c, W, w) {
  const P = c.P, found = riverOf(W);
  if (!found) return '';
  const { R, main, series } = found, trend = riverTrend(c, R, series);
  const height = num(R.height_m) ? `<b class="haut">${fixed(c, R.height_m, 2)}&nbsp;m</b>` : '';
  const flow = num(R.flow_m3s) ? `<span class="debit">${c.fmt(R.flow_m3s, R.flow_m3s < 10 ? 2 : 1)}&nbsp;m³/s</span>` : '';
  const km = num(R.distance_km) ? `<span class="src" style="flex:none">${kmText(c, R.distance_km)}&nbsp;km</span>` : '';
  let s = `<div class="titre">${glyph('goutte', 15, P.t3)}<span>${esc(riverName(R.name) || R.river || '')}</span>${km}</div>` +
    `<div class="riv">${height}${flow}${trend}</div>`;
  s += series.length >= 2 ? riverCurve(c, series, w, c.wide ? 96 : 64) : '';
  const notes = [];
  const flowNote = riverFlowNote(c, R, main);
  if (flowNote) notes.push(flowNote);
  const floods = (c.data?.warnings?.vigilances || []).filter((v) => v.source === 'vigicrues' && LEVEL_RANK[v.level]);
  if (c.data?.warnings) {
    const top = floods.sort((a, b) => LEVEL_RANK[b.level] - LEVEL_RANK[a.level])[0];
    notes.push(top ? c.t('pl_vigicrues', { level: c.t(`level_${top.level}`).toLowerCase() }) : c.t('pl_vigicrues_none'));
  }
  if (num(R.observed_utc) && c.now - R.observed_utc > 3 * 3600) notes.push(c.t('pl_read_at', { t: c.hm(R.observed_utc) }));
  if (notes.length) s += `<div class="note">${notes.join(' · ')}</div>`;
  return s;
}

// Where the level of the well stands among the same season of the other years: a bar from very low to very high.
function seasonGauge(c, share, w) {
  const P = c.P, x = (f) => 6 + f * (w - 12);
  const mark = num(share) ? `<circle cx="${x(clamp(share, 0, 1)).toFixed(1)}" cy="9" r="6" fill="${P.pluie}" stroke="${P.sur}" stroke-width="2"/>` : '';
  return `<svg width="${w}" height="18" viewBox="0 0 ${w} 18" aria-hidden="true" style="display:block">` +
    `<line x1="${x(0)}" y1="9" x2="${x(1)}" y2="9" stroke="${P.filet}" stroke-width="6" stroke-linecap="round"/>` +
    `<line x1="${x(0.3).toFixed(1)}" y1="9" x2="${x(0.7).toFixed(1)}" y2="9" stroke="${alpha(P.pluie, 0.55)}" stroke-width="6"/>` +
    `<line x1="${x(0.5).toFixed(1)}" y1="3" x2="${x(0.5).toFixed(1)}" y2="15" stroke="${P.t3}" stroke-width="1.5"/>${mark}</svg>` +
    `<div class="axe"><span>${c.t('pl_g_low')}</span><span>${c.t('pl_g_normal')}</span><span>${c.t('pl_g_high')}</span></div>`;
}

function wellBlock(c, W, w) {
  const G = W.groundwater;
  if (!G) return '';
  const P = c.P, cls = G.season_class;
  const words = cls ? `<span style="color:${P[SEASON_TONE[cls]] || P.texte}">${c.t(`pl_season_${cls}`)}</span>` : `<span>${c.t('pl_season_none')}</span>`;
  const depth = num(G.depth_m) ? c.t('pl_depth', { d: c.fmt(G.depth_m, 1) }) : num(G.level_m) ? c.t('pl_level', { l: c.fmt(G.level_m, 1) }) : '';
  let s = title(c, 'vagues', c.t('pl_groundwater'), "Hub'Eau") + `<div class="ligne2">${words}<span class="ecart">${depth}</span></div>`;
  if (cls) s += seasonGauge(c, G.season_share_below, w);
  // A well named in words ("NÎMES COURBESSAC (PIEZO)") keeps its name; one named by a code ("PZ1", "B-FC01BIS"), its commune.
  const named = String(G.name || '').replace(/\s*\(piezo\)\s*/i, '').trim();
  const name = /\s/.test(named) ? titleCase(named) : G.commune || named;
  const when = num(G.observed_utc) ? c.t('pl_measured_on', { d: dateWords(c, G.observed_utc) }) : '';
  const rank = cls && num(G.season_share_below) && G.first_year ? c.t('pl_share', { p: Math.round(G.season_share_below * 100), y: esc(G.first_year) }) : '';
  s += `<div class="note">${[`${esc(name)}${when ? `, ${when}` : ''}`, rank].filter(Boolean).join(' · ')}</div>`;
  return s;
}
const dateWords = (c, ts) => new Intl.DateTimeFormat(c.lang, { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(c.local(ts));

// One row of the Risks view: what Géorisques says at the position first, then for the commune.
function riskRow(c, r, R) {
  const P = c.P, at = r.at_place || {}, inC = r.in_commune || {};
  const here = at.status === 'existing' || at.status === 'concerned';
  let text, tone;
  if (r.id === 'earthquake' && num(R.seismic_zone?.zone)) {
    const z = R.seismic_zone.zone;
    text = c.t('pl_zone', { w: c.t(`pl_zone_${z}`), n: z }); tone = SEISMIC_TONE[z];
  } else if (r.id === 'radon' && num(R.radon_class)) {
    text = c.t('pl_class', { w: c.t(`pl_radon_${R.radon_class}`), n: R.radon_class }); tone = RADON_TONE[R.radon_class];
  } else if (here && at.level && inC.level && inC.level !== at.level) {
    text = c.t('pl_here_commune', { a: c.t(`pl_lv_${at.level}`), b: c.t(`pl_lv_${inC.level}`) }); tone = LEVEL_TONE[at.level];
  } else if (here && at.level) {
    text = c.t('pl_lv_here', { a: c.t(`pl_lv_${at.level}`) }); tone = LEVEL_TONE[at.level];
  } else if (here) {
    text = c.t('pl_at_place'); tone = 'orange';
  } else {
    text = c.t('pl_in_commune'); tone = null;
  }
  if (r.id === 'industrial_sites' && R.industrial_sites && num(R.industrial_sites.total)) {
    const S = R.industrial_sites, n = (S.seveso_high || 0) + (S.seveso_low || 0);
    text += ` (${c.t(n ? 'pl_sites_seveso' : 'pl_sites', { n: S.total, r: c.fmt(S.radius_km), s: n })})`;
    if (S.seveso_high) tone = 'orange';
  }
  const g = RISK_GLYPH[r.id] || 'danger';
  return { here, label: c.t(`rk_${r.id}`), text, tone, html: `<div class="risque">${glyph(g, 16, P.t3, 2.1)}<b>${c.t(`rk_${r.id}`)}</b><span style="color:${tone ? P[tone] : P.t3}">${text}</span></div>` };
}

function riskList(c, R, kind) {
  const rows = (R[kind] || []).map((r) => riskRow(c, r, R));
  if (!rows.length) return '';
  // At the position first, then the commune; each in Géorisques' order.
  const html = [...rows.filter((x) => x.here), ...rows.filter((x) => !x.here)].map((x) => x.html).join('');
  return title(c, kind === 'natural' ? 'montagne' : 'danger', c.t(`pl_${kind}`), kind === 'natural' ? 'Géorisques' : '') + html;
}

// The Sargassum view of the Place page (sketch B): a line per commune of the bulletin, the nearest first, a dot per sensor, the
// highest level and value, and under it the sites from "medium".
function sargassumView(c, chips) {
  const d = sargassum(c);
  if (!d) return '';
  // On a narrow card the word of the level goes and the value takes its colour (the row would overflow at 360 px).
  const words = c.t('sarg_word'), narrow = c.W < 400;
  let s = `<div class="frise-l" style="font-size:15px;margin-top:0">${glyph('vagues', 19, c.P.t2, 2.2)}<span>${c.t('sarg_title')}</span>` +
    (d.day ? `<span class="fin t3" style="font-size:13px">${c.t('sarg_when', { d: d.day })}</span>` : '') + '</div>' +
    `<div class="t2" style="font-size:13px;margin-top:4px">${c.t('sarg_sub')}</div>`;
  for (const x of d.communes) {
    const dots = x.sites.slice().sort((a, b) => (sargLevel(b.h2s) || 0) - (sargLevel(a.h2s) || 0)).map((st) => sargDot(c, sargLevel(st.h2s))).join('');
    const col = num(x.top) && x.top >= SARG_FROM ? c.P[sargTone(x.top)] : c.P.t2, v = x.peak ? sargPpm(c, x.peak.h2s) : '';
    s += `<div class="lig" style="margin-top:6px;font-size:14px;align-items:center"><b style="min-width:${c.W > 420 ? 110 : 92}px">${esc(x.name)}</b>` +
      `<span class="t3" style="font-size:12px;width:40px;flex:none">${x.km !== null ? `${c.fmt(x.km, 0)}&nbsp;km` : ''}</span>` +
      `<span style="display:flex;gap:3px;align-items:center">${dots}</span>` +
      (narrow ? '' : `<span style="margin-left:auto;font-weight:700;color:${col};white-space:nowrap">${num(x.top) ? words[x.top] : ''}</span>`) +
      `<span class="t3" style="${narrow ? 'margin-left:auto;' : 'width:70px;'}flex:none;text-align:right;font-size:13px;white-space:nowrap${narrow && num(x.top) && x.top >= SARG_FROM ? `;font-weight:700;color:${col}` : ''}">${v ? `${v}&nbsp;ppm` : ''}</span></div>`;
    const hot = x.sites.filter((st) => (sargLevel(st.h2s) || 0) >= SARG_FROM);
    if (hot.length) s += `<div class="t3" style="font-size:12px;margin-top:-3px">${hot.map(sargPlace).join(', ')}</div>`;
  }
  s += `<div style="margin-top:12px">${sargScale(c, d.nearTop || 1, Math.min(c.W, 300))}</div>` +
    `<div class="note" style="margin-top:6px">${c.t('sarg_view_note')}</div>`;
  return `<div class="pile" style="gap:12px">${chips}<div>${s}</div></div>${foot(c, providers(d.g.attribution))}`;
}

// ------------------------------------------------------------------------------------------------- the Place page ("Lieu")
// One page for what Alerts, Place and Normal? said (sketch "A, synthèse + onglets" chosen by the owner on 2026-12-19): a short menu,
// the Summary first on one screen without scrolling, then the tabs Water & Soil, Risks (the old Alerts page, then Géorisques)
// and Climate (the old Normal? page); the gases of the sargassum and the eclipse stay after them. The Map is a page of its own.
// A tab with nothing to show is not in the menu. Nothing here reads a source the API does not already serve.
// A title whose sources stay on its line only when both fit it (`w` px): a source cut by an ellipsis is not said; the foot credits them all.
const lieuTitle = (c, g, text, src, w) => title(c, g, text, src && String(text).replace(/&[a-z]+;/g, 'x').length * 7.4 + String(src).replace(/&[a-z]+;/g, 'x').length * 6.2 + 52 <= w ? src : '');
// How tight the Summary is drawn: one step more each time `_render` measured the page over its height (`c.tight`), the px it was over
// going to the curve of the river (`c.squeeze`). 1: the curve is lower; 2: three risks of the commune; 3: none (the Risks tab says
// them all); 4: the notes of the water block too.
const lieuLevel = (c) => Math.min(4, c.tight || 0);
const cart = (inner, col, extra = '') => `<div class="cart${extra}"${col ? ` style="border-color:${alpha(col, 0.55)}"` : ''}>${inner}</div>`;
// "+2,5°" and "\u22124,6°": the sign always said, one decimal.
const signedT = (c, v, plus = true) => `${v < 0 ? '\u2212' : plus && v > 0 ? '+' : ''}${fixed(c, Math.abs(v), 1)}°`;
const monthShort = (c, m) => new Intl.DateTimeFormat(c.lang, { month: 'short', timeZone: 'UTC' }).format(new Date(Date.UTC(2001, m - 1, 15)));

// The row of the official warnings: the strongest phenomena with their end and a bar of the first one, and the rivers of Vigicrues.
function vigBar(c, g, w) {
  const P = c.P, col = P[LEVEL_COLOUR[g.level]], hb = 10;
  const on = g.onset ?? c.now, off = g.open || g.expires === null ? c.now + 12 * 3600 : g.expires;
  const t0 = Math.min(c.now, on), t1 = Math.max(c.now + 3600, off), X = (t) => 4 + ((t - t0) / (t1 - t0)) * (w - 8);
  return `<svg width="${w}" height="${hb + 8}" viewBox="0 0 ${w} ${hb + 8}" style="margin:8px 0 6px" aria-hidden="true"><rect x="4" y="4" width="${w - 8}" height="${hb}" rx="${hb / 2}" fill="${P.filet}"/>` +
    `<rect x="${r1(X(on))}" y="4" width="${r1(Math.max(hb, Math.min(X(off), w - 4) - X(on)))}" height="${hb}" rx="${hb / 2}" fill="${col}"${g.open ? ' opacity=".75"' : ''}/>` +
    `<line x1="${r1(X(c.now))}" y1="0" x2="${r1(X(c.now))}" y2="${hb + 8}" stroke="${P.accent}" stroke-width="2.5"/></svg>`;
}
const warningWhen = (c, g) => (g.onset !== null && g.onset > c.now ? c.t('from', { t: dayWord(c, g.onset, true) }) : g.expires !== null && !g.open ? c.t('until', { t: dayWord(c, g.expires, true) }) : '');
function lieuVigil(c, w) {
  // Warnings not read: "Warnings unknown", as the home page says, and nothing about the rivers (not known either).
  const read = !!c.data?.warnings, W = c.data?.warnings || {};
  const P = c.P, groups = warningGroups(c), compact = !c.wide, top = groups[0], col = top ? P[LEVEL_COLOUR[top.level]] : null;
  const floods = c.inFrance ? (W.vigilances || []).filter((v) => v.source === 'vigicrues' && LEVEL_RANK[v.level]).sort((a, b) => LEVEL_RANK[b.level] - LEVEL_RANK[a.level]) : [];
  const level = floods[0] ? c.t(`level_${floods[0].level}`).toLowerCase() : '';
  const floodWords = !c.inFrance || !read ? '' : floods[0] ? c.t(compact ? 'lieu_floods' : 'pl_vigicrues', { level }) : c.t(compact ? 'lieu_floods_none' : 'pl_vigicrues_none');
  const name = (g) => `${esc(PHENOMENON[c.lang][g.phenomenon] || g.phenomenon)} \u00B7 ${c.t(`level_${g.level}`)}`;
  const none = !(W.vigilances || []).length && W.note ? c.t('no_coverage') : W.max_level === 'none' ? c.t(compact ? 'no_warning' : 'nothing') : c.t('warnings_unknown');
  let s;
  if (compact) {
    s = lieuTitle(c, '', c.t('lieu_official_short'), '', w) + (top
      ? `<b style="color:${col};font-size:16px">${name(top)}</b>${groups.length > 1 ? ` <span class="plus" style="background:${alpha(col, 0.25)};color:${col}">+${groups.length - 1}</span>` : ''}`
      : `<b style="font-size:15px">${none}</b>`) +
      `<div class="t2" style="font-size:13px;margin-top:3px">${[top ? warningWhen(c, top) : '', floodWords].filter(Boolean).join(' \u00B7 ')}</div>`;
  } else {
    s = lieuTitle(c, 'danger', c.t('lieu_official'), providers(W.attribution).join(' \u00B7 '), w);
    if (groups.length) {
      s += groups.slice(0, 3).map((g) => {
        const gc = P[LEVEL_COLOUR[g.level]], when = warningWhen(c, g), area = g.items[0]?.area;
        return `<div class="lv">${glyph(PHENOMENON_GLYPH[g.phenomenon] || 'danger', 22, gc, 2.2)}<b style="color:${gc}">${name(g)}</b>${area ? `<span class="t2" style="font-size:14px;font-weight:500">(${esc(area)})</span>` : ''}${when ? `<span class="t2 fin">${when}</span>` : ''}</div>`;
      }).join('') + (groups.length > 3 ? `<div class="t3" style="font-size:13px">+${groups.length - 3}</div>` : '') + vigBar(c, top, w);
    } else {
      s += `<div class="lv">${glyph(W.max_level === 'none' ? 'ok' : 'info', 22, W.max_level === 'none' ? P.vert : P.t3, 2.3)}<span style="font-size:16px">${none}</span></div>`;
    }
    if (floodWords) s += `<div class="lv" style="font-size:15px;font-weight:500;margin-top:4px">${glyph(floods[0] ? 'goutte' : 'ok', 18, floods[0] ? P[LEVEL_COLOUR[floods[0].level]] : P.vert, 2.2)}<span>${floodWords}</span></div>`;
  }
  // The other lines of the season (pollen, forest fires, the sargassum...): one chip each, which opens the Risks tab.
  const more = seasonItems(c).filter((it) => it.id !== 'avalanche' && !OF_WATER.includes(it.id)).slice(0, 4);
  if (more.length) {
    s += `<div class="chips" style="margin-top:8px">${more.map((it) => { const k = toneColour(c, it.tone); return `<span class="chip" data-go="alerts" style="font-size:12.5px;border-color:${alpha(k, 0.65)};background:${alpha(k, 0.16)}">${it.pill}</span>`; }).join('')}</div>`;
  }
  return cart(s, col);
}

// The avalanche bulletin of the massif of the position, when there is one.
function lieuMassif(c, w) {
  const A = avalancheOf(c);
  if (!A) return '';
  const P = c.P, col = P[avalancheTone(A.l)], region = A.av.region_name ? esc(A.av.region_name) : '';
  const problems = A.problems.length ? cap((c.wide ? A.problems : A.problems.slice(0, 1)).join(' \u00B7 ')) : '';
  if (!c.wide) {
    return cart(lieuTitle(c, '', `${c.t('lieu_massif')}${region ? ` \u00B7 ${region}` : ''}`, '', w) + `<b style="color:${col};font-size:16px">${A.l}/5 \u00B7 ${cap(A.word)}</b>` +
      (problems ? `<div class="t2" style="font-size:13px;margin-top:3px">${problems}</div>` : ''), col);
  }
  const src = [A.issuer ? (A.av.covered_by === 'meteofrance_bra' ? `BRA ${A.issuer}` : A.issuer) : '', A.until !== null ? dayWord(c, A.until, true) : ''].filter(Boolean).join(' \u00B7 ');
  return cart(lieuTitle(c, 'montagne', c.t('lieu_massif'), src, w) + `<div class="mas"><span class="mbadge" style="background:${col};color:${P.sur}">${A.l}</span><div style="min-width:0"><b style="color:${col}">${region ? `${region} \u00B7 ` : ''}${cap(A.word)} (${A.l} / 5)</b>` +
    `${problems ? `<div class="t2" style="font-size:14px;font-weight:500">${problems}</div>` : ''}</div></div>${dangerScale(c, A.l, w)}`, col);
}

// The river nearest the place, its 48 hours, the groundwater and the drought and soils lines.
function lieuWater(c, w) {
  const P = c.P, W = lieuPlace(c)?.water, has = placeHasWater(W), found = has ? riverOf(W) : null;
  const dr = droughtItem(c, 'vigilance'), so = soilItem(c, true), G = has ? W.groundwater : null;
  if (!found && !G && !dr && !so) return '';
  let s = lieuTitle(c, 'goutte', c.t('lieu_water'), [has ? "Hub'Eau" : '', dr ? 'VigiEau' : '', so ? 'SIM2' : ''].filter(Boolean).join(' \u00B7 '), w);
  const notes = [];
  if (found) {
    const { R, main, series } = found;
    const km = c.wide && num(R.distance_km) ? ` (${kmText(c, R.distance_km)}&nbsp;km)` : '';
    s += `<div class="riv">${num(R.height_m) ? `<b class="haut">${fixed(c, R.height_m, 2)}&nbsp;m</b>` : ''}` +
      `${num(R.flow_m3s) ? `<span class="debit" style="color:${P.pluie}">${c.fmt(R.flow_m3s, R.flow_m3s < 10 ? 2 : 1)}&nbsp;m³/s</span>` : ''}` +
      `<span class="t2" style="font-size:14px">${esc(R.river || riverName(R.name))}${km}</span>${riverTrend(c, R, series, true)}</div>`;
    if (series.length >= 2) s += riverCurve(c, series, w, Math.max(c.wide ? 36 : 28, (c.wide ? 60 : 50) - (lieuLevel(c) ? c.squeeze || 0 : 0)));
    const flow = riverFlowNote(c, R, main);
    if (flow) notes.push(flow);
    // The other rivers near it, one station each (the main river's other stations are on the Water & Soil tab).
    const seen = new Set([R.river || riverName(R.name)]);
    for (const r of (W.rivers || []).filter((x) => x !== R && num(x.height_m))) {
      const name = r.river || riverName(r.name);
      if (seen.has(name) || seen.size > 2) continue;
      seen.add(name);
      notes.push(`${esc(name)} ${fixed(c, r.height_m, 2)}&nbsp;m`);
    }
  }
  if (G) {
    const depth = num(G.depth_m) ? `\u2212${c.fmt(G.depth_m, 1)}&nbsp;m` : num(G.level_m) ? c.t('pl_level', { l: c.fmt(G.level_m, 1) }) : '';
    notes.push(`${c.t('pl_groundwater')} ${esc(G.commune || titleCase(String(G.name || '')))}${depth ? ` ${depth}` : ''}`);
  }
  if (notes.length && lieuLevel(c) < 4) s += `<div class="t2" style="font-size:${c.wide ? 13 : 12.5}px;margin-top:5px;line-height:1.3">${notes.join(' \u00B7 ')}</div>`;
  if (dr || so) {
    const left = dr ? (() => {
      const names = [...new Set((dr.zones || []).map((z) => z.name).filter((n) => typeof n === 'string' && n))].slice(0, 2).map(esc).join(', ');
      const tail = [lieuLevel(c) === 0 || c.wide ? names : '', dr.restrictions === true ? c.t('restrictions') : c.t('lieu_no_restr')].filter(Boolean).join(', ');
      return `<span class="wtr">${glyph('secheresse', 18, toneColour(c, dr.tone), 2.2)}<span>VigiEau${colonOf(c)}<b style="color:${toneColour(c, dr.tone)}">${cap(c.t(`drought_${dr.level}`))}</b> <span class="t2">(${tail})</span></span></span>`;
    })() : '';
    const right = so ? `<span>${c.t('lieu_soils')}${colonOf(c)}<b style="color:${so.soil[0] === 'normal' ? P.vert : P[so.soil[1]] || P.t2}">${c.t('lieu_soil_short')[so.soil[0]]}</b></span>` : '';
    s += sep('10px 0 8px') + `<div class="wrow">${left}${right}</div>`;
  }
  return cart(s);
}

// What Géorisques says at the address (the four that say the most), then the other risks of the commune in one line.
const RISK_ORDER = ['radon', 'earthquake', 'soil_pollution', 'clay_shrink_swell'];
function lieuRisks(c, w) {
  const R = lieuPlace(c)?.risks, lv = lieuLevel(c);
  if (!placeHasRisks(R)) return '';
  const P = c.P, all = [...(R.natural || []), ...(R.technological || [])];
  const rows = all.map((r) => ({ r, ...riskRow(c, r, R) })).filter((x) => x.here)
    .sort((a, b) => (RISK_ORDER.indexOf(a.r.id) + 1 || 99) - (RISK_ORDER.indexOf(b.r.id) + 1 || 99)).slice(0, 4);
  const shown = new Set(rows.map((x) => x.r.id)), S = R.industrial_sites;
  const inCommune = all.filter((r) => !shown.has(r.id) && ['existing', 'concerned'].includes(r.in_commune?.status)).map((r) => {
    if (r.id === 'industrial_sites' && S && num(S.total)) return c.t('lieu_icpe', { n: S.total, r: c.fmt(S.radius_km), s: (S.seveso_high || 0) + (S.seveso_low || 0) });
    return c.t(`rk_${r.id}`);
  });
  // A phone's card that is over its height (`c.squeeze`, see `_render`) says fewer of the risks of the commune, then none: the Risks tab says them all.
  const said = lv >= 3 ? [] : lv === 2 ? inCommune.slice(0, 3).concat(inCommune.length > 3 ? ['\u2026'] : []) : inCommune;
  return cart(lieuTitle(c, 'montagne', c.t('lieu_risks'), 'Géorisques', w) + rows.map((x) => `<div class="lr"><b>${x.r.id === 'clay_shrink_swell' ? c.t('lieu_clay') : x.label}</b><span style="color:${x.tone ? c.P[x.tone] : c.P.t3}">${x.text}</span></div>`).join('') +
    (said.length ? `${rows.length ? sep('6px 0') : ''}<div class="t2" style="font-size:13px;line-height:1.35"><span class="t3">${c.t('lieu_in_commune')}${colonOf(c)}</span>${said.join(' \u00B7 ')}</div>` : ''));
}

// The month at the nearest station: a bar from the cold record to the heat record, the normals as a grey band and the forecast of the
// day as a pill, each mark named above (on two rows when two names touch) and the normals under.
function monthGauge(c, w, m, month) {
  const P = c.P, fs = 12.5, all = [m.dMin, m.dMax, m.nMin, m.nMax, m.hot?.value, m.cold?.value].filter(num);
  if (!all.length) return '';
  const lo = Math.min(...all) - 3, hi = Math.max(...all) + 3, x0 = 8, x1 = w - 8, X = (v) => x0 + ((v - lo) / (hi - lo)) * (x1 - x0);
  const est = (t) => t.replace(/&nbsp;/g, ' ').length * fs * 0.6, year = (r) => (typeof r?.date === 'string' && /^\d{4}/.test(r.date) ? ` (${r.date.slice(0, 4)})` : '');
  const labels = [];
  if (m.cold) labels.push({ at: X(m.cold.value), anchor: 'start', col: tempColour(P, m.cold.value), txt: `${signedT(c, m.cold.value, false)}${year(m.cold)}` });
  if (m.hot) labels.push({ at: X(m.hot.value), anchor: 'end', col: tempColour(P, m.hot.value), txt: `${signedT(c, m.hot.value)}${year(m.hot)}` });
  if (num(m.dMin) && num(m.dMax)) {
    const diffs = [num(m.nMin) ? m.dMin - m.nMin : null, num(m.nMax) ? m.dMax - m.nMax : null].filter(num);
    const delta = diffs.length ? diffs.reduce((a, b) => a + b, 0) / diffs.length : null, d = num(delta) ? ` (${delta < 0 ? '\u2212' : '+'}${Math.round(Math.abs(delta))}°)` : '';
    const range = `${signedT(c, m.dMin)} / ${signedT(c, m.dMax)}`, tight = `${signedT(c, m.dMin)}/${signedT(c, m.dMax)}`;
    labels.push({ at: (X(m.dMin) + X(m.dMax)) / 2, anchor: 'middle', col: P.vert, txt: `${c.t('today_short')} ${range}${d}`, alt: `${c.t('today_short')} ${tight}` });
  }
  // The extent of each name; one that does not fit beside the others on the first row goes to the second (the short form of today first).
  const rows = [[], []], place = (l) => {
    const ext = (t) => { const e = est(t), a = l.anchor === 'start' ? l.at : l.anchor === 'end' ? l.at - e : l.at - e / 2, b = clamp(a, 2, Math.max(2, w - e - 2)); return [b, b + e]; };
    for (const t of [l.txt, l.alt].filter(Boolean)) {
      const [a, b] = ext(t);
      for (let i = 0; i < 2; i++) if (!rows[i].some(([p, q]) => a < q + 10 && p < b + 10)) { rows[i].push([a, b]); return { ...l, txt: t, row: i, x0: a }; }
    }
    const [a, b] = ext(l.alt || l.txt);
    rows[1].push([a, b]);
    return { ...l, txt: l.alt || l.txt, row: 1, x0: a };
  };
  const placed = labels.sort((a, b) => (a.anchor === 'middle') - (b.anchor === 'middle')).map(place);
  const nRows = placed.some((l) => l.row === 1) ? 2 : 1, rowH = 16, top = nRows * rowH + 3, by = top + 16, bh = 22, h = by + bh + 22;
  const id = `g${Math.random().toString(36).slice(2, 8)}`;
  let s = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><defs>` +
    `<linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="${x0}" x2="${x1}" y1="0" y2="0">${tempRamp(P, lo, hi)}</linearGradient>` +
    (num(m.dMin) && num(m.dMax) ? `<linearGradient id="${id}d" gradientUnits="userSpaceOnUse" x1="${r1(X(m.dMin))}" x2="${r1(Math.max(X(m.dMax), X(m.dMin) + 1))}" y1="0" y2="0"><stop offset="0" stop-color="${tempColour(P, m.dMin)}"/><stop offset="1" stop-color="${tempColour(P, m.dMax)}"/></linearGradient>` : '') + '</defs>';
  s += `<rect x="${x0}" y="${by + 3}" width="${x1 - x0}" height="${bh - 6}" rx="${(bh - 6) / 2}" fill="url(#${id})" opacity=".4"/>`;
  if (num(m.nMin) && num(m.nMax)) s += `<rect x="${r1(X(m.nMin))}" y="${by}" width="${r1(Math.max(4, X(m.nMax) - X(m.nMin)))}" height="${bh}" rx="5" fill="${P.t3}" opacity=".6"/>`;
  if (num(m.dMin) && num(m.dMax)) s += `<rect x="${r1(X(m.dMin))}" y="${by + 1}" width="${r1(Math.max(14, X(m.dMax) - X(m.dMin)))}" height="${bh - 2}" rx="${(bh - 2) / 2}" fill="url(#${id}d)"/>`;
  for (const r of [m.cold, m.hot].filter(Boolean)) s += `<line x1="${r1(X(r.value))}" y1="${by - 5}" x2="${r1(X(r.value))}" y2="${by + bh + 5}" stroke="${tempColour(P, r.value)}" stroke-width="3" stroke-linecap="round"/>`;
  for (const l of placed) s += `<text x="${r1(l.x0)}" y="${r1(l.row * rowH + 13)}" font-size="${fs}" font-weight="700" fill="${l.col}">${l.txt}</text>`;
  if (num(m.nMin) && num(m.nMax)) {
    const txt = c.t('lieu_normal_of', { month }) + ` ${signedT(c, m.nMin)} / ${signedT(c, m.nMax)}`, e = est(txt), mid = (X(m.nMin) + X(m.nMax)) / 2;
    s += `<text x="${r1(clamp(mid - e / 2, 2, Math.max(2, w - e - 2)))}" y="${by + bh + 18}" font-size="${fs}" fill="${P.t2}">${txt}</text>`;
  }
  return s + '</svg>';
}
// The day before the last measured one that the station gives (`climate_recent`), as the Climate tab says it.
function lieuYesterday(c) {
  const R = c.data?.climate_recent, days = Array.isArray(R?.days) ? R.days : [];
  if (R?.status !== 'available' || !days.length) return null;
  const d = days[days.length - 1], ago = d?.date === c.dayKey(c.now - 86400) ? 1 : d?.date === c.dayKey(c.now - 2 * 86400) ? 2 : 0;
  if (!ago || !(num(d.tmin_c) || num(d.tmax_c))) return null;
  const temps = loHi(c, d.tmin_c, d.tmax_c, (v) => signedT(c, v));
  return `${c.t(ago === 1 ? 'lieu_yday' : 'lieu_yday2')}${colonOf(c)}${temps}${num(d.rain_mm) ? ` \u00B7 ${mmText(c, d.rain_mm)}` : ''}`;
}
function lieuClimate(c, w) {
  if (!lieuHasGauge(c)) return '';
  const P = c.P, N = c.normals, day = Array.isArray(c.point?.daily) ? c.point.daily[0] : null, rec = N.records || {};
  const m = { dMin: day?.tmin, dMax: day?.tmax, nMin: N.normals?.tmin_mean_c?.value, nMax: N.normals?.tmax_mean_c?.value,
    hot: num(rec.tmax_c?.value) ? rec.tmax_c : null, cold: num(rec.tmin_c?.value) ? rec.tmin_c : null };
  const month = num(N.month) ? monthShort(c, N.month) : '', station = stationPlace(N.station?.name);
  const yday = lieuYesterday(c), rainToday = num(day?.rain_mm) ? day.rain_mm : null, rr = num(rec.rain_day_mm?.value) ? rec.rain_day_mm : null, nRain = N.normals?.rain_mm?.value;
  const left = [rainToday !== null ? `${c.t('lieu_rain_short')}${colonOf(c)}<b style="color:${P.pluie}">${mmText(c, rainToday)}</b>` : '',
    rr ? `${rainToday !== null ? ' / ' : ''}${c.t('lieu_record', { v: mmText(c, rr.value), y: typeof rr.date === 'string' && /^\d{4}/.test(rr.date) ? rr.date.slice(0, 4) : '' }).replace(' ()', '')}` : ''].join('');
  const right = c.wide ? (num(nRain) ? c.t('rain_month_normal', { v: c.fmt(nRain) }) : '') : '';
  return cart(lieuTitle(c, 'jauge', `${c.t('lieu_climate', { month })}${station ? ` \u00B7 ${esc(station)}` : ''}`, c.wide && yday ? yday : '', w) + monthGauge(c, w, m, month) +
    (left || right ? `<div class="cb"><span>${left}</span>${right ? `<span>${right}</span>` : ''}</div>` : '') + (!c.wide && yday ? `<div class="cb"><span>${yday}</span></div>` : ''));
}

function lieuSummary(c) {
  const P = c.P, wide = c.wide, gap = wide ? 18 : 10, half = Math.floor((c.W - gap) / 2), inner = (px) => Math.max(120, px - 31);
  const row2A = Math.floor((c.W - gap) * 1.1 / 2.1), row2B = c.W - gap - row2A;
  const mas = lieuMassif(c, inner(half)), vig = lieuVigil(c, mas ? inner(half) : inner(c.W));
  const rsk = lieuRisks(c, wide ? inner(row2B) : inner(c.W)), wat = lieuWater(c, rsk && wide ? inner(row2A) : inner(c.W));
  const cols = (a, b, tpl) => (a && b ? `<div class="duo" style="grid-template-columns:${tpl};align-items:stretch;gap:${gap}px">${a}${b}</div>` : a || b);
  const w = c.W - 3;
  const names = [...providers(c.data?.warnings?.attribution, avalancheOf(c)?.av.attribution, droughtItem(c, 'vigilance')?.attribution, soilItem(c, true)?.attribution, c.normals?.attribution)
    .filter((n) => !["Hub'Eau", 'Géorisques'].includes(n)), ...(placeHasWater(lieuPlace(c)?.water) ? ["Hub'Eau (OFB, BRGM)"] : []), ...(placeHasRisks(lieuPlace(c)?.risks) ? ['Géorisques (BRGM)'] : [])];
  const R = lieuPlace(c)?.risks, commune = R?.commune?.name ? `${esc(R.commune.name)}${R.commune.insee ? ` (${esc(R.commune.insee)})` : ''}` : '';
  const head = placeChips(c, c.placeViews, 'summary', wide && commune ? `<span class="glisse" style="font-size:14px;color:${P.t2}">${commune}</span>` : '');
  const middle = wide ? cols(wat, rsk, `minmax(0,${row2A}px) minmax(0,${row2B}px)`) : `${wat}${rsk}`;
  return `<div class="pile" style="gap:${wide ? 14 : 8}px">${head}${cols(vig, mas, 'minmax(0,1fr) minmax(0,1fr)')}${middle}${lieuClimate(c, inner(c.W))}</div>${foot(c, names)}`;
}

// ---- the other tabs
// The other stations near the main river: name, height, flow, trend.
function otherRivers(c, W) {
  const R = riverOf(W)?.R, rest = (W.rivers || []).filter((r) => r !== R && (num(r.height_m) || num(r.flow_m3s))).slice(0, 3);
  if (!rest.length) return '';
  return `<div style="margin-top:12px">${title(c, 'goutte', c.t('lieu_other_rivers'))}` + rest.map((r) => {
    const [sign, col] = r.trend === 'falling' ? ['\u2198', c.P.vert] : r.trend === 'rising' ? ['\u2197', c.P.orange] : ['\u2192', c.P.t2];
    return `<div class="lig"><b>${esc(r.river || riverName(r.name))}</b><span class="t3">${num(r.distance_km) ? `${kmText(c, r.distance_km)}&nbsp;km` : ''}</span><span style="margin-left:auto">${num(r.height_m) ? `${fixed(c, r.height_m, 2)}&nbsp;m` : ''}` +
      `${num(r.flow_m3s) ? ` \u00B7 ${c.fmt(r.flow_m3s, r.flow_m3s < 10 ? 2 : 1)}&nbsp;m³/s` : ''} <b style="color:${col}">${r.trend ? sign : ''}</b></span></div>`;
  }).join('') + '</div>';
}
function lieuWaterTab(c, chips) {
  const W = lieuPlace(c)?.water, has = placeHasWater(W), half = Math.floor((c.W - 28) / 2);
  const dr = droughtItem(c, 'vigilance'), so = soilItem(c, true);
  const river = (w) => (has && riverOf(W) ? riverBlock(c, W, w) + otherRivers(c, W) : ''), well = (w) => (has ? wellBlock(c, W, w) : '');
  const names = [...(has && c.data?.warnings ? ['Vigicrues'] : []), ...(has ? ["Hub'Eau (OFB, BRGM)"] : []), ...providers(dr?.attribution, so?.attribution)];
  const credit = foot(c, [...new Set(names)]);
  const entry = (it, w) => (it ? seasonEntry(c, it, w) : '');
  let body;
  if (c.wide) {
    const top = river(half) || well(half) ? `<div class="duo" style="grid-template-columns:${half}px ${half}px;align-items:start;gap:28px"><div>${river(half)}</div><div>${well(half)}</div></div>` : '';
    const low = dr || so ? `<div class="duo" style="grid-template-columns:${half}px ${half}px;align-items:start;gap:28px"><div>${entry(dr, half)}</div><div>${entry(so, half)}</div></div>` : '';
    body = top + (top && low ? sep('4px 0') : '') + low;
  } else {
    const parts = [river(c.W), well(c.W), entry(dr, c.W), entry(so, c.W)].filter(Boolean);
    body = parts.join(sep('4px 0'));
  }
  return `<div class="pile" style="gap:12px">${chips}${body}</div>${credit}`;
}
function lieuRisksTab(c, chips) {
  const R = lieuPlace(c)?.risks, G = placeHasRisks(R), half = Math.floor((c.W - 28) / 2);
  const A = alertsParts(c, OF_WATER);
  let geo = '';
  if (G) {
    const nat = riskList(c, R, 'natural'), tech = riskList(c, R, 'technological');
    const link = typeof R.report_url === 'string' && R.report_url.startsWith('https://www.georisques.gouv.fr/')
      ? `<a class="lien" href="${esc(R.report_url)}" target="_blank" rel="noopener noreferrer">${glyph('lien', 15, c.P.t2, 2.2)}${c.t('pl_report')}</a>` : '';
    geo = c.wide
      ? `<div class="duo" style="grid-template-columns:${half}px ${half}px;align-items:start;gap:28px"><div>${nat}</div><div>${tech}${link ? `<div style="height:14px"></div>${link}` : ''}</div></div>`
      : `${nat}${nat && tech ? sep('2px 0') : ''}${tech}${link}`;
  }
  const credit = foot(c, [...(A ? A.names : []), ...(G ? ['Géorisques (BRGM)'] : [])], A ? A.extra : '');
  return `<div class="pile" style="gap:${c.wide ? 10 : 12}px">${chips}${A ? A.html : ''}${A && geo ? sep('4px 0') : ''}${geo}</div>${credit}`;
}

function pagePlace(c) {
  const views = lieuTabs(c);
  c.placeViews = views;
  if (!views.length) return `<div class="vide">${c.placeError ? c.t('error') : c.t('loading')}</div>`;
  const view = views.includes(c.placeView) ? c.placeView : views[0];
  const chips = view === 'summary' ? '' : placeChips(c, views, view);
  if (view === 'summary') return lieuSummary(c);
  if (view === 'water') return lieuWaterTab(c, chips);
  if (view === 'risks') return lieuRisksTab(c, chips);
  if (view === 'climate') return `<div class="pile" style="gap:${c.wide ? 12 : 8}px">${chips}${pageNormal(c)}</div>`;
  if (view === 'sargassum') return sargassumView(c, chips); // its answer comes with the weather, not with the page
  return eclipseView(c, chips);
}

// Which pages have something to show for this place (a page without data is not shown, even ticked).
function availablePages(c, wanted) {
  const pt = c.point, d = c.data;
  const has = {
    home: true,
    details: !!(pt?.short_term?.steps?.length || pt?.probabilities?.short_range?.windows?.length ||
      (c.inFrance && (nowcastFirst(c) !== null || currentHours(c).length >= 12))),
    place: lieuTabs(c).length > 0,
    sea: !!(d?.tides || (d?.spot && d?.activities)) || beachesOf(c.config).length > 0,
    mountain: stationsOf(c.config).length > 0,
    map: c.mapAvailable !== false, // not with an integration that does not answer `vigie/card/map`
  };
  return wanted.filter((p) => has[p]);
}
// ------------------------------------------------------------------------------------------------- the Surf and Beach pages
// Two faces of one beach (ADR 0084 of the API): Surf for the one who rides, Beach for the one who walks. Both read the beach the Sea
// page reads (`vigie/card/beach`: the forecast, the outlook of 72 hours, the verdicts, the water, the air, the bathing site and the
// sea floor) and show the state of now, then what comes, sea and weather.
const BEACH_PAGES = ['sea'];
const BREAK_SHARE = 0.78;   // a wave breaks where the water is about 1.3 times as deep as it is high: a rule of thumb, ours
const DUNE_FOOT_M = 4;      // the foot of the dune, read at +4 m IGN69 (ours)
const SAND = { dry: '#e6cf9c', top: '#f4e2b4', wet: '#c9ab6c' };
const bottomWords = { sand: 'sf_b_sand', rock: 'sf_b_rock', gravel: 'sf_b_gravel', mixed: 'sf_b_mixed', mud: 'sf_b_mud' };

// The sea floor under the beach: the profile with the fewest values missing (the middle one on a tie), as a function of the distance
// from the spot (m, seaward positive) to a height in metres IGN69, `null` where the survey has none (never filled in).
function seabedOf(B, requested) {
  const S = B?.seabed, ax = S?.profile;
  if (!S || !ax || !Array.isArray(S.profiles) || !num(ax.step_m) || !num(ax.from_m)) return null;
  let best = null;
  S.profiles.forEach((p, i) => {
    if (!Array.isArray(p) || p.length <= 8 || (best && best.index === requested)) return;
    const miss = p.filter((v) => !num(v)).length, off = Math.abs(num(ax.offsets_m?.[i]) ? ax.offsets_m[i] : 0);
    if (miss > p.length / 2) return;
    if (i === requested || !best || miss < best.miss || (miss === best.miss && off < best.off)) best = { p, miss, off, index: i };
  });
  if (!best) return null;
  const p = best.p, last = p.length - 1;
  const Z = (d) => {
    const x = (d - ax.from_m) / ax.step_m;
    if (x < 0 || x > last) return null;
    const i = Math.min(Math.floor(x), last), a = p[i], b = p[Math.min(i + 1, last)];
    if (!num(a)) return null;
    if (i === last || x === i) return a / 10;
    return num(b) ? (a + (b - a) * (x - i)) / 10 : null;
  };
  return { Z, index: best.index, from: ax.from_m, to: ax.from_m + ax.step_m * last, derived: S.derived || {}, survey: S.survey, attribution: S.attribution };
}
// Where the water stands on the profile at `level` (m IGN69): the first point seaward of `from` that is under it; `null` when the
// survey has a gap there or the water is not on the profile.
function waterlineAt(Z, level, from = 0, to = 500) {
  for (let d = from; d <= to; d += 1) {
    const z = Z(d);
    if (z === null) return null;
    if (z <= level) return d;
  }
  return null;
}
function duneFoot(Z, from = -100) {
  for (let d = from; d <= 300; d += 1) { const z = Z(d); if (z !== null && z <= DUNE_FOOT_M) return d; }
  return null;
}
// Where a wave of this height breaks: seaward to landward, the first point where the water is about 1.3 times as deep as the wave is high.
function breakAt(Z, tide, hs, far = 500) {
  for (let d = far; d >= 0; d -= 1) {
    const z = Z(d);
    if (z === null || (d === far && tide - z <= hs / BREAK_SHARE)) return null;
    if (tide - z <= hs / BREAK_SHARE && tide - z > 0.1) return Math.round(d / 5) * 5;
  }
  return null;
}
// The first run of the profile in which the waves can come in: the deepest of it is not needed, only the part at hand.
// The years of the survey of the sea floor (« 2020-2022 »), read from the head of the API's `survey` (« 2020-2022 (September-October
// 2020, ...) »): a year, or two joined by -, / or \u2013, each a whole number of four digits (« 20201 » and « 2020-20221 » are
// none, « 2020/2022 » is two); null when it gives none. The words of the survey take them (`key`), or say a survey without years
// (`key`_any).
function surveyYears(S) {
  const m = typeof S?.survey === 'string' ? /^\s*(\d{4})(?!\d)(?:\s*[-/\u2013]\s*(\d{4})(?!\d)|(?!\s*[-/\u2013]\s*\d))/.exec(S.survey) : null;
  return m ? (m[2] && m[2] !== m[1] ? `${m[1]}-${m[2]}` : m[1]) : null;
}
const surveyed = (c, S, key) => { const y = surveyYears(S); return y ? c.t(key, { y }) : c.t(`${key}_any`); };
// The credit of the survey of the sea floor drawn, as its licence asks: its producers and year as the API gives them (« Shom - IGN,
// 2025 »), the survey (Litto3D), the licence and that it is not for navigation; null without a credit.
function seabedCredit(c, S) {
  if (typeof S?.attribution !== 'string' || !S.attribution.trim()) return null;
  const who = S.attribution.split(/\.?\s+https?:\/\//)[0].trim().replace(/\.$/, '');
  const more = [/litto3d/i.test(S.attribution) ? 'Litto3D' : '', typeof S.licence === 'string' ? S.licence.split(' (')[0].trim() : '',
    S.not_for_navigation === false ? '' : c.t('sf_not_nav')].filter(Boolean);
  return more.length ? `${who} (${more.join(', ')})` : who;
}
function barOf(derived) {
  return num(derived?.bar_amplitude_m) && derived.bar_amplitude_m >= 0.25 && num(derived?.bar_crest_m) ? { amp: derived.bar_amplitude_m, crest: derived.bar_crest_m, of: derived.profiles_with_bar } : null;
}

// The tide at a moment, between the extremes of the verdicts (the half-cosine of a tide), else from the hours of the outlook.
function tideAtTime(B, t) {
  const ex = extremesOf(B).filter((e) => num(e.height_m));
  for (let i = 0; i + 1 < ex.length; i++) {
    const a = ex[i], b = ex[i + 1];
    if (t >= a.time_utc && t <= b.time_utc) return a.height_m + ((b.height_m - a.height_m) * (1 - Math.cos((Math.PI * (t - a.time_utc)) / (b.time_utc - a.time_utc)))) / 2;
  }
  const hs = outlookOf(B).filter((h) => num(h.tide_m));
  for (let i = 0; i + 1 < hs.length; i++) {
    const a = hs[i], b = hs[i + 1];
    if (t >= a.time_utc && t <= b.time_utc) return a.tide_m + ((b.tide_m - a.tide_m) * (t - a.time_utc)) / (b.time_utc - a.time_utc);
  }
  return null;
}
const outlookOf = (B) => (Array.isArray(B?.outlook) ? B.outlook : []).filter((h) => h && num(h.time_utc)).sort((a, b) => a.time_utc - b.time_utc);
function outlookFrom(c, B) { const from = hourFrom(c); return outlookOf(B).filter((h) => hourOf(h.time_utc) >= from); }
const relKey = (r) => (typeof r === 'string' ? r.replace('-', '_') : null);
const relWord = (c, r) => { const k = { onshore: 'wind_onshore', offshore: 'wind_offshore', cross_shore: 'wind_cross_shore' }[relKey(r)]; return k ? c.t(k) : ''; };
const relTone = (P, r) => ({ onshore: P.orange, offshore: P.vert, cross_shore: P.t2 })[relKey(r)] || P.t2;
// The verdict of the activities for an hour (`good`, `possible`, `poor`), else null.
function verdictAt(B, id, t) {
  const a = (Array.isArray(B?.activities?.activities) ? B.activities.activities : []).find((x) => x && x.id === id);
  const h = (Array.isArray(a?.hours) ? a.hours : []).find((x) => x && num(x.time_utc) && hourOf(x.time_utc) === hourOf(t));
  return QUALITY_TONE_OF_VERDICT[h?.verdict] ? h.verdict : null;
}
const QUALITY_TONE_OF_VERDICT = { good: 'vert', possible: 'jaune', poor: 'rouge' };
const pointsTone = (P, p, of) => (!num(p) || !num(of) || of <= 0 ? P.t3 : p / of >= 0.7 ? P.vert : p / of >= 0.45 ? P.jaune : P.rouge);

// The tabs of the beaches, the same as the Sea page's (a star keeps the beach shown), and what the page needs of the beach.
function beachFrame(c) {
  const list = beachList(c.config, c.data, c.spots), chosen = beachesOf(c.config).length > 0;
  const B = c.beach, ready = !!(B && (B.forecast || B.activities));
  if (!list.length || c.beachError === 'unknown_command' || (!chosen && !ready)) return { none: `<div class="vide">${c.t('bf_none')}</div>` };
  const i = clamp(c.config._beach || 0, 0, list.length - 1), name = (ready && B.spot?.name) || beachName(c, list[i], i);
  const chipName = (x, j) => (j === i && ready && B.spot?.name ? shortBeach(B.spot.name) : shortBeach(x.name)) || c.t('beach_n', { n: j + 1 });
  const starred = !!(c.keptReady && list[i]?.id);
  const tab = (x, j) => `<button role="tab" aria-selected="${j === i}" class="sch${j === i ? ' on' : ''}" data-beach="${j}">${esc(chipName(x, j))}</button>`;
  const tabs = list.length > 1 || starred ? `<div class="schs" role="tablist">${list.map((x, j) => (j === i && starred ? `<span class="schx">${tab(x, j)}${keepButton(c, x.id, true)}</span>` : tab(x, j))).join('')}</div>` : '';
  if (!ready) return { none: `${tabs}<div class="bh"><div class="bht"><b>${esc(name)}</b></div></div><div class="vide">${c.beachError || B ? c.t('error') : c.t('loading')}</div>` };
  const H0 = beachHours(c, B).find(h => hourOf(h.time_utc) === hourFrom(c));
  const O0 = outlookFrom(c, B).find(h => hourOf(h.time_utc) === hourFrom(c));
  return { B, name, tabs, spot: B.spot || {}, H0, O0, floor: seabedOf(B, c.seaTab === 'surf' ? c.seaProfile : undefined) };
}
// A tile of the beach (the markup of the Sea page's).
function beachTile(c, k, v, d, col = c.P.texte, deg = null, tip = '') {
  return `<div class="bt"${tip ? ` title="${esc(tip)}"` : ''}><span class="k">${k}</span><b class="v" style="color:${col}">${num(deg) ? arrow(13, deg, col) : ''}<span>${v}</span></b>${d ? `<span class="d">${d}</span>` : ''}</div>`;
}
const compassOf = (c, deg) => (num(deg) ? c.t('part_dirs')[c.sector(deg)] : '');

// ---- the drawings
// The round of the site's map: the line of the beach (the sea on its side), the arrow of the swell and the dashed one of the wind,
// each turned to where it comes from.
function seaRose(c, facing, swell, wind, size) {
  const P = c.P, lab = (deg, t) => { const a = (deg * Math.PI) / 180; return `<text x="${r1(60 + 55 * Math.sin(a))}" y="${r1(60 - 55 * Math.cos(a) + 4)}" text-anchor="middle" font-size="10" font-weight="700" fill="${P.t3}">${t}</text>`; };
  const d = c.t('part_dirs');
  let s = `<svg viewBox="0 0 120 120" width="${size}" height="${size}" role="img" aria-label="${esc(c.t('sf_faces', { d: compassOf(c, facing), deg: Math.round(facing) }))}" style="flex:none"><circle cx="60" cy="60" r="46" fill="none" stroke="${P.filet}" stroke-width="1.5"/>`;
  s += lab(0, d[0]) + lab(90, d[2]) + lab(180, d[4]) + lab(270, d[6]);
  if (num(facing)) s += `<g transform="rotate(${facing} 60 60)"><path d="M14 60 A46 46 0 0 1 106 60 Z" fill="${P.pluie}" fill-opacity=".22"/><path d="M14 60 H106" stroke="${P.texte}" stroke-width="3" stroke-linecap="round"/></g>`;
  if (num(wind)) s += `<g transform="rotate(${wind} 60 60)"><path d="M60 12 V40 M54 34 L60 41 L66 34" fill="none" stroke="${P.vent}" stroke-width="2" stroke-dasharray="4 3" stroke-linecap="round" stroke-linejoin="round"/></g>`;
  if (num(swell)) s += `<g transform="rotate(${swell} 60 60)"><path d="M60 10 V54 M53 46 L60 55 L67 46" fill="none" stroke="${P.pluie}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/></g>`;
  return `${s}</svg>`;
}
// The note of the hour as a ring.
function scoreRing(c, pts, of, size) {
  const P = c.P, R = 21, col = pointsTone(P, pts, of), a = 2 * Math.PI * R * clamp(pts / of, 0, 1);
  return `<svg viewBox="0 0 50 50" width="${size}" height="${size}" aria-hidden="true"><circle cx="25" cy="25" r="${R}" fill="none" stroke="${P.filet}" stroke-width="5"/><circle cx="25" cy="25" r="${R}" fill="none" stroke="${col}" stroke-width="5" stroke-linecap="round" stroke-dasharray="${r1(a)} 999" transform="rotate(-90 25 25)"/></svg>`;
}
// The beach in section: the sea floor (sand), the water at the tide of now, the waves where they break (surf) or the sand left dry
// (beach). `o`: { Z, tide, hs (surf), d0, d1, top, bottom, label, foot (beach) }.
function beachCut(c, w, h, o) {
  const P = c.P, Z = o.Z, d0 = o.d0, d1 = o.d1, yT = o.top, yB = o.bottom, surf = o.mode === 'surf';
  const X = (d) => ((d - d0) / (d1 - d0)) * w, Y = (m) => ((yT - m) / (yT - yB)) * h, id = uid(), fs = w > 400 ? 12.5 : 11.5;
  const step = Math.max(1, Math.round((d1 - d0) / 160));
  const xb = surf ? breakAt(Z, o.tide, o.hs) : null, xs = waterlineAt(Z, o.tide, num(o.foot) ? o.foot : Math.max(d0, 0), d1);
  // the surface: a swell that grows steeper as the water gets shallow, and breaks at xb
  const pts = [];
  for (let d = d0; d <= d1; d += step) {
    let y = o.tide;
    if (surf && xb !== null) {
      const z = Z(d), dep = Math.max(o.tide - (z ?? o.tide - 6), 0.3), a = o.hs / 2;
      if (d >= xb) { const sh = Math.min(1.5, Math.pow(Math.max((o.hs * 1.6) / dep, 1), 0.25)), ph = ((d - xb) / 72) * 2 * Math.PI; y += a * sh * (Math.cos(ph) + 0.3 * Math.cos(2 * ph)) * clamp(1 - (d - xb) / 380 + 0.35, 0.5, 1); }
      else if (xs !== null) y += o.hs * 0.2 * clamp((d - xs) / Math.max(xb - xs, 1), 0, 1) * (0.6 + 0.4 * Math.sin(d * 0.4));
    } else y += 0.05 * Math.sin(d * 0.25);
    pts.push([d, y]);
  }
  let s = `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="${esc(o.aria)}"><clipPath id="${id}"><rect width="${w}" height="${h}" rx="12"/></clipPath><g clip-path="url(#${id})"><rect width="${w}" height="${h}" fill="${P.pluie}" fill-opacity=".07"/>`;
  s += `<path d="M0 ${h} ${pts.map((p) => `L${r1(X(p[0]))} ${r1(Y(p[1]))}`).join(' ')} L${w} ${h} Z" fill="${P.pluie}" fill-opacity=".45"/>`;
  if (surf && xb !== null && xs !== null) {
    const foam = pts.filter((p) => p[0] >= xs && p[0] <= xb);
    if (foam.length > 2) {
      const top = foam.map((p) => `${r1(X(p[0]))} ${r1(Y(p[1]) - h * 0.02 * clamp((p[0] - xs) / Math.max(xb - xs, 1), 0, 1) - 3)}`).join(' L');
      s += `<path d="M${top} L${foam.slice().reverse().map((p) => `${r1(X(p[0]))} ${r1(Y(p[1]))}`).join(' L')} Z" fill="#fff" fill-opacity=".7"/>`;
    }
  }
  s += `<path d="M${pts.map((p) => `${r1(X(p[0]))} ${r1(Y(p[1]))}`).join(' L')}" fill="none" stroke="${P.pluie}" stroke-width="2"/>`;
  // the sand: segments where the survey has a value, a gap left open
  let run = [];
  const flush = () => {
    if (run.length > 1) s += `<path d="M${r1(X(run[0][0]))} ${h} ${run.map((p) => `L${r1(X(p[0]))} ${r1(Y(p[1]))}`).join(' ')} L${r1(X(run[run.length - 1][0]))} ${h} Z" fill="${SAND.dry}" fill-opacity=".92"/><path d="M${run.map((p) => `${r1(X(p[0]))} ${r1(Y(p[1]))}`).join(' L')}" fill="none" stroke="${SAND.top}" stroke-width="2"/>`;
    run = [];
  };
  for (let d = d0; d <= d1; d += step) { const z = Z(d); if (z === null) flush(); else run.push([d, z]); }
  flush();
  const yy = (m) => r1(Y(m));
  if (surf) {
    if (xb !== null) {
      const bx = X(xb), end = bx > w * 0.62, tx = end ? bx - 8 : bx + 8, zb = Z(xb);
      s += `<line x1="${r1(bx)}" x2="${r1(bx)}" y1="${r1(h * 0.1)}" y2="${zb === null ? h : yy(zb)}" stroke="${P.orange}" stroke-width="2" stroke-dasharray="5 5"/>`;
      s += `<text x="${r1(tx)}" y="${r1(h * 0.1 + fs + 2)}" text-anchor="${end ? 'end' : 'start'}" font-size="${fs + 1}" font-weight="700" fill="${P.texte}">${c.t('sf_breaks_at', { m: xb })}</text>`;
    } else {
      // A sentence longer than the section is written on two lines, cut at a space.
      const words = c.t('sf_breaks_none').split(' '), room = Math.max(10, Math.floor((w - 16) / (fs * 0.56))), lines = [''];
      words.forEach((x) => { const last = lines.length - 1; if (lines[last] && (lines[last] + ' ' + x).length > room) lines.push(x); else lines[last] = lines[last] ? lines[last] + ' ' + x : x; });
      lines.forEach((l, i) => { s += `<text x="${r1(w / 2)}" y="${r1(h * 0.14 + i * (fs + 3))}" text-anchor="middle" font-size="${fs}" font-weight="700" fill="${P.texte}">${l}</text>`; });
    }
  } else {
    const lv = (m, t, above) => `<line x1="0" x2="${w}" y1="${yy(m)}" y2="${yy(m)}" stroke="${P.t3}" stroke-opacity=".6" stroke-dasharray="6 6"/><text x="${w - 10}" y="${r1(Y(m) + (above ? -6 : fs + 3))}" text-anchor="end" font-size="${fs}" fill="${P.texte}" font-weight="600" stroke="var(--vc-carte)" stroke-width="3" paint-order="stroke">${t}</text>`;
    if (num(o.high)) s += lv(o.high, c.t('pl_high_level', { v: c.fmt(o.high, 1) }), true);
    if (num(o.low)) s += lv(o.low, c.t('pl_low_level', { v: c.fmt(o.low, 1) }), false);
    if (xs !== null) s += `<circle cx="${r1(X(xs))}" cy="${yy(o.tide)}" r="6" fill="${P.orange}" stroke="${P.sur}" stroke-width="2"/><text x="${r1(clamp(X(xs) + 12, 0, w - fs * 10))}" y="${r1(Y(o.tide) - 12)}" font-size="${fs + 1}" font-weight="700" fill="${P.texte}" stroke="var(--vc-carte)" stroke-width="3" paint-order="stroke">${c.t(c.future ? 'marine_level' : 'pl_tide_now', { t: c.hm(c.now), v: c.fmt(o.tide, 1) })}</text>`;
    if (num(o.foot) && xs !== null && X(xs) - X(o.foot) > 14) {
      const y = Y(DUNE_FOOT_M + 0.3), a = X(o.foot), b = X(xs);
      s += `<path d="M${r1(a)} ${r1(y - 6)}V${r1(y + 6)}M${r1(b)} ${r1(y - 6)}V${r1(y + 6)}M${r1(a)} ${r1(y)}H${r1(b)}" stroke="${P.texte}" stroke-width="2.2" fill="none"/>`;
      s += `<text x="${r1(a)}" y="${r1(y - 10)}" font-size="${fs + 2}" font-weight="800" fill="${P.texte}" stroke="var(--vc-carte)" stroke-width="3" paint-order="stroke">${c.t('pl_sand_of', { m: Math.round(xs - o.foot) })}</text>`;
    }
  }
  s += `<text x="10" y="${h - 9}" font-size="${fs - 1}" font-weight="700" letter-spacing=".6" fill="${P.t2}">${esc(o.label)}</text>`;
  return `${s}</g></svg>`;
}
// The 72 hours of the surf: a bar an hour for the height of the swell, in the colour of the note of Vigie (the daylight full, the
// night pale), the tide as a line, the night as bands, the best hour of the daylight marked.
function surfFrieze(c, hours, w, h) {
  if (hours.length < 6) return '';
  const P = c.P, n = hours.length, bw = w / n, top = 30, bot = h - 20, hsMax = Math.max(2.5, ...hours.map((x) => (num(x.swell_m) ? x.swell_m : 0))) * 1.08;
  let best = -1, bi = -1, bars = '', tide = '', ticks = '';
  const tides = hours.map((x) => x.tide_m).filter(num), tMin = Math.min(...tides, -1), tMax = Math.max(...tides, 1);
  hours.forEach((x, i) => {
    const bh = num(x.swell_m) ? clamp(x.swell_m / hsMax, 0.03, 1) * (bot - top) : 0, col = pointsTone(P, x.points, x.out_of), day = x.daylight !== false;
    if (bh) bars += `<rect x="${r1(i * bw + 0.6)}" y="${r1(bot - bh)}" width="${r1(Math.max(bw - 1.2, 1))}" height="${r1(bh)}" rx="1.5" fill="${col}" fill-opacity="${day ? 0.95 : 0.38}"/>`;
    const share = num(x.points) && num(x.out_of) && x.out_of > 0 ? x.points / x.out_of : -1;
    if (day && x.daylight === true && share > best) { best = share; bi = i; }
    if (num(x.tide_m)) tide += `${tide ? 'L' : 'M'}${r1(i * bw + bw / 2)} ${r1(bot - ((x.tide_m - tMin) / (tMax - tMin)) * (bot - top))}`;
    const d = c.local(x.time_utc);
    if (i === 0 || d.getUTCHours() === 0) ticks += `<line x1="${r1(i * bw)}" x2="${r1(i * bw)}" y1="${top - 6}" y2="${bot + 3}" stroke="${P.filet}"/><text x="${r1(i * bw + 3)}" y="${h - 5}" font-size="11" font-weight="700" fill="${P.t3}">${c.dayName(c.dayKey(x.time_utc))}</text>`;
  });
  let star = '';
  if (bi >= 0 && best >= 0) { const bx = bi * bw + bw / 2, tt = hours[bi].time_utc; star = `<path d="M${r1(bx)} ${top - 4}l-5 -9h10Z" fill="${P.orange}"/><text x="${r1(clamp(bx, 60, w - 60))}" y="${top - 16}" text-anchor="middle" font-size="12" font-weight="700" fill="${P.orange}">${c.t('sf_best', { t: `${c.dayName(c.dayKey(tt))} ${c.hourOnly(tt)}` })}</text>`; }
  return `<svg viewBox="0 0 ${r1(w)} ${h}" width="${r1(w)}" height="${h}" role="img" aria-label="${esc(c.t('sf_out_k'))}">${ticks}${bars}<path d="${tide}" fill="none" stroke="${P.t2}" stroke-width="1.5" stroke-opacity=".8"/>${star}</svg>`;
}
// Old dashboards may still name the two standalone pages. Keep the requested starting view.
function marineConfig(config) {
  const page = (p) => p === 'surf' || p === 'plage' ? 'sea' : p;
  const result = { ...config };
  if (Array.isArray(config.pages)) result.pages = [...new Set(config.pages.map(page))];
  if (config.start_page) result.start_page = page(config.start_page);
  return result;
}

// One time axis per beach, joining forecasts by UTC, never by position in a list: the 72 hours of the outlook, from the hour under way.
const MARINE_HOURS = 72;
function marineHours(c) {
  const B = c.beach, byTime = new Map(), start = hourFrom(c);
  const add = (hours, key) => {
    for (const h of Array.isArray(hours) ? hours : []) {
      if (!num(h?.time_utc)) continue;
      const t = hourOf(h.time_utc);
      if (t < start || t >= start + MARINE_HOURS * 3600) continue;
      if (!byTime.has(t)) byTime.set(t, { t });
      byTime.get(t)[key] = h;
    }
  };
  add(B?.weather?.hourly, 'air');
  add(B?.forecast?.hours, 'sea');
  add(B?.outlook, 'out');
  return [...byTime.values()].sort((a, b) => a.t - b.t);
}

// The 72 hours of the beach on one ribbon, under the one cursor of the Sea page: the tide (high and low waters, the coefficients where
// they are estimated, the hours of the baines in orange), the swell an hour a bar in the colour of the note of Vigie, the wind and its
// gusts, the nights as bands. Everything stands at its own time (the axis is the hours of `c.hours`, each bar one hour wide, centred on
// it); a value the API did not give for an hour is a gap, never a line drawn across it.
function marineRibbon(c, index) {
  const hours = c.hours, n = hours.length, B = c.beach, P = c.P, w = c.W, wide = c.wide;
  const a0 = hours[0].t - 1800, span = hours[n - 1].t + 1800 - a0, X = (t) => ((t - a0) / span) * w, bw = (3600 / span) * w;
  const out = (h) => h.out || {}, tides = hours.map((h) => out(h).tide_m);
  const hasTide = tides.filter(num).length >= 6, hasSwell = hours.some((h) => num(out(h).swell_m));
  const winds = hours.map((h) => out(h).wind_kmh), gusts = hours.map((h) => out(h).gust_kmh), hasWind = winds.some(num) || gusts.some(num);
  // The swell has a row for its word above its bars, as the wind has above its curve: the tallest bars went over "Swell (m)"
  // (a swell of 8 m, 2026-12-20). The scene above gave back the 10 px (`.mc-scene`), so the Beach tab still fits the card.
  const dayH = 15, tideH = hasTide ? (wide ? 80 : 72) : 0, swellH = hasSwell ? (wide ? 48 : 46) : 0, windH = hasWind ? (wide ? 38 : 36) : 0, axisH = 14;
  const tTop = dayH, sTop = tTop + tideH, wTop = sTop + swellH, bottom = wTop + windH, H = bottom + axisH;
  // A word centred on x, moved to start or end at the edge when it would go past it (about 0.6 of the size a letter, halved).
  const word = (t, x, y, size, weight, fill, extra = '') => {
    const half = String(t).replace(/&nbsp;/g, ' ').length * size * 0.31 + 2, anchor = x - half < 1 ? 'start' : x + half > w - 1 ? 'end' : 'middle';
    return `<text x="${r1(anchor === 'start' ? Math.max(x - half, 1) : anchor === 'end' ? Math.min(x + half, w - 1) : x)}" y="${r1(y)}" text-anchor="${anchor}" font-size="${size}" font-weight="${weight}" fill="${fill}"${extra}>${t}</text>`;
  };
  const halo = `stroke="var(--vc-carte)" stroke-width="3" paint-order="stroke"`, fs = wide ? 12 : 11;
  let s = '';
  // the days: a line at each midnight (of the beach) and its name
  hours.forEach((h, i) => {
    const d = c.local(h.t);
    if (i === 0 || d.getUTCHours() === 0) {
      const x = i === 0 ? 0 : X(h.t);
      if (i) s += `<line x1="${r1(x)}" x2="${r1(x)}" y1="0" y2="${bottom}" stroke="${P.filet}"/>`;
      s += `<text x="${r1(x + 3)}" y="${dayH - 4}" font-size="${fs}" font-weight="700" fill="${c.dayKey(h.t) === c.dayKey(c.now) ? P.accent : P.t2}">${c.dayName(c.dayKey(h.t))}</text>`;
    }
  });
  // the nights
  hours.forEach((h) => { if (out(h).daylight === false) s += `<rect x="${r1(X(h.t - 1800))}" y="${tTop}" width="${r1(bw + 0.4)}" height="${bottom - tTop}" fill="${P.t3}" fill-opacity=".13"/>`; });
  // the tide
  const ex = extremesOf(B).filter((e) => num(e.height_m) && e.time_utc >= a0 && e.time_utc <= a0 + span);
  let tideY = null;
  if (hasTide) {
    const vs = [...tides.filter(num), ...ex.map((e) => e.height_m)], lo = Math.min(...vs), hi = Math.max(...vs), top = tTop + 17, bot = sTop - 19;
    const Y = (v) => bot - ((v - lo) / Math.max(hi - lo, 0.5)) * (bot - top);
    if (onBaineCoast(B?.spot)) {
      ex.filter((e) => e.kind === 'low').forEach((e) => {
        const a = clamp(e.time_utc - 3 * 3600, a0, a0 + span), b = clamp(e.time_utc + 3 * 3600, a0, a0 + span);
        if (b > a) s += `<rect x="${r1(X(a))}" y="${tTop}" width="${r1(X(b) - X(a))}" height="${tideH}" fill="${P.orange}" fill-opacity=".28"/>`;
      });
    }
    // runs of hours in a row: a gap in the tide is a gap in the line
    const runs = [];
    hours.forEach((h, i) => {
      if (!num(tides[i])) return;
      const run = runs[runs.length - 1], p = { x: X(h.t), y: Y(tides[i]) };
      if (run && h.t - run.t === 3600) { run.pts.push(p); run.t = h.t; } else runs.push({ pts: [p], t: h.t });
    });
    runs.filter((r) => r.pts.length > 1).forEach((r) => {
      const line = smooth(r.pts);
      s += `<path d="${line} L${r1(r.pts[r.pts.length - 1].x)} ${sTop} L${r1(r.pts[0].x)} ${sTop} Z" fill="${P.pluie}" fill-opacity=".14"/><path d="${line}" fill="none" stroke="${P.pluie}" stroke-width="2.4"/>`;
    });
    // the high and low waters (the hour under the word), and the coefficients, each beside the high water it belongs to
    let lastHigh = -1e9, lastLow = -1e9, highEnd = -1e9, lowEnd = -1e9;
    // On a phone the French hour drops its minutes ("PM 8 h"); the English one keeps them: "HW 20:22" is as long as "HW 20:00", which
    // was wrong by up to 59 minutes.
    const gap = wide ? 78 : 50, name = (e) => `${c.t(e.kind === 'high' ? 'high_short' : 'low_short')} ${wide || c.lang !== 'fr' ? c.hm(e.time_utc) : c.hourOnly(e.time_utc)}`;
    // The key of the baines is top right: a word of the tide that would fall under it is left out, its dot stays (the third day,
    // whose high and low waters the ribbon now has, put "HW 09:33" under "rip currents in orange" at 300 and 400 px).
    const key = onBaineCoast(B?.spot) ? c.t('pl_baines_key') : '', keyL = key ? w - 3 - key.length * (fs - 1) * 0.62 - 4 : w + 1, keyY = tTop + 11;
    ex.forEach((e) => {
      const x = X(e.time_utc), y = Y(e.height_m), high = e.kind === 'high', ly = high ? y - 7 : y + 15;
      s += `<circle cx="${r1(x)}" cy="${r1(y)}" r="3.5" fill="${P.texte}"/>`;
      // Its box as `word` places it: a word that would touch the one before it is left out too (a word set at the left edge
      // reaches further right than its hour, "HW 07:55" touched "HW 20:22" at 340 and 400 px).
      const half = name(e).replace(/&nbsp;/g, ' ').length * fs * 0.31 + 2, left = x - half < 1 ? 1 : x + half > w - 1 ? w - 1 - 2 * half : x - half;
      if (x - (high ? lastHigh : lastLow) < gap || left < (high ? highEnd : lowEnd) + 3) return;
      if (left + 2 * half > keyL && ly > keyY - fs && ly - fs < keyY) return;
      if (high) { lastHigh = x; highEnd = left + 2 * half; } else { lastLow = x; lowEnd = left + 2 * half; }
      s += word(name(e), x, ly, fs, 700, P.texte, ` ${halo}`);
    });
    const highs = ex.filter((e) => e.kind === 'high');
    (Array.isArray(B?.activities?.tide?.coefficients_estimated) ? B.activities.tide.coefficients_estimated : []).forEach((k) => {
      if (!k || !num(k.brest_high_water_utc) || !num(k.value)) return;
      const near = highs.reduce((a, e) => (!a || Math.abs(e.time_utc - k.brest_high_water_utc) < Math.abs(a.time_utc - k.brest_high_water_utc) ? e : a), null);
      if (!near || Math.abs(near.time_utc - k.brest_high_water_utc) > 5 * 3600) return;
      s += word(`${c.t('coef_short')}${k.value}`, X(near.time_utc), Y(near.height_m) + 16, fs, 700, P.pluie, ` ${halo}`);
    });
    if (key) s += `<text x="${w - 3}" y="${keyY}" text-anchor="end" font-size="${fs - 1}" font-weight="700" fill="${P.orange}" ${halo}>${key}</text>`;
    s += `<line x1="0" x2="${w}" y1="${sTop}" y2="${sTop}" stroke="${P.filet}"/>`;
    tideY = Y;
  }
  // the swell
  if (hasSwell) {
    const hsMax = Math.max(2.5, ...hours.map((h) => (num(out(h).swell_m) ? out(h).swell_m : 0))) * 1.08, room = swellH - fs - 6;
    s += `<text x="3" y="${sTop + 12}" font-size="${fs - 1}" font-weight="700" fill="${P.t2}" ${halo}>${c.t('ribbon_swell')}</text>`;
    hours.forEach((h) => {
      const o = out(h);
      if (!num(o.swell_m)) return;
      const bh = clamp(o.swell_m / hsMax, 0.03, 1) * room;
      s += `<rect x="${r1(X(h.t - 1800) + 0.5)}" y="${r1(wTop - 2 - bh)}" width="${r1(Math.max(bw - 1, 1))}" height="${r1(bh)}" rx="1.5" fill="${pointsTone(P, o.points, o.out_of)}" fill-opacity="${o.daylight !== false ? 0.95 : 0.38}"/>`;
    });
    s += `<line x1="0" x2="${w}" y1="${wTop}" y2="${wTop}" stroke="${P.filet}"/>`;
  }
  // the wind and its gusts
  let windY = null;
  if (hasWind) {
    const top = wTop + 14, bot = bottom - 4, max = Math.max(1, ...winds.filter(num), ...gusts.filter(num));
    windY = (v) => bot - (v / max) * (bot - top);
    s += `<text x="3" y="${wTop + 12}" font-size="${fs - 1}" font-weight="700" fill="${P.t2}" ${halo}>${c.t('ribbon_wind')}</text>`;
    [[gusts, P.orange, ' stroke-dasharray="3 3" stroke-width="1.6"'], [winds, P.vent, ' stroke-width="2.2"']].forEach(([values, col, extra]) => {
      let d = '', prev = null;
      hours.forEach((h, i) => {
        if (!num(values[i])) { prev = null; return; }
        d += `${prev !== null && h.t - prev === 3600 ? 'L' : 'M'}${r1(X(h.t))} ${r1(windY(values[i]))}`;
        prev = h.t;
      });
      if (d) s += `<path d="${d}" fill="none" stroke="${col}"${extra} stroke-linejoin="round"/>`;
    });
  }
  // the hours
  const every = (3600 * 6 / span) * w >= 44 ? 6 : 12;
  hours.forEach((h) => { if (c.local(h.t).getUTCHours() % every === 0) s += word(c.hourOnly(h.t), X(h.t), H - 3, fs - 1, 700, P.t3); });
  // now (dotted) and the one cursor
  const nowX = c.now >= a0 && c.now <= a0 + span ? X(c.now) : null, cur = hours[index], cx = X(cur.t);
  if (nowX !== null) s += `<line x1="${r1(nowX)}" x2="${r1(nowX)}" y1="${tTop - 2}" y2="${bottom}" stroke="${P.t2}" stroke-width="1.5" stroke-dasharray="2 3"/>`;
  s += `<line x1="${r1(cx)}" x2="${r1(cx)}" y1="0" y2="${bottom}" stroke="${P.accent}" stroke-width="2.2"/>`;
  if (tideY && num(tides[index])) s += `<circle cx="${r1(cx)}" cy="${r1(tideY(tides[index]))}" r="5" fill="${P.accent}" stroke="${P.sur}" stroke-width="2"/>`;
  if (windY && num(winds[index])) s += `<circle cx="${r1(cx)}" cy="${r1(windY(winds[index]))}" r="4" fill="${P.vent}" stroke="${P.sur}" stroke-width="2"/>`;
  return { svg: `<svg viewBox="0 0 ${r1(w)} ${H}" width="${r1(w)}" height="${H}" role="img" aria-label="${esc(c.t('ribbon_k'))}">${s}</svg>`, H, bw, tTop };
}
// The ribbon with its pill (the chosen time and its two arrows, one hour each) and the native range laid over it: a finger or a key moves
// the one cursor. The range has an hour of the axis per step and its thumb under the middle of the bar of that hour.
function marineRibbonView(c, index, time) {
  const r = marineRibbon(c, index), n = c.hours.length, pill = c.wide ? 142 : 132, cx = ((c.hours[index].t - (c.hours[0].t - 1800)) / (n * 3600)) * c.W;
  const arrow = (step, glyph, key, off) => `<button type="button" data-marine-step="${step}" aria-label="${c.t(key)}"${off ? ' disabled' : ''}>${glyph}</button>`;
  // The pill stops before the "Now" button, which is on the right of the same row.
  const left = clamp(cx - pill / 2, 0, Math.max(0, c.W - pill - NOW_BUTTON));
  return `<div class="mc-cur" style="left:${r1(left)}px;width:${pill}px">${arrow(-1, '\u25C0', 'marine_prev', index === 0)}<output>${time}</output>${arrow(1, '\u25B6', 'marine_next', index === n - 1)}</div>${r.svg}`;
}
const NOW_BUTTON = 92;
function marineRibbonBox(c, index, time) {
  const n = c.hours.length, inset = r1(50 / n);
  return `<div class="mc-time"><button type="button" class="mc-now" data-marine-hour="0">${c.t('mp_now')}</button>` +
    `<div class="mc-rv">${marineRibbonView(c, index, time)}</div>` +
    `<input class="mc-rin" type="range" min="0" max="${n - 1}" step="1" value="${index}" data-marine-range aria-label="${c.t('marine_time')}" aria-valuetext="${time.replace(/&nbsp;/g, ' ')}" style="left:${inset}%;right:${inset}%;width:auto">` +
    `</div>`;
}

function marineTable(c, hours, windOnly = false) {
  if (!hours.length) return '';
  const speed = (v) => num(v) ? c.fmt(v / (windOnly && c.knots ? 1.852 : 1), 1) : null;
  const unit = windOnly && c.knots ? c.t('marine_kn') : c.t('kmh');
  const val = (n, d) => num(n) ? c.fmt(n, d) : null;
  const rows = [
    ...(!windOnly ? [
      [cap(c.t('air_k')), '°C', h => val(h.air?.temp_c, 1), h => ['temp', h.air?.temp_c]],
      [c.t('pl_rain_k'), 'mm', h => val(h.air?.precipitation_mm, 1), h => ['rain', num(h.air?.precipitation_mm) ? Math.round(h.air.precipitation_mm * 10) / 10 : null]], // the step of the figure as written
    ] : [[c.t('marine_dir'), '°', h => val(h.sea?.wind?.from_deg ?? h.out?.wind_deg, 0)]]),
    [c.t('wind_k'), unit, h => speed(h.sea?.wind?.speed_kmh ?? h.out?.wind_kmh), h => ['wind', h.sea?.wind?.speed_kmh ?? h.out?.wind_kmh]],
    [cap(c.t('gusts')), unit, h => speed(h.sea?.wind?.gust_kmh ?? h.out?.gust_kmh), h => ['gust', h.sea?.wind?.gust_kmh ?? h.out?.gust_kmh]],
    [c.t('waves'), 'm', h => val(h.sea?.waves?.height_m ?? h.out?.waves_m, 2), h => ['waves', h.sea?.waves?.height_m ?? h.out?.waves_m]],
    [c.t('tide'), 'm', h => val(h.sea?.tide?.height_m ?? h.out?.tide_m, 2)],
  ].filter(([, , read]) => hours.some(h => read(h) !== null));
  if (!rows.length) return '';
  // The Beach page's table is centred on the chosen hour: an odd number of columns (9 at most, 5 on a phone), stopped at the ends of the 72 hours.
  let n = windOnly ? Math.max(3, Math.floor((c.W - 100) / 54)) : clamp(Math.floor((c.W - 100) / 50), 3, c.wide ? 9 : 5);
  if (!windOnly && !(n % 2)) n--;
  n = Math.min(hours.length, n);
  const start = clamp(c.seaIndex - Math.floor(n / 2), 0, Math.max(0, hours.length - n));
  const shown = hours.slice(start, start + n);
  const col = (h, i) => {
    const picked = i + start === c.seaIndex, code = h.air?.weather_code;
    const weather = !windOnly && num(code) ? icon(c.P, atNight(wmoKind(code), h.air.is_day), 24) : '';
    return `<button type="button" data-marine-hour="${i + start}" aria-pressed="${picked}" aria-label="${c.dayName(c.dayKey(h.t))} ${c.hourOnly(h.t)}"><b>${c.hourOnly(h.t)}</b>${windOnly ? '' : `<span class="mc-sky">${weather}</span>`}${rows.map(([, , read, scale]) => `<span>${(scale ? toned(c, read(h), ...scale(h)) : read(h)) ?? ''}</span>`).join('')}</button>`;
  };
  return `<div class="mc-hours" style="grid-template-columns:max-content repeat(${shown.length},minmax(0,1fr))"><div><b>${c.t('marine_time')}</b>${windOnly ? '' : '<span class="mc-sky"></span>'}${rows.map(([k, u]) => `<span>${k} <small>${u}</small></span>`).join('')}</div>${shown.map(col).join('')}</div>`;
}

// Original vector scenery. The sky follows the weather code and daylight of the selected hour.
// The grounds of the text of the scene of the beach: its navy veil (`.mc-scene:before`, 95 % at the left edge, 60 % at the middle)
// at 70 %, where it is a third of the way across (the air's temperature on a phone's card is at 31 %), over the light end of each
// of its skies and over the sea.
const SCENE_GROUNDS = ['#ffdda3', '#bed3d9', '#90769a', '#40b7b2'].map((s) => mix(s, '#06203b', 0.7));
function seaPanorama(c, F, air, state, sub) {
  const id = uid(), code = air.weather_code, night = air.is_day === false || F.H0?.daylight === false || F.O0?.daylight === false;
  const wet = air.precipitation_mm > 0, clear = num(code) && code <= 1;
  const sky = night ? ['#122d54', '#90769a'] : clear ? ['#267fc2', '#ffdda3'] : ['#50738e', '#bed3d9'];
  const label = num(code) ? WMO[c.lang]?.[code] : null;
  // The scene is dark in both themes (white text on a navy veil): its temperatures in the dark theme's colours, as the drawn sky,
  // made to read on the veil where the text is (`SCENE_GROUNDS`).
  const deg = (t, digits = 0) => `<span style="color:${readableOn(tempColour(PALETTES.dark, t, digits), SCENE_GROUNDS)}">${c.fmt(t, digits)}°</span>`;
  const headline = [label && esc(label), num(air.temp_c) ? deg(air.temp_c, 1) : ''].filter(Boolean).join(' · ');
  const waves = F.H0?.waves || { height_m: F.O0?.waves_m }, wind = F.H0?.wind || { gust_kmh: F.O0?.gust_kmh };
  const details = [num(air.feels_like_c) && c.t('feels', { t: deg(air.feels_like_c) }), num(air.precipitation_mm) && `${c.fmt(air.precipitation_mm, 1)} mm/h`].filter(Boolean);
  const sea = [state && c.t('pl_sea', { w: c.t(`sea_${state}`) }), num(waves?.height_m) && `${c.fmt(waves.height_m, 2)} m`, num(waves?.period_s) && `${c.fmt(waves.period_s, 1)} s`].filter(Boolean);
  const gust = num(wind?.gust_kmh) ? c.t('mp_wind_gusts', { s: `${c.fmt(wind.gust_kmh)} ${c.t('kmh')}` }) : '';
  const draw = (n, f) => Array.from({ length: n }, (_, i) => f(i)).join('');
  return `<div class="mc-scene"><svg aria-hidden="true" viewBox="0 0 720 180" preserveAspectRatio="xMaxYMid slice">
    <defs><linearGradient id="${id}" x2="0" y2="1"><stop stop-color="${sky[0]}"/><stop offset="1" stop-color="${sky[1]}"/></linearGradient>
    <linearGradient id="${id}w" x2="0" y2="1"><stop stop-color="#155581"/><stop offset="1" stop-color="#40b7b2"/></linearGradient></defs>
    <path fill="url(#${id})" d="M0 0H720V106H0Z"/>
    ${clear && !wet && !night && (air.is_day === true || F.H0?.daylight === true) ? '<circle cx="595" cy="50" r="36" fill="#ffecad" opacity=".3"/><circle cx="595" cy="50" r="21" fill="#fff6ce"/>' : ''}
    ${draw(6, i => `<path transform="translate(${i * 157 - 95} ${18 + i * 41 % 54})" fill="#e1edf8" opacity="${clear ? .14 : .45}" d="M0 0q28 -8 48 -7q38 -32 70 -6q20 -5 39 5l54 8Z"/>`)}
    <path d="M350 102L447 95L479 97L543 88L585 92L660 75H720V115H0Z" fill="#41647b"/><path d="M0 102H720V180H0Z" fill="url(#${id}w)"/>
    ${draw(68, i => `<path d="M${i * 73 % 710} ${104 + i * 43 % 70}h${10 + i % 39}" stroke="#ddffff" opacity=".38"/>`)}
    ${draw(4, i => `<path transform="translate(${i * 33} ${108 + i * 13})" d="M100 8Q210 8 243 1T318 1Q340 4 388 4L485 6Q390 7 305 5T100 8" fill="#e5ffff" opacity=".8"/>`)}
    <path fill="#e9c585" stroke="#f5f4dd" stroke-width="4" d="M730 103Q578 107 551 119T489 136Q384 147 310 184H730Z"/>
    <path fill="#b88750" d="M455 180Q490 150 571 144T720 116V180Z"/><path fill="#775835" d="M489 180Q555 151 612 147T720 132V180Z"/>
    ${draw(70, i => `<path d="M${515 + i * 71 % 210} ${r1(182 - (i * 71 % 210) * .23 + i % 15)}l${i * 5 % 17 - 10} ${-4 - i * 29 % 27}" stroke="${i % 3 ? '#a89755' : '#f3d48c'}" stroke-width="2"/>`)}
    ${wet ? draw(65, i => `<path d="M${i * 121 % 718} ${i * 23 % 120}l-6 11" stroke="#cee5ef" opacity=".5"/>`) : ''}
    ${night ? '<path fill="#051d44" opacity=".48" d="M0 0H720V180H0Z"/>' : ''}</svg>
    <div>${headline ? `<b>${headline}</b>` : ''}${[details.join(' · '), sea.join(' · '), [sub, gust].filter(Boolean).join(' · ')].filter(Boolean).map(s => `<span>${s}</span>`).join('')}</div></div>`;
}

function marineWind(whole) {
  const F = beachFrame(whole);
  if (F.none) return F.none;
  // The chart is of 24 hours, the ones around the chosen hour (the ribbon above has the 72).
  const first = clamp(whole.seaIndex - 12, 0, Math.max(0, whole.hours.length - 24)), c = { ...whole, hours: whole.hours.slice(first, first + 24), seaIndex: whole.seaIndex - first, whole };
  const { B, H0, O0 } = F, wind = H0?.wind, facing = F.spot.facing_deg;
  const bearing = wind?.from_deg ?? O0?.wind_deg, swell = H0?.swell?.from_deg ?? O0?.swell_deg;
  const mean = wind?.speed_kmh ?? O0?.wind_kmh, gust = wind?.gust_kmh ?? O0?.gust_kmh;
  const unit = c.knots ? c.t('marine_kn') : c.t('kmh'), factor = c.knots ? 1.852 : 1;
  const speed = v => `${c.fmt(v / factor, 1)}&nbsp;${unit}`;
  const tiles = [
    num(mean) && beachTile(c, c.t('wind_k'), speed(mean), relWord(c, wind?.relative ?? O0?.wind_rel), c.P.vent),
    num(gust) && beachTile(c, cap(c.t('gusts')), speed(gust), '', c.P.orange),
    num(mean) && num(gust) && beachTile(c, c.t('marine_diff'), speed(gust - mean), ''),
    num(H0?.wind_wave_height_m) && beachTile(c, c.t('part_wind'), `${c.fmt(H0.wind_wave_height_m, 2)} m`, ''),
  ].filter(Boolean);
  const arrows = [[bearing, 'sf_key_wind', c.P.vent], [swell, 'sf_key_swell', c.P.pluie], [facing, 'sf_faces', c.P.texte]]
    .filter(([a]) => num(a)).map(([a, key, color]) => `<li><i style="background:${color}"></i>${c.t(key, { d: compassOf(c, a), deg: c.fmt(a) })}${key === 'sf_faces' ? '' : ` · ${c.fmt(a)}°`}</li>`).join('');
  const rose = `<div class="sfr">${num(facing) ? seaRose(c, facing, swell, bearing, c.wide ? 160 : 116) : ''}<ul class="sfk">${arrows}</ul></div>`;
  const w = c.W, x = t => 12 + (w - 24) * (t - c.hours[0].t) / Math.max(3600, c.hours[c.hours.length - 1].t - c.hours[0].t);
  const series = [
    [c.P.vent, c.hours.map(h => h.sea?.wind?.speed_kmh ?? h.out?.wind_kmh)],
    [c.P.orange, c.hours.map(h => h.sea?.wind?.gust_kmh ?? h.out?.gust_kmh)],
  ];
  const max = Math.max(1, ...series.flatMap(([, values]) => values.filter(num)));
  const y = v => 93 - 80 * v / max;
  let chart = '';
  if (c.hours.length > 1 && series.some(([, a]) => a.some(num))) {
    for (const [color, values] of series) {
      values.forEach((v, i) => {
        if (!num(v)) return;
        const t = c.hours[i].t;
        if (num(values[i - 1]) && t - c.hours[i - 1].t === 3600) chart += `<path stroke="${color}" stroke-width="2.5" d="M${r1(x(t - 3600))} ${r1(y(values[i - 1]))}L${r1(x(t))} ${r1(y(v))}"/>`;
        chart += `<circle cx="${r1(x(t))}" cy="${r1(y(v))}" r="${i === c.seaIndex ? 5 : 1.8}" fill="${color}"/>`;
      });
    }
    const at = r1(x(c.hours[c.seaIndex].t));
    chart += `<path stroke="${c.P.t2}" stroke-dasharray="3 3" d="M${at} 3V96"/>`;
    const step = Math.ceil(c.hours.length / (w < 430 ? 5 : 8));
    c.hours.forEach(({ t }, i) => { if (!(i % step)) chart += `<text x="${clamp(x(t), 18, w - 18)}" y="112" text-anchor="middle" fill="${c.P.t2}" font-size="11">${c.hourOnly(t)}</text>`; });
    chart = `<svg role="img" aria-label="${c.t('wind_k')} / ${c.t('gusts')} (${unit})" width="100%" viewBox="0 0 ${w} 118">${chart}</svg>`;
  }
  const units = ['marine_kn', 'kmh'].map((k, i) => `<button data-marine-unit="${i}" aria-pressed="${c.knots === !i}">${c.t(k)}</button>`).join('');
  return `<div class="pile mc-wind"><div class="mc-row"><b>${esc(F.name)}</b><div class="mc-switch">${units}</div></div>
    ${tiles.length ? `<div class="mc-summary">${tiles.join('')}</div>` : `<div class="note">${c.t('marine_no_wind')}</div>`}
    ${rose}${chart}${marineTable(whole, whole.hours, true)}${beachActivities(c, B, w, 46)}</div>${foot(c, providers(B.forecast?.attribution, B.activities?.attribution))}`;
}

function marineView(c, index) {
  const row = c.hours[index], future = row && row.t > hourFrom(c);
  const at = future ? row.t : c.now;
  const selection = { ...c, seaIndex: index, now: at, future, anchor: c.now };
  const time = future ? `${c.dayName(c.dayKey(at))} ${c.hm(at)}` : c.hm(c.now);
  if (c.seaTab === 'surf') return { time, pre: '', body: pageSurf(selection) };
  if (c.seaTab === 'wind') return { time, pre: '', body: marineWind(selection) };
  return { time, ...plageParts(selection) };
}

function pageMarine(c) {
  if (!c.beach?.forecast && !c.beach?.activities) return pageSea(c);
  if (!c.beach.outlook && !c.beach.weather && !c.beach.seabed) return pageSea(c);
  const F = beachFrame(c);
  if (F.none) return pageSea(c);
  // A beach kept far from home can be in another time zone.
  const offset = c.beach.weather?.utc_offset_s;
  if (num(offset) && offset !== c.offset) {
    const local = makeContext(c.lang, c.dark, c.width, { point: { utc_offset_s: offset } }, c.config);
    for (const key of ['offset', 'local', 'hm', 'hourOnly', 'dayKey']) c[key] = local[key];
  }
  c.hours = marineHours(c);
  if (!c.seaTab) c.seaTab = 'plage';
  const index = Math.max(0, c.hours.findIndex(h => h.t === c.seaTime));
  const { time, pre, body } = marineView(c, index);
  const tabs = [['plage', 'page_plage'], ['surf', 'page_surf'], ['wind', 'wind_k']].map(([tab, k]) =>
    `<button data-marine-tab="${tab}" aria-pressed="${tab === c.seaTab}">${c.t(k)}</button>`).join('');
  const range = c.hours.length > 1 ? marineRibbonBox(c, index, time) : '';
  return `<div class="mc"><div class="mc-head">${F.tabs}<div class="mc-switch">${tabs}</div></div><div class="mc-pre">${pre}</div>${range}<div class="mc-body">${body}</div></div>`;
}

function marineProfiles(c, floor) {
  const B = c.beach, S = B?.seabed;
  if (!floor || !Array.isArray(S?.profiles)) return '';
  const options = S.profiles.map((row, i) => {
    if (!Array.isArray(row) || row.length <= 8 || row.filter(num).length < row.length / 2) return '';
    const p = row.map((z, j) => num(z) ? `${num(row[j - 1]) ? 'L' : 'M'}${j} ${clamp(17 - z / 5, 1, 33)}` : '').join('');
    const offset = S.profile.offsets_m?.[i];
    const label = num(offset) ? `${offset > 0 ? '+' : ''}${offset} m` : String(i + 1);
    return `<button data-marine-profile="${i}" aria-pressed="${floor.index === i}"><svg viewBox="0 0 ${row.length} 34" preserveAspectRatio="none" aria-hidden="true"><path d="${p}" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>${label}</button>`;
  }).filter(Boolean);
  return options.length > 1 ? `<div class="bloc">${section(c.t('marine_profile'), surveyed(c, S, 'sf_survey_d'))}<div class="mc-profiles">${options.join('')}</div></div>` : '';
}

// ---- the Surf page
function pageSurf(c) {
  const F = beachFrame(c);
  if (F.none) return F.none;
  const P = c.P, { B, H0, O0, floor } = F, wide = c.wide, half = Math.floor((c.W - 28) / 2), W = wide ? half : c.W;
  // The detail of the hour (`H0`) is kept for the first hours only (BEACH_HOURS of the integration); past them the hourly outlook of
  // the same answer of the API (`O0`, the same model) gives the swell, the wind and the sea, field by field, as the Beach and Wind
  // tabs do: an hour chosen on the third day said "swell height unknown" with the swell in the outlook (2026-12-21).
  const hs = H0?.swell || {}, hw = H0?.wind || {}, facing = F.spot.facing_deg;
  const sw = { height_m: hs.height_m ?? O0?.swell_m, period_s: hs.period_s ?? O0?.swell_s, from_deg: hs.from_deg ?? O0?.swell_deg };
  const wd = { speed_kmh: hw.speed_kmh ?? O0?.wind_kmh, gust_kmh: hw.gust_kmh ?? O0?.gust_kmh, from_deg: hw.from_deg ?? O0?.wind_deg, relative: hw.relative ?? O0?.wind_rel };
  const wv = { height_m: H0?.waves?.height_m ?? O0?.waves_m }, power = H0?.swell_power_kw_m ?? O0?.swell_kw_m;
  const swellDeg = sw.from_deg, windDeg = wd.from_deg;
  const verdict = verdictAt(B, 'surf', c.now), pts = O0?.points, of = O0?.out_of, rel = wd.relative;
  const head = `<div class="bh"><div class="bht"><b>${esc(F.name)}</b>${num(facing) ? `<span>${c.t('sf_faces', { d: compassOf(c, facing), deg: Math.round(facing) })}</span>` : ''}</div></div>`;
  // the round, its keys, the note of the hour
  const keys = `<ul class="sfk">${num(facing) ? `<li><i style="background:${P.texte}"></i>${c.t('sf_faces', { d: compassOf(c, facing), deg: Math.round(facing) })}</li>` : ''}` +
    `${num(swellDeg) ? `<li><i style="background:${P.pluie}"></i>${c.t('sf_key_swell', { d: compassOf(c, swellDeg) })}</li>` : ''}${num(windDeg) ? `<li><i style="background:${P.vent}"></i>${c.t('sf_key_wind', { d: compassOf(c, windDeg) })}</li>` : ''}</ul>`;
  const score = num(pts) && num(of) && of > 0 ? `<div class="sfs">${scoreRing(c, pts, of, 58)}<b style="color:${pointsTone(P, pts, of)}">${pts}</b><small>${c.t('sf_score_of', { n: of })}</small></div>` : '';
  const round = `<div class="sfr">${num(facing) ? seaRose(c, facing, swellDeg, windDeg, wide ? 132 : 118) : ''}${keys}${score}</div>`;
  // the words: the verdict, the angle of the swell, the wind against the shore
  const ang = num(H0?.swell_angle_deg) ? H0.swell_angle_deg : null, angWord = ang === null ? '' : ang <= 30 ? c.t('sf_head_on') : ang <= 60 ? c.t('sf_bias') : c.t('sf_off');
  const angTone = ang === null ? P.t2 : ang <= 30 ? P.vert : ang <= 60 ? P.jaune : P.rouge;
  const chips = `<div class="sfc">${verdict ? `<span class="ch" style="border-color:${P[QUALITY_TONE_OF_VERDICT[verdict]]};color:${P[QUALITY_TONE_OF_VERDICT[verdict]]}"><b>${c.t(`verdict_${verdict}`)}</b></span>` : ''}` +
    `${ang !== null ? `<span class="ch" style="border-color:${angTone}">${c.t('sf_swell_chip', { w: `<b style="color:${angTone}">${angWord}</b>`, a: Math.round(ang) })}</span>` : ''}` +
    `${relWord(c, rel) ? `<span class="ch" style="border-color:${relTone(P, rel)}">${c.t('sf_wind_chip', { w: `<b style="color:${relTone(P, rel)}">${relWord(c, rel)}</b>` })}</span>` : ''}</div>`;
  // the tiles
  const tiles = [];
  if (num(sw.height_m)) tiles.push(beachTile(c, c.t('swell_k'), `${c.fmt(sw.height_m, 1)}&nbsp;m${num(sw.period_s) ? ` · ${c.fmt(sw.period_s)}&nbsp;s` : ''}`, [compassOf(c, sw.from_deg), num(power) ? `${c.fmt(power)}&nbsp;kW/m` : ''].filter(Boolean).join(' · '), P.texte, sw.from_deg));
  if (num(wd.speed_kmh)) tiles.push(beachTile(c, c.t('wind_k'), `${c.fmt(wd.speed_kmh)}&nbsp;${c.t('kmh')}`, [num(wd.gust_kmh) ? `${c.t('gusts')} ${c.fmt(wd.gust_kmh)}` : '', relWord(c, rel)].filter(Boolean).join(' · '), P.vent, wd.from_deg));
  const tn = tideAtTime(B, c.now), nx = extremesOf(B).find((e) => e.time_utc > c.now);
  const trend = marineTrend(nx, H0);
  if (num(tn)) tiles.push(beachTile(c, c.t('tide'), `${tn > 0 ? '+' : ''}${c.fmt(tn, 1)}&nbsp;m`, [trend === 'rising' ? c.t('sf_rising') : trend === 'falling' ? c.t('sf_falling') : '', nx ? c.t(nx.kind === 'high' ? 'high_at' : 'low_at', { t: c.hm(nx.time_utc) }) : ''].filter(Boolean).join(' · ')));
  if (F.spot.bottom && bottomWords[F.spot.bottom]) tiles.push(beachTile(c, c.t('sf_bottom_k'), c.t(bottomWords[F.spot.bottom]), floor ? surveyed(c, B.seabed, 'sf_survey_d') : ''));
  const tilesHtml = tiles.length ? `<div class="bts" style="grid-template-columns:repeat(${wide || tiles.length < 3 ? Math.min(tiles.length, 2) : 2},minmax(0,1fr))">${tiles.join('')}</div>` : '';
  // the sea floor in section, and what the profile says
  const hsBreak = num(sw.height_m) ? sw.height_m : num(wv.height_m) ? wv.height_m : null;
  let cut = '', ind = '';
  if (floor && num(tn)) {
    const cw = W, ch = wide ? 250 : 200, xb = hsBreak !== null ? breakAt(floor.Z, tn, hsBreak) : null;
    cut = `<div class="bloc">${section(c.t('sf_cut_k'), c.t('sf_calc'))}${beachCut(c, cw, ch, { mode: 'surf', Z: floor.Z, tide: tn, hs: hsBreak ?? 0, foot: duneFoot(floor.Z), d0: -90, d1: 500, top: 8, bottom: -8, label: surveyed(c, B.seabed, 'sf_cut_label'), aria: c.t('sf_cut_k') })}` +
      `<div class="note" style="margin-top:4px">${hsBreak === null ? c.t('sf_breaks_unknown') : xb !== null ? c.t('sf_breaks_line', { m: xb, h: c.fmt(hsBreak / BREAK_SHARE, 1) }) : c.t('sf_breaks_none')}</div></div>`;
    const dv = floor.derived, bar = barOf(dv), d300 = floor.Z(300);
    const rows = [
      num(dv.upper_slope_pct) ? [c.t('sf_slope'), `${c.fmt(dv.upper_slope_pct, 1)}&nbsp;%`] : null,
      num(dv.shoreline_m) ? [c.t('sf_shore'), c.t('sf_at_m', { m: dv.shoreline_m })] : null,
      // Not found (`sf_bar_none`) only when Vigie worked the profiles out: without `derived` it says nothing of a bar.
      B.seabed?.derived && typeof B.seabed.derived === 'object' ? [c.t('sf_bar'), bar ? c.t('sf_bar_v', { a: c.fmt(bar.amp, 1), d: bar.crest }) : c.t('sf_bar_none')] : null,
      d300 !== null ? [c.t('sf_deep300'), `${c.fmt(Math.max(0, -d300), 1)}&nbsp;m`] : null,
    ].filter(Boolean);
    ind = `<div class="bloc">${section(c.t('sf_ind_k'), c.t('sf_calc'))}<dl class="sfd">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl></div>`;
  } else if (!floor) cut = `<div class="note">${c.t('sf_nofloor')}</div>`;
  // what comes: 72 hours, then day by day, from now (`anchor`) whatever the hour chosen, as the Beach page and the app
  const hours = outlookFrom({ now: c.anchor ?? c.now }, B).slice(0, 72);
  const frieze = hours.length >= 6 ? `<div class="bloc">${section(c.t('sf_out_k'), c.t('sf_out_d'))}${surfFrieze(c, hours, W, wide ? 150 : 128)}</div>` : '';
  const days = surfDays(c, hours);
  const sc = floor ? seabedCredit(c, B.seabed) : null;
  const credit = foot(c, [...providers(B.forecast?.attribution, B.activities?.attribution), ...(sc ? [sc] : [])]);
  // Of the survey only with a survey drawn; the rest of the note, the breaking point with it.
  // The breaking point only with the section drawn (a floor and the tide) and a height of the sea to break: without either there is
  // none, and no word of it.
  const note = `<div class="note">${floor ? `${surveyed(c, B.seabed, 'sf_note_floor')} ` : ''}${c.t(floor && num(tn) && hsBreak !== null ? 'sf_note' : 'sf_note_rating')}</div>`;
  const profiles = marineProfiles(c, floor), parts = beachParts(c, B, H0, W);
  if (wide) return `<div class="pile" style="gap:12px">${head}<div class="duo" style="grid-template-columns:${half}px ${half}px;align-items:start;gap:28px"><div class="pile" style="gap:12px">${round}${chips}${tilesHtml}${parts}${days}</div><div class="pile" style="gap:12px">${profiles}${cut}${ind}${frieze}</div></div>${note}</div>${credit}`;
  return `<div class="pile" style="gap:10px">${head}${round}${chips}${tilesHtml}${profiles}${cut}${parts}${ind}${frieze}${days}${note}</div>${credit}`;
}
// The days to come in three lines each: the swell at its highest, the wind, the best hour of the daylight.
function surfDays(c, hours) {
  const by = new Map();
  hours.forEach((x) => { const k = c.dayKey(x.time_utc); if (!by.has(k)) by.set(k, []); by.get(k).push(x); });
  const rows = [...by.entries()].filter(([, v]) => v.some((x) => num(x.swell_m))).slice(0, 3);
  if (!rows.length) return '';
  // Today is the real day (`anchor`), not the day of the hour chosen: the chosen hour only picks the measures.
  const P = c.P, today = c.dayKey(c.anchor ?? c.now);
  const cells = rows.map(([k, v]) => {
    const top = v.reduce((a, x) => (num(x.swell_m) && (!a || x.swell_m > a.swell_m) ? x : a), null), winds = v.map((x) => x.wind_kmh).filter(num);
    const bestH = v.filter((x) => x.daylight === true && num(x.points) && num(x.out_of) && x.out_of > 0).sort((a, b) => b.points / b.out_of - a.points / a.out_of)[0];
    return `<div class="sfj"><b style="color:${k === today ? P.accent : P.t2}">${k === today ? c.t('today_short') : c.dayName(k)}</b>` +
      `<span>${top ? `${c.fmt(top.swell_m, 1)}&nbsp;m${num(top.swell_s) ? ` · ${c.fmt(top.swell_s)}&nbsp;s` : ''}` : ''}</span>` +
      `<span class="t3">${winds.length ? `${c.t('wind_k')} ${c.fmt(Math.min(...winds))}\u2013${c.fmt(Math.max(...winds))}` : ''}</span>` +
      `<span style="color:${bestH ? pointsTone(P, bestH.points, bestH.out_of) : P.t3}">${bestH ? c.t('sf_best_h', { t: c.hourOnly(bestH.time_utc), p: bestH.points, n: bestH.out_of }) : ''}</span></div>`;
  }).join('');
  return `<div class="bloc">${section(c.t('sf_days_k'))}<div class="sfjs" style="grid-template-columns:repeat(${rows.length},minmax(0,1fr))">${cells}</div></div>`;
}

// ---- the Beach page
function pagePlage(c) { const p = plageParts(c); return p.pre + p.body; }
// The Beach page in two parts: the scene (above the ribbon of the Sea page) and what the chosen hour says (under it).
function plageParts(c) {
  const F = beachFrame(c);
  if (F.none) return { pre: '', body: F.none };
  const P = c.P, { B, H0, O0, floor } = F, wide = c.wide, half = Math.floor((c.W - 28) / 2), W = wide ? half : c.W, X = B.weather || {}, hour = X.hourly?.find?.(h => num(h?.time_utc) && hourOf(h.time_utc) === hourFrom(c)) || {};
  const cur = c.future ? hour : { ...hour, ...X.current };
  const waves = H0?.waves?.height_m ?? O0?.waves_m ?? (c.future ? null : B.water?.wave_height_m), state = num(waves) ? seaState(waves) : null, rel = H0?.wind?.relative ?? O0?.wind_rel;
  const sst = B.water?.sea_surface_temperature_c, windKmh = H0?.wind?.speed_kmh ?? O0?.wind_kmh ?? cur.wind_kmh;
  // the head: the name and the water
  const water = num(sst) ? `<div class="beau"><small>${c.t(c.future ? 'marine_water' : 'water')}</small><b style="color:${tempColour(c.P, sst)}">${c.fmt(sst)}°</b></div>` : '';
  const head = `<div class="bh"><div class="bht"><b>${esc(F.name)}</b><span>${c.local(c.now) ? `${cap(new Intl.DateTimeFormat(c.lang, { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' }).format(c.local(c.now)))} · ${c.hm(c.now)}` : ''}</span></div>${water}</div>`;
  const sub = [num(windKmh) ? c.t(relWord(c, rel) ? 'pl_wind_sub' : 'pl_wind_sub0', { w: relWord(c, rel), v: c.fmt(windKmh) }) : ''].filter(Boolean).join(' · ');
  const panorama = seaPanorama(c, F, cur, state, sub);
  // the sand
  let sand = '', cut = '';
  const tn = tideAtTime(B, c.now);
  if (floor && num(tn)) {
    const foot = duneFoot(floor.Z), width = (lvl) => { const w = waterlineAt(floor.Z, lvl, Math.max(foot ?? -60, -60), 500); return foot !== null && w !== null ? Math.max(0, w - foot) : null; };
    const ex = extremesOf(B).filter((e) => num(e.height_m)), nextHigh = ex.find((e) => e.kind === 'high' && e.time_utc > c.now - 3600), nextLow = ex.find((e) => e.kind === 'low' && e.time_utc > c.now - 3600);
    const stat = (v, t, at) => (v === null ? '' : `<div class="stat"><b>${Math.round(v)}&nbsp;m</b><span>${t}${at ? `<br>${at}` : ''}</span></div>`);
    sand = `<div class="stats">${stat(width(tn), c.t(c.future ? 'marine_sand' : 'pl_sand_now'), '')}${nextHigh ? stat(width(nextHigh.height_m), c.t('pl_sand_high'), c.hm(nextHigh.time_utc)) : ''}${nextLow ? stat(width(nextLow.height_m), c.t('pl_sand_low'), c.hm(nextLow.time_utc)) : ''}</div>`;
    cut = `<div class="bloc">${beachCut(c, W, wide ? 230 : 190, { mode: 'plage', Z: floor.Z, tide: tn, hs: 0, d0: -90, d1: 260, top: 8, bottom: -8, label: surveyed(c, B.seabed, 'pl_cut_label'), aria: surveyed(c, B.seabed, 'pl_cut_label'), foot, high: nextHigh?.height_m, low: nextLow?.height_m })}<div class="note" style="margin-top:4px">${surveyed(c, B.seabed, 'pl_cut_survey')} ${c.t('pl_cut_note')}</div></div>`;
  }
  // the tiles: the baines, the lifeguards, the water, the sun, the UV, the rain
  const tiles = [];
  if (onBaineCoast(F.spot)) {
    const w = baineWindow(extremesOf(B), c.now);
    if (w) tiles.push(beachTile(c, c.t('baines'), w.now ? c.t('baines_now') : c.t('from', { t: c.hm(w.from) }), c.t('baines_until', { t: c.hm(w.to) }), w.now ? P.orange : P.jaune, null, c.t('baines_tip', { a: c.hm(w.from), b: c.hm(w.to), low: c.hm(w.low.time_utc) })));
  }
  if (F.spot.lifeguarded === true) tiles.push(beachTile(c, c.t('guard_k'), c.t('guard_v'), c.t('guard_d')));
  const q = B.bathing?.quality;
  if (QUALITY_TONE[q]) tiles.push(beachTile(c, c.t('water_quality'), c.t(`quality_${q}`), c.t('quality_d'), P[QUALITY_TONE[q]], null, [B.bathing.name, B.bathing.commune].filter((x) => typeof x === 'string' && x).join(', ')));
  const sunDays = (Array.isArray(B.activities?.sun) ? B.activities.sun : []).filter((d) => d && num(d.sunrise_utc) && num(d.sunset_utc)).sort((a, b) => a.sunrise_utc - b.sunrise_utc);
  const sunToday = sunDays.find((d) => d.sunrise_utc <= c.now && c.now < d.sunset_utc), sunNext = sunDays.find((d) => d.sunrise_utc > c.now);
  if (sunToday) tiles.push(beachTile(c, c.t('sunset_k'), c.hm(sunToday.sunset_utc), sunNext ? c.t('sunrise_d', { t: c.hm(sunNext.sunrise_utc) }) : '', P.icon.soleil));
  else if (sunNext) tiles.push(beachTile(c, c.t('sunrise_k'), c.hm(sunNext.sunrise_utc), c.t('sunset_d', { t: c.hm(sunNext.sunset_utc) }), P.icon.soleil));
  const uv = hour.uv_index ?? cur.uv_index;
  if (num(uv)) { const n = notch(UV_FROM, uv); tiles.push(beachTile(c, 'UV', c.fmt(uv, 1), c.t('uv_words')[n], P[UV_TONE[n]])); }
  const mm = hour.precipitation_mm;
  if (num(mm)) tiles.push(beachTile(c, c.t('pl_rain_k'), mm >= 0.1 ? `${c.fmt(mm, 1)}&nbsp;mm` : c.t('pl_dry'), c.t('pl_this_hour'), mm >= 0.1 ? P.pluie : P.texte));
  const nx = extremesOf(B).find((e) => e.time_utc > c.now);
  if (!sand && num(tn)) tiles.unshift(beachTile(c, c.t('tide'), `${tn > 0 ? '+' : ''}${c.fmt(tn, 1)}&nbsp;m`, nx ? c.t(nx.kind === 'high' ? 'high_at' : 'low_at', { t: c.hm(nx.time_utc) }) : ''));
  const tilesHtml = tiles.length ? `<div class="bts">${tiles.join('')}</div>` : '';
  // what comes: the tide of the day, the hours of the weather, the days of the weather and the sea
  const hoursOut = outlookFrom({ now: c.anchor ?? c.now }, B);
  const hrs = marineTable(c, c.hours || marineHours(c)), dys = plageDays({ ...c, now: c.anchor ?? c.now }, X, hoursOut, W);
  const tideInfo = beachTideWords(c, B, H0).join(' · ');
  const sc = floor ? seabedCredit(c, B.seabed) : null;
  const credit = foot(c, [...providers(B.forecast?.attribution, B.activities?.attribution, X.weather_attribution, B.water?.attribution, B.bathing?.attribution), ...(sc ? [sc] : [])], '');
  const note = `<div class="note">${c.t('pl_note')}</div>`;
  const status = tideInfo ? `<div class="mc-tide">${tideInfo}</div>` : '';
  const left = sand + cut, right = tilesHtml + dys;
  const below = wide ? `<div class="duo" style="grid-template-columns:${half}px ${half}px;align-items:start;gap:28px"><div class="pile" style="gap:12px">${left}</div><div class="pile" style="gap:12px">${right}</div></div>` : left + right;
  const extra = `<details class="mc-extra"><summary>${c.t('marine_more')}</summary><div class="pile" style="gap:10px">${below}${note}${credit}</div></details>`;
  return { pre: `<div class="pile mc-plage">${head}${panorama}</div>`, body: `<div class="pile mc-plage">${status}${hrs}${extra}</div>` };
}
// The days to come: the sky, the temperatures, the rain, the wind; for the three first the sea (the swell at its highest, from the outlook).
function plageDays(c, X, hours, w) {
  const P = c.P, today = c.dayKey(c.now), days = (Array.isArray(X.daily) ? X.daily : []).filter((d) => d && typeof d.date === 'string' && d.date >= today).slice(0, w < 340 ? 4 : 5);
  if (days.length < 2) return '';
  const sea = new Map();
  hours.forEach((x) => { const k = c.dayKey(x.time_utc), m = sea.get(k) || 0; if (num(x.waves_m) && x.waves_m > m) sea.set(k, x.waves_m); });
  const col = (d) => {
    const k = d.date, kind = wmoKind(d.code), rain = num(d.rain_mm) && d.rain_mm >= 0.5;
    return `<span class="pld"><b style="color:${k === today ? P.accent : P.t2}">${k === today ? c.t('today_short') : c.dayName(k)}</b>${icon(P, kind, 28)}` +
      `<span class="pltmp" style="color:${num(d.tmax) ? tempColour(P, d.tmax) : P.t3}">${num(d.tmax) ? `${c.fmt(d.tmax)}°` : '&nbsp;'}</span><span class="t3">${num(d.tmin) ? `${c.fmt(d.tmin)}°` : '&nbsp;'}</span>` +
      `<span style="color:${rain ? P.pluie : P.t3}">${rain ? `${c.fmt(d.rain_mm)}&nbsp;mm` : c.t('pl_dry_day')}</span>` +
      `<span class="t3">${num(d.wind_max) ? c.fmt(d.wind_max) : '&nbsp;'}</span>` +
      `<span style="color:${P.pluie}">${sea.has(k) ? `${c.fmt(sea.get(k), 1)}&nbsp;m` : '&nbsp;'}</span></span>`;
  };
  return `<div class="bloc">${section(c.t('pl_days_k'), c.t('pl_days_d'))}<div class="plds" style="grid-template-columns:repeat(${days.length},minmax(0,1fr))">${days.map(col).join('')}</div></div>`;
}
const PAGE_RENDER = { home: pageHome, details: pageDetails, place: pagePlace, sea: pageMarine, map: pageMap, mountain: pageMountain };

// ------------------------------------------------------------------------------------------------------------------- style
// The home and Details pages (`.pile`) set their own line height: Home Assistant gives its text 1.6, which made their blocks
// taller than drawn and the card of fixed height overflow on a phone (seen on 2026-11-27). The other pages keep Home Assistant's.
const STYLE = `
:host{display:block}
ha-card.court{height:auto}
ha-card.grand{height:auto;min-height:824px}
ha-card.grand .page{flex:none;overflow-y:visible}
ha-card{height:824px;box-sizing:border-box;display:flex;flex-direction:column;overflow:hidden;--vc-carte:var(--ha-card-background,var(--card-background-color,#19232E))}
.root{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;padding:var(--vc-pad);font-weight:500;touch-action:pan-y;user-select:none;-webkit-user-select:none}
svg{display:block;overflow:visible} svg text{font-family:inherit}
button{font:inherit;color:inherit;background:none;border:0;padding:0;margin:0;cursor:pointer;text-align:left}
.entete{display:flex;align-items:center;justify-content:space-between;gap:10px;min-width:0}
.entete.mur{justify-content:flex-start;gap:16px}
.lieu{display:flex;align-items:center;gap:6px;font-weight:700;min-width:0;color:var(--vc-texte)}
.lieu span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.maj{font-size:13px;color:var(--vc-t3);white-space:nowrap}
.pastille{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:5px 12px 5px 9px;font-weight:700;white-space:nowrap}
.nav{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:3px;padding:3px;border-radius:14px;background:var(--vc-piste);border:1.5px solid var(--vc-filet);margin:12px 0 16px}
.entete.mur .nav{margin:0 0 0 auto;width:min(560px,60%)}
.nav button{display:flex;align-items:center;justify-content:center;gap:6px;border-radius:10px;font-weight:700;color:var(--vc-t3);white-space:nowrap;overflow:hidden}
.nav button.actif{background:var(--vc-accent);color:var(--vc-sur)}
.nav button:focus-visible,.puce:focus-visible,.pastille:focus-visible{outline:2px solid var(--vc-accent);outline-offset:2px}
.page{color:var(--vc-texte);flex:1 1 auto;min-height:0;overflow-y:auto;overflow-x:hidden;scrollbar-width:none;outline:none}
.page::-webkit-scrollbar{display:none}
.grille{display:grid;gap:26px}
.moment{display:flex;align-items:center;gap:12px}
.temp{font-weight:700;line-height:.9;letter-spacing:-1px}
.moment .txt{display:flex;flex-direction:column;gap:4px;min-width:0}
.moment .l1{font-weight:700}
.vent{display:flex;align-items:center;gap:6px;color:var(--vc-t2)}
.pills{display:grid;gap:8px}
.puce{display:flex;box-sizing:border-box;align-items:center;gap:10px;border-radius:16px;padding:11px 14px;border:1.5px solid;font-weight:700;min-width:0;width:100%;color:var(--vc-texte)}
.puce small{display:block;font-weight:500;color:var(--vc-t2);font-size:13px;margin-top:2px}
.puce .det{font-weight:500;color:var(--vc-t2)}
.puce .tx{min-width:0}
.plus{display:inline-flex;align-items:center;justify-content:center;min-width:26px;height:22px;border-radius:11px;font-size:13px;padding:0 6px}
.jours{display:grid;gap:4px}
.jour{display:flex;flex-direction:column;align-items:center;gap:3px;min-width:0}
.jour .n{font-weight:700;color:var(--vc-t2)}
.jour.auj .n{color:var(--vc-accent)}
.jour .mx{font-weight:700}
.jour .mn{color:var(--vc-t3)}
.gel{height:20px;border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;padding:0 7px;min-width:20px;white-space:nowrap}
.titre{font-size:13px;font-weight:700;color:var(--vc-t3);display:flex;align-items:center;gap:6px;margin:0 0 8px;min-width:0}
.titre .src{margin-left:auto;padding-left:8px;font-weight:500;font-size:12px;color:var(--vc-t4);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pied{font-size:12px;color:var(--vc-t4);margin-top:12px}
.sep{height:1px;background:var(--vc-filet)}
.rep{display:flex;flex-direction:column;gap:10px}
.rep .ligne{display:flex;align-items:center;gap:12px;font-weight:700;line-height:1.15}
.rep em{font-style:normal}
.rep .sous{font-size:14px;color:var(--vc-t2);margin:-4px 0 0 38px;line-height:1.3}
.em-pluie em{color:var(--vc-pluie)} .em-vent em{color:var(--vc-vent)}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{border:1.5px solid var(--vc-filet);border-radius:999px;padding:4px 11px;color:var(--vc-t2)}
.chip b{color:var(--vc-texte)}
.frise-l{display:flex;align-items:center;gap:8px;font-weight:700;margin-top:12px}
.frise-l .fin{margin-left:auto;font-weight:500;color:var(--vc-t2);font-size:13px;white-space:nowrap}
.lien{display:inline-flex;align-items:center;gap:6px;border:1.5px solid var(--vc-filet);border-radius:999px;padding:6px 12px;font-size:13px;font-weight:700;color:var(--vc-t2);text-decoration:none}
.verd{display:grid;gap:8px}
.vd{border:1.5px solid var(--vc-filet);border-radius:14px;padding:10px 12px;min-width:0}
.vd .nom{display:flex;align-items:center;gap:6px;font-size:13px;font-weight:700;color:var(--vc-t2)}
.vd .v{font-weight:700;margin-top:3px}
.vd .r{font-size:12px;color:var(--vc-t3);margin-top:1px}
.note{font-size:12px;color:var(--vc-t4)}
.lig{display:flex;align-items:baseline;gap:10px;padding:4px 0;color:var(--vc-t2);font-size:14px}
.lig b{color:var(--vc-texte)}
.ligne2{display:flex;align-items:baseline;gap:8px;font-size:15px;font-weight:700;margin:2px 0}
.ligne2 .ecart{margin-left:auto}
.t2{color:var(--vc-t2)} .t3{color:var(--vc-t3)} .b{font-weight:700}
.vide{color:var(--vc-t2);font-size:14px;padding:8px 0}
.vues{display:flex;align-items:center;justify-content:space-between;gap:8px}
.glisse{font-size:12px;color:var(--vc-t4);white-space:nowrap}
.riv{display:flex;flex-wrap:wrap;align-items:baseline;column-gap:10px;row-gap:2px;margin:0 0 8px;min-width:0}
.riv .haut{font-size:24px;line-height:1.1}
.riv .debit{font-size:15px;font-weight:700;color:var(--vc-t2)}
.riv .tend{margin-left:auto;font-size:14px;font-weight:700;white-space:nowrap}
.axe{display:flex;justify-content:space-between;font-size:11px;color:var(--vc-t4);margin:3px 0 6px}
.risque{display:grid;grid-template-columns:18px minmax(0,1.15fr) minmax(0,1fr);align-items:center;column-gap:8px;padding:3px 0;font-size:14px;line-height:1.25}
.risque b{color:var(--vc-texte)}
.risque span{text-align:right;font-size:13px;font-weight:700}
.pile{display:flex;flex-direction:column;min-width:0;line-height:normal}
.duo{display:grid;gap:20px;align-items:center}
.bloc{display:flex;flex-direction:column;gap:4px;min-width:0}
.st{display:flex;justify-content:space-between;align-items:center;gap:10px;height:16px;min-width:0}
.st b{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--vc-t3);white-space:nowrap}
.eclouds{display:flex;flex-direction:column;gap:8px;min-width:0}
.erow{display:flex;flex-direction:column;gap:4px;min-width:0}
.ebar{display:flex;height:14px;border-radius:3px;overflow:hidden}
.ebar span{display:block;height:100%}
.eleg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:11px;color:var(--vc-t3)}
.eleg i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px}
.ehead{display:flex;align-items:center;gap:16px;min-width:0}
.eh-t{display:flex;flex-direction:column;gap:3px;min-width:0}
.eh-t>b{font-size:19px}
.eh-t>.t2{font-size:14px}
.ecols{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;padding:10px 0;border-top:1px solid var(--vc-filet);border-bottom:1px solid var(--vc-filet)}
.ecol{display:flex;flex-direction:column;align-items:center;gap:1px;min-width:0;text-align:center}
.ecol .k{font-size:11px;color:var(--vc-t3);text-transform:uppercase;letter-spacing:.05em}
.ecol .t3{font-size:12px}
.eprudence{font-size:12px;color:var(--vc-t3);border:1px solid var(--vc-filet);border-radius:10px;padding:8px 10px}
.st>span{display:block;font-size:10.5px;color:var(--vc-t4);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.ramp{display:inline-block;width:72px;height:8px;border-radius:4px;vertical-align:middle;margin:0 6px}
.now{display:flex;align-items:center;gap:8px;min-width:0;flex:none}
.now .temp{font-weight:700;line-height:1;letter-spacing:-1px}
.now-t{display:flex;flex-direction:column;gap:3px;flex:1 1 auto;min-width:0}
.now-t>*{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.now-t>span{font-size:12px;color:var(--vc-t2)}
.now-t .nl{display:flex;align-items:center;gap:4px;font-size:13px}
.now-t>.wx{white-space:normal;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-height:1.15}
.horloge-tete{align-items:center}
.horloge{display:flex;align-items:center;gap:10px;flex:none;min-width:0}
.hh{font-weight:700;letter-spacing:-1px;color:var(--vc-texte);font-variant-numeric:tabular-nums;line-height:1}
.jd{display:flex;flex-direction:column;gap:1px;line-height:1.15;min-width:0}
.jd b{font-size:15px;color:var(--vc-texte);white-space:nowrap}
.jd>span{font-size:14px;color:var(--vc-t2);white-space:nowrap}
.jd sup{font-size:.62em;vertical-align:.5em;line-height:0}
.cote{display:flex;flex-direction:column;align-items:flex-end;gap:1px;min-width:0}
.entete.mur .cote{align-items:flex-start;flex:none;max-width:40%}
.lh{display:flex;align-items:center;gap:4px;font-size:13px;color:var(--vc-t2);white-space:nowrap;min-width:0;max-width:100%}
.lh b{overflow:hidden;text-overflow:ellipsis;min-width:0}
.lh small{font-size:11.5px;color:var(--vc-t4);flex:none}
.ciel{display:flex;align-items:stretch;gap:6px;border:1px solid var(--vc-filet);border-radius:14px;padding:4px 8px;background:var(--vc-piste);box-sizing:border-box;flex:none}
.lune{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;width:64px;flex:none;border-left:1px solid var(--vc-filet);line-height:1.1}
.lune b{font-size:12px;color:var(--vc-texte);white-space:nowrap}
.lune small{font-size:9.5px;color:var(--vc-t3);white-space:nowrap}
.jauges{display:grid;grid-template-columns:1fr 1fr;gap:4px;flex:none}
.jauges.quatre{grid-template-columns:repeat(4,minmax(0,1fr))}
.jauges.rang{display:flex;flex-wrap:wrap}
.jauges.rang .jauge{flex:1 1 118px}
.jauge{display:flex;align-items:center;gap:5px;border:1px solid;border-radius:10px;padding:3px 5px;min-width:0;height:38px;box-sizing:border-box}
.jauge>span{display:flex;flex-direction:column;line-height:1.1;min-width:0}
.jauge b{font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.jauge b small{font-size:9.5px;font-weight:500;color:var(--vc-t3)}
.jauge>span>small{font-size:9.5px;color:var(--vc-t3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.jauges.quatre .jauge{flex-direction:column;justify-content:center;height:auto;padding:4px 2px;gap:2px}
.jauges.quatre .jauge>span{align-items:center;max-width:100%}
.jauges.petites .jauge{height:36px;padding:3px 4px;gap:4px}
.jauges.petites .jauge b{font-size:12px}
.jauges.petites .jauge>span>small{font-size:9px}
.jauges.mini .jauge{padding:3px;gap:3px}
.jauges.mini .jauge b{font-size:11px}
.jauges.mini .jauge b small{font-size:8.5px}
.jauges.mini .jauge>span>small{font-size:8.5px}
.now.col{align-items:center;gap:8px}
.now.col .now-t{flex:none;gap:2px}
.now.col .nt{display:flex;align-items:center;gap:4px;overflow:visible}
.ciel.ligne{align-items:center;gap:8px;height:24px;padding:0 10px;font-size:12px;color:var(--vc-t2);white-space:nowrap;overflow:hidden}
.ciel.ligne.serre{gap:6px}
.ciel.ligne b{color:var(--vc-texte);font-weight:700;min-width:0;overflow:hidden;text-overflow:ellipsis}
.ciel.ligne .dj{overflow:hidden;text-overflow:ellipsis;min-width:0}
.ciel.ligne .uvb{border-radius:5px;padding:1px 5px;font-weight:800;font-size:11px;flex:none}
.ciel.ligne .ml2{display:flex;align-items:center;gap:4px;margin-left:auto;flex:none}
.pastille.petite{font-size:12px!important;padding:3px 9px 3px 7px;gap:4px}
.tuile{display:flex;align-items:center;gap:10px;height:56px;box-sizing:border-box;padding:0 12px;border-radius:12px;border:1px solid;width:100%;color:var(--vc-texte);flex:none}
.tuile .tt{display:flex;flex-direction:column;gap:1px;flex:0 1 auto;min-width:0}
.tuile .tt b{font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tuile .tt small{font-size:12px;color:var(--vc-t2);font-weight:500;line-height:1.2;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.tuile .tb{flex:1 1 auto;display:flex;flex-direction:column;gap:3px;min-width:60px;container-type:inline-size}
.tuile .bars{height:30px;display:flex;align-items:flex-end;gap:4px}
.tuile .bars i,.bars5 i{flex:1 1 0;border-radius:3px;display:block}
.tuile .bars i.nr,.bars5 i.nr{background:none;border:1px dashed;box-sizing:border-box}
.hier{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 12px}
.hier b{font-size:24px;font-weight:700}
.hier span{font-size:15px;color:var(--vc-t2)}
.skyl{display:flex;justify-content:space-between;gap:8px;font-size:10px;color:var(--vc-t3);margin:2px 0 3px;white-space:nowrap}
.cols .sk{position:absolute;height:9px;border-radius:2px;display:block}
.cols .bo{position:absolute;pointer-events:none}
.tuile .tl{display:flex;justify-content:space-between;font-size:10px;color:var(--vc-t3);font-weight:500;white-space:nowrap}
@container (max-width:130px){.tuile .tl span:nth-child(2){display:none}}
@container (max-width:80px){.tuile .tl{display:none}}
.cols{position:relative;flex:none}
.cl{position:absolute;top:0;box-sizing:border-box}
.gr{position:absolute;left:0;right:0;display:grid;justify-items:center}
.ov{position:absolute;left:0}
.lb{position:absolute;text-align:center;font-weight:700;line-height:1.2;white-space:nowrap}
.lb2{position:absolute;font-size:10px;color:var(--vc-t4);white-space:nowrap;line-height:1.2}
.lb2.pk{font-size:12px;font-weight:700}
.lb2.wm{width:56px;text-align:center;font-size:9.5px;font-weight:700}
.lb2.qmm{font-weight:700}
.q15{position:absolute;border-radius:3px 3px 1px 1px}
.lb2.tk{text-align:center;font-weight:700;color:var(--vc-t3)}
.lb2.dn{font-weight:700;color:var(--vc-t2)}
.pc{font-size:10px;color:var(--vc-t3);white-space:nowrap}.rf{line-height:14px}
.vt{display:flex;flex-direction:column;align-items:center;line-height:1.25}
.vt span{display:flex;align-items:center;gap:2px;font-size:12px;font-weight:700;color:var(--vc-t2)}
.vt small{font-size:10px}
.hr{font-size:11px;font-weight:700;white-space:nowrap}
.dh{display:flex;flex-direction:column;align-items:center;gap:1px}
.dh b{font-size:13px;white-space:nowrap}
.db{display:flex;flex-direction:column;align-items:center;gap:2px;width:100%}
.db .rz{display:flex;align-items:flex-end;justify-content:center;height:26px;width:100%}
.db b{font-size:12px;line-height:1;padding-bottom:1px;white-space:nowrap}
.defil{overflow-x:auto;overflow-y:hidden;scrollbar-width:none;overscroll-behavior-x:contain;-webkit-user-select:none;user-select:none}
.defil::-webkit-scrollbar{display:none}
@media (hover:hover) and (pointer:fine){.defil{cursor:grab}.defil.tire{cursor:grabbing}}
.defil.fd{-webkit-mask-image:linear-gradient(to right,#000 calc(100% - 14px),transparent);mask-image:linear-gradient(to right,#000 calc(100% - 14px),transparent)}
.defil.fg{-webkit-mask-image:linear-gradient(to right,transparent,#000 14px);mask-image:linear-gradient(to right,transparent,#000 14px)}
.defil.fg.fd{-webkit-mask-image:linear-gradient(to right,transparent,#000 14px,#000 calc(100% - 14px),transparent);mask-image:linear-gradient(to right,transparent,#000 14px,#000 calc(100% - 14px),transparent)}
.rli{display:inline-flex;align-items:center;gap:2px;vertical-align:middle}.rli i{display:block;flex:none;width:9px;height:9px;border-radius:2px}.rli small{font-size:10px;margin:0 2px 0 1px}.rli .u{margin-left:3px}
.rli.serree{gap:1px}.rli.serree i{width:8px;height:8px}.rli.serree small{margin:0 1px}.rli.serree .u{margin-left:2px}
.sund{display:grid;gap:4px;line-height:normal}.sund>span{display:flex;flex-direction:column;align-items:center;gap:3px;min-width:0}.sund b{font-size:13px;white-space:nowrap}
.sund .ds{display:flex;align-items:center;gap:3px;font-size:12px;font-weight:600;white-space:nowrap}.sund .ds i{display:block;flex:none;width:6px;height:6px;border-radius:50%}
.vt2{display:flex;align-items:center;gap:2px;margin-top:3px;font-size:12px;font-weight:700;color:var(--vc-t2);white-space:nowrap}
.vt2 small{font-size:9px;font-weight:500;color:var(--vc-t3);margin-left:2px}
.serre .db b{font-size:11px}.serre .vt2{font-size:11px;gap:1px}.serre .vt2 small{font-size:8px;margin-left:1px}
.aere .dh .ds{display:flex;align-items:center;gap:3px;height:14px;font-size:12px;font-weight:600;white-space:nowrap}.aere .dh .ds i{display:block;flex:none;width:6px;height:6px;border-radius:50%}
.aere.tasse .vt2{margin-top:0}
.aere .hr{font-size:13px}.aere .vt span{font-size:13px}.aere .vt small{font-size:11px}.aere .dh b{font-size:15px}.aere .db b{font-size:13px}.aere .vt2{font-size:13px}
.sk-t,.sk-i .lb,.sk-i .hr,.sk-i .vt span,.sk-i .vt small,.sk-i .dh b,.sk-i .ds,.sk-i .db b,.sk-i .vt2{text-shadow:0 0 3px #13203A,0 0 2px #13203A,0 0 1px #13203A}
.lb2.sk-t{font-size:11px;font-weight:700}
@keyframes vcfall{0%{transform:translateY(0);opacity:0}8%{opacity:1}88%{opacity:1}100%{transform:translateY(var(--d));opacity:0}}@keyframes vcflash{0%,84%,100%{opacity:0}86%{opacity:.8}89%{opacity:.25}92%{opacity:.7}}.anim .ve>g[fill="none"]>*,.anim .ve>circle{transform-box:fill-box;animation:vidrip 1.5s linear infinite}.anim .ve>g[fill="none"]>:nth-child(3n+2),.anim .ve>circle:nth-child(3n+2){animation-delay:-.5s}.anim .ve>g[fill="none"]>:nth-child(3n),.anim .ve>circle:nth-child(3n){animation-delay:-1s}.anim .vx>g[stroke]{animation:viflash 7s ease-out infinite}@keyframes vidrip{0%{transform:translateY(-45%);opacity:0}20%{opacity:1}75%{opacity:1}100%{transform:translateY(55%);opacity:0}}@keyframes viflash{0%,80%,100%{opacity:1}82%{opacity:.2}85%{opacity:1}88%{opacity:.35}91%{opacity:1}}@media (prefers-reduced-motion:reduce){.anim .ve *,.anim .vx>g{animation:none!important;opacity:1}}@media (prefers-reduced-motion:reduce){[style*="animation:vc"]{animation:none!important;opacity:1}circle[style*="vcflash"]{opacity:0!important}}
.wp,.wl{display:flex;align-items:center;justify-content:center;gap:2px;white-space:nowrap;font-weight:700;color:var(--vc-t2)}.wp{height:24px;font-size:13px}.wl{height:16px;font-size:12px}.wp small,.wl small{font-size:10px;color:var(--vc-t3)}.wp .wg,.wl .wg{font-weight:700}.pv-b{position:absolute;left:0}.ph{display:block;justify-self:stretch;margin:0 2px;border-radius:7px;text-align:center;font-size:13px;font-weight:700;line-height:19px;white-space:nowrap}.ph.phd{font-size:15px;line-height:23px}.kce{padding:4px 2px}.kc .kuvl{display:flex;min-height:14px;align-items:center}.kuv{font-size:10px;font-weight:700;border:1px solid;border-radius:6px;padding:0 4px;line-height:13px}.klg .sw{display:inline-block;width:22px;height:7px;border-radius:3px;margin:0 3px 0 8px}.gch{display:inline-block;margin-left:3px;padding:0 3px;border-radius:5px;background:rgba(0,0,0,.32);line-height:14px}
.wf{display:flex;align-items:center;justify-content:center;gap:2px;height:22px;font-size:13px;font-weight:700;color:#fff;white-space:nowrap;text-shadow:0 0 2px #13203A}.wf small{font-size:10px;opacity:.85}.wf .wg{font-weight:700;opacity:.9}
.wn{display:flex;align-items:center;justify-content:center;gap:2px;height:18px;font-size:13px;font-weight:700;white-space:nowrap}
.wn small{font-size:10px}
.gfl{margin-left:3px}
.wn .gch{background:none;padding:0 1px}
.kl{left:0;right:0;justify-items:stretch}.kc{display:flex;flex-direction:column;align-items:center;justify-content:space-evenly;height:100%;min-width:0;padding:5px 2px;box-sizing:border-box;line-height:1.15;white-space:nowrap}
.kc .kh{font-size:13px}.kc .kt{font-size:17px;font-weight:700}.kc .kp{display:flex;align-items:center;gap:2px;min-height:14px;font-size:12px;font-weight:700}
.kc .kv{display:flex;align-items:center;gap:2px;font-size:13px;font-weight:700;color:var(--vc-t2)}.kc .kg{min-height:12px;font-size:10px;color:var(--vc-t3)}
.kc .kd{font-size:15px}.kc .kx{display:flex;align-items:baseline;gap:6px}.kc .kx b{font-size:18px}.kc .kx span{font-size:15px;font-weight:500}
.kc .kb{position:relative;display:block;flex:none;width:70%;height:5px;border-radius:3px}.kc .kb i{position:absolute;top:0;bottom:0;border-radius:3px}
.kc .kr{display:flex;align-items:center;gap:4px;min-height:21px;font-size:12px;font-weight:700}.kc .kr small{font-size:10px;font-weight:500;color:var(--vc-t3)}
.kc .kq{display:inline-flex;align-items:center;gap:3px;height:21px;padding:0 7px;border-radius:11px;box-sizing:border-box}
.kc .ks{display:flex;align-items:center;gap:3px;min-height:14px;font-size:12px;font-weight:700}.kc .vt2{margin-top:0}
.klg{display:inline-flex;align-items:center;gap:3px}
.chipsr{display:flex;flex-wrap:wrap;gap:6px}
.pp{height:28px;box-sizing:border-box;display:flex;align-items:center;gap:5px;padding:0 9px;border-radius:14px;border:1px solid;font-size:13px;font-weight:700;color:var(--vc-texte);white-space:nowrap}
.pp i{width:8px;height:8px;border-radius:4px;flex:none}
.pp span{font-weight:400;color:var(--vc-t2)}
.dl{position:absolute;left:0;border-top:1px dashed var(--vc-creux)}
.bars5{position:absolute;left:0;top:0;height:50px;display:flex;align-items:flex-end;gap:4px}
.bars5 i{border-radius:4px 4px 2px 2px}
.bars5.lbl{height:auto;align-items:flex-start}
.bars5.lbl span{flex:1 1 0;text-align:center;white-space:nowrap;font-size:10px;overflow:visible;min-width:0}
.run{position:absolute;top:52px;height:20px;box-sizing:border-box;border-radius:5px;border:1px solid;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;overflow:hidden;white-space:nowrap}
.ml{position:absolute;top:0;height:92px;border-left:1px dashed var(--vc-creux)}
.b48{display:block;border-radius:3px 3px 1px 1px}
.w3{position:absolute;display:flex;align-items:center;justify-content:center;gap:1px;font-size:10px;font-weight:700;color:var(--vc-vent);white-space:nowrap}
.pe{display:grid;gap:3px;align-items:center}
.pe .h{font-size:10px;font-weight:700;color:var(--vc-t3);text-align:center;white-space:nowrap}
.pe .r{font-size:12px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pe .v{height:24px;border-radius:6px;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700}
.schs{display:flex;flex-wrap:wrap;gap:8px}
/* the Place page ("Lieu"): a card of the Summary, the rows of its blocks */
.cart{border:1.5px solid var(--vc-filet);border-radius:16px;padding:9px 13px 10px;min-width:0;display:flex;flex-direction:column}
.cart .titre{margin-bottom:4px}
.cart .riv{margin-bottom:4px}
.cart .riv .haut{font-size:22px}
.lv{display:flex;align-items:center;gap:8px;font-size:17px;font-weight:700;min-width:0}
.lv{flex-wrap:wrap;row-gap:0}
.lv .fin{margin-left:auto;font-size:14px;font-weight:500;white-space:nowrap}
.lr{display:flex;justify-content:space-between;align-items:baseline;gap:10px;padding:1px 0;font-size:14.5px;line-height:1.25}
.lr b{flex:none;max-width:48%}
.lr span{text-align:right;font-size:13.5px;font-weight:700}
.mas{display:flex;align-items:center;gap:12px;min-width:0}
.mbadge{flex:none;width:36px;height:36px;border-radius:10px;display:grid;place-items:center;font-size:22px;font-weight:800}
.wrow{display:flex;justify-content:space-between;align-items:flex-end;gap:10px;font-size:14px;font-weight:600;flex-wrap:wrap}
.wtr{display:flex;align-items:flex-end;gap:6px;min-width:0}
.cb{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;font-size:14px;font-weight:600;color:var(--vc-t2)}
.schs.lieu{min-width:0}
.schs.lieu.s{gap:5px}
.schs.lieu.s .sch{padding:4px 8px;font-size:12.5px}
.schs.lieu.xs{gap:4px}
.schs.lieu.xs .sch{padding:3px 6px;font-size:12px}
.chips .chip{cursor:pointer}
.sch{border:1.5px solid var(--vc-filet);border-radius:999px;padding:5px 13px;font-size:14px;font-weight:700;color:var(--vc-t2);white-space:nowrap}
.sch.on{border-color:var(--vc-accent);color:var(--vc-accent);background:color-mix(in srgb,var(--vc-accent) 14%,transparent)}
.sch:focus-visible{outline:2px solid var(--vc-accent);outline-offset:2px}
/* the tab of the beach shown and its star: one pill, whose star stretches to the height of the tab (the tabs give back their
   padding on a phone, see pageSea) */
.schx{display:inline-flex;align-items:stretch;border:1.5px solid var(--vc-accent);border-radius:999px;background:color-mix(in srgb,var(--vc-accent) 14%,transparent)}
.schx .sch{border:0;background:none;padding-right:4px}
.bstar{width:26px;margin-right:3px;border-radius:999px;display:grid;place-items:center;flex:none}
.bstar:focus-visible{outline:2px solid var(--vc-accent);outline-offset:-2px}
.mth{display:flex;align-items:baseline;gap:10px;min-width:0}
.mth b{font-size:22px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mth span{font-size:13px;color:var(--vc-t3);white-space:nowrap;margin-left:auto}
.mts2{font-size:14px;margin-top:-6px}
.mts{display:grid;gap:8px}
.mt{border:1.5px solid var(--vc-filet);border-radius:12px;padding:8px 10px;min-width:0;display:flex;flex-direction:column;gap:1px}
.mt .k{font-size:12px;color:var(--vc-t2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mt .v{font-size:19px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mt .d{font-size:11.5px;color:var(--vc-t2);line-height:1.25;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.mt.mtav{flex-direction:row;align-items:center;gap:8px}
.mt .sq{flex:none;width:34px;height:34px;border-radius:9px;border:1.5px solid;display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:800}
.mtt{display:flex;flex-direction:column;min-width:0}
.mtt .v{font-size:16px}
.bul{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:12px;align-items:center}
.bul.b3{grid-template-columns:minmax(0,1fr) auto minmax(0,1fr)}
.bul.b3 .pb:first-child{margin-top:0}
.bds{display:flex;flex-direction:column;gap:6px;min-width:0}
.bd{display:flex;align-items:center;gap:10px;border:1px solid;border-radius:10px;padding:6px 10px;font-size:13px;color:var(--vc-texte)}
.bd b{font-size:18px;font-weight:800}
.pb{display:block;margin-top:5px;font-size:13px;line-height:1.3}
.pb span::before{content:' · '}
.pb b{font-size:14px}
.pb span{color:var(--vc-t2)}
.bul.b3 .pb span{display:block}.bul.b3 .pb span::before{content:none}
.sw{display:inline-block;width:8px;height:8px;border-radius:2px;margin:0 3px 0 4px;vertical-align:0}
.mb{display:flex;align-items:flex-end;justify-content:center;height:38px;width:100%}
.mb i{display:block;width:min(16px,62%);border-radius:4px}
.mjs{display:grid;gap:2px}
.mj{display:flex;flex-direction:column;align-items:center;gap:3px;min-width:0}
.mj>b{font-size:13px;white-space:nowrap}
.mj .sn{height:19px;border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700;padding:0 6px;white-space:nowrap}
.mj .tt{display:flex;flex-direction:column;align-items:center;font-size:12px;line-height:1.2;white-space:nowrap}
.mj .tt b{font-size:14px}
.bh{display:flex;align-items:center;gap:12px;min-width:0}
.bht{display:flex;flex-direction:column;gap:2px;min-width:0;flex:1 1 auto}
.bht b{font-size:19px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bht span{font-size:12.5px;color:var(--vc-t2);line-height:1.25}
.beau{display:flex;flex-direction:column;align-items:flex-end;flex:none;line-height:1.05}
.beau small{font-size:11px;color:var(--vc-t3)}
.beau b{font-size:26px;font-weight:700;color:var(--vc-pluie)}
.bts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.bt{border:1.5px solid var(--vc-filet);border-radius:12px;padding:6px 8px;min-width:0;display:flex;flex-direction:column;gap:1px}
.bt .k{font-size:11px;color:var(--vc-t2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bt .v{display:flex;align-items:center;gap:4px;font-size:15px;font-weight:700;min-width:0}
.bt .v span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.bt .d{font-size:11px;color:var(--vc-t2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bact{display:grid;align-items:center;column-gap:8px;min-width:0;border-top:1px solid var(--vc-filet)}
.bact.hd{height:18px;border-top:0;margin-bottom:2px}
.bl{display:grid;column-gap:8px;align-items:baseline;min-width:0}
.bact.hd .bl>b{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--vc-t3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bact.hd .bl>span{font-size:10.5px;color:var(--vc-t4);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bticks{position:relative;height:13px}
.bticks span{position:absolute;top:0;font-size:10px;font-weight:700;color:var(--vc-t3);white-space:nowrap}
.bw{display:flex;flex-direction:column;justify-content:center;min-width:0;line-height:1.15}
.bw .an,.bw .bl>b{font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bw small{font-size:11px;color:var(--vc-t3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bstrip{display:grid;grid-template-columns:repeat(24,minmax(0,1fr));gap:1px;height:14px}
.bstrip i{display:block;border-radius:2px}
.bparts{display:flex;align-items:center;gap:12px;min-width:0}
.bprs{flex:1 1 auto;min-width:0;display:flex;flex-direction:column}
.bpr{display:grid;grid-template-columns:10px minmax(0,1fr) auto;align-items:center;column-gap:8px;padding:5px 0;border-top:1px solid var(--vc-filet)}
.bpr.free{grid-template-columns:10px minmax(min-content,1fr) auto}
.bpr:first-child{border-top:0}
.bto{cursor:pointer}
.bto.on{border-color:var(--vc-accent)}
.bt .chev{color:var(--vc-accent);font-weight:700}
.sfr{display:flex;align-items:center;gap:14px;min-width:0}
.sfk{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:7px;font-size:13px;color:var(--vc-t2);flex:1 1 auto;min-width:0}
.sfk li{display:flex;align-items:center;gap:8px}.sfk i{display:block;width:16px;height:4px;border-radius:2px;flex:none}
.sfs{display:flex;flex-direction:column;align-items:center;position:relative;flex:none;line-height:1.05;width:62px}
.sfs svg{display:block}.sfs b{position:absolute;top:17px;font-size:21px}.sfs small{font-size:11px;color:var(--vc-t3);margin-top:2px}
.sfc{display:flex;flex-wrap:wrap;gap:6px}
.ch{border:1.5px solid var(--vc-filet);border-radius:999px;padding:3px 10px;font-size:13px;color:var(--vc-t2)}
.sfd{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px 12px;margin:0;font-size:14px}.sfd dt{color:var(--vc-t2)}.sfd dd{margin:0;font-weight:700;text-align:right}
.sfjs,.plhs,.plds{display:grid;gap:6px}
.sfj{display:flex;flex-direction:column;gap:2px;border:1.5px solid var(--vc-filet);border-radius:12px;padding:6px 8px;min-width:0;font-size:12.5px}
.sfj b{font-size:14px}.sfj span{overflow-wrap:break-word}
.mc{container-type:inline-size}
.mc-head,.mc-row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.mc-head{margin-bottom:8px}.mc-head .schs{gap:5px}
.mc-head .sch{font-size:13px;padding:6px 9px;white-space:normal;overflow-wrap:anywhere}
.mc-head .schx{min-width:0}
.mc-switch{display:flex;gap:3px;padding:3px;border-radius:12px;background:var(--vc-piste);min-width:0}
.mc-switch button,.mc-profiles button{padding:7px 12px;border-radius:9px;font-size:14px;font-weight:650;color:var(--vc-t2);text-align:center;flex:1}
.mc-switch button[aria-pressed=true],.mc-profiles button[aria-pressed=true]{background:var(--vc-texte);color:var(--vc-sur)}
.mc-time{position:relative;margin:2px 0 6px;--pill:25px}
.mc-now{position:absolute;top:0;right:0;z-index:2;height:23px;padding:0 10px;font-size:12px;font-weight:650;color:var(--vc-t2);border:1px solid var(--vc-filet);border-radius:9px}
.mc-rv{position:relative;padding-top:var(--pill)}
.mc-rv svg{display:block;max-width:100%}
.mc-cur{position:absolute;top:0;z-index:2;display:grid;grid-template-columns:28px minmax(0,1fr) 28px;align-items:center;height:23px;border-radius:12px;background:var(--vc-accent);color:var(--vc-sur);font-size:13px;font-weight:750;text-align:center}
.mc-cur output{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mc-cur button{height:23px;font-size:11px;color:inherit;padding:0}
.mc-cur button:disabled{opacity:.35}
.mc-rin{-webkit-appearance:none;appearance:none;position:absolute;z-index:1;top:var(--pill);bottom:0;margin:0;padding:0;background:transparent;opacity:0;cursor:pointer;touch-action:pan-y}
.mc-rin::-webkit-slider-runnable-track{height:100%;background:transparent}
.mc-rin::-webkit-slider-thumb{-webkit-appearance:none;width:2px;height:100%;background:transparent;border:0}
.mc-rin::-moz-range-track{height:100%;background:transparent}
.mc-rin::-moz-range-thumb{width:2px;height:100%;background:transparent;border:0}
.mc-time:has(.mc-rin:focus-visible){outline:2px solid var(--vc-accent);outline-offset:2px;border-radius:8px}
.mc-plage{gap:7px}
.mc-tide{font-size:13px;font-weight:600;line-height:1.3;color:var(--vc-t2)}
.mc-extra summary{padding:10px 8px;cursor:pointer;border-block:1px solid var(--vc-filet);font-size:14px;font-weight:650;color:var(--vc-t2)}
.mc-extra[open] summary{margin-bottom:10px}
.mc-extra .pied{margin-top:0}
.mc-scene{position:relative;overflow:hidden;border-radius:14px;color:#fff;isolation:isolate;display:flex;align-items:center;min-height:120px;background:#1a566c}
.mc-scene svg,.mc-scene:before{position:absolute;inset:0;width:100%;height:100%;z-index:-2}
.mc-scene:before{content:"";z-index:-1;background:linear-gradient(90deg,#06203bf2,#06203b99 50%,transparent 86%)}
.mc-scene>div{padding:11px 16px;display:grid;gap:5px;font-size:14px;font-weight:550;max-width:76%}
.mc-scene b{font-size:clamp(22px,4cqw,30px);letter-spacing:-.6px}
.mc-hours{display:grid;gap:2px;line-height:1.25;font-variant-numeric:tabular-nums}
.mc-hours>*{font-size:13px;display:grid;align-items:center;grid-auto-rows:23px;padding:5px 0}
.mc-hours small{font-size:11px;color:var(--vc-t3)}
.mc-hours>div{color:var(--vc-t2);padding-right:7px}
.mc-hours button{text-align:center;border-radius:10px;background:var(--vc-piste)}
.mc-hours button:hover{box-shadow:inset 0 0 0 1px var(--vc-accent)}
.mc-hours button[aria-pressed=true]{color:var(--vc-sur);background:var(--vc-texte);font-weight:700}
.ton{color:var(--t)}.mc-hours button[aria-pressed=true] .ton{color:var(--ti)}.mc-hours.mtn-hours button[aria-pressed=true] .ton{color:var(--t)}
.mc-hours .mc-sky{display:grid;place-items:center}
.mtn{container-type:inline-size}.mtn-tabs{margin-left:auto}
.mtn .st{flex-wrap:wrap;height:auto;min-height:16px;row-gap:1px} /* a title and the word beside it that do not fit on one line: the word goes under the title, whole, rather than either being cut (at 300 px, "vent 10 m" read "vent ...", and the title of the snow lost its end: review of 2026-12-21) */
.mtn .st b{min-width:0;overflow:hidden;text-overflow:ellipsis} /* a title alone wider than the card ends in an ellipsis rather than past it */
.mtn .st>span{flex:none;max-width:100%} /* its word whole (the day of the snow, who wrote the bulletin, the legend of the days), on the title's line or under it */
.mtn .mt:not(.mtsum)>.d{display:block;overflow:visible} /* the words under a figure of the tiles (the freezing level, the fresh snow) whole, on as many lines as they take: "0 °C sous le pied, d'après les températures" was cut after two at 300 px */
.mtsum{gap:12px}.mtsum .mtt{flex:1 1 auto;gap:2px}.mtsum .v{white-space:normal;overflow:visible;line-height:1.2}
.mtsum .d{-webkit-line-clamp:3}.mtsum .sq{align-self:flex-start}
.mtn-hours i{font-style:normal;font-weight:700}
.mc-hours.mtn-hours button[aria-pressed=true]{color:var(--vc-texte);background:color-mix(in srgb,var(--vc-accent) 20%,transparent);box-shadow:inset 0 0 0 1.5px var(--vc-accent)}
.mtn-hours b{font-weight:700}
.mc-wind{gap:12px}.mc-summary{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:7px}
.mc-summary .bt .v{font-size:21px}
.mc-profiles{display:flex;justify-content:center;gap:4px}
.mc-profiles button{padding:4px;font-size:12px;border:1px solid var(--vc-filet)}
.mc-profiles svg{width:100%;height:34px;display:block}
.mc-body .bt .k,.mc-body .bt .d,.mc-body .bt .v span{white-space:normal;overflow-wrap:anywhere}
@container(max-width:540px){
  .mc-head .mc-switch{width:100%}.mc-switch button{min-height:36px}
  .mc-scene:before{background:linear-gradient(90deg,#06203bf2,#06203ba8 66%,#06203b22)}
  .mc-scene>div{max-width:95%;padding:10px;font-size:13px}
  .mc-scene{min-height:110px}
  .mc-head .mc-switch{padding:1px}
  .mc-head{margin-bottom:0}
  .mc-time{margin-block:2px}
  .mc-plage{gap:5px}
  .mc-hours>*{grid-auto-rows:20px;padding-block:3px}
  .mc-extra summary{padding-block:8px}
  .mc-sky svg{width:20px;height:20px}
  .mc-body .bts{grid-template-columns:repeat(2,minmax(0,1fr))}
  .mc-hours>*{font-size:12px}.mc-hours>div{padding-right:1px}
}
.stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.stat{border:1.5px solid var(--vc-filet);border-radius:12px;padding:6px 8px;display:flex;flex-direction:column;gap:1px;min-width:0}.stat b{font-size:22px}.stat span{font-size:11.5px;color:var(--vc-t2)}
.plh,.pld{display:flex;flex-direction:column;align-items:center;gap:3px;min-width:0;font-size:12.5px;white-space:nowrap;line-height:1.15}
.plh b,.pld b{font-size:12.5px;color:var(--vc-t2)}.pltmp{font-weight:700;font-size:15px}
.bback{font-size:11px;font-weight:700;color:var(--vc-accent);white-space:nowrap}
.bmer .note.one{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bpr>.bpd{width:10px;height:10px;border-radius:50%}
.bpn,.bpv{display:flex;flex-direction:column;min-width:0;line-height:1.2}
.bpv{align-items:flex-end}
.bpn b{font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bpv b{font-size:14px;font-weight:700;white-space:nowrap}
.bpn small,.bpv small{font-size:11px;color:var(--vc-t3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bpr.free b,.bpr.free small{white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:break-word}
.btab{display:grid;gap:3px;align-items:center}
.btab .h{font-size:10px;font-weight:700;color:var(--vc-t3);text-align:center;white-space:nowrap}
.btab .l{font-size:11px;font-weight:700;color:var(--vc-t2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.btab .l small{font-size:10px;font-weight:500;color:var(--vc-t3)}
.btab .c{border-radius:5px;display:flex;align-items:center;justify-content:center;gap:2px;font-size:11px;font-weight:700;white-space:nowrap;overflow:hidden;min-width:0}
.carte-page{display:flex;flex-direction:column;gap:10px;height:100%;min-height:0}
.carte-page .pied{margin-top:0}
.carte-zone{position:relative;flex:1 1 auto;min-height:200px;border-radius:14px;overflow:hidden;border:1.5px solid var(--vc-filet)}
.carte-box,.carte-box .carte-gl{position:absolute;inset:0}.carte-box.off{visibility:hidden}
.carte-pins{position:absolute;inset:0;pointer-events:none;overflow:hidden;z-index:2}
.vigie-pin{position:absolute;pointer-events:auto;z-index:2;display:flex;align-items:center;gap:5px;height:26px;max-width:190px;padding:0 9px 0 7px;border:1px solid var(--s-line);border-radius:13px;box-sizing:border-box;background:color-mix(in srgb,var(--s-surface) 94%,transparent);color:var(--s-ink);font-size:13px;font-weight:600;line-height:1;font-variant-numeric:tabular-nums;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.25)}
.vigie-pin.selected{border-color:var(--s-accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--s-accent) 35%,transparent);z-index:3}
.vigie-pin .pd{flex:none;width:10px;height:10px;border-radius:50%;box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--s-ink) 30%,transparent)}
.vigie-pin .pd.none{border:1px dashed var(--s-muted);box-shadow:none;box-sizing:border-box}
.vigie-pin .pt{overflow:hidden;text-overflow:ellipsis}
.vigie-pin svg.pi{flex:none;width:13px;height:13px;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
.vigie-pin .ptd{color:var(--s-accent)}
.fav{position:absolute;pointer-events:none;z-index:4;filter:drop-shadow(0 1px 1px rgba(0,0,0,.5))}
.fiche{position:absolute;left:8px;right:8px;bottom:8px;z-index:5;max-width:440px;box-sizing:border-box;background:var(--vc-carte);border:1.5px solid var(--vc-filet);border-radius:14px;padding:12px 12px 10px;display:flex;flex-direction:column;gap:8px;box-shadow:0 6px 18px rgba(0,0,0,.35);line-height:normal;color:var(--vc-texte)}
.fiche .fh{display:flex;align-items:flex-start;gap:8px}
.fiche .fn{flex:1 1 auto;min-width:0}
.fiche .fn b{display:block;font-size:17px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fiche .fn small{display:block;font-size:13px;color:var(--vc-t3);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fiche .x{width:28px;height:28px;border-radius:50%;border:1.5px solid var(--vc-filet);display:grid;place-items:center;flex:none}
.fiche .fvds{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:5px}
.fiche .fvds span{display:flex;align-items:center;justify-content:center;gap:4px;border-radius:9px;padding:5px 2px;font-size:12px;font-weight:700;white-space:nowrap;overflow:hidden;min-width:0}
.fiche .fnow{font-size:13px;color:var(--vc-t2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fiche .fnow b{color:var(--vc-texte)}
.fiche .fpart{font-size:13px;line-height:1.35;color:var(--vc-t2)}
.fiche .fpart b{color:var(--vc-texte)}
.fiche .fw{display:inline-flex;align-items:center;gap:3px;vertical-align:-2px}
.fiche .acts{display:flex;gap:8px}
.fiche .acts button{display:flex;align-items:center;justify-content:center;gap:6px;border-radius:11px;padding:8px 12px;font-size:14px;font-weight:700;border:1.5px solid var(--vc-filet);white-space:nowrap}
.fiche .acts button.go{flex:1 1 auto;background:var(--vc-accent);border-color:var(--vc-accent);color:var(--vc-sur)}
.fiche .plein{font-size:12px;color:var(--vc-t2)}
.keep[disabled],.bstar[disabled]{opacity:.45;cursor:default}
.carte-msg{position:absolute;inset:0;z-index:4;display:grid;place-items:center;padding:16px;text-align:center;color:var(--vc-t3);font-size:14px;pointer-events:none}
.carte-zone .maplibregl-ctrl-attrib{font-size:10px}
/* the weather of the towns: the pills of the home map of the website (vigie-web MapView.svelte), its bar of moments */
.carte-towns{position:absolute;inset:0;pointer-events:none;overflow:hidden;z-index:1}
.vigie-town{position:absolute;left:0;top:0;pointer-events:auto;display:flex;flex-direction:column;align-items:center;gap:1px;color:var(--s-ink);font-size:12px;font-weight:600;line-height:1;text-align:center}
.vigie-town .tpl{display:flex;align-items:center;gap:3px;height:28px;box-sizing:border-box;padding:0 8px 0 3px;border:1px solid var(--s-line);border-radius:14px;background:color-mix(in srgb,var(--s-surface) 94%,transparent);box-shadow:0 1px 3px rgba(0,0,0,.22);white-space:nowrap;font-variant-numeric:tabular-nums}
.vigie-town.selected .tpl,.vigie-town:focus-visible .tpl{border-color:var(--s-accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--s-accent) 30%,transparent)}
.vigie-town:focus-visible{outline:none}
.vigie-town .tpl b{font-size:15px;font-weight:700}
.vigie-town .tpl .lo{font-size:12px;opacity:.9}
.vigie-town .tpl .rn,.vigie-town .tpl .wd{display:flex;align-items:center;gap:1px;margin-left:2px;padding-left:4px;border-left:1px solid var(--s-line);font-size:11.5px}
.vigie-town .dr,.vigie-town .ar{width:10px;height:11px;fill:currentColor;display:block}
.vigie-town .nm svg{display:inline-block;vertical-align:-1px;margin-right:2px}
.vigie-town .nm{max-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11.5px;line-height:13px;text-shadow:0 0 2px var(--s-surface),0 0 3px var(--s-surface),0 0 4px var(--s-surface)}
.clq{position:absolute;left:8px;top:8px;z-index:4;width:34px;height:34px;border-radius:9px;display:grid;place-items:center;background:var(--vc-carte);border:1.5px solid var(--vc-filet);box-shadow:0 1px 4px rgba(0,0,0,.25)}
.clq.open{border-color:var(--vc-accent)}
.clq-menu{position:absolute;left:8px;top:48px;z-index:6;width:236px;max-width:calc(100% - 16px);box-sizing:border-box;background:var(--vc-carte);border:1.5px solid var(--vc-filet);border-radius:12px;padding:6px;box-shadow:0 6px 18px rgba(0,0,0,.35);display:flex;flex-direction:column;gap:2px;color:var(--vc-texte)}
.clq-menu .t{font-size:11px;font-weight:700;color:var(--vc-t3);text-transform:uppercase;letter-spacing:.04em;padding:4px 8px 2px}
.clq-menu button{display:flex;align-items:flex-start;gap:9px;padding:8px;border-radius:8px;font-size:14px;font-weight:600;line-height:18px}
.clq-menu button .bx{width:18px;height:18px;box-sizing:border-box;border-radius:5px;border:1.5px solid var(--vc-t3);display:grid;place-items:center;flex:none}
.clq-menu button[aria-checked="true"] .bx{background:var(--vc-accent);border-color:var(--vc-accent)}
.clq-menu small{display:block;font-size:12px;font-weight:500;line-height:1.3;color:var(--vc-t3);margin-top:2px}
.carte-mine{position:absolute;inset:0;pointer-events:none;overflow:hidden;z-index:3}
.vigie-mine{position:absolute;pointer-events:auto;display:flex;align-items:center;gap:6px;height:26px;padding:0 9px 0 0;border:1px solid var(--s-line);border-radius:13px;box-sizing:border-box;background:color-mix(in srgb,var(--s-surface) 94%,transparent);color:var(--s-ink);font-size:13px;font-weight:600;line-height:1;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.25)}
.vigie-mine .mi{flex:none;width:26px;height:26px;margin:-1px 0 -1px -1px;border-radius:50%;display:grid;place-items:center;background:var(--s-accent)}
.vigie-mine .mn{min-width:0;display:flex;gap:5px;font-variant-numeric:tabular-nums}
.vigie-mine .mnom{min-width:0;overflow:hidden;text-overflow:ellipsis}
.vigie-mine .mn b{flex:none;font-weight:700}
.vigie-mine:not(:has(.mn)){padding:0;width:26px}
.vigie-mine.gauche{flex-direction:row-reverse;padding:0 0 0 9px}
.vigie-mine.gauche .mi{margin:-1px -1px -1px 0}
.vigie-mine.selected{border-color:var(--s-accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--s-accent) 35%,transparent);z-index:2}
.vigie-mine.maison{pointer-events:none}
.vigie-mine.maison .mi{background:var(--s-surface);box-shadow:inset 0 0 0 1px var(--s-line)}
.vigie-mine.maison .mn{color:var(--s-muted)}
.vigie-pick{position:absolute;transform:translate(-50%,-100%);line-height:0;pointer-events:none;filter:drop-shadow(0 2px 3px rgba(0,0,0,.45))}
.pick-hint{position:absolute;top:8px;left:50px;right:50px;z-index:4;margin:0 auto;width:max-content;max-width:calc(100% - 100px);box-sizing:border-box;display:flex;align-items:center;gap:6px;padding:6px 10px;border-radius:10px;background:var(--vc-carte);border:1px solid var(--vc-filet);box-shadow:0 2px 8px rgba(0,0,0,.25);font-size:12px;line-height:1.3;color:var(--vc-t2);pointer-events:none}
.pick-hint svg{flex:none}
.fiche .fn b svg{display:inline-block;vertical-align:-2px;margin-right:5px}
.fiche .acts{flex-wrap:wrap}
.fiche .acts button.keep{flex:1 1 auto}
.fiche .acts button.ic{flex:none;padding:8px 10px}
.fiche .acts button:disabled{opacity:.45;cursor:default}
.nommer{display:flex;flex-direction:column;gap:8px}
.nommer .nl{display:flex;justify-content:space-between;align-items:baseline;font-size:11px;font-weight:700;color:var(--vc-t3);text-transform:uppercase;letter-spacing:.04em}
.nommer .nl small{font-size:12px;font-weight:500;text-transform:none;letter-spacing:0;color:var(--vc-t4);font-variant-numeric:tabular-nums}
.nommer input{font:inherit;font-size:16px;font-weight:600;color:var(--vc-texte);background:var(--vc-creux);border:1.5px solid var(--vc-accent);border-radius:10px;padding:9px 11px;outline:none;width:100%;box-sizing:border-box}
.nommer input::placeholder{color:var(--vc-t4);font-weight:500}
.nommer .nid{display:flex;flex-wrap:wrap;gap:6px}
.nommer .nid button{font-size:13px;font-weight:600;padding:5px 10px;border-radius:14px;border:1px solid var(--vc-filet);color:var(--vc-t2)}
.nommer .nics{display:flex;gap:6px}
.nommer .nic{flex:1 1 0;height:36px;border-radius:9px;border:1.5px solid var(--vc-filet);display:grid;place-items:center}
.nommer .nic.on{background:var(--vc-accent);border-color:var(--vc-accent)}
.lieux-liste .ll{display:flex;flex-direction:column;gap:2px;max-height:240px;overflow-y:auto}
.lieux-liste .lr,.lieux-menu button{display:flex;align-items:center;gap:10px;padding:8px;border-radius:9px;width:100%;box-sizing:border-box}
.lieux-liste .lr.on,.lieux-menu button[aria-checked="true"]{background:color-mix(in srgb,var(--vc-accent) 14%,transparent)}
.lieux-liste .ln,.lieux-menu button span{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;gap:1px}
.lieux-liste .ln b,.lieux-menu b{font-size:15px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lieux-liste .ln small,.lieux-menu small{font-size:12px;color:var(--vc-t3);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lieux-liste .lt{font-size:16px;font-weight:700;font-variant-numeric:tabular-nums}
.lieux-menu{margin:4px 0 10px;padding:6px;border:1.5px solid var(--vc-filet);border-radius:12px;background:var(--vc-carte);display:flex;flex-direction:column;gap:2px;box-shadow:0 6px 18px rgba(0,0,0,.25);color:var(--vc-texte)}
.lieux-menu .add{border-top:1px solid var(--vc-filet);border-radius:0 0 9px 9px;margin-top:2px}
.lieu.choix,.lh.choix{border-radius:8px;padding:2px 0;margin:-2px 0}
.lieu.choix>svg:last-child,.lh.choix>svg:last-child{flex:none}
.vide .retour{display:block;margin:14px auto 0;padding:8px 14px;border-radius:10px;border:1.5px solid var(--vc-filet);font-weight:700}
.vt-moments{position:absolute;left:8px;bottom:8px;z-index:4;display:flex;align-items:center;gap:4px;max-width:calc(100% - 52px);box-sizing:border-box;overflow-x:auto;padding:5px 6px;background:var(--vc-carte);border:1px solid var(--vc-filet);border-radius:12px;box-shadow:0 2px 10px rgba(0,0,0,.18);scrollbar-width:none;touch-action:pan-x}
.vt-moments::-webkit-scrollbar{display:none}
.vt-moments button{flex:none;padding:6px 9px;border:1px solid transparent;border-radius:8px;color:var(--vc-texte);font-size:13px;font-weight:600;line-height:1;white-space:nowrap}
.vt-moments button[aria-pressed="true"]{background:var(--vc-accent);color:var(--vc-sur)}
.carte-flow{position:absolute;left:0;top:0;width:100%;height:100%;pointer-events:none}
.carte-wind{position:absolute;inset:0;pointer-events:none;overflow:hidden;z-index:3}
.vigie-wind{position:absolute;left:0;top:0;pointer-events:auto;padding:0;border:0;background:none;line-height:0;cursor:pointer}
.vigie-wind svg{display:block;filter:drop-shadow(0 1px 1.5px rgba(0,0,0,.3))}
.vigie-wind svg text{font-family:inherit}
.vigie-wind .gust{position:absolute;left:calc(50% + var(--r) * .55);top:calc(50% - var(--r) * 1.25);font-size:calc(var(--r) * .7);font-weight:700;line-height:1;color:var(--s-ink);text-shadow:0 0 2px var(--s-surface),0 0 2px var(--s-surface),0 0 3px var(--s-surface);pointer-events:none}
.vigie-wind.selected::after{content:'';position:absolute;left:50%;top:50%;width:calc(var(--r) * 2 + 8px);height:calc(var(--r) * 2 + 8px);box-sizing:border-box;border:2px solid var(--s-accent);border-radius:50%;transform:translate(-50%,-50%)}
.carte-legend{flex:none;display:flex;flex-direction:column;gap:4px;font-size:12px;line-height:1.35;color:var(--vc-t3);margin-top:-2px}
.carte-legend .lg{display:flex;flex-wrap:wrap;align-items:center;gap:3px 10px}
.carte-legend b{color:var(--vc-t2);font-weight:600}
.carte-legend span{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}
.carte-legend .ink{width:16px;height:2px;border-radius:1px}
.carte-legend .dot{width:9px;height:9px;border-radius:50%}
.carte-radar{position:absolute;left:8px;bottom:8px;z-index:4;width:min(300px,calc(100% - 16px));box-sizing:border-box;display:flex;flex-direction:column;gap:5px;padding:7px 10px 6px;background:var(--vc-carte);border:1px solid var(--vc-filet);border-radius:12px;box-shadow:0 2px 10px rgba(0,0,0,.18);color:var(--vc-texte)}
.carte-radar .rt{font-size:13px;font-weight:600;line-height:1.25}
.carte-radar .rc{display:flex;align-items:center;gap:8px}
.carte-radar .rp{flex:none;display:inline-flex;align-items:center;justify-content:center;gap:5px;min-width:72px;padding:6px 10px;border-radius:999px;background:var(--vc-accent);color:var(--vc-sur);font-size:12px;font-weight:600;line-height:1}
.carte-radar .rp svg{width:11px;height:11px;fill:currentColor}
.carte-radar input[type=range]{flex:1 1 auto;min-width:0;margin:0;accent-color:var(--vc-accent);touch-action:pan-y}
.carte-radar .rl{display:flex;height:8px;border-radius:4px;overflow:hidden;border:1px solid var(--vc-filet)}
.carte-radar .rl i{flex:1 1 0}
.carte-radar .rk{position:relative;height:13px;font-size:10.5px;line-height:13px;color:var(--vc-t3)}
.carte-radar .rk span{position:absolute;top:0;white-space:nowrap}
.carte-radar .rn{font-size:11px;line-height:1.3;color:var(--vc-t3)}
.fiche .wnow{display:flex;align-items:center;gap:10px}
.fiche .wnow .wb{flex:none;line-height:0}
.fiche .wnow .wb svg{filter:drop-shadow(0 1px 1.5px rgba(0,0,0,.3))}
.fiche .wnow div{display:flex;flex-direction:column;gap:2px;font-size:14px;min-width:0}
.fiche .wnow small{color:var(--vc-t2);font-size:13px}
.fiche .wnote{font-size:12px;color:var(--vc-t3)}
.fiche .tnow{display:flex;align-items:center;gap:8px;min-width:0}
.fiche .tnow .tt{font-size:30px;font-weight:700;line-height:1;flex:none}
.fiche .tnow .tf{display:flex;flex-direction:column;gap:2px;min-width:0}
.fiche .tnow .tf b{font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.fiche .tnow .tf small{display:flex;align-items:center;gap:3px;font-size:12px;color:var(--vc-t2);white-space:nowrap;overflow:hidden}
.fiche .tuile{height:50px}
.fiche .thrs{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:2px}
.fiche .thr{display:flex;flex-direction:column;align-items:center;gap:1px;padding:3px 0 4px;border-radius:6px;font-size:11px;color:var(--vc-t2);min-width:0}
.fiche .thr.first{box-shadow:inset 0 0 0 1.5px color-mix(in srgb,var(--vc-accent) 60%,transparent)}
.fiche .thr b{font-size:14px;line-height:1.1}
.fiche .thr i{font-style:normal;min-height:13px;display:flex;align-items:center;gap:1px;white-space:nowrap}
.fiche .tday{display:flex;align-items:baseline;gap:8px;font-size:13px;color:var(--vc-t2);border-top:1px solid var(--vc-filet);padding-top:6px}
.fiche .tday b{font-size:15px}
.fiche .tday .mm{margin-left:auto}
`;

// ------------------------------------------------------------------------------------------------------------------ the map
// The Map page (ADR 0048 of the API; sketch "Carte · fiche d'abord" of 2026-11-28): the spots of the instance on a map of the
// coast, each coloured by the verdict of the activity chosen (the best of the daylight hours of the next 24, as on the pins of
// the website's `/sea` page) with a figure of its hour beside it, and the places of the coast (bathing sites, ports, slipways,
// anchorages, dive sites). A touch on a spot opens its sheet: its four verdicts, its hour, a star that keeps it among the
// beaches of the Sea page (`vigie/card/favorites/set`: six at most, shared by every screen of the entry) and its Sea page. A
// place that is not a spot has a sheet without them (no surf forecast there). MapLibre GL JS is served by the integration
// beside the card and loaded only when the page opens; the background is OpenFreeMap's, in the website's two styles, with
// the names in French where the tiles have them (vigie-web `src/lib/basemap.ts`).
const MAPLIBRE_VERSION = '6.14.0'; // the integration's `frontend/maplibre/`, its digests checked by `tests_ha/test_map.py`
// Where the card was loaded from (`/local/vigie/`, where the integration copies it with compressed copies of MapLibre, or
// `/vigie/`): read from the stack of an error thrown while the file runs. A module has no `document.currentScript`, and
// `import.meta` would make the file one that the tests' Node cannot run; `/vigie/` when the stack does not say.
const CARD_HOME = (() => {
  try { throw new Error('where'); } catch (err) {
    const m = String(err?.stack || '').match(/(https?:\/\/[^\s'"()]*?\/)vigie-card\.js/);
    return m ? m[1] : '/vigie/';
  }
})();
const MAP_LIB = `${CARD_HOME}maplibre/maplibre-gl.mjs?v=${MAPLIBRE_VERSION}`;
const MAP_CSS = `${CARD_HOME}maplibre/maplibre-gl.css?v=${MAPLIBRE_VERSION}`;
let mapLib = null;
const loadMapLib = () => (mapLib ||= import(MAP_LIB).catch((err) => { mapLib = null; throw err; }));
// MapLibre 6 draws with WebGL 2: a screen without it keeps the other pages, and this one says that the map is not available.
let webgl2 = null;
function hasWebgl2() {
  if (webgl2 !== null) return webgl2;
  try {
    const gl = document.createElement('canvas').getContext('webgl2');
    webgl2 = !!gl;
    gl?.getExtension('WEBGL_lose_context')?.loseContext(); // the test does not keep a context of the few a page has
  } catch (err) { webgl2 = false; }
  return webgl2;
}
const MAP_STYLE_URL = { dark: 'https://tiles.openfreemap.org/styles/dark', light: 'https://tiles.openfreemap.org/styles/positron' };
// Vigie's own base map (vigie-web `docs/basemap.md`): the website's style, given by the integration (`vigie/card/basemap`,
// `basemap.py`), names its tiles with the protocol `vigie-base://tile/{z}/{x}/{y}?local=<folder>&then=<OpenFreeMap's tile>`.
// A tile the copy holds (the world up to zoom 5, France and its overseas departments up to 8: vigie-web
// `src/lib/basemap-coverage.json`) is read there, a few times lighter and kept a year by the browser; any other, or one the copy
// cannot give, is OpenFreeMap's. One source and one set of layers: the map and the towns read from its tiles work as before.
// An instance without the copy gives no style, and the map draws OpenFreeMap's as before.
const BASEMAP_PROTOCOL = 'vigie-base';
const BASEMAP_WORLD_ZOOM = 5, BASEMAP_MAX_ZOOM = 8;
const BASEMAP_BOXES = [ // west, south, east, north: mainland France, Guadeloupe, Martinique, Guyane, La Réunion, Mayotte
  [-5.6, 41.2, 9.9, 51.3], [-63.2, 15.8, -60.9, 18.2], [-61.3, 14.3, -60.7, 14.95], [-54.7, 2.1, -51.5, 5.9],
  [55.1, -21.45, 55.9, -20.8], [44.9, -13.1, 45.35, -12.6],
];
const BASEMAP_WAIT_MS = 3000; // the map does not wait longer for the integration's style: OpenFreeMap's then, ours next time
let basemapProtocolAdded = false;
const basemapStyles = new Map(); // `entry|theme` -> the promise of the integration's style (null: OpenFreeMap's)
// Whether Vigie's copy holds a tile (vigie-web `heldTile`).
function basemapHeld(z, x, y) {
  if (!Number.isInteger(z) || z < 0 || z > BASEMAP_MAX_ZOOM) return false;
  if (z <= BASEMAP_WORLD_ZOOM) return true;
  const n = 2 ** z, at = (v) => Math.min(n - 1, Math.max(0, Math.floor(v * n)));
  const mx = (lon) => (lon + 180) / 360;
  const my = (lat) => { const r = (lat * Math.PI) / 180; return (1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2; };
  return BASEMAP_BOXES.some(([w, s, e, nn]) => x >= at(mx(w)) && x <= at(mx(e)) && y >= at(my(nn)) && y <= at(my(s)));
}
// The tile, where Vigie's copy of it is (null when the copy does not hold it), and OpenFreeMap's address of it.
function basemapAddresses(url) {
  const parsed = new URL(url);
  const [z, x, y] = parsed.pathname.split('/').filter(Boolean).map(Number);
  const local = parsed.searchParams.get('local'), then = parsed.searchParams.get('then');
  if (parsed.protocol !== `${BASEMAP_PROTOCOL}:` || ![z, x, y].every(Number.isInteger) || !then) throw new Error(`Vigie card: not a tile of the base map: ${url}`);
  return { local: local && basemapHeld(z, x, y) ? `${local}/${z}/${x}/${y}.pbf` : null, then };
}
// A tile for MapLibre (`addProtocol`): Vigie's when its copy holds it, else (or when the copy cannot give it) OpenFreeMap's.
async function basemapTileFetch(params, abort) {
  const { local, then } = basemapAddresses(params.url), signal = abort?.signal;
  if (local) {
    try {
      const response = await fetch(local, { signal });
      if (response.ok) return { data: await response.arrayBuffer() };
    } catch (err) {
      if (signal?.aborted) throw err;
    }
  }
  const response = await fetch(then, { signal });
  if (response.status === 204 || response.status === 404) return { data: new ArrayBuffer(0) }; // no tile there: an empty one
  if (!response.ok) throw new Error(`Vigie card base map: ${then} answered ${response.status}`);
  return { data: await response.arrayBuffer(), cacheControl: response.headers.get('cache-control') ?? undefined, expires: response.headers.get('expires') ?? undefined };
}
// The website's map: a spot in four steps of blue by its verdict (`--surf-q0` to `--surf-q3` of vigie-web `src/app.css`),
// the bathing sites in teal, the pins on its surface colour.
const MAP_COLOURS = {
  dark: { ink: '#e2e9ed', muted: '#8b9ea9', line: '#22323c', surface: '#121e26', accent: '#72b4e2', q: ['#2a3b46', '#2f6185', '#4f97c9', '#9fd3f5'], bath: '#5fd0c4' },
  light: { ink: '#12222c', muted: '#566873', line: '#d2dbe1', surface: '#f9fbfc', accent: '#1d5a85', q: ['#d5e0e7', '#9fc0d6', '#4f8fbd', '#1b5582'], bath: '#13857a' },
};
const MAP_BAND = { good: 3, possible: 2, poor: 0 };
const MAP_ACTS = ['surf', 'kite', 'boat'];
const MAP_PINS = 12; // spots drawn with their figure at once, the best first; the other spots shown keep their dot
const MAP_GAP = 34; // px between two spots shown: one in each zone of the map, the others appear closer in
const MAP_PLACES_MS = 6 * 3600 * 1000; // the integration reads the places once a day
const MAP_LAYERS = ['spot-dot', 'bath-dot', 'place-dot'];
const MAP_TIDE = {
  rising: '<path d="M1.5 14c1.6-1.2 3-1.2 4.4 0s2.8 1.2 4.2 0 2.8-1.2 4.4 0"/><path d="M8 10.5V2.5M5 5.5l3-3 3 3"/>',
  falling: '<path d="M1.5 14c1.6-1.2 3-1.2 4.4 0s2.8 1.2 4.2 0 2.8-1.2 4.4 0"/><path d="M8 2.5v8M5 7.5l3 3 3-3"/>',
};
const MAP_ARROW = '<path d="M8 13V3M4 7l4-4 4 4"/>';
const MAP_LOCALE_FR = {
  'CooperativeGesturesHandler.WindowsHelpText': 'Ctrl + molette pour zoomer',
  'CooperativeGesturesHandler.MacHelpText': '\u2318 + molette pour zoomer',
  'CooperativeGesturesHandler.MobileHelpText': 'Deux doigts pour déplacer la carte',
  'NavigationControl.ZoomIn': 'Zoomer', 'NavigationControl.ZoomOut': 'Dézoomer',
  'AttributionControl.ToggleAttribution': 'Afficher les crédits', 'AttributionControl.MapFeedback': 'Signaler une erreur de la carte',
};
// The star of a kept beach: filled when it is kept.
const star = (on, s, col, line) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" aria-hidden="true" style="flex:none"><path d="M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4-4.7-4.4 6.4-.8z" fill="${on ? col : 'none'}" stroke="${on ? col : line}" stroke-width="1.8" stroke-linejoin="round"/></svg>`;
const mapBand = (s, act) => MAP_BAND[s?.verdicts?.[act]] ?? -1;

// The figure of a pin, for the activity chosen: the swell and its period for the surf, the wind for the kite and the boat, the
// stage of the tide for the fishing on foot (as the website's pins).
function mapPinText(c, s, act) {
  const n = s?.now || {};
  if (act === 'surf') return num(n.swell_m) ? `${c.fmt(n.swell_m, 1)} m${num(n.period_s) ? ` · ${c.fmt(n.period_s)} s` : ''}` : null;
  if (act === 'kite' || act === 'boat') return num(n.wind_kmh) ? `${c.fmt(n.wind_kmh)} km/h` : null;
  return ['high', 'mid', 'low'].includes(n.tide_stage) ? c.t(`mp_stage_${n.tide_stage}`) : null;
}

// The places of `vigie/card/places` (short lists, in the order of its `fields`) as objects.
function placesOf(answer) {
  const f = Array.isArray(answer?.fields) ? answer.fields : [], list = Array.isArray(answer?.places) ? answer.places : [];
  const [i, t, la, lo, n, ne, q] = ['id', 'type', 'lat', 'lon', 'name', 'near', 'quality'].map((k) => f.indexOf(k));
  if (i < 0 || t < 0 || la < 0 || lo < 0) return [];
  const text = (p, k) => (k >= 0 && typeof p[k] === 'string' && p[k] ? p[k] : null);
  return list.filter((p) => Array.isArray(p) && typeof p[i] === 'string' && num(p[la]) && num(p[lo]))
    .map((p) => ({ id: p[i], type: p[t], lat: p[la], lon: p[lo], name: text(p, n), near: text(p, ne), quality: text(p, q) }));
}

// The button of the star: with its words in a sheet, alone in the tab of the beach shown on the Sea page. Disabled when six
// beaches are kept already, with the reason in its title.
function keepButton(c, id, alone = false) {
  const P = c.P, kept = keptOf(c.config), on = kept.includes(id), full = !on && kept.length >= MAX_BEACHES;
  const words = c.t(on ? 'mp_kept' : 'mp_keep'), why = full ? c.t('mp_full') : c.t(on ? 'mp_unkeep_help' : 'mp_keep_help');
  return `<button class="${alone ? 'bstar' : 'keep'}${on ? ' on' : ''}" data-keep="${esc(id)}" aria-pressed="${on}" title="${esc(why)}"` +
    `${alone ? ` aria-label="${esc(why)}"` : ''}${full ? ' disabled' : ''}>${star(on, 16, P.jaune, P.t2)}${alone ? '' : `<span>${words}</span>`}</button>`;
}

// The hour of a spot in its sheet: its time, the swell, the wind and the tide. `short`: without the words, when the line was
// cut (a phone's card of 339 px).
function mapNowLine(c, s, short = false) {
  const P = c.P, n = s?.now || {}, parts = [];
  if (num(n.time_utc)) parts.push(`<b>${c.hourOnly(n.time_utc)}</b>`);
  if (num(n.swell_m)) parts.push(`${short ? '' : `${c.t('mp_swell')} `}${c.fmt(n.swell_m, 1)}&nbsp;m${num(n.period_s) ? ` · ${c.fmt(n.period_s)}&nbsp;s` : ''}`);
  if (num(n.wind_kmh)) parts.push(`<span class="fw">${num(n.wind_from_deg) ? arrow(12, n.wind_from_deg, P.vent) : ''}${short ? '' : `${c.t('mp_wind')} `}${c.fmt(n.wind_kmh)}&nbsp;km/h</span>`);
  if (n.tide_trend === 'rising' || n.tide_trend === 'falling') parts.push(c.t(short ? `mp_${n.tide_trend}` : n.tide_trend === 'rising' ? 'sea_rising' : 'sea_falling'));
  return parts.length > (num(n.time_utc) ? 1 : 0) ? `<div class="fnow">${parts.join(' · ')}</div>` : '';
}

function mapSpotSheet(c, s) {
  const P = c.P;
  const vds = MAP_ACTS.map((a) => {
    const v = s.verdicts?.[a], col = VERDICT_COLOUR[v] ? P[VERDICT_COLOUR[v]] : P.t4;
    const said = `${c.t(`ma_${a}`)}${c.lang === 'fr' ? '&nbsp;: ' : ': '}${VERDICT_COLOUR[v] ? c.t(`verdict_${v}`) : c.t('mp_no_verdict')}`;
    return `<span title="${said}" aria-label="${said}" style="background:${alpha(col, 0.16)};color:${col}">${glyph(ACTIVITY_GLYPH[a], 13, col, 2.2)}${c.t(`ma_${a}`)}</span>`;
  }).join('');
  const sub = [s.place, num(s.facing_deg) ? c.t('mp_facing', { d: s.facing_deg }) : null].filter(Boolean).map(esc).join(' · ');
  const full = !keptOf(c.config).includes(s.id) && keptOf(c.config).length >= MAX_BEACHES;
  const open = c.seaWanted ? `<button class="go" data-open-sea="${esc(s.id)}">${glyph('vagues', 16, P.sur, 2.2)}<span>${c.t('mp_open')}</span></button>` : '';
  const acts = c.keptReady || open ? `<div class="acts">${c.keptReady ? keepButton(c, s.id) : ''}${open}</div>` : '';
  return `<div class="fiche" role="dialog" aria-label="${esc(s.name || '')}"><div class="fh"><div class="fn"><b>${esc(s.name || s.id)}</b>${sub ? `<small>${sub}</small>` : ''}</div>` +
    `<button class="x" data-sheet-close aria-label="${c.t('mp_close')}">${glyph('croix', 14, P.t2, 2.4)}</button></div>` +
    `<div class="fvds">${vds}</div>${mapNowLine(c, s)}${full && c.keptReady ? `<div class="plein">${c.t('mp_full')}</div>` : ''}` +
    `${c.keepError ? `<div class="plein">${c.t('mp_keep_error')}</div>` : ''}${acts}</div>`;
}

function mapPlaceSheet(c, p) {
  const P = c.P, kind = TEXT[c.lang]?.[`pl_${p.type}`] ? c.t(`pl_${p.type}`) : p.type;
  const sub = [p.name ? kind : null, p.near ? c.t('mp_near', { n: p.near }) : null].filter(Boolean).map(esc).join(' · ');
  const tone = QUALITY_TONE[p.quality];
  const quality = tone ? `<div class="fnow">${c.t('water_quality')}${c.lang === 'fr' ? '&nbsp;: ' : ': '}<b style="color:${P[tone]}">${c.t(`quality_${p.quality}`)}</b> · ${c.t('quality_d')}</div>` : '';
  return `<div class="fiche" role="dialog" aria-label="${esc(p.name || kind)}"><div class="fh"><div class="fn"><b>${esc(p.name || kind)}</b>${sub ? `<small>${sub}</small>` : ''}</div>` +
    `<button class="x" data-sheet-close aria-label="${c.t('mp_close')}">${glyph('croix', 14, P.t2, 2.4)}</button></div>${quality}<div class="note">${c.t('mp_place_note')}</div></div>`;
}

// Who the points come from: the credits of the spots, of their hour and of the places (the background says its own, in the
// map's corner).
function mapCredit(c) {
  const text = [c.map?.attribution, c.map?.hour_attribution, c.places?.attribution, c.townsAttribution, c.flowAttribution, c.windAttribution, c.radarAttribution].filter((x) => typeof x === 'string').join(' ');
  const names = providers(text);
  names.push(...[...SEA_PROVIDERS, 'Sandre'].filter((p) => text.includes(p)));
  if (c.places?.by_type?.bathing) names.push(c.t('bathing_source'));
  return foot(c, names);
}

// ------------------------------------------------------------------------------------------------ the weather of the towns
// The pills of the website's home map (its "Weather" layer, vigie-web#164, sketch B of 2026-11-28), drawn the same way: for each
// town the background names in view (40 at most, the most important first, none over another), the sky and the temperature in
// its colour; a drop and the millimetres when rain is due within 3 hours; the gust when the wind blows hard. A bar picks the
// moment shown; a touch opens the town's sheet. The weather comes through the integration (`vigie/card/towns`), which asks the
// instance's `/v1/points` for every screen of the house at the pace the public server allows (`towns.py`).
// At the moment "now" the pills come first from the API's summary of the towns (`GET /v1/towns/weather`, as on the website,
// vigie-web `townLayer.svelte.ts`): the card asks with `now`, and each town whose cell the summary holds comes with its row (`now`)
// and needs no `/v1/points`. Its rain is the model's 3 hours (`rain_3h_mm`); once its cell is read in full (another moment and back,
// its sheet) and while that reading is fresh, the pill is drawn from it, with the rain of the nowcast by 5 minutes (PIAF, in France)
// as on the website (`townRain`; the owner, 2026-12-19: "Comme le site"). The other moments and the sheet read the cell in full.
const TOWN_GRID = 0.05; // the API's weather grid: two towns of a cell share one reading
const TOWNS_PER_ASK = 40;
const TOWN_FROM_ZOOM = { city: 3, town: 6, village: 9 }; // the zoom from which the background names each kind of place
const TOWN_ORDER = { city: 0, town: 1, village: 2 };
// The beaches and the ski areas of France the summary of the towns lists (`vigie/card/town_places`, ADR 0095 of the API), drawn
// as towns in the same list and spaced alike: a ski area from the zoom a town is named at, a beach from a village's. They come after
// every town the background names, the villages too, so that a place never takes a town's room; the ski areas before the beaches,
// the biggest first (`townsFirst`), as on the website (vigie-web#378). Asked for a box twice the view, and again when the view
// leaves it.
const TOWN_PLACES = { ski_area: { from: TOWN_FROM_ZOOM.town, glyph: 'montagne', word: 'mp_kind_ski' }, beach: { from: TOWN_FROM_ZOOM.village, glyph: 'vagues', word: 'mp_kind_beach' } };
const TOWN_PLACE_ORDER = { ski_area: 2e6, beach: 2e6 + 1 }; // after every town (1,020,990 at most: a village of rank 99)
// The order the pills are laid out in, the most important first: by order (the capital, the cities, the towns, the villages, the
// ski areas, the beaches), then the ski areas with the most lifts, then the biggest drop, then by name (vigie-web `byImportance`).
const townsFirst = (a, b) => a.order - b.order || (b.lifts ?? -1) - (a.lifts ?? -1) || (b.drop ?? -1) - (a.drop ?? -1) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0);
const PLACE_SPOT_KM = 5, PLACE_BATHING_KM = 1; // the surf spot of a beach's Sea page; its bathing site (the integration's rule)
const placeSheetsKept = new Map(); // `entry|place`: { at, data, failed } of the sheet of a beach or a ski area, for every card of the page
// How far apart two points are, km (a plane is near enough at a few kilometres).
const kmApart = (a, b) => 111.2 * Math.hypot((b.lon - a.lon) * Math.cos(((a.lat + b.lat) / 360) * Math.PI), b.lat - a.lat);
// The nearest of a list of points to a point, `km` at most, with how far it is; null without one.
function nearestWithin(list, at, km) {
  let best = null;
  for (const p of Array.isArray(list) ? list : []) {
    if (!p || !num(p.lat) || !num(p.lon)) continue;
    const d = kmApart(at, p);
    if (d <= km && (!best || d < best.km)) best = { ...p, km: d };
  }
  return best;
}
// The places of an answer of `vigie/card/town_places`, read by the names of its fields.
function townPlacesOf(answer) {
  const f = Array.isArray(answer?.fields) ? answer.fields : [], list = Array.isArray(answer?.places) ? answer.places : [];
  const [i, n, la, lo, k, li, dr] = ['id', 'name', 'lat', 'lon', 'kind', 'lifts', 'drop_m'].map((x) => f.indexOf(x));
  if ([i, n, la, lo, k].some((x) => x < 0)) return [];
  const size = (p, at) => (at >= 0 && num(p[at]) && p[at] >= 0 ? p[at] : null); // a ski area's size: none from an integration before it
  return list.filter((p) => Array.isArray(p) && typeof p[i] === 'string' && typeof p[n] === 'string' && p[n] && num(p[la]) && num(p[lo]) && Object.prototype.hasOwnProperty.call(TOWN_PLACES, p[k]))
    .map((p) => ({ id: p[i], name: p[n], lat: p[la], lon: p[lo], kind: p[k], lifts: size(p, li), drop: size(p, dr) }));
}
const PILL_H = 44, PILL_GAP = 4, PILL_POINT = 7; // a pill and its name under it, px; its town's point is 7 px above its bottom
const RAIN_SHOWN_MM = 0.2, GUST_SHOWN_KMH = 45, WIND_SHOWN_KMH = 30;
const TOWN_FRESH_MS = 15 * 60 * 1000; // a town's weather read again after this (the integration keeps it as long)
const MAP_LAYER_IDS = ['towns', 'flow', 'wind', 'radar']; // the wind's two and the radar, off at first
const MAP_LAYERS_ON = { towns: true }; // the layers shown at first
const MAP_LAYERS_KEY = 'vigie-card-map-layers'; // the layers chosen, kept by the browser of each screen
const townsKept = new Map(); // `entry|cell`: { at, weather, readAt } of the towns read, for every card of the page
const townsNowKept = new Map(); // `entry|cell`: { at, row } of the summary of the towns, the moment "now" only
const TOWN_NOW_MAX_S = 2 * 3600; // a row of the summary read longer ago draws nothing (vigie-web `TOWNS_NOW_MAX_AGE_S`)
function townCell(lat, lon) {
  const snap = (v) => Math.round(Math.round(v / TOWN_GRID) * TOWN_GRID * 1e4) / 1e4 + 0;
  let lo = snap(lon);
  if (lo > 180) lo -= 360; else if (lo < -180) lo += 360;
  return [clamp(snap(lat), -90, 90), lo];
}
const cellKey = (cell) => `${cell[0].toFixed(2)},${cell[1].toFixed(2)}`;
// The weather of the cells an answer of `vigie/card/towns` gives; a cell it could not read yet keeps what it had. An answer asked
// with `now` also gives the summary's row of each cell, or none (a row it no longer holds is dropped at once); a cell drawn from its
// row alone keeps no forecast here, so that another moment or its sheet asks for it. `readAt` is when the instance was read for it
// (`age_s` of the integration, which serves a cell it kept at once and reads it again behind; without it, when it came).
function keepTowns(key, towns, at, withNow = false) {
  for (const t of towns) {
    if (!t || !num(t.lat) || !num(t.lon)) continue;
    const k = `${key}|${cellKey([t.lat, t.lon])}`, was = townsKept.get(k);
    if (withNow) {
      if (t.now && typeof t.now === 'object') townsNowKept.set(k, { at, row: { ...t.now, lat: t.lat, lon: t.lon } }); else townsNowKept.delete(k);
      if (!t.weather && t.now && typeof t.now === 'object') continue;
    }
    if (t.weather && typeof t.weather === 'object') townsKept.set(k, { at, weather: t.weather, readAt: num(t.age_s) && t.age_s > 0 ? at - t.age_s * 1000 : at });
    else townsKept.set(k, { at: was?.weather ? was.at : at, weather: was?.weather || null, readAt: was?.weather ? was.readAt : at }); // kept as it was, asked again when it says
  }
}
// A town of the background (OpenMapTiles' `place` layer): its name as the map writes it, in the card's language when the tiles
// have it; null for a country, a region, a suburb or a hamlet (vigie-web `townOf`).
function townOf(props, coords, lang) {
  if (!props || !(String(props.class) in TOWN_FROM_ZOOM)) return null;
  const text = (k) => (typeof props[k] === 'string' && props[k] ? props[k] : null);
  const name = (lang === 'en' ? text('name_en') : text(`name:${lang}`)) ?? text('name:latin') ?? text('name');
  const [lon, lat] = Array.isArray(coords) ? coords : [];
  return name && num(lat) && num(lon) ? { name, lat, lon } : null;
}
// The moments of the bar: now, in 3, 6 and 9 hours, tomorrow at 8 and 14 h, the two days after (vigie-web `moments`).
function townMoments(nowS) {
  const next = nowS - (nowS % 3600) + 3600;
  return [{ kind: 'now' }, ...[2, 5, 8].map((k) => ({ kind: 'hour', t: next + k * 3600 })), { kind: 'local', days: 1, hour: 8 },
    { kind: 'local', days: 1, hour: 14 }, { kind: 'day', days: 2 }, { kind: 'day', days: 3 }];
}
const townDay = (t, off) => new Date((t + off) * 1000).toISOString().slice(0, 10);
// The instant of a moment at a town (the start of its hour): a coming hour is the same everywhere, tomorrow's is the town's own.
function townMomentTime(m, nowS, off) {
  if (m.kind === 'now') return nowS - (nowS % 3600);
  if (m.kind === 'hour') return m.t;
  const midnight = Math.floor((nowS + off) / 86400) * 86400 - off;
  return midnight + m.days * 86400 + m.hour * 3600;
}
const strongWind = (gust, wind) => ((gust ?? 0) >= GUST_SHOWN_KMH || (wind ?? 0) >= WIND_SHOWN_KMH ? (gust ?? wind) : null);
const maxOf = (list) => { const v = list.filter(num); return v.length ? Math.max(...v) : null; };
const either = (a, b) => (num(a) ? a : num(b) ? b : null);
// Day or night: what the reading says, else the Sun at the cell at that time (vigie-web `dayAt`); by day when neither is known.
const townIsDay = (said, lat, lon, ts) => (typeof said === 'boolean' ? said : num(lat) && num(lon) && num(ts) ? sunUp(lat, lon, ts) : true);
// The rain the hours say, mm; null when none says it (never a zero made up).
const rainOf = (hours) => { const said = hours.map((h) => h.precipitation_mm).filter(num); return said.length ? said.reduce((a, mm) => a + mm, 0) : null; };
// The hours of the 3 hours from `t`, by their time: a hole in the list is not filled by a later hour (vigie-web `threeHoursFrom`).
const threeHoursFrom = (hours, t) => hours.filter((h) => h.time_utc >= t && h.time_utc < t + 10800);
// The rain of the 3 hours from `from`, mm (vigie-web `nowcastRainMm`, #332 and #348): the nowcast's 5-minute rates (`rate_5m_mm_h`,
// PIAF in France, in mm/h) of the steps that end within the hour after `from` (a step not known adds nothing), then what the model's
// hours that start after the nowcast say; without a step in that hour (no nowcast, one over before it or starting after it), the
// model's 3 hours alone.
function townRain(w, from, next3) {
  const rn = w?.rain_nowcast, rate = rn?.rate_5m_mm_h, start = rn?.start_utc;
  if (!Array.isArray(rate) || !rate.length || !num(start)) return rainOf(next3);
  const end = start + rate.length * 300;
  let mm = 0, steps = 0;
  rate.forEach((r, k) => { const stepEnd = start + (k + 1) * 300; if (stepEnd > from && stepEnd <= from + 3600 && num(r)) { mm += (r * 5) / 60; steps++; } });
  if (!steps) return rainOf(next3);
  return mm + (rainOf(next3.filter((h) => h.time_utc >= end - 300)) ?? 0);
}
// What a town shows at a moment (vigie-web `readAt`): the sky, the temperature (the highest of the day for a day, with the
// lowest), the rain of the 3 hours from then (of the day for a day; at "now" with the nowcast, `townRain`), the wind when it blows
// hard; null when its forecast does not reach the moment.
function townReadAt(w, m, nowS) {
  const off = num(w?.utc_offset_s) ? w.utc_offset_s : 0, hours = Array.isArray(w?.hourly) ? w.hourly.filter((h) => h && num(h.time_utc)) : [];
  if (m.kind === 'day') {
    const date = townDay(nowS + m.days * 86400, off), d = (Array.isArray(w?.daily) ? w.daily : []).find((x) => x && x.date === date);
    if (!d || !num(d.tmax)) return null;
    return { kind: wmoKind(d.code), temp: d.tmax, low: num(d.tmin) ? d.tmin : null, rain: num(d.rain_mm) ? d.rain_mm : null,
      wind: num(d.wind_max) && d.wind_max >= WIND_SHOWN_KMH ? d.wind_max : null, deg: null };
  }
  const at = townMomentTime(m, nowS, off), i = hours.findIndex((h) => h.time_utc <= at && at < h.time_utc + 3600);
  const hour = i >= 0 ? hours[i] : null, next3 = threeHoursFrom(hours, hour ? hour.time_utc : at);
  const rain = rainOf(next3);
  if (m.kind === 'now') {
    const cur = w?.current || {}, temp = either(cur.temp_c, hour?.temp_c);
    if (temp === null) return null;
    return { kind: atNight(wmoKind(either(cur.weather_code, hour?.weather_code)), townIsDay(hour?.is_day, w?.lat, w?.lon, nowS)), temp, low: null, rain: townRain(w, nowS, next3),
      wind: strongWind(either(cur.gust_kmh, hour?.wind_gust_kmh), either(cur.wind_kmh, hour?.wind_kmh)), deg: either(cur.wind_deg, hour?.wind_deg) };
  }
  if (!hour || !num(hour.temp_c)) return null;
  return { kind: atNight(wmoKind(hour.weather_code), townIsDay(hour.is_day, w?.lat, w?.lon, at)), temp: hour.temp_c, low: null, rain,
    wind: strongWind(maxOf(next3.map((h) => h.wind_gust_kmh)), maxOf(next3.map((h) => h.wind_kmh))), deg: num(hour.wind_deg) ? hour.wind_deg : null };
}
// What a pill shows at "now" from a row of the summary (vigie-web `townNowReading`): the sky, the temperature, the model's rain of
// the 3 hours from the hour of the reading (`rain_3h_mm`; none given, no drop), the wind when it blows hard; null without a
// temperature, or when the row was read more than `TOWN_NOW_MAX_S` ago.
function townReadNow(row, nowS) {
  if (!row || !num(row.temp_c) || !num(row.time_utc) || nowS - row.time_utc > TOWN_NOW_MAX_S) return null;
  const val = (v) => (num(v) ? v : null);
  return { kind: atNight(wmoKind(val(row.weather_code)), townIsDay(row.is_day, row.lat, row.lon, row.time_utc)), temp: row.temp_c, low: null, rain: val(row.rain_3h_mm),
    wind: strongWind(val(row.gust_kmh), val(row.wind_kmh)), deg: val(row.wind_deg) };
}
// When the first forecast drawn at "now" beside a row of the summary is more than 15 minutes old (read, not received: the row draws
// "now" from then on), ms; Infinity when none.
function townsStaleAt(key, cellKeys, at) {
  let soonest = Infinity;
  for (const k of cellKeys) {
    const e = townsKept.get(`${key}|${k}`), end = e?.weather && townsNowKept.has(`${key}|${k}`) ? (e.readAt ?? e.at) + TOWN_FRESH_MS + 1 : Infinity;
    if (end > at) soonest = Math.min(soonest, end);
  }
  return soonest;
}
// What a town shows at a moment (vigie-web `TownLayer`): at "now", its forecast read in full while it is fresh (read from the
// instance less than `TOWN_FRESH_MS` ago, not merely received: a cell the integration kept is older), else the row of the summary
// while it is not too old, else the forecast read before; at another moment, its forecast.
function townAt(full, row, m, nowS, nowMs) {
  if (m.kind === 'now') {
    if (full?.weather && nowMs - (full.readAt ?? full.at) <= TOWN_FRESH_MS) return townReadAt(full.weather, m, nowS);
    const r = townReadNow(row?.row, nowS);
    if (r) return r;
  }
  return full?.weather ? townReadAt(full.weather, m, nowS) : null;
}
// The width of a pill with what it shows, px (the website's measures, a little generous), and the box kept free around it.
function pillWidth(r, name, kind = null) {
  let w = 62; // the icon, the temperature and the padding
  if (r && num(r.low)) w += 22;
  if (r && r.rain >= RAIN_SHOWN_MM) w += 36;
  if (r && num(r.wind)) w += 34;
  return Math.max(w, Math.min(150, name.length * 6.6 + 8 + (kind ? 13 : 0))); // a beach or a ski area: its icon before its name
}
const pillBox = (x, y, w) => [x - w / 2, y + PILL_POINT - PILL_H, x + w / 2, y + PILL_POINT];
const boxesTouch = (a, b) => a[0] < b[2] + PILL_GAP && b[0] < a[2] + PILL_GAP && a[1] < b[3] + PILL_GAP && b[1] < a[3] + PILL_GAP;
const PILL_DROP = '<svg class="dr" viewBox="0 0 12 16" aria-hidden="true"><path d="M6 1C6 1 1 7.5 1 10.5a5 5 0 0 0 10 0C11 7.5 6 1 6 1Z"/></svg>';
const pillArrow = (from) => (num(from) ? `<svg class="ar" viewBox="0 0 16 16" style="transform:rotate(${Math.round(from + 180)}deg)" aria-hidden="true"><path d="M8 1.5 L12.5 12 L8 9.6 L3.5 12 Z"/></svg>` : '');
// The inside of a pill: the icon of the sky, the temperature in its colour (and the lowest, for a day), the rain, a strong wind;
// the town's name under it (vigie-web `pillHtml`), after waves for a beach, a mountain for a ski area.
function pillHtml(c, name, r, kind = null) {
  const P = c.P;
  const low = num(r.low) ? `<span class="lo" style="color:${tempColour(P, r.low)}">${c.fmt(r.low)}°</span>` : '';
  const rain = r.rain >= RAIN_SHOWN_MM ? `<span class="rn" style="color:${P.pluie}">${PILL_DROP}${c.fmt(r.rain, r.rain < 10 ? 1 : 0)}</span>` : '';
  const wind = num(r.wind) ? `<span class="wd" style="color:${P.vent}">${pillArrow(r.deg)}${Math.round(r.wind)}</span>` : '';
  return `<span class="tpl">${icon(P, r.kind, 24)}<b style="color:${tempColour(P, r.temp)}">${c.fmt(r.temp)}°</b>${low}${rain}${wind}</span><span class="nm">${TOWN_PLACES[kind] ? glyph(TOWN_PLACES[kind].glyph, 11, 'currentColor', 2.6) : ''}${esc(name)}</span>`;
}
// What a screen reader says of a pill.
function pillLabel(c, name, r, kind = null) {
  const parts = [`${c.fmt(r.temp)}°${num(r.low) ? ` / ${c.fmt(r.low)}°` : ''}`];
  if (r.rain >= RAIN_SHOWN_MM) parts.push(c.t('mp_rain_mm', { v: c.fmt(r.rain, 1) }));
  if (num(r.wind)) parts.push(`${c.t('gusts')} ${Math.round(r.wind)} km/h`);
  const what = TOWN_PLACES[kind] ? ` (${c.t(TOWN_PLACES[kind].word).toLowerCase()})` : '';
  return `${name}${what}${c.lang === 'fr' ? ' : ' : ': '}${parts.join(', ')}`;
}
// The words of a moment of the bar, at the clock of the place of the card.
function momentLabel(c, m) {
  if (m.kind === 'now') return c.t('mp_now');
  if (m.kind === 'hour') return c.hourOnly(m.t);
  if (m.kind === 'local') return c.t('mp_tomorrow', { h: c.lang === 'fr' ? `${m.hour} h` : `${pad2(m.hour)}:00` });
  const iso = c.dayKey(c.now + m.days * 86400);
  return `${c.dayName(iso)} ${Number(iso.slice(8))}`;
}
function momentsBar(c) {
  return `<div class="vt-moments" role="group" aria-label="${c.t('mp_moment')}">` + townMoments(c.now).map((m, i) =>
    `<button aria-pressed="${i === (c.townMoment || 0)}" data-moment="${i}">${momentLabel(c, m)}</button>`).join('') + '</div>';
}
// The sheet of a town (the website's short card of a pill, `TownTip`): now, the rain of the hour, the next six hours, the day. A
// beach and a ski area have theirs, with what they add under it (`beachPart`, `skiPart`) and the button of their page.
function mapTownSheet(c, t) {
  const P = c.P, kind = TOWN_PLACES[t.kind] || null;
  const close = `<button class="x" data-sheet-close aria-label="${c.t('mp_close')}">${glyph('croix', 14, P.t2, 2.4)}</button>`;
  const more = (t.kind === 'beach' ? beachPart(c, t) : t.kind === 'ski_area' ? skiPart(c, t) : '') + placeGo(c, t);
  if (!t.weather) { // drawn from the summary alone: its forecast is being read
    return `<div class="fiche" role="dialog" aria-label="${esc(t.name)}"><div class="fh"><div class="fn"><b>${esc(t.name)}</b>${kind ? `<small>${c.t(kind.word)}</small>` : ''}</div>${close}</div>` +
      `<div class="fnow">${c.t(t.failed ? (kind ? 'mp_point_failed' : 'mp_town_failed') : kind ? 'mp_point_loading' : 'mp_town_loading')}</div>${more}</div>`;
  }
  const { html, tc } = pointWeather(c, t.lat, t.lon, t.weather);
  const sub = `${kind ? `${c.t(kind.word)} · ` : ''}${c.t('mp_town_now', { t: tc.hm(tc.now) })}`;
  return `<div class="fiche" role="dialog" aria-label="${esc(t.name)}"><div class="fh"><div class="fn"><b>${esc(t.name)}</b><small>${sub}</small></div>${close}</div>${html}${more}</div>`;
}
// What a beach adds to its sheet: its sea now (the waves, the water), its next high and low waters (and the coefficient), its UV
// of the day, read for its point as a point touched on the map is (`vigie/card/data_at`), and the quality of the bathing site a
// kilometre away at most (the rule of the Sea page).
function beachPart(c, t) {
  const P = c.P, x = t.extra, bath = t.bathing, sep = c.lang === 'fr' ? '&nbsp;: ' : ': ';
  const quality = bath ? `<div class="fpart">${c.t('water_quality')}${sep}<b style="color:${P[QUALITY_TONE[bath.quality]]}">${c.t(`quality_${bath.quality}`)}</b>${bath.name ? ` · ${esc(bath.name)}` : ''}</div>` : '';
  if (!x?.point) return `<div class="fpart">${c.t(t.extraFailed ? 'mp_part_failed' : 'mp_beach_loading')}</div>${quality}`;
  const tc = makeContext(c.lang, c.dark, c.width, { point: x.point }, { ...c.config, _pages: [] }); // the clock of the beach
  const sea = seaParts(c, x.point.marine);
  const today = (x.point.daily || []).find((d) => d && d.date === tc.dayKey(tc.now));
  if (num(today?.uv_max)) sea.push(c.t('mp_uv_max', { v: c.fmt(today.uv_max) }));
  const next = ['high', 'low'].map((k) => (Array.isArray(x.tides?.extremes) ? x.tides.extremes : []).find((e) => e && e.kind === k && num(e.time_utc) && e.time_utc > tc.now))
    .filter(Boolean).sort((a, b) => a.time_utc - b.time_utc);
  const tide = next.map((e) => `${c.t(e.kind === 'high' ? 'high_short' : 'low_short')} <b>${tc.hm(e.time_utc)}</b>`);
  const coef = (Array.isArray(x.tides?.coefficients_estimated) ? x.tides.coefficients_estimated : []).filter((k) => num(k.brest_high_water_utc) && num(k.value))
    .sort((a, b) => Math.abs(a.brest_high_water_utc - tc.now) - Math.abs(b.brest_high_water_utc - tc.now))[0];
  if (tide.length && coef) tide.push(c.t('coef', { c: coef.value }));
  return (sea.length ? `<div class="fpart">${sea.join(' · ')}</div>` : '') + (tide.length ? `<div class="fpart">${c.t('tide')}${sep}${tide.join(' · ')}</div>` : '') + quality;
}
// What a ski area adds to its sheet: its altitudes (the highest and the lowest end of its lifts) with the temperature now at each,
// and the depth of the snow there, read as a station of the Mountain page is (`vigie/card/mountain`, the area chosen).
function skiPart(c, t) {
  const M = t.extra, P = c.P;
  if (!M) return `<div class="fpart">${c.t(t.extraFailed ? 'mp_part_failed' : 'mp_ski_loading')}</div>`;
  if (!altitude(M.top_m)) return `<div class="fpart">${c.t('mp_ski_no_alt')}</div>`;
  const temp = (pt) => (num(pt?.current?.temp_c) ? ` <b style="color:${tempColour(P, pt.current.temp_c)}">${c.fmt(pt.current.temp_c)}°</b>` : '');
  const rows = [`${c.t('mp_ski_top')} ${metres(c, M.top_m)}${temp(M.top)}`];
  if (altitude(M.base_m) && M.base_m < M.top_m) rows.push(`${c.t('mp_ski_foot')} ${metres(c, M.base_m)}${temp(M.base)}`);
  const L = (Array.isArray(M.snow?.levels) ? M.snow.levels : []).filter((l) => l && num(l.elevation_m) && num(l.depth_cm));
  let snow = '';
  if (L.length) {
    const hi = L.reduce((a, b) => (b.elevation_m > a.elevation_m ? b : a)), lo = L.reduce((a, b) => (b.elevation_m < a.elevation_m ? b : a));
    snow = `<div class="fpart">${hi === lo ? c.t('mp_ski_snow_one', { v: snowDepth(c, hi.depth_cm) }) : c.t('mp_ski_snow', { top: snowDepth(c, hi.depth_cm), foot: snowDepth(c, lo.depth_cm) })}</div>`;
  }
  return `<div class="fpart">${rows.join(' · ')}</div>${snow}`;
}
// The button of the page of a beach or a ski area: the Sea page of the surf spot nearest to the beach (5 km at most), the Mountain
// page on the ski area; none when the card has not that page, or no spot is near enough (the owner's choice, 2026-12-19).
function placeGo(c, t) {
  const P = c.P;
  if (t.kind === 'beach' && t.spot) {
    const about = c.t('mp_go_beach_about', { n: esc(t.spot.name || t.spot.id), km: c.fmt(t.spot.km, 1) });
    return `<div class="acts"><button class="go" data-open-sea="${esc(t.spot.id)}" title="${about}" aria-label="${about}">${glyph('vagues', 16, P.sur, 2.2)}<span>${c.t('mp_go_beach')}</span></button></div>`;
  }
  if (t.kind === 'ski_area' && t.mountain) {
    return `<div class="acts"><button class="go" data-open-mountain="${esc(t.id)}">${glyph('montagne', 16, P.sur, 2.2)}<span>${c.t('mp_go_mountain')}</span></button></div>`;
  }
  return '';
}
// The weather of a point in a sheet, read for its cell like a town's (`vigie/card/towns`), and the clock of the point.
function pointWeather(c, lat, lon, weather) {
  const w = weather || {}, P = c.P;
  const point = { coordinates: { lat, lon }, utc_offset_s: w.utc_offset_s, current: w.current || {}, rain_nowcast: w.rain_nowcast, hourly: w.hourly || [], daily: w.daily || [] };
  const tc = makeContext(c.lang, c.dark, c.width, { point }, { ...c.config, _pages: [] }); // the clock of the town; its rain opens nothing
  const m = momentOfPoint(tc), cur = point.current;
  const feel = [num(m.feels) ? c.t('feels', { t: tempSpan(c, m.feels) }) : '', num(cur.humidity_pct) ? c.t('mp_humidity', { n: Math.round(cur.humidity_pct) }) : ''].filter(Boolean).join(' · ');
  const wind = num(m.wind) ? `<small>${num(m.deg) ? arrow(11, m.deg, P.vent) : ''}<span>${c.fmt(m.wind)}&nbsp;km/h${num(m.deg) ? ` ${c.t('dir_from')[c.sector(m.deg)]}` : ''}${num(m.gust) ? ` · ${c.t('gusts')} ${c.fmt(m.gust)}` : ''}</span></small>` : '';
  const now = `<div class="tnow">${icon(P, m.kind, 44)}<span class="tt" style="color:${tempColour(P, m.temp)}">${c.fmt(m.temp)}°</span>` +
    `<div class="tf">${m.label ? `<b>${esc(m.label)}</b>` : ''}${feel ? `<small>${feel}</small>` : ''}${wind}</div></div>`;
  const rain = rainTile(tc, Math.min(c.W, 400)).replace('<button class="tuile"', '<div class="tuile"').replace(/<\/button>$/, '</div>');
  const hours = currentHours(tc).filter((h) => num(h.temp_c)).slice(0, 6).map((h, i) => {
    const day = h.is_day !== false, sun = day ? (num(h.cloud_cover_pct) ? 1 - h.cloud_cover_pct / 100 : sunOfCode(h.weather_code)) : null;
    const mm = num(h.precipitation_mm) && h.precipitation_mm >= 0.1 ? c.fmt(h.precipitation_mm, 1) : '';
    return `<div class="thr${i ? '' : ' first'}" style="background:${glow(P, sun, day)}"><span>${tc.hourOnly(h.time_utc)}</span>${icon(P, atNight(wmoKind(h.weather_code), day), 22)}` +
      `<b style="color:${tempColour(P, h.temp_c)}">${c.fmt(h.temp_c)}°</b><i style="color:${P.pluie}">${mm}</i>` +
      `<i>${num(h.wind_deg) ? arrow(9, h.wind_deg, P.t3) : ''}${c.fmt(h.wind_kmh)}</i></div>`;
  }).join('');
  const today = (point.daily || []).find((d) => d && d.date === tc.dayKey(tc.now));
  const day = today && num(today.tmax) ? `<div class="tday"><span>${c.t('mp_today')}</span><b style="color:${tempColour(P, today.tmax)}">${c.fmt(today.tmax)}°</b>` +
    `<span style="color:${tempColour(P, today.tmin)}">${c.fmt(today.tmin)}°</span><span class="mm">${num(today.rain_mm) && today.rain_mm >= 0.1 ? `${c.fmt(today.rain_mm, 1)} mm` : c.t('mp_dry')}</span></div>` : '';
  return { html: `${now}${rain}${hours ? `<div class="thrs">${hours}</div>` : ''}${day}`, tc };
}

// ------------------------------------------------------------------------------------------------ the places kept
// A double click, a long press or a right click on the map shows the weather of that point, in the sheet of a town; "Keep this
// place" names it, with an icon, and keeps it for every screen of the entry (`vigie/card/saved_places`, ADR 0081). The places
// kept are pinned on the map with their temperature, with the place of Home Assistant in grey, and listed by the button under
// the layers'. The name of the place in the head of the card lists them too: one chosen there ("All its weather" in its sheet),
// the card shows its weather, its tide, its normals and its warnings (`vigie/card/data_at`), until the place of Home Assistant
// is chosen again or the card is left alone (`idle`). The place of Home Assistant stays the one of the entry.
const MAX_SAVED_PLACES = 20, SAVED_NAME_MAX = 40;
const SAVED_ICONS = { pin: 'repere', home: 'accueil', fish: 'poisson', mountain: 'montagne', waves: 'vagues', star: 'etoile' };
const AT_PAGES_OFF = ['sea']; // pages of the place of Home Assistant only: its beaches (the Place page stays, without its rivers and its risks)
const PICK_PRESS_MS = 550, PICK_MOVE_PX = 10, PICK_QUIET_MS = 700; // a long press; a click just after a pick is not a "close"
const PICK_HINT_KEY = 'vigie-card-pick-hint'; // the hint of the gesture, shown until a point is picked on this screen
const HOME_ID = '@home';
const savedOf = (list) => (Array.isArray(list) ? list.filter((p) => p && typeof p.id === 'string' && typeof p.name === 'string' && num(p.lat) && num(p.lon)) : []);
const atKey = (config, at) => `${lastKey(config)}@${at.lat.toFixed(4)},${at.lon.toFixed(4)}`;
const savedIcon = (p) => SAVED_ICONS[p?.icon] || SAVED_ICONS.pin;
function coordsText(c, lat, lon) {
  const one = (v, pos, neg) => `${c.fmt(Math.abs(v), 3)}°&nbsp;${v >= 0 ? pos : neg}`;
  return `${one(lat, 'N', 'S')} · ${one(lon, 'E', c.lang === 'fr' ? 'O' : 'W')}`;
}
// The temperature of a point now, from the weather read for its cell (none until it is read).
function pointTemp(weather) {
  const t = weather?.current?.temp_c;
  return num(t) ? t : null;
}
// The sheet of a point picked on the map, or of a place kept: its weather like a town's, then what can be done with it.
function mapPointSheet(c, s) {
  const P = c.P, place = s.place || null, name = place ? place.name : c.t('mp_point');
  const w = s.weather && !s.naming ? pointWeather(c, s.lat, s.lon, s.weather) : null;
  const sub = [place ? c.t('mp_saved_place') : null, coordsText(c, s.lat, s.lon), w ? c.t('mp_town_now', { t: w.tc.hm(w.tc.now) }) : null].filter(Boolean).join(' · ');
  const head = `<div class="fh"><div class="fn"><b>${place ? `${glyph(savedIcon(place), 15, P.accent, 2.2)}` : ''}${esc(name)}</b><small>${sub}</small></div>` +
    `<button class="x" data-sheet-close aria-label="${c.t('mp_close')}">${glyph('croix', 14, P.t2, 2.4)}</button></div>`;
  const body = s.naming ? '' : w ? w.html : `<div class="fnow">${c.t(s.failed ? 'mp_point_failed' : 'mp_point_loading')}</div>`;
  let acts;
  if (s.naming) acts = namingForm(c, s.naming);
  else if (s.removing && place) {
    acts = `<div class="plein">${c.t('mp_remove_ask', { n: esc(place.name) })}</div><div class="acts"><button data-mine-cancel>${c.t('mp_cancel')}</button>` +
      `<button class="go" data-mine-remove-ok>${glyph('poubelle', 16, P.sur, 2.2)}<span>${c.t('mp_remove')}</span></button></div>`;
  } else if (place) {
    acts = `<div class="acts"><button class="go" data-at-show>${glyph('accueil', 16, P.sur, 2.2)}<span>${c.t('mp_all_weather')}</span></button>` +
      `<button class="ic" data-mine-rename aria-label="${c.t('mp_rename')}" title="${c.t('mp_rename')}">${glyph('crayon', 17, P.t2, 2)}</button>` +
      `<button class="ic" data-mine-remove aria-label="${c.t('mp_remove')}" title="${c.t('mp_remove')}">${glyph('poubelle', 17, P.t2, 2)}</button></div>`;
  } else {
    const full = s.savedCount >= MAX_SAVED_PLACES, can = s.savedReady && !full;
    acts = `<div class="acts">${s.savedReady ? `<button class="keep" data-mine-name${can ? '' : ' disabled'}>${star(false, 16, P.jaune, P.t2)}<span>${c.t('mp_keep_place')}</span></button>` : ''}` +
      `<button class="go" data-at-show>${glyph('accueil', 16, P.sur, 2.2)}<span>${c.t('mp_all_weather')}</span></button></div>` +
      `${full && s.savedReady ? `<div class="plein">${c.t('mp_saved_full', { n: MAX_SAVED_PLACES })}</div>` : ''}`;
  }
  const error = s.error ? `<div class="plein">${c.t('mp_saved_error')}</div>` : '';
  return `<div class="fiche${s.naming ? ' nomme' : ''}" role="dialog" aria-label="${esc(name)}">${head}${body}${error}${acts}</div>`;
}
// The name and the icon of a place to keep: a few ideas, the six icons, then keep or cancel. What is typed is kept by the card
// (`_naming`), so that a drawing of the page meanwhile loses nothing.
function namingForm(c, n) {
  const P = c.P, ideas = c.t('mp_name_ideas'), name = n.name || '';
  const icons = Object.entries(SAVED_ICONS).map(([k, g]) => {
    const on = (n.icon || 'pin') === k;
    return `<button class="nic${on ? ' on' : ''}" data-name-icon="${k}" aria-pressed="${on}" aria-label="${c.t(`mp_icon_${k}`)}" title="${c.t(`mp_icon_${k}`)}">${glyph(g, 18, on ? P.sur : P.t2, 2)}</button>`;
  }).join('');
  return `<div class="nommer"><label class="nl"><span>${c.t('mp_name_label')}</span><small data-name-count>${name.length}/${SAVED_NAME_MAX}</small></label>` +
    `<input type="text" maxlength="${SAVED_NAME_MAX}" data-name-input value="${esc(name)}" placeholder="${c.t('mp_name_placeholder')}" enterkeyhint="done" autocomplete="off" spellcheck="false">` +
    `<div class="nid">${(Array.isArray(ideas) ? ideas : []).map((i) => `<button data-name-idea="${esc(i)}">${esc(i)}</button>`).join('')}</div>` +
    `<div class="nics" role="group" aria-label="${c.t('mp_icon')}">${icons}</div>` +
    `<div class="acts"><button data-name-cancel>${c.t('mp_cancel')}</button><button class="go" data-name-keep${name.trim() ? '' : ' disabled'}>${c.t('mp_keep_ok')}</button></div></div>`;
}
// The list of the places, over the bottom of the map: the place of Home Assistant, then the places kept, each with its temperature.
function placesPanel(c) {
  const P = c.P, home = c.homePlace;
  const row = (id, g, col, name, sub, temp, on) => `<button class="lr${on ? ' on' : ''}" data-place-go="${esc(id)}">${glyph(g, 17, col, 2)}` +
    `<span class="ln"><b>${esc(name)}</b>${sub ? `<small>${sub}</small>` : ''}</span>${num(temp) ? `<span class="lt" style="color:${tempColour(P, temp)}">${c.fmt(temp)}°</span>` : ''}</button>`;
  const rows = (home ? row(HOME_ID, 'accueil', P.t3, home.name, c.t('mp_home_place'), home.temp, false) : '') +
    (c.saved || []).map((p) => row(p.id, savedIcon(p), P.accent, p.name, null, p.temp, c.mapSelectedId === p.id)).join('');
  return `<div class="fiche lieux-liste" role="dialog" aria-label="${c.t('mp_places')}"><div class="fh"><div class="fn"><b>${c.t('mp_places')}</b></div>` +
    `<button class="x" data-places aria-label="${c.t('mp_close')}">${glyph('croix', 14, P.t2, 2.4)}</button></div>` +
    `<div class="ll">${rows}</div><div class="plein">${c.t('mp_places_hint')}</div></div>`;
}
// The menu of the name of the place in the head: the place of Home Assistant, the places kept, and the way to add one.
function atMenu(c) {
  const P = c.P, at = c.config._at, home = placeName(c.homeData?.title);
  const row = (id, g, name, sub, on) => `<button role="menuitemradio" aria-checked="${on}" data-at="${esc(id)}">${glyph(g, 17, on ? P.accent : P.t3, 2)}` +
    `<span><b>${esc(name)}</b>${sub ? `<small>${sub}</small>` : ''}</span>${on ? glyph('coche', 15, P.accent, 2.6) : ''}</button>`;
  const add = c.config._pages.includes('map') ? `<button class="add" data-go="map">${glyph('carte', 17, P.t3, 2)}<span><b>${c.t('at_add')}</b></span></button>` : '';
  return `<div class="lieux-menu" role="menu" aria-label="${c.t('at_menu')}">${row(HOME_ID, 'accueil', c.homeName || home, c.t('mp_home_place'), !at)}` +
    (c.saved || []).map((p) => row(p.id, savedIcon(p), p.name, null, !!at && at.id === p.id)).join('') +
    (at && !at.id ? row('@point', 'repere', at.name, coordsText(c, at.lat, at.lon), true) : '') + add + '</div>';
}

// ------------------------------------------------------------------------------------------------ the wind of the map
// The two wind layers of the website's map, drawn the same way (vigie-web `windField.ts`, `windFlow.ts`, `wind.ts`), both off
// until a screen turns them on. The forecast wind: thin trails that follow the wind of Météo-France's models for the whole hour
// nearest to now (ARPEGE over the world and Europe, AROME over France), on a canvas over the map's, under the pins; three grids
// sent as PNG images whose red and green bytes are the east and north components, read through the integration
// (`vigie/card/wind_field`, the images at an address of Home Assistant that asks for its login). The wind measured now: a badge
// per Météo-France station or offshore buoy in the five colours of the site, the strongest kept where two would touch
// (`vigie/card/wind`). Measured is never a forecast, a forecast never a measure, and neither is a warning.
const FIELD_ORDER = { france: 0, europe: 1, world: 2 }; // the finest first: the order in which a point is looked for
const FIELD_RAMP_STEPS = 8; // a grid fades into the coarser one over this many of its own steps from its edge
const FLOW_STRONG_KMH = [40, 60]; // the trails take the colours of the badges' steps 4 and 5 from these speeds
const FLOW_PX_PER_S = 8; // pixels a trail's head moves per second for a wind of 1 m/s, the same at every zoom
const FLOW_HISTORY = 12, FLOW_FRAME_MS = 1000 / 30, FLOW_LIFE_MIN = 45, FLOW_LIFE_SPREAD = 60;
const FLOW_ALPHA_STEPS = 6, FLOW_ALPHA_MAX = 0.66, FLOW_WIDTHS = [1.1, 1.5], FLOW_MAX_DPR = 2;
const FLOW_FRESH_MS = 10 * 60 * 1000, LAYER_RETRY_MS = 60 * 1000, WIND_FRESH_MS = 6 * 60 * 1000;
const WIND_STEPS = [20, 30, 40, 60]; // km/h: the five colours of a badge
const WIND_GUST_ABOVE_KMH = 15; // the gust written on a badge when it is this much above the mean
// The site's tokens (`--wind-1` \u2026 `--wind-5`, `--on-wind-1`, `--flow` of vigie-web `src/app.css`), light and dark.
const WIND_COLOURS = {
  light: { w: ['#8fc3a6', '#3f9fb8', '#2f5fa8', '#6b3fa0', '#b0287a'], on1: '#12222c', flow: '#23465b' },
  dark: { w: ['#7cc39b', '#3a9bb5', '#4f7fd0', '#8d5fcf', '#d04a8c'], on1: '#0c151b', flow: '#d2e1ea' },
};
const flowGridsKept = new Map(); // the address of an image -> its grid, for every card of the page (the newest six)

const wrapLon = (lon) => ((((lon + 180) % 360) + 360) % 360) - 180;
const nearestHour = (ms) => Math.round(ms / 3600000) * 3600;
// The grids worth loading for a view: the world always, a finer one once the map is close enough and over its box.
function levelsWanted(field, view, zoom) {
  if (!field || field.status !== 'ok' || !Array.isArray(field.levels)) return [];
  return field.levels.filter((l) => l && (l.whole_world || (zoom >= (l.min_zoom || 0) && view && view[0] <= l.bbox[2] && view[2] >= l.bbox[0] && view[1] <= l.bbox[3] && view[3] >= l.bbox[1])));
}
// The grid of an image from its pixels (RGBA): east and north components in m/s, NaN where the model has no value.
function gridFromPixels(level, rgba) {
  const n = level.width * level.height;
  if (rgba.length !== n * 4) throw new Error(`the image of ${level.id} is not ${level.width} x ${level.height}`);
  const u = new Float32Array(n), v = new Float32Array(n), k = level.scale_ms / 127.5;
  for (let i = 0; i < n; i++) {
    const p = i * 4;
    if (rgba[p + 2] < 128) { u[i] = NaN; v[i] = NaN; } else { u[i] = (rgba[p] - 127.5) * k; v[i] = (rgba[p + 1] - 127.5) * k; }
  }
  const [west, south, east, north] = level.bbox;
  return { id: level.id, image: level.image, west, south, east, north, step: level.step_deg, width: level.width, height: level.height,
    wholeWorld: !!level.whole_world, ramp: level.whole_world ? 0 : FIELD_RAMP_STEPS * level.step_deg, u, v };
}
const finestFirst = (grids) => [...grids].sort((a, b) => FIELD_ORDER[a.id] - FIELD_ORDER[b.id]);
// The wind of one grid at a point, bilinear between the four nodes around it, into `out` ([east, north] m/s); false outside or
// where a node around it has no value.
function sampleGrid(g, lon, lat, out) {
  const fy = (g.north - lat) / g.step;
  if (!(fy >= 0) || fy > g.height - 1) return false;
  let fx;
  if (g.wholeWorld) { fx = (wrapLon(lon) - g.west) / g.step; fx = ((fx % g.width) + g.width) % g.width; } else {
    fx = (lon - g.west) / g.step;
    if (!(fx >= 0) || fx > g.width - 1) return false;
  }
  const i0 = Math.floor(fx), j0 = Math.min(Math.floor(fy), g.height - 2);
  const i1 = g.wholeWorld ? (i0 + 1) % g.width : Math.min(i0 + 1, g.width - 1);
  const tx = fx - i0, ty = fy - j0, a = j0 * g.width, b = a + g.width;
  const u = (g.u[a + i0] * (1 - tx) + g.u[a + i1] * tx) * (1 - ty) + (g.u[b + i0] * (1 - tx) + g.u[b + i1] * tx) * ty;
  if (Number.isNaN(u)) return false; // outside AROME's domain: the coarser grid is taken
  const v = (g.v[a + i0] * (1 - tx) + g.v[a + i1] * tx) * (1 - ty) + (g.v[b + i0] * (1 - tx) + g.v[b + i1] * tx) * ty;
  if (Number.isNaN(v)) return false;
  out[0] = u; out[1] = v;
  return true;
}
// How much a grid counts at a point: 1 inside, down to 0 at its edge over `ramp` degrees.
function edgeWeight(g, lon, lat) {
  if (g.wholeWorld || g.ramp <= 0) return 1;
  const d = Math.min(lon - g.west, g.east - lon, lat - g.south, g.north - lat);
  return d <= 0 ? 0 : d >= g.ramp ? 1 : d / g.ramp;
}
const sampleScratch = new Float32Array(2);
// The wind at a point from the grids (finest first), each faded into the next over its edge; false where none has a value.
function sampleWind(grids, lon, lat, out) {
  let left = 1, u = 0, v = 0;
  for (let i = 0; i < grids.length; i++) {
    const g = grids[i];
    if (!sampleGrid(g, lon, lat, sampleScratch)) continue;
    const take = left * (i === grids.length - 1 ? 1 : edgeWeight(g, lon, lat));
    if (take <= 0) continue;
    u += take * sampleScratch[0]; v += take * sampleScratch[1]; left -= take;
    if (left < 1e-3) break;
  }
  if (left >= 1) return false;
  out[0] = u / (1 - left); out[1] = v / (1 - left);
  return true;
}
const flowClass = (ms) => (ms * 3.6 >= FLOW_STRONG_KMH[1] ? 2 : ms * 3.6 >= FLOW_STRONG_KMH[0] ? 1 : 0);
const flowAlpha = (ms) => 0.2 + 0.46 * Math.min(1, ms / 15); // a calm breeze barely shows, a strong wind reads clearly
const flowCount = (w, h) => Math.round(Math.min(3000, Math.max(150, (w * h) / 650))); // one trail per 25 x 25 px

// The trails of the forecast wind on a 2D canvas laid right after the map's (the website draws them with WebGL and strokes them
// on a 2D canvas where it lacks it; on a card's small map the 2D canvas is enough). About 30 images a second; each trail lives
// 1.5 to 3.5 s, then starts again at a random place of the screen. While the map moves the canvas is empty (no trail lags behind
// the background); it stops altogether while the page, the card or the trails are not shown. "Reduce motion": drawn once, still.
class WindFlow {
  constructor(map, colours, still) {
    this.map = map; this.colours = colours; this.still = still;
    this.grids = []; this.n = 0; this.w = 0; this.h = 0; this.raf = 0; this.last = 0; this.running = false;
    this.wind = new Float32Array(2);
    const canvas = (this.canvas = document.createElement('canvas'));
    canvas.className = 'carte-flow';
    canvas.setAttribute('aria-hidden', 'true');
    this.ctx = canvas.getContext('2d');
    map.getCanvas().after(canvas);
    this.moving = map.isMoving();
    this.onMoveStart = () => { this.moving = true; this.clear(); };
    this.onMoveEnd = () => { this.moving = false; this.len.fill(0); if (this.still) this.drawStill(); };
    this.onResize = () => { this.resize(); if (this.still) this.drawStill(); };
    map.on('movestart', this.onMoveStart); map.on('moveend', this.onMoveEnd); map.on('resize', this.onResize);
    this.frame = this.frame.bind(this);
    this.resize();
  }
  // The grids to follow, the finest first; the same again (the map moved): nothing changes.
  setGrids(grids) {
    const same = grids.length === this.grids.length && grids.every((g, i) => g === this.grids[i]);
    this.grids = grids;
    if (same) return;
    this.age.set(this.life); // every trail starts again on the new wind
    this.len.fill(0);
    if (this.still) this.drawStill(); else if (!grids.length) this.clear();
  }
  recolour(colours) { this.colours = colours; if (this.still) this.drawStill(); }
  // Drawn while the page and the card are shown; stopped, nothing runs.
  run(on) {
    if (on === this.running) return;
    this.running = on;
    if (on && !this.still) { this.last = 0; this.raf = requestAnimationFrame(this.frame); } else { cancelAnimationFrame(this.raf); this.raf = 0; }
    if (on && this.still) this.drawStill();
  }
  destroy() {
    this.run(false);
    this.map.off('movestart', this.onMoveStart); this.map.off('moveend', this.onMoveEnd); this.map.off('resize', this.onResize);
    this.canvas.remove();
  }
  resize() {
    const box = this.map.getContainer(), w = box.clientWidth, h = box.clientHeight, dpr = Math.min(FLOW_MAX_DPR, window.devicePixelRatio || 1);
    this.w = w; this.h = h;
    this.canvas.width = Math.max(1, Math.round(w * dpr)); this.canvas.height = Math.max(1, Math.round(h * dpr));
    this.ctx?.setTransform(dpr, 0, 0, dpr, 0, 0);
    const n = flowCount(w, h);
    if (n === this.n) return;
    this.n = n;
    this.lon = new Float64Array(n); this.lat = new Float64Array(n); this.speed = new Float32Array(n);
    this.age = new Uint16Array(n); this.life = new Uint16Array(n); // all at 0: each trail is placed at the first image
    this.hx = new Float32Array(n * FLOW_HISTORY); this.hy = new Float32Array(n * FLOW_HISTORY);
    this.len = new Uint8Array(n); this.head = new Uint8Array(n);
  }
  clear() { this.ctx?.clearRect(0, 0, this.w, this.h); }
  frame(now) {
    this.raf = requestAnimationFrame(this.frame);
    if (now - this.last < FLOW_FRAME_MS - 2) return;
    const dt = this.last ? Math.min(0.1, (now - this.last) / 1000) : FLOW_FRAME_MS / 1000;
    this.last = now;
    if (this.moving && !this.map.isMoving()) this.onMoveEnd(); // a move whose end was not heard
    if (this.moving || !this.grids.length || this.w < 2 || this.h < 2) return;
    this.step(dt);
    this.draw();
  }
  drawStill() {
    this.clear();
    if (this.moving || !this.grids.length || this.w < 2) return;
    for (let i = 0; i < this.n; i++) this.place(i);
    for (let k = 0; k < FLOW_HISTORY; k++) this.step(FLOW_FRAME_MS / 1000, false);
    this.draw();
  }
  // A new start for trail `i`, at a random place of the screen where the model has a wind.
  place(i) {
    const spread = !this.still && this.life[i] === 0; // the first trails do not all end together
    for (let attempt = 0; attempt < 4; attempt++) {
      const x = Math.random() * this.w, y = Math.random() * this.h, at = this.map.unproject([x, y]);
      if (!Number.isFinite(at.lat) || Math.abs(at.lat) > 85) continue;
      if (!sampleWind(this.grids, wrapLon(at.lng), at.lat, this.wind)) continue;
      this.lon[i] = at.lng; this.lat[i] = at.lat;
      this.speed[i] = Math.hypot(this.wind[0], this.wind[1]);
      this.life[i] = FLOW_LIFE_MIN + Math.floor(Math.random() * FLOW_LIFE_SPREAD);
      this.age[i] = spread ? Math.floor(Math.random() * this.life[i]) : 0;
      this.len[i] = 0;
      this.push(i, x, y);
      return true;
    }
    this.len[i] = 0; this.life[i] = 1; this.age[i] = 1;
    return false;
  }
  push(i, x, y) {
    const head = (this.head[i] + 1) % FLOW_HISTORY;
    this.head[i] = head;
    this.hx[i * FLOW_HISTORY + head] = x; this.hy[i * FLOW_HISTORY + head] = y;
    if (this.len[i] < FLOW_HISTORY) this.len[i]++;
  }
  // Every head moves with the wind of its place for `dt` seconds: the same speed on screen at every zoom (Mercator).
  step(dt, respawn = true) {
    const map = this.map, f = (FLOW_PX_PER_S * dt * 360) / (512 * 2 ** map.getZoom()), w = this.w, h = this.h;
    for (let i = 0; i < this.n; i++) {
      if (this.age[i] >= this.life[i]) { if (respawn) this.place(i); continue; }
      const lat = this.lat[i];
      if (!sampleWind(this.grids, wrapLon(this.lon[i]), lat, this.wind)) { this.age[i] = this.life[i]; this.len[i] = 0; continue; }
      const u = this.wind[0], v = this.wind[1];
      this.speed[i] = Math.hypot(u, v);
      const lon = this.lon[i] + u * f, next = lat + v * f * Math.max(0.05, Math.cos((lat * Math.PI) / 180));
      this.age[i]++;
      if (Math.abs(next) > 85) { this.age[i] = this.life[i]; continue; }
      this.lon[i] = lon; this.lat[i] = next;
      const p = map.project([lon, next]);
      if (p.x < 0 || p.y < 0 || p.x > w || p.y > h) { this.age[i] = this.life[i]; continue; }
      this.push(i, p.x, p.y);
    }
  }
  // The trails stroked by steps of opacity and colour: one stroke per step, not one per segment.
  draw() {
    const ctx = this.ctx;
    if (!ctx) return;
    ctx.clearRect(0, 0, this.w, this.h);
    const paths = new Array(3 * FLOW_ALPHA_STEPS);
    for (let i = 0; i < this.n; i++) {
      const len = this.len[i];
      if (len < 2) continue;
      const base = flowAlpha(this.speed[i]), offset = flowClass(this.speed[i]) * FLOW_ALPHA_STEPS;
      let at = this.head[i], x = this.hx[i * FLOW_HISTORY + at], y = this.hy[i * FLOW_HISTORY + at];
      for (let k = 0; k < len - 1; k++) {
        at = (at + FLOW_HISTORY - 1) % FLOW_HISTORY;
        const px = this.hx[i * FLOW_HISTORY + at], py = this.hy[i * FLOW_HISTORY + at];
        const step = Math.min(FLOW_ALPHA_STEPS - 1, Math.floor(((base * (1 - k / (FLOW_HISTORY - 1))) / FLOW_ALPHA_MAX) * FLOW_ALPHA_STEPS));
        const path = (paths[offset + step] ??= new Path2D());
        path.moveTo(x, y); path.lineTo(px, py);
        x = px; y = py;
      }
    }
    const inks = [this.colours.flow, this.colours.w[3], this.colours.w[4]];
    ctx.lineCap = 'round';
    for (let p = 0; p < paths.length; p++) {
      if (!paths[p]) continue;
      const cls = Math.floor(p / FLOW_ALPHA_STEPS);
      ctx.strokeStyle = inks[cls];
      ctx.globalAlpha = (((p % FLOW_ALPHA_STEPS) + 0.5) / FLOW_ALPHA_STEPS) * FLOW_ALPHA_MAX;
      ctx.lineWidth = FLOW_WIDTHS[cls ? 1 : 0];
      ctx.stroke(paths[p]);
    }
    ctx.globalAlpha = 1;
  }
}

// The pixels of an image as they are in the file (no colour management: they are numbers, not colours).
async function imagePixels(blob, level) {
  const bitmap = await createImageBitmap(blob, { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
  try {
    const canvas = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(level.width, level.height) : Object.assign(document.createElement('canvas'), { width: level.width, height: level.height });
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(bitmap, 0, 0);
    return ctx.getImageData(0, 0, level.width, level.height).data;
  } finally { bitmap.close(); }
}

// ---- the wind measured: a badge per station or buoy
// "OUESSANT-STIFF" -> "Ouessant-Stiff": the station names of Météo-France are in capitals.
const mfStationName = (raw) => (raw ? raw.toLocaleLowerCase('fr-FR').replace(/(^|[\s\-'\u2019(])(\p{L})/gu, (_, sep, l) => sep + l.toLocaleUpperCase('fr-FR')) : null);
const windStep = (kmh) => { const i = WIND_STEPS.findIndex((x) => kmh < x); return i === -1 ? 5 : i + 1; };
const windGustShown = (p) => num(p.gust_kmh) && p.gust_kmh >= p.kmh + WIND_GUST_ABOVE_KMH;
const badgeRadius = (zoom) => (zoom < 6 ? 10 : zoom < 8 ? 12 : 14); // small over a whole country, larger close in
// The box asked for a view: whole degrees with a margin, so that a small move asks nothing new.
function windQueryBox(view) {
  const [w, s, e, n] = view, pad = Math.max(1, (n - s) * 0.25);
  return [clamp(Math.floor(w - pad), -180, 180), clamp(Math.floor(s - pad), -90, 90), clamp(Math.ceil(e + pad), -180, 180), clamp(Math.ceil(n + pad), -90, 90)];
}
const boxHolds = (outer, inner) => !!outer && inner[0] >= outer[0] && inner[1] >= outer[1] && inner[2] <= outer[2] && inner[3] <= outer[3];
// The points kept on screen: the strongest first; one whose badge would touch a badge kept is left out (every point counts,
// summits too). `at` gives a point's place in pixels, or null off screen.
function declutter(points, at, radius) {
  const gap = 2 * radius + 2, grid = new Map(), kept = [];
  const sorted = [...points].sort((a, b) => b.kmh - a.kmh || (a.id < b.id ? -1 : 1));
  for (const point of sorted) {
    const xy = at(point);
    if (!xy) continue;
    const [x, y] = xy, cx = Math.floor(x / gap), cy = Math.floor(y / gap);
    let touches = false;
    for (let i = cx - 1; i <= cx + 1 && !touches; i++) for (let j = cy - 1; j <= cy + 1 && !touches; j++) {
      for (const q of grid.get(`${i}:${j}`) || []) if ((q.x - x) ** 2 + (q.y - y) ** 2 < gap * gap) { touches = true; break; }
    }
    if (touches) continue;
    const key = `${cx}:${cy}`;
    grid.set(key, [...(grid.get(key) || []), { x, y }]);
    kept.push({ point, x, y });
  }
  return kept;
}
// A badge: a disc (a rounded square for a buoy) of the colour of the mean wind, the mean in it, a beak toward where the wind
// goes (none when calm), `2 * radius` wide plus room for the beak all round (vigie-web `windBadgeSvg`).
function windBadgeSvg(p, radius) {
  const r = radius, size = Math.ceil(2 * r * 1.9), c = size / 2, step = windStep(p.kmh), fill = `var(--w${step})`;
  const ink = step === 1 ? 'var(--won1)' : '#fff', value = Math.round(p.kmh);
  const beak = num(p.from_deg) ? `<path transform="rotate(${(p.from_deg + 180) % 360} ${c} ${c})" d="M${c - r * 0.62} ${c - r * 0.6}L${c} ${c - r * 1.78}L${c + r * 0.62} ${c - r * 0.6}Z" fill="${fill}"/>` : '';
  const shape = p.buoy ? `<rect x="${c - r}" y="${c - r}" width="${2 * r}" height="${2 * r}" rx="${r * 0.3}" fill="${fill}" stroke="var(--s-surface)" stroke-width="1.3"/>`
    : `<circle cx="${c}" cy="${c}" r="${r}" fill="${fill}" stroke="var(--s-surface)" stroke-width="1.3"/>`;
  const font = value >= 100 ? r * 0.82 : r * 0.98;
  return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" aria-hidden="true">${beak}${shape}` +
    `<text x="${c}" y="${c + font * 0.36}" text-anchor="middle" font-size="${font.toFixed(1)}" font-weight="700" fill="${ink}">${value}</text></svg>`;
}
const windPointName = (c, p) => (p.buoy ? c.t('mp_buoy_name', { name: p.name || '' }) : mfStationName(p.name) || c.t('mp_station'));
// What a badge says, and its sheet: the wind and where it comes from, the gusts, the station or the buoy and the time of the measure.
function windLines(c, p) {
  const speed = (kmh) => `${Math.round(kmh)}&nbsp;km/h`, time = c.hm(p.measured_utc);
  return [num(p.from_deg) ? c.t('mp_wind_from', { s: speed(p.kmh), d: c.t('dir_from')[c.sector(p.from_deg)] }) : c.t('mp_wind_calm', { s: speed(p.kmh) }),
    ...(num(p.gust_kmh) ? [c.t('mp_wind_gusts', { s: speed(p.gust_kmh) })] : []),
    p.buoy ? c.t('mp_buoy_at', { t: time }) : num(p.alt_m) ? c.t('mp_station_at', { a: Math.round(p.alt_m), t: time }) : c.t('mp_station_at_noalt', { t: time })];
}
function mapWindSheet(c, p) {
  const P = c.P, lines = windLines(c, p);
  return `<div class="fiche" role="dialog" aria-label="${esc(windPointName(c, p))}"><div class="fh"><div class="fn"><b>${esc(windPointName(c, p))}</b><small>${lines[lines.length - 1]}</small></div>` +
    `<button class="x" data-sheet-close aria-label="${c.t('mp_close')}">${glyph('croix', 14, P.t2, 2.4)}</button></div>` +
    `<div class="wnow"><span class="wb">${windBadgeSvg(p, 14)}</span><div>` +
    lines.slice(0, -1).map((l, i) => (i ? `<small>${l}</small>` : `<b>${l}</b>`)).join('') + `</div></div>` +
    `<div class="wnote">${c.t('mp_wind_note')}</div></div>`;
}
// Under the map while a wind layer is shown: the hour and the inks of the forecast, the hour and the five colours of the measure.
function mapLegend(c) {
  const on = c.mapLayers || {}, rows = [];
  if (on.flow && !c.flowOff) {
    const f = c.flow || {};
    const head = f.status === 'ok' && num(f.valid) ? c.t(f.stale ? 'mp_flow_at_old' : 'mp_flow_at', { t: c.hm(f.valid) }) : c.t(f.status === 'off' ? 'mp_flow_off' : f.status === 'failed' ? 'mp_flow_failed' : 'mp_flow_loading');
    const inks = f.status === 'ok' ? FLOW_STRONG_KMH.map((k, i) => `<span><i class="ink" style="background:var(--w${i + 4})"></i>${c.t('mp_flow_strong', { s: `${k}&nbsp;km/h` })}</span>`).join('') : '';
    rows.push(`<div class="lg"><b>${head}</b>${inks}</div>`);
  }
  if (on.wind && !c.windOff) {
    const w = c.wind || {};
    const head = w.status === 'ok' ? (w.count ? c.t('mp_wind_at', { t: num(w.measured) ? c.hm(w.measured) : '' }) : c.t('mp_wind_empty')) : c.t(w.status === 'failed' ? 'mp_wind_failed' : 'mp_wind_loading');
    const steps = w.status === 'ok' && w.count ? [0, ...WIND_STEPS].map((k, i) => `<span><i class="dot" style="background:var(--w${i + 1})"></i>${i === 0 ? `&lt;${WIND_STEPS[0]}` : i === 4 ? `${k}+` : `${k}\u2013${WIND_STEPS[i]}`}</span>`).join('') + '<span>km/h</span>' : '';
    rows.push(`<div class="lg"><b>${head}</b>${steps}</div>`);
  }
  return rows.length ? `<div class="carte-legend">${rows.join('')}</div>` : '';
}

// ------------------------------------------------------------------------------------------------------------ the rain radar
// The rain the Météo-France radars measured, as on the website's map and the app's (vigie-web `radar.ts`, `radarLayer.svelte.ts`,
// `RadarCard.svelte`; the app's `MapWeather.kt`): the last 8 images of the area in view (35 minutes), the newest shown at first;
// a button plays them in a loop (600 ms each, 1.5 s on the newest), a slider picks one; the legend of the instance under them.
// The list comes through the integration (`vigie/card/radar`), the tiles through its view, read with the login of the screen.
const RADAR_AREAS = { // France when the view overlaps the mainland, an area overseas when the centre of the view is in its box
  france: [-5.5, 41.2, 9.8, 51.3], antilles: [-66, 10.59, -57, 21], reunion: [51, -25.02, 62.02, -16], 'new-caledonia': [159.7, -27.27, 171.58, -16.2],
};
const RADAR_MIN_ZOOM = 3, RADAR_STEP_MS = 600, RADAR_LAST_MS = 1500, RADAR_OPACITY = 0.85, RADAR_FRESH_MS = 5 * 60 * 1000;
// The longest a step of the loop waits for the tiles of its image (a tile refused, a slow relay): the website's `LOAD_GUARD_MS`.
const RADAR_GUARD_MS = 1800;
const RADAR_PROTOCOL = 'vigie-ha'; // `vigie-ha:///api/vigie/\u2026`: a tile of the integration, read by `radarTileFetch`
const RADAR_LAYER = 'vigie-radar-';
let radarHass = null; // the Home Assistant of the last card drawn: its login reads the tiles of every card of the page
let radarProtocolAdded = false; // once for the page (a module of MapLibre takes no property of ours)
// MapLibre asks its tiles without the login of Home Assistant: they are read here with it (`fetchWithAuth` renews it).
async function radarTileFetch(params, abort) {
  const hass = radarHass, path = params.url.slice(`${RADAR_PROTOCOL}://`.length), init = { signal: abort?.signal };
  if (!hass) throw new Error('Vigie card radar: no Home Assistant');
  const response = hass.fetchWithAuth ? await hass.fetchWithAuth(path, init)
    : await fetch(path, { ...init, headers: { authorization: `Bearer ${hass.auth?.data?.access_token || ''}` } });
  if (!response.ok) throw new Error(`Vigie card radar: HTTP ${response.status}`);
  return { data: await response.arrayBuffer() };
}
function radarAreaOf(view, centre, zoom) {
  if (!(zoom >= RADAR_MIN_ZOOM)) return null;
  const [w, s, e, n] = view, f = RADAR_AREAS.france;
  if (w < f[2] && e > f[0] && s < f[3] && n > f[1]) return 'france';
  const [lon, lat] = centre;
  for (const [id, b] of Object.entries(RADAR_AREAS)) if (id !== 'france' && lon >= b[0] && lon <= b[2] && lat >= b[1] && lat <= b[3]) return id;
  return null;
}
const radarDelay = (i, n) => (i >= n - 1 ? RADAR_LAST_MS : RADAR_STEP_MS);
function radarRgba(hex, alpha) {
  const v = parseInt(hex.slice(1), 16);
  return `rgba(${(v >> 16) & 255},${(v >> 8) & 255},${v & 255},${num(alpha) ? alpha : 1})`;
}
function radarTitle(c, r) {
  return c.t('mp_radar_at', { t: c.hm(r.list.frames[r.index]) });
}
const RADAR_PLAY = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4.5 2.5v11l9-5.5z"/></svg>';
const RADAR_PAUSE = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5h3v11H4zM9 2.5h3v11H9z"/></svg>';
function radarButton(c, r) {
  return `<button class="rp" data-radar-play aria-pressed="${!!r.playing}">${r.playing ? RADAR_PAUSE : RADAR_PLAY}<span>${c.t(r.playing ? 'mp_radar_pause' : 'mp_radar_play')}</span></button>`;
}
// The classes of the instance as a bar of equal cells (their colour and opacity, as on the map), four of them named under it.
function radarLegend(c, legend) {
  const classes = (Array.isArray(legend) ? legend : []).filter((l) => l && num(l.min_mm_h) && /^#[0-9a-f]{6}$/i.test(l.color || ''));
  if (!classes.length) return '';
  const n = classes.length, named = [...new Set([0, 2, 5, n - 1].filter((i) => i < n))];
  const value = (v) => c.fmt(v, v < 1 ? 1 : 0);
  const label = `${c.t('mp_radar_legend')}${c.lang === 'fr' ? ' : ' : ': '}${classes.map((l) => `\u2265 ${value(l.min_mm_h)}`).join(', ')}`;
  return `<div class="rl" role="img" aria-label="${esc(label)}">${classes.map((l) => `<i style="background:${radarRgba(l.color, l.alpha)}"></i>`).join('')}</div>` +
    `<div class="rk" aria-hidden="true">${named.map((i) => (i === n - 1 ? `<span style="right:0">${value(classes[i].min_mm_h)}&nbsp;mm/h</span>`
      : `<span style="left:${((i / n) * 100).toFixed(1)}%">${value(classes[i].min_mm_h)}</span>`)).join('')}</div>`;
}
// Over the map, at the bottom left (above the bar of moments): the time of the image, the button and the slider, the legend.
function radarPanel(c) {
  const r = c.radar || {};
  const words = r.area === undefined ? 'mp_radar_loading' : !r.area ? 'mp_radar_none' : r.status === 'ok' ? null : r.status === 'off' ? 'mp_radar_off' : r.status === 'failed' ? 'mp_radar_failed' : 'mp_radar_loading';
  if (words) return `<div class="carte-radar"><div class="rt">${c.t(words)}</div></div>`;
  const n = r.list.frames.length;
  return `<div class="carte-radar" role="group" aria-label="${c.t('mp_l_radar')}"><div class="rt">${radarTitle(c, r)}</div>` +
    `<div class="rc">${radarButton(c, r)}<input type="range" min="0" max="${n - 1}" step="1" value="${r.index}" data-radar-frame ${n < 2 ? 'disabled ' : ''}aria-label="${c.t('mp_radar_slider')}"></div>` +
    `${radarLegend(c, r.list.legend)}<div class="rn">${c.t('mp_radar_note')}</div></div>`;
}

function pageMap(c) {
  const P = c.P;
  const words = { nogl: 'mp_no_gl', error: 'mp_error', loading: 'mp_loading' }[c.mapState];
  const sel = c.mapSelected;
  const list = !sel && c.placesOpen && c.savedReady ? placesPanel(c) : '';
  const sheet = sel?.spot ? mapSpotSheet(c, sel.spot) : sel?.place ? mapPlaceSheet(c, sel.place) : sel?.town ? mapTownSheet(c, sel.town) : sel?.wind ? mapWindSheet(c, sel.wind)
    : sel?.point ? mapPointSheet(c, sel.point) : list;
  // The layers over the map (the website's rail, the app's menu): a button at the top left, its menu under it; the bar of the
  // moments at the bottom while the towns are shown and no sheet covers it.
  const on = c.mapLayers || MAP_LAYERS_ON, ready = !c.mapState, layers = MAP_LAYER_IDS.filter((id) => (id !== 'towns' || c.townsAvailable !== false) && (id !== 'flow' || !c.flowOff) && (id !== 'wind' || !c.windOff) && (id !== 'radar' || !c.radarOff));
  const button = ready && layers.length ? `<button class="clq${c.mapMenu ? ' open' : ''}" data-layers aria-expanded="${!!c.mapMenu}" aria-label="${c.t('mp_layers')}" title="${c.t('mp_layers')}">${glyph('calques', 18, c.mapMenu ? P.accent : P.t2, 2)}</button>` : '';
  const menu = button && c.mapMenu ? `<div class="clq-menu" role="menu" aria-label="${c.t('mp_layers')}"><div class="t">${c.t('mp_layers')}</div>` + layers.map((id) =>
    `<button role="menuitemcheckbox" aria-checked="${!!on[id]}" data-layer="${id}"><span class="bx">${on[id] ? glyph('coche', 13, P.sur, 3) : ''}</span>` +
    `<span>${c.t(`mp_l_${id}`)}${id === 'towns' && on.towns && c.townsPaused ? `<small>${c.t('mp_towns_paused')}</small>` : ''}</span></button>`).join('') + '</div>' : '';
  const places = ready && c.savedReady ? `<button class="clq lx${c.placesOpen ? ' open' : ''}" data-places aria-expanded="${!!c.placesOpen}" aria-label="${c.t('mp_places')}" title="${c.t('mp_places')}" style="top:${button ? 50 : 8}px">` +
    `${glyph('repere', 18, c.placesOpen ? P.accent : P.t2, 2)}</button>` : '';
  const hint = ready && c.pickHint && c.savedReady && !sheet && !c.mapMenu ? `<div class="pick-hint">${glyph('repere', 14, P.accent, 2.2)}<span>${c.t('mp_pick_hint')}</span></div>` : '';
  const bar = ready && on.towns && c.townsAvailable !== false && !sheet ? momentsBar(c) : '';
  const radar = ready && on.radar && !c.radarOff && !sheet ? radarPanel(c) : '';
  const W = WIND_COLOURS[c.dark ? 'dark' : 'light'], S = MAP_COLOURS[c.dark ? 'dark' : 'light'];
  const inks = W.w.map((x, i) => `--w${i + 1}:${x}`).join(';') + `;--won1:${W.on1};--s-surface:${S.surface};--s-ink:${S.ink};--s-accent:${S.accent}`;
  return `<div class="carte-page" style="${inks}"><div class="carte-zone">` +
    `${words ? `<div class="carte-msg">${c.t(words)}</div>` : ''}${button}${places}${menu}${hint}${radar}${bar}${sheet}</div>${ready ? mapLegend(c) : ''}${mapCredit(c)}</div>`;
}
const placesKept = new Map(); // the places of each entry, for every card of the page

// -------------------------------------------------------------------------------------------------------------------- card
class VigieCard extends HTMLElement {
  static getConfigElement() { return document.createElement(EDITOR_TAG); }
  static getStubConfig() { return { spot: 'auto' }; }

  setConfig(config) {
    if (!config || typeof config !== 'object') throw new Error('Invalid configuration');
    const first = config.start_page || (Array.isArray(config.pages) ? config.pages[0] : null);
    this._seaDefault = first === 'surf' ? 'surf' : 'plage';
    this._seaTab = this._seaDefault;
    config = marineConfig(config);
    // The old pages `alerts`, `place` and `normal` are the tabs of the Place page (`PAGE_ALIAS`), here once; `surf` and `plage`
    // are the Sea page (`marineConfig`).
    const pages = Array.isArray(config.pages) ? pagesOf(config.pages) : PAGE_IDS;
    if (!pages.length) throw new Error(`pages: at least one of ${PAGE_IDS.join(', ')}, or alerts and normal, now tabs of place`);
    if (config.stations !== undefined && !Array.isArray(config.stations)) throw new Error('stations: a list of {name, latitude, longitude, ski_area, base_m, top_m}');
    if (config.beaches !== undefined && !Array.isArray(config.beaches)) throw new Error('beaches: a list of spot ids (the spots near the place)');
    this._config = { ...config, _pages: pages, _tab: lieuEntryTab(config), _kept: this._kept ?? null, _temp: this._temp ?? null, _tempStation: this._tempStation ?? null };
    if (!this._page || !pages.includes(this._page)) { this._page = pages.includes(placeId(config.start_page)) ? placeId(config.start_page) : pages[0]; if (this._page === 'place') this._placeView = this._startTab(); }
    const key = lastKey(this._config);
    if (key !== this._dataKey) { this._dataKey = key; this._data = lastAnswer(key); this._error = null; }
    if (this._hass) this._fetch();
    this._subscribeForecast();
    this._subscribeKept();
    this._subscribeSaved();
    this._render();
  }

  // The station of the Mountain page shown (its rank in the configuration), and its key for the answers kept.
  _stationNow() {
    const st = stationsOf(this._config);
    if (!st.length) return null;
    this._station = clamp(this._station || 0, 0, st.length - 1);
    return st[this._station];
  }

  // A station of the Mountain page, asked like the card's data: the last answer is kept, so the page draws at once.
  async _fetchMountain() {
    const S = this._stationNow();
    if (!this._hass || !S) return;
    const key = stationKey(this._config, S);
    if (key !== this._mKey) { this._mKey = key; this._mountain = lastAnswer(key); this._mError = null; }
    if (this._askingMountain) return;
    const msg = { type: 'vigie/card/mountain', ...stationAsk(S) };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._askingMountain = true;
    try {
      const data = await this._hass.callWS(msg);
      keepAnswer(key, data);
      if (key === this._mKey) { this._mountain = data; this._mError = null; }
    } catch (err) {
      if (key === this._mKey) this._mError = err?.code || 'error';
    } finally {
      this._askingMountain = false;
    }
    const now = this._stationNow();
    if (now && stationKey(this._config, now) !== key) { this._fetchMountain(); return; } // another station was chosen meanwhile
    this._renderSoon();
  }

  // The beach of the Sea page shown (its rank in the list): a beach of the configuration, or the spot of the data.
  _beachNow() {
    if (!(this._config?._pages || []).some((p) => BEACH_PAGES.includes(p))) return null;
    const list = beachList(this._config, this._data, this._spotNames);
    if (!list.length) return null;
    this._beachIdx = clamp(this._beachIdx || 0, 0, list.length - 1);
    return list[this._beachIdx];
  }

  // A beach of the Sea page, asked like the card's data: the last answer is kept, so the page draws at once.
  async _fetchBeach() {
    const b = this._beachNow();
    if (!this._hass || !b) return;
    const key = beachKey(this._config, b.id);
    if (key !== this._bKey) { this._bKey = key; this._beach = lastAnswer(key); this._bError = null; }
    if (this._askingBeach) return;
    const msg = { type: 'vigie/card/beach', spot: b.id };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._askingBeach = true;
    try {
      const data = await this._hass.callWS(msg);
      keepAnswer(key, data);
      if (key === this._bKey) { this._beach = data; this._bError = null; }
    } catch (err) {
      if (key === this._bKey) this._bError = err?.code || 'error';
    } finally {
      this._askingBeach = false;
    }
    const now = this._beachNow();
    if (now && beachKey(this._config, now.id) !== key) { this._fetchBeach(); return; } // another beach was chosen meanwhile
    this._renderSoon();
  }

  // The names of the beaches chosen, for their chips: the spots near the place, as the editor lists them.
  async _fetchSpotNames() {
    const entry = this._config?.entry_id || '';
    if (!this._hass || !beachesOf(this._config).length || this._askingSpots || this._spotsFor === entry) return;
    const msg = { type: 'vigie/card/spots' };
    if (entry) msg.entry_id = entry;
    this._askingSpots = true;
    try {
      this._spotNames = await this._hass.callWS(msg);
      this._spotsFor = entry;
    } catch (err) {
      this._spotNames = null;
    } finally {
      this._askingSpots = false;
    }
    this._namesOfBeaches();
    this._renderSoon();
  }
  // A beach kept far from the place (a star of the Map page): its name from the spots of the map, asked for it.
  _namesOfBeaches() {
    const known = [...(this._spotNames || []), ...(Array.isArray(this._mapData?.spots) ? this._mapData.spots : [])];
    if (this._askingSpots || this._mapData || this._askingMap || Date.now() - (this._mapAt || 0) < REFRESH_MS) return;
    if (beachesOf(this._config).some((id) => !known.some((s) => s && s.id === id))) this._fetchMap();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    radarHass = hass;
    const lang = String(hass?.locale?.language || hass?.language || 'en').toLowerCase().startsWith('fr') ? 'fr' : 'en';
    const dark = !!hass?.themes?.darkMode;
    const ent = this._config?.weather_entity ? hass?.states?.[this._config.weather_entity] : null;
    const changed = lang !== this._lang || dark !== this._dark || ent !== this._entity;
    this._lang = lang; this._dark = dark; this._entity = ent;
    if (first) { this._fetch(); this._subscribeForecast(); this._subscribeKept(); this._subscribeSaved(); }
    if (changed || first) this._render();
  }

  // The size of the sketches (480 x 824 px; 760 until the clouds and the light of the strips, 2026-12-01) at least: 13 rows and
  // the whole width of a section of the sections grid (half of it, about 240 px, cuts its texts), 16 units of 50 px elsewhere;
  // the rows follow the card (`rows: 'auto'`), as high as a page longer than that (`grand`). A short card (`shortCard`) is as
  // high as what it shows.
  getCardSize() {
    const card = this.shadowRoot?.querySelector('ha-card'), h = card?.offsetHeight;
    if (!shortCard(this._config)) return h && card.classList?.contains?.('grand') ? Math.max(16, Math.ceil(h / 50)) : 16;
    return h ? Math.max(2, Math.ceil(h / 50)) : 8;
  }
  getGridOptions() { return cardGrid(this._config); }

  // A page still longer than the card once fitted (the Surf and Wind tabs, the Risks of the place, the table of the Area of a
  // station, cut at its last row: 2026-12-20) makes the card as high as it, rather than scrolling inside it; measured again when
  // a part of the page opens or closes (the information of the beach) or an hour of the Sea or Mountain page is chosen. Never the
  // Map page, whose map fills the card. The host keeps its height while the page is measured at 824 px (`_hold`), so a
  // dashboard scrolled down to a grown card does not jump up at each drawing.
  _grow() {
    const card = this.shadowRoot?.querySelector('ha-card'), page = card?.querySelector('.page');
    if (card && page) {
      this._hold();
      card.classList?.toggle?.('grand', !card.classList?.contains?.('court') && this._page !== 'map' && page.scrollHeight > page.clientHeight + 1);
    }
    if (this.style) this.style.minHeight = '';
  }

  _hold() {
    const card = this.shadowRoot?.querySelector('ha-card');
    if (this.style && card?.classList?.contains?.('grand') && card.offsetHeight) this.style.minHeight = `${card.offsetHeight}px`;
    card?.classList?.remove?.('grand');
  }

  connectedCallback() {
    this._timer = setInterval(() => this._fetch(), REFRESH_MS);
    this._tick = setInterval(() => this._idle(), 5000);
    this._touched = Date.now();
    if (!this._resize && 'ResizeObserver' in window) {
      this._resize = new ResizeObserver((entries) => {
        const w = Math.round(entries[0].contentRect.width);
        if (w && w !== this._width) { this._width = w; this._render(); }
      });
    }
    this._resize?.observe(this);
    // Drawn before the fonts are there, the home page was measured with others: once they are, it is drawn and measured again.
    document.fonts?.ready?.then(() => { if (this.isConnected) this._renderSoon(); });
    if (this._hass && this._data) this._fetch();
    this._subscribeForecast();
    this._subscribeKept();
    this._subscribeSaved();
    clearTimeout(this._glDropTimer);
    this._onVisible ??= () => { this._flowSync(); this._windSync(); this._radarSync(); };
    document.addEventListener('visibilitychange', this._onVisible);
    this._offScreen = false;
    this._placeSheetAgain();
  }

  disconnectedCallback() {
    clearInterval(this._timer); clearInterval(this._tick);
    this._resize?.disconnect();
    this._unsubscribeForecast();
    this._unsubscribeKept();
    this._unsubscribeSaved();
    if (this._gl) this._glDropTimer = setTimeout(() => this._mapDrop(), 60 * 1000);
    if (this._onVisible) document.removeEventListener('visibilitychange', this._onVisible);
    this._flowEngine?.run(false); this._radarStop(); // nothing drawn nor played for a card that is not on the screen
    this._offScreen = true; // nor a sheet read again, even one being read now
    for (const h of this._placeSheetTimers?.values() || []) clearTimeout(h);
    this._placeSheetTimers?.clear();
  }

  // The Place page (France only): the known risks of the place and the rivers and groundwater near it, asked like the card's data.
  async _fetchPlace() {
    if (!this._hass || !placeWanted(this._config, this._data) || this._askingPlace || this._placeOff) return;
    const key = placeKey(this._config);
    if (key !== this._pKey) { this._pKey = key; this._place = lastAnswer(key); this._pError = null; }
    const msg = { type: 'vigie/card/place' };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._askingPlace = true;
    try {
      const data = await this._hass.callWS(msg);
      keepAnswer(key, data);
      if (key === this._pKey) { this._place = data; this._pError = null; }
    } catch (err) {
      if (key === this._pKey) this._pError = err?.code || 'error';
      if (err?.code === 'unknown_command') this._placeOff = true; // an integration older than the page: not asked again
    } finally {
      this._askingPlace = false;
    }
    this._renderSoon();
  }

  async _fetch() {
    if (!this._hass || !this._config) return;
    this._fetchMountain();
    this._fetchBeach();
    this._fetchSpotNames();
    if (this._page === 'map') { this._fetchMap(); this._fetchPlaces(); }
    if (this._at) this._fetchAt();
    if (this._asking) return;
    const key = this._dataKey;
    const spot = this._config.spot === 'none' ? null : this._config.spot || 'auto';
    const msg = { type: 'vigie/card/data', spot };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._asking = true;
    try {
      const data = await this._hass.callWS(msg);
      keepAnswer(key, data);
      if (key === this._dataKey) { this._data = data; this._error = null; }
    } catch (err) {
      if (key === this._dataKey) this._error = err?.code || 'error';
    } finally {
      this._asking = false;
    }
    if (key !== this._dataKey) { this._fetch(); return; } // the editor changed the entry or the spot meanwhile
    this._renderSoon();
    this._mapWarm();
    // The spot of the data is the beach of the Sea page when none is chosen: asked once the data says which it is.
    const b = this._beachNow();
    if (b && (beachKey(this._config, b.id) !== this._bKey || (!this._beach && !this._bError))) this._fetchBeach();
    this._fetchPlace(); // once the data says the place is in France
  }

  // Outside France, the home page shows the weather entity of the home chosen in the editor, with its days.
  async _subscribeForecast() {
    const id = this._config?.weather_entity;
    if (!this._hass?.connection || !id || !this.isConnected) return;
    if (this._forecastFor === id && this._unsub) return;
    this._unsubscribeForecast();
    this._forecastFor = id;
    try {
      this._unsub = await this._hass.connection.subscribeMessage((msg) => { this._forecast = msg?.forecast || []; this._renderSoon(); },
        { type: 'weather/subscribe_forecast', entity_id: id, forecast_type: 'daily' });
    } catch (err) {
      this._forecast = [];
    }
  }
  _unsubscribeForecast() {
    if (this._unsub) { try { this._unsub(); } catch (err) { /* already closed */ } }
    this._unsub = null; this._forecastFor = null;
  }

  _idle() {
    this._clockSync();
    if (this._page === 'map' && this._gl && this._mapLayersOn().towns && Date.now() >= (this._townsNextAt || Infinity) && !document.hidden) this._fetchTowns(true);
    if (this._gl) { this._flowSync(); this._windSync(); this._radarSync(); } // the wind, the radar's images; stopped off the page
    if (this._page === 'map' && this._gl && !document.hidden && Date.now() >= (this._mineNextAt || 0)) this._fetchMine(true);
    const idle = this._config?.idle || 'return';
    const quiet = Date.now() - (this._touched || 0);
    // A screen left alone comes back to the place of Home Assistant (the tablet of the hall does not stay on a fishing spot).
    if (this._at && idle !== 'none' && quiet >= IDLE_RETURN_MS && !this._naming) this._showAt(null);
    if (idle === 'cycle' && quiet >= CYCLE_MS && Date.now() - (this._cycled || 0) >= CYCLE_MS) {
      const pages = this._visible || [];
      // The Place page comes round on its opening tab (the Summary), as from the bar, not on the tab someone left it on.
      if (pages.length > 1) { this._page = pages[(pages.indexOf(this._page) + 1) % pages.length]; if (this._page === 'place') this._placeView = this._config?._tab || null; this._cycled = Date.now(); this._defil = {}; this._render(); }
    } else if (idle === 'return' && quiet >= IDLE_RETURN_MS) {
      // Back to the opening page, its strips back to now.
      const start = this._startPage(), scrolled = Object.values(this._defil || {}).some(Boolean);
      if (start && (this._page !== start || scrolled)) { this._page = start; if (start === 'place') this._placeView = this._startTab(); this._defil = {}; this._render(); }
    }
  }
  // The clock of the home page, the time of the place: its minute as it changes, the whole card at midnight (the date, the band of
  // the sky); every 5 s with the other checks of `_idle`.
  _clockSync() {
    const el = this.shadowRoot?.querySelector?.('.hh[data-tz]');
    if (!el?.dataset?.tz) return;
    const d = new Date(Date.now() + Number(el.dataset.tz) * 1000);
    if (d.toISOString().slice(0, 10) !== el.dataset.day) { this._render(); return; }
    const t = `${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}`;
    if (el.textContent !== t) el.textContent = t;
  }
  _startPage() {
    const pages = this._visible || [], start = placeId(this._config?.start_page);
    return pages.includes(start) ? start : pages[0];
  }
  // The tab of the Place page the opening page is on: the one of the old page `start_page` names (`alerts`, `normal`), else the entry's.
  _startTab() { return PAGE_ALIAS[this._config?.start_page] || this._config?._tab || null; }

  // ---- the beaches kept (`vigie/card/favorites`): the list of the entry, followed by every open card
  _subscribeKept() {
    const entry = this._config?.entry_id || '';
    if (!this._hass?.connection || !this._config || !this.isConnected) return;
    if (this._keptFor === entry && (this._keptUnsub || this._keptAsking)) return;
    this._unsubscribeKept();
    this._keptFor = entry;
    this._kept = null; this._keptReady = false;
    this._config = { ...this._config, _kept: null };
    const msg = { type: 'vigie/card/favorites/subscribe' };
    if (entry) msg.entry_id = entry;
    this._keptAsking = true;
    this._hass.connection.subscribeMessage((m) => { if (this._keptFor === entry) { this._keptReady = true; this._applyKept(m?.spots); } }, msg)
      .then((unsub) => { if (this._keptFor === entry) this._keptUnsub = unsub; else unsub(); })
      .catch(() => { /* an integration without the command: the beaches of the configuration, no star */ })
      .finally(() => { this._keptAsking = false; });
  }
  _unsubscribeKept() {
    if (this._keptUnsub) { try { this._keptUnsub(); } catch (err) { /* already closed */ } }
    this._keptUnsub = null; this._keptFor = null;
  }
  // A new list of kept beaches (`null`: none written yet, the configuration's): the beach shown on the Sea page stays shown.
  _applyKept(spots, shownId = BEACH_PAGES.includes(this._page) ? this._beachNow()?.id : null) {
    this._kept = Array.isArray(spots) ? spots.filter((b) => typeof b === 'string' && b) : null;
    this._config = { ...this._config, _kept: this._kept, _temp: this._temp || null };
    if (shownId) { const i = beachesOf(this._config).indexOf(shownId); if (i >= 0) this._beachIdx = i; }
    this._fetchSpotNames();
    this._namesOfBeaches(); // a beach kept on another screen, far from the place: its name
    this._renderSoon();
  }
  // The star of a beach: kept or not, for every screen of the entry. Drawn at once, put back if Home Assistant refuses it.
  async _keep(id) {
    if (!this._hass || !id || !this._keptReady) return;
    this._touched = Date.now();
    const kept = keptOf(this._config), on = !kept.includes(id);
    if (on && kept.length >= MAX_BEACHES) return;
    const next = on ? [...kept, id] : kept.filter((b) => b !== id);
    const shown = BEACH_PAGES.includes(this._page) ? this._beachNow()?.id : null;
    if (!on && shown === id) this._temp = id; // the beach shown stays, its star empty, until another page is chosen
    if (on && this._temp === id) this._temp = null;
    const before = this._kept;
    this._keepError = null;
    this._applyKept(next, shown);
    const msg = { type: 'vigie/card/favorites/set', spots: next };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    try {
      const answer = await this._hass.callWS(msg);
      if (Array.isArray(answer?.spots)) this._applyKept(answer.spots);
    } catch (err) {
      this._keepError = err?.code || 'error';
      if (!on && this._temp === id) this._temp = null;
      this._applyKept(before);
    }
  }

  // ---- the places kept (`vigie/card/saved_places`, ADR 0081): the list of the entry, followed by every open card
  _subscribeSaved() {
    const entry = this._config?.entry_id || '';
    if (!this._hass?.connection || !this._config || !this.isConnected || this._savedOff) return;
    if (this._savedFor === entry && (this._savedUnsub || this._savedAsking)) return;
    this._unsubscribeSaved();
    this._savedFor = entry;
    this._saved = []; this._savedReady = false;
    const msg = { type: 'vigie/card/saved_places/subscribe' };
    if (entry) msg.entry_id = entry;
    this._savedAsking = true;
    this._hass.connection.subscribeMessage((m) => { if (this._savedFor === entry) this._applySaved(m?.places); }, msg)
      .then((unsub) => { if (this._savedFor === entry) this._savedUnsub = unsub; else unsub(); })
      .catch(() => { this._savedOff = true; }) // an integration without the command: no place to keep, the card as before
      .finally(() => { this._savedAsking = false; });
  }
  _unsubscribeSaved() {
    if (this._savedUnsub) { try { this._savedUnsub(); } catch (err) { /* already closed */ } }
    this._savedUnsub = null; this._savedFor = null;
  }
  // A new list of the places kept: the place shown by the card follows its new name, and the card comes back to the place of
  // Home Assistant when the one it shows is taken away (on any screen).
  _applySaved(places) {
    this._saved = savedOf(places);
    this._savedReady = true;
    const at = this._at;
    if (at?.id) {
      const now = this._saved.find((p) => p.id === at.id);
      if (!now) { this._showAt(null); return; }
      this._at = { ...at, name: now.name, icon: now.icon };
    }
    if (this._mapSel?.kind === 'mine' && !this._saved.some((p) => p.id === this._mapSel.id)) this._mapSel = null;
    this._fetchMine();
    this._mapMineLayout();
    this._renderSoon();
  }
  // Write the new list of the entry; the subscription brings it back to every screen, this one included.
  async _saveSaved(next) {
    if (!this._hass || !this._savedReady) return false;
    const msg = { type: 'vigie/card/saved_places/set', places: next };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._savedError = null;
    try {
      const answer = await this._hass.callWS(msg);
      if (Array.isArray(answer?.places)) this._applySaved(answer.places);
      return true;
    } catch (err) {
      this._savedError = err?.code || 'error';
      this._render();
      return false;
    }
  }
  // "Keep" in the form: a new place (an identifier of the card's own), or the name and the icon of a place kept, changed.
  async _nameKeep() {
    const n = this._naming;
    if (!n) return;
    const name = (n.name || '').trim().slice(0, SAVED_NAME_MAX), icon = SAVED_ICONS[n.icon] ? n.icon : 'pin';
    if (!name) return;
    this._touched = Date.now();
    const list = savedOf(this._saved);
    let next, id = n.id;
    if (id) next = list.map((p) => (p.id === id ? { ...p, name, icon } : p));
    else {
      if (list.length >= MAX_SAVED_PLACES) return;
      id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
      next = [...list, { id, name, lat: n.lat, lon: n.lon, icon }];
    }
    next = next.map(({ id: i, name: nm, lat, lon, icon: ic }) => ({ id: i, name: nm, lat, lon, icon: ic }));
    if (await this._saveSaved(next)) {
      this._naming = null;
      this._mapSelect('mine', id);
    }
  }
  async _mineRemove(id) {
    this._touched = Date.now();
    const next = savedOf(this._saved).filter((p) => p.id !== id).map(({ id: i, name, lat, lon, icon }) => ({ id: i, name, lat, lon, icon }));
    if (await this._saveSaved(next)) { this._removing = null; this._mapSelect(null); }
  }
  // The weather of the points of the map that are not towns: the point picked and the places kept, read for their cells like
  // the towns' (`vigie/card/towns`), whether the towns are shown or not; asked again when the integration says.
  async _fetchMine(due = false) {
    if (!this._hass || !this._config || this._townsOff) return;
    if (this._askingMine) { this._mineAgain = true; return; }
    const pick = this._mapSel?.kind === 'point' ? [this._mapSel.point] : [];
    const pts = [...pick, ...savedOf(this._saved)];
    if (!pts.length) return;
    const key = this._mapKey(), now = Date.now(), cells = new Map(pts.map((p) => { const cell = townCell(p.lat, p.lon); return [cellKey(cell), cell]; }));
    const old = [...cells.entries()].filter(([k]) => { const e = townsKept.get(`${key}|${k}`); return !e?.weather || now - e.at > TOWN_FRESH_MS; });
    if (!old.length || (!due && now < (this._mineNextAt || 0) && !pick.some((p) => old.some(([k]) => k === cellKey(townCell(p.lat, p.lon)))))) return;
    const msg = { type: 'vigie/card/towns', at: old.slice(0, TOWNS_PER_ASK).map(([, cell]) => cell) };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._askingMine = true;
    let answer = null;
    try { answer = await this._hass.callWS(msg); } catch (err) {
      if (['unknown_command', 'not_found'].includes(err?.code)) this._townsOff = true;
    } finally { this._askingMine = false; }
    const at = Date.now();
    if (answer && Array.isArray(answer.towns)) {
      keepTowns(key, answer.towns, at);
      const missing = answer.towns.some((t) => !t?.weather);
      this._mineNextAt = at + 1000 * (missing && num(answer.retry_s) ? clamp(answer.retry_s, 5, 900) : missing ? 30 : TOWN_FRESH_MS / 1000);
      if (typeof answer.attribution === 'string') this._townsAttr = answer.attribution;
    } else this._mineNextAt = at + 60 * 1000;
    this._mineFailed = !answer;
    if (this._mineAgain) { this._mineAgain = false; this._fetchMine(); }
    this._mapMineLayout();
    this._renderSoon();
  }
  // A double click, a long press or a right click on the map: the weather of that point, in its sheet.
  _mapPick(lngLat) {
    if (!lngLat || !num(lngLat.lat) || !num(lngLat.lng) || this._savedOff) return; // an integration without the places: the map as before
    const now = Date.now();
    if (now - (this._pickAt || 0) < PICK_QUIET_MS) return; // the long press and the browser's menu of the same touch
    this._pickAt = now;
    let lon = lngLat.lng;
    while (lon > 180) lon -= 360;
    while (lon < -180) lon += 360;
    const point = { lat: Math.round(lngLat.lat * 1e4) / 1e4, lon: Math.round(lon * 1e4) / 1e4 };
    try { localStorage.setItem(PICK_HINT_KEY, '1'); } catch (err) { /* the hint comes back at the next visit */ }
    this._naming = null; this._removing = null; this._placesOpen = false;
    this._mapSelect('point', `${point.lat},${point.lon}`, { point });
    this._fetchMine();
  }
  // The card shown for a place (a place kept, a point picked), or for the place of Home Assistant again (`null`). "All its
  // weather" opens its home page; the menu of the head keeps the page shown when the place has it.
  _showAt(place, home = false) {
    this._touched = Date.now();
    this._atMenuOpen = false;
    const at = place && num(place.lat) && num(place.lon) ? { id: place.id || null, name: place.name, lat: place.lat, lon: place.lon, icon: place.icon || 'pin' } : null;
    this._at = at;
    this._atKey = at ? atKey(this._config, at) : null;
    this._atData = at ? lastAnswer(this._atKey) : null;
    this._atError = null;
    if (home) { this._page = this._startPage() === 'map' ? 'home' : this._startPage() || 'home'; if (this._page === 'place') this._placeView = this._startTab(); }
    this._render();
    if (at) this._fetchAt();
  }
  async _fetchAt() {
    const at = this._at;
    if (!this._hass || !this._config || !at || this._askingAt) return;
    const key = this._atKey, msg = { type: 'vigie/card/data_at', lat: at.lat, lon: at.lon };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._askingAt = true;
    try {
      const data = await this._hass.callWS(msg);
      keepAnswer(key, data);
      if (key === this._atKey) { this._atData = data; this._atError = null; }
    } catch (err) {
      if (key === this._atKey) this._atError = err?.code || 'error';
    } finally {
      this._askingAt = false;
    }
    if (this._at && this._atKey !== key) { this._fetchAt(); return; } // another place was chosen meanwhile
    this._renderSoon();
  }
  // The pins of the places kept (their icon, their name and their temperature), the place of Home Assistant in grey, and the
  // point picked; given to the towns and to MapLibre as obstacles, like the spots' pins.
  _mapMineLayout() {
    const map = this._gl, box = this._mapBox?.querySelector('.carte-mine'), c = this._mapC;
    if (!map || !box || !c) return;
    const W = box.clientWidth, H = box.clientHeight, key = this._mapKey(), sel = this._mapSel;
    const items = [];
    const home = this._data?.point?.coordinates;
    if (num(home?.lat) && num(home?.lon)) items.push({ id: HOME_ID, name: this._config?.name || placeName(this._data?.title), lat: home.lat, lon: home.lon, home: true, temp: pointTemp(this._data?.point) });
    for (const p of savedOf(this._saved)) items.push({ ...p, temp: pointTemp(townsKept.get(`${key}|${cellKey(townCell(p.lat, p.lon))}`)?.weather) });
    const pick = sel?.kind === 'point' ? sel.point : null;
    // The pins of the spots are laid first: a place's name gives way to them (its mark stays), and the mark of the home, only
    // a landmark, is left out where it would cover one.
    const taken = [...(this._pinBoxes || [])], boxes = [], room = [];
    const hits = (b) => taken.some((q) => !(b[2] + 3 < q[0] || b[0] > q[2] + 3 || b[3] + 2 < q[1] || b[1] > q[3] + 2));
    let html = '';
    if (W && H) {
      for (const it of items) {
        const p = map.project([it.lon, it.lat]);
        if (p.x < -20 || p.y < -20 || p.x > W + 20 || p.y > H + 20) continue;
        if (it.home && hits([p.x - 13, p.y - 13, p.x + 13, p.y + 13])) continue;
        const on = sel?.kind === 'mine' && sel.id === it.id;
        const text = `<span class="mnom">${esc(it.name)}</span>${num(it.temp) ? `<b style="color:${tempColour(c.P, it.temp)}">${c.fmt(it.temp)}°</b>` : ''}`;
        // Its name on the right of its mark, or on the left near the right edge; cut (its temperature kept) where the map ends,
        // and left out where it would cover a spot or another place (its mark stays; a place chosen keeps its name).
        const full = Math.round(30 + Math.min(it.name.length, 24) * 8 + (num(it.temp) ? 34 : 0)), least = Math.min(full, 96);
        const sides = [[false, Math.min(full, W - 4 - (p.x - 13))], [true, Math.min(full, p.x + 13 - 4)]].filter(([, w]) => w >= least)
          .sort((a, b) => (b[1] === full) - (a[1] === full));
        const boxOf = ([flip, w]) => (flip ? [p.x + 13 - w, p.y - 13, p.x + 13, p.y + 13] : [p.x - 13, p.y - 13, p.x - 13 + w, p.y + 13]);
        const side = sides.find((sd) => !hits(boxOf(sd))) || (on ? sides[0] : null);
        const box2 = side ? boxOf(side) : [p.x - 13, p.y - 13, p.x + 13, p.y + 13], flip = !!side?.[0];
        taken.push(box2); boxes.push(box2);
        room.push([it, Math.round(box2[2] - box2[0]), 26, flip ? 'right' : 'left', [flip ? 13 : -13, 0]]);
        const g = it.home ? 'accueil' : savedIcon(it);
        const at = flip ? `right:${Math.round(W - p.x - 13)}px` : `left:${Math.round(p.x - 13)}px`;
        html += `<button class="vigie-mine${it.home ? ' maison' : ''}${on ? ' selected' : ''}${flip ? ' gauche' : ''}" ${it.home ? 'tabindex="-1" aria-hidden="true"' : `data-mine="${esc(it.id)}" aria-label="${esc(it.name)}"`}` +
          ` style="${at};top:${Math.round(p.y - 13)}px${side ? `;max-width:${Math.round(side[1])}px` : ''}"><span class="mi">${glyph(g, 15, it.home ? 'var(--s-muted)' : c.P.sur, 2.2)}</span>` +
          `${side ? `<span class="mn">${text}</span>` : ''}</button>`;
      }
      if (pick) {
        const p = map.project([pick.lon, pick.lat]);
        html += `<span class="vigie-pick" style="left:${Math.round(p.x)}px;top:${Math.round(p.y)}px">${glyph('repere', 30, c.P.accent, 2.4)}</span>`;
        const b = [p.x - 15, p.y - 30, p.x + 15, p.y + 2];
        boxes.push(b);
        room.push([pick, 30, 32, 'bottom', [0, 2]]);
      }
    }
    this._mineBoxes = boxes;
    this._mineRoom = room;
    box.innerHTML = html;
  }

  // ---- the Map page
  _mapKey() { return `m|${this._config?.entry_id || ''}`; }
  _mapActNow() { return 'surf'; } // the spots' points by their surf verdict: the page has no chips of activities any more, their sheets have them all
  // The spots and their verdicts, asked when the page is shown, again every REFRESH_MS while it is (the integration keeps them
  // 30 minutes for every screen); the last answer is kept, so the page draws at once.
  async _fetchMap() {
    if (!this._hass || !this._config || this._askingMap) return;
    const key = this._mapKey();
    if (key !== this._mapFor) { this._mapFor = key; this._mapData = lastAnswer(key); this._mapError = null; this._mapSel = null; }
    const msg = { type: 'vigie/card/map' };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    const gone = () => ['unknown_command', 'not_found'].includes(this._mapError), wasGone = gone();
    this._askingMap = true;
    try {
      const data = await this._hass.callWS(msg);
      keepAnswer(key, data);
      if (key === this._mapFor) { this._mapData = data; this._mapError = null; }
    } catch (err) {
      if (key === this._mapFor) this._mapError = err?.code || 'error';
    } finally {
      this._askingMap = false;
      this._mapAt = Date.now();
    }
    if (this._mapKey() !== key) { this._fetchMap(); return; } // another entry was chosen meanwhile
    this._mapDraw();
    // The spots are shown by the Map page and name the beaches of the Sea page; elsewhere (asked ahead from the home page) the
    // answer changes the page only when it says the integration has no map: the tab of the Map page goes.
    if (this._page === 'map' || BEACH_PAGES.includes(this._page) || gone() !== wasGone) this._renderSoon();
  }
  // The places of the coast, asked once for every card of the page (the integration reads them once a day).
  async _fetchPlaces() {
    const key = this._mapKey(), kept = placesKept.get(key);
    if (kept && Date.now() - kept.at < MAP_PLACES_MS) { if (this._places !== kept) { this._places = kept; this._mapDraw(); } return; }
    if (!this._hass || this._askingPlaces) return;
    const msg = { type: 'vigie/card/places' };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._askingPlaces = true;
    let answer = null;
    try { answer = await this._hass.callWS(msg); } catch (err) { answer = null; } finally { this._askingPlaces = false; }
    // An instance without the route, or a failure: no places, asked again after the same time (the spots are drawn all the same).
    const { places, ...about } = answer && typeof answer === 'object' ? answer : {};
    const got = { at: Date.now(), about: answer ? about : null, list: placesOf(answer) };
    placesKept.set(key, got);
    // Only the Map page shows them (asked ahead while another page is shown, they change nothing there).
    if (this._mapKey() === key) { this._places = got; this._mapDraw(); if (this._page === 'map') this._renderSoon(); }
  }
  // The Map page made ready while another page is shown: once the card has drawn its data, when the browser has nothing else
  // to do, MapLibre is loaded and the spots and the places are asked, so the page opens on them. The map itself (its WebGL
  // context, the background's style and tiles) is made only when the page opens. Once for each card on the screen.
  _mapWarm() {
    if (this._mapWarmed || !this._hass || !this._data || !this.isConnected || this._page === 'map') return;
    if (!(this._visible || this._config?._pages || []).includes('map')) return;
    this._mapWarmed = true;
    const go = () => {
      if (!this.isConnected || this._page === 'map' || !hasWebgl2()) { this._mapWarmed = false; return; }
      loadMapLib().catch(() => null); // a failure is said when the page opens, which asks again
      if (!this._mapData || Date.now() - (this._mapAt || 0) > REFRESH_MS) this._fetchMap();
      this._fetchPlaces();
    };
    if (typeof requestIdleCallback === 'function') requestIdleCallback(go, { timeout: 8000 });
    else setTimeout(go, 1500); // Safari has no idle callback
  }
  _mapSpot(id) { return Array.isArray(this._mapData?.spots) ? this._mapData.spots.find((s) => s && s.id === id) || null : null; }

  // The map itself: one element kept across the drawings of the card (the page is drawn again with `innerHTML`, the map moves
  // into the new page), its pins drawn over it as buttons.
  _mapMount(zone, c) {
    if (!zone) return;
    this._mapC = c;
    if (c.mapState === 'nogl') return;
    if (!this._mapBox) {
      const box = (this._mapBox = document.createElement('div'));
      box.className = 'carte-box';
      box.innerHTML = '<div class="carte-gl"></div><div class="carte-towns"></div><div class="carte-pins"></div><div class="carte-mine"></div><div class="carte-wind"></div>';
      box.addEventListener('click', (ev) => {
        const badge = ev.target.closest('[data-wind]'), w = badge ? (this._windShown || []).find((x) => x.id === badge.dataset.wind) : null;
        if (w) { ev.stopPropagation(); this._mapSelect('wind', w.id, { wind: w }); return; }
        const pin = ev.target.closest('[data-pin]');
        if (pin) { ev.stopPropagation(); this._mapSelect('spot', pin.dataset.pin); return; }
        const mine = ev.target.closest('[data-mine]');
        if (mine) { ev.stopPropagation(); this._naming = null; this._removing = null; this._mapSelect('mine', mine.dataset.mine); this._fetchMine(); return; }
        const pill = ev.target.closest('[data-town]'), t = pill ? (this._pills || []).find((x) => x.id === pill.dataset.town) : null;
        if (t) {
          ev.stopPropagation();
          this._mapSelect('town', t.id, { town: { name: t.name, lat: t.lat, lon: t.lon, ...(t.kind ? { kind: t.kind } : {}) } });
          this._fetchTownSheet(t);
          if (t.kind) this._fetchPlaceSheet(t);
        }
      });
    }
    zone.prepend(this._mapBox); // under the sheet and the words
    const S = MAP_COLOURS[c.dark ? 'dark' : 'light'];
    this._mapBox.style.cssText = `--s-ink:${S.ink};--s-muted:${S.muted};--s-line:${S.line};--s-surface:${S.surface};--s-accent:${S.accent}`;
    this._mapBox.classList.toggle('off', !!c.mapState); // loading or failed: its words alone, no pin over an empty map
    const retry = this._glRetry;
    this._glRetry = false;
    if (retry && this._glError) this._glError = false; // MapLibre that did not load, asked again when the page opens again
    if (this._gl) {
      if (retry && this._glStyleError && !this._glReady) { this._glStyleError = false; this._mapSetStyle(); }
      this._gl.resize();
      const look = `${c.dark ? 'dark' : 'light'}|${c.lang}`;
      if (look !== this._glLook) { this._glLook = look; this._glTheme = c.dark ? 'dark' : 'light'; this._drawn = null; this._mapSetStyle(); }
      this._mapDraw();
      this._mapPinsLayout();
      this._mapMineLayout();
      return;
    }
    if (this._glLoading || this._glError) return;
    this._glLoading = true;
    if (!this.shadowRoot.getElementById('carte-css')) {
      const link = document.createElement('link');
      link.id = 'carte-css'; link.rel = 'stylesheet'; link.href = MAP_CSS;
      this.shadowRoot.appendChild(link);
    }
    // The background's style asked with MapLibre's code. The theme is the one of the moment the map is made, not when it was
    // asked: the card draws its last answer before Home Assistant gives its dark mode (seen on 2026-11-28: a light background in
    // a dark card); its style is then asked again, or found asked already.
    const themeNow = () => (this._dark ? 'dark' : 'light');
    Promise.all([loadMapLib(), this._mapData ? null : this._fetchMap(), this._mapStyle(themeNow())]).then(([ml]) => {
      const theme = themeNow();
      return this._mapStyle(theme).then((style) => [ml, theme, style]);
    }).then(([ml, theme, style]) => {
      if (!this._mapBox) return; // dropped meanwhile
      if (!radarProtocolAdded && typeof ml.addProtocol === 'function') { ml.addProtocol(RADAR_PROTOCOL, radarTileFetch); radarProtocolAdded = true; }
      if (!basemapProtocolAdded && typeof ml.addProtocol === 'function') { ml.addProtocol(BASEMAP_PROTOCOL, basemapTileFetch); basemapProtocolAdded = true; }
      this._glTheme = theme;
      this._glLook = `${this._glTheme}|${this._lang}`;
      const map = (this._gl = new ml.Map({
        container: this._mapBox.querySelector('.carte-gl'),
        style,
        ...this._mapView(),
        attributionControl: { compact: true },
        // One finger moves the dashboard, two move the map (the card is on a page that scrolls); Ctrl and the wheel zoom.
        cooperativeGestures: true,
        dragRotate: false, pitchWithRotate: false, touchPitch: false,
        doubleClickZoom: false, // a double click picks a point (its weather, a place to keep): the zoom is on + and \u2212, two fingers, Ctrl and the wheel
        keyboard: false, // the arrows change the pages of the card
        locale: this._lang === 'fr' ? MAP_LOCALE_FR : {},
      }));
      map.touchZoomRotate.disableRotation();
      map.addControl(new ml.NavigationControl({ showCompass: false }), 'top-right');
      map.on('style.load', () => { this._mapLocalize(); this._drawn = null; this._mapLayers(); this._radarIds = new Map(); this._radarLayers(this._radarState); });
      map.on('load', () => {
        // The credit folded on its "i": unfolded, it covers the bottom of a small map (seen at 339 px).
        this._mapBox?.querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show');
        this._glReady = true;
        this._glStyleError = false;
        this._render();
      });
      map.on('move', () => { this._mapPinsLayout(); this._mapMineLayout(); this._mapTownsMove(); this._mapWindMove(); });
      map.on('moveend', () => { this._mapThin(); this._mapPinsLayout(); this._mapMineLayout(); this._mapWindLayout(); this._mapTownsLayout(); this._flowSync(); this._windSync(); this._radarSync(); });
      this._radarListen(map);
      // The towns once the map rests with its tiles (a gesture's end, a tile come late): read from the tiles, not from the names.
      map.on('idle', () => this._mapTowns());
      map.on('click', (e) => this._mapClick(e));
      // A point picked: a double click, a right click (and the long press of Android, which the browser gives as one), or a
      // finger held still on the map (iOS gives no right click).
      map.on('dblclick', (e) => { e.preventDefault?.(); this._mapPick(e.lngLat); });
      map.on('contextmenu', (e) => { e.originalEvent?.preventDefault?.(); this._mapPick(e.lngLat); });
      const unpress = () => { clearTimeout(this._press?.timer); this._press = null; };
      map.on('touchstart', (e) => {
        unpress();
        if ((e.points || []).length !== 1) return;
        const at = e.lngLat, from = e.point;
        this._press = { from, timer: setTimeout(() => { this._press = null; this._mapPick(at); }, PICK_PRESS_MS) };
      });
      map.on('touchmove', (e) => { const p = this._press; if (p && ((e.points || []).length !== 1 || Math.hypot(e.point.x - p.from.x, e.point.y - p.from.y) > PICK_MOVE_PX)) unpress(); });
      map.on('touchend', unpress);
      map.on('touchcancel', unpress);
      // A background that cannot be read before the map is drawn (a screen without the Internet): said, and asked again when
      // the page opens again; a tile missing later is only written to the console.
      map.on('error', (e) => {
        console.warn('Vigie card map:', e?.error?.message || e?.error || e);
        if (!this._glReady && !this._glStyleError) { this._glStyleError = true; this._render(); }
      });
    }).catch((err) => {
      console.error('Vigie card map:', err);
      this._glError = true;
      this._render();
    }).finally(() => { this._glLoading = false; });
  }
  // The background's style of a theme: the website's with Vigie's own tiles (`vigie/card/basemap`), asked once for the page and
  // waited for BASEMAP_WAIT_MS at most, else OpenFreeMap's. An integration or an instance without it answers null: OpenFreeMap's.
  _mapStyle(theme) {
    if (!this._hass?.callWS) return Promise.resolve(MAP_STYLE_URL[theme]);
    const key = `${this._config?.entry_id || ''}|${theme}`;
    let asked = basemapStyles.get(key);
    if (!asked) {
      const msg = { type: 'vigie/card/basemap', theme };
      if (this._config?.entry_id) msg.entry_id = this._config.entry_id;
      // A failure or no style is not kept: asked again when the map is made again (the integration keeps the style an hour).
      asked = this._hass.callWS(msg).then((answer) => (answer?.style && typeof answer.style === 'object' ? answer.style : null), () => null)
        .then((style) => { if (!style) basemapStyles.delete(key); return style; });
      basemapStyles.set(key, asked);
    }
    const late = new Promise((resolve) => { setTimeout(() => resolve(null), BASEMAP_WAIT_MS); });
    return Promise.race([asked, late]).then((style) => style || MAP_STYLE_URL[theme]);
  }
  // The background of the theme now, once its style is known (a change of theme, a background asked again).
  _mapSetStyle() {
    const theme = this._glTheme;
    this._mapStyle(theme).then((style) => { if (this._gl && this._glTheme === theme) this._gl.setStyle(style, { diff: false }); });
  }
  // Where the map opens: on the beaches kept, or on the place, or on France.
  _mapView() {
    const kept = keptOf(this._config).map((id) => this._mapSpot(id)).filter(Boolean).map((s) => [s.lon, s.lat]);
    const co = this._data?.point?.coordinates;
    const pts = kept.length ? kept : num(co?.lon) && num(co?.lat) ? [[co.lon, co.lat]] : [];
    if (pts.length === 1) return { center: pts[0], zoom: 9.6 };
    if (!pts.length) return { center: [-2.2, 46.6], zoom: 4.6 };
    const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
    return { bounds: [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], fitBoundsOptions: { padding: 56, maxZoom: 10.5 } };
  }
  // The names of the background in French where the tiles have them, as on the website (vigie-web `localizedTextField`).
  _mapLocalize() {
    const map = this._gl;
    if (!map || this._lang !== 'fr') return;
    for (const layer of map.getStyle()?.layers || []) {
      if (layer.type !== 'symbol') continue;
      const field = map.getLayoutProperty(layer.id, 'text-field');
      if (field == null || !JSON.stringify(field).includes('"name_en"')) continue;
      map.setLayoutProperty(layer.id, 'text-field', ['coalesce', ['get', 'name:fr'], field]);
    }
  }
  _mapFeatures() {
    const act = this._mapActNow(), spots = Array.isArray(this._mapData?.spots) ? this._mapData.spots.filter((s) => s && num(s.lat) && num(s.lon)) : [];
    const ids = new Set(spots.map((s) => s.id));
    const point = (lon, lat, properties) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties });
    return {
      spots: { type: 'FeatureCollection', features: spots.map((s) => point(s.lon, s.lat, { id: s.id, name: s.name || '', q: mapBand(s, act) })) },
      places: { type: 'FeatureCollection', features: (this._places?.list || []).filter((p) => !ids.has(p.id)).map((p) => point(p.lon, p.lat, { id: p.id, t: p.type, name: p.name || '' })) },
    };
  }
  _mapLayers() {
    const map = this._gl;
    if (!map || map.getSource('spots')) return;
    const S = MAP_COLOURS[this._glTheme || 'dark'], { spots, places } = this._mapFeatures();
    map.addSource('places', { type: 'geojson', data: places });
    map.addSource('spots', { type: 'geojson', data: spots });
    map.addLayer({ id: 'bath-dot', type: 'circle', source: 'places', minzoom: 8.5, filter: ['==', ['get', 't'], 'bathing'],
      paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 2.5, 13, 5], 'circle-color': S.bath, 'circle-opacity': 0.85, 'circle-stroke-color': S.surface, 'circle-stroke-width': 1 } });
    map.addLayer({ id: 'place-dot', type: 'circle', source: 'places', minzoom: 10.5, filter: ['!=', ['get', 't'], 'bathing'],
      paint: { 'circle-radius': 3, 'circle-color': S.muted, 'circle-stroke-color': S.surface, 'circle-stroke-width': 1 } });
    map.addLayer({ id: 'spot-dot', type: 'circle', source: 'spots',
      paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 5, 8, 7, 12, 10],
        'circle-color': ['match', ['get', 'q'], 0, S.q[0], 1, S.q[1], 2, S.q[2], 3, S.q[3], S.surface],
        'circle-stroke-color': S.ink, 'circle-stroke-width': 1, 'circle-stroke-opacity': 0.55 } });
    // A name goes below its point, else above, right or left of it, where neither a pin nor another name is; else it is not
    // shown (the sheet says it).
    const name = (size, offset) => ({ 'text-field': ['get', 'name'], 'text-font': ['Noto Sans Regular'], 'text-size': size,
      'text-variable-anchor': ['top', 'bottom', 'left', 'right'], 'text-radial-offset': offset, 'text-justify': 'auto', 'text-padding': 1,
      'text-optional': true });
    map.addLayer({ id: 'spot-label', type: 'symbol', source: 'spots', minzoom: 8, layout: name(12, 0.9),
      paint: { 'text-color': S.ink, 'text-halo-color': S.surface, 'text-halo-width': 1.5 } });
    map.addLayer({ id: 'bath-label', type: 'symbol', source: 'places', minzoom: 11.5, filter: ['==', ['get', 't'], 'bathing'], layout: name(11, 0.7),
      paint: { 'text-color': S.muted, 'text-halo-color': S.surface, 'text-halo-width': 1.5 } });
    // The room of the pins and of the stars (HTML over the map): invisible icons of their size, on top, so that MapLibre
    // places no name under them (the names of the spots and of the background alike).
    map.addSource('pins', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
    map.addLayer({ id: 'pin-room', type: 'symbol', source: 'pins',
      layout: { 'icon-image': ['get', 'img'], 'icon-anchor': ['get', 'anchor'], 'icon-offset': ['get', 'off'], 'icon-allow-overlap': true, 'icon-ignore-placement': false },
      paint: { 'icon-opacity': 0 } });
    this._roomKey = null;
    this._thinKey = null;
    this._townsKey = null; // a new style: the towns read again from its tiles
    this._pillKey = null;
    this._placeSource = undefined;
    this._mapThin();
    this._drawn = this._mapDrawKey();
    this._mapPinsLayout();
  }
  _mapDrawKey() { return `${this._mapActNow()}|${this._mapAt || 0}|${this._places?.at || 0}`; }
  // The spots and the places given to the map again, only when they or the activity changed.
  _mapDraw() {
    const map = this._gl;
    if (!map || !map.getSource('spots')) return;
    const key = this._mapDrawKey();
    if (key !== this._drawn) {
      this._drawn = key;
      const { spots, places } = this._mapFeatures();
      map.getSource('spots').setData(spots);
      map.getSource('places').setData(places);
    }
    this._mapThin();
    this._mapPinsLayout();
    this._mapTownsLayout();
  }
  // The spots shown: one in each zone of MAP_GAP px at this zoom, the spot of the sheet and the kept beaches always, then the
  // best verdicts of the activity; the others, and their names, appear closer in. Worked out again when a gesture ends, not at
  // each of its frames; the map is given a new filter only when the spots shown changed.
  _mapThin() {
    const map = this._gl;
    if (!map || !map.getLayer('spot-dot')) return;
    const act = this._mapActNow(), kept = keptOf(this._config), sel = this._mapSel?.kind === 'spot' ? this._mapSel.id : null;
    const spots = Array.isArray(this._mapData?.spots) ? this._mapData.spots.filter((s) => s && num(s.lat) && num(s.lon)) : [];
    const first = (s) => (s.id === sel ? 2 : kept.includes(s.id) ? 1 : 0);
    const shown = [];
    for (const s of [...spots].sort((a, b) => first(b) - first(a) || mapBand(b, act) - mapBand(a, act))) {
      const p = map.project([s.lon, s.lat]);
      if (first(s) || !shown.some((q) => Math.hypot(q.x - p.x, q.y - p.y) < MAP_GAP)) shown.push({ id: s.id, x: p.x, y: p.y });
    }
    this._shown = new Set(shown.map((q) => q.id));
    const ids = [...this._shown].sort(), key = ids.join('|');
    if (key === this._thinKey) return;
    this._thinKey = key;
    const filter = ['in', ['get', 'id'], ['literal', ids]];
    map.setFilter('spot-dot', filter);
    map.setFilter('spot-label', filter);
  }
  // The pins: the figure of the hour of the spots shown in view, the best verdicts first, never over one another; a star on the
  // beaches kept.
  _mapPinsLayout() {
    const map = this._gl, box = this._mapBox?.querySelector('.carte-pins'), c = this._mapC;
    if (!map || !box || !c) return;
    const spots = Array.isArray(this._mapData?.spots) ? this._mapData.spots.filter((s) => s && num(s.lat) && num(s.lon)) : [];
    const W = box.clientWidth, H = box.clientHeight, act = this._mapActNow(), S = MAP_COLOURS[this._glTheme || 'dark'];
    const kept = keptOf(this._config), sel = this._mapSel?.kind === 'spot' ? this._mapSel.id : null;
    let html = '';
    const room = []; // [spot, width, height, anchor, offset] of each pin and star drawn
    if (W && H && map.getZoom() >= 8) {
      const taken = [];
      const order = [...spots].sort((a, b) => (b.id === sel) - (a.id === sel) || kept.includes(b.id) - kept.includes(a.id) || mapBand(b, act) - mapBand(a, act));
      for (const s of order) {
        if (taken.length >= MAP_PINS) break;
        if (this._shown && !this._shown.has(s.id)) continue; // its dot is left out at this zoom
        const p = map.project([s.lon, s.lat]);
        if (p.x < 0 || p.y < 0 || p.x > W || p.y > H) continue;
        const text = mapPinText(c, s, act) || s.name || '';
        const n = s.now || {}, wind = (act === 'kite' || act === 'boat') && num(n.wind_from_deg), tide = MAP_TIDE[n.tide_trend]; // the arrow of the tide on every pin, as on the website
        const w = Math.round(26 + Math.min(text.length, 22) * 7.2 + (wind ? 16 : 0) + (tide ? 14 : 0));
        const r = { x0: p.x - 9 - w, x1: p.x - 9, y0: p.y - 13, y1: p.y + 13 };
        let right = true;
        if (r.x0 < 4) { r.x0 = p.x + 9; r.x1 = p.x + 9 + w; right = false; }
        if (r.x1 > W - 4 || r.y0 < 2 || r.y1 > H - 2 - (this._mapFoot || 0) || (r.x0 < 50 && r.y0 < 50)) continue; // nor under the layers' button or the bar of moments
        if (taken.some((q) => !(r.x1 + 4 < q.x0 || r.x0 > q.x1 + 4 || r.y1 + 3 < q.y0 || r.y0 > q.y1 + 3))) continue;
        taken.push(r);
        room.push([s, w, 26, right ? 'right' : 'left', [right ? -9 : 9, 0]]);
        const band = mapBand(s, act);
        const dot = `<span class="pd${band < 0 ? ' none' : ''}"${band < 0 ? '' : ` style="background:${S.q[band]}"`}></span>`;
        const arrowSvg = wind ? `<svg class="pi" viewBox="0 0 16 16" style="transform:rotate(${Math.round(n.wind_from_deg + 180)}deg)">${MAP_ARROW}</svg>` : '';
        const tideSvg = tide ? `<svg class="pi ptd" viewBox="0 0 16 16">${tide}</svg>` : '';
        const at = right ? `right:${Math.round(W - r.x1)}px` : `left:${Math.round(r.x0)}px`;
        html += `<button class="vigie-pin${s.id === sel ? ' selected' : ''}" data-pin="${esc(s.id)}" aria-label="${esc(s.name || s.id)}" style="${at};top:${Math.round(r.y0)}px">${dot}<span class="pt">${esc(text)}</span>${arrowSvg}${tideSvg}</button>`;
      }
    }
    for (const id of kept) {
      const s = spots.find((x) => x.id === id);
      if (!s) continue;
      const p = map.project([s.lon, s.lat]);
      if (p.x < -10 || p.y < -10 || p.x > W + 10 || p.y > H + 10) continue;
      html += `<span class="fav" style="left:${Math.round(p.x + 3)}px;top:${Math.round(p.y - 24)}px">${star(true, 17, c.P.jaune, c.P.t2)}</span>`;
      room.push([s, 14, 10, 'bottom-left', [4, -13]]); // the top of the star: the name of its beach fits below it, at the level of its point
    }
    box.innerHTML = html;
    this._pinRoom = room;
    this._pinBoxes = room.map(([s, w, h, anchor, off]) => {
      const p = map.project([s.lon, s.lat]), x = p.x + off[0], y = p.y + off[1];
      return anchor === 'right' ? [x - w, y - h / 2, x, y + h / 2] : anchor === 'left' ? [x, y - h / 2, x + w, y + h / 2] : [x, y - h, x + w, y];
    });
    this._mapRoom([...room, ...(this._mineRoom || []), ...(this._windRoom || []), ...(this._townRoom || [])]);
  }
  // The pins and stars given to MapLibre as obstacles, only when they changed (a move redraws them, rarely changes them).
  _mapRoom(room) {
    const map = this._gl, source = map?.getSource('pins');
    if (!source) return;
    const features = room.map(([s, w, h, anchor, off]) => {
      const width = Math.ceil(w / 8) * 8, img = `vigie-room-${width}x${h}`; // a few sizes, each made once
      if (!map.hasImage(img)) map.addImage(img, { width, height: h, data: new Uint8Array(width * h * 4) });
      return { type: 'Feature', geometry: { type: 'Point', coordinates: [s.lon, s.lat] }, properties: { img, anchor, off } };
    });
    const key = JSON.stringify(features.map((f) => [f.geometry.coordinates, f.properties.img, f.properties.anchor]));
    if (key === this._roomKey) return;
    this._roomKey = key;
    source.setData({ type: 'FeatureCollection', features });
  }
  // A touch on the map: the spot or the place under it (10 px around, for a finger), or none, which closes the sheet.
  _mapClick(e) {
    if (Date.now() - (this._pickAt || 0) < PICK_QUIET_MS) return; // the end of the touch that picked a point
    if (this._mapMenu) { this._mapMenu = false; this._render(); return; } // a touch beside the menu of the layers closes it
    if (this._placesOpen && !this._mapSel) { this._placesOpen = false; this._render(); return; }
    const map = this._gl, p = e.point, layers = MAP_LAYERS.filter((l) => map.getLayer(l));
    const f = layers.length ? map.queryRenderedFeatures([[p.x - 10, p.y - 10], [p.x + 10, p.y + 10]], { layers })[0] : null;
    if (!f) { if (this._mapSel) this._mapSelect(null); return; }
    this._mapSelect(f.layer.id === 'spot-dot' ? 'spot' : 'place', f.properties?.id);
  }
  _mapSelect(kind, id, more = null) {
    this._touched = Date.now();
    this._keepError = null;
    this._mapMenu = false;
    this._mapSel = kind && id ? { kind, id, ...more } : null;
    if (kind !== 'point' && kind !== 'mine') { this._naming = null; this._removing = null; }
    if (kind) this._placesOpen = false;
    this._savedError = null;
    this._pillKey = null; // the pill of the sheet is drawn chosen
    this._windKey = null;
    this._mapPanned = null;
    this._render();
  }
  // The point of the sheet kept in view above it.
  _mapKeepInView(root) {
    const sel = this._mapSel, map = this._gl, sheet = root.querySelector('.fiche'), zone = root.querySelector('.carte-zone');
    // Looked at again when the sheet changes its height (a point's weather read, the form of its name), never twice for one.
    if (!sel || !map || !sheet || !zone || this._mapPanned === `${sel.id}|${sheet.offsetHeight}`) return;
    this._mapPanned = `${sel.id}|${sheet.offsetHeight}`;
    const at = sel.kind === 'spot' ? this._mapSpot(sel.id) : sel.kind === 'town' ? sel.town : sel.kind === 'wind' ? sel.wind : sel.kind === 'point' ? sel.point
      : sel.kind === 'mine' ? savedOf(this._saved).find((x) => x.id === sel.id) : (this._places?.list || []).find((x) => x.id === sel.id);
    if (!at) return;
    const p = map.project([at.lon, at.lat]), free = zone.clientHeight - sheet.offsetHeight - 8;
    if (free > 60 && (p.y > free - 16 || p.y < 16)) map.panBy([0, Math.round(p.y - free / 2)], { duration: 200 });
  }
  // "Sea page" in a sheet: the Sea page of that spot, in a tab of its own when it is not kept (an empty star, until another page).
  _mapOpenSea(id) {
    if (!id) return;
    this._touched = Date.now();
    this._temp = keptOf(this._config).includes(id) ? null : id;
    this._config = { ...this._config, _temp: this._temp };
    this._beachIdx = Math.max(0, beachesOf(this._config).indexOf(id));
    this._seaTab = 'plage'; this._seaTime = null; this._seaProfile = null;
    this._page = 'sea';
    this._fetchBeach();
    this._render();
  }
  // A card left for a while (another dashboard) gives back its map, a WebGL context of the few a page has.
  _mapDrop() {
    try { this._gl?.remove(); } catch (err) { /* already gone */ }
    this._gl = null; this._glReady = false; this._mapBox = null; this._drawn = null; this._shown = null;
    this._towns = []; this._pills = []; this._townsKey = null; this._pillKey = null; this._townRoom = []; this._pinRoom = []; this._pinBoxes = [];
    this._mineRoom = []; this._mineBoxes = []; clearTimeout(this._press?.timer); this._press = null;
    this._flowEngine?.destroy(); this._flowEngine = null; this._windShown = []; this._windBoxes = []; this._windRoom = []; this._windKey = null;
    this._radarStop(); this._radarIds = null; this._radarMoved = false; this._radarMoves = (this._radarMoves || 0) + 1;
  }

  // ---- the weather of the towns
  // The layers shown: the ones chosen on this screen, else the towns alone.
  _mapLayersOn() {
    if (!this._mapOn) {
      let saved = null;
      try { saved = JSON.parse(localStorage.getItem(MAP_LAYERS_KEY) || 'null'); } catch (err) { saved = null; }
      this._mapOn = { ...MAP_LAYERS_ON };
      for (const id of MAP_LAYER_IDS) if (typeof saved?.[id] === 'boolean') this._mapOn[id] = saved[id];
    }
    return this._mapOn;
  }
  _mapToggle(id) {
    if (!MAP_LAYER_IDS.includes(id)) return;
    const on = this._mapLayersOn();
    on[id] = !on[id];
    try { localStorage.setItem(MAP_LAYERS_KEY, JSON.stringify(on)); } catch (err) { /* a browser that keeps nothing: for this visit */ }
    this._touched = Date.now();
    if (id === 'towns') { this._townsKey = null; if (!on.towns && this._mapSel?.kind === 'town') this._mapSel = null; this._mapTowns(); }
    if (id === 'wind' && !on.wind && this._mapSel?.kind === 'wind') this._mapSel = null;
    if (id === 'radar') this._radarSync();
    if (id === 'flow' || id === 'wind') { this._flowSync(); this._windSync(); this._windKey = null; this._mapWindLayout(); this._mapTownsLayout(); }
    this._render();
  }
  // The towns the background names in view at this zoom, the most important first (the capital, the cities, the towns, the
  // villages), none whose pill would touch another's (vigie-web `TownMarkers.inView`); their weather asked when one is new.
  _mapTowns() {
    const map = this._gl, box = this._mapBox?.querySelector('.carte-towns');
    if (!map || !box) return;
    const W = box.clientWidth, H = box.clientHeight, zoom = map.getZoom(), seen = new Map();
    // The source of the background's places, read once a style (`getStyle` copies the whole style).
    if (this._placeSource === undefined) this._placeSource = (map.getStyle()?.layers || []).find((l) => l.type === 'symbol' && l['source-layer'] === 'place')?.source || null;
    const on = this._mapLayersOn().towns && !this._townsOff, source = on ? this._placeSource : null;
    if (source && W && H) {
      for (const f of map.querySourceFeatures(source, { sourceLayer: 'place' })) {
        const p = f.properties || {}, cls = String(p.class);
        if (!(cls in TOWN_FROM_ZOOM) || zoom < TOWN_FROM_ZOOM[cls] || f.geometry?.type !== 'Point' || typeof p.name !== 'string') continue;
        const town = townOf(p, f.geometry.coordinates, this._lang);
        if (!town) continue;
        const xy = map.project([town.lon, town.lat]);
        if (xy.x < 0 || xy.y < PILL_H || xy.x > W || xy.y > H) continue;
        const id = `${p.name}@${town.lat.toFixed(3)},${town.lon.toFixed(3)}`;
        if (seen.has(id)) continue;
        seen.set(id, { id, name: town.name, lat: town.lat, lon: town.lon, x: xy.x, y: xy.y,
          order: (p.capital === 2 ? 0 : 1) * 1e6 + TOWN_ORDER[cls] * 1e4 + (num(p.rank) ? p.rank : 99) * 10 });
      }
    }
    if (on && W && H) { // the beaches and the ski areas in view, from their zoom, in the same list
      const kinds = Object.keys(TOWN_PLACES).filter((k) => zoom >= TOWN_PLACES[k].from);
      if (kinds.length) this._askTownPlaces(map, kinds);
      for (const p of this._townPlaces?.list || []) {
        if (!kinds.includes(p.kind) || seen.has(p.id)) continue;
        const xy = map.project([p.lon, p.lat]);
        if (xy.x < 0 || xy.y < PILL_H || xy.x > W || xy.y > H) continue;
        seen.set(p.id, { ...p, x: xy.x, y: xy.y, order: TOWN_PLACE_ORDER[p.kind] });
      }
    }
    const kept = [];
    for (const t of [...seen.values()].sort(townsFirst)) {
      const b = pillBox(t.x, t.y, pillWidth(null, t.name, t.kind));
      if (kept.some((k) => boxesTouch(k.b, b))) continue;
      kept.push({ t, b });
      if (kept.length >= TOWNS_PER_ASK) break;
    }
    const key = kept.map((k) => k.t.id).join('|');
    if (key === this._townsKey) return;
    this._townsKey = key;
    this._towns = kept.map(({ t }) => ({ id: t.id, name: t.name, lat: t.lat, lon: t.lon, ...(t.kind ? { kind: t.kind } : {}) }));
    this._fetchTowns();
    this._mapTownsLayout();
  }
  // The beaches and the ski areas around the view (`vigie/card/town_places`): asked for a box twice the view when the view leaves
  // the one asked or a kind more is wanted (a beach, from a village's zoom), and when the integration said (`retry_s`).
  _askTownPlaces(map, kinds) {
    if (this._townPlacesOff || this._askingTownPlaces || !this._hass || !this._config || typeof map.getBounds !== 'function') return;
    // The view within the world's edges (a map turned past the antimeridian, or near a pole), as the box asked is: else a box
    // could never hold the view, and every answer would ask again.
    const b = map.getBounds(), r4 = (v) => Math.round(v * 1e4) / 1e4, had = this._townPlaces;
    const view = [r4(Math.max(-180, b.getWest())), r4(Math.max(-85, b.getSouth())), r4(Math.min(180, b.getEast())), r4(Math.min(85, b.getNorth()))];
    if (!(view[0] < view[2] && view[1] < view[3])) return;
    if (had && Date.now() < had.retryAt) return;
    if (had && !had.retryAt && kinds.every((k) => had.kinds.includes(k)) && had.box[0] <= view[0] && had.box[1] <= view[1] && had.box[2] >= view[2] && had.box[3] >= view[3]) return;
    const dx = (view[2] - view[0]) / 2, dy = (view[3] - view[1]) / 2;
    const box = [r4(Math.max(-180, view[0] - dx)), r4(Math.max(-85, view[1] - dy)), r4(Math.min(180, view[2] + dx)), r4(Math.min(85, view[3] + dy))];
    this._fetchTownPlaces(box, kinds, view);
  }
  async _fetchTownPlaces(box, kinds, view = null) {
    const msg = { type: 'vigie/card/town_places', bbox: box, kinds };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._askingTownPlaces = true;
    let answer = null;
    try { answer = await this._hass.callWS(msg); } catch (err) {
      if (['unknown_command', 'not_found'].includes(err?.code)) this._townPlacesOff = true; // an older integration, or no weather
    } finally { this._askingTownPlaces = false; }
    // More places in the box than the integration gives at once (a large screen over a coast of many beaches: it gives that many
    // spread over the box): the view alone, which holds more of them.
    if (view && answer && Array.isArray(answer.places) && num(answer.count) && answer.count > answer.places.length) return this._fetchTownPlaces(view, kinds);
    const ok = answer && Array.isArray(answer.places), wait = ok ? (num(answer.retry_s) ? clamp(answer.retry_s, 5, 900) : 0) : 60;
    // A box whose places could not be read keeps those held, and is asked again when the integration said (a minute without an answer).
    this._townPlaces = { box, kinds, list: ok ? townPlacesOf(answer) : this._townPlaces?.list || [], retryAt: wait && !this._townPlacesOff ? Date.now() + 1000 * wait : 0 };
    clearTimeout(this._townPlacesTimer);
    if (this._townPlaces.retryAt) this._townPlacesTimer = setTimeout(() => { if (this._page === 'map') this._mapTowns(); }, 1000 * wait + 50);
    this._townsKey = null;
    if (this._page === 'map') this._mapTowns();
  }
  // What a beach or a ski area adds to the weather of its sheet (`beachPart`, `skiPart`): read when it is opened, kept a quarter of
  // an hour for every card of the page; one that could not be read is asked again a minute later while the sheet is open.
  async _fetchPlaceSheet(t) {
    const key = `${this._mapKey()}|${t.id}`, had = placeSheetsKept.get(key);
    if (!this._hass || !this._config || (had?.data && Date.now() - had.at < TOWN_FRESH_MS)) return;
    const asking = (this._placeSheetsAsking ||= new Set()), timers = (this._placeSheetTimers ||= new Map());
    if (asking.has(key)) return; // being read (its sheet closed and opened again meanwhile)
    asking.add(key);
    const msg = t.kind === 'beach' ? { type: 'vigie/card/data_at', lat: t.lat, lon: t.lon } : { type: 'vigie/card/mountain', lat: t.lat, lon: t.lon, ski_area: t.id };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    let data = null;
    try { data = await this._hass.callWS(msg); } catch (err) { data = null; } finally { asking.delete(key); }
    placeSheetsKept.set(key, data ? { at: Date.now(), data, failed: false } : { at: had?.at || 0, data: had?.data || null, failed: !had?.data });
    // Asked again a minute later while its sheet is open: a timer for each place, which another sheet read meanwhile leaves alone.
    clearTimeout(timers.get(key));
    timers.delete(key);
    if (!data && !this._offScreen) timers.set(key, setTimeout(() => { timers.delete(key); if (this._page === 'map' && this._mapSel?.kind === 'town' && this._mapSel.id === t.id) this._fetchPlaceSheet(t); }, 60 * 1000));
    if (this._page === 'map') this._renderSoon();
  }
  // What the sheet of a beach or a ski area shows besides the weather of its cell: what was read for it, the surf spot of its Sea
  // page and its bathing site (a beach), whether the card has the Mountain page (a ski area).
  _placeSheetOf(t, id) {
    const kept = placeSheetsKept.get(`${this._mapKey()}|${id}`), pages = this._config._pages || [];
    const more = { id, extra: kept?.data || null, extraFailed: !!kept?.failed };
    if (t.kind === 'beach') {
      more.spot = this._seaShown() ? nearestWithin(this._mapData?.spots, t, PLACE_SPOT_KM) : null;
      more.bathing = nearestWithin((this._places?.list || []).filter((p) => p.type === 'bathing' && QUALITY_TONE[p.quality]), t, PLACE_BATHING_KM);
    } else more.mountain = pages.includes('mountain');
    return more;
  }
  // The Mountain page on a ski area of the map: its station when the card has it, else the area as a station of its own until
  // another page is chosen (`_tempStation`), its altitudes those of the area.
  // The beach a sheet of the Map page opened stays a tab of the Sea page only while the Sea page is shown, and its ski area a
  // station of the Mountain page only while that page is shown (the station shown before it, again).
  _dropTemps() {
    if (this._temp && !BEACH_PAGES.includes(this._page)) { this._temp = null; this._config = { ...this._config, _temp: null }; }
    if (this._stationAway && this._page !== 'mountain') {
      // The station shown before, when the one the map opened is still shown (another one chosen on the page stays).
      this._stationAway = false;
      if (this._station === this._stationOpened) this._station = this._stationBefore || 0;
      if (this._tempStation) { this._tempStation = null; this._config = { ...this._config, _tempStation: null }; }
    }
  }
  // The sheet of a beach or a ski area open on the Map page, read again when it was not (a card back on the screen: its retry
  // stopped when it left); a sheet read and fresh is not asked again (`_fetchPlaceSheet`).
  _placeSheetAgain() {
    const sel = this._mapSel;
    if (this._page === 'map' && sel?.kind === 'town' && sel.town?.kind) this._fetchPlaceSheet({ ...sel.town, id: sel.id });
  }
  // Whether a button may open the Sea page: the card has it, and shows the place of Home Assistant (a place chosen has none,
  // `AT_PAGES_OFF`).
  _seaShown() {
    return (this._config?._pages || []).includes('sea') && !this._at;
  }
  _mapOpenMountain(id) {
    const t = this._mapSel?.kind === 'town' && this._mapSel.id === id ? this._mapSel.town : null;
    if (!t) return;
    this._touched = Date.now();
    if (!this._stationAway) this._stationBefore = this._station || 0;
    this._stationAway = true;
    const own = stationsOf({ ...this._config, _tempStation: null }).findIndex((s) => s.ski_area === id);
    this._tempStation = own >= 0 ? null : { name: t.name, latitude: t.lat, longitude: t.lon, ski_area: id };
    this._config = { ...this._config, _tempStation: this._tempStation };
    this._station = this._stationOpened = own >= 0 ? own : stationsOf(this._config).length - 1;
    this._page = 'mountain'; this._mtnTab = null; this._mtnTime = null;
    this._fetchMountain();
    this._render();
  }
  // Their weather: the cells of the towns in view, asked of the integration when one is new or old, else when it said
  // (`retry_s`: a cell to read again, or one it could not ask yet), while the page and the layer are shown.
  async _fetchTowns(due = false) {
    if (!this._hass || !this._config || this._townsOff || !this._towns?.length) return;
    if (this._askingTowns) { this._townsAgain = true; return; }
    const key = this._mapKey(), now = Date.now(), cells = new Map(this._towns.map((t) => { const cell = townCell(t.lat, t.lon); return [cellKey(cell), cell]; }));
    const withNow = !(this._townMoment || 0) && !this._townsNowOff; // "now": the summary first
    // Until when each cell is fresh in what the cards keep (another card of the page may have read it).
    const until = [...cells.keys()].map((k) => {
      const e = townsKept.get(`${key}|${k}`), s = withNow ? townsNowKept.get(`${key}|${k}`) : null;
      return Math.max(e ? e.at + TOWN_FRESH_MS : 0, s ? s.at + TOWN_FRESH_MS : 0);
    });
    const old = until.some((u) => now > u);
    if (!old && !(due && now >= (this._townsNextAt || 0))) {
      this._townsNextAt = Math.min(this._townsNextAt || Infinity, Math.min(...until)); // woken when the first one is old
      return;
    }
    const msg = { type: 'vigie/card/towns', at: [...cells.values()] };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    if (withNow) msg.now = true;
    this._askingTowns = true;
    let answer = null;
    try { answer = await this._hass.callWS(msg); } catch (err) {
      if (['unknown_command', 'not_found'].includes(err?.code)) this._townsOff = true; // an older integration, or no weather
      else if (withNow && err?.code === 'invalid_format') { this._townsNowOff = true; this._townsAgain = true; } // one without the summary
    } finally { this._askingTowns = false; }
    const at = Date.now();
    if (answer && Array.isArray(answer.towns)) {
      keepTowns(key, answer.towns, at, withNow);
      if (typeof answer.attribution === 'string') this._townsAttr = answer.attribution;
      this._townsPaused = !!answer.paused;
      this._townsNextAt = at + 1000 * (num(answer.retry_s) ? clamp(answer.retry_s, 5, 900) : 900);
      if (withNow) this._townsNextAt = Math.min(this._townsNextAt, townsStaleAt(key, cells.keys(), at)); // drawn again then
    } else this._townsNextAt = at + 60 * 1000;
    if (this._townsAgain) { this._townsAgain = false; this._fetchTowns(); }
    this._pillKey = null;
    this._mapTownsLayout();
    if (this._page === 'map') this._render();
  }
  // The forecast of a town whose sheet is opened (its hours and its day), when its pill was drawn from the summary alone or from a
  // forecast no longer fresh: its cell asked in full, as at another moment, and again while the sheet is open and what the
  // integration served is a forecast it kept (read again behind), not one read for it now.
  async _fetchTownSheet(t) {
    const key = this._mapKey(), cell = townCell(t.lat, t.lon), fresh = (e) => !!e?.weather && Date.now() - (e.readAt ?? e.at) <= TOWN_FRESH_MS;
    if (!this._hass || !this._config || this._townsOff || fresh(townsKept.get(`${key}|${cellKey(cell)}`))) return;
    const msg = { type: 'vigie/card/towns', at: [cell] };
    if (this._config.entry_id) msg.entry_id = this._config.entry_id;
    this._townSheetFailed = null;
    let answer = null;
    try { answer = await this._hass.callWS(msg); } catch (err) { answer = null; }
    if (answer && Array.isArray(answer.towns)) keepTowns(key, answer.towns, Date.now());
    this._townsNextAt = Math.min(this._townsNextAt || Infinity, townsStaleAt(key, [cellKey(cell)], Date.now()));
    const read = townsKept.get(`${key}|${cellKey(cell)}`);
    // A forecast kept, read again behind: asked again when the integration says, a minute at most. None, or the hour's share of the
    // server used up: when it says (a quarter of an hour at most), and the sheet says it could not be read meanwhile.
    const wait = answer && num(answer.retry_s) ? clamp(answer.retry_s, 5, read?.weather && !answer.paused ? 60 : 900) : 60;
    if (!answer || (!read?.weather && (answer.paused || wait > 60))) this._townSheetFailed = t.id;
    clearTimeout(this._townSheetTimer); // one chain of asks for the sheet, however many times it was opened
    if (answer && !fresh(read)) {
      this._townSheetTimer = setTimeout(() => { if (this._page === 'map' && this._mapSel?.kind === 'town' && this._mapSel.id === t.id) this._fetchTownSheet(t); }, 1000 * wait);
    }
    if (this._page === 'map') this._renderSoon();
  }
  // The pills drawn: the towns whose weather reaches the moment chosen, none over another, a pin, a star or a spot's point, nor
  // past the edge; their room given to MapLibre with the pins', so that no name of the background is written under them (a pill
  // writes its town's name under it). Their elements are made again only when what they show changed.
  _mapTownsLayout() {
    const map = this._gl, box = this._mapBox?.querySelector('.carte-towns'), c = this._mapC;
    if (!map || !box || !c) return;
    const key = this._mapKey(), nowS = Math.floor(Date.now() / 1000), m = townMoments(nowS)[this._townMoment || 0];
    const W = box.clientWidth, H = box.clientHeight, sel = this._mapSel?.kind === 'town' ? this._mapSel.id : null;
    const spots = Array.isArray(this._mapData?.spots) ? this._mapData.spots.filter((s) => s && this._shown?.has(s.id) && num(s.lat) && num(s.lon)) : [];
    const taken = [...(this._pinBoxes || []), ...(this._mineBoxes || []), ...(this._windBoxes || []), ...spots.map((s) => { const p = map.project([s.lon, s.lat]); return [p.x - 7, p.y - 7, p.x + 7, p.y + 7]; }),
      [0, 0, 46, 46], [W - 46, 0, W, 76], [0, H - (this._mapFoot || 0), W, H]]; // the layers' button, the zoom's, the bar of moments
    const shown = [], room = [];
    if (this._mapLayersOn().towns && !this._townsOff) {
      for (const t of this._towns || []) {
        const k = `${key}|${cellKey(townCell(t.lat, t.lon))}`, r = townAt(townsKept.get(k), townsNowKept.get(k), m, nowS, Date.now());
        if (!r) continue;
        const p = map.project([t.lon, t.lat]), w = pillWidth(r, t.name, t.kind);
        // A town near a side keeps its pill whole: moved in, its point still under it (a narrow card cut Bayonne at 412 px).
        const dx = clamp(clamp(p.x, 2 + w / 2, W - 2 - w / 2) - p.x, -(w / 2 - 12), w / 2 - 12), b = pillBox(p.x + dx, p.y, w);
        if (b[0] < 2 || b[2] > W - 2 || b[1] < 2 || b[3] > H - 2 || taken.some((q) => boxesTouch(q, b))) continue;
        taken.push(b);
        shown.push({ t: { ...t, dx: Math.round(dx) }, r });
        room.push([t, Math.ceil(w), PILL_H, 'bottom', [Math.round(dx), PILL_POINT]]);
      }
    }
    this._townRoom = room;
    this._mapRoom([...(this._pinRoom || []), ...(this._mineRoom || []), ...(this._windRoom || []), ...room]);
    const look = `${c.dark}|${c.lang}|${c.P.iconStyle || ''}|${sel}|${JSON.stringify(shown.map((s) => [s.t.id, s.t.dx, s.r]))}`;
    if (look !== this._pillKey) {
      this._pillKey = look;
      this._pills = shown.map((s) => s.t);
      box.innerHTML = shown.map(({ t, r }) => `<button class="vigie-town${t.id === sel ? ' selected' : ''}" data-town="${esc(t.id)}" aria-label="${esc(pillLabel(c, t.name, r, t.kind))}">${pillHtml(c, t.name, r, t.kind)}</button>`).join('');
    }
    this._mapTownsMove();
  }
  // ---- the wind of the map
  _windColours() { return WIND_COLOURS[this._dark ? 'dark' : 'light']; }
  // The forecast wind's trails: drawn while the layer is on and the map page of a card on the screen is shown; stopped while the
  // page, the card or the browser's tab is not seen; taken away when the layer is turned off or the map is dropped. The list of
  // the grids is asked again every 10 minutes and when the hour turns; an image is read once for every card of the page.
  _flowSync() {
    const map = this._gl, on = this._mapLayersOn().flow && !this._flowOff;
    if (!on || !map) { this._flowEngine?.destroy(); this._flowEngine = null; return; }
    if (!this._glReady || this._page !== 'map' || !this.isConnected || document.hidden) { this._flowEngine?.run(false); return; }
    const f = (this._flowState ??= { field: null, status: 'idle', at: 0, asking: new Set(), failed: new Map(), grids: {} });
    const now = Date.now(), age = now - f.at, otherHour = num(f.field?.valid_utc) && f.field.valid_utc !== nearestHour(now);
    if (f.status !== 'loading' && (f.status === 'idle' || age > (f.status === 'failed' ? LAYER_RETRY_MS : FLOW_FRESH_MS) || (otherHour && age > LAYER_RETRY_MS))) this._fetchFlow();
    const b = map.getBounds(), wanted = levelsWanted(f.field, [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], map.getZoom());
    for (const level of wanted) {
      const grid = flowGridsKept.get(level.image);
      if (grid) { f.grids[level.id] = grid; continue; } // else the grid held (the hour before) stays drawn until it comes
      if (!f.asking.has(level.image) && now - (f.failed.get(level.image) ?? -Infinity) >= LAYER_RETRY_MS) this._flowImage(level);
    }
    const grids = finestFirst(wanted.map((l) => f.grids[l.id]).filter(Boolean));
    if (!this._flowEngine) {
      if (!grids.length) return;
      try { this._flowEngine = new WindFlow(map, this._windColours(), !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches); } catch (err) {
        console.warn('Vigie card wind:', err);
        this._flowOff = true;
        return;
      }
      this._flowDark = this._dark;
    }
    if (this._flowDark !== this._dark) { this._flowDark = this._dark; this._flowEngine.recolour(this._windColours()); }
    this._flowEngine.setGrids(grids);
    this._flowEngine.run(true);
  }
  async _fetchFlow() {
    const f = this._flowState;
    if (!this._hass || !f) return;
    const msg = { type: 'vigie/card/wind_field' };
    if (this._config?.entry_id) msg.entry_id = this._config.entry_id;
    f.status = 'loading'; f.at = Date.now();
    try {
      const field = await this._hass.callWS(msg);
      if (field?.status === 'ok' && Array.isArray(field.levels)) { f.field = field; f.status = 'ok'; } else if (field?.status === 'off') { f.field = null; f.grids = {}; f.status = 'off'; } else f.status = f.field ? 'ok' : 'failed';
    } catch (err) {
      if (['unknown_command', 'not_found'].includes(err?.code)) this._flowOff = true; // an older integration, or no weather
      f.status = f.field ? 'ok' : 'failed';
      if (f.field) f.at = Date.now() - FLOW_FRESH_MS + LAYER_RETRY_MS; // the grids held stay drawn; asked again in a minute
    }
    this._flowSync();
    if (this._page === 'map') this._render();
  }
  // An image of the forecast wind, at its address of Home Assistant (with the login of the screen), read into its grid.
  async _flowImage(level) {
    const f = this._flowState, hass = this._hass;
    f.asking.add(level.image);
    try {
      const response = hass.fetchWithAuth ? await hass.fetchWithAuth(level.image) : await fetch(level.image, { headers: { authorization: `Bearer ${hass.auth?.data?.access_token || ''}` } });
      if (response.status === 404) f.at = 0; // no longer listed (the hour turned): the list is asked again
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      flowGridsKept.set(level.image, gridFromPixels(level, await imagePixels(await response.blob(), level)));
      while (flowGridsKept.size > 6) flowGridsKept.delete(flowGridsKept.keys().next().value);
      f.failed.delete(level.image);
    } catch (err) {
      console.warn('Vigie card wind:', err?.message || err);
      f.failed.set(level.image, Date.now());
    } finally { f.asking.delete(level.image); }
    this._flowSync();
  }
  // The wind measured: the stations and the buoys of a box a little larger than the view, asked again when the view leaves it
  // and every 6 minutes (as they measure); a read that fails keeps what was read and is tried again a minute later.
  _windSync() {
    const map = this._gl;
    if (!map || !this._glReady || !this._mapLayersOn().wind || this._windOff || this._page !== 'map' || !this.isConnected || document.hidden) return;
    const w = (this._windState ??= { box: null, at: 0, asking: false, read: false, error: false, points: [], measured: null, attribution: null });
    const b = map.getBounds(), view = [clamp(b.getWest(), -180, 180), clamp(b.getSouth(), -90, 90), clamp(b.getEast(), -180, 180), clamp(b.getNorth(), -90, 90)];
    const age = Date.now() - w.at;
    if (!w.asking && (!w.at || age > (w.error ? LAYER_RETRY_MS : WIND_FRESH_MS) || (!w.error && !boxHolds(w.box, view)))) this._fetchWind(windQueryBox(view));
  }
  async _fetchWind(box) {
    const w = this._windState;
    if (!this._hass || !w) return;
    const msg = { type: 'vigie/card/wind', bbox: box };
    if (this._config?.entry_id) msg.entry_id = this._config.entry_id;
    w.asking = true; w.at = Date.now();
    try {
      const a = await this._hass.callWS(msg);
      w.points = (Array.isArray(a?.points) ? a.points : []).filter((p) => p && typeof p.id === 'string' && num(p.lat) && num(p.lon) && num(p.kmh));
      w.box = box; w.measured = num(a?.measured_utc) ? a.measured_utc : null;
      w.attribution = typeof a?.attribution === 'string' ? a.attribution : null;
      w.error = a?.available === false && !w.points.length;
      w.read = w.read || !w.error;
    } catch (err) {
      if (['unknown_command', 'not_found'].includes(err?.code)) this._windOff = true;
      w.error = true;
    } finally { w.asking = false; }
    this._windKey = null;
    this._mapWindLayout();
    this._mapTownsLayout();
    if (this._page === 'map') this._render();
  }
  // The badges in view, the strongest kept where two would touch, none under the layers' button, the zoom or the bar of moments;
  // their elements made again only when what they show changed, then moved with the map like the pills.
  _mapWindLayout() {
    const map = this._gl, box = this._mapBox?.querySelector('.carte-wind'), c = this._mapC;
    if (!map || !box || !c) return;
    const on = this._mapLayersOn().wind && !this._windOff, W = box.clientWidth, H = box.clientHeight, r = badgeRadius(map.getZoom());
    const off = [[0, 0, 46, 46], [W - 46, 0, W, 76], [W - 40, H - 40, W, H], [0, H - (this._mapFoot || 0), W, H]]; // + the credits' button
    const kept = on ? declutter(this._windState?.points || [], (p) => {
      const xy = map.project([p.lon, p.lat]), b = [xy.x - r, xy.y - r, xy.x + r, xy.y + r];
      return b[0] < 0 || b[1] < 0 || b[2] > W || b[3] > H || off.some((q) => boxesTouch(q, b)) ? null : [xy.x, xy.y];
    }, r) : [];
    const sel = this._mapSel?.kind === 'wind' ? this._mapSel.id : null;
    this._windShown = kept.map((k) => k.point);
    this._windBoxes = kept.map(({ x, y }) => [x - r - 2, y - r - 2, x + r + 2, y + r + 2]);
    this._windRoom = kept.map(({ point }) => [point, 2 * r + 4, 2 * r + 4, 'center', [0, 0]]); // no name of the background under a badge
    const key = `${r}|${sel}|${c.lang}|${kept.map(({ point: p }) => `${p.id}:${Math.round(p.kmh)}:${p.from_deg}:${p.gust_kmh}:${p.measured_utc}`).join(',')}`;
    if (key !== this._windKey) {
      this._windKey = key;
      box.innerHTML = kept.map(({ point: p }) => {
        const label = `${windPointName(c, p)} : ${windLines(c, p).slice(0, -1).join(', ')}`.replace(/&nbsp;/g, ' ');
        return `<button class="vigie-wind${p.id === sel ? ' selected' : ''}" data-wind="${esc(p.id)}" style="--r:${r}px" aria-label="${esc(label)}">${windBadgeSvg(p, r)}` +
          `${windGustShown(p) ? `<span class="gust">${Math.round(p.gust_kmh)}</span>` : ''}</button>`;
      }).join('');
    }
    this._mapWindMove();
  }
  _mapWindMove() {
    const map = this._gl, box = this._mapBox?.querySelector('.carte-wind'), list = this._windShown || [];
    if (!map || !box) return;
    const els = box.children;
    for (let i = 0; i < els.length && i < list.length; i++) {
      const p = map.project([list[i].lon, list[i].lat]);
      els[i].style.transform = `translate(${Math.round(p.x)}px,${Math.round(p.y)}px) translate(-50%,-50%)`;
    }
  }
  // ---- the rain radar
  // The images of the area in view: asked when the layer is turned on, every 5 minutes after (a minute after a failure) and when
  // the view goes to another area; drawn while the layer is on; played only while the map page of a card on the screen is seen.
  _radarSync() {
    const map = this._gl, on = this._mapLayersOn().radar && !this._radarOff;
    if (!on || !map) { this._radarStop(); this._radarLayers(null); if (!on) this._radarState = null; return; }
    if (!this._glReady || this._page !== 'map' || !this.isConnected || document.hidden) { this._radarStop(); return; }
    const b = map.getBounds(), centre = map.getCenter();
    const area = radarAreaOf([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], [centre.lng, centre.lat], map.getZoom());
    const r = (this._radarState ??= { area: undefined, status: 'idle', at: 0, asking: false, list: null, index: 0, playing: false, preload: false });
    if (area !== r.area) {
      this._radarStop();
      Object.assign(r, { area, status: 'idle', at: 0, list: null, index: 0, preload: false });
      this._radarLayers(r);
      Promise.resolve().then(() => { if (this._page === 'map') this._render(); }); // its panel says it (after the drawing under way)
    }
    const age = Date.now() - r.at;
    if (area && !r.asking && (r.status === 'idle' || age > (r.status === 'failed' ? LAYER_RETRY_MS : RADAR_FRESH_MS))) this._fetchRadar(area);
  }
  async _fetchRadar(area) {
    const r = this._radarState;
    if (!this._hass || !r) return;
    const msg = { type: 'vigie/card/radar', area };
    if (this._config?.entry_id) msg.entry_id = this._config.entry_id;
    r.asking = true; r.at = Date.now();
    let a = null;
    try { a = await this._hass.callWS(msg); } catch (err) {
      if (['unknown_command', 'not_found'].includes(err?.code)) this._radarOff = true; // an older integration, or no weather
    } finally { r.asking = false; }
    if (this._radarState !== r || r.area !== area) return; // the layer was turned off, or the view went elsewhere meanwhile
    const frames = Array.isArray(a?.frames) ? a.frames.filter((e) => num(e) && e > 0) : [];
    if (a?.status === 'ok' && frames.length && typeof a.tiles === 'string') {
      const held = r.list?.frames || [], shown = held[r.index], atEnd = !held.length || r.index >= held.length - 1;
      r.list = { frames, tiles: a.tiles, legend: a.legend, attribution: typeof a.attribution === 'string' ? a.attribution : null,
        bounds: Array.isArray(a.bounds) && a.bounds.length === 4 ? a.bounds : null, min: num(a.min_zoom) ? a.min_zoom : 3, max: num(a.max_zoom) ? a.max_zoom : 10 };
      // The newest image when the newest was shown and nothing plays; else the same one while it is listed.
      const i = frames.indexOf(shown);
      r.index = (atEnd && !r.playing) || i < 0 ? frames.length - 1 : i;
      r.status = 'ok';
    } else if (a?.status === 'off') { r.list = null; r.status = 'off'; }
    else {
      r.status = r.list ? 'ok' : 'failed';
      if (r.list) r.at = Date.now() - RADAR_FRESH_MS + LAYER_RETRY_MS; // the images held stay drawn; asked again in a minute
    }
    this._radarLayers(r);
    if (this._page === 'map') this._render();
  }
  // One raster layer per image drawn, under the first name of the background (the names stay readable over the rain): the image
  // shown alone at first, all of them once the radar plays or its slider moves (so that they do not wait for their tiles).
  _radarLayers(r) {
    const map = this._gl, ids = (this._radarIds ??= new Map());
    if (!map || !this._glReady) return;
    const list = r?.status === 'ok' ? r.list : null, shown = list ? list.frames[r.index] : null;
    const wanted = new Set(list ? list.frames.filter((e) => r.preload || e === shown) : []);
    for (const [id, tiles] of [...ids]) {
      if (wanted.has(Number(id.slice(RADAR_LAYER.length))) && tiles === list.tiles) continue;
      if (map.getLayer(id)) map.removeLayer(id);
      if (map.getSource(id)) map.removeSource(id);
      ids.delete(id);
    }
    if (!list) return;
    const before = map.getStyle()?.layers?.find((l) => l.type === 'symbol')?.id;
    for (const e of wanted) {
      const id = `${RADAR_LAYER}${e}`, opacity = e === shown ? RADAR_OPACITY : 0;
      if (ids.has(id)) { map.setPaintProperty(id, 'raster-opacity', opacity); continue; }
      map.addSource(id, { type: 'raster', tiles: [`${RADAR_PROTOCOL}://${list.tiles.replace('{epoch}', String(e))}`], tileSize: 256,
        minzoom: list.min, maxzoom: list.max, ...(list.bounds ? { bounds: list.bounds } : {}) });
      map.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': opacity, 'raster-opacity-transition': { duration: 0 }, 'raster-fade-duration': 0 } }, before);
      ids.set(id, list.tiles);
    }
  }
  // Played from the oldest image, as the website. Every image is asked at once; the newest stays shown until the oldest has its
  // tiles, and each step waits for those of the next image (at most RADAR_GUARD_MS): the first loop shows no empty image.
  _radarPlay(on) {
    const r = this._radarState;
    if (!on) { this._radarStop(); return; }
    if (!r || r.status !== 'ok' || r.list.frames.length < 2) return;
    r.playing = true; r.preload = true;
    this._radarLayers(r); this._radarShow();
    if (r.index < r.list.frames.length - 1) { this._radarTick(); return; }
    this._radarWait(() => r.list.frames[0], 0, () => { r.index = 0; this._radarLayers(r); this._radarShow(); this._radarTick(); });
  }
  _radarTick() {
    this._radarUnwait();
    const r = this._radarState;
    if (!r?.playing || !r.list) return;
    this._radarWait(() => r.list.frames[(r.index + 1) % r.list.frames.length], radarDelay(r.index, r.list.frames.length), () => {
      r.index = (r.index + 1) % r.list.frames.length;
      this._radarLayers(r); this._radarShow(); this._radarTick();
    });
  }
  // `go` once `ms` have passed and the image `want()` has its tiles of the view, or RADAR_GUARD_MS after the wait began, always
  // (a tile refused after a move, a source gone with a new list); only while the same radar plays, and only for the last wait
  // asked. The image is read in the list of the moment: a new list (every 5 minutes) may come meanwhile.
  _radarWait(want, ms, go) {
    this._radarUnwait();
    const r = this._radarState;
    let slept = !(ms > 0), given = false;
    const look = () => {
      if (this._radarWaiting !== look) return;
      if (this._radarState !== r || !r?.playing || !r.list) { this._radarUnwait(); return; }
      if (!slept || !(given || this._radarLoaded(want()))) return;
      this._radarUnwait(); go();
    };
    this._radarWaiting = look;
    this._radarGuard = setTimeout(() => { given = true; look(); }, RADAR_GUARD_MS);
    if (!slept) this._radarTimer = setTimeout(() => { slept = true; look(); }, ms);
    look();
  }
  _radarUnwait() {
    clearTimeout(this._radarTimer); clearTimeout(this._radarGuard);
    this._radarTimer = this._radarGuard = this._radarWaiting = null;
  }
  // The tiles of an image in the view are all in (or refused). Not from the end of a move to the next frame MapLibre draws: that
  // frame asks for the tiles of the new view, and until then a source says it is loaded with those of the view left (the
  // website's `radarViewPending`, vigie-web#357).
  _radarLoaded(epoch) {
    const map = this._gl, id = `${RADAR_LAYER}${epoch}`;
    if (!map || this._radarMoved) return false;
    try { return !!map.getSource(id) && map.isSourceLoaded(id); } catch (err) { return false; }
  }
  _radarMoveEnd() {
    const map = this._gl, move = (this._radarMoves = (this._radarMoves || 0) + 1);
    this._radarMoved = true;
    map?.once?.('render', () => { if (move !== this._radarMoves) return; this._radarMoved = false; this._radarWaiting?.(); });
  }
  // A step that waits for the tiles of its image looks again when a radar source changes and when the map rests; a move makes
  // the sources of the view left untrusted until the next frame drawn.
  _radarListen(map) {
    map.on('moveend', () => this._radarMoveEnd());
    map.on('sourcedata', (e) => { if (e?.sourceId?.startsWith(RADAR_LAYER)) this._radarWaiting?.(); });
    map.on('idle', () => { this._radarMoved = false; this._radarWaiting?.(); });
  }
  _radarStop() {
    this._radarUnwait();
    const r = this._radarState;
    if (r?.playing) { r.playing = false; this._radarShow(); }
  }
  // An image picked on the slider: the radar stops and every image is drawn, so that the next ones come at once.
  _radarChoose(i) {
    const r = this._radarState;
    if (!r?.list || !num(i)) return;
    this._radarStop();
    r.index = clamp(Math.round(i), 0, r.list.frames.length - 1); r.preload = true;
    this._radarLayers(r); this._radarShow();
  }
  // The panel changed in place while the radar plays (the page is not drawn again for each image, nor under a finger on the slider).
  _radarShow() {
    const panel = this.shadowRoot?.querySelector('.carte-radar'), r = this._radarState, c = this._mapC;
    if (!panel || !r?.list || !c) return;
    const title = panel.querySelector('.rt'), slider = panel.querySelector('[data-radar-frame]'), button = panel.querySelector('[data-radar-play]');
    if (title) title.innerHTML = radarTitle(c, r);
    if (slider && slider.value !== String(r.index)) slider.value = String(r.index);
    if (button) button.outerHTML = radarButton(c, r);
  }
  // The pills follow the map at each frame of a gesture: only their place changes.
  _mapTownsMove() {
    const map = this._gl, box = this._mapBox?.querySelector('.carte-towns'), list = this._pills || [];
    if (!map || !box) return;
    const els = box.children;
    for (let i = 0; i < els.length && i < list.length; i++) {
      const p = map.project([list[i].lon, list[i].lat]);
      els[i].style.transform = `translate(${Math.round(p.x + (list[i].dx || 0))}px,${Math.round(p.y + PILL_POINT)}px) translate(-50%,-100%)`;
    }
  }

  // A row of the list of the places: the map on it (at once), and the sheet of a place kept.
  _placeGo(id) {
    this._touched = Date.now();
    this._placesOpen = false;
    const map = this._gl, home = this._data?.point?.coordinates;
    if (id === HOME_ID) {
      if (map && num(home?.lat) && num(home?.lon)) map.jumpTo({ center: [home.lon, home.lat], zoom: Math.max(map.getZoom(), 9.6) });
      this._mapSelect(null);
      return;
    }
    const p = savedOf(this._saved).find((x) => x.id === id);
    if (!p) { this._render(); return; }
    if (map) map.jumpTo({ center: [p.lon, p.lat], zoom: Math.max(map.getZoom(), 10) });
    this._naming = null; this._removing = null;
    this._mapSelect('mine', id);
    this._fetchMine();
  }
  _word(key) { return TEXT[this._lang || 'en']?.[key] ?? TEXT.en[key] ?? key; }

  // Leave the native range in the DOM while a finger moves it.
  _selectMarineHour(index) {
    const c = this._marine, row = c?.hours?.[index], el = this.shadowRoot.querySelector('.mc');
    if (!row || !el) return;
    this._touched = Date.now();
    this._seaTime = row.t > hourFrom(c) ? row.t : null;
    const { time, pre, body } = marineView(c, index);
    const input = el.querySelector('input');
    if (input) {
      input.value = index;
      input.setAttribute('aria-valuetext', time.replace(/&nbsp;/g, ' '));
      el.querySelector('.mc-rv').innerHTML = marineRibbonView(c, index, time);
    }
    el.querySelector('.mc-pre').innerHTML = pre;
    const focus = this.shadowRoot.activeElement?.closest?.('.mc-hours button');
    const expanded = el.querySelector('.mc-extra')?.open;
    el.querySelector('.mc-body').innerHTML = body;
    const extra = el.querySelector('.mc-extra');
    if (expanded && extra) extra.open = true;
    if (focus) el.querySelector('.mc-hours [aria-pressed=true]')?.focus({ preventScroll: true });
    this._grow();
  }

  // The hour of the ribbon of the Mountain page: the pill, the ribbon and the table are drawn again, the range stays in the page.
  _selectMountainHour(index) {
    const v = this._mtn, el = this.shadowRoot.querySelector('.mtn');
    if (!v || !el) return;
    index = clamp(Math.round(index), 0, v.rows.length - 1);
    this._touched = Date.now();
    this._mtnTime = index ? v.rows[index].t : null;
    const { ribbon, table, time } = v.view(index), input = el.querySelector('[data-mtn-range]');
    if (input) { input.value = index; input.setAttribute('aria-valuetext', time); }
    const step = this.shadowRoot.activeElement?.closest?.('[data-mtn-step]')?.dataset.mtnStep; // the pill is drawn again: its arrow
    el.querySelector('.mc-rv').innerHTML = ribbon;
    if (step !== undefined) { const arrow = el.querySelector(`[data-mtn-step="${step}"]`); (arrow && !arrow.disabled ? arrow : input)?.focus({ preventScroll: true }); }
    const focus = this.shadowRoot.activeElement?.closest?.('.mtn-hours button');
    el.querySelector('.mtn-body').innerHTML = table;
    if (focus) el.querySelector('.mtn-hours [aria-pressed=true]')?.focus({ preventScroll: true });
    this._grow();
  }

  _go(page) {
    const to = placeId(page);
    if (!this._visible?.includes(to)) return;
    if (to === 'map') this._glRetry = true; // a map that could not load is tried again
    // The Place page opens on its Summary (on the tab of the old page a link names: `alerts`, `normal`).
    const old = page !== 'place' && PAGE_ALIAS[page];
    if (to === 'place' && (this._page !== 'place' || old)) this._placeView = old || this._config?._tab || null;
    page = to;
    this._page = page; this._touched = Date.now(); this._defil = {}; this._render(); // a page shows its strips from now
  }

  // A drawing asked by what comes back on its own (an answer of Home Assistant, a subscription, the fonts): made once, before the
  // next frame, for all those that came meanwhile; a drawing made at once (a touch, a new configuration) takes its place. As the
  // answers of a dashboard arrived one by one, its card was drawn seven times in a row (0.4 s of a desktop's processor, 2 s of a
  // phone's, measured on 2026-12-13); what is shown is the same, from the same frame. A hidden tab draws nothing until it is
  // shown. Without frames (Node, in the tests), the drawing is made at once, as before.
  // An answer, a subscription or the fonts draw the card at the next frame: those that come back together (the data, the Place
  // page, the beach, the forecast of the entity) make one drawing of the whole card, not one each. A drawing asked meanwhile
  // (a touch, a new page) is made at once and takes the place of the one waiting.
  _renderSoon() {
    if (typeof requestAnimationFrame !== 'function') { this._render(); return; }
    if (!this._soon) this._soon = requestAnimationFrame(() => { this._soon = 0; this._render(); });
  }

  _render() {
    if (this._soon) { cancelAnimationFrame(this._soon); this._soon = 0; }
    if (!this._config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: 'open' });
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card><div class="root" part="content"></div></ha-card>`;
      const root = this.shadowRoot.querySelector('.root');
      root.addEventListener('toggle', () => this._grow(), true); // a <details> opened or closed: the card as high as the page
      root.addEventListener('input', (ev) => {
        if (ev.target.matches('[data-marine-range]')) this._selectMarineHour(Number(ev.target.value));
        else if (ev.target.matches('[data-mtn-range]')) this._selectMountainHour(Number(ev.target.value));
      });
      root.addEventListener('click', (ev) => {
        const control = ev.target.closest('[data-marine-tab],[data-marine-hour],[data-marine-step],[data-marine-unit],[data-marine-profile]');
        if (!control) return;
        ev.stopPropagation();
        const d = control.dataset;
        this._touched = Date.now();
        if (d.marineHour !== undefined) { this._selectMarineHour(Number(d.marineHour)); return; }
        if (d.marineStep !== undefined) { this._selectMarineHour(Number(root.querySelector('[data-marine-range]')?.value || 0) + Number(d.marineStep)); return; }
        if (d.marineTab) this._seaTab = d.marineTab;
        if (d.marineUnit !== undefined) this._knots = d.marineUnit === '0';
        if (d.marineProfile !== undefined) this._seaProfile = Number(d.marineProfile);
        const scroll = d.marineTab ? 0 : root.querySelector('.page').scrollTop;
        this._render();
        root.querySelector('.page').scrollTop = scroll;
        this.shadowRoot.querySelector('.mc button[aria-pressed=true][data-marine-' + (d.marineTab ? 'tab' : d.marineUnit !== undefined ? 'unit' : 'profile') + ']')?.focus({ preventScroll: true });
      });
      root.addEventListener('click', (ev) => {
        // The Mountain page: its tabs, and the hour of its ribbon (the arrows, the table, "now").
        const mtn = ev.target.closest('[data-mtn-tab],[data-mtn-hour],[data-mtn-step]');
        if (!mtn) return;
        ev.stopPropagation();
        const d = mtn.dataset;
        this._touched = Date.now();
        if (d.mtnHour !== undefined) { this._selectMountainHour(Number(d.mtnHour)); return; }
        if (d.mtnStep !== undefined) { this._selectMountainHour(Number(root.querySelector('[data-mtn-range]')?.value || 0) + Number(d.mtnStep)); return; }
        this._mtnTab = d.mtnTab;
        this._render();
        root.querySelector('.page').scrollTop = 0;
        this.shadowRoot.querySelector('.mtn-tabs button[aria-pressed=true]')?.focus({ preventScroll: true });
      });
      root.addEventListener('click', (ev) => {
        // The menu of the places of the head closes at a touch anywhere else (which does what it does as well).
        const closeMenu = !!this._atMenuOpen && !ev.target.closest('.lieux-menu,[data-at-menu]');
        if (closeMenu) this._atMenuOpen = false;
        if (ev.target.closest('[data-at-menu]')) { ev.stopPropagation(); this._atMenuOpen = !this._atMenuOpen; this._touched = Date.now(); this._render(); return; }
        const atb = ev.target.closest('[data-at]');
        if (atb) {
          ev.stopPropagation();
          const id = atb.dataset.at;
          if (id === HOME_ID) this._showAt(null);
          else if (id === '@point') { this._atMenuOpen = false; this._render(); }
          else this._showAt(savedOf(this._saved).find((p) => p.id === id) || null);
          return;
        }
        if (ev.target.closest('[data-at-show]')) {
          ev.stopPropagation();
          const sel = this._mapSel, place = sel?.kind === 'mine' ? savedOf(this._saved).find((p) => p.id === sel.id) : sel?.kind === 'point' ? { id: null, name: this._word('mp_point'), ...sel.point } : null;
          if (place) this._showAt(place, true);
          return;
        }
        if (ev.target.closest('[data-places]')) {
          ev.stopPropagation();
          this._placesOpen = !this._placesOpen; this._mapMenu = false; this._touched = Date.now();
          if (this._placesOpen) { this._mapSel = null; this._naming = null; this._removing = null; this._fetchMine(); }
          this._render();
          return;
        }
        const pgo = ev.target.closest('[data-place-go]');
        if (pgo) { ev.stopPropagation(); this._placeGo(pgo.dataset.placeGo); return; }
        const selNow = this._mapSel, kept = selNow?.kind === 'mine' ? savedOf(this._saved).find((p) => p.id === selNow.id) : null;
        if (ev.target.closest('[data-mine-name]') && selNow?.kind === 'point') {
          ev.stopPropagation(); this._touched = Date.now();
          this._naming = { id: null, name: '', icon: 'pin', lat: selNow.point.lat, lon: selNow.point.lon, focus: true };
          this._render(); return;
        }
        if (ev.target.closest('[data-mine-rename]') && kept) {
          ev.stopPropagation(); this._touched = Date.now();
          this._naming = { id: kept.id, name: kept.name, icon: kept.icon, lat: kept.lat, lon: kept.lon, focus: true };
          this._render(); return;
        }
        if (ev.target.closest('[data-mine-remove]') && kept) { ev.stopPropagation(); this._touched = Date.now(); this._removing = kept.id; this._render(); return; }
        if (ev.target.closest('[data-mine-remove-ok]') && this._removing) { ev.stopPropagation(); this._mineRemove(this._removing); return; }
        if (ev.target.closest('[data-mine-cancel]')) { ev.stopPropagation(); this._touched = Date.now(); this._removing = null; this._render(); return; }
        const nic = ev.target.closest('[data-name-icon]');
        if (nic && this._naming) { ev.stopPropagation(); this._touched = Date.now(); this._naming.icon = nic.dataset.nameIcon; this._render(); return; }
        const idea = ev.target.closest('[data-name-idea]');
        if (idea && this._naming) { ev.stopPropagation(); this._touched = Date.now(); this._naming.name = idea.dataset.nameIdea.slice(0, SAVED_NAME_MAX); this._render(); return; }
        if (ev.target.closest('[data-name-cancel]')) { ev.stopPropagation(); this._touched = Date.now(); this._naming = null; this._render(); return; }
        if (ev.target.closest('[data-name-keep]')) { ev.stopPropagation(); this._nameKeep(); return; }
        const bt = ev.target.closest('[data-beach]');
        if (bt) { ev.stopPropagation(); this._seaProfile = null; this._beachIdx = Number(bt.dataset.beach) || 0; this._touched = Date.now(); this._fetchBeach(); this._render(); return; }
        if (ev.target.closest('[data-sea-parts]')) { ev.stopPropagation(); this._seaParts = !this._seaParts; this._touched = Date.now(); this._render(); return; }
        const pv = ev.target.closest('[data-pview]');
        if (pv) { ev.stopPropagation(); this._placeView = pv.dataset.pview; this._touched = Date.now(); this._render(); return; }
        const st = ev.target.closest('[data-station]');
        if (st) { ev.stopPropagation(); this._station = Number(st.dataset.station) || 0; this._touched = Date.now(); this._fetchMountain(); this._render(); return; }
        if (ev.target.closest('[data-radar-play]')) { ev.stopPropagation(); this._touched = Date.now(); this._radarPlay(!this._radarState?.playing); return; }
        if (ev.target.closest('[data-layers]')) { ev.stopPropagation(); this._mapMenu = !this._mapMenu; this._touched = Date.now(); this._render(); return; }
        const ly = ev.target.closest('[data-layer]');
        if (ly) { ev.stopPropagation(); this._mapToggle(ly.dataset.layer); return; }
        const mo = ev.target.closest('[data-moment]');
        if (mo) { ev.stopPropagation(); this._townMoment = Number(mo.dataset.moment) || 0; this._touched = Date.now(); this._pillKey = null; this._render(); this._fetchTowns(); return; }
        const kp = ev.target.closest('[data-keep]');
        if (kp) { ev.stopPropagation(); this._keep(kp.dataset.keep); return; }
        const os = ev.target.closest('[data-open-sea]');
        if (os) { ev.stopPropagation(); this._mapOpenSea(os.dataset.openSea); return; }
        const om = ev.target.closest('[data-open-mountain]');
        if (om) { ev.stopPropagation(); this._mapOpenMountain(om.dataset.openMountain); return; }
        if (ev.target.closest('[data-sheet-close]')) { ev.stopPropagation(); this._naming = null; this._removing = null; this._mapSelect(null); return; }
        const el = ev.target.closest('[data-go]');
        if (el) { ev.stopPropagation(); this._atMenuOpen = false; this._go(el.dataset.go); } else if (closeMenu) this._render();
      });
      root.addEventListener('input', (ev) => {
        // The name typed: kept by the card, its count and its button changed in place (no drawing while it is typed).
        const ni = ev.target.closest?.('[data-name-input]');
        if (ni && this._naming) {
          this._naming.name = ni.value.slice(0, SAVED_NAME_MAX); this._touched = Date.now();
          const form = ni.closest('.nommer'), count = form?.querySelector('[data-name-count]'), keep = form?.querySelector('[data-name-keep]');
          if (count) count.textContent = `${ni.value.length}/${SAVED_NAME_MAX}`;
          if (keep) keep.disabled = !ni.value.trim();
          return;
        }
        const s = ev.target.closest?.('[data-radar-frame]');
        if (s) { this._touched = Date.now(); this._radarChoose(Number(s.value)); }
      });
      // The strips of the hours and of the days scroll sideways (`.defil`): a finger scrolls them by itself, the mouse drags them
      // here; a swipe that starts on them is theirs, never a change of page.
      root.addEventListener('pointerdown', (ev) => {
        this._touched = Date.now();
        const strip = ev.target.closest('.defil');
        this._swipe = ev.target.closest('.carte-zone,[data-marine-range],[data-mtn-range]') || strip ? null : { x: ev.clientX, y: ev.clientY };
        if (strip && ev.pointerType === 'mouse' && ev.button === 0) {
          this._drag = { key: strip.dataset.defil, x: ev.clientX, left: strip.scrollLeft, id: ev.pointerId };
          strip.setPointerCapture?.(ev.pointerId);
          strip.classList.add('tire');
          ev.preventDefault(); // no text selected on the way
        }
      });
      root.addEventListener('pointermove', (ev) => {
        const d = this._drag;
        if (!d || ev.pointerId !== d.id) return;
        const strip = root.querySelector(`.defil[data-defil="${d.key}"]`); // drawn again meanwhile: the new one
        if (strip) strip.scrollLeft = d.left - (ev.clientX - d.x);
      });
      const drop = () => { if (this._drag) root.querySelector(`.defil[data-defil="${this._drag.key}"]`)?.classList.remove('tire'); this._drag = null; };
      root.addEventListener('pointercancel', drop);
      // Where each strip is scrolled to, kept for the next drawing of the page; a scroll the card makes itself (that same place)
      // is no touch.
      root.addEventListener('scroll', (ev) => {
        const strip = ev.target;
        if (!strip?.classList?.contains('defil')) return;
        defilEdges(strip);
        const kept = (this._defil ||= {});
        if (kept[strip.dataset.defil] === strip.scrollLeft) return;
        kept[strip.dataset.defil] = strip.scrollLeft;
        this._touched = Date.now();
      }, true);
      root.addEventListener('pointerup', (ev) => {
        drop();
        const s = this._swipe; this._swipe = null;
        if (!s) return;
        const dx = ev.clientX - s.x, dy = ev.clientY - s.y;
        if (Math.abs(dx) < 50 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
        // The views of the Place page come before the pages: Water, then Risks, then the next page.
        const views = this._page === 'place' ? this._placeViews || [] : [], v = views.indexOf(this._placeView || views[0]);
        if (views.length > 1 && v + (dx < 0 ? 1 : -1) >= 0 && v + (dx < 0 ? 1 : -1) < views.length) {
          this._placeView = views[v + (dx < 0 ? 1 : -1)]; this._touched = Date.now(); this._render(); return;
        }
        const pages = this._visible || [], i = pages.indexOf(this._page);
        const next = pages[clamp(i + (dx < 0 ? 1 : -1), 0, pages.length - 1)];
        if (next && next !== this._page) this._go(next);
      });
      root.addEventListener('keydown', (ev) => {
        if (ev.target.closest?.('[data-marine-range],[data-mtn-range]')) { ev.stopPropagation(); return; }
        // A key typed in the name is the name's: not a change of page, nor a shortcut of Home Assistant.
        if (ev.target.closest?.('[data-name-input]')) {
          ev.stopPropagation();
          if (ev.key === 'Enter') { ev.preventDefault(); this._nameKeep(); } else if (ev.key === 'Escape') { this._naming = null; this._render(); }
          return;
        }
        if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') { const pages = this._visible || [], i = pages.indexOf(this._page); const next = pages[clamp(i + (ev.key === 'ArrowRight' ? 1 : -1), 0, pages.length - 1)]; if (next) this._go(next); } });
    }
    const root = this.shadowRoot.querySelector('.root');
    // The blocks are drawn to the pixel: the width inside the border of ha-card (1 px each side by default). Read here before the
    // card is observed, it is kept as the observer would give it, so its first observation of the same width draws nothing again.
    if (!this._width) this._width = Math.round(this.getBoundingClientRect().width) || undefined;
    const width = (this._width || 380) - 2;
    const lang = this._lang || 'en';
    this._dropTemps();
    if (this._page !== 'sea') { this._seaTime = null; this._seaProfile = null; this._seaTab = this._seaDefault; }
    if (this._page !== 'mountain') { this._mtnTab = null; this._mtnTime = null; }  // the tab and the hour of the Mountain page last while it stays
    const S = this._stationNow();
    if (S && stationKey(this._config, S) !== this._mKey) { this._mKey = stationKey(this._config, S); this._mountain = lastAnswer(this._mKey); this._mError = null; }
    const Bn = this._beachNow();
    if (Bn && beachKey(this._config, Bn.id) !== this._bKey) { this._bKey = beachKey(this._config, Bn.id); this._beach = lastAnswer(this._bKey); this._bError = null; }
    const at = this._at, shown = at ? this._atData : this._data, shownError = at ? this._atError : this._error;
    // A place chosen: its name in the head; the weather entity of the home (outside France) is not its weather.
    const config = { ...this._config, _weatherState: at ? null : this._entity || null, _forecast: at ? [] : this._forecast || [], _station: this._station || 0, _beach: this._beachIdx || 0, _at: at };
    if (at) config.name = at.name;
    const c = makeContext(lang, !!this._dark, width, shown, config);
    const mkey = this._mapKey();
    c.homeData = this._data;
    c.homeName = this._config.name || placeName(this._data?.title);
    c.homePlace = num(this._data?.point?.coordinates?.lat) ? { name: c.homeName, temp: pointTemp(this._data?.point) } : null;
    c.saved = savedOf(this._saved).map((p) => ({ ...p, temp: pointTemp(townsKept.get(`${mkey}|${cellKey(townCell(p.lat, p.lon))}`)?.weather) }));
    c.savedReady = !!this._savedReady;
    c.atMenuOn = !!at || c.saved.length > 0;
    c.atMenuOpen = !!this._atMenuOpen && c.atMenuOn;
    this.shadowRoot.querySelector('ha-card')?.classList?.toggle('court', c.short); // as high as what it shows (`shortCard`)
    this._hold(); // fitted to the 824 px first, then grown (`_grow`)
    c.mountain = S ? this._mountain : null;
    c.mountainError = S ? this._mError : null;
    c.beach = Bn ? this._beach : null;
    c.beachError = Bn ? this._bError : null;
    if (this._pKey !== placeKey(this._config)) { this._pKey = placeKey(this._config); this._place = lastAnswer(this._pKey); this._pError = null; }
    c.place = at ? null : this._place || null; // the rivers and the risks are those of the place of Home Assistant
    c.placeError = this._pError || null;
    c.placeView = this._placeView || this._config._tab || null;
    c.placeAvailable = !this._placeOff;
    c.spots = this._mapData?.spots ? [...(this._spotNames || []), ...this._mapData.spots] : this._spotNames || null;
    c.keptReady = !!this._keptReady;
    c.seaParts = !!this._seaParts;
    c.seaTab = this._seaTab || 'plage';
    c.seaTime = this._seaTime;
    c.seaProfile = this._seaProfile;
    c.mtnTab = this._mtnTab || 'domain';
    c.mtnTime = this._mtnTime ?? null;
    c.knots = this._knots !== false;
    c.keepError = this._keepError || null;
    c.mapAvailable = !['unknown_command', 'not_found'].includes(this._mapError);
    if (this._page === 'map') {
      if (Date.now() - (this._mapAt || 0) > REFRESH_MS) this._fetchMap();
      this._fetchPlaces();
      c.map = this._mapData || null;
      c.places = this._places?.about || null;
      c.seaWanted = this._seaShown();
      c.mapState = !hasWebgl2() ? 'nogl' : this._glError || (this._glStyleError && !this._glReady) || (this._mapError && !this._mapData) ? 'error' : this._glReady && this._mapData ? null : 'loading';
      const sel = this._mapSel, spot = sel?.kind === 'spot' ? this._mapSpot(sel.id) : null;
      const place = sel?.kind === 'place' ? (this._places?.list || []).find((p) => p.id === sel.id) : null;
      const read = sel?.kind === 'town' ? townsKept.get(`${this._mapKey()}|${cellKey(townCell(sel.town.lat, sel.town.lon))}`) : null;
      const town = sel?.kind === 'town' ? { ...sel.town, weather: read?.weather || null, failed: !read?.weather && this._townSheetFailed === sel.id } : null;
      if (town?.kind) Object.assign(town, this._placeSheetOf(town, sel.id));
      c.mapSelected = spot ? { spot } : place ? { place } : town ? { town } : null;
      c.mapLayers = this._mapLayersOn();
      c.mapMenu = !!this._mapMenu;
      c.townMoment = this._townMoment || 0;
      c.townsAvailable = !this._townsOff;
      c.townsPaused = !!this._townsPaused;
      c.townsAttribution = c.mapLayers.towns ? this._townsAttr || null : null;
      const f = this._flowState, w = this._windState;
      c.flowOff = !!this._flowOff; c.windOff = !!this._windOff;
      c.flow = { status: !f || f.status === 'idle' || (f.status === 'loading' && !f.field) ? 'loading' : f.field ? 'ok' : f.status, valid: f?.field?.valid_utc, stale: !!f?.field?.stale };
      c.wind = { status: !w || (!w.read && !w.error) ? 'loading' : w.read ? 'ok' : 'failed', count: (this._windShown || []).length, measured: w?.measured };
      c.flowAttribution = c.mapLayers.flow ? f?.field?.attribution || null : null;
      c.windAttribution = c.mapLayers.wind ? w?.attribution || null : null;
      c.radarOff = !!this._radarOff; c.radar = this._radarState || {};
      c.radarAttribution = c.mapLayers.radar ? this._radarState?.list?.attribution || null : null;
      if (sel?.kind === 'wind' && c.mapLayers.wind) c.mapSelected = { wind: (w?.points || []).find((p) => p.id === sel.id) || sel.wind };
      c.placesOpen = !!this._placesOpen;
      c.mapSelectedId = sel?.kind === 'mine' ? sel.id : null;
      try { c.pickHint = !localStorage.getItem(PICK_HINT_KEY); } catch (err) { c.pickHint = false; }
      const mine = sel?.kind === 'mine' ? c.saved.find((p) => p.id === sel.id) : null, pt = mine || (sel?.kind === 'point' ? sel.point : null);
      if (pt) {
        const got = townsKept.get(`${mkey}|${cellKey(townCell(pt.lat, pt.lon))}`)?.weather || null;
        c.mapSelected = { point: { lat: pt.lat, lon: pt.lon, place: mine, weather: got, failed: !got && (!!this._townsOff || !!this._mineFailed),
          naming: this._naming, removing: !!mine && this._removing === mine.id, savedReady: c.savedReady, savedCount: c.saved.length, error: this._savedError } };
      }
    }
    const P = c.P;
    const vars = { carte: null, texte: P.texte, t2: P.t2, t3: P.t3, t4: P.t4, filet: P.filet, accent: P.accent, sur: P.sur, pluie: P.pluie, vent: P.vent, creux: P.creux, piste: this._dark ? 'rgba(255,255,255,.04)' : 'rgba(0,0,0,.03)' };
    root.style.cssText = Object.entries(vars).filter(([, v]) => v).map(([k, v]) => `--vc-${k}:${v}`).join(';') + `;--vc-pad:${c.pad}px`;
    if (shownError || !shown) {
      const words = shownError === 'not_found' ? c.t('not_found') : shownError === 'weather_off' ? c.t('weather_off') : shownError ? c.t('error') : c.t('loading');
      // A place chosen that does not answer (yet): its name, its menu, and the way back.
      root.innerHTML = at ? `<div class="entete">${header(c).name}</div>${c.atMenuOpen ? atMenu(c) : ''}<div class="vide">${words}` +
        `<button class="retour" data-at="${HOME_ID}">${c.t('at_back', { n: esc(c.homeName) })}</button></div>` : `<div class="vide">${words}</div>`;
      this._grow(); // no page: the host lets go of the height it kept
      return;
    }
    const visible = availablePages(c, at ? this._config._pages.filter((p) => !AT_PAGES_OFF.includes(p)) : this._config._pages);
    this._visible = visible;
    config._pages = visible;
    if (!visible.includes(this._page)) this._page = this._startPage() || visible[0];
    this._marine = this._page === 'sea' ? c : null;
    const head = header(c);
    const bar = visible.length > 1 ? nav(c, visible, this._page) : '';
    const clockHead = this._page === 'home' && c.inFrance; // the home page in France has the clock (clockTop)
    const top = clockHead ? clockTop(c, head, bar) : c.wide ? `<div class="entete mur">${head.name}${head.right}${bar}</div><div style="height:22px"></div>` : `<div class="entete">${head.name}${head.right}</div>${bar || '<div style="height:12px"></div>'}`;
    let body = '';
    try {
      body = PAGE_RENDER[this._page](c) || '';
      this._mtn = this._page === 'mountain' ? c.mountainView || null : null;  // what the hour of the Mountain page redraws
      if (this._page === 'place') { this._placeViews = c.placeViews || []; if (!this._placeViews.includes(this._placeView)) this._placeView = this._placeViews[0] || null; }
    } catch (err) {
      console.error('Vigie card:', err);
      body = `<div class="vide">${c.t('error')}</div>`;
    }
    const menu = c.atMenuOpen ? atMenu(c) : '';
    // The name being typed keeps its focus and its caret through a drawing of the page (a town read meanwhile).
    const typing = this.shadowRoot.activeElement?.matches?.('[data-name-input]') ? this.shadowRoot.activeElement : null;
    const caret = typing ? [typing.selectionStart, typing.selectionEnd] : null;
    // The home page is fitted to the card below (its clock, its gauges, its height), each time drawn again. Where its last
    // drawing at this width had to be, it is measured with its drawings empty: an <svg> takes the same room whatever it holds,
    // so the page lays out the same in a tenth of the markup, and it is laid down whole once, when it fits (a self-closed
    // <svg/> is left as it is). A page that fits at once, as most do, is laid down whole at once.
    const fitKey = `${width}|${c.lang}`, sketch = this._page === 'home' && c.inFrance && this._refit === fitKey;
    let full = body, refit = false;
    const bare = (html) => (sketch ? html.replace(/<svg(\s[^>]*[^/>])?>[\s\S]*?<\/svg>/g, (m, attrs) => `<svg${attrs || ''}></svg>`) : html);
    root.innerHTML = `${top}${menu}<div class="page" tabindex="0">${bare(body)}</div>`;
    // The head of the home page cut (a long name of the place, a narrow card, a longer date in English): drawn again without
    // the time of the answer, then with a smaller clock and a short date.
    // On a wide card the pill and the place keep their width (`.entete.mur .cote`) and the tabs give way: the pill went over the
    // tabs while its column shrank under it, on a card of 780 to 880 px (a section in a window of 1,100 to 1,200 px, 2026-12-20).
    // That column is 40 % of the head at most, whatever the clock: a smaller clock would not widen it, so on a wide card the place
    // and its column count for the first drawing only (without the time of the answer); a long pill is drawn smaller below.
    const headCut = () => {
      const h = root.querySelector('.horloge-tete');
      if (!h) return false;
      const side = !h.classList?.contains?.('mur') || (c.clockLess || 0) < 1 ? ',.lh b,.cote' : '';
      return [...h.querySelectorAll(`.jd>*${side}`)].some((e) => e.scrollWidth > e.clientWidth + 0.5) || h.scrollWidth > h.clientWidth + 0.5;
    };
    // Only the head is drawn again: the page under it stays as it is.
    for (let i = 0; i < 2 && clockHead && headCut(); i++) {
      c.clockLess = (c.clockLess || 0) + 1;
      const pageEl = root.lastElementChild;
      while (root.firstChild !== pageEl) root.firstChild.remove();
      pageEl.insertAdjacentHTML('beforebegin', `${clockTop(c, head, bar)}${menu}`);
    }
    if (this._page !== 'map') { this._flowEngine?.run(false); this._radarStop(); } // the trails and the radar stop on another page
    if (this._page === 'map') {
      const foot = root.querySelector('.vt-moments'), panel = root.querySelector('.carte-radar');
      this._mapFoot = foot ? foot.offsetHeight + 10 : 0; // the pins and the pills stay above the bar of moments
      if (panel) { // and above the radar's panel, itself over the bar
        panel.style.bottom = `${foot ? foot.offsetHeight + 14 : 8}px`;
        this._mapFoot = (foot ? foot.offsetHeight + 14 : 8) + panel.offsetHeight + 4;
      }
      this._mapMount(root.querySelector('.carte-zone'), c);
      this._flowSync(); this._windSync(); this._radarSync();
      // The hour of the sheet cut (a phone's card of 339 px): without its words.
      const line = root.querySelector('.fiche .fnow');
      if (line && c.mapSelected?.spot && line.scrollWidth > line.clientWidth + 0.5) line.outerHTML = mapNowLine(c, c.mapSelected.spot, true);
      this._mapKeepInView(root);
      // The moment chosen in view in its bar, which scrolls sideways on a phone and is drawn again with the page.
      const bar = root.querySelector('.vt-moments'), pressed = bar?.querySelector('[aria-pressed="true"]');
      if (bar && pressed && pressed.offsetLeft + pressed.offsetWidth > bar.clientWidth) bar.scrollLeft = pressed.offsetLeft - (bar.clientWidth - pressed.offsetWidth) / 2;
      // The name of a place to keep: its field takes the focus when the form opens, and keeps it through a drawing.
      const input = root.querySelector('[data-name-input]');
      if (input && (caret || this._naming?.focus)) {
        input.focus({ preventScroll: true });
        const n = input.value.length;
        input.setSelectionRange(...(caret || [n, n]));
        if (this._naming) this._naming.focus = false;
      }
    }
    // The names of the pages that do not fit their tab (six pages on a phone, a longer word in English): the icons alone. A name
    // is centred in its tab, so it overflows on both sides and `scrollWidth` misses its left half: its own width is measured,
    // with 4 px kept on each side (seen in a real Home Assistant: "Montagne" cut at both ends of its tab, on a phone). A wide
    // card first drops the icons beside the names (six pages in a bar of 560 px), then keeps the icons alone.
    const tight = (b) => { const r = document.createRange(); r.selectNodeContents(b); return r.getBoundingClientRect().width > b.clientWidth - 8; };
    const cramped = () => [...(root.querySelector('.nav')?.querySelectorAll('button') || [])].some(tight);
    for (const mode of c.wide ? ['names', true] : [true]) {
      if (!cramped()) break;
      root.querySelector('.nav').outerHTML = nav(c, visible, this._page, mode);
    }
    // A long pill on a wide card ("Vagues-submersion orange", "Orange waves and flooding": 250 px) wider than its column, or the
    // tabs beside it narrower than 36 px, room for an icon of 20 and a finger (24 px on a card of 660 px, 29 at 700): the smaller
    // pill of a phone's card, and the tabs drawn again as wide as they fit.
    const pill = root.querySelector('.entete.mur .pastille:not(.petite)');
    const narrow = () => [...(root.querySelector('.nav')?.querySelectorAll('button') || [])].some((b) => b.clientWidth < 36);
    if (pill && (pill.getBoundingClientRect?.().width > pill.parentElement?.clientWidth + 0.5 || cramped() || narrow())) {
      pill.classList.add('petite');
      for (const mode of [false, 'names', true]) {
        root.querySelector('.nav').outerHTML = nav(c, visible, this._page, mode);
        if (!cramped()) break;
      }
    }
    // The tiles of the Mountain page cut a word (a level of danger longer in English, a wider font): the avalanches on the
    // whole width, the others under them.
    const tiles = root.querySelector('.mts:not([data-narrow])');
    if (tiles && c.mountainTilesNarrow && [...tiles.querySelectorAll('.k,.v')].some((e) => e.scrollWidth > e.clientWidth + 0.5)) tiles.outerHTML = c.mountainTilesNarrow();
    // The tiles of the Sea page cut a word (a longer word in English, a wider font): drawn again with shorter words, a level at a
    // time (the directions in words first, then the state of the sea and the long names). A word is measured by its own width:
    // `scrollWidth` is rounded and missed "pas tous les jours" cut by half a pixel, its ellipsis shown (seen on 2026-11-27).
    const wider = (e) => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect().width > e.getBoundingClientRect().width + 0.05; };
    for (let i = 0; i < 2 && c.beachTilesAt; i++) {
      const seaTiles = root.querySelector('.bts');
      if (!seaTiles || ![...seaTiles.querySelectorAll('.k,.v>span,.d')].some(wider)) break;
      c.tilesLevel = (c.tilesLevel || 0) + 1;
      seaTiles.outerHTML = c.beachTilesAt(c.tilesLevel);
    }
    // The home page fits the card without scrolling: drawn a few px too tall (fonts, a long header, a pill of the season), it is
    // drawn again with flatter curves, by what it is over as measured here, at most four times (the blocks round their
    // heights; the last steps of `pageHome` give back what is measured over once the page is at its tightest, `deep`; nothing to
    // measure while the card is hidden).
    // The lines of "now" and its gauges are measured the same way: one cut (a longer word than in French, a wider font) draws
    // the gauges under now, in a row (under 340 px, the gauges may end a word with an ellipsis rather than take that height).
    const page = root.querySelector('.page'), cut = () => [...page.querySelectorAll(c.W >= 308 ? '.now-t>*,.jauge b,.jauge>span>small' : '.now-t>*')].some((e) => e.scrollWidth > e.clientWidth + 0.5) ||
      [...page.querySelectorAll('.now-t>.wx')].some((e) => e.scrollHeight > e.clientHeight + 1);
    for (let i = 0; i < 2 && this._page === 'home' && c.inFrance && cut(); i++) {
      c.nowLess = (c.nowLevel || 0) + 1;
      try { full = pageHome(c); page.innerHTML = bare(full); refit = true; } catch (err) { console.error('Vigie card:', err); break; }
    }
    // The title of the days and the scale of the rain beside it, measured cut (another font, a longer word): drawn again with the
    // title short, then the scale tighter.
    const scaleCut = () => {
      const e = page.querySelector('.st>span>.rli')?.parentElement;
      if (!e) return false;
      const r = document.createRange(); r.selectNodeContents(e);
      return r.getBoundingClientRect().width > e.getBoundingClientRect().width + 0.5;
    };
    for (let i = 0; i < 2 && this._page === 'home' && c.inFrance && scaleCut(); i++) {
      c.daysTitle = Math.max(c.daysTitle || 0, c.W < 352 ? 1 : 0) + 1;
      try { full = pageHome(c); page.innerHTML = bare(full); refit = true; } catch (err) { console.error('Vigie card:', err); break; }
    }
    // The classic strips take less room than the clouds: their tiles grow into what the page leaves under them (a third to the
    // hours, the rest to the days), at most 96 px, drawn once again (what goes over then is given back below). The clouds and the
    // sky keep their own height (the sky grew likewise until the owner, 2026-12-13: "the cells a bit tall for what they hold":
    // what the page leaves stays under it).
    const pile = page.firstElementChild, grows = (k) => c.blocks.includes(k) && c.styles[k] === 'classic';
    if (this._page === 'home' && c.inFrance && !c.short && (grows('hours') || grows('days')) && !c.squeeze && pile) {
      const spare = Math.floor(page.clientHeight - pile.getBoundingClientRect().height) - 4;
      if (spare > 8) {
        c.squeeze = -Math.min(96, spare);
        try { full = pageHome(c); page.innerHTML = bare(full); refit = true; } catch (err) { console.error('Vigie card:', err); }
      }
    }
    for (let i = 0; i < 4 && this._page === 'home' && c.inFrance; i++) {
      const over = page.scrollHeight - page.clientHeight;
      if (over <= 0) break;
      c.squeeze = (c.squeeze || 0) + over;
      try { full = pageHome(c); page.innerHTML = bare(full); refit = true; } catch (err) { console.error('Vigie card:', err); break; }
    }
    if (sketch) page.innerHTML = full;
    if (this._page === 'home') this._refit = refit ? fitKey : null;
    // The Sea page of a beach fits a phone's card the same way: the rows of its activities, its tide and its table give back
    // what it is over (what the sea is made of fills the height of the activities it stands in for).
    for (let i = 0; i < 3 && this._page === 'sea' && !c.wide && !page.querySelector('.mc') && page.querySelector('.bts,.bact,.bmer'); i++) {
      const over = page.scrollHeight - page.clientHeight;
      if (over <= 0) break;
      c.squeeze = (c.squeeze || 0) + over;
      try { page.innerHTML = pageSea(c); } catch (err) { console.error('Vigie card:', err); break; }
    }
    // The Summary of the Place page (all widths) and its Climate tab (the old Normal? page, on a phone's card) are drawn again tighter by what the page is over: the thermometer gives back (13 px at 300 px in French, without the
    // line of yesterday, seen on 2026-11-29).
    // The distance of the station of the day before cut beside its title (a longer title in English): drawn again without it, the
    // name of the station in the title says where it is.
    const stationSrc = this._page === 'place' && this._placeView === 'climate' ? page.querySelector('.hier')?.previousElementSibling?.querySelector('.src') : null;
    if (stationSrc) { // its text measured by a Range against its box, inside its padding (8 px on its left)
      const r = document.createRange(), st = getComputedStyle(stationSrc); r.selectNodeContents(stationSrc);
      const box = stationSrc.getBoundingClientRect().width - parseFloat(st.paddingLeft) - parseFloat(st.paddingRight);
      if (box > 0 && r.getBoundingClientRect().width > box + 0.05) { // a card not shown measures nothing (a box of -8 px)
        c.stationLess = true;
        try { page.innerHTML = pagePlace(c); } catch (err) { console.error('Vigie card:', err); }
      }
    }
    for (let i = 0; i < 4 && this._page === 'place' && (this._placeView === 'summary' || (this._placeView === 'climate' && !c.wide)); i++) {
      const over = page.scrollHeight - page.clientHeight;
      if (over <= 0) break;
      c.squeeze = (c.squeeze || 0) + over;
      if (this._placeView === 'summary') c.tight = (c.tight || 0) + 1;
      try { page.innerHTML = pagePlace(c); } catch (err) { console.error('Vigie card:', err); break; }
    }
    this._grow();
    // The strips where they were scrolled to before this drawing, and the fade of the side they go on past.
    for (const strip of root.querySelectorAll('.defil')) {
      const left = this._defil?.[strip.dataset.defil];
      if (left) strip.scrollLeft = left;
      defilEdges(strip);
    }
  }
}

// ------------------------------------------------------------------------------------------------------------------ editor
async function loadHaForm() {
  if (customElements.get('ha-form')) return true;
  try {
    const helpers = await window.loadCardHelpers?.();
    const card = await helpers?.createCardElement({ type: 'entities', entities: [] });
    await card?.constructor?.getConfigElement?.();
  } catch (err) { /* the fallback text says it */ }
  await Promise.race([customElements.whenDefined('ha-form'), new Promise((resolve) => setTimeout(resolve, 4000))]);
  return !!customElements.get('ha-form');
}

class VigieCardEditor extends HTMLElement {
  // The form shows the grouped page (`sea`), but the opening tab the card was saved with (`surf`, `plage`) is kept as it was.
  setConfig(config) { this._savedStart = config?.start_page; this._config = marineConfig(config); this._render(); }
  set hass(hass) {
    this._hass = hass;
    this._lang = String(hass?.locale?.language || hass?.language || 'en').toLowerCase().startsWith('fr') ? 'fr' : 'en';
    if (this._form) this._form.hass = hass;
    if (!this._loading) { this._loading = true; this._load(); }
  }
  async _load() {
    try { this._entries = await this._hass.callWS({ type: 'vigie/card/entries' }); } catch (err) { this._entries = []; }
    await this._loadSpots();
    this._formReady = await loadHaForm();
    this._render();
  }
  async _loadSpots() {
    const msg = { type: 'vigie/card/spots' };
    if (this._config?.entry_id) msg.entry_id = this._config.entry_id;
    try { this._spots = await this._hass.callWS(msg); } catch (err) { this._spots = []; }
    await this._loadKept();
  }
  // The beaches kept for the entry (`vigie/card/favorites`, the stars of the Map page), and the names of those far from the place.
  async _loadKept() {
    const entry = this._config?.entry_id, msg = { type: 'vigie/card/favorites' };
    if (entry) msg.entry_id = entry;
    try { const answer = await this._hass.callWS(msg); this._kept = Array.isArray(answer?.spots) ? answer.spots : null; this._keptOk = true; }
    catch (err) { this._kept = null; this._keptOk = false; }
    const near = new Set((this._spots || []).map((s) => s.id)), far = (this._kept || []).filter((id) => !near.has(id));
    this._far = far.map((id) => ({ id }));
    if (!far.length) return;
    const ask = { type: 'vigie/card/map' };
    if (entry) ask.entry_id = entry;
    try { const map = await this._hass.callWS(ask); this._far = far.map((id) => (map?.spots || []).find((s) => s && s.id === id) || { id }); } catch (err) { /* the ids */ }
  }
  // A change of the form. With the list of the entry, the beaches go there at once, for every screen (a dashboard's
  // configuration would keep them for one card only): the configuration then loses its own `beaches`.
  _fromForm(value) {
    const config = { ...this._config, ...value };
    if (PAGE_ALIAS[this._config.start_page] && value.start_page === placeId(this._config.start_page)) config.start_page = this._config.start_page; // `alerts` stays the opening tab until another page is chosen
    if (FORECAST_STYLES.includes(config.hours_style) && FORECAST_STYLES.includes(config.days_style)) delete config.forecast_style; // the two styles say it all
    if (Array.isArray(config.home_blocks) && HOME_BLOCKS.every((b) => config.home_blocks.includes(b))) delete config.home_blocks; // all of them: the default
    // The rain and the wind: automatic is not written; a way chosen for every style takes the place of the drawn sky's of before.
    // "Automatic" chosen where the form showed the drawn sky's way of before (a card all in the drawn sky, `sky_rain`, `sky_wind`)
    // takes it away too, so the drawing of the style comes back (the review of #412: the list came back on "Ribbon").
    const shown = formWays(this._config, formStyles(this._config));
    if (value.rain_style === 'auto' && shown.rain_style !== 'auto') delete config.sky_rain;
    if (value.wind_style === 'auto' && shown.wind_style !== 'auto') delete config.sky_wind;
    if (!RAIN_STYLES.includes(config.rain_style) || config.rain_style === 'auto') delete config.rain_style; else delete config.sky_rain;
    if (!WIND_STYLES.includes(config.wind_style) || config.wind_style === 'auto') delete config.wind_style; else delete config.sky_wind;
    if (config.sky_rain === SKY_RAINS[0]) delete config.sky_rain; // the defaults of the sky are not written
    if (config.sky_wind === SKY_WINDS[0]) delete config.sky_wind;
    if (config.sky_animation !== true) delete config.sky_animation; // still, the default
    if (this._keptOk) {
      const next = [...new Set(Array.isArray(value.beaches) ? value.beaches : [])].slice(0, MAX_BEACHES);
      const shown = this._kept ?? (Array.isArray(this._config.beaches) ? this._config.beaches : []);
      if (next.join('\n') === shown.join('\n')) config.beaches = this._config.beaches;
      else { delete config.beaches; this._writeKept(next); }
    }
    this._changed(config);
  }
  async _writeKept(spots) {
    const msg = { type: 'vigie/card/favorites/set', spots }, before = this._kept;
    if (this._config?.entry_id) msg.entry_id = this._config.entry_id;
    this._kept = spots;
    try { const answer = await this._hass.callWS(msg); this._kept = Array.isArray(answer?.spots) ? answer.spots : spots; } catch (err) { this._kept = before; }
    this._render();
  }
  _t(key) { return EDITOR_TEXT[this._lang || 'en'][key] ?? key; }
  _changed(config) {
    const clean = Object.fromEntries(Object.entries(config).filter(([k, v]) => !k.startsWith('_') && v !== undefined && v !== '' && v !== null && !(Array.isArray(v) && !v.length)));
    const before = this._config?.entry_id, kept = this._savedStart;
    const out = kept && marineConfig({ start_page: kept }).start_page === clean.start_page && clean.start_page === this._config?.start_page ? { ...clean, start_page: kept } : clean;
    if (out === clean) this._savedStart = clean.start_page; // the opening page was changed in the form
    this._config = clean;
    this.dispatchEvent(new CustomEvent('config-changed', { detail: { config: out }, bubbles: true, composed: true }));
    if (clean.entry_id !== before) this._loadSpots().then(() => this._render()); else this._render();
  }
  _render() {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: 'open' });
      this.shadowRoot.innerHTML = `<style>
        .pages{border:1px solid var(--divider-color,#ccc);border-radius:8px;margin:8px 0 4px}
        .row{display:flex;align-items:center;gap:8px;padding:6px 8px;border-bottom:1px solid var(--divider-color,#ddd);cursor:grab;color:var(--primary-text-color)}
        .row:last-child{border-bottom:0} .row.drag{opacity:.4}
        .row label{flex:1;display:flex;align-items:center;gap:8px;cursor:pointer}
        .row button{background:none;border:1px solid var(--divider-color,#ccc);border-radius:6px;color:var(--primary-text-color);cursor:pointer;width:32px;height:28px}
        .row button:disabled{opacity:.3;cursor:default}
        h4{margin:16px 0 0;font-weight:500;color:var(--primary-text-color)} .help{font-size:12px;color:var(--secondary-text-color)}
        .fallback{color:var(--secondary-text-color);font-size:14px;margin-top:12px}
        .station{border:1px solid var(--divider-color,#ccc);border-radius:8px;padding:8px;margin:8px 0}
        .station .bar{display:flex;justify-content:flex-end}
        .btn{background:none;border:1px solid var(--divider-color,#ccc);border-radius:6px;color:var(--primary-text-color);cursor:pointer;padding:6px 12px;font:inherit}
        .btn:disabled{opacity:.4;cursor:default}
      </style><div id="pages"></div><div id="form"></div><div id="stations"></div>`;
    }
    this._renderPages();
    this._renderStations();
    const holder = this.shadowRoot.getElementById('form');
    if (!this._formReady) { holder.innerHTML = this._formReady === false ? `<div class="fallback">${this._t('no_form')}</div>` : ''; return; }
    if (!this._form) {
      this._form = document.createElement('ha-form');
      this._form.addEventListener('value-changed', (ev) => this._fromForm(ev.detail.value));
      holder.appendChild(this._form);
    }
    const lang = this._lang || 'en', T = TEXT[lang];
    const entries = (this._entries || []).filter((e) => e.weather_and_card);
    const spots = this._spots || [];
    const order = this._order();
    const spotLabel = (s) => `${s.name || s.id}${s.place ? `, ${s.place}` : ''}${num(s.distance_km) ? ` (${String(s.distance_km).replace('.', lang === 'fr' ? ',' : '.')} km)` : ''}`;
    const beaches = [...spots, ...(this._far || []).filter((f) => !spots.some((s) => s.id === f.id))];
    const cf = this._config, styles = formStyles(cf);
    const blocks = Array.isArray(cf.home_blocks) && cf.home_blocks.some((b) => HOME_BLOCKS.includes(b)) ? HOME_BLOCKS.filter((b) => cf.home_blocks.includes(b)) : HOME_BLOCKS;
    this._form.hass = this._hass;
    this._form.schema = [
      { name: 'entry_id', selector: { select: { mode: 'dropdown', options: entries.map((e) => ({ value: e.entry_id, label: e.title })) } } },
      { name: 'name', selector: { text: {} } },
      { name: 'start_page', selector: { select: { mode: 'dropdown', options: order.filter((p) => this._shown().includes(p)).map((p) => ({ value: p, label: T[`page_${p}`] })) } } },
      { name: 'idle', selector: { select: { mode: 'dropdown', options: ['return', 'cycle', 'none'].map((v) => ({ value: v, label: this._t(`idle_${v}`) })) } } },
      { name: 'beaches', selector: { select: { multiple: true, mode: 'list', options: beaches.map((s) => ({ value: s.id, label: spotLabel(s) })) } } },
      { name: 'spot', selector: { select: { mode: 'dropdown', options: [{ value: 'auto', label: this._t('spot_auto') }, { value: 'none', label: this._t('spot_none') },
        ...spots.map((s) => ({ value: s.id, label: spotLabel(s) }))] } } },
      { name: 'weather_entity', selector: { entity: { domain: 'weather' } } },
      ...['hours_style', 'days_style'].map((name) => ({ name, selector: { select: { mode: 'dropdown', options: FORECAST_STYLES.map((v) => ({ value: v, label: this._t(`forecast_${v}`) })) } } })),
      { name: 'rain_style', selector: { select: { mode: 'dropdown', options: RAIN_STYLES.map((v) => ({ value: v, label: this._t(`rain_${v}`) })) } } },
      { name: 'wind_style', selector: { select: { mode: 'dropdown', options: WIND_STYLES.map((v) => ({ value: v, label: this._t(`wind_${v}`) })) } } },
      { name: 'sky_animation', selector: { boolean: {} } },
      { name: 'home_blocks', selector: { select: { multiple: true, mode: 'list', options: HOME_BLOCKS.map((v) => ({ value: v, label: this._t(`block_${v}`) })) } } },
      { name: 'icon_style', selector: { select: { mode: 'dropdown', options: ICON_STYLES.map((v) => ({ value: v, label: this._t(`icons_${v}`) })) } } },
    ];
    this._form.data = { idle: 'return', spot: 'auto', beaches: [], start_page: 'home', icon_style: 'meridien', ...this._config, ...formWays(cf, styles), start_page: placeId(this._config.start_page || 'home'),
      hours_style: styles[0], days_style: styles[1], home_blocks: blocks, ...(this._keptOk && this._kept ? { beaches: this._kept } : {}) };
    this._form.computeLabel = (s) => this._t(s.name);
    this._form.computeHelper = (s) => (s.name === 'beaches' && this._keptOk ? this._t('beaches_kept_help') : s.name === 'hours_style' ? this._t('forecast_style_help')
      : ['weather_entity', 'icon_style', 'beaches', 'home_blocks', 'rain_style', 'wind_style', 'sky_animation'].includes(s.name) ? this._t(`${s.name}_help`) : undefined);
  }
  // The stations of the Mountain page: one small form each (rebuilt only when their number changes, so typing keeps its focus).
  _renderStations() {
    const holder = this.shadowRoot.getElementById('stations');
    if (!this._formReady) { holder.innerHTML = ''; this._stationForms = null; return; }
    const list = Array.isArray(this._config.stations) ? this._config.stations : [];
    if (!this._stationForms || this._stationForms.length !== list.length) {
      holder.innerHTML = `<h4>${this._t('stations')}</h4><div class="help">${this._t('stations_help')}</div><div id="st-list"></div>` +
        `<button class="btn" id="st-add" ${list.length >= MAX_STATIONS ? 'disabled' : ''}>${this._t('add_station')}</button>`;
      const box = holder.querySelector('#st-list');
      this._stationForms = list.map((_, i) => {
        const wrap = document.createElement('div');
        wrap.className = 'station';
        const form = document.createElement('ha-form');
        form.addEventListener('value-changed', (ev) => this._setStation(i, ev.detail.value));
        const bar = document.createElement('div');
        bar.className = 'bar';
        bar.innerHTML = `<button class="btn">${this._t('remove')}</button>`;
        bar.querySelector('button').addEventListener('click', () => this._changed({ ...this._config, stations: (this._config.stations || []).filter((__, j) => j !== i) }));
        wrap.append(form, bar);
        box.appendChild(wrap);
        return form;
      });
      holder.querySelector('#st-add').addEventListener('click', () => {
        const home = this._hass?.config;
        const fresh = { name: '', latitude: num(home?.latitude) ? home.latitude : 45.9, longitude: num(home?.longitude) ? home.longitude : 6.87 };
        this._changed({ ...this._config, stations: [...(Array.isArray(this._config.stations) ? this._config.stations : []), fresh] });
      });
    }
    const altitude = { number: { min: MIN_ALTITUDE_M, max: MAX_ALTITUDE_M, step: 10, mode: 'box', unit_of_measurement: 'm' } };
    this._stationForms.forEach((form, i) => {
      const s = list[i] || {};
      const at = num(s.latitude) && num(s.longitude);
      const found = at ? this._areasNear(s) : undefined;  // undefined: being read
      const areas = Array.isArray(found?.areas) ? found.areas : [];
      const chosen = typeof s.ski_area === 'string' && s.ski_area.trim() ? s.ski_area.trim() : null;
      const auto = areas.find((a) => a.id === found?.auto) || null;
      const area = chosen ? areas.find((a) => a.id === chosen) || null : auto;
      const options = [{ value: AREA_AUTO, label: !at || found === undefined ? this._t('area_reading') : found.areas === null ? this._t('area_unread')
        : auto ? this._tf('area_auto', { n: this._areaLabel(auto) }) : this._t('area_auto_none') }, ...areas.map((a) => ({ value: a.id, label: this._areaLabel(a, true) }))];
      if (chosen && !area) options.push({ value: chosen, label: this._tf('area_gone', { n: chosen }) });
      // Under the altitudes: what an empty field takes (the integration's rule, `pick_ski_area`: the foot only under the top).
      const top = num(s.top_m) ? s.top_m : area && num(area.top_m) ? area.top_m : null;
      const foot = area && num(area.foot_m) && (top === null || area.foot_m < top) ? area.foot_m : null;
      const helper = { ski_area: this._t('ski_area_help'),
        base_m: foot !== null ? this._tf('base_from', { a: this._metres(foot), n: area.name }) : this._t('base_cell'),
        top_m: area && num(area.top_m) ? this._tf('top_from', { a: this._metres(area.top_m), n: area.name }) : found !== undefined && at ? this._t('top_needed') : undefined };
      form.hass = this._hass;
      form.schema = [
        { name: 'name', selector: { text: {} } },
        { name: 'location', selector: { location: { radius: false } } },
        { name: 'ski_area', selector: { select: { mode: 'dropdown', options } } },
        { name: 'base_m', selector: altitude },
        { name: 'top_m', selector: altitude },
      ];
      form.data = { name: s.name ?? '', location: at ? { latitude: s.latitude, longitude: s.longitude } : undefined, ski_area: chosen || AREA_AUTO, base_m: s.base_m, top_m: s.top_m };
      form.computeLabel = (f) => this._t(f.name === 'name' ? 'station_name' : f.name);
      form.computeHelper = (f) => helper[f.name];
    });
  }
  _setStation(i, value) {
    const list = Array.isArray(this._config.stations) ? [...this._config.stations] : [];
    const before = list[i] || {};
    const ski = typeof value.ski_area === 'string' && value.ski_area && value.ski_area !== AREA_AUTO ? value.ski_area : undefined;
    // An area chosen names the station when it has no name yet.
    const named = ski && ski !== before.ski_area && !value.name ? this._areaById(ski)?.name : undefined;
    const station = { name: value.name || named || undefined, latitude: value.location?.latitude, longitude: value.location?.longitude, ski_area: ski,
      base_m: value.base_m, top_m: value.top_m };
    list[i] = Object.fromEntries(Object.entries(station).filter(([, v]) => v !== undefined && v !== null && v !== ''));
    this._changed({ ...this._config, stations: list });
  }
  // The ski areas near a station (`vigie/card/ski_areas`, the integration keeps them a day): asked once for a position and a name,
  // `undefined` while they are read, `{ areas: null }` when they could not be (an integration older than the command).
  _areasNear(s) {
    const name = typeof s.name === 'string' ? s.name.trim().slice(0, 80) : '';
    const key = `${this._config?.entry_id || ''}|${s.latitude.toFixed(3)},${s.longitude.toFixed(3)}|${name}`;
    this._areas = this._areas || new Map();
    if (this._areas.has(key)) return this._areas.get(key);
    if (this._areas.size > 60) this._areas.clear();
    this._areas.set(key, undefined);
    const msg = { type: 'vigie/card/ski_areas', lat: s.latitude, lon: s.longitude };
    if (name) msg.name = name;
    if (this._config?.entry_id) msg.entry_id = this._config.entry_id;
    this._hass.callWS(msg).then((answer) => (answer && typeof answer === 'object' ? answer : { areas: null }), () => ({ areas: null }))
      .then((answer) => { this._areas.set(key, { areas: Array.isArray(answer.areas) ? answer.areas : null, auto: answer.auto || null }); if (this.shadowRoot) this._renderStations(); });
    return undefined;
  }
  _areaById(id) {
    for (const found of (this._areas || new Map()).values()) { const a = (found?.areas || []).find((x) => x && x.id === id); if (a) return a; }
    return null;
  }
  _metres(v) { return `${new Intl.NumberFormat(this._lang || 'en').format(Math.round(v))}\u00a0m`; }
  // "Cauterets · 1 730\u20132 420 m · 3,1 km": the name, the foot and the top of its lifts, and how far (in the list).
  _areaLabel(a, far = false) {
    const fmt = new Intl.NumberFormat(this._lang || 'en'), heights = num(a.foot_m) && num(a.top_m) ? `${fmt.format(a.foot_m)}\u2013${fmt.format(a.top_m)}\u00a0m` : '';
    return [a.name, heights, far && num(a.distance_km) ? `${fmt.format(a.distance_km)}\u00a0km` : ''].filter(Boolean).join(' · ');
  }
  _tf(key, vars) { return Object.entries(vars).reduce((t, [k, v]) => t.split(`{${k}}`).join(v), this._t(key)); }
  _order() {
    const chosen = Array.isArray(this._config.pages) ? pagesOf(this._config.pages) : []; // `alerts` and `normal` of an old card are the Place page
    const order = Array.isArray(this._config._order) ? this._config._order : null;
    return order || [...chosen, ...PAGE_IDS.filter((p) => !chosen.includes(p))];
  }
  _shown() { return Array.isArray(this._config.pages) ? pagesOf(this._config.pages) : PAGE_IDS; }
  _setPages(order, shown) {
    const pages = order.filter((p) => shown.includes(p));
    if (!pages.length) return;
    const config = { ...this._config, pages };
    if (pages.length === PAGE_IDS.length && pages.every((p, i) => p === PAGE_IDS[i])) delete config.pages;
    this._changed(config);
  }
  _renderPages() {
    const holder = this.shadowRoot.getElementById('pages');
    const T = TEXT[this._lang || 'en'], order = this._order(), shown = this._shown();
    holder.innerHTML = `<h4>${this._t('pages')}</h4><div class="help">${this._t('pages_help')}</div><div class="pages">` + order.map((p, i) =>
      `<div class="row" draggable="true" data-page="${p}"><label><input type="checkbox" ${shown.includes(p) ? 'checked' : ''} data-check="${p}">${T[`page_${p}`]}</label>` +
      `<button data-move="${p}" data-by="-1" title="${this._t('up')}" aria-label="${this._t('up')}" ${i === 0 ? 'disabled' : ''}>\u25B2</button>` +
      `<button data-move="${p}" data-by="1" title="${this._t('down')}" aria-label="${this._t('down')}" ${i === order.length - 1 ? 'disabled' : ''}>\u25BC</button></div>`).join('') + `</div>`;
    holder.querySelectorAll('[data-check]').forEach((box) => box.addEventListener('change', () => {
      const next = box.checked ? [...shown, box.dataset.check] : shown.filter((p) => p !== box.dataset.check);
      this._setPages(order, next);
    }));
    holder.querySelectorAll('[data-move]').forEach((btn) => btn.addEventListener('click', () => {
      const i = order.indexOf(btn.dataset.move), j = i + Number(btn.dataset.by);
      if (j < 0 || j >= order.length) return;
      const next = [...order]; [next[i], next[j]] = [next[j], next[i]];
      this._setPages(next, shown);
    }));
    let dragged = null;
    holder.querySelectorAll('.row').forEach((row) => {
      row.addEventListener('dragstart', () => { dragged = row.dataset.page; row.classList.add('drag'); });
      row.addEventListener('dragend', () => row.classList.remove('drag'));
      row.addEventListener('dragover', (ev) => ev.preventDefault());
      row.addEventListener('drop', (ev) => {
        ev.preventDefault();
        if (!dragged || dragged === row.dataset.page) return;
        const next = order.filter((p) => p !== dragged);
        next.splice(next.indexOf(row.dataset.page) + (order.indexOf(dragged) < order.indexOf(row.dataset.page) ? 1 : 0), 0, dragged);
        this._setPages(next, shown);
      });
    });
  }
}

if (!customElements.get(TAG)) customElements.define(TAG, VigieCard);
if (!customElements.get(EDITOR_TAG)) customElements.define(EDITOR_TAG, VigieCardEditor);
window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === TAG)) {
  window.customCards.push({
    type: TAG,
    name: 'Vigie',
    description: 'The weather, the warnings, the sea and the normals of a place, on pages (Vigie integration).',
    preview: true,
    documentationURL: 'https://github.com/Axellum/vigie-api/blob/main/docs/home-assistant.md',
  });
}
