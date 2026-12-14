# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [1.7.0-rc.1] - 2026-12-14

### Added

- **Home Assistant card, a style for the forecasts of the home page**: a choice in the editor (`forecast_style`)
  between `clouds`, the drawing of the Meridien screen (the default, as before), and `classic`, a tile for each hour and each
  day with its icon, its temperatures (a bar of the day on the scale of all of them), its rain or snow, its sunshine, its wind
  and its strong gusts, closer to the first versions of the card.
- **Home Assistant card, the home page set to taste**: the hours and the days each in their own style (`hours_style`,
  `days_style`; `forecast_style` still sets both), only the blocks wanted (`home_blocks`: now and its gauges, the course of the
  sun and the moon, the rain of the next hour, the line of the season, the hours, the days; the strips that stay take the room
  left; with the home page alone, the card is as high as what it shows), and in the drawn sky the rain in a ribbon or in blue columns (`sky_rain`) and the wind in pills or in a curve
  (`sky_wind`) instead of the veil and the band. All of them in the visual editor.
- **Home Assistant card, Mountain page**: a station no longer needs its altitudes typed. Left empty, they are those of its ski
  area (`GET /v1/ski/areas`): the one chosen in the editor, else the one of its name (a slip of typing allowed: "coterets" is
  Cauterets), else the one it stands in; the highest end of its lifts is the top, the lowest the base. An altitude typed still
  wins. The editor lists the areas within 30 km of the position and says what an empty box takes; the page names the area and
  credits its sources. New command `vigie/card/ski_areas`; `top_m` of `vigie/card/mountain` is now optional.
- **Home Assistant card, the rain under the clouds of the drawn sky tells its amount**: light, moderate, heavy and very heavy
  rain each with larger drops, closer together, in the colours of the legend (orange from 16 mm/h, red from 32), the drizzle in
  fine dots; and, as an option (`sky_animation`, in the visual editor), drops that fall slowly from their row to the ground,
  under the arcs of the sun and the moon and clear of the temperature curve, and a lightning that lights its cloud in a soft
  glow every 10 seconds or so (the bolt of a storm is drawn in the clouds), still for who asks the system for less motion.
- **Home Assistant card, the path of the moon in the drawn sky** (`forecast_style: sky`): as the sun's, from its rise to its
  set, its top at the transit, filled in silver dots with the moonlight to expect (its lit part, less the clouds, at night
  only), the disc at the top in its phase and lit on the side seen from the place; from `moon` of the answer. The moon of the band of the sky is now lit on the side seen from the place too (on the
  left for a waxing moon south of the equator).
- **Home Assistant card, a third style for the forecasts of the home page**: `forecast_style: sky`, the drawn sky of the
  Meridien screen in a case for each hour and each day from tomorrow, under a small header coloured by the sunshine (the
  clouds by level packed at the top, what falls under them, the rain slice by slice at the finest step of the answer (5
  minutes, then the quarter hours of AROME-PI, then the hour) with the amount of each case under it and a bar of the slices at
  the foot of the sky, the temperatures on the sky; at its foot, over the wind, the arc
  of the sun filled with the light forecast and the rain in a veil in shades of blue, orange and red only for very strong rain;
  under the sky the wind in a band tinted by its force, with its gust; one day less in view than the other styles, their curve
  with the high and the low of each day), with a wider case for the current hour that gives its details at the finest step of
  the answer (the temperature to a tenth, the light, its rain by 5 minutes drawn over the minutes that rain, the step of now as
  the radar measures it, and its amount, the strongest gust of its quarter hours). `clouds` stays the default.
- **`GET /v1/point`, the wind of each day**: every day of `daily` has `wind_deg` (the direction the wind comes from for most of the day,
  the mean of the hourly directions weighted by the wind speed) and `gust_max` (its strongest gust), worked out from the 14 days of
  hours Open-Meteo is already asked for (no variable and no request more, the weight of the call is the same) and, in France and in
  the overseas territories, from the Météo-France models' hours where they cover the day. A day with fewer than 18 of its 24 hours
  known has neither. The Home Assistant weather entity gives them in its daily forecast (`wind_bearing`, `wind_gust_speed`), and the
  card draws the arrow and the gust of the days past the 72 hours.
- **`GET /v1/gusts-hail/soon`**: Expose optional AROME-PI 15-minute precipitation (`rain_mm`,
  block mean in mm, with `null` when absent from the gateway run and `[]` for `outside` or
  `unknown` places) on each place alongside gusts and hail.
- **Home Assistant card, places picked on the map** ([ADR 0081](docs/decisions/0081-places-kept-from-the-card-map.md)): a
  double click, a long press or a right click on the Map page shows the weather of that point; it can be kept under a name and
  an icon (a house in the country, a fishing spot) for every screen of the house (`.storage/vigie.saved_places`, 20 at most).
  The places kept show as named pins and in the list of the map's "Places" button, and the name of the place in the head of
  the card becomes a menu that shows the whole card (home, details, warnings, normals) for one of them, through
  `vigie/card/data_at`, until the place of Home Assistant is chosen again or the card is left alone a minute.
- **`GET /v1/point`**: Add `code_hourly`, the WMO weather code of each hour over the days of the forecast (14 at most,
  `compact=false`), from the same hours and sources as `temp_hourly`, to draw the kind of weather (rain, drizzle, snow, fog,
  thunder) hour by hour. Read from the Open-Meteo hourly part already asked for `rain_hourly`, which already includes
  `weather_code`: no new request. Beyond about +72 h it has the grain of the sources (3 hours, then 6 hours).
- **The Moon of `/v1/point`**: with `compact=false`, `moon.passes` gives the passes of the Moon over the place from the day
  before to 15 days ahead (rise, transit and set, the height at the transit, the lit fraction, whether it grows and the side
  it is lit from as seen from the place), computed by Vigie with astronomy-engine, without a request.
- **`GET /v1/point`**: Add `temp_hourly`, the air temperature at the start of each hour over the days of the forecast (14 at
  most, `compact=false`), from the same hours and sources as `rain_hourly`: one temperature curve over the days, which says
  when a day is at its warmest and at its coldest. Read from the Open-Meteo hourly part already asked for `rain_hourly`: no
  new request.
- **`GET /v1/points` & `GET /v1/point`**: Add optional 3-hour medium-range forecast steps (`medium_hourly`)
  from `+72 h` to day 7 (`+168 h`) extracted from already-fetched 14-day hourly payloads, gated behind
  `medium_range=true` on `/v1/points` and `device_type=web&compact=false` on `/v1/point`.
- **Observability**: add an internal `GET /internal/metrics` Prometheus endpoint exposing zero-PII HTTP, WebSocket, event-loop lag,
  provider quota/cache/circuit/fallback, scheduler job, and SQLite capacity metrics.
- **It rains now, measured by the radar** (ADR 0082): `wet_now` of `GET /v1/rain/soon` and of `rain_nowcast` of `GET /v1/point` is read on the latest image of Météo-France's radar (at most 15 minutes old) where the rain of the next minutes is Météo-France's, with `wet_now_source`, `radar_utc`, `radar_mm_h` and `radar_near_mm_h`; `current.weather_code` follows it, the model's code kept in `current.model_weather_code`. PIAF, published a quarter of an hour after its time, missed a shower of 0.5 to 8 mm/h for twenty minutes on 2026-12-13.
- **Precomputed beach map and ski snow summary endpoints**: added `GET /v1/beaches/map` (compact positional-array
  catalogue of all bundled beaches with `flag` reserved as `null` until an official surveillance feed exists, `ETag`
  and `304 Not Modified`) and `GET /v1/ski/snow-summary` (all bundled ski areas paired offline with Météo-France's
  35 avalanche-bulletin massifs, flat-ground snow depth at `foot_m` and `top_m`, `snowline_m`, `snow_fill_ratio`,
  and non-blocking cached 24 h / 48 h snowfall from `GET /v1/ski/snowfall`).

### Changed

- **Home Assistant integration 0.13.0-rc.1**: a test version, offered by HACS only where its beta versions are shown. It
  moves from 0.12.0 with the drawn sky of the home page, the places chosen on the map, the one rule of the rain and the
  lighter drawing of the card listed here.
- **Activities overview**: the background scheduler (`run_warm_cycle`) now prewarms the default
  `GET /v1/activities/overview` cache (`activities_overview.warm_overview`, `demand=False`) and wakes just after
  each 5-minute coastal-warnings bucket rollover when surf data is already fresh, with isolated error handling so
  surf and activities warming never block or discard each other and zero extra Open-Meteo calls are triggered when
  nobody asked for an overview.
- **Home Assistant card, the hours and the days of the home page less crowded**: an hour to a column (52 px or more,
  7 hours in view on a phone, by 2 hours before) and a day to a column of 72 px or more (5 days in view on a phone, 7 before),
  the hour said whole ("21:00"), the day with its date, larger figures and more room between the rows of the clouds, the
  curve and the rain; each day says its hours of sunshine under its icon ("● 6 h") and its amount of rain under its columns
  ("2 mm", or "dry") again.
- **Home Assistant card**: the drawn sky (`forecast_style: sky`) leaves out a gradient stop that lies between two stops of
  the same paint (a night, a sunny day, the arc of the moon by day, a run of rain of one class): the same pixels with about
  half its stops, 1,557 fewer of 3,345 on a rainy afternoon at 480 px, so a lighter page to build and lay out.
- **Home Assistant card**: fitting the home page to the card no longer parses the whole page again. A head cut by a long
  name or a narrow card is drawn again alone, without the page under it; a page whose last drawing at this width had to be
  fitted again is measured with its drawings empty (an `<svg>` takes the same room whatever it holds), then laid down whole
  once. The same pixels.
- **Home Assistant card**: `vigie-card.js` is written in Latin-1 only, every other character as its `\uXXXX` escape, the
  same on screen: a browser then keeps its source on one byte a character, 0.68 MB in place of 1.36 MB in each tab that
  shows the card (memory dump of Chromium).
- **Home Assistant card**: the days of the home page draw one temperature curve through their hours (`temp_hourly`, 14 days)
  instead of two curves of the highest and the lowest, as on the Meridien screen: a veil under it, the nights in dark bands behind
  it, a point and the temperature only at its peaks and dips, at their hour. The days after a hole of more than 3 unknown hours,
  and every day with an instance that does not give the series, keep their two curves.
- **Home Assistant card**: the card is drawn once for the answers that come back together (its data, the Place page, the
  beach, the forecast of the weather entity, the fonts), at the next frame, and no longer for an answer that changes nothing
  on the page shown (the spots and places of the Map page asked ahead, the first width read by its observer): 4 drawings of
  the whole card in place of 11 as the demo opens, 2 with the data in place of 6, the same pixels.
- **Home Assistant, the rain of now from the radar**: the weather entity says rainy under a shower the radar measures, the first slot of the "rain in the hour" and "next rain" sensors is the radar's, the rain sensor gives `wet_now` and where it comes from, and the card says "it is raining" from it (ADR 0082).
- **Self-hosted Open-Meteo**: share pause state and a per-host concurrency cap (`VIGIE_OPEN_METEO_LOCAL_CONCURRENCY`,
  default 6) across all Open-Meteo collectors and concurrent `/v1/points` requests, serve recent kept answers even when
  `VIGIE_OPEN_METEO_PUBLIC_FALLBACK=0`, and report per-variable null gaps (`missing_vars`) in `GET /v1/health`.
- **Performance**: Reuse thread-local SQLite connections in WAL mode with missing archive/history indexes, replace cached raw beach/ski JSON dicts with compact catalog caches, offload blocking CPU/SQLite operations and JSON serialization off the event loop via `clock.run_blocking` (using `heapq.nsmallest` in CatNat lookup), and snap `GET /v1/point?elevation=` to 50 m steps (`VIGIE_GRID_ELEVATION_M`).
- **`GET /v1/point`**: Expose explicit hazard source coverage (`hazards_coverage`, `hazards_sources_ok`,
  `hazards_sources_total`) and return `local_alert_level` as `null` when no hazard source answered and
  neither marine nor air quality warned, instead of defaulting to `GREEN`.

### Fixed

- **Home Assistant card, the quarter hours of AROME-PI 15 minutes too late**: a step of `short_term` ends at its
  `time_utc` (the end of its 15 minutes, as the API documents it); the card read it as its start, so the next rain, its amount
  and its end, the columns of the hours, the quarter hours of the Details page and the gust of the current hour came 15
  minutes late. The rain is now said from the end of the dry hour of the nowcast when AROME-PI starts it within that hour.
- **Home Assistant card, Mountain page**: the weather of a station whose altitude is not a multiple of the instance's grid (50 m by
  default) is drawn again. Since the instance snaps the altitude asked (2 420 m is read at 2 400 m), the integration took its answer
  for one of an instance older than `elevation` and drew no weather; the altitudes of a ski area made it the usual case.
- **Home Assistant card, the drawn sky said rain in three ways**: the bar of the slices marked a quarter hour of AROME-PI
  that it calls dry (0.01 mm), while the veil of the rain left out the light rain that the drops and the rain tile count. One
  rule now, the tile's: a quarter hour rains when it names a precipitation or brings 0.05 mm at least, and the drops, the bar,
  the veil and the amount of each hour all follow it, as do the bars of the rain tile (lit before for any amount, dark for a
  drizzle without one) and the quarter hours of the Details page.
- **Home Assistant card, the rain tile lit the quarter hours that the radar sees dry**: after a dry hour of the nowcast, the
  bars of "Rain at" still lit the quarter hours of AROME-PI that end within that hour, while its head and the hours skip them.
  They stay dark now.
- **Point weather**: every hour of `hourly`, `medium_hourly`, `rain_hourly` and `/v1/points` is now the hour that starts at its time,
  as the schema said: the precipitation, its probability, the gust, the UV index, the radiation and the weather code, which Open-Meteo and
  AROME-OM give for the hour that ends at their time, were one hour late (a shower showed an hour after it falls). The instant values do
  not move; the last hour of an answer has none of these amounts (`null`) (ADR 0080).
- **Météo-France sources**: a new connection to the Météo-France portal (`public-api.meteofrance.fr`) that is turned away, or not open
  after 3 s, is now tried twice more before the read fails. The portal turned away up to a third of the new connections from the server
  of this API at times (measured on 2026-12-10), which failed vigilance, overseas vigilance, lightning and observation reads one by one
  and opened their circuits. Applies to every collector that calls the portal directly; the gateway collectors keep their own policy.
- **Dependencies**: cap `opentelemetry-api` below `1.46.0` so FastAPI's telemetry middleware does not fail with `TypeError` on every request.
- **`GET /v1/point`**: `temp_hourly` no longer jumps where one forecast gives way to another. Where Open-Meteo takes over from
  the Météo-France models (+72 h), and where Open-Meteo goes from a run of ECMWF IFS to an older one (the runs of 06 and 18 UTC
  stop at +144 h: Paris went from 6.5 to 9.9 °C in one hour on 2026-12-16), the step between the two is spread over the six
  hours after the seam; the new `seams_utc` lists those hours, whose values are Vigie's.

## [1.6.0] - 2026-12-01

### Added

- **A second way to AROME for the maps** (ADR 0070): when a request to Météo-France's API portal fails (no answer, an error, or the
  budget of its key used up), the France grid of the wind, rain and cloud maps is read for 10 minutes from Météo-France's AROME
  packages on data.gouv.fr (the same model, run and grid, Licence Ouverte 2.0, no key), one GRIB2 message at a time by ranges of bytes;
  the frames are the same images (measured on the run of 2026-11-30 03 UTC: wind and clouds identical byte for byte, rain identical but
  for 0.01 to 0.04 % of the pixels, at the edge of a class). `second_source` of `GET /v1/health` says how much each map used it;
  `VIGIE_AROME_OPEN_DATA=0` turns it off. The ARPEGE grids, the rain every 15 minutes and the lightning have no second way.
- **The ASNR's notices of incidents in the French nuclear installations**: `GET /v1/nuclear/notices` lists them newest first, from the RSS feed of the Autorité de sûreté nucléaire et de radioprotection (Licence Ouverte 2.0), each with the ASNR's title, text, date and link as given (in French). The `site` a notice names (its position and, with `lat`, `lon` and `radius_km`, its distance) and the `ines_level` its text states are worked out by Vigie from the words and listed in `derived`; a notice that names no known site stays listed with `site: null`, and a text that states no INES level has `ines_level: null`, never 0. The sites are 29 (the 18 of EDF's reactors in operation, from EDF's open data, and 11 more from Wikidata) in `app/data/nuclear-sites.json`. This is not a hazard and never raises an alert: it is in none of the hazards, the frame or the Home Assistant integration (ADR 0079).
- **Beaches and ski areas outside France**: `GET /v1/beaches` and `GET /v1/ski/areas` list those of Belgium, Luxembourg, Switzerland, Austria, Italy, Spain, Andorra, Canada, Germany, Portugal, Greece, Croatia, the Netherlands, the United Kingdom, Norway and the United States too, from OpenStreetMap alone, with the heights of the lift stations from the Copernicus DEM GLO-90; each beach and area
  says its `country` (ADR 0067). The surf spots of these countries are not served:
  the surf verdicts wait for a swell whose commercial use is allowed. `GET /v1/ski/snowfall` gives the fresh snow of these ski areas too.
- **Home Assistant card, home page**: the clouds by level and the light to come in the strips of the hours and of the days
  (sketch C, chosen on 2026-12-01). Under the icons, three rows of small strokes give the high, middle and low clouds, more
  opaque as the sky is more covered, an hour each (3 hours in the days), as the rain; under the temperatures, a dotted line
  gives the solar radiation, grey to gold with its strength, its scale a clear sky at noon in the season, for the peaks of
  light of each day (solar panels); the hours write each day's peak in W/m². They come from `sky_hourly` (14 days) when the
  instance gives it, else from the hours (72). The card is one row higher for them: 824 px, 13 rows of the sections view
  (760 px and 12 rows before).
- **Travel health**: `GET /v1/travel/health` and the `health` of `GET /v1/travel/{country}` now carry the CDC's (U.S. Centers for
  Disease Control and Prevention) Travel Health Notices next to the ECDC's publications: `source: cdc`, `kind: travel_notice`, the
  title as given, the CDC's own `level` (1 to 4) and `level_text`, the date and the link, **never the text of a notice** (the CDC says
  some material of its sites belongs to third parties and a notice does not mark which; `summary` is `null`). The countries are
  matched by Vigie on the title (`derived`). The feed is asked once every 6 hours, and each agency has its own `state` in
  `agencies`; the CDC is `read: true`, with its commercial use `not_verified` (`app/commercial.py`).
- **Felt earthquakes around the Mediterranean** (ADR 0076): a second EMSC request reads the earthquakes of magnitude 3 and above of the last
  24 hours in a box from latitude 27 to 52 and longitude -12 to 46 (France, Iberia, the Maghreb, Italy, the Balkans, Greece, Turkey, the
  Levant), which the world feeds (4.5 and above) never listed. They are green hazards like any other (map, events, `GET /v1/earthquakes?min_magnitude=3`,
  watched points) but are never pushed over the WebSocket nor put in the CAP feed. At most 288 requests and about 0.8 MB a day;
  `VIGIE_ENABLE_EMSC_REGIONAL=0` turns it off. A point is no longer called `quiet` while this request is down.
- The warnings of Austria come from GeoSphere Austria itself (CC BY 4.0): the warnings of its meteorologists with the outlines of their municipalities, converted to WGS 84, and their German and English words, and its automated thunderstorm warnings by municipality; they can now be matched to a point. MeteoAlarm stands in when GeoSphere gives no answer.
- **The gusts and hail soon at many places** (`GET /v1/gusts-hail/soon`, ADR 0075): for up to 100 places in one request, the
  strongest gust and the hail diagnostic of each 15 minutes of the next hours (Météo-France's AROME-PI model, metropolitan France and
  Corsica, up to 6 hours), with the strongest gust, the hail level and when they come, for alerts such as "gusts of 85 km/h around
  15:30" or "hail possible". Read from the same gateway and cache as `short_term` of `/v1/point`; a covered place that cannot be read
  now is `unknown`, never calm.
- **The tropical cyclones of the western Pacific, the Indian Ocean and the southern hemisphere** (ADR 0077): the storms with a warning from the Joint Typhoon Warning Center, a source of the U.S. armed forces and **not the WMO's regional centre** for these basins, join the hazards (category `HURRICANE`, wind in km/h, the NHC's levels). Their forecast route gives `position` points and a `track` line (no cone), the date line is cut as for the NHC, and a storm GDACS also reports is one event with the JTWC's level. The feed is asked conditionally and each warning text once.
- The warnings of the Netherlands come from KNMI itself (its public weather warnings and the wind warnings of its coastal districts, CC BY 4.0, with polygons and the Dutch and English texts) when the instance has a key of the KNMI Data Platform (`VIGIE_KNMI_API_KEY`); MeteoAlarm stands in when KNMI gives no answer, and answers as before without a key.
- **The forecast clouds of the map** (`GET /v1/cloud/field`, `GET /v1/cloud/field/{level}/{stamp}.png`, ADR 0062): the low, medium and
  high cloud cover of Météo-France's AROME over France, one RGBA PNG an hour from now to +48 h (red the low, green the medium, blue the
  high cloud cover as `byte / 255 * 100`, alpha 255 where the model has a value, Web Mercator like the rain overlays), made in the
  background from one run, Licence Ouverte 2.0 with the run named. AROME over France only for now; `VIGIE_CLOUD_FIELD=0` turns it off.
- **The rain every 15 minutes** (`nowcast` of `GET /v1/rain/field`, ADR 0062): the rain of the next 6 hours at every quarter of an hour
  from Météo-France's AROME-PI (metropolitan France and Corsica, Licence Ouverte 2.0), as the same overlays in mm/h as the hourly rain
  (`/v1/rain/field/france_pi/{stamp}.png`, the stamp holding the minute), read from the portal while a visitor asked for the map
  (about 22 requests an hour). `VIGIE_RAIN_NOWCAST=0` turns it off.
- **Vigilances**: Norway, Finland, Ireland and Croatia are answered by their national services (MET Norway and NVE, the FMI, Met
  Éireann, the DHMZ), read from their own CAP feeds under the licences recorded in `SOURCES.md`; MeteoAlarm's copy stands in only
  when every national service of the country gives no answer. Finland's warnings now carry polygons and can be matched to a point
  (ADR 0066).
- **Avalanche warnings for Norway and Svalbard** (`GET /v1/avalanches`, `PointResponse.avalanche`): the daily warnings of NVE's
  Norwegian Avalanche Warning Service (varsom.no, NLOD) for its 46 forecast regions, found offline with NVE's outlines, in one
  request for the whole of Norway cached 30 minutes; `source=nve` forces it. NVE's words are kept, with its advice and mountain
  weather; the English edition leaves some long texts in Norwegian.
- **The bathing water of the overseas departments** (`GET /v1/sea/places?type=bathing`): the monitored coastal bathing sites of
  Guadeloupe, Martinique, Guyane, La Réunion and Mayotte, with the class of their water over the four years 2021 to 2024, from the
  same file as metropolitan France ("Qualité des sites de baignade", TACCT, Licence Ouverte 2.0): 194 sites (87 in Guadeloupe,
  59 in Martinique, 8 in Guyane, 19 in La Réunion, 21 in Mayotte; 118 excellent, 41 good, 21 sufficient, 12 poor, 2 not classified),
  so the catalogue holds 4,265 places. They are the only places of the catalogue overseas. `tools/build_places.py --bathing-only`
  reads the bathing sites again and keeps every other place as it is.
- **The hourly history of each source** (ADR 0069): the reads, failures, outages, requests and last error of every source are
  written by UTC hour in the database (every 5 minutes, kept 400 days, `VIGIE_PROVIDER_HISTORY_KEEP_DAYS`).
  `GET /v1/providers/{provider_id}/history?hours=48` answers the hours of one source, `GET /v1/providers/month?month=YYYY-MM` every
  source over a month. `GET /v1/health` lists the open circuit breakers (`providers_summary.circuits_open`, and
  `france_circuits_open` for the sources that serve France) and when the history was last written (`provider_history`).
- **The radar outside France** (ADR 0068): `GET /v1/radar/europe` and `GET /v1/radar/north-america` list the images of two more
  mosaics a vigie-meteo gateway draws in the same classes and colours as Météo-France's, and `/v1/radar/{area}/tiles/...` relays
  their tiles: the composite of the radars of Europe of EUMETNET OPERA (CC BY 4.0, every 5 minutes, its strongest echo turned into
  rain) and ECCC's mosaic of the radars of Canada and the United States (every 6 minutes). Outside France and the overseas grids, a
  point of these grids gets that radar in `rain_nowcast.radar_tile_url_template` of `/v1/point`.
- **Rain of every hour of the forecast** in `GET /v1/point` with `compact=false`: `rain_hourly` gives the precipitation (mm)
  of each hour from the hour in progress up to the 14th day, for a chart of the rain of each day. The hours of `hourly` come
  first (the Météo-France models in France); Open-Meteo's hourly part, now asked over 14 days at the same weight (1.8), gives
  the later ones, and only its first 72 hours are kept whole. An hour no source gives is null, never 0.
- **The rain soon at many places** (`GET /v1/rain/soon`, ADR 0063): for up to 100 places in one request, the 5-minute steps of the
  rain of the next minutes (Météo-France PIAF over metropolitan France and Corsica, Météo-France's radar extended by Vigie in
  Martinique and Guadeloupe) and when a wet step starts and ends in them, for alerts such as "rain in 12 minutes". Read from the
  same sources and caches as `rain_nowcast` of `/v1/point`; a covered place that cannot be read now is `unknown`, never dry.
- **The tide gauges of Norway and the United States on `GET /v1/stations/sea-level`** (ADR 0072): Kartverket's permanent gauges
  (32 with a level on 2026-11-30), with Kartverket's predicted tide for the same time and the surge (the level minus that prediction,
  calculated by Vigie), and the active gauges of NOAA CO-OPS (239 on 2026-11-30, preliminary data), both against mean sea level,
  read for every gauge at once (every 10 minutes for Norway, every 6 minutes for the United States).
- **Sea level measured by the tide gauges of other countries** (ADR 0072): `GET /v1/stations/sea-level?bbox=` lists the latest
  water level of each tide gauge of the national services of Denmark (DMI, DVR90; 106 gauges on 2026-11-30) and Finland (FMI, the 14
  gauges, the theoretical mean water), in metres against the reference the service names (`datum`), read once every 10 minutes for every
  client; `VIGIE_SEA_LEVEL_NETWORKS` chooses the networks. Nothing is computed but the unit and the age of a measure.
- **Fresh snow of the ski areas**: `GET /v1/ski/snowfall` gives, in one answer, the snowfall forecast of the next 24 and 48 hours at
  the top of every ski area of `GET /v1/ski/areas`, and when the snow starts and ends, for alerts such as "15 cm of fresh snow in
  48 hours"; read once an hour in batches from the vigie-meteo gateway (Météo-France AROME, ARPEGE) and a self-hosted Open-Meteo only,
  never the public API, with an `ETag` (ADR 0074).
- **Clouds and sunlight of every hour of the forecast** in `GET /v1/point` with `compact=false`: `sky_hourly` gives the low,
  middle and high cloud cover (%) and the mean solar radiation (W/m2) of each hour from the hour in progress up to the 14th
  day, from the same hours as `rain_hourly` (the Météo-France models first in France, then Open-Meteo's), with no request
  more: Open-Meteo's hourly part already asked them. A value no source gives is null, never 0.
- The warnings of Sweden come from SMHI itself (its impact-based warnings and messages, with polygons and the Swedish and English texts, passed unchanged as its terms ask); MeteoAlarm stands in when SMHI gives no answer.
- **The wind measured in Austria, Denmark and Finland** (`GET /v1/stations/wind`, ADR 0065): the latest 10-minute wind, gust
  and direction of the weather stations of GeoSphere Austria (TAWES), of DMI (Denmark, Greenland and the Faroe Islands) and of
  the Finnish Meteorological Institute, all CC BY 4.0, with their names; each network is read once per publication for every
  client. A Danish station says the height of its anemometer when it is not 10 m (`anemometer_m`).
- **The wind measured in Canada** (`GET /v1/stations/wind`, ADR 0065): the latest 10-minute mean wind, maximum and direction of
  the Canadian surface weather stations, from ECCC's SWOB observations (MSC GeoMet OGC API), with their names: one request every
  10 minutes for every station, only the properties read.
- **The wind measured in Germany** (`GET /v1/stations/wind`, ADR 0065): the latest 10-minute wind, gust and direction of the
  German weather stations, from the reports the DWD publishes on its open data server (CC BY 4.0), with their names: the listing of
  the folder every 10 minutes and each new file once. A station whose anemometer is not at 10 m says its height (`anemometer_m`,
  27 m on the Brocken, 36 m at Berlin-Dahlem).
- **The wind measured in the Netherlands** (`GET /v1/stations/wind`, ADR 0065): the latest 10-minute wind, gust and direction of
  KNMI's stations, on land, on the North Sea platforms and in the Caribbean Netherlands (CC BY 4.0), when the instance has a key
  of KNMI's Open Data API (`VIGIE_KNMI_API_KEY`); without it the network is off and `GET /v1/health` says why.
- **The wind measured in Switzerland** (`GET /v1/stations/wind`, ADR 0065): beside Météo-France's stations, the latest 10-minute
  wind, gust and direction of the SwissMetNet automatic weather stations of MeteoSwiss (CC BY 4.0), with their names and altitudes:
  one file for every station each time MeteoSwiss publishes it (every 10 minutes) and the list of the stations once a day. Each
  station says its network (`source`, ids such as `CH-ABO`), `networks` says how each network answered, and the credit names the
  networks shown. `VIGIE_STATION_NETWORKS` chooses the networks of other countries (all by default, `none` for none).
- **The official tide prediction of Norway and the United States on `GET /v1/tides?prediction=official`** (ADR 0073): Kartverket's
  prediction for a point of the Norwegian coast (north of 66 N too, where the model has no tide) and NOAA CO-OPS' at its harmonic
  station within 10 km, as the service published it (its heights, its high and low waters, its mean sea level), in place of the
  EOT20 model; `prediction` says which answered, or why the model did. Without `prediction`, the answer is the model's, as before.

### Changed

- **Home Assistant card, home page** (in France): the clock and the date head the page instead of the title, with the place
  and the time of the last reading beside them. Now has four gauges in colour beside it: the wind (a compass and its gust), the
  pressure (a dial, its trend and its word), the humidity (a drop) and the air quality (a ring); a band of the sky follows it:
  the course of the sun over the day, sunrise and sunset, the length of the day and its change from the day before, the UV on
  the WHO scale with the day's highest, and the moon (its phase drawn and its lit share, from a short series of Meeus). A wall
  screen adds the clouds by level and the freezing level to the row of the gauges. On a phone, now stands in a column beside
  smaller gauges, and the band holds on one line when the page would not fit. The gust to come leaves the home page (the days
  and Details say the gusts), and the wind of now takes the colours of its gauge.
- **Home Assistant card, home page**: the rain of the hours and of the days is drawn as small columns in the colours of the rain
  radar, on a logarithmic height (0.1 to 32 mm/h, one notch a class), instead of its figures: a column per quarter hour of the
  nowcast and of AROME-PI, then per hour; a column per 3 hours in each day (from `rain_hourly` when the instance gives it, else
  from the hours). The scale stands in the title of the days; a day with no hour known keeps its total in small. The strips of
  the hours and of the days scroll sideways over all of them (72 hours, 10 or 14 days; 24 hours and 7 days in view), with a
  finger or the mouse, without changing the page; their temperature scale covers all of them. The strip of quarter hours under
  the rain tile and the chance of rain of the days leave the home page (the first stays on Details), and the hours of sunshine
  of the days move to Details ("Sunshine · hours a day"); the columns of the days stay tinted by them.
- **Commercial use**: the alerts of Environment and Climate Change Canada (`eccc_alerts`) are marked allowed. The ECCC Data
  Services End-use Licence 2.1.1 grants their use "including for commercial purposes", the alert unaltered, the source
  acknowledged and no official status suggested (read on 2026-11-30).
- **Home Assistant integration 0.12.0**: the version installed by HACS and the Marketplace of Home Assistant moves from
  0.11.0 to 0.12.0, with the new home page, the rain in small columns, the strips that scroll and the clouds and light of the
  strips listed here for its dashboard card.
- **DWD ICON-D2 in the Netherlands** (ADR 0071): outside the box of PIAF, the weather of `GET /v1/point`, `/v1/snapshot` and the
  frame is also asked of ICON-D2 by its name, and its values are used where it has them: the current conditions and the 15-minute
  rain, today and tomorrow, the hours up to 48 hours ahead; the UV index and the later days stay `best_match`'s. `weather_provider`
  is then `Open-Meteo (DWD ICON-D2)`. Against the METAR of three Dutch airports over 21 days, the temperature of the current day
  was 0.13 to 0.30 °C closer than with ECMWF IFS, which `best_match` gave there. The weight of an Open-Meteo request now counts
  its models.
- **One time axis for the forecast maps** (ADR 0062): `GET /v1/wind/field` and `GET /v1/rain/field` give every step of the axis of the
  map, not one hour: every hour to +48 h over France (AROME), every 3 hours elsewhere (ARPEGE), from one run per level that the API
  makes in the background, step after step, instead of at the visitor's request. The wind answer keeps its shape (`image` is the step
  nearest to now) and gains `frames` for each level; the rain answer's `frames` are no longer the six lead times +1, +2, +3, +6, +12
  and +24 h. The requests to the portal are spaced out (30 a minute
  to the AROME API, 12 to ARPEGE and 12 to AROME-PI), shared with the lightning forecast, and counted in one budget: a new AROME run
  is about 340 requests with the lightning's, and the maps send about 3,700 requests a day in all (up to about 1,000 before).
- **The rain every 15 minutes is read from the gateway** (`nowcast` of `GET /v1/rain/field`, ADR 0062): with
  `VIGIE_METEO_GATEWAY_URL` set, each quarter of an hour comes from the grid the vigie-meteo gateway already keeps
  (`GET /v1/shortterm/grid`), so the map no longer asks Météo-France's portal for AROME-PI (about 22 requests an hour fewer); the
  portal is still asked when the gateway cannot give a step.
- **Self-hosted Open-Meteo, a late instance no longer sends requests to the public API** (ADR 0039, amended): when the
  instance does not answer in time, cannot be reached or is set aside, the answer already held for the same request (expired
  less than 30 minutes ago) is served, marked stale, instead of asking the public API; a single slow read no longer sets the
  instance aside (three in a row do). `GET /v1/health` and `GET /v1/providers` report each collector's use of the instance since
  the start (`self_hosted`: requests, late ones, held answers served, public requests and why), summed in
  `providers_summary.self_hosted_open_meteo`.
- **Countries with no source**: four countries a traveller often asks about now say why no warning is read there. Turkey: the
  terms of the MGM ask for its permission, and it publishes no open feed. Tunisia: the reproduction rights of the INM forbid passing
  its services on without its written agreement. Egypt: no terms found. Morocco: no feed found. The code `no_source` now also
  covers a country where none was found.

### Fixed

- **Open-Meteo Marine no longer looks down because of inland places** (`marine` of `GET /v1/point`): a place without sea is an
  answer (no marine data, kept 6 hours for its cell), no longer a failure of the provider. Places inland asked with `marine=true`
  used to open its circuit breaker, which then left the coast without sea data for a minute at a time.
- **The ski areas of France drawn as relations are listed** (`GET /v1/ski/areas`, `GET /v1/ski/snowfall`): the build left out the members of
  every multipolygon, so the 15 areas OpenStreetMap draws that way were missing, Chamrousse, Flaine, Le Grand Massif, Le Grand Sancy,
  Super-Besse and Les Portes du Soleil among them. France now lists 260 ski areas (245 before), 227 with lifts. Five of them, whose outline
  reaches France, were in the list of the other countries with only their lifts there (Avoriaz, Les Portes du Soleil, Espace Liberté,
  Champéry and Candanchú): they are listed once, as French, with the IGN's lifts of France (ADR 0049).
- **Vigilances**: `?country=` for a country with no source (Turkey, Morocco, Japan...) answers like a position in it, with the
  reason in `uncovered` (its `reason_code`) and `note`, instead of a 404; a code that is no country is still a 404. A service of
  the WMO registry that cannot be read says its own failure in `coverage` (a bot-detection challenge, a server that takes no
  connection) instead of the last error of another service.

## [1.5.0] - 2026-11-29

### Added

- Home Assistant card: the next solar eclipse the place sees (API ADR 0061): a line of the season the month before (the share of
  the Sun hidden, the times, and the clouds of the hour of the maximum in two bars, the ten past years and the 51 ECMWF scenarios),
  and an Eclipse view of the Place page with the Sun drawn at the maximum, the beginning, maximum and end, and the same bars.
- Home Assistant card: in Martinique, the gases of the stranded sargassum (Madininair): a line of the season when the H2S of a
  commune within 10 km is "medium" or more, and a Sargassum view of the Place page with every commune of the bulletin.

### Changed

- **Home Assistant integration 0.11.0**: the version installed by HACS and the Marketplace of Home Assistant moves from
  0.10.0 to 0.11.0, with the lines of the season and the Place views listed here for its dashboard card.

### Fixed

- **The Normal? page of the Home Assistant card fits a 300 px card**: on a phone's card its thermometer is shortened by what the
  page is measured over, as the home and Sea pages are (it ran 13 px over at 300 px in French, without the line of yesterday).
  The layout check of the online demo measures this page from 300 px.

## [1.4.0] - 2026-11-29

### Added

- **Rain of the next half hour in Martinique and Guadeloupe** (with `VIGIE_METEO_GATEWAY_URL`; `VIGIE_METEO_GATEWAY_OVERSEAS=0`
  turns it off): `rain_nowcast` of `GET /v1/point` and `GET /v1/points` gives six 5-minute rates and two quarter-hours from
  Météo-France's radar mosaic of the Antilles, moved by the vigie-meteo gateway along the motion of the showers of the last
  30 minutes, credited as "extended by Vigie". The new field `horizon_minutes` says 30 there (60 elsewhere); nothing is
  said beyond the half hour. The embedded frame, the zones of `/v1/dashboard` and the Home Assistant sensors of the hour
  stay unknown there; the Home Assistant card says "no rain in the next half hour" (ADR 0050).
- **Beaches and ski areas**: `GET /v1/beaches` lists the named beaches of France, overseas departments included (3,625, each by
  the sea or on a lake or a river), and `GET /v1/ski/areas` the named ski areas (245) with their lifts and the lowest and
  highest points they reach, from the IGN's BD TOPO and OpenStreetMap, nearest first around a point (ADR 0049).
- **The sunshine and the fresh snow of each day**: `daily[]` of `/v1/point` and `/v1/snapshot` gives `sunshine_h` (hours of
  sunshine, Open-Meteo's sunshine duration) and `snowfall_cm` (the model's snowfall sum), `null` when the model gives none (in
  France the first four days come from the Météo-France models through the gateway, the later days from Open-Meteo). The daily
  Open-Meteo request asks two more variables and still weighs one call. The dashboard card says the hours of sunshine under the
  icon of each day and tints the day by their share of the daylight; it does not draw the fresh snow yet.
- **Card demo**: the Map page, on answers recorded with those of the three places (every spot with its verdicts and its hour,
  the places of the French coast; `demo/data/map.json`). Its star keeps a beach in a list of the page for the visit, as the
  integration keeps it for an entry, and the Sea page follows it. MapLibre is the integration's, copied beside the card. The
  background is OpenFreeMap's, as in Home Assistant: the one other site the demo calls, which the page says. The weather of
  the towns and the wind are not recorded: the card leaves those layers out.
- **Card demo**: an online page shows the Home Assistant card without Home Assistant, on answers of the API recorded at three
  public places (a beach with two beaches on the Sea page, a mountain town with two ski stations on the Mountain page, a city
  far from France), in French or English, dark or light, at three widths (`demo/`, recorded by `tools/record_card_demo.py`,
  published on GitHub Pages from main by `pages.yml`, whose `fit` job also checks the Sea page of each beach).
- **Home Assistant card**: under the rain tile of the home page, the rain of AROME-PI's six hours by quarter hour, a bar per
  quarter hour with its end and the amount of the whole, when AROME-PI sees rain or snow in them (it opens Details; on a card
  too full it leaves out its words, then itself).
- Home Assistant card: the rain tile of the home page uses the amounts of AROME-PI. When the next hour stays dry but rain comes
  within six hours, it says when and how much ("Rain at 22:30", "0.8 mm until 23:00") and draws a bar per quarter hour up to
  the six hours; when it rains within the hour, the amount of that rain follows its strength. An API from before the amounts
  gives the tile as before.
- **The Map page of the dashboard card, its data** (Home Assistant integration, ADR 0048): the integration serves MapLibre
  GL JS 6.14 beside the card (`/local/vigie/maplibre/`, compressed; never loaded by the other pages), every spot of the
  instance with its verdicts and the figures of its hour (`vigie/card/map`), the places of the French coast
  (`vigie/card/places`, read once a day), and keeps the beaches of the Sea page for each entry in Home Assistant's storage,
  shared by every screen (`vigie/card/favorites`, `/set`, `/subscribe`). A beach of the Sea page can now be any spot of the
  instance, not only one within 60 km of the place.
- **The Map page of the Home Assistant card** (ADR 0048): every spot of the instance on a map, coloured by the verdict of
  the activity chosen (surf, kite, boat, shore fishing) as on the website, the best with the figure of their hour and the
  arrow of the tide, and, closer in, the bathing sites, ports, slipways, anchorages and dive sites of the French coast. A tap
  opens a sheet: the four verdicts and the hour of a spot, a star that keeps it among the beaches of the Sea page (6 at most,
  shared by every screen at once), and a button to its Sea page; the tab of the beach shown on the Sea page has the same
  star, and the editor reads and writes the same list. The background is OpenFreeMap's, in Home Assistant's theme; without
  WebGL2 or the Internet the page says it cannot draw the map.
- **The rain radar on the Map page of the Home Assistant card**, as on the website's map and the app's, a layer off at
  first: the last 35 minutes of the Météo-France radars over France, the Antilles, La Réunion or New Caledonia, the newest
  image shown, a button that plays them in a loop, a slider and the legend. The integration reads the instance's
  `/v1/radar/{area}` (`vigie/card/radar`) and relays the tiles through an authenticated view of Home Assistant, each kept
  once for every screen and asked at a pace a public server accepts.
- **The weather of the towns on the Map page of the Home Assistant card**, as on the website's home map: a pill for each
  town the background names in view (40 at most), with the sky and the temperature, a drop and the millimetres when rain is
  due within 3 hours, and the gust when the wind blows hard; a bar picks the moment (now, three coming hours, tomorrow
  morning and afternoon, the two days after); a tap opens the town's sheet (now, the rain of the hour, the next six hours,
  the day). A layers button at the top left of the map turns it off. The integration reads the towns from the instance's
  `/v1/points` (`vigie/card/towns`), one cell of the grid kept 15 minutes for every screen of the house, at the pace a public
  server allows (one request every 21 seconds, 24 an hour, a 429 waited for).
- **The wind on the Map page of the Home Assistant card**, as on the website's map, two layers off at first: the forecast
  wind drawn as moving trails (the instance's `/v1/wind/field` images, read once by the integration for every screen and
  fetched through an authenticated view of Home Assistant), stopped while the page or the tab is not seen; and the wind
  measured now by the Météo-France stations and the buoys, as badges in the colour of their mean with their gust, a tap
  opening their sheet. A legend under the map gives the hour and the colours of each (`vigie/card/wind_field`,
  `vigie/card/wind`).
- **The Mountain page of the Home Assistant card**: stations chosen in the card's editor (a name, a position on a map, the
  altitude of the base and of the top), shown as chips. For each: a sentence on the next snow or rain, the avalanche danger, the
  freezing level and the next fresh snow; the avalanche bulletin in force with its levels by altitude and the aspects of its
  problems on a rose; 24 hours at the top and at the base; 7 days at the top. The integration reads a station when a card asks for
  it (new WebSocket command `vigie/card/mountain`: `/v1/point?elevation=` at the top and at the base, `/v1/avalanches`), keeps it
  10 minutes and trims it to what the page draws. On a phone, the bar of the pages shows icons when the names do not fit.
- **The Place page of the Home Assistant card** (ADR 0057): in France, two views swiped left and right. Water: the nearest river
  station that measures a flow, its height and flow with their 48 hours and the flow against the median of its month, the flood
  warning of Vigicrues nearby, and the nearest groundwater well with where its level stands for the season. Risks: what Géorisques
  knows of the place, at the position first then in the commune, with the link to its report. The integration asks both routes
  through `vigie/card/place` (read once a day for the risks, every 15 minutes for the water), and the online demo shows it.
- Home Assistant card: on the Details page, the block by quarter hour draws the rain of AROME-PI as a bar per quarter hour,
  its height by the amount and its colour by the rate, with the amount of each rain over it ("3.4 mm", "snow · 0.8 mm"). The
  periods "rain until tomorrow noon" use these amounts too, so a rain that stays under 1 mm/h is said to be light. An API
  from before the amounts gives the strip of periods as before.
- **The Sea page of the Home Assistant card, beach by beach**: up to 6 beaches ticked in the card's editor (spots within 60 km),
  shown as chips; without them, the spot of `spot`. For the one shown: the tide, the coefficient and the water; six tiles (the
  waves and the state of the sea, the swell, the wind onshore or offshore, the time of the strongest current of the baïnes on
  the ocean beaches from Charente-Maritime to the Basque Country, the class of the water of the nearest monitored bathing site,
  the lifeguards in season or the sun); the verdicts of the activities hour by hour over 24 hours; the tide of 24 hours; the
  next hours every 3 hours. The integration reads a beach when a card shows it (new WebSocket command `vigie/card/beach`:
  `/v1/surf/spots/{spot_id}`, `/v1/point` with the sea, `/v1/sea/places`, `/v1/activities/{spot_id}`), keeps it 30 minutes
  (the bathing sites a day) and trims it to what the page draws. No flag of the beach: no open source gives it.
- **Home Assistant**: two sensors in the format of Home Assistant's own Météo-France integration, *Next rain* (the hour in
  Météo-France's words, `1_hour_forecast`) and *Weather alert* (one attribute per phenomenon, `"Vent violent": "Jaune"`), so
  that the cards written for it (the Météo-France weather card of HACF, Weather Plus Card) show Vigie's rain and warnings
  (ADR 0046).
- **Monitoring**: `GET /v1/health/live` answers `{"status": "ok"}` and reads no provider, database or archive, for a container health check that asks every minute (`GET /v1/health`, which takes about 70 ms to build, is unchanged); the image's own health check asks it too.
- **Four styles of weather icons on the dashboard card** (Home Assistant integration 0.9.0, ADR 0045): the icons are now the
  icon set of the Vigie family, the very drawings of the Meridien screen, with its twenty kinds of weather instead of ten (drizzle,
  heavy rain, freezing rain, showers by day and by night, heavy snow, snow grains, thunder with hail...), chosen for each weather
  code as the screen chooses them. The editor offers four styles (`icon_style`): Meridien, the screen's own shapes, the default;
  Line; Duo; Badge. Their colours follow the light or dark theme. `scripts/card_icons.py` draws them into the card, and a test
  checks that the card holds what it draws.
- **Seasonal lines on the dashboard card** (Home Assistant integration 0.7.0): avalanches, drought, pollen and forest fires are shown only when there is something to say. The strongest line is a pill of the home page (with "+n" for the others) that opens the Alerts page, where each line has its block: the danger of the avalanche bulletin on its five-step scale with its area, problems and end; the drought restrictions of VigiEau by kind of water (a watch without restriction is not shown); the pollen species reaching 1 grain/m³ over the next days, in a neutral colour since the CAMS model gives no health threshold; the forest fire danger of Météo-France from "moderate" (it is published from June to September, read by the integration once an hour from `/v1/forest-fire`).
- **Home Assistant**: the full reference of the integration in French, [docs/home-assistant.fr.md](docs/home-assistant.fr.md), linked from the English page, the French README and the short French install guide.
- **Home Assistant**: a short guide, [Install Vigie in Home Assistant](docs/install-home-assistant.md) (and in French), five steps
  with screenshots of the fresh-install test; the README opens with a "Start here" table.
- **The known risks of a place and the water near it** (ADR 0057): `GET /v1/risks/place` gives, for a position in France, the 12 natural
  and 6 technological risks of Géorisques' report with their status for the commune and at the position, the seismic zone, the radon
  class, the exposure to the clays and the Seveso sites within 5 km (no street address); `GET /v1/water/levels` gives the river stations
  within 20 km with their newest height, flow and trend, the 48 hours and the mean flow of the month of the nearest one that measures a
  flow, and the nearest groundwater well with where its level stands in the season (Hub'Eau). Both Licence Ouverte, no key.
- **The weather of a point at an altitude, and the freezing level of its hours**: `GET /v1/point?elevation=` (metres, -500 to
  9,000) computes the current conditions, the days and the hours at that altitude, the top of a ski area for instance; without it
  the weather stays the one of the forecast cell (about 5 km) at the cell's own altitude, which in the mountains can be hundreds of
  metres from the point's. `coordinates.elevation_m` repeats the altitude asked. The hours of `compact=false` give
  `freezing_level_m` (iso 0, Open-Meteo's, also in France where the Météo-France models have none); the hourly Open-Meteo request
  asks one more variable and weighs 1.8 calls instead of 1.7.
- **The weather of several places at once**: `GET /v1/points?at=lat,lon&at=…` answers, for 1 to 40 places, the weather block of
  `/v1/point` at each (current conditions, rain of the next hour, `hours` coming hours and `days` days), read from the same sources
  and caches, so a map can draw the weather icons of the towns it shows with one request (ADR 0047). Two places of one forecast
  cell cost one reading; a place whose weather cannot be read comes back without it, the others with theirs.
- **The pollen index of the French communes and the moisture of the soil** (ADR 0058): `GET /v1/pollen-index` gives, for a position in
  metropolitan France or Corsica, the official pollen index of the nearest commune of its department (Atmo France and the regional air
  quality associations, six levels per taxon, today and the next days, ODbL), and `GET /v1/soil-moisture` the moisture of the soil of the
  nearest 8 km cell of Météo-France's SIM2 chain, with its standardized index over 10 days against 1991-2020 and Météo-France's class (from
  "extremely dry" to "extremely wet"), Licence Ouverte 2.0. The "In season" block of the Home Assistant card shows the pollen index in
  France instead of the CAMS pollens (kept elsewhere) and the soil when it is drier or wetter than usual.
- **The rain steps give their start**: `rain_nowcast.start_utc` (`GET /v1/point`) and the zones' `rain_next_60m_start_utc` are the start of the first 15-minute step (UTC epoch seconds); with Météo-France PIAF it is also the start of the first 5-minute rate. A client no longer has to guess it from `server_utc`, which was one or two quarter-hours off when Open-Meteo's answer came from the cache. The Home Assistant sensor « rain in the next hour » gives it as the attribute `start_utc`.
- **The gases of the stranded sargassum in Martinique** (ADR 0060): `GET /v1/sargassum/gases` gives Madininair's daily bulletin of the
  hydrogen sulphide and ammonia measured at the sites of its sargassum network, with its level from "very low" to "very high", the sites
  nearest a position first (Licence Ouverte 2.0, no key). Elsewhere `outside_coverage`: Guadeloupe and French Guiana have no open feed of
  the kind, and neither Météo-France's stranding bulletin nor NOAA's experimental risk is used (see the ADR).
- **What the sea is made of, on the Sea page of the Home Assistant card**: the primary and the secondary swell of the hour with
  their height, period and direction, and the height of the wind sea (MFWAM, as before; drawn along the wind, the model giving it
  no direction), on a rose whose lines are as long as they are high, with the likely highest wave (1.86 times the waves). On a
  phone it stands in for the verdicts of the activities when the waves or the swell tile is touched, so that the page still fits the
  card; on a wide card it is at the top of the right column. The integration now passes the secondary swell and the height of the
  wind sea of each hour to the card. The check that the pages fit the card measures it too. The recorder of the online demo loads
  again (`kept.py` needed two more stand-ins) and records the snow on the ground of the Mountain page.
- **Rain of each quarter-hour up to six hours**: in France, `short_term` of `GET /v1/point` carries the amount of precipitation
  Météo-France's AROME-PI forecasts for each 15 minutes (`steps[].rain_mm`, mm, the mean of a block of about 4 x 3 km) and a
  summary (`rain`: total, wettest quarter-hour, first quarter-hour with at least 0.1 mm), read from a vigie-meteo gateway that
  keeps these amounts. With an older gateway both are null.
- **The snow on the ground from the base to the top** (ADR 0053): `GET /v1/snow/depth` gives, for a position in the 35 French massifs of
  the avalanche bulletins, the depth of Météo-France's snow model at the top, every 300 m between and at the base (flat ground, the day
  before), and the newest measure of the nearest snow station of Météo-France's network. Two open files of data.gouv.fr (Licence Ouverte
  2.0), read conditionally. The Mountain page of the Home Assistant card draws it as one bar per altitude on a fixed scale of 2 m (the
  next whole metre when deeper), the measure in blue at its own altitude.
- `GET /v1/point` has a `storms` block in France: the lightning that Météo-France's AROME model forecasts around the point for
  each of the next 48 hours, with levels and the stormy hours of the next day (ADR 0055; optional, with a Météo-France key). The
  Home Assistant card shows the sky by level (high, middle and low clouds) and these hours in its 48-hour block, and its home
  page says when a storm may come within a day.
- `GET /v1/towns/weather`: the conditions now (temperature, weather code, wind, gust, rain of the hour in progress) of a fixed list of 2,165 towns in one answer, for the pills of a map, read once an hour in batches from the gateway and a self-hosted Open-Meteo only, never the public API; `ETag` and 304, kept across a restart (ADR 0052, contract in `docs/towns-weather.md`).
- **Docs in French**: the architecture, the data sources, the embedded frame and the weather of the towns, each beside its
  English page (`docs/*.fr.md`), linked both ways; the French README now points to them.
- **The clouds of an eclipse beyond 48 hours** (ADR 0061): `/v1/sky/eclipses/{date}?lat&lon` gives `here.clouds_ensemble`, the
  cloud cover of the 51 members of the ECMWF ensemble at the hour of the maximum when it is within 14 days, and
  `here.clouds_past_years`, the cloud cover of the same hours around the same date in the last ten years (ERA5), at any date
  ahead. Both say the share clear (25 % or less), the share cloudy (75 % or more), the median and the 10th and 90th percentiles,
  never one made-up chance; a source that fails leaves a note. From Open-Meteo's free API, asked only for one eclipse at one place.
- **Home Assistant card**: on the Normal? page, what the nearest Météo-France station measured yesterday, in a line (lowest and
  highest, rain, mean wind, and the normals of the month at that station). The integration asks `/v1/climate/recent?days=1`
  every 3 hours where the normals cover the place; an instance without the route answers 404 and the page is as before.
- **Home Assistant**: a sensor **gap to the normal** (°C, a temperature difference): today's forecast maximum at the place minus
  the normal maximum of the month of the nearest Météo-France station, with a `verdict` (`heat_record`, `cold_record`,
  `above_normal`, `below_normal`, `near_normal`, the same judgement as the Meridien screen), the normals, the records of the month
  with their day and the station in its attributes, so that an automation or another screen can say "+2.7° above the normal".
  Unknown outside France and its overseas territories.

### Changed

- **Home Assistant integration 0.10.0**: the version installed by HACS and the Marketplace of Home Assistant moves from
  0.5.1 to 0.10.0, with everything listed here for the integration and its dashboard card since 1.3.0.
- **Memory and database**: a source keeps at most 4,096 answers in memory (one per place for the weather), the oldest
  refreshed going first; until now a source kept every place ever asked. The database sorts in memory with a larger
  cache: the 30-day summary of the warnings archive takes about 180 ms instead of 410.
- **Fourteen days of forecast instead of ten**: the non-compact `/v1/point` and `/v1/snapshot` (and so the weather of the
  Home Assistant integration) give 14 days. Open-Meteo is asked for 14 days, still one call (`app/collectors/weights.py`);
  in France the first days stay Météo-France's. The rain probability may be missing on the last days (the self-hosted
  Open-Meteo has it for 10 days). The compact profiles (the frame, `compact=true`) keep 5 days.
- **Connections to the providers**: each source keeps its HTTP client and its connections between requests, instead of a
  new client for every request (2.7 ms instead of 11.8 ms per request to the vigie-meteo gateway, measured from the
  container of the API). A connection the provider closed just as a request left is asked once more. The gateway sources
  give up a new connection that does not answer after 2 s and try once more (they waited 8 s); a self-hosted Open-Meteo
  gets the same 2 s, and is left aside 15 s instead of 60 when it cannot be reached.
- **Events**: `GET /v1/events` keeps its answer, already serialized, and serves it again while nothing it was made from has changed: no feed read again or expired, no warning in it ended, no simulation or watched-zone change. A world view of 4.9 MB took 117 ms to work out and write at every call; a kept one takes 0.3 ms (measured on synthetic data of that size, in the application only). The answer is the same byte for byte; `server_utc` and `fetched_age_s` are those of the moment it was worked out. A failing source is still asked again at every call, unless its circuit holds it back (an open circuit, or a WMO registry service waiting after its failures): then the answer holds until the source would be asked. `GET /v1/health` gains `events_cache` (kept, hits, misses, not kept, and why an answer was not kept or was dropped: the reason and the provider).
- **A calmer home page for the dashboard card** (Home Assistant integration): colour only where it says something. The
  temperatures keep the colour of their value, the rain its blue, a gust of 60 km/h or more its yellow or orange; the wind
  of "now", of the hours and of the days is no longer blue but in the colour of the text or grey. The wind of each day
  says its unit (km/h) and its gusts go on a line of their own ("gusts 25") instead of "13/25"; the rain of a day is a
  gauge, the same width every day, filled by its amount, above that amount. Where the day columns are too narrow
  for "↖ 28 km/h" (a phone), the wind of the day keeps its unit and leaves out its arrow (its direction is in the hours
  and on Details).
- **The home page and the Details page of the dashboard card, redrawn** (Home Assistant integration): the card has a fixed size, 760 px high (12 rows of the sections view), and a page longer than that scrolls inside it. The home page gives now with the strongest gust to come, the pressure and its trend, the air quality, the UV and the sun times, the rain of the next hour in 12 bars of 5 minutes (a tile that opens Details), the next 24 hours by 2 hours and the next 7 days (10 on a wall screen) as columns tinted by their sun, grey to gold and navy at night, with the current hour and today ringed; it no longer has a line of credits, which the other pages keep. The Details page gives the rain until tomorrow noon in a few periods, the next hour by 5 minutes, the next hours by quarter hour, 48 hours hour by hour and the chances per 3 hours, with rows for snow, strong gusts and hail only when a window has some. The warning pill of the header names its phenomenon ("Orange wind").
- **The Map page of the Home Assistant card: fewer dots, easier to read** (a coast such as Biarritz showed 27 at the zoom
  the page opens on): one spot in each zone of the map, the kept beaches first, then the best verdicts of the activity;
  the others, and their names, appear as the map is zoomed in. The spot of an open sheet is always shown.
- **Home Assistant card, Map page**: a card that has the Map page loads MapLibre and asks for the spots and the places of
  the coast once its data are drawn, when the browser is idle, so the page opens on them; the map itself is still made when
  the page opens, and a card without the page loads nothing more.
- **The Normal? page of the Home Assistant card** is a thermometer of the month: the cold and heat records of the month at the
  nearest Météo-France station with their day, the band of the normals and today's lowest and highest against them, each mark
  named; the answer says when the day is mostly milder or cooler at night or by day, and when it goes past a record of the month
  (not at a station that stopped measuring). Under it, the rain of the day against the record of rain in one day of the month.
  On a phone the gusts and the measured wind leave their room to the thermometer; wider, they stay on the right. The layout check
  of the online demo now measures this page too, from 340 to 720 px.
- **Home Assistant card, Map page**: the background draws the low zooms from the instance website's own copy of the base map
  (the whole world up to zoom 5, France and its overseas departments up to 8; vigie-web `docs/basemap.md`), a few times
  lighter than OpenFreeMap's, and OpenFreeMap's tiles for the others. The integration gives the card the website's style
  (`vigie/card/basemap`, kept an hour); an instance without that copy keeps OpenFreeMap's style, as before.
- **Home Assistant, after a restart**: the weather of the place, the tide, the normals, the spots and their verdicts, the Map
  page's overviews, the places of the coast and the towns' weather are kept on disk with the time each was read, and served at
  once after a restart of Home Assistant, then read again in the background; the entry no longer waits for the weather when
  the copy is less than an hour old. The places of the coast are served from the copy while they are read again each day.
- **Home Assistant, what the card keeps on disk**: each part has its own file in `.storage/`, written only when that part was read
  again, and without indentation; the weather of every 10 minutes no longer writes the spots, their verdicts and the Map page's
  overviews again (about 140 MB written a day before on a real Home Assistant, about 11 MB after, 13 MB more at most while a
  screen keeps showing the Map page). A copy written by the version before is read, and its parts written apart.
- **Home Assistant card**: on the integration's own path (`/vigie/maplibre`, used when the card cannot be copied to the `www` folder), the files of the Map page's MapLibre are sent compressed (about 0.44 MB instead of 1.67 MB) to a browser that accepts it; the copy in `www` already was.
- **Home Assistant, at the start**: the entry's platforms (sensor, binary sensor, event, weather) are loaded with the integration, so
  that Home Assistant does not queue them, nor the weather component, on its import executor when the entry adds its entities (on a
  real Home Assistant they came 20 s after the entry's first reads, with the entities of six other integrations).
- **Home Assistant integration**: at its start, the integration reads the warnings, the earthquakes, the experimental pre-alert and the weather together instead of one after the other, and the weather reads its point, tide and normals together, then the forest fire danger and the measured wind together. Only the warnings can still make the entry retry, and nothing is asked that was not asked before.
- **API**: `GET /v1/snapshot` and `GET /v1/geojson/hazards` answer with `Cache-Control: public, max-age=60, stale-while-revalidate=120`, in step with the 90-second cycle of the scheduler that reads the hazards.
- **The dashboard card appears with the others, also after a restart** (Home Assistant integration 0.8.0, ADR 0044): where the dashboards keep their resources in storage and the configuration has a `www` folder, the integration copies the card to `www/vigie/` (with a compressed copy) and lists it itself as a dashboard resource, like the cards of HACS, so a dashboard opened while Home Assistant starts no longer shows "Configuration error" until it is reloaded; elsewhere it is loaded as before. The card also keeps its last answer in the browser and draws it at once while it asks again (never an answer older than 30 minutes, and a request that fails shows its error); measured on 2026-11-24 it came 37 ms after the other cards on the local network and 230 to 350 ms after them on a mobile network. Removing the last Vigie entry removes the resource and the copy.
- **Wind and rain maps**: the images of `GET /v1/wind/field` and `GET /v1/rain/field` are kept on disk (`VIGIE_MAP_IMAGES_DIR`, by default `map-images` beside the database: `/data/map-images` in the Docker image) and read back at the start, so that a restart asks the portal nothing and the addresses of the images stay valid; with the scheduler on, the images of the next hour are made 5 minutes before the half past, for a map a visitor asked for within the last day, so that no visitor waits for them when the hour changes (1.4 s for the wind and 5.8 s for the rain at the first visitor of each hour, measured from a desktop computer). The same requests to the portal, sent a little earlier; a run that may be published at the half past is still asked then. `GET /v1/scheduler/status` gains `last_maps_prepare_utc`, `last_maps_prepared`, `last_maps_switch_utc` and `last_maps_error`.
- **The rain of the next hour is read at your own kilometre** (Home Assistant integration 0.6.0): the Météo-France PIAF rain is asked of the gateway on its own grid of 0.01 degree (about 1 km, `VIGIE_GRID_RAIN_NOWCAST_DEG`) instead of the 5 km forecast grid, so a shower smaller than the forecast cell is not missed. The Home Assistant sensor « rain in the next hour » also gives the twelve 5-minute rates (`rate_5m_mm_h`) and the nine slots of the former Météo-France API (`slots`: 5 minutes for the first half hour, then 10), in metropolitan France.
- **« Rain in N min » counts from now** (Home Assistant integration 0.8.1): the frame's `ZONE` field 16 (`rain_eta_min`) and the Home Assistant card count the minutes from the time of the frame (or of the card) to the first rainy step that has not ended, and skip a step already over (with Open-Meteo the first one always is). Before, they counted from the first step, so rain in a quarter-hour already over read as « it rains now ». The frame's nowcast (`ZONE` fields 16 to 18, `RAIN5M`) is now empty when the start of the steps is unknown. The nine 5-minute slots of the Home Assistant sensor start at `start_utc`.
- `GET /v1/snapshot` and `GET /v1/geojson/hazards` are served from bytes kept ready, like `GET /v1/events`. The scheduler works them out again every 90 s for the answers asked for within the last day. All three carry an `ETag` and answer `If-None-Match` with a 304. A request no longer writes the snapshot to SQLite; the scheduler does. `GET /v1/health` gains `ready_answers`.
- **Heights of the ski areas**: `foot_m` and `top_m` of `GET /v1/ski/areas` are now the ground at the lowest and the highest lift
  station, from the IGN's RGE ALTI, rather than the height of the lift lines in the BD TOPO, which stood about 6 m above the ground
  and more than 50 m away from it at a few stations (ADR 0059).
- **Surf overview**: the scheduler keeps `GET /v1/surf/overview` ready. It reads the two every-spot answers again a few minutes before they expire and works the overview out as soon as the hour turns, so that no visitor waits for it (the first visitor after an expiry or after the turn of the hour waited about 1.5 s of computing on a PC, 3.3 s measured on the server). Same cache entries and same requests as the route (at most 9 + 9 a day); nothing is read while nobody asked for an overview within the last day, and without `VIGIE_SCHEDULER=1` nothing changes.

### Fixed

- Home Assistant card: the gusts of the days (« raf. 16 ») stay inside their columns; they went 5 px past their bottom,
  across the ring of today's column. On a narrow card whose curves are already at their flattest (a pill of the season on
  two lines), the days leave that line out and the gusts stay on the Details page. The `fit` job of the card demo now
  also fails on a text under the bottom of its columns.
- **Card demo**: the card is drawn in Roboto for every visitor, as in Home Assistant. The demo serves the files and the
  declarations of Home Assistant's frontend (weights 400, 500 and 700, with their licence, in `demo/fonts/roboto/`) and loads
  them before drawing the card; a visitor without Roboto saw the Sea page of a phone's card go 16 px past its bottom, drawn in
  a wider font. No other site is asked for it. The `fit` job measures these files, on a machine without Roboto.
- **The home page of the dashboard card fits the card again on a phone, without a cut text** (Home Assistant integration): with Home Assistant's own line height (1.6) its blocks were taller than drawn, so the 760 px card scrolled and cut the wind of the days. The redrawn pages now set their own line height, the card measures its home page and flattens the curves of the hours and days by what is missing (at most 20 and 40 px), and on a narrow card "now" leaves out the gust of now, then the humidity, instead of cutting them (measured by the card too, for a longer word in English). The line under the rain tile goes on two lines rather than ending in "…" and its times drop the middle one when they have no room; on narrow columns the days are said by their name alone with smaller amounts, and the hours in English by the hour alone ("21", not "21:00"), so that no two columns touch; today no longer shows the gust of the hours to come when it is below the wind of the whole day ("33/24"); the wind of the days stays inside its columns on a wall screen; the card takes the whole width of a section (no half-width card that cuts its texts) and no longer stretches to the height of a panel view.
- **The home page of the dashboard card fits the card again from 300 to 380 px wide, and abroad its pill stays inside it**
  (Home Assistant integration): since the line of sunshine of the days, a pill of the season on two lines (the avalanches
  of a massif on a narrow card) made it scroll by 13 px, and by 3 px at 480 px; the curves of the hours and days may now be
  flattened by up to 26 and 52 px (20 and 40 before) when the page is measured too tall. Outside France, the pill "Official
  warnings not relayed here" went 30 px past the right edge at every width (its padding was added to its full width). A
  new job of the card demo workflow checks the home page at nine widths, at the three places of the demo, in French and in
  English.
- **The Map page of the Home Assistant card: no name under a pin** (seen on the coast of Hossegor): the names of the spots,
  of the bathing sites and of the background now keep clear of the pins and of the stars, placed below, above, left or
  right of their point where there is room; a name with no room is left out until the map is zoomed in.
- Home Assistant card: the Sea page with several beaches fits a phone's card. The row of their tabs left it 10 px over once
  the tide, the rows of the activities, the cells of the table and the gaps had given back all they can; the tabs, then the
  tiles, now give back the rest by their padding, only when the page is measured too tall. The words of the tiles are
  measured to the fraction of a pixel (`scrollWidth` missed « pas tous les jours » cut by half a pixel at 720 px), and the
  shorter words cover the lifeguards and the class of the water too (« Lifeguarded beach » and « class over 4 years » were
  cut in English).
- Home Assistant card: on the Sea page of a phone's card, the hours above the activities stay inside it. In English, "13:00",
  the last of them, went past the right edge of a 340 px card with Home Assistant's own Roboto on Linux; when a quarter of the
  strip is under 30 px, they show the hour alone ("13"), as the next hours already do in narrow columns.
- **Home Assistant card, Sea page**: the star that keeps a beach sits in the tab of the beach shown, no longer beside the
  temperature of the water, where it cut a long name ("Plage de la Côte des Basques") on a phone and on a wide card. With the
  star, a beach alone has its tab too.
- **The images of the Map page of the Home Assistant card read whole**: the integration kept only the first pieces of an
  image of the forecast wind that came in several (3.8 kB of 188 kB on a real Home Assistant), and the card could not draw
  the wind's trails. It now reads every piece to the end, for the tiles of the rain radar too.
- **Dashboard card**: the wind tile of the Sea page says « Vent le long de la côte » (« Wind cross-shore ») again when the
  wind blows along the coast. The API says `cross-shore` and the card looked for `cross_shore`, so it said only « Vent ».
- **The days of the overseas territories keep today in the afternoon**: AROME Outre-mer gives a day only when its 24 hours are in the series, so in the afternoon at the place it no longer gives today, and Open-Meteo's today, which stood in for it, was dropped as yesterday's. The days started with tomorrow (Martinique, 28/11/2026, from about midday at the place); today is now Open-Meteo's until the next run covers it.
- **Docs**: the PIAF rain nowcast is said to reach up to +90 min, as served, instead of +60 min.
- **PIAF forecast tiles**: a new run every 5 minutes draws the same times again, but a tile was kept an hour by browsers
  (`immutable`) and with no time limit in memory, so the map could show the rain of an old run. `tile_url_template` of
  `GET /v1/radar/france/nowcast` now holds the run (`?run=`); a tile is kept in memory under its run and is immutable only
  when asked with the run that drew it (a vigie-meteo gateway that names it in `X-Piaf-Run`), otherwise cached a minute.
- **The four 15-minute rain steps say which quarter-hours they are**: `rain_nowcast.mm_per_step` (`GET /v1/point`), the zones' `rain_next_60m`, the frame's `RAIN5M` and `ZONE` fields 16 to 18 and the Home Assistant sensor « rain in the next hour » were described as "the next hour". With Météo-France PIAF they are the hour from the current 5-minute boundary on. With Open-Meteo (outside France, and in France when PIAF gives no full hour) each value is the sum of the 15 minutes before its time: the first step is a quarter-hour already over, the one that ended when Open-Meteo answered, and an answer kept in cache can make it one quarter-hour older (two through the Météo-France gateway). The values themselves do not change.
- **Radar tiles**: fewer 503s. A connection the gateway closed just as a tile request left is asked once more, a
  new connection that does not answer is given up after 2 s and tried once more (it waited 8 s), and a connection is kept
  30 s instead of 5 (the gateway keeps it 75 s, vigie-meteo#21).
- **The times of an eclipse agree with the IMCCE's within 2 seconds** (ADR 0061): they were 1 to 16 s early. delta-T is now the
  IERS's (measured, predicted about a year ahead, then extrapolated, said in `delta_t_basis`) instead of the one NASA's pages
  extrapolated years ago (71.4 s for 2026-08-12, 69.17 s measured), and the times are UTC (TT minus 32.184 s and the leap seconds)
  instead of UT1. `greatest_utc` and `delta_t_s` become Vigie's; `delta_t_nasa_s` and `tt_minus_utc_s` are added.

## [1.3.0] - 2026-11-22

### Added

- **Recreational craft design categories on the activity verdicts (`GET /v1/activities/{spot_id}`, `GET /v1/activities/overview`)**: an optional `boat_category` query parameter (`A`, `B`, `C` or `D`, EU Directive 2013/53/EU) adjusts the Beaufort wind, gust and significant wave height thresholds of the `boat` verdict while keeping the existing general boat rule when omitted.
- **Official CAAML v6 avalanche bulletins** (`GET /v1/avalanches` and `PointResponse.avalanche`) for regions with verified CC BY 4.0 open-data licences: **SLF Switzerland & Liechtenstein** (`slf_avalanche`, `aws.slf.ch/api/bulletin/caaml/en/geojson`, CC BY 4.0) and **Avalanche.report Euregio Tirol / Südtirol / Trentino** (`euregio_avalanche`, `static.avalanche.report/bulletins/latest/EUREGIO_en_CAAMLv6.json`, CC BY 4.0 DEED), matched offline against bundled CC0 1.0 EAWS micro-region boundaries (`app/data/eaws-euregio-regions.geojson.gz`). Both collectors use a 30-minute TTL with conditional `ETag`/`If-None-Match` (`304 Not Modified`), make zero upstream calls outside verified coverage, treat expired/off-season bulletins as `confirmed_none` (`max_danger_level: null`), and remain strictly informative (`local_alert_level` unchanged).
- **Live comparison of a CANDHIS wave buoy against the MFWAM forecast (`GET /v1/surf/spots/{spot_id}/buoy?compare=true`)**: when `compare=true` and the nearest buoy has a current record (`status` is `ok`), `comparison` compares the buoy's measurement with the spot's MFWAM wave forecast at the nearest hour within 30 minutes (`model_wave_height_m`, `height_diff_m`, `height_ratio`, `model_wave_period_s`, `model_swell_height_m`, `model_swell_period_s`, `model_swell_from_deg`, `direction_diff_deg`).
- **Surf**: `GET /v1/surf/spots/{id}/buoy` gives the latest record (significant height, period, direction at the peak, sea temperature) of the nearest CANDHIS wave buoy (Cerema, Licence Ouverte 2.0) that has a current one, with the date of the record (UTC), its age and the buoy's distance; `comparable` is true within 30 km. It needs a key (`VIGIE_CANDHIS_API_KEY`, asked of the Candhis team, sent in a header and never shown): without one the route says `not_configured` and `GET /v1/health` lists the source in `disabled_sources`. CANDHIS is read with three requests an hour at most (150 a day allowed), whatever the number of clients.
- **Climate normals and records of Météo-France (`GET /v1/climate/normals`, Licence Ouverte 2.0, ADR 0027)**: the monthly normals (1991-2020) and the records with their day of the nearest Météo-France station that still measures, from the 1,578 bundled "Fiches climatologiques" (France and overseas, built by `tools/build_climate_normals.py`, no request to a provider); give `tmax`, `tmin` or `rain_mm` to get the difference with the normal and whether the record of the month is beaten.
- **Expanded surf spot catalog, 360° coastal shelter, SHOM seafloor categories, and Open-Meteo grid-cell deduplication (`GET /v1/surf/spots`, `GET /v1/surf/spots/{spot_id}`, `GET /v1/surf/overview`)**:
  - `app/data/surf-spots.json` grows from 51 to 171 surf spots and oceanic supervised beaches by recovering long beaches via Overpass geometry boundaries, merging distinct named beaches down to 250 m while keeping legacy IDs untouched, integrating GIP Littoral Nouvelle-Aquitaine oceanic beaches (`evidence[].kind="beach"`, `lifeguarded`), and enriching `bottom` / `seafloor_shom` (136/171 spots mapped) from SHOM *Natures de fond au 1/50 000*.
  - Each spot carries `open_water_sectors` and `open_water_width_deg` (20 km straight-line geometric ray-casting against OpenStreetMap coastlines and harbour breakwaters/groins), and each hour in `GET /v1/surf/spots/{spot_id}` adds `swell_sheltered` when primary swell arrives from an obstructed azimuth.
  - `SurfForecastCollector` deduplicates batch (`fetch_all`) and single-spot reads across spots that share the exact Open-Meteo model grid coordinates (`latitude`, `longitude`), cutting upstream requests by ~54% for marine (`meteofrance_wave`: 171 spots -> 78 grid cells) and ~16% for wind (`forecast`: 171 spots -> 144 grid cells) while keeping per-spot `surf-calibration.json` cell checks intact.
  - `app/data/meteofrance-coastal-stations.json` grows from 77 to 80 coastal Météo-France stations after rebuilding against the 171-spot catalog.
- **Historical French natural disaster decrees from GASPAR (`GET /v1/history/catnat`, Licence Ouverte 2.0)**:
  - Bundles the offline TACCT GASPAR extraction (`app/data/gaspar-catnat.json.gz`, built by `tools/build_catnat.py`) covering 34,875 communes across all 101 French metropolitan and overseas departments (`FR`, `GP`, `MQ`, `GF`, `RE`, `YT`) and 260,601 decrees (`1982-08-15` to `2025-07-09`) with zero runtime network requests.
  - Supports querying by WGS84 coordinates (`lat`, `lon`, matched to nearest commune centroid) or 5-character French INSEE `commune` code, filtering locally by `hazard_type`, `since_year`, and `until_year`, and paginating with `limit` (`0` for summary only) and `offset`.
  - Queries outside covered French territories or in uncovered overseas collectivities (`975`, `977`–`989`) return `status: "outside_coverage"` with `null` counts rather than fabricated zeros.
- **Global observed satellite rain**: `GET /v1/rain/observed` and `GET /v1/rain/observed/tiles/{stamp}/{z}/{x}/{y}.png` proxy keyless NASA GIBS GPM IMERG 30-minute observed precipitation tiles (zooms 0–6, CC0 / U.S. Government public domain, bounded in-memory LRU cache, strict frame allowlist, switch `VIGIE_OBSERVED_RAIN`; ADR 0043).
- **Home Assistant: a dashboard card ships with the integration** (ADR 0042): the weather, the warnings, the sea and the normals of the place on five pages (Home, Details, Alerts, Sea, Normal?) one swipes or picks in a bar, in French and English, dark and light, phone and wall layouts. Home Assistant loads it by itself (no resource to add); a page with nothing for the place is not shown. The integration also carries its brand images, and `tools/fake_instance.py --replay` serves recorded weather answers moved to now, which the new `card` job of the Home Assistant workflow uses to try the card in a real Home Assistant.
- **Home Assistant**: a CI job installs the integration in a Home Assistant that never ran, the way the documentation says,
  through Home Assistant's own screens (Add integration and its form, the entities, the card from the card picker), on the
  oldest Home Assistant `hacs.json` accepts and on a newer stable release, and fails on any error the integration logs. The
  fake instance now also replays the earthquakes near Biarritz, so the replay leaves no route of the integration unanswered.
- **Home Assistant: the weather of the place** (integration 0.5.0, ADR 0042): a new option, "Weather of the place and
  dashboard card", on by default, adds a weather entity (current weather and days of `/v1/point`, hours once the API gives
  them) and three sensors: rain in the next hour (unknown when one step is unknown, never 0), strongest gust of the next hours
  and next high tide. Three commands on Home Assistant's WebSocket (`vigie/card/entries`, `vigie/card/data`,
  `vigie/card/spots`) give a dashboard card what the entry has read, with the measured wind of the nearest Météo-France
  station, the normals of the month and the verdicts of a spot nearby. Unticked, the entry reads the warnings and the
  earthquakes only.
- **Météo-France avalanche-risk bulletins (BRA) for the French massifs** (`GET /v1/avalanches` and `PointResponse.avalanche`): a third source, `meteofrance_bra`, after SLF and Euregio. The 35 massifs of the Alps, Corsica and the Pyrenees are matched offline (`app/data/meteofrance-bra-massifs.geojson.gz`), the bulletin of a massif is read once every 30 minutes (Licence Ouverte 2.0, `DPBRA/v1`) and returned in French with the danger by elevation band, the exposed aspects, the typical avalanche situations (derived: codes 3 and 5 not confirmed), the activity and snowpack texts and the next-day outlook. It needs `VIGIE_METEOFRANCE_API_KEY`: without it the source is listed in `disabled_sources` and a point in a massif answers `status: unavailable`. `?source=meteofrance` forces it.
- **Probabilities of rain, snow, gusts, hail and storm from Météo-France's ensemble forecasts** (`probabilities` of `GET /v1/point`, source `meteofrance_ensemble`, optional, with `VIGIE_METEO_GATEWAY_URL`): in metropolitan France and Corsica, PE-AROME gives, in windows of three hours up to 51 hours, the probability that the rain reaches 1 mm and 5 mm, that snow reaches 1 mm, and the probability of a gust over 30 and 50 knots, of hail and of a strong shower or thunderstorm; PE-ARPEGE gives, in windows of 24 hours up to 96 hours, the probability that the rain reaches 1, 5, 10 and 20 mm (counted among its 35 members by the gateway). `rain_peak_next_24h` is the most likely three hours of the next day. The compact profile keeps the next 24 hours of PE-AROME; `compact=false` gives all. A model forecast: never part of `local_alert_level`, never an official warning; `daily[].rain_probability_pct` stays Open-Meteo's and is not merged with these. Licence Ouverte 2.0, read in the licence document of each API ([ADR 0032](docs/decisions/0032-ensemble-probabilities-from-meteo-france.md)).
- **Forest fire danger** (`GET /v1/forest-fire`, optional, with `VIGIE_METEO_GATEWAY_URL`): Météo-France's "Météo des forêts", four levels for the two days after the publication, for the department of a position in metropolitan France and Corsica. Seasonal (June to September): the rest of the year `status` is `out_of_season`, a normal state with no error. ADR 0035.
- **Weather of the overseas territories from Météo-France's AROME-OM** (optional, with `VIGIE_METEO_GATEWAY_URL`; `VIGIE_METEO_GATEWAY_OVERSEAS=0` turns it off): for a point in Guadeloupe, Martinique, Saint-Martin, Saint-Barthélemy, French Guiana, La Réunion, Mayotte, New Caledonia, the Society, western Tuamotu or Austral islands, `GET /v1/point` takes the current conditions (temperature, humidity, wind, gusts, pressure, rain of the hour) and the complete local days from the model through the vigie-meteo gateway, credited to Météo-France; the rain probability, the UV maximum, the later days and the hourly cloud cover stay Open-Meteo's. The weather code is worked out by Vigie from the rain and the cloud cover (the model gives none) and the credit says so. Outside the windows, or when the gateway fails, Open-Meteo's public API gives the weather as before (ADR 0033).
- **Radar of Météo-France over France** (`GET /v1/radar/france`, `GET /v1/radar/france/tiles/{epoch}/{z}/{x}/{y}.png`, source `meteofrance_radar`, optional, with `VIGIE_METEO_GATEWAY_URL`): the rain the radars of Météo-France measured over metropolitan France (`DPRadar`, mosaic `LAME_D_EAU`, 500 m), one image every 5 minutes, the last three hours kept, as 256 px Web Mercator tiles drawn by the vigie-meteo gateway and relayed here (immutable, cached for a day), with the dates of the images, the area, and the intensity classes and their colours. For a point in France, `rain_nowcast.radar_tile_url_template` now points to the newest image (a path relative to this API, instead of RainViewer's URL, which stays outside France when it is on) and the credit is Météo-France's. Licence Ouverte 2.0 (`allowed` in `app/commercial.py`). Not a forecast, not for safety (ADR 0030).
- **Radar of Météo-France over the Antilles, La Réunion and New Caledonia** (`GET /v1/radar/{area}` and `GET /v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png` with `area` `france`, `antilles`, `reunion` or `new-caledonia`; `DPRadar` mosaics `ANTILLES`, `REUNION`, `NOUVELLE-CALEDONIE`, same product as the metropolitan one,
  read and drawn by the vigie-meteo gateway, which must be updated first): for a point inside the grid of one of them (including Mauritius, in La Réunion's),
  `rain_nowcast.radar_tile_url_template` now points to that area's newest image, with Météo-France's credit. Guyane, Mayotte, French Polynesia and
  Saint-Pierre-et-Miquelon have no radar mosaic in `DPRadar`. Same licence as the metropolitan mosaic (ADR 0037).
- **Offshore buoys of Météo-France** (`GET /v1/sea/buoys`, source `meteofrance_buoys`): the latest hourly record of the moored buoys of Météo-France (`DPObs/v2/bouees`; 10 buoys on 2026-11-16, in the Mediterranean, the Bay of Biscay and off the Antilles): significant wave height, mean period and direction, sea and air temperatures, wind and gust, sea-level pressure, with the date and the age of the record. Nearest first with `near_lat`, `near_lon` (and `radius_km`). Read at most every 30 minutes with `VIGIE_METEOFRANCE_API_KEY`; without it `status` is `not_configured`.
- **Hail, gusts, reduced visibility and type of precipitation of the next hours** (`short_term` of `GET /v1/point`, source `meteofrance_shortterm`, optional, with `VIGIE_METEO_GATEWAY_URL`): in metropolitan France and Corsica, Météo-France's AROME-PI model in steps of 15 minutes up to 6 hours: the strongest gust, the hail diagnostic, the lowest visibility and the type of precipitation (rain, drizzle, snow, wet snow, rain and snow, freezing, ice pellets, snow pellets, hail) of each step, with a level worked out for gusts (60 and 90 km/h, ours), hail (8 and 16 kg/m2, Météo-France's own thresholds) and visibility (under 1,000 and 200 m, ours) and the first moment each is reached. A model forecast, **not an official warning**: never part of `local_alert_level`, credited to Météo-France, licence not verified (ADR 0031). The compact profile (the default) carries the levels and the credit, with an empty `steps`; `compact=false` adds the 24 steps.
- **The last days a station measured** (`GET /v1/climate/recent`, optional, with `VIGIE_METEO_GATEWAY_URL`): minimum, maximum and mean temperature, rain of the day, mean wind and highest gust of the last days (up to 14) at the nearest Météo-France station that still measures (the stations of `GET /v1/climate/normals`, then the next two when it has none), from the daily climatological data of Météo-France through the vigie-meteo gateway, with the mean of the month to set them against. A measure Météo-France marks doubtful is left out and named. France and overseas. ADR 0034.
- **Official Météo-France vigilance of the overseas territories** (`GET /v1/vigilances?country=GP|MQ|GF|RE|YT|MF|BL|PM|PF|NC` and position queries there): the same routes, Vigie levels and archive as for France, read from the other entry points of `DPVigilance/v1` with the same key (`vigilanceom/flux/dernier`, `polynesie/…`, `ncaledonie/…`; at most three requests every 5 minutes). A warning covers its territory (the sub-zones have no published shape). The cyclone colours are listed without a Vigie level. Switch off with `VIGIE_METEOFRANCE_VIGILANCE_OVERSEAS=0` (ADR 0036).
- **Official Météo-France vigilance collector (`DPVigilance/v1`) and configurable Open-Meteo URLs**:
  - When `VIGIE_METEOFRANCE_API_KEY` is set (`portail-api.meteofrance.fr`, Licence Ouverte 2.0), `GET /v1/vigilances` reads France's departmental and coastal warnings (`Vagues-submersion` included, with sub-daily `timelaps` slots and follow-up bulletins) directly from Météo-France (`meteofrance_vigilance`), deduplicating `Crues` against finer Vigicrues river sections and falling back automatically to MeteoAlarm if Météo-France is unreachable.
  - `VIGIE_OPEN_METEO_FORECAST_URL` and `VIGIE_OPEN_METEO_MARINE_URL` let `OpenMeteoCollector`, `OpenMeteoMarineCollector` and `SurfForecastCollector` query a self-hosted Open-Meteo instance instead of the public endpoints.
- **Storm surge benchmark and ML archive schema (ADR 0025)**: added the Météo-France / SHOM `HYCOM2D` GRIB2 decoder (`app/prealert/hycom2d.py`), a repeatable held-out benchmark against SHOM REFMAR tide gauges (`tools/measure_mf_surge.py`, measured report in `docs/measurements/mf-surge-2026-11.md`), and nullable `secondary_swell_*`, `wind_wave_height`, and `surge_m` columns in `surf_forecast_archive` with an idempotent schema migration, leaving runtime API responses unchanged.
- Added NOAA NDBC (`app/collectors/ndbc.py`, `noaa_ndbc`) keyless marine buoy collector reading `latest_obs.txt` (10-minute conditional cache with `ETag`/`Last-Modified` `304`) and `activestations.xml` (daily conditional refresh) alongside CANDHIS in `GET /v1/surf/spots/{id}/buoy`.
- **Rain over the next hour from Météo-France PIAF in France** (optional): with `VIGIE_METEO_GATEWAY_URL` pointing at a [vigie-meteo](https://github.com/Axellum/vigie-meteo) gateway, a point in France gets PIAF's 5-minute rain instead of Open-Meteo's 15-minute steps: `rain_nowcast.mm_per_step` and `rain_next_60m` hold their sums by quarter of an hour, the new `rain_nowcast.rate_5m_mm_h` and `ZoneWeather.rain_rate_5m_mm_h` the twelve 5-minute rates, and the frame's `RAIN5M` line carries them (same format). When the gateway does not give the twelve steps ahead, Open-Meteo's rain stays. The source is credited (`meteofrance_piaf`) and listed in `disabled_sources` when off.
- **Point hourly weather and air quality**: `GET /v1/point?compact=false` now exposes optional `hourly` (up to 72 hours), `pressure_history` (past 24 hours of sea-level pressure) and `air_hourly` (up to 72 hours of CAMS PM2.5, PM10, O3, NO2, dust and EAQI) across Open-Meteo, Météo-France AROME/ARPEGE and MET Norway fallback, while keeping compact `/v1/point`, `/v1/snapshot` and `/v1/embedded/frame` unchanged and within Open-Meteo call sobriety limits (ADR 0040).
- **European pollen observations and 4-day daily peak forecast from Copernicus CAMS via Open-Meteo Air Quality (`open_meteo_aqi`)**:
  - `GET /v1/point` now populates `air_quality.pollens` inside the CAMS Europe domain (`30.0° <= lat < 72.0°`, `-25.0° <= lon <= 45.0°`) with six species in `grains/m³` (`alder`, `birch`, `grass`, `mugwort`, `olive`, `ragweed`), observed `dominant_species`, and up to 4 days of daily peak concentrations (`derived`), riding inside the existing Open-Meteo Air Quality request (`1.2` weight in Europe, `1.0` outside, zero extra HTTP calls).
  - `GET /v1/pollens` exposes the pollen observation and daily peak forecast directly, sharing the `0.1°` 1-hour air quality cache with `GET /v1/point`, and returns `outside_coverage` with `pollens: null` and zero upstream calls outside Europe. Informative only: never alters `local_alert_level`.
- **Open-Meteo from a self-hosted instance first (ADR 0039)**: when `VIGIE_OPEN_METEO_FORECAST_URL`, `VIGIE_OPEN_METEO_MARINE_URL`
  or the new `VIGIE_OPEN_METEO_AIR_QUALITY_URL` points to a self-hosted Open-Meteo, the forecast, the sea, the surf spots and
  the air quality are asked there first, outside the public quota; the public API answers when the instance cannot be reached,
  fails or has no value for the place (`VIGIE_OPEN_METEO_PUBLIC_FALLBACK=0` turns that off).
- **Wind map**: `GET /v1/stations/wind?bbox=` lists the wind measured now (the latest 6-minute observation) by every Météo-France
  ground station of a box, strongest first, with its position, name and altitude; the 6-minute package already read for the
  coastal stations serves it, so no new request goes to Météo-France. Names and altitudes come from `POSTES_MF.csv`
  (`tools/build_station_names.py`).
- **Surf**: the forecast swell was measured against the CANDHIS wave buoys over 11 months (ADR 0022, `tools/measure_surf_error.py`, `docs/measurements/surf-error-2026-11.md`). The forecast follows the sea (correlation 0.93 to 0.96; root mean square error 0.38 m at 1 day against 0.92 m for persistence) and reads about 10 % low, and 12 % low over 3 m. One factor per spot lowers the held-out error by 38.5 % at 1 day and 25.2 % at 5 days, at 8 of the 19 spots that have a buoy within 30 km, but nothing is served on it: the API does not change, and building the correction is the owner's decision.
- **Surf**: `GET /v1/surf/spots/{id}?correct=true` multiplies the height of the whole sea (`hours[].waves.height_m`) by a factor found against a CANDHIS wave buoy, at the eight spots whose factor met the criterion of the measure (ADR 0023; the model reads about 10 % low there). Off by default (`VIGIE_SURF_CORRECTION=on` makes an instance apply it unless a request says `correct=false`). The model's value stays in `waves_model_height_m`, the new `correction` object says what was done or why not, and nothing else in the answer changes: not the swell, the rating, the best slot, the overview or the activity verdicts. The factor brings the forecast closer to the buoy, which can be 25 km from the spot.
- **Coastal weather stations and 6-minute wind observations for surf spots** (`GET /v1/surf/stations`, `GET /v1/surf/spots/{spot_id}/station`, `app/collectors/meteofrance_obs.py`, `app/services/stations.py`, `app/data/meteofrance-coastal-stations.json`): bundles the 77 open real-time Météo-France coastal stations within 35 km of the surf spots (`POSTES_MF.csv`, Licence Ouverte 2.0) and reads the 6-minute observations package (`DPPaquetObs/v1/paquet/infrahoraire-6m`, enabled via `VIGIE_METEOFRANCE_OBS_API_KEY` or `VIGIE_METEOFRANCE_API_KEY`) to report real-time 10 m wind speed, gusts, direction, relative wind regime (`offshore`, `cross-shore`, `onshore`), air temperature, humidity, pressure and 6-minute precipitation at the nearest station, with optional live comparison (`compare=true`) against the spot's hourly wind forecast.
- **Surf session windows, secondary swell power and angle, and optional tide and swell direction preferences (`GET /v1/surf/spots/{spot_id}`)**: each hour of a spot's forecast now includes the deep-water power and angle to the beach of the secondary swell (`secondary_swell_power_kw_m`, `secondary_swell_angle_deg`), the forecast lists the runs of consecutive daylight hours (`windows`) where the rating reaches at least half of what could be scored, and the caller can pass `best_tide` (`low`, `mid`, `high` or `any`) and `best_swell_from_deg` (0 to 359) to score the tide stage and the swell direction against them.
- **French drought restrictions from VigiEau (`api.vigieau.gouv.fr`, Licence Ouverte 2.0)**:
  - `GET /v1/drought` returns active drought zones, prefectural decree PDF links, usage restrictions (filterable locally by `water_type` `AEP`/`SUP`/`SOU` and `profile` `particulier`/`entreprise`/`collectivite`/`exploitation`), and per-resource `availability` (`available`, `confirmed_none`, `unavailable`) for a French coordinate (`0.02°` grid cache) or INSEE commune code (`409` `ZONE_LOCATION_AMBIGUOUS` surfaced as `status: "ambiguous_commune"`). Coordinates outside covered French territories (`FR, GP, MQ, GF, RE, YT`) return `outside_coverage` offline with zero upstream requests.
  - `GET /v1/drought/departments` serves departmental maximum drought levels across all 101 French departments from a single cached hourly fetch, filtered locally by `department`, `region`, and `min_level`.
  - `GET /v1/point` embeds an informative `drought` summary block when the coordinate is inside covered French territories without altering `local_alert_level`.
- **Forecast wind for a map**: `GET /v1/wind/field` gives the wind at 10 m forecast for the hour nearest to now by Météo-France's
  AROME (France) and ARPEGE (Europe, world), as three small PNG images (east and north components, about 120 to 280 KB each) that a
  map animates; `GET /v1/wind/field/{level}/{stamp}.png` serves them. Six requests an hour to the portal's WCS, with the key
  already used for the other Météo-France sources (ADR 0038). ecCodes is now behind one lock for every reader of GRIB2 files.
- **Map precipitation layers**: add global, Europe and France forecast precipitation overlays (`GET /v1/rain/field`, `GET /v1/rain/field/{level}/{stamp}.png`) from Météo-France AROME/ARPEGE WCS (`_PT1H`, Licence Ouverte 2.0, switch `VIGIE_RAIN_FIELD`) and relay Météo-France PIAF +1h rain nowcast Web Mercator tiles from the `vigie-meteo` gateway (`GET /v1/radar/france/nowcast`, `GET /v1/radar/france/nowcast/tiles/{epoch}/{z}/{x}/{y}.png`) (ADR 0041).

### Changed

- **Fires & near places**: added NASA FIRMS active fire detections from the last 24 hours to `near_places` on
  `WILDFIRE` alerts (`kind="fire"`, radius `VIGIE_NEAR_FIRE_KM`, default 50 km), returning `null` when FIRMS is off,
  unread or older than 24 hours, and carrying NASA's attribution and disclaimer on every response that includes them;
  hardened `FireService.nearby()` and `_current()` so empty readings return `null` and overdue partial reads carry
  `stale=true`.
- **Performance**: the hazards of the world are fused, annotated with their nearby places and written to the history once per
  reading of their sources, no longer on every request. While every source hands back the same cached list (and the watched
  zones, the recent fires and the simulation are unchanged), the last result is served again; the history's "last seen active"
  time is still refreshed once a minute. A warm `GET /v1/point` drops from about 18 ms to about 2 ms of work (profiled locally).
- **Weather of France from the Météo-France models** (optional, with `VIGIE_METEO_GATEWAY_URL`; `VIGIE_METEO_GATEWAY_WEATHER=0` turns it off): for a point in a box around metropolitan France and Corsica, the current conditions, the 15-minute rain and the first four days come from AROME and ARPEGE through the vigie-meteo gateway (pressure and weather code from ARPEGE, which AROME HD alone lacks) instead of Open-Meteo's public API, which keeps the rain probability, the later days and the hourly cloud cover. The UV index comes from Météo-France's PHEALTH model (`meteofrance_uv`, `DPPaquetENVIRONNEMENT`): the maximum of today and tomorrow, and the index of the current hour calculated from it and the height of the Sun. Both sources are credited and listed in `disabled_sources` when off; outside the box, or when the gateway fails, Open-Meteo's public API gives the weather as before (ADR 0028).
- **More points get PIAF rain**: the vigie-meteo gateway now reads one map of France per PIAF run instead of one series of requests per point, so the ceiling of points sent to it goes from 8 to 3,000 every 5 minutes per instance (`app/collectors/budget.py`).
- **Travel advice**: Smartraveller (Australia) is off by default, `VIGIE_ENABLE_SMARTRAVELLER=1` turns it back on. The protection
  of its server answers neither the TLS client of the image nor the addresses of hosting providers (measured on 2026-11-22), so
  every read timed out or was refused. Off, Australia is listed as not read with that reason (`ministries[].why_not_read`), and the
  source appears in `disabled_sources` of `GET /v1/health` instead of the providers.

### Fixed

- **Activities overview (`GET /v1/activities/overview`)**: allow `SpotActivities.place` to be `None`, matching `SurfSpot.place`, so spots without a matched locality are kept instead of failing Pydantic validation.
- **Tests**: the `card` job no longer fails now and then with "dark mode is None". Home Assistant skips applying its theme
  when its list of themes arrives before its configuration, and leaves `darkMode` unset until the next change; the job now
  changes the browser's colour scheme once the dashboard is drawn, which makes Home Assistant apply the theme asked, and says
  when that was needed.
- **Home Assistant**: the integration (0.5.1) is declared `cloud_polling` instead of `local_push`. By default it reads the public
  instance over the Internet and polls it; the push of `WS /v1/stream` only comes on top from an instance that runs its scheduler.
  Home Assistant shows this class on the page of the integration.
- **Coastal station observations switched to `DPPaquetObs/v2`** (`app/collectors/meteofrance_obs.py`): `GET /v1/surf/spots/{spot_id}/station` now queries `/public/DPPaquetObs/v2/paquet/stations/infrahoraire-6m` with the required `date` parameter (rounded to the latest publishable 6-minute slot, falling back 6 minutes on HTTP 404), parses `raf10` gusts alongside `v1` fields and accepts both JSON lists and GeoJSON payloads so existing `DPPaquetObs v2` portal tokens work without a separate `v1` subscription.
- **Short-term hazards (AROME-PI)**: the licence of the API is now verified: the licence document of the API on Météo-France's portal (read on 2026-11-18) names the Licence Ouverte Etalab 2.0, so the credit says "Licence Ouverte 2.0" again, the commercial-use line is `allowed` with that document as proof, and the ADR 0031 and the sources page no longer say "not verified". The levels and the kinds of precipitation are still worked out by Vigie.
- **Tests**: the test that compares the point answered with and without fire data no longer compares the server clock stamp (`server_utc`), which made it fail once in a while when a second passed between the two calls.

### Security

- **CORS**: any page may still read the API, but no longer with the browser's cookies. The API answered
  `Access-Control-Allow-Credentials: true` and echoed the origin of the page; it reads no cookie (the admin token is a header),
  but the site's account cookie lives on the same host, so a route trusting it later would have been readable from any page.
  The answers now carry `Access-Control-Allow-Origin: *` without credentials; the `Authorization` header still goes through.

## [1.2.0] - 2026-11-08

### Added

- **Surf**: `GET /v1/surf/spots` lists 51 surf spots of the French Atlantic and Channel coasts, built from OpenStreetMap (ODbL 1.0,
  `tools/build_spots.py`), each with the direction its beach faces, worked out from the coastline. `GET /v1/surf/spots/{id}?days=` gives
  the hourly forecast of one for 1 to 7 days: the swell of Météo-France's MFWAM model (Copernicus Marine, through Open-Meteo Marine),
  the wind, the tide (EOT20), and a rating of ours with every criterion and threshold shown, and the best slot of the next three days.
  The bottom of a spot and the tide and swell it works best with are not known and stay `null`. Not for safety.
- **Surf overview**: `GET /v1/surf/overview` gives every spot at once, for a map or a list: its current hour (swell, wind and whether
  it blows from the land, tide, the rating of ours in points) and its best slot of the next three days, as the page of the spot gives
  them. The swell and the wind of every spot are asked in one request each and kept 3 hours (at most 18 requests a day, whatever the
  number of clients), and a spot's page reads its swell from them.
- **Surf spot names**: a name OpenStreetMap misspells is corrected by a table of ours with its evidence (`tools/surf-spot-corrections.json`),
  and OpenStreetMap's name is kept in `osm_name`: "Plage de la Marbellla" is now "Plage de la Marbella" (id
  `biarritz-plage-de-la-marbella`).
- **Solar eclipses**: `GET /v1/sky/eclipses` lists NASA's solar eclipses of 2001 to 2100 (by default the next ten years) as NASA
  states them, and `GET /v1/sky/eclipses/{date}` gives one. With `lat` and `lon`, what that place sees: the contacts and the Sun's
  altitude at each, the share of the Sun hidden, totality or annularity and its length, the Moon on the Sun's disc from the first contact
  to the last, and, within 48 hours, the forecast clouds of the hour of the maximum. `GET /v1/sky/eclipses/{date}.geojson` draws the
  path, its central line and bands of the share hidden. Computed by Vigie from NASA's Besselian elements (bundled, no request) and
  checked against NASA's path table of the eclipse of 2 August 2027: 0.2 s on the times, 0.12 km on the limits
  ([the check](docs/measurements/eclipse-2027-08-02.md)).
- **Home Assistant: the level of each family of phenomena** (integration 0.4.1; 0.4.0 put fog in `other`): the maximum-level sensor gains a `by_family`
  attribute, `{"rain-flood": "red", "wind": "yellow"}`, with the families of the API (`GET /v1/families`); a test keeps the
  integration's table equal to the API's. One sensor per family is left for later.
- **An impact score and the families of phenomena for the events** ([ADR 0012](docs/decisions/0012-events-and-impact.md)): each event
  has an `impact` from 0 to 100 with its `impact_reasons` (official red 90, orange 60, yellow 20; earthquakes, cyclones, volcanoes,
  solar storms, tsunamis and GDACS alerts their own tables) and a `family` among sixteen (fog has its own). The strongest impact comes first;
  `min_impact=60` keeps what counts in a world view, `families=` filters, and **`GET /v1/families`** lists what each family holds.
- **`GET /v1/events`: events instead of lines** ([ADR 0012](docs/decisions/0012-events-and-impact.md)). The official warnings of one
  country, phenomenon and level whose periods overlap and whose areas are close (each within 300 km of another) are one event; the
  earthquakes of one sequence (100 km, 6 hours) are one; a tsunami goes with the official messages that carry its code; any other hazard
  is one on its own. An event has a short title of ours, its level, the number and names of the areas, its period and box, and the
  warnings and hazards themselves, untouched. `?country=` for one country, the world without; `compact=true` leaves the warnings out.
- **An archive of the official warnings** (`GET /v1/vigilances/archive`, `GET /v1/vigilances/archive/stats`): every warning a source
  lists when the instance reads it, in force or not, is kept once per message and area as `GET /v1/vigilances` served it (the issuer's
  words untouched), with when it was first and last seen, and filtered by country, area, source, phenomenon, level and period. `reads`
  says in which hours each source was read, so that a period without a warning is not taken for a period without danger. It sends no
  request of its own. `VIGIE_ARCHIVE_KEEP_DAYS` (0: keep everything) bounds it; `GET /v1/health` reports `vigilance_archive`.
- `tools/measure_archive.py`: what the archive takes in over a real day on a running instance; measured on 28-29 October
  ([report](docs/measurements/vigilance-archive-2026-10.md): about 1,300 new warnings and 4.8 MB a day for every served country).
- **The aurora** ([ADR 0013](docs/decisions/0013-aurora-estimate.md)): `GET /v1/sky/aurora` relays four more products of NOAA SWPC as
  SWPC gives them (the OVATION 30 to 90 minute forecast, the Kp observed, estimated and predicted for three days, the solar wind at
  L1, the geomagnetic messages of the last 72 hours, text untouched), and `GET /v1/sky/aurora.geojson` draws the OVATION grid as map
  bands. With `lat` and `lon`, Vigie's **own estimate** of the chance to see an aurora hour by hour over the coming night and its best
  window: magnetic latitude (IGRF-14 apex latitude, a bundled grid), Kp, darkness, Moon and forecast clouds, measured on past nights
  against the reports of people who looked ([the measure](docs/measurements/aurora-2026-10.md)). Marked as ours in `derived`; not an
  official forecast. The clouds ride in the daily forecast request a place already costs (the weight stays 1.0). New dependency:
  `astronomy-engine` (MIT).
- **Tides, computed by Vigie** from the EOT20 ocean tide model (DGFI-TUM, CC BY 4.0, bundled in `app/data`, 2.2 MB):
  `GET /v1/tides?lat=&lon=` gives the heights, the high and low waters with their ranges, the tide now and an estimated (unofficial)
  French coefficient; `GET /v1/tides/coast?bbox=` gives the tide now along the coasts of a box, for a map. No provider is asked. Measured
  before release against the criterion of [ADR 0015](docs/decisions/0015-tides-from-a-global-model.md), fixed beforehand: it holds in
  France (9 of 10 REFMAR ports) and fails in the United States (5 of 10 NOAA stations, inside harbours and bays); every answer says so.
  Not for navigation. The data is built by `tools/build_tides.py`, the measure is `tools/measure_tides.py`
  ([report](docs/measurements/tides-2026-10.md)).
- **The travel advice of five foreign ministries is read** (the United Kingdom's FCDO, the U.S. Department of State, Global
  Affairs Canada, Australia's Smartraveller and the Netherlands' NederlandWereldwijd), each from its open feed, whole, an hour
  at a time: the level in the ministry's own words, its text untouched, the date of its version and the time Vigie read it. The
  FCDO's 226 pages are read once and then only when they change, and kept in the database across restarts. The country codes and
  a common scale to compare the ministries are Vigie's, named in `derived`, never an official level; the areas inside a country
  stay text. Five new providers in `GET /v1/providers` (`travel_*`), licences and commercial use in `SOURCES.md`.
- **`GET /v1/travel`**: every ministry's level for each country and whether they disagree (Vigie's comparison on a common scale, not
  an official level), with the ministries that are not read and why (Germany, France). **`GET /v1/travel/{country}`**: every advice
  of one country with its text untouched, the FCDO's own history of changes, and the versions this instance archives from the day it
  first reads the ministries. The scheduler keeps them fresh in a loop of its own, every 10 minutes (a request only once an hour per
  ministry). [ADR 0014](docs/decisions/0014-travel-advice-side-by-side.md).
- **`GET /v1/travel/health`**: the latest publications of the ECDC on communicable disease threats (its epidemiological updates,
  threat and risk assessments and weekly threats report), each in its words, read from its RSS feeds an hour at a time
  (conditionally); the countries each one names are matched by Vigie (`derived`). `GET /v1/travel/{country}` carries the items that
  name the country. The WHO and the CDC are linked, not read (their terms, in `SOURCES.md`). A new provider, `health_ecdc`.
- The Vigie logo, an eye with an orange iris, at the top of the README (`docs/logo.svg`), the same as the
  website's.
- **Commercial use, per source** (`app/commercial.py`, a new section of `SOURCES.md`): for the paid Android app to come
  (the website and the API stay free), each credit says whether its terms allow commercial use (allowed, forbidden, not
  verified), with the pages read. A block of data takes the most restrictive status of its credits: everything that
  comes from Open-Meteo's free API is forbidden. A test fails when a credit has no line.
- `GET /v1/activities/overview` (ADR 0016): every surf spot's four activities in one request, for a list or a ranking: the headline of each (best verdict of the daylight hours of the next 24 hours, why it is not `good`, its best slot) and the verdict of the current hour, with the highest official coastal warning level (`coastal_level`) and whether the warnings could be read (`warnings`). The same rules and the same code as `GET /v1/activities/{spot_id}`, the kite's wind range asked for the same way (`wind_min_kn`, `wind_max_kn`). No request is added to a provider: it reads the two every-spot answers the surf overview keeps. A spot the wave model gave nothing for is left out. Not for safety.
- `GET /v1/activities/{spot_id}` (ADR 0016): for a surf spot, a verdict hour by hour (`good`, `possible`, `poor`) for surf, kite or wing or windsurf, boat and shore fishing, with the criteria behind it, the best daylight slot of the next 24 hours, the tide (high and low waters, estimated coefficient) and the official coastal warnings that cap it (red: everything `poor`; orange: the boat and the shore fishing at `possible` at best). Every verdict is a rule of Vigie, its thresholds in `rules` (a surf swell too small or too big, 0 points of the rating, makes the surf `poor`); the kite's wind range is asked for (`wind_min_kn`, `wind_max_kn`). No request is added to a provider: it reads the surf forecast's answers. Not for safety.
- `GET /v1/embedded/frame` takes `spot` (a surf spot id), `wind_min_kn` and `wind_max_kn`: the frame then carries the activities of that spot, a `SEA` line (spot, sun, tide, strongest coastal warning), an `ACT` line per activity (verdict, reason, best slot, 24 hours of verdicts) and the `CRIT` lines of the hour each verdict stands on. Decoders that skip unknown tags read the frame as before; without `spot` it does not change (contract: `docs/embedded-frame.md`, ADR 0016).
- `GET /v1/sea/places` and `GET /v1/sea/places/{id}` (ADR 0021): a catalogue of the places of the French coast, about 4,000, built once from open data and read from a bundled file (nothing is asked of a source when you ask): the ports with pleasure boats (Sandre, completed by OpenStreetMap), public slipways, anchorages and authorised mooring zones, dive sites (OpenStreetMap, ODbL) and the monitored bathing sites with the sanitary class of their water over 2021 to 2024 (TACCT from the Ministry of Health's results, Licence Ouverte 2.0). Filter by kind, by distance from a point (nearest first), by box and by a word of the name; paged. A catalogue, not a forecast: no fee, depth, state or authorisation is given, and the class of a bathing site is not the water of today. The three sources are `allowed` for commercial use in `app/commercial.py`; the file carries its own ODbL notice (`app/data/sea-places.NOTICE.md`).
- `marine.sea_surface_temperature_c` in `GET /v1/point?marine=true`: the temperature of the sea at the point, in °C, read from the same Open-Meteo Marine request as the waves (one more of its 9 variables: no extra request, weight unchanged). It is a value of an ocean model for a cell of about 8 km, not a measurement at the beach, and it is `null` where the model has none or gives a value that cannot be sea water. A point with this temperature and no wave still gets a `marine` block. The credit of the Copernicus Marine service joins the others when the temperature is given. Not for safety.
- `GET /v1/surf/buoys`: the nearest CANDHIS wave buoy of each surf spot and its distance (calculated by Vigie; the list only, no measure is read yet).
- The surf forecasts the API reads (swell height, period and direction, wind) are kept with the instant they were issued and the hour they are valid for, to measure their error against buoys later; no request is added, `VIGIE_FORECAST_ARCHIVE_KEEP_DAYS` sets how long they are kept (90 days by default).
- `GET /v1/tides` can serve a tide calibrated against the REFMAR tide gauge nearest to the point (within 15 km), only where the correction (amplitude and delay) was measured to reduce the error on held-out data; the answer's new `calibration` field says whether one is applied and which (Brest is; Lorient is not, the gain was not measurable). `tools/calibrate_tides.py` rebuilds `app/data/tides-calibration.json` (ADR 0019).
- `GET /v1/tides` says how the estimated coefficient is worked out: `coefficient_method` (formula, unit, place, and `tide`: `model` for the uncorrected bundled model). SHOM's own definition was measured on six months of Brest's observed tide and did not come closer, so the formula is unchanged (ADR 0018). The coefficient stays estimated.

### Changed

- **ADR numbers**: four ADRs had been merged with two numbers; they follow the order of their merges: 0012 the events (unchanged),
  0013 the aurora estimate (was 0012), 0014 the travel advice (was 0013), 0015 the tides (was 0013). The aurora estimate's `method`
  names ADR 0013.
- **Changelog, sources and ADR numbers without conflicts**: a pull request adds a file to `changelog.d/` (an entry) or `sources.d/`
  (a row of a table of `SOURCES.md`) instead of editing those files, which every parallel pull request used to conflict on.
  `scripts/fragments.py` checks them (CI) and puts them in at a release; the tests read `SOURCES.md` with the fragments applied.
  `scripts/prochain_adr.py` gives the next ADR number from `origin/main` and the open pull requests, and a test fails on two ADRs
  with one number.
- **Tides**: `GET /v1/tides?correct=true` corrects the modelled tide with the gap that the nearest REFMAR tide gauge (SHOM, Licence Ouverte 2.0, within 50 km, 11 gauges) measured in the last hour, fading over 12 hours (ADR 0017). Off by default (`VIGIE_TIDE_CORRECTION=on` turns it on for an instance): measured on 14 days it lowers the error of the heights by 7 to 15 % (+1 to +6 h) but not that of the high and low waters at the two ports checked. The new `correction` field says whether it was applied, from which gauge and measure, or why not. The coefficient stays an estimate.

### Fixed

- **The archive of the warnings never loses the issuer's words it holds**: a pass that no longer held a MeteoAlarm warning's CAP
  document (it had left the cache, or the instance had restarted) rewrote the archived warning without its words; it now keeps them
  and only moves the last sighting. Found by the measure of a real day.
- **Hazard titles are no longer cut inside a word**: a title longer than 96 characters (GDACS, NOAA NWS, USGS volcanoes, NHC,
  tsunamis) is cut at the end of a word with "…" (`short_title`); it read "… China, South Kor" for CHAMPI-26 on 28 October.
- Travel advice: a ministry whose last read failed now says `unavailable` while a new read runs, instead of `loading` for ever
  (Smartraveller, which times out from the container image, said `loading` with no advice).

## [1.1.0] - 2026-10-28

### Added

- **An unofficial pre-alert pilot for Turkey, off by default and experimental** (`VIGIE_PREALERT_TR=1`): each new ECMWF open data run
  is turned into a level per province with thresholds frozen on 2026-10-25, stored, and answered by
  `GET /v1/experimental/prealert?lat=&lon=` for testers, labelled unofficial and not a warning
  ([ADR 0011](docs/decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) and its amendment). The Docker image gains ecCodes
  (about 9 MB) to decode the forecast files.
- **Home Assistant: an option for the experimental pre-alert for Turkey, off by default.** Ticked, a sensor shows today's level of
  the province (none, watch, strong, severe: Vigie's words, not the MGM's colours) with the notice, the days, the values, the
  thresholds and the link to the official warnings; unavailable on an instance that does not run the pre-alert.
- **`GET /v1/earthquakes?lat=&lon=`**: the earthquakes (USGS and EMSC, one event when both report it) within `radius_km` (300 by
  default, up to 3000) of a position over the last `hours` (24, up to 168), of at least `min_magnitude`, the strongest first, with
  their distance and bearing (calculated by Vigie, named in `derived`). An earthquake the feeds no longer list comes from the
  history the instance kept (`listed_now` false). It asks no weather provider: a client costs no call to Open-Meteo.
- **Home Assistant: the earthquakes near the place**, a layer of their own: a strongest-earthquake sensor (magnitude; title,
  time, distance and credit in its attributes) and an event entity that fires `new_earthquake` once per earthquake. The radius
  and the minimum magnitude are options. They never change the warning entities.
- **Home Assistant: the public instance is suggested** in the address field of a new entry; the installation by HACS is
  described (the repository is public).

### Changed

- **MET Norway relays the weather of a point when the Open-Meteo call budget is used up.** The expired Open-Meteo entry was served
  (`(stale cache)`) as soon as the budget refused a request; MET Norway Locationforecast (no daily quota) is now asked first, and the
  answer says so (`weather_provider`, `fallback_used`, MET Norway's credit). What MET Norway does not have (gusts, UV, the 15-minute rain)
  stays unknown. The expired Open-Meteo entry, marked stale, comes only when MET Norway has no fresh answer. Air quality, river discharge
  and marine are unchanged. The Home Assistant page now says that the integration creates no weather entity: keep your own.

### Fixed

- **`fires_nearby` no longer passes an old reading of FIRMS for a current one.** FIRMS is refreshed by requests, not by a timer: on
  2026-10-25 an instance that nobody had asked for the fires for 37 hours answered the first `/v1/point` with the reading of its start
  (`data_read_utc` 37 hours old) and `stale: false`. `stale` (of `fires_nearby` and of the `/v1/fires` metadata) is now also true when a
  source was not confirmed for longer than its lifetime and the longest a read may take, and `fires_nearby` is `null` when the reading is
  older than the 24 hours it counts, instead of a count of zero.

- **A number JSON cannot carry is a 422, not a 500.** Python's parser accepts `NaN` and `Infinity`; the validation error that quoted the value
  could not be encoded, so any route with a number (`POST /v1/zones`, the new `POST /v1/watched-points`...) answered 500. The value is now
  written as text in the error.

- **No flood level is drawn from river discharge any more.** `flood_risk.flood_alert_level` of `/v1/point` is always
  null and no longer raises `local_alert_level` (points, zones, dashboard). It came from `anomaly_ratio`, the highest
  GloFAS ensemble member over the ensemble mean, which measures how far the forecast scenarios spread, not how high the
  river is: on 2026-10-20 it said "yellow" for the Seine in Paris while the day's discharge (32.65 m3/s) was below the
  mean forecast (55.63 m3/s). Open-Meteo gives no flood threshold. The discharges and the ratio stay, described for what
  they are; official flood warnings are in `/v1/vigilances`. The embedded frame and the Home Assistant integration did
  not use this level.

### Added

- **A measure of the forecast: does the mean of several models beat `best_match`? Yes for the minimum temperature and for the maximum
  from the fourth day, no for the rest. Nothing in the application changes.** Open-Meteo's Previous Runs API at a fixed lead of 1 to 5 days,
  `best_match` against eight models and their mean, over 61 days (21 August to 20 October 2026) and 20 official stations (12 in France against
  Meteo-France's daily files, 8 elsewhere against METAR), scored with a 95 % interval by bootstrap over whole days. The minimum error falls by
  0.19 to 0.32 degC at every lead, the maximum by 0.29 and 0.31 degC at J+4 and J+5 (nothing shown at J+1, slightly worse in France); the rain
  and the wind are not a case for the mean, and the probability of precipitation cannot be scored at a fixed lead. The tool
  (`tools/measure_forecast_models.py`) counts every weighted call in a ledger before it is sent (1,356.2 of the 1,500 allowed for this run),
  caches every answer and re-scores without the network; the report is [`docs/measurements/forecast-models-2026-10.md`](docs/measurements/forecast-models-2026-10.md)
  and the proposal, with its cost (+38.4 weighted calls a day per cell) and what it leaves open, is
  [ADR 0010](docs/decisions/0010-forecast-model-blend.md).

- **Active fires, from NASA FIRMS** (`nasa_firms`), **with no key**. The detections of the VIIRS instruments of NOAA-20 and NOAA-21
  (375 m pixels, near real-time product) are read from the **static world files** of FIRMS (the last 24 or 48 hours of each source,
  `VIGIE_FIRMS_WINDOW_HOURS`, 48 by default), checked every 60 minutes when someone asks (`VIGIE_FIRMS_REFRESH_MINUTES`,
  `VIGIE_FIRMS_SOURCES`), kept as typed columns and served without ever making a request wait for FIRMS once something was read. On by
  default, off with `VIGIE_ENABLE_FIRMS=0`. A free key (`VIGIE_FIRMS_MAP_KEY`) is optional: it only lets a source whose file could not be
  read be read from the area API instead.
  - `GET /v1/fires?bbox=w,s,e,n`: a GeoJSON FeatureCollection of the detections of a box and of the last hours (24 by default, up to the
    window of the files, a 422 beyond), with the fields of the FIRMS file; `min_confidence`, `min_frp`, `limit` (1,000 by default,
    5,000 at most, the strongest first, `metadata.truncated` when cut). A west greater than the east crosses the antimeridian.
  - `GET /v1/fires/grid`: the same detections counted per cell of 0.25 to 10 degrees (`count`, `max_frp_mw`, `latest_utc`), for small
    zooms.
  - `fires_nearby` on `GET /v1/point` (`fire_radius_km`, 50 by default): count in 24 hours, nearest distance, highest power, named in
    `derived`, never part of `local_alert_level`.
  - The fires are not in `GET /v1/geojson/hazards`. A detection is a satellite pixel, not an alert and not a confirmed fire; every
    answer carries NASA's acknowledgment and disclaimer word for word. With `VIGIE_ENABLE_FIRMS=0` the routes answer 404, `fires_nearby`
    is null and `GET /v1/health` lists the source in `disabled_sources`.
  - **A server that stalls does not stop the answers.** FIRMS stalls (14 % of 160 checks sent from one PC over four hours got no answer
    in 40 seconds). A read ends when no byte comes for 25 seconds or after 90 in all; a download cut in the middle is continued with
    `Range`; a source that failed is asked again after 1, 2, 5, then every 10 minutes, it alone, while its last reading keeps being
    served with `stale` true. `metadata.sources[]` says for each source when it was confirmed current (`read_utc`, `null` while never
    read), `ok`, `via` (`static` or `area`) and `published_utc` (when FIRMS wrote the file); `GET /v1/providers` gives the error of its
    last read.
  - **Few requests and bytes.** The static files have an `ETag` (the MD5 of the whole content) and `Last-Modified`, are rewritten once an
    hour and only grow within a UTC day. A check is one request closed after its headers when the file is the one held; a file that grew
    is read for the added bytes only (`Range`), and accepted only if the old bytes plus the new ones have the announced `ETag`, else read
    whole. A day with 1,000 clients is about **86 requests and 56 MB, no key and no transaction** by simulation (36 MB with the files of
    24 hours), against **60 reads, 2,160 transactions and about 170 MB** with the area API of the first version
    ([ADR 0007](docs/decisions/0007-active-fires-from-nasa-firms.md), `docs/data-sources.md`).
  - **A loss, said:** the static files hold the near real-time version only, so the ultra real-time detections of the United States and
    Canada (within minutes) that the area API returns are not read.
  - **The key, when used, is in the URL of the area API requests and is never shown**: it is redacted in every error, in `last_error` and
    in the logs of `httpx`, and `tests/test_firms_secret.py` looks for it everywhere.
  - `tools/check_live_feeds.py` reads one static file of FIRMS (8 to 17 MB, no key); with the key it also reads one world day of the area
    API.
  - Tests: the fire API tests (`tests/test_fires_api.py`) no longer leave the shared collectors of the application failing, which had made
    eight tests of the watched points fail when the whole suite ran.
- **What a hazard is close to: `near_places`** on every hazard of `/v1/geojson/hazards`, `/v1/history`, the stream and the full profile of
  `/v1/snapshot` and `/v1/point` (`compact=false`): `[{name, kind, distance_km, sources}]`, nearest first, at most 5, named in the new `derived`
  list of the hazard and credited in its `attribution`. **Calculated by Vigie, never a severity.** Two sets of reference places: the **named
  active faults** of the GEM Global Active Faults Database (earthquakes and volcanic events, at most 70 km deep, within 10 km) and the
  **volcanoes that the hazard sources themselves report** (an earthquake within 20 km of a USGS elevated alert or a GDACS eruption; no list
  of the world's volcanoes is bundled, the Smithsonian one has an unclear licence). **The watched points are not in `near_places`**: they are
  personal and these outputs are shared with every client (see "Watched points" below). `[]` is "nothing is near", `null` is "not worked
  out" (a hazard that is compared with nothing, such as a storm or a flood; the fault file is unreadable; a simulated alert; the compact
  profile, which carries none to keep to 16 KiB, and so the stream). The radii are **settings, not sourced facts** (`VIGIE_NEAR_FAULT_KM`, `VIGIE_NEAR_FAULT_MAX_DEPTH_KM`,
  `VIGIE_NEAR_VOLCANO_KM`, `VIGIE_NEAR_MAX_PLACES`). The distance is to the mapped surface trace; it was checked against Vincenty on the
  ellipsoid to a dense sampling of the original traces: the M 7.7 earthquake of Panama (2026-10-09) is 4.3 km from the Azuero Fault Zone
  (4.19 km by the oracle), and over 656 real earthquakes of 30 days the two agree to -0.47 / +0.46 km. Cost: 31-36 ms and 4 MB to load,
  2.5 ms for the 56 hazards of a request.
- **The fault file** `app/data/gem-active-faults.geojson.gz` (189 KiB, 6,090 named traces of 13,696) is **CC BY-SA 4.0**, share-alike, with its
  notice (`app/data/gem-active-faults.NOTICE.md`, `app/data/README.md`); the code stays MIT. `tools/build_faults.py` downloads the pinned
  commit and refuses any other content. **The traces without a name are not kept** (7,598): the Mediterranean and Asia are mostly unnamed,
  and the North Anatolian Fault is not named in the file.
- **Watched points**: `GET/POST /v1/watched-points`, `DELETE /v1/watched-points/{id}` (a name, a kind `place` / `fault` / `volcano` / `custom`, a
  position, a radius; at most 50, `VIGIE_WATCHED_POINTS_MAX`; 409 beyond). **A watched point is personal: it is listed by these routes and their
  status only, never in the hazards that every client shares.** And **`GET /v1/watched-points/status?days=7`**: for each point the
  events within its radius (an earthquake by the time it happened, any other hazard by the last time it was seen active), and a `state`:
  `events`, `quiet` or `unknown`. **`quiet` is proved, not assumed**: every one of the 7 hazard sources must have answered at the last
  reading (an answer served from the cache after a failure does not count) and have been read without a gap longer than
  `VIGIE_QUIET_MAX_GAP_S` (15 minutes) since `quiet_since_utc`; an instance started an hour ago says so (`window_covered: false`) instead of
  "nothing in the last week"; otherwise `unknown` and `unreachable_sources`. The runs of readings are kept in SQLite (`source_runs`).
  The routes have no authentication, like `/v1/zones`, and the list and the status are readable by anyone who reaches the API.
- **`POST` and `DELETE /v1/watched-points` are off by default** (new setting `VIGIE_ENABLE_WATCHED_POINTS_WRITE`, `1` to enable, the pattern of
  `VIGIE_ENABLE_SIMULATION`): they answer 403 with a message and change nothing, before the body is read; the reads always work; `GET /v1/health`
  reports `watched_points_write_enabled`. **On a public instance these two routes must not be reachable from the Internet** (like `POST /v1/zones`
  and `POST /v1/simulate`): put the instance behind a reverse proxy that blocks them. Documented in both READMEs, the architecture page and the ADR.
- [ADR 0008](docs/decisions/0008-sensitive-points.md).
- **More countries, through the registry of the WMO Severe Weather Information Centre** (`wmo_swic_registry`, `wmo_swic`).
  The registry lists the national services that publish CAP warnings (140 services in 135 countries on 2026-10-20). For a
  country that has no source of its own, the API reads the service's own feed (and the WMO's copy of it, for a service on a
  national host), merges the two by CAP `sender` and `identifier`, follows `references` (an `Update` or `Cancel` removes what
  it replaces), reads each CAP document once, and answers `/v1/vigilances` with the issuer's words untouched in every
  language. The shapes are polygons, circles (drawn as 48-point polygons, cut at the date line) or codes only; a warning that
  names only codes (the Philippines, India) is counted in `warnings_not_matchable`, never placed. `status`, `level` and
  `phenomenon` are derived by tables (a colour in the issuer's parameter, else the CAP severity: `Minor` gives no level; the
  event words in English, Spanish, Portuguese and French) and listed in `derived`; anything else is `null`.
- **Only the terms that were read.** `VIGIE_WMO_SOURCES` is `verified` by default: the 7 services whose own terms page, or an
  open licence named in their own feed (CC BY 4.0), was read on 2026-10-20 (Algeria, Argentina, Barbados, Jamaica, Mexico, the
  Philippines, Spain). `all` reads every service that is not excluded (95 services in 94 countries; for an instance only its
  owner uses), `off` none. Hong Kong and China are never read. `SOURCES.md` has one row for each of the 28 services whose terms
  were looked at: the address read, the credit, what is not verified. A bare "public domain" line is not enough (15 of the 25
  feeds outside the WMO's bucket that answered carry it, four with site terms that restrict copying).
- **Spain is answered by AEMET** instead of MeteoAlarm: AEMET's feed had 34 items with polygons on 2026-10-20, MeteoAlarm's 216
  entries had none. MeteoAlarm stands in, flagged, if AEMET does not answer (the Germany rule). A second exception needs the
  same kind of evidence ([ADR 0006](docs/decisions/0006-wmo-registry-services.md)).
- **`GET /v1/vigilances/countries`**: the countries the instance serves with its settings, the sources that answer for each
  (the tsunami source under the United States and Canada included), and whether their licence is verified. A country nobody
  serves is a 404 that points to it. The borders of every country a service answers for (135) are in
  `app/data/countries.geojson.gz` (Natural Earth, public domain; a test checks it).
- **A service that does not answer is never "nothing in force"**: each service is its own line of `coverage` (`source: swic`,
  `source_id`; `ok`, `stale`, `unavailable`), a circuit per service keeps one bad feed from closing the others, and one that never
  answered is silent for the push (it ends nothing).
- **Sober on the national servers**: a service is asked at most every 5 minutes (6 with the scheduler's 90 s cycle: 240 a day),
  with `If-None-Match` / `If-Modified-Since`; a feed with no validator waits 5 minutes per 64 KiB it weighs, up to 30; items older
  than 14 days, more than 60 new documents a read, and error pages are not read; the WMO's copy (it exists for 1 of 260 addresses)
  is paused after three misses; a ceiling of 50,000 requests a day covers the set (`wmo_swic`, ours). A simulated day
  (`tests/test_swic_sobriety.py`): **2,010 requests and 10.6 MB** for the 7 verified services, **36,924 requests and 51 MB**
  for `all` with a followed point in each of the 94 countries.
- **The registry and a sample of its services in the weekly check** (`tools/check_live_feeds.py`): fails when the registry loses
  services, when a verified service's feed, country or licence line is gone, or when documents cannot be read.
- [ADR 0006](docs/decisions/0006-wmo-registry-services.md).
- **Tropical cyclones of the National Hurricane Center** (`nhc_storms`). Each active storm is a hazard that is a point (category
  `HURRICANE`, at its current position, the wind in km/h, a level from the Saffir-Simpson thresholds: 34 kt yellow, 64 orange,
  96 red), and `GET /v1/geojson/hazards/{id}/forecast` serves its **cone, track, forecast positions and coastal watches and
  warnings** from the ZIP of shapefiles of its latest advisory, as an RFC 7946 FeatureCollection (`properties.kind` `cone`,
  `track`, `position`, `watch_warning`). A strict shapefile reader (`app/shapefile.py`), coordinates rounded to 3 decimals,
  counter-clockwise rings, a cone across the date line cut in two; a pressure the NHC writes as 9999 is `null`. Hurricane
  Isaias's advisory 13A: 22.7 kB of GeoJSON. A bundle that cannot be read leaves the hazard without forecast and is asked for
  again after ten minutes, also when the status file has not changed.
- **Tsunami messages of the U.S. Tsunami Warning Centers** (`tsunami_warning_centers`: the NTWC and the PTWC). A message in
  force is a hazard that is a point (category `TSUNAMI`, at the epicentre) with a level from the centre's own words (warning
  red, advisory orange, watch yellow; *Tsunami >3.0 meters* red, *1-3 meters* or *potential threat* orange, *0.3-1 meters*
  yellow), a vigilance in `GET /v1/vigilances?source=tsunami` (and `country=US` or `CA` for the zones that name them) with the
  centre's words untouched, and a forecast route with the epicentre and the estimated arrival time at each place (`eta`,
  `eta_utc`). **An information statement is not an alert**: it is counted and never read, as are a cancellation, a test, a
  threat class the tables do not know, and the "final" message of an event (a CAP with no `info`). The list of the latest
  bulletins is read, not the per-centre file (it would hide a threat behind a later information statement). Tested on the
  real messages of the Panama earthquake of 2026-10-09, replayed as the list grew, and on the 2012 Haida Gwaii messages.
- **`has_forecast`** on each feature of `GET /v1/geojson/hazards`, and **`GET /v1/geojson/hazards/{id}/forecast`**: the
  forecast of a hazard (empty with a `reason` when it has none, 404 for an unknown id). The hazards stay points.
- **The storms and tsunamis in the weekly check** (`tools/check_live_feeds.py`): the list of bulletins and the CAP of the newest
  one, the events in force; the file of the active storms and, when one is active, its bundle and its cone.
- [ADR 0005](docs/decisions/0005-tsunamis-and-storms.md), `docs/data-sources.md` ("Storms and tsunamis"), `SOURCES.md` and both
  READMEs. Requests a day (simulated, `tests/test_storm_sobriety.py`): tsunami.gov 960 and the NHC 240, all but the first a `304` of
  239 and 484 bytes; 230 kB and 116 kB on a quiet day; the Panama day 253 kB, a day with a storm and an advisory every three hours 387 kB.
- **A Home Assistant integration** (`custom_components/vigie`, `hacs.json`), configured in the interface: the address of
  an instance (checked by `/v1/health`), the place (the home zone by default), several places allowed, and options for
  the poll interval (5 minutes, 1 to 60) and the river radius (5 km, 1 to 50). It gives a **maximum level** sensor
  (`none`, `yellow`, `orange`, `red`, with the warnings, the level of each phenomenon and the state of the sources in
  bounded attributes), a **warning active** binary sensor and a **vigilance** event entity that fires `new`, `upgraded`
  and `ended` by comparing each read with the one before (a warning is recognised by its source, phenomenon and area, not
  by its identifier, which MeteoAlarm changes at every update). **Unknown is never `none`**: no source for the place,
  every source unavailable, a warning of unreadable level, or warnings that cannot be placed on a map give an unknown
  state; an unreachable instance makes the entities unavailable. When the instance runs its scheduler, `WS /v1/stream`
  is followed too and a push makes the integration read again at once; the poll stays as the fallback and the whole
  mechanism otherwise. English and French, diagnostics with the coordinates redacted. See
  [`docs/home-assistant.md`](docs/home-assistant.md) and [ADR 0004](docs/decisions/0004-home-assistant-integration-same-repository.md).
  Tried on a running Home Assistant 2026.10.2 on 2026-10-20: the entities against a real instance, `new`, `upgraded` and
  `ended` from the fake instance, and the entities unavailable when the instance stops answering.
- **`tests_ha/`**: 132 tests of the integration (`pytest-homeassistant-custom-component` 0.13.373, which pins Home
  Assistant 2026.10.2 and needs Python 3.14.2 or newer, in an environment of its own), and
  `tests/test_home_assistant_contract.py` in the API's CI, which checks that the answers they use (a real recorded one,
  the builders, the fake instance) are answers of the API's own models.
- **`.github/workflows/home-assistant.yml`**: the integration's tests, hassfest and the HACS validation (skipped while the
  repository is private: the action refuses it), only when the integration changes and weekly. `ci.yml` is unchanged. The two actions that have no moving version tag are pinned to a
  commit (`test_every_action_is_pinned_to_a_version_or_a_commit`).
- **`tools/fake_instance.py`**: a fake instance (standard library only) that serves `/v1/health` and `/v1/vigilances`
  with warnings added and removed by hand, all labelled `SIMULATION`, to try the integration's entities and events.
  `POST /v1/simulate` cannot do it: it injects hazards, not official warnings.
- **Every country has a border, and a country with no source says why.** `app/data/countries.geojson.gz` now holds every country of Natural
  Earth (244 borders, 987 KiB gzipped instead of 701 KiB; read in about 120 ms at start instead of 79 ms, a point found in under 0.2 ms; same
  tool, same simplification). A territory has its own ISO code (`PR`, `GL`...), the overseas departments of France are cut off from France under
  `GF` `GP` `MQ` `RE` `YT`, three places with no code are joined to the country they lie in. A position in Japan, Australia or China finds its
  country, and the answer names it and says why nothing is read there: **`uncovered`** (`country`, `name`, `covered: false`, a stable
  `reason_code` for a client to translate, and a one-sentence `reason`) on `GET /v1/vigilances` and in the `metadata` of the GeoJSON, and the
  `note` when nothing at all is read. The codes: `no_source`, `licence_unverified`, `terms_restrict`, `terms_contradictory`,
  `redistribution_forbidden`, `law_restricts`, `source_off`. **A reason is written only when it was read** (Australia, Japan, Hong Kong, China,
  and the registry's services from their own records: `SOURCES.md`, "Countries with no source"); any other country is `no_source`, which claims
  nothing more. A position in no country (at sea, further than about 25 km from a coast) says so. The 404 of `?country=JP` gives the reason.
  [ADR 0009](docs/decisions/0009-every-border-a-reason-per-country-and-the-admin-token.md).
- **`GET /v1/vigilances/countries?uncovered=true`** lists every country, the ones with a source exactly as before and the others as
  `{country, name, covered: false, reason_code, reason}`, all sorted by code. Without the parameter the list is unchanged.
- **An optional admin token, `VIGIE_ADMIN_TOKEN`.** When it is set, every request that is not a read (`POST`, `PUT`, `PATCH`, `DELETE`; today
  `/v1/zones`, `/v1/watched-points`, `/v1/scheduler/trigger` and `/v1/simulate`) must carry `Authorization: Bearer <token>`, else the answer is
  401 and the body is not read. Not set (or blank), nothing changes. It is a middleware on the method, not a list of routes, so a route added
  later is covered; `tests/test_admin_token.py` walks the routes of the application (included routers too) and fails if one with a write method answers
  without the token. It is checked before the switches (`VIGIE_ENABLE_SIMULATION`, `VIGIE_ENABLE_WATCHED_POINTS_WRITE`): a disabled route stays 403.
  Compared in constant time; in no log, no answer, not in `GET /v1/health` (`admin_token_set`). The reads, `HEAD`, `OPTIONS` and the WebSocket never
  need it. The OpenAPI document describes it, the dashboard asks for it once and sends it with its two writes, and the Home Assistant integration (it
  only reads) needs nothing. [ADR 0009](docs/decisions/0009-every-border-a-reason-per-country-and-the-admin-token.md).

### Changed

- **A position in a country without a source no longer reads "no official warning source covers this point".** It names the country and the reason
  (above). Land near the border of a country with a source used to be given to that country if it was within about 25 km (Tashkent was read as
  Kazakhstan); every country has a border now, so it is in its own.

- **One storm or one tsunami is one hazard, whoever reports it.** A hazard can carry a private event key: a storm's name and season
  (the NHC and GDACS, whose event name ends with the year) or the VTEC code of a tsunami message (the centre and the NWS alert
  that relays it). Two hazards with a key are one event when the keys are equal and two when they are not, whatever their times
  and positions (GDACS dates a storm by its first day, the NWS places a tsunami warning in a zone); without a key the rule is
  unchanged (120 s and 100 km). The source that observes the event (the NHC, the tsunami centres, USGS) gives the title and the
  position, and for a keyed event **its level and wind, not the highest of the two**: GDACS's level is the storm's peak. An NWS
  alert that carries the VTEC code of a tsunami message is left out of the warnings of the same answer.
- `GET /v1/vigilances` takes `source=tsunami` (asked alone) and `query` has a `source` field for it only; the `source` of a
  vigilance can be `tsunami`; a position in the United States or Canada counts the tsunami source in `coverage` (its zones are not
  matched to a point).
- **Vigicrues is read at its publications, not on a timer: 310 MB a day become 9 MB.** The flow is 2.2 MB, not
  compressed, without `ETag` or `Last-Modified`, ignores `Range` and takes no filter, and no lighter endpoint carries the
  level (measured on 2026-10-20). The collector now asks, with a `HEAD` of about 330 bytes, the national map image that
  the same publication regenerates (`Last-Modified` 21 seconds after the flow), every 15 minutes (5 while a section is
  orange or red), and reads the flow only when the image changed, or after 12 hours. On the simulated day of the five
  default zones: 4 reads and 9.1 MB while a section is orange (before: 138 reads, 310 MB), 4 reads and 9.0 MB on a calm
  day (before: 46 reads, 103 MB); 3 reads and 6.8 MB once started. A flood published at 4 p.m. is served at the next look
  (16.5 minutes at most when calm, 6 in a flood). The image is an inference from the site, not a contract: the weekly check fails if it has no
  validator or no longer follows the flow, and without a usable image the flow is read every hour (20 minutes in a flood).
- **`VIGIE_ENABLE_METSERVICE`** (default on, also in the Docker image): `0` stops asking MetService. Its feed says CC BY
  4.0 under a Code of Practice, but the website terms it points to allow personal use only and forbid resupply, and
  which one governs is not verified: a public instance can switch it off. A position in New Zealand then gets no source
  and the answer says why; the source is no longer in `GET /v1/providers`.
- **Push of the official warnings, source by source.** A source of a followed position that does not answer no longer
  silences the others (before, the whole position was left as it was): what it had said stands and ends nothing; a
  source that answers for the first time after the baseline sets its own baseline. The credit of an answer names only
  the sources that answered.
- **README rewritten in a modest tone** ("a personal project, made with AI, shared in case it helps", no
  promise), English first, with a French version (`README.fr.md`) linked from the top. It says that the
  code is MIT and the data is not, carries the notice that this is not an official warning service and that
  GDACS alerts are automatic and do not replace official warnings, and adds Docker, the new settings and the
  CI workflows. The address of a home network and the author's folder names are replaced by
  placeholders (`<PC address>`, `<repository folder>`); the Windows start script, firewall rule and Task
  Scheduler instructions are unchanged otherwise (`-LogFile`, `-Port`, `-NoInstall` still work).
  `tests/test_public_text.py` keeps promises, marketing words and private details out of the public texts.
- **The simulator is opt-in.** `POST /v1/simulate` has no authentication and writes simulated alerts into
  the hazard history, so it now answers 403 unless the instance sets `VIGIE_ENABLE_SIMULATION=1`
  (default off). `GET /v1/health` reports `simulation_enabled`; the dashboard hides the simulation buttons
  when it is off. Nothing else uses the route.
- **Call sobriety, point grids.** The position sent to Open-Meteo (forecast, air quality, flood,
  marine) and to MET Norway, and the cache key, are snapped to a grid: 0.05 degree for the forecast
  and MET Norway, 0.1 degree for air quality, flood and marine (`VIGIE_GRID_FORECAST_DEG`,
  `VIGIE_GRID_AIR_QUALITY_DEG`, `VIGIE_GRID_FLOOD_DEG`, `VIGIE_GRID_MARINE_DEG`). It used to be
  0.01 degree, finer than the weather models. The response still reports the exact position and the
  distances to the hazards still use it.
- **Call sobriety, cache key without `days`.** The forecast is always requested for 10 days and
  cached once per position; the compact profiles slice it. A frame (5 days) and a full page
  (10 days) used to cost one Open-Meteo call each per position. `fetch_weather_with_fallback` no
  longer takes `days`.
- **Call sobriety, call budget.** Each collector counts the requests it really sends, and their
  weight for Open-Meteo, over 24 hours; `GET /v1/providers` (and `/v1/health`) report `calls_24h`,
  `weight_24h`, `quota` and `budget_refusals`. A provider with a published quota (Open-Meteo, MET
  Norway, RainViewer; `app/collectors/budget.py`) is never sent a request that would exceed 90 % of
  it (`VIGIE_BUDGET_FRACTION`): its expired cache is served instead and marked stale (`(stale cache)`
  in the weather source, `stale` on `air_quality`, `flood_risk` and `marine`). The four Open-Meteo
  APIs share one budget.
- **Call sobriety, weight of the Open-Meteo calls.** Open-Meteo counts a request of more than 10
  variables as several calls; the forecast (18 variables, weight 1.8) is now two requests: the
  current conditions and the 15-minute rain (weight 1.1, every 15 minutes) and the daily forecast
  (weight 1.0, every hour). No variable is dropped. The weight of each request is computed from the
  published rule (`app/collectors/weights.py`).
- **Call sobriety, TTLs from the sources' rhythm.** Open-Meteo forecast 5 to 15 minutes, air quality
  10 to 60 minutes, marine 5 to 60 minutes, river discharge 10 minutes to 6 hours, RainViewer 3 to
  10 minutes (the evidence and what is **not verified** are in `docs/data-sources.md`).
  MET Norway is now asked as its terms require: `If-Modified-Since` with the previous
  `Last-Modified`, `304 Not Modified` handled, the answer kept until its `Expires` header.
- **Call sobriety, request coalescing.** Simultaneous requests for the same cache key now send one
  upstream request (they used to send one each, and each failure counted in the circuit breaker).
- **Embedded frame contract** ([`docs/embedded-frame.md`](docs/embedded-frame.md)), same column
  order and counts:
  - `DAY` field 2 is the ISO date (`2026-10-20`) instead of a French weekday abbreviation.
  - `DAY` field 7 is the real daily maximum precipitation probability (Open-Meteo
    `precipitation_probability_max`); field 9 is that day's maximum UV, no longer the current UV
    repeated.
  - Unknown values are empty fields. A zone without weather has `ZONE` fields 6 to 23 empty;
    `HEAD` fields 2 and 6 to 11 can be empty (Kp unknown, no hazard source answered).
  - `RAIN5M` repeats each 15-minute rate three times instead of smoothing it; the GPS zone has
    its own forecast and local UTC offset and is named `GPS position`.
- The documentation, comments, log and error messages and the dashboard are in English; the
  dashboard drops the "DEFCON" wording and shows unknown values as `n/a`.
- `DailyForecast.d` (weekday) is replaced by `date` (ISO 8601); new `rain_probability_pct` and
  `uv_max`. All measurement fields of the weather, marine, air quality and space weather models
  are optional (`null` = unknown). `GET /v1/point` has a `daily` forecast and `utc_offset_s`.
- `POST /v1/zones` requires `utc_offset_s` (there is no silent default of zero).
- Open-Meteo is asked for the sea-level pressure (`pressure_msl`) and the current UV index.
- The RainViewer radar frame is the latest **observed** one (past frames only); the free
  RainViewer API has had no nowcast since 2026-01-01. The short-term rain of the frame comes only
  from Open-Meteo `minutely_15` (interpolated from hourly data outside Central Europe and North
  America, as Open-Meteo documents).
- The CAP `area.circle` radius is `0` (the affected radius is not known), the CAP `language` is
  `en-US`, `sender` is `vigie-api` or `VIGIE_CAP_SENDER`, and `web` is no longer set.
- Default database file is `vigie.db` (an existing `vigie_mondiale.db` is still used).
- The background scheduler starts only with `VIGIE_SCHEDULER=1` (it was never started before).
- Hazard sources that return no magnitude (NOAA NWS alerts, volcanoes without a VEI) keep the
  value unknown; the hazard history column is nullable (older databases are migrated).

### Fixed

- **GDACS sent nothing.** Its `MAP` endpoint now needs one request per event type and answered
  HTTP 400 ("Eventtype is required.") to the request without one, so no cyclone, flood or wildfire
  reached the API. The collector now uses the documented search endpoint: one request for every
  type, the orange and red events of the last 30 days that GDACS still marks current (green events,
  low humanitarian impact, are no longer collected); an empty answer (HTTP 204) means no event.
- No fabricated data. Removed the invented offline weather ("MET Norway / Offline Safety Cache"
  computed from the latitude), the air quality index fixed at `22` / `20`, the Kp index defaulting
  to `2.0` (the live NOAA file was never read correctly), the default temperature, humidity,
  pressure, wind, minimum and maximum temperatures, the gusts and UV estimated for MET Norway,
  the zero rain forecast, the invented marine conditions, the invented radar timestamp, the
  invented NOAA wind speeds and magnitudes, the volcano VEI derived from a colour code, and the
  default depth of 10 km.
- MET Norway: the daily weather code comes from each day's forecast symbols and days are
  grouped in the zone's local days.
- The GPS zone of the frame no longer repeats the first watched zone's forecast.
- The USGS volcano feed was never parsed (its real fields are `vName`, `long`, `colorCode`,
  `sentUtc`).
- Hazards are no longer reported as "all clear" (`GREEN`) when no hazard source answered.
- The dashboard escapes the text coming from the providers.
- Started with the latest FastAPI, the application crashed on the removed `openapi_version`
  argument.

### Added

- **Official weather warnings** (`GET /v1/vigilances?lat=&lon=`, `?country=FR`, `GET /v1/vigilances.geojson`). The warnings of
  the national services, with the issuer's words untouched: MeteoAlarm (EUMETNET) for 39 European countries (the Atom
  feed of a country, and the CAP document of a warning for its texts in every language) and the NOAA NWS alerts, read
  from the answer the hazards already ask for (no second request). One `Vigilance` model for both: identifier, times,
  status, level (GREEN, YELLOW, ORANGE, RED), phenomenon (wind, rain, thunderstorm, snow-ice, heat, cold, flood,
  avalanche, coastal, fire, fog, other), area, link. The three fields the API derives (`status`, `level`,
  `phenomenon`) are named in `derived` and sit beside the source's own words (`level_original`,
  `phenomenon_original`, `event`, `texts`); a word no table covers is `null`. Every warning carries its credit, and the
  answer carries the notice MeteoAlarm obliges redistributors to publish. The tables, the licences and what is not
  verified are in `docs/data-sources.md` and `SOURCES.md`; the embedded frame does not change.
- **Localization of a warning to a point** with shapely: the polygon of the source, or the shape of the code of its
  area. Two small files are bundled (`app/data/`, 381 KiB): the borders of the 42 countries (Natural Earth, public
  domain) to find the country of a point offline, and the French departments and Belgian provinces (Natural Earth,
  public domain, with NUTS codes from Wikidata, CC0). `tools/build_geometries.py` rebuilds them. The MeteoAlarm
  `EMMA_ID` shapes and the Eurostat NUTS shapes are **not** bundled (no licence stated, and non-commercial use only):
  the warnings that name their area with those codes are listed by country but not matched to a point, and the answer
  says so (`coverage`, `area.localization`). `VIGIE_EMMA_GEOMETRIES` lets an operator add his own file.
- **Push of the changes of the official warnings** on `WS /v1/stream`: `{"action": "follow", "lat": .., "lon": ..}`
  answers with the current warnings (`vigilance_state`), then the scheduler pushes `vigilance_push` messages when a
  warning appears, goes up or ends for the followed point. The watched zones are followed too.
- **`meteoalarm_atom` and `meteoalarm_cap` collectors** in `GET /v1/providers`, counted like the others (no published
  quota). Only the feeds of the needed countries are asked, cached 180 s; a CAP document once, only for a warning an
  answer returns. The weekly live-feeds check covers MeteoAlarm and the NWS warnings.
- **National warning services: the DWD (Germany), Environment and Climate Change Canada, MetService (New Zealand).**
  Three collectors (`dwd_cap`, `eccc_alerts`, `metservice_cap` in `GET /v1/providers`) that read the national service
  itself, with its polygons and its words untouched (the DWD in eight languages, ECCC in English and French).
  **The national source answers for its country and MeteoAlarm's copy of it is not asked for** (Germany); MeteoAlarm
  stands in only if the DWD does not answer, and the answer says so. Germany's warnings can now be matched to a
  position. The DWD is read as its status ZIP by district (one conditional request, `304` most of the time, cached
  120 s); ECCC through MSC GeoMet (one request for all of Canada, cached 300 s; an alert it still lists after it ended, `status_en`
  `ended`, is not served) and not through the Datamart, whose
  usage policy forbids what finding new CAP files there would need; MetService through its RSS feed (cached 300 s,
  conditional), **whose items have not been seen yet** (no warning in force on 2026-10-20) but whose format MetService
  documents in its CAP user guide: the level is the `ColourCode` parameter, the phenomenon the `<event>` word, and the
  tests use a feed written after the guide's examples, labelled synthetic. Credit lines: `Source: Deutscher Wetterdienst`, the
  `Data Source: Environment and Climate Change Canada` line of the ECCC licence, and a CC BY 4.0 line for MetService.
  ECCC's usage-policy line of 86,400 requests a day is in the quotas. Canada and New Zealand are added to the bundled
  borders (196 to 335 KiB). `tests/test_national_sobriety.py` counts the requests of a simulated day.
- **Vigicrues, the river flood vigilance of France** (`vigicrues_flow`). One request reads the colour (yellow,
  orange, red) of the 337 sections of river (Licence Ouverte 2.0, credit and date of the last update in the warning);
  the flow offers no validator, is not compressed and weighs 2.2 MB, so it is read on its publications only (see
  "Vigicrues is read at its publications" below). A section
  is a **line**: `GET /v1/vigilances` has a `river_radius_km` (5 km by default, 50 at most) and returns the
  `distance_km` of each section it matches. A MeteoAlarm "Flooding" warning of a département is left out of an answer
  when a Vigicrues section of the same answer crosses it at the same level or higher ("Rain-flood" always stays),
  and the pushes follow the same rule. The official bulletins are linked, not relayed.
- **The checks of the weekly live-feeds run** cover `dwd_cap`, `eccc_alerts`, `metservice_cap` and `vigicrues_flow`: a
  severity, an event number, a colour or a status word the tables do not know, a polygon missing, a MetService item
  that cannot be read or has no `ColourCode` or an event word the guide does not list, or a flow cut short makes the
  run red.
- **Credit of the source in every response.** Each block of data carries an `attribution` field with the
  text its source asks for: hazard alerts (`/v1/snapshot`, `/v1/point`, `/v1/history`, GeoJSON features and
  `metadata`, CAP parameters and description, WebSocket pushes), the zones of the snapshot, and the
  `rain_nowcast`, `marine`, `flood_risk`, `air_quality` and `space_weather` blocks of `/v1/point`;
  `weather_attribution` (`/v1/point`) and `global_status.space_weather_attribution` (snapshot) credit the
  fields of a response that mixes blocks. The texts are declared once, in `app/attribution.py`, and the
  dashboard ends with them. A GDACS alert is credited with "Global Disaster Alert and Coordination System,
  GDACS" and the notice that its alerts are automatic and do not replace official warnings; the
  dashboard and the OpenAPI description carry the notice too. A block with no data has `attribution: null`;
  a simulated alert or block is credited to no provider. The compact frame is unchanged: it has no credit
  field. The compact snapshot is larger by about 2.5 KB with 15 hazards and 5 zones (measured on live data:
  12.3 KB before, 14.8 KB after): **its documented budget is raised from 12 KiB to 16 KiB**, with the credit
  kept on every item (the display reads only the frame, whose 8 KiB budget is unchanged).
  `tests/test_snapshot_budget.py` builds a compact snapshot from realistic samples of the five hazard sources
  (15 hazards, 5 zones with weather and air quality) and keeps every device profile under 16 KiB. About 18
  hazards fit; the profiles carry 15 at most (12 for `marine`), but the `web` profile, whose default limit is
  50 hazards, is not bound by the budget.
- **`SOURCES.md`**, the single list of the licence, terms, required credit, quota and clauses of each
  source, with what is **not verified** (checked on 2026-10-20). `docs/data-sources.md` keeps how each
  source is used (what is read, TTL, call volume, budget) and no longer repeats the terms. A test checks
  that `SOURCES.md` quotes the credit texts of the code and has a row for every collector.
- **Secret scan of the whole history.** `.github/workflows/secret-scan.yml` runs gitleaks 8.30.1 (the
  release binary, SHA-256 verified, no third-party action) over every commit of every branch on each pull
  request and push to `main`.
- **Weekly live-feeds check.** `tools/check_live_feeds.py` asks each of the 12 real providers once, with the
  real collectors, and checks that the parsers still read the answer (at least one item parsed, or a valid
  empty answer such as GDACS's HTTP 204); `.github/workflows/live-feeds.yml` runs it every Monday and on
  demand, never in a pull request. A format change or a removed endpoint fails the run; a provider that
  does not answer (timeout, HTTP 403 / 429 / 5xx) is only reported. The tests stay offline
  (`tests/test_live_feeds_tool.py` plays the tool against simulated providers).
- **Docker.** `Dockerfile` (`python:3.13-slim`, non-root user, `/data` volume, health check on
  `/v1/health`, `uvicorn app.main:app --host 0.0.0.0 --port 8080`; RainViewer off in the image),
  `.dockerignore`, and a `docker` job in `ci.yml` that builds the image, runs it and asks `/v1/health`
  and `/v1/embedded/frame` (`scripts/docker_smoke.sh`). `.github/workflows/publish-image.yml` pushes
  `ghcr.io/axellum/vigie-api` only when a `v*` tag is pushed, after the same smoke test.
- `LICENSE` (MIT, code only: the data belongs to each provider under its own terms).
- `VIGIE_ENABLE_RAINVIEWER` (default on, unchanged): `0` stops asking RainViewer, whose free API is for
  personal and educational use only. `/v1/point` then leaves the radar fields unknown and `/v1/providers`
  lists 11 providers.
- `tests/test_call_sobriety.py` and `tests/simulation.py`: a simulated day (1,000 clients on 50
  points, the scheduler on, a simulated upstream and clock, no network) that counts the requests
  each provider receives and checks the Open-Meteo quota; `python -m tests.simulation` prints the
  table. Open-Meteo, per day: 32,732 calls (weight 46,502) before, 7,927 calls (weight 8,412) after.
- `docs/` : architecture, frame contract, data sources and terms, decision records.
- `tests/test_embedded_frame_contract.py` pins the frame contract; no test reaches the network.
- Air quality (EAQI) for every watched zone.
- `scripts/run.ps1` (Windows start script), `tools/capture_frame.py` (capture a real frame),
  a GitHub Actions workflow (ruff and pytest on Python 3.12 and 3.13), ruff configuration.
- Environment variables `VIGIE_CONTACT`, `VIGIE_CAP_SENDER`, `VIGIE_SCHEDULER`.

### Removed

- The French work kit `docs/travail/` and the audit `docs/audits/`.
