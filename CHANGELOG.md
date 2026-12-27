# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [1.9.0] - 2026-12-27

### Added

- **The tide at the beaches**: `GET /v1/beaches/tides` gives the high and low waters of the next two days at every beach of France
  that faces the open sea, in one compact answer, so that a map can draw the tide on the pill of a beach without a request for each. The same tide as
  `GET /v1/tides` at the point of the beach; none for a beach of a lake or a river.
- **Home Assistant card**: under the days of the home page, a line names the rainy nights to come (20:00 to 8:00, from 2.5 mm in one hour or 10 mm in all),
  with about how much: the icon of a day is that of its daytime and does not show it (`night_rain`, ADR 0128). Without this field
  of the API, nothing is said.
- **The clouds of now from the image of Meteosat, off by default** (`VIGIE_CLOUD_IMAGE=1`, ADR 0134): in metropolitan France, when it is dry and without mist, the cloud cover and the icon of
  now follow what the satellite sees, then go back to the forecast over four hours. One image is read every 15 minutes for everyone. `VIGIE_CLOUD_IMAGE_SHADOW=1` only stores the difference, served to nobody.
- **The lowest temperature of the next three days, learned on four models, in shadow, off by default** (`VIGIE_DAILY_MINIMUM_SHADOW=1`, ADR 0116): worked out
  four times a day at public stations and kept to be compared with what they measure. Nothing of it is shown or served.
- **Natural disasters of a commune: `cell`** on `GET /v1/history/catnat`. A client that sends the node of its grid cell gets
  `cell_communes`, the decrees of every commune a place of that cell can be in, and picks its own without sending the position (the page of
  Saint-Malo gave those of Dinard).
- Home Assistant card: one short line under now, "Fog measured 8 km away, at 07:36", only while the nearest usable ground station of Météo-France measures fog (metropolitan France, `measured_fog` of `GET /v1/point`). It is a measure at that station, not a forecast: the icon and the words of the weather do not change.
- `measured_fog` in `GET /v1/point` (`compact=false`, metropolitan France): whether the nearest usable ground station of Météo-France measures fog now, with its distance, the visibility and the time of the measure. A measure at the station, not a forecast: the weather code does not follow it (ADR 0123).
- **The temperature of the next 24 hours corrected by the stations around, in shadow, off by default** (`VIGIE_NEAR_STATIONS_SHADOW=1`, ADR 0126): worked out eight times a day at 150 public stations of France, whose
  own measures are only read to judge it, and stored beside the temperature that is served. Served to nobody.
- **`/v1/point` tells a heavy rain of the night apart from the icon of the day** (`daily[].night_rain`, `compact=false`, today to the fifth day after it,
  ADR 0128): the rain from 20:00 to 8:00, its wettest hour, and `heavy` from 2.5 mm in one hour or 10 mm in all. In a trial on one year at 98 stations
  of France, one day ahead, it told 72 % of the nights of heavy rain, and 11 % of the mentions came with less than 1 mm.
- **The rain of the next five days as the mean of several models, in shadow, off by default** (`VIGIE_RAIN_MEAN_SHADOW=1`, ADR 0121): worked out four
  times a day at 279 public stations of France and stored with what each model said, served to nobody. It will be compared with the rain gauges before
  anything is decided.
- **The rain of tomorrow to the fifth day in France told by several models, off by default** (`VIGIE_RAIN_MEAN=1`, ADR 0125): their mean says whether it
  rains, the model served until then keeps saying how much. In a trial at 1,340 rain gauges, fewer alarms were false (29 % instead of 32 for the next day,
  40 instead of 45 in three days) and as many strong rains were found; fewer small ones are found on the fourth and fifth days. The rain of a day is the
  sum of its hours. To be turned off by hand on 1 June: no summer has proved it.
- **The learned rain from 90 minutes to 6 hours, in shadow, off by default** (`VIGIE_RAIN_SIX_HOURS_SHADOW=1`, ADR 0118): the chances of rain of five more windows,
  worked out from AROME-PI, ICON-D2-RUC and AROME, and from what the radar and the gauges say. Written beside the others. Nothing of it is shown or served.
- **The chance of rain of the next five days learned on six models, in shadow, off by default** (`VIGIE_RAIN_SIX_SHADOW=1`, ADR 0122): worked out four times a day at the 279 public stations of the plain mean, stored with
  what each model said and how old it was, served to nobody. A model that is missing does not stop the others.
- **The learned rain told of the three additions at once, in shadow, off by default** (`VIGIE_RAIN_TOGETHER_SHADOW=1`, ADR 0117): the terrain and the air above,
  whether the showers on their way grow or fade, and the two rain forecasts, in one calculation written beside the others. Nothing of it is shown or served.
- Communes of the coast: `GET /v1/sea/communes` lists the communes of France that have a monitored bathing site of the sea, and
  `GET /v1/sea/communes/{id}` gives all the bathing sites and the ports of one in a single answer (ADR 0130).
- **The temperature of the next five days as the mean of seven models, in shadow, off by default** (`VIGIE_TEMPERATURE_MEAN_SHADOW=1`, ADR 0124): worked out four times a day at 279 public stations, each model brought to the
  height of the station first, and stored beside the temperature that is served, to be judged over more than a season. Served to nobody. The list of the models is one setting (`VIGIE_TEMPERATURE_MEAN_MODELS`).
- **The temperature in two and three days in France as the mean of four models, off by default** (`VIGIE_TEMPERATURE_MEAN=1`, ADR 0129), from October to
  April. In a trial over a year at 99 stations, the mean error of these months was 6 % lower in two days and 8 % lower in three, with as much frost found.
  Tomorrow does not change: the mean missed more mild afternoons there. When a model is missing, what was served until then is served.

### Changed

- **Archive of the warnings**: it is read one request at a time, outside the event loop; a request that finds several waiting gets a
  503 with `Retry-After`. The counts of `/v1/vigilances/archive/stats` are kept five minutes, and its oldest day is now counted whole.
  A `since` or `until` after 2100 is refused with a 422.
- **More bathing sites say whether they face the open sea**: `exposure` of `GET /v1/sea/places` (and of the places of
  `GET /v1/sea/communes`), `open`, `sheltered`, or `null` when neither is sure. A site without a beach of the catalogue beside it, such as
  Le Tréport, now has an answer of its own: 358 sites fewer are without one. 92 sites lose theirs, in a harbour,
  the mouth of a river, a basin or a closed cove; so do 115 beaches of `GET /v1/beaches`, beside them or near, which were given the tide and the
  waves of the open sea (ADR 0131).
- **The tide only where the beach faces the open sea**: a beach of France says whether it does (`exposure` of `GET /v1/beaches`: `open`,
  `sheltered`, or `null` when that is not sure), worked out from the shape of the coast. `GET /v1/beaches/tides` gives a tide to the `open`
  beaches only, so the maps no longer show the tide and the waves of the ocean on a marine lake, a lagoon or behind a reef.
- **Fewer beaches of mainland France and Corsica are given the tide and the waves of the open sea**: the `open` beaches without a
  bathing site beside them were looked at on aerial photographs too. 229 of them, behind a breakwater, in a narrow cove, at the
  bottom of a bay or where it cannot be told, have no `exposure` any more; nor have 46 beaches near them, and 58 bathing sites
  (ADR 0131).
- **The tide and the waves are back at a few beaches**: 3 beaches and 4 bathing sites the shape of the coast says nothing sure of, at
  Binic, Cap-d'Ail, Quiberon, Sainte-Marie-la-Mer and Sausset-les-Pins, are `open`: two readers, apart, both saw them face the open
  sea on aerial photographs (ADR 0131).
- **Call budgets**: one caller now gets at most a share of the budget of a provider asked place by place (`VIGIE_CALLER_SHARE`,
  0.2 by default; what an Open-Meteo instance of your own answers does not count). Past it, it gets what it would get with the budget
  used up: what the cache holds, the fallback source, or a value said missing. An instance without a proxy that sets
  `X-Forwarded-For` is unchanged.
- **Home Assistant card**: a rain on its way is no longer said to the minute. The tile says "Rain in about 20 min", with the
  window it is likely to start in, written and drawn behind the bars (metropolitan France and Corsica). It is the first step
  above 0.7 mm/h; with weaker steps only, the tile says that a few drops are possible within the hour. The sentence of today's
  page says the same. This is the rule of the website. The sensors do not change.
- **The weather code of a day is now the most severe of its daytime, 8:00 to 20:00 local time, instead of its 24 hours** (`daily[].code`, the zones and the
  frame, ADR 0127): a shower at 3:00 no longer makes a rainy day. In a trial on one year at 43 stations of France, half as many dry days were shown as
  rainy for the next day (22 a year instead of 44), and 3 % of the strong rains were missed instead of 2. A rain of the night alone stays in the hours
  and in the rain total of the day.
- Chance of rain in France: it is now that of ECMWF's ensemble everywhere, up to the 14th day. In part of the west and the south
  (Brest, Nantes, Biarritz, Marseille…) it was the American ensemble's, which gave more false alarms there when set against the rain gauges, and stopped after
  about ten days. Asked of a self-hosted Open-Meteo only; without one, nothing changes (ADR 0119).
- France under 500 m: from 48 hours ahead on, the temperature, the felt temperature and the dew point of the hours of `/v1/point`
  (`compact=false`) and `/v1/points` come from Open-Meteo's `best_match`, as the minimum and maximum of day 3 do since 2026-12-22,
  instead of ARPEGE. Over one year and 68 stations the mean error falls from 1.74 to 1.28 °C two days ahead. The passage takes six
  hours and is listed in `seams_utc`; the minimum and maximum of the days it reaches follow the hours. Wind, gusts and rain do not change.
- **Home Assistant card**: the copy of the card that Home Assistant serves leaves out its lines of comments, about a quarter less to
  download at the first display after an update. The file of the integration keeps them.
- **Home Assistant card**: on the Map page, the pill of a beach shows the tide at all times: the sea stands behind its white flag as
  high as the tide is full, an arrow says whether it rises or falls, and a second line gives the hour of the next high or low water.
  The peaks of a ski area are white as far down as the snow of Météo-France's model comes, with the depth of the snow at the top while the model is
  not older than 3 days; the sheet of a ski area gives its day. The sheet of a beach of a lake no longer has the waves and the tide
  of the sea near it, and where the sea hardly moves it says that the tide is weak instead of its hours. The beaches and
  the mountains kept by the user have them too. The towns and the beaches now stay on the map while the layer of the tides is on.
  An older instance, without `GET /v1/beaches/tides`, keeps the flag alone.
- **Home Assistant card**: on the Map page, the towns stay where they are when the map moves. Moving it no longer takes away towns
  that are still in view, coming closer only adds some, and going away takes each away once, without blinking. The name of a town is
  shown at once and its weather after, in the same pill. The card asks the integration for the summary of the towns whole
  (`vigie/card/towns_now`), once for every card of the page, so that a town the map comes to has its weather at once at "now"; nothing
  more is asked of the API. With an integration without this command, the card asks for the towns of each view, as before.
  A beach or a ski area comes in only when the towns leave it its room for half a zoom at least. The label of a surf spot stops at the left edge
  of the map instead of jumping to the right over the towns.
- **Home Assistant card, Surf tab**: the gust written small under the wind takes the colour of its step, as on the page of the beach.
- **Home Assistant card, the wind of the Sea page on the one scale**: the wind and gust tiles of the page and of its Surf and Wind tabs take the
  colour of their step (blue, and orange for any gust, until now). The same for the wind of a weather entity on the home page, in
  km/h, m/s, mph or knots. The table of the page takes the step of the exact speed, as its tiles: 19.6 km/h, written 20, has none.
- Home Assistant installation guide: says that the Marketplace and HACS ask for a free GitHub account (a copy by hand does not), that the Marketplace first shows a warning to tick, and that a copy by hand is taken from the latest release.
- **Home Assistant integration 0.15.0**: what is listed here for the card and the integration since 0.14.0 (with 1.8.0). An entry and a card set up
  with 0.14.0 keep their settings and their entities.
- Chance of rain of the hours in France: it is now the chance of rain in that hour alone, corrected by Vigie from two years of rain gauges. It
  was ECMWF's figure for the three hours around, far too high for one hour (where it said 60 %, it rained about one time in four). That figure
  stays in the new field `precipitation_probability_3h_pct`. The chance of a day is unchanged (ADR 0120).
- **By night the image of Meteosat no longer clears a sky the forecast says overcast** (`VIGIE_CLOUD_IMAGE=1`, ADR 0134): it takes low clouds for a clear sky more often then. It still adds the clouds the
  forecast lacks, and nothing changes by day. The files of the shadow say where the rule applied (`kept_overcast`).
- Snow on the ground (`GET /v1/snow/depth`, `/v1/ski/snow-summary`): a snow model more than 14 days old is no longer shown; `/v1/snow/depth` then gives the dated readings of the climatological posts of Météo-France near the place (`measures`).

### Fixed

- The bathing site Pors Don of Ploubazlanec is in its commune: its source puts it 35 km away, by Ploumanac'h. Its place is the beach of the
  IGN's BD TOPO there.
- **Beaches**: the Grande plage of Gâvres is by the sea; its point is a little over a kilometre from the coastline of the IGN and it was
  filed as the beach of a lake.
- **Normals and records of a place**: `GET /v1/climate/normals` takes `elevation` and sets a temperature only against a station within
  200 m of that altitude (a day by the sea no longer beats the record of a station 1,000 m up); `GET /v1/point` gives the altitude of its
  temperatures, `forecast_elevation_m` (ADR 0027, amendment).
- **The light of the drawn sky follows the clouds Meteosat sees** (`VIGIE_CLOUD_IMAGE=1`, ADR 0134): where the image added clouds, `sky_hourly.shortwave_wm2` kept the light of the forecast, and the sky stayed bright blue
  behind an overcast icon. The radiation of `hourly` and of `/v1/points` is unchanged.
- **Drought**: many places read at once no longer use up the budget of VigiEau so soon: the extra reads of the coast stop at half of
  it and one caller gets 40 % at most. A coastal place whose ground cannot be read is not known, never "no restriction".
- Drought of a grid cell of 0.05 degree (`cell`, the site) on the coast: when the node of the cell is in the water, `/v1/drought` and `/v1/point` read VigiEau on the
  ground of the cell and say so (`cell_part`), instead of "no restriction" for a town under restrictions (ADR 0092, amendment).
- Drought of a grid cell of 0.01 degree (`cell`, the Android app) on the coast: when VigiEau's node is in no zone, `/v1/drought` and `/v1/point` read the nodes one
  step around it, on the ground first, and say so (`cell_part`), instead of "no restriction" for a town under restrictions (ADR 0092, amendment).
- **Rivers and groundwater** (`GET /v1/water/levels`): when Hub'Eau gives the list of the wells near a place but not their levels, the note says that the
  groundwater could not be read, instead of answering as for a place with no well. The same for the last 48 hours and the mean flow of
  the month of the main river station.
- Home Assistant card: when Home Assistant restarts or the connection to it is cut, a card of an open dashboard keeps what it showed for about 5 minutes and asks again after 5 seconds, then less and less often; one card out of two could go to « The data of Vigie do not answer for now » until the data came back.
- Home Assistant card: the notice of EUMETSAT for the clouds seen by Meteosat is written with the other sources, under the pages whose weather used that image. The weather entity already carried it in its `attribution`.
- Home Assistant card: the sheet of a town wrote the rain of the day from 0.1 mm and its pill on the map drew a drop from 0.2 mm
  for a whole day, where the strips of the days said « dry »: a forecast day is now « dry » under 0.5 mm there too. The hours,
  the page of one day, the comparison with the records and the measures of the stations still give the bare amount.
- Home Assistant card: when it finds no loaded entry, it says why. An instance that did not answer when Home Assistant started: Home Assistant tries again by itself; the place of the card removed: edit the card and choose its place; the entry disabled or in error: see it in the settings; the option « Weather of the place and dashboard card » unticked: said for a card without a chosen place too. All said « No Vigie entry is loaded in Home Assistant ».
- Home Assistant integration: after a cut of a few seconds (the instance restarting, a line down), the warnings, the earthquakes and the weather are read again about a minute later, then less and less often; their entities stayed unavailable for 5 to 10 minutes. A server that asks to wait (429, 503) is still obeyed.
- West of Germany north of the box of PIAF (49.35 to 53.79 degrees north, 2.19 to 7.66 degrees east, so Muenster, the Emsland and East Frisia): DWD ICON-D2 is asked by its name, as in the Netherlands, so the rain of the next hour is read by quarter hours instead of the hour cut in four, and the current conditions, today, tomorrow and the next 48 hours come from the 2 km model instead of the 9 km one (ADR 0071, amendment).
- **An old answer no longer stands for now while the weather sources are out**: `current` is given for 6 hours at most, then null; the rain of an hour that has ended and the days that are over are left out (also just after midnight, when the first day was still yesterday), in `/v1/point`, `/v1/points`, `/v1/snapshot` and the frame; the days to come stay. A warning drawn from the sea or the air more than 6 hours ago no longer raises `local_alert_level`, and those blocks and the rivers' are null past 24 hours. When both weather providers are out, the more recent of their last answers is served. New fields, absent when fresh: `current_age_s` and `daily_age_s` in `/v1/point`, `fetched_age_s` in `marine`, `flood_risk` and `air_quality`. The Home Assistant integration keeps the days to come of a town or a beach whose `current` is null.
- **A source that is out no longer says "nothing" from its last answer**: an avalanche source whose last bulletin is over gives `unavailable` (null in `/v1/point`), not "no bulletin in force"; "no drought restriction" read more than 24 hours ago becomes `unavailable`, in `/v1/point`, `/v1/drought` and `/v1/drought/departments`, for one type of water too; the aurora products count as unread past 6 hours (24 for the Kp forecast), as do the clouds of the aurora and of the eclipses past 6 hours and the forest fire danger past 24 hours; the snow summary of the ski areas drops a snowfall read more than 24 hours ago. New fields: `stale` and `fetched_age_s` in the `drought` block and `/v1/forest-fire`, `fetched_age_s` in the two drought routes, `stale_sources` in `/v1/sky/aurora`, `next_24h_until_utc` in `storms` when one of the next 24 hours is missing (all absent otherwise), and `snowfall_read_utc` in the snow summary. The Home Assistant card says that the avalanche bulletin is unavailable, no longer "not covered".
- **Pre-alert for Turkey (experimental)**: the stored levels are no longer kept for ever: a run is deleted when a newer one is stored and it is more than 120 days older (`VIGIE_PREALERT_TR_KEEP_DAYS`, `0` keeps everything).
- The state of the sea was named one step too rough: `sea_state_label` and the Home Assistant card now follow the scale of the
  World Meteorological Organization (code table 3700), « agitée » (`MODERATE`) from 1.25 to 2.5 m and no longer from 0.5 m, with
  the French names of Météo-France's marine guide. `sea_state_label` may now also be `SLIGHT` (0.5 to 1.25 m) or `VERY_HIGH`
  (9 to 14 m).
- **An answer that cannot be read is no longer taken for "nothing to report"**: when a source answers HTTP 200 with an empty object, an error written in JSON or an empty document, its last answer is kept and marked stale, or the source is unavailable. Until now the earthquakes (USGS, EMSC), the events of GDACS, the volcanoes of the USGS and the warnings of the United States became an empty list read as a calm world; a place became "without sea", "outside Géorisques" or a massif "without an avalanche bulletin"; the days of the forecast, the hours, the drought, the chances of rain and snow, the stations and buoys of Météo-France and the travel advice of three ministries could be emptied. A bench asks every source of the API with nine kinds of such answers (`tests/every_source.py`).
- Official warnings that could not be read are no longer taken for "no warning". In Home Assistant, the maximum level, the binary sensor and the two Météo-France-style sensors are unknown when no general source of a country of the place answered, or only with an answer read over 3 hours ago; the surf and beach verdicts (`warnings: unknown`) follow the same rule. Vigicrues, the tsunami messages or Norway's NVE alone no longer prove that nothing is in force. The card then says "Warnings unknown" (and "Vigicrues: not read") instead of no warning. A warning already read stays while it is in force.

## [1.8.0] - 2026-12-24

### Added

- **Online demo of the Home Assistant card, the Map page**: the main towns of the world have their temperature of now, and those
  around the three places the coming hours and days too; choosing another place shows its own map (the map of the place before
  stayed on the screen).
- **Home Assistant card, its settings in six sections**: My places, Home page, Appearance, Pages, Alerts and Advanced (folded). New: the order of
  the blocks of the home page (`home_order`), how many hours and days it shows (`home_hours`, `home_days`), what a touch on them opens
  (`home_touch`), the delay and the pages of the screen at rest (`idle_delay`, `idle_pages`), and the order of the beaches and of the
  saved places. Each keeps the drawing of before until it is set, and a card already set up does not change.
- **Home Assistant card, units, size of the text, density and animations**: the wind in km/h, knots, m/s or mph (`wind_unit`), the
  temperatures in °C or °F (`temp_unit`), the whole card 15 or 30% larger for a screen read from afar (`text_size`), more or less
  room around the blocks (`density`), and nothing that moves (`animations: none`). The colours and the thresholds do not change with
  the unit, and a card already set up is drawn as before.
- **Lightning seen by Meteosat, read in shadow, off by default** (`VIGIE_LIGHTNING_SHADOW=1`, ADR 0064): the flashes over France and around, from the
  DWD's public layer, every five minutes. Stored to learn how reliable and how late the source is; nothing of it is shown or served.
- **Monitoring**: `/internal/metrics` tells the memory in use from the memory kept by the allocators: `vigie_api_python_live_blocks` (the
  blocks Python holds) and `vigie_api_malloc_bytes` (`used`, `free` and `mapped`, where the C library is glibc).
- **A place asked at an altitude in `/v1/points` gives its hour by hour temperature** (`temp_hourly`), as
  `/v1/point?compact=false&elevation=` does: the same hours, values and seams, for the curve of the days at the top of a ski
  area. A place asked without an altitude reads as before, byte for byte.
- **The learned rain told of the terrain and of the air above, in shadow, off by default** (`VIGIE_RAIN_ALOFT_SHADOW=1`, ADR 0114): a second calculation
  at the same gauges, with the relief, the wind, the humidity and the clouds of NOAA's GFS, written beside the first. Nothing of it is shown or served.
- **The learned rain told of two rain forecasts, in shadow, off by default** (`VIGIE_RAIN_FORECASTS_SHADOW=1`, ADR 0115): the chances of rain of the next
  90 minutes worked out again with what Météo-France's AROME-PI and the DWD's ICON-D2-RUC forecast, written beside the others. Nothing of it is shown or served.
- **Learned rain, worked out in shadow, off by default** (`VIGIE_RAIN_MODEL_SHADOW=1`, ADR 0113): the rain at the ground and the chances of rain over 90
  minutes, at the public rain gauges of metropolitan France, from the radar, the air at the ground and the neighbouring gauges. Stored to be
  compared with what the gauges measured; nothing of it is shown or served.

### Changed

- **Online demo of the Home Assistant card**: the card shows at once on a phone, under two lines of settings instead of two thirds of
  a screen; it opens on the drawn sky, in the dark theme, and the three styles of the forecasts can be chosen; Tokyo shows the
  weather of Vigie on its home page instead of an almost empty card; the answers were recorded again.
- **Home Assistant card, the page of a day**: a touch on an hour, on a day or on the title of a strip of the home page now opens that
  day hour by hour, in the three styles, and "‹ Home" comes back to the same place; dragging a strip still scrolls it. The page
  replaces Details (`details` in a configuration keeps working, its tab is now "Day" and opens on today): one sentence for the
  day, the hour chosen over the ribbon it is chosen on, then the sunshine, the UV, the chance of rain, the sun and the moon. The
  rain by 5 minutes and by quarter hour stay under today, the chances per 3 hours under the days they reach. After the 72 hours
  of the API the wind is said once for the day, never spread over its hours. The strip of 48 hours and the hours of sunshine of
  seven days, which the home page shows, are no longer repeated there.
- **Home Assistant card, the Map page**: the places kept and the place of Home Assistant are drawn as towns, with the same weather at
  the moment chosen in the bar and a small round mark of their own; they come before the towns and the pins of the spots. A place
  kept as a "Beach" (the icon once called "Sea") or a "Mountain" has the pill of one, and its sheet the sea and the tide, or the
  altitudes and the snow of the ski area nearby. A town is no longer drawn under the button of the places, nor
  under the views of the tides.
- **Home Assistant card, one look on every page**: green says what is chosen and what opens, nothing else (a page in full green; a
  view, a day or an hour ringed in green over a light veil, where the Sea and the Mountain used white). The rain has one scale
  everywhere, blues then orange from 16 mm/h and red from 32, with deeper blues in the light theme; only the radar of the Map page
  keeps the colours of its images. The Sea, Water & Soil and Map pages open with a sentence that says what they show, as the Mountain
  and Climate do. One title for every block, three roundings, six sizes of text; temperatures and winds without a decimal, waves with
  one, a true minus sign.
- **Home Assistant card, the Map page**: a beach and a ski area are told from a town at a glance: their pill has a band of colour with
  a white flag for a beach and snowy peaks for a ski area, instead of a small grey icon before the name.
- **Home Assistant card, outside France**: the home page shows the weather of Vigie as in France (now, the rain of the hour, the hours
  and the days), and the Day page opens there too; until now a place abroad needed a weather entity of Home Assistant. A card with a
  weather entity chosen keeps its home page as it is.
- **Home Assistant card, the wind on one scale**: its figures, its gusts, the band of the drawn sky, the compass of the home page and the
  badges of the Map page take the same six colours, on Beaufort's steps (from 20, 29, 39, 50, 62 and 75 km/h) instead of four
  scales. The white figures of the band all read at 4.5:1 now.
- **Home Assistant integration 0.14.0**: what is listed here for the card and the integration since 0.13.0 (with 1.7.0). A card set up
  with 0.13.0 keeps its settings: its Details page is now the page of a day.
- **Home Assistant integration, an instance that is away or asks to wait**: a `Retry-After` is respected, route by route (an hour at
  most); a part of the weather that fails is asked less and less often instead of at every read; the installations no longer all
  come back, nor read the rain of now, at the same second.
- **Home Assistant card, the stations of the Mountain page are the same on every screen**: they belong to the entry, like the
  beaches and the places kept (`vigie/card/stations`, `/set`, `/subscribe`; `.storage/vigie.stations`), instead of the
  configuration of each card. Nothing changes until the stations are changed once in a card's editor: that writes the list for
  the entry, which then comes before the `stations` of every card's configuration; these stay there as a fallback.
- **Home Assistant card, the tides of the Map page**: three views with one question each, Now, When? and How much?, replace the
  Relief, Isolines and 3D Prisms styles. A sentence says what the map shows, ten ports of France give their next water, a button
  runs the next 48 hours, and the page says what the weather adds at the tide gauges, why the tide is strong or weak (the Moon and
  the Sun) and the estimated coefficients of fourteen days. The other layers step back while the tides are on, and a link brings
  them back. The ports come from the file of the website of the instance (`vigie/card/tide_ports`): without the website, or with
  an integration not updated yet, the views are drawn without them.
- **Memory of the weather caches**: the hours of a forecast share the list of their field names instead of keeping one copy each,
  which was the larger part of what an hour took in memory. Nothing changes in the answers.
- **Pollens, soil moisture and the wind of the stations**: an answer whose lifetime just ended is served at once while the source is
  read again, instead of making the caller wait for a slow source (up to 30 s and more for the pollens). An answer is older by a few
  minutes at most for the stations, and by 3 hours for what changes once a day. The warnings, the hazards and the weather of a point
  are read as before. ADR 0112.
- **`WS /v1/stream` is bounded**: 500 connections at once for the instance (`VIGIE_STREAM_MAX_CONNECTIONS`; the next one gets a 503 with
  `Retry-After`), 30 messages at once then one a second for a client, 4,096 characters a message. The Home Assistant integration sends
  one message per place and tries again by itself when it is refused.

### Fixed

- **Credits**: the credit of the air quality carries the two sentences the Copernicus licence asks for (modified information of the year, no
  responsibility of the European Commission or ECMWF).
- **Canada**: an alert that takes the place of another one (`status_en` `changed_from`) says so (`status` `update`); it was served without a
  status.
- **Home Assistant card**: on a phone, the pill of a long warning ("Orange waves and flooding") no longer covers the day of the week in
  the head of the home page: the date is written shorter beside a smaller clock, then the pill goes on two lines.
- **Home Assistant card, four small defects**: the pills of the soils and of the drought on the home page open Water & Soil, the tab
  that says them, instead of Risks; "now", the first hour beside it and the towns of the map turn to day at the sunrise and to night
  at the sunset, no longer at the next hour ("Clear night" at 8:30 for a sun up since 8:07); a long name of the place beside the
  time of the answer, the pill of a warning or the tabs is written smaller, then on two lines, before it is cut; at the keyboard,
  the arrow keys scroll the strip of hours or of days they are pressed on instead of changing the page, Escape closes a menu or a
  sheet of the map, and the focus comes back where it was when the card draws itself again.
- **Home Assistant card**: when it snows in the hour beside the pill of the avalanches, the home page fits its card again (7 to 13 px too
  tall with the hours in clouds, at 300 to 360 px and from 700 px, 3 to 4 px without the band of the sky): once the days have nothing
  left to give back, the hours do, their veil of rain first, then their curve. The gauges beside now are 8 px wider from 520 px: a word
  a hair too long put the four of them on a line of their own.
- **The lines of the sun and the air's ring part from what is under them at 3:1**: on the drawn sky the golden line of the
  light and the arc of the sun lie on a casing of the sky's night one pixel wider on each side (they read 1.6:1 at best on
  the blue of the day and on their own glow); the two dotted days of reference stay discreet, as they were; in the light theme
  the gold course of the sun in the band of the sky lies on a darker edge of its hue (1.7:1 on the card), and the sun is
  edged in it; on one line, the course stops just over the horizon (it covered it at night) and the moon takes the edge of
  the full band; the dark theme unchanged; the bands of the air's ring other than the one of now, at 28 %, are as faint as
  they can be while they read at 3:1 on the gauge's tile (1.4 to 2:1 before). Their colours are kept.
- **The image no longer waits without limit for an answer under way when it stops**: the API gives it up after 4 seconds, then writes what
  it writes when it stops, instead of being killed at 10 seconds before that.
- **Home Assistant card, after a restart**: a dashboard left open while Home Assistant restarts fills by itself a few seconds after it
  is back (it could stay without data for 5 minutes, and leave out the Map page or its layers until the page was loaded again): what
  is refused while the integration is not there yet is asked again after 5 seconds, then less and less often. The forecast of a
  weather entity is followed again too, and a card taken away while it asks for it no longer leaves that subscription behind.
- **Home Assistant card, the page of a day**: the strongest gust is written beside the green frame of the hour chosen, no longer
  across it.
- **Home Assistant card, the Map page**: the wind, the towns and the rain put back over the tides ("Bring them back") stay so at the
  next opening on this screen, instead of being asked again each time; the weather of the towns shows as soon as the background is
  there after a move, without waiting for the images of the rain or the wind, and a request turned down for a moment is made again;
  no town under the label of a port; the colours of the legend of the rain are visible again; the moving wind rests while the map is
  out of the screen.
- The Sea page of the Home Assistant card fits again under its sentence: on a narrow phone the sentence says the sea and its waves, the next tide staying in the page.
- **Home Assistant card, the storm tile of the home page** says the expected rain on a last line: it took the place of the rain tile, and
  the rain with it.
- **Home Assistant card**: a swipe goes through the tabs of the Sea and Mountain pages before it changes the page, as on the Place page.
- **Home Assistant card, the Map page**: on a wide card with the tides, the wind and the rain, the places kept and the towns beside the
  panels at the bottom keep their weather (the whole width was left empty); the home gives way to the places kept near it, and to
  the tide of a port near it when the other layers are shown too.
- **Home Assistant card, the lists kept**: a kept beach the instance no longer lists, or a list of spots not read yet, no longer
  blocks every change of the beaches; the places are asked again after a failed first read (they were off until the page was
  loaded again); the editor says when the beaches could not be kept; keeping a point less than 100 m from a place kept already
  selects that place instead of making a second one; the beaches, the places and the stations are followed again when the
  connection to Home Assistant comes back; a card without `entry_id` writes to the entry whose list it read.

### Security

- **Home Assistant integration, diagnostics**: the title of the entry, which may be an address, is redacted, and an error of the stream
  no longer names the host of the instance.

## [1.7.0] - 2026-12-22

### Added

- **Monitoring**: `/internal/metrics` says why a read of a collector's cache missed, in `vigie_api_provider_cache_misses_total{provider, reason}`: `cold` (the key was not held and was not dropped while fresh), `ttl_expired` (held, its lifetime is over), `evicted_before_ttl` (dropped by the cap of the cache while it was still fresh, then asked again) and `forced` (the caller asked for a refresh). Each miss of `vigie_api_provider_cache_requests_total` counts one reason, and that counter is unchanged. The keys, which can be places, are never in a label: a bounded ring of at most `cache_max_entries` dropped keys, read in constant time, tells the second reason from the first.
- **The regions of a grid cell**: a client that sends the node of its grid cell instead of its position says so with `cell`, the
  width of the cell in degrees, on `/v1/avalanches`, `/v1/drought` and `/v1/point` (ADR 0092). Avalanches then list in `cell_regions`
  the answer of every BRA massif and Euregio micro-region the cell touches, so that the client keeps the bulletin of its own region
  (Briançon is in the Queyras, the node of its cell in the Thabor). A node outside VigiEau's territories whose cell reaches into one is
  read on the covered part of the cell, at most three nodes, and the answer says where in `cell_part` (Halluin's node is in Belgium for
  the bundled borders, so its drought was missing). An answer without a zone is never taken as "nothing in force".
- **An anonymous count of the clients, off by default** (`VIGIE_CLIENT_COUNT=1`, ADR 0085): each day, how many different callers read `/v1` and how many reads, under the first word of their `User-Agent` (`HomeAssistant`, `okhttp`...). The addresses stay in memory under a key that is forgotten at midnight; the database keeps only counts (table `client_usage`). Read them with `python -m app.client_usage`.
- **Grid a point's weather was read at, and a ceiling of new fine nodes**: `GET /v1/point` answers `forecast_grid_deg`, the step of the grid node the weather was read at (`0.01` when the forecast is the one of the `0.01°` node asked with `forecast_grid=0.01`, the forecast cell, `0.05` by default, in every other case, `null` without weather). The `0.01°` nodes the fine cache does not hold yet are read from the gateway up to a ceiling an hour (`VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR`, half the nodes the fine cache holds by default: 256); past it a new node is answered with the forecast of its `0.05°` cell, without an error, and `forecast_grid_deg` says so. A node already held is still refreshed at its node. `vigie_api_fine_forecast_nodes_total{outcome}` counts the reads (`held`, `let_in`, `refused`). ADR 0098, amendment of 2026-12-19.
- **Weather of watched places in France**: `GET /v1/point` accepts `forecast_grid=0.01` on a `0.01°` grid node in metropolitan France and Corsica (422 on raw coordinates or outside France, ADR 0092 and ADR 0098) to read Météo-France's AROME HD / ARPEGE forecast through the `vigie-meteo` gateway at ~1.5 km in an isolated bounded cache (`VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES`, 1,024 entries / 512 nodes by default), leaving the default `0.05°` grid and Open-Meteo's global completion unchanged.
- Bundle the offline French mountain refuges and shelters catalogue (`app/data/fr-mountain-shelters.json.gz`, 2,571 active IGN BD TOPO entries with RGE ALTI ground elevations, Licence Ouverte 2.0, built by `tools/build_fr_shelters.py`) and expose `GET /v1/hiking/shelters` and `GET /v1/hiking/shelters/map` with zero runtime calls and explicit unverified/non-routed caveats (ADR 0110).
- **Home Assistant card, the rain and the wind of the home page in the three styles**: two shared settings, `rain_style`
  (veil, ribbon, columns or the figures alone) and `wind_style` (band, pills, line or the figures alone), draw the hours and
  the days the same way in the drawn sky, the clouds and the classic style; `auto`, the default, keeps each style's own drawing.
  A drawn wind carries its gusts, without its unit in the days of the classic and clouds styles, and reads at 4.5:1 on their
  tiles in both themes. The cards set up before keep `sky_rain` and `sky_wind`, read for the drawn sky alone; the visual editor
  writes the shared settings in their place and never the defaults. `sky_animation` also moves the drops and the lightning of
  the icons of the classic and clouds styles.
- **Home Assistant card, a Surf page and a Beach page** beside the Sea page, for the beach already chosen there. Surf: the round of the
  site's map, the note of the hour, the swell against the axis of the beach, the sea floor in section with the estimated place where the
  waves break, what the profile says, then the hours and days to come. Beach: the sea in a word, the weather now, the sand left by the
  tide, baïnes, lifeguards, water quality, sun, UV, rain and fishing, the tide of the day, then the weather and the sea of the next
  hours and days. The integration now asks the forecast of the spot for three days and reads the air at its cell and the sea floor
  (kept a day); a beach without a survey keeps every other part, and nothing is drawn in place of a missing profile. The online demo is
  recorded again with the pages. [ADR 0084](docs/decisions/0084-home-assistant-card-surf-and-beach-pages.md).
- **Home Assistant**: two sensors per place in France and its overseas territories, `vigilance today` and `vigilance tomorrow`, in the format of the HACF "Vigilance Météo France" card (`custom:meteo-france-vigilance-card`): the colour of the day and the phenomena with their hours, from Météo-France's warnings, without a Météo-France key (ADR 0086).
- **Mountain page of the Home Assistant card, a cross-section first**: the Area tab opens on a drawing of the area at the hour
  of the cursor (top, base, freezing level, the bands of the avalanche bulletin while it is in force, and one sentence on snow
  or rain at the top and at the base), then the runs of the area where the instance serves them (`/v1/ski/pistes`, read once a
  day: grade, top, bottom, aspect, and a rose of their aspects beside the bulletin's), and the areas near the station.
- Added open-ocean EOT20 tide field map layers to the Home Assistant integration (`vigie/card/tide_field`, authenticated `/api/vigie/{entry_id}/tide_field/grid.bin` relay with LRU cache and 404 fallback) and the Lovelace card (Relief, Isolines, and 3D prisms styles with local time slider and playback, ADR 0104).
- Home Assistant integration: the beaches and ski areas of France that the summary of the towns lists come to the card with it (`vigie/card/town_places`, by box of the Map page), without a request of their own, for the Map page to draw them as towns.
- **The last answer of 22 sources survives a restart**: the warnings, avalanche bulletins, storms, tsunami messages, pollens,
  sargassum and nuclear notices of sources with no second provider are kept in `vigie.db` (`collector_kept`) after each new read,
  and read back only when the source fails with nothing in memory, as after a deployment: the answer is then served `stale`, with
  `fetched_age_s` counted from its read, up to 6 hours (36 h for the avalanche bulletins, 48 h for the pollens and the sargassum,
  7 days for the ASNR notices), instead of `unavailable` or a 503. A national warning copy gives way to MeteoAlarm when MeteoAlarm
  answers. No key that names a position is ever written. `VIGIE_KEPT_ANSWERS=0` turns it off (ADR 0099).
- `GET /v1/rain/field` and `GET /v1/cloud/field` say `complete`: false while the frames of a first read after a quiet while, or of a new run, are still being made, so that a client asks again soon instead of keeping a short list.
- **MOS rain probability**: added `LightGBMModel.predict_probability()` and optional `MosBundle.rain_prob_model` (falling back to `empirical_rain_probability_1mm()`) in `app/services/mos.py`, with coordinate-free LOSO J+1 CQR measurements and `DailyForecast.wind_max` verification in `docs/measurements/mos-loso-cqr-2026-12.md` (amends ADR 0107; no bundled weights, no `/v1/point` change).
- **MOS calibration**: added `app/services/mos.py` (pure Python, no ML runtime dependency, no network calls) for multi-model ensemble features, LightGBM v4 numeric tree evaluation, CQR P10-P90 interval calibration, empirical rain probability (>= 1 mm), and strict fallback to `best_match`, with the coordinate-leakage and `FXY` wind audit recorded in ADR 0107 (no API endpoint or frame change yet).
- MOS module (`app/services/mos.py`) gains optional ADR 0106 geometric terrain shelter features (`svf`, `tpi_500m`, `sx_mean`, `sx_max`, `sx_upwind`), `include_terrain` / `use_terrain` flags, and explicit `missing_terrain` fallback to `best_match` when a terrain bundle receives no relief data; 21-station LOSO wind-shelter measurements are recorded in `docs/measurements/wind-shelter-mos-2026-12.md` (ADR 0107).
- **Metrics**: `vigie_api_points_cells_total{reason}` counts the cells (0.05-degree nodes, once per request) asked of `GET /v1/points`, by whether the cell is one of the nodes of the towns of `GET /v1/towns/weather` (`grid_lat`, `grid_lon`): `reason` is `in_summary` or `not_in_summary`, nothing else. A count only, no place or visitor. `not_in_summary` is an upper bound of the cells a map's pills ask for because the summary does not hold them, not the fallback rate of the site: every other client of `GET /v1/points` is counted too. [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
- **Weather of several places at their altitude**: `GET /v1/points` takes `at=lat,lon,elevation` and gives the weather of
  `/v1/point?elevation=` there (the weather code of now read on the radar included), with the altitude it used (`elevation_m`) and
  the low clouds of its hours (`cloud_low_pct`): the top and the foot of a ski area in one request. A place asked without an altitude
  reads as before, byte for byte.
- Expose four already-cached hourly fields (`feels_like_c`, `dew_point_c`, `shortwave_wm2`, `freezing_level_m`) on `GET /v1/points` (`PointsHour`) with zero extra upstream calls and strict `None` preservation, and update the `ign_bdtopo` Géoplateforme terms-of-use record (`cartes.gouv.fr/cgu/`, 2024-10-15) (ADR 0110).
- **Monitoring**: `/internal/metrics` carries `process_cpu_seconds_total`, `process_resident_memory_bytes` and the other `process_*` series of the process the API runs in, on Linux (the registry of the application is its own and did not have them).
- **Monitoring**: `GET /v1/health` gives each provider's `data_updated_utc` and `data_age_s`, and `/internal/metrics` the gauge `vigie_api_provider_data_age_seconds`: the age of the update time the provider's own answer carries, not of our last read. For a provider whose answers carry such a time (the warnings feeds of Météo-France, MeteoAlarm, the DWD and others), a list it stopped updating while still answering `200` now shows. Null (no sample) when its answers carry no time: unknown, never fresh. Nothing alerts on it yet; the limits are to be chosen from what a week of real values shows.
- **Images computed between two radar images** ([ADR 0111](docs/decisions/0111-computed-radar-images-between-two-measured-ones.md)): `GET /v1/radar/{area}` says in `computed` how to ask for one image a minute between two measured ones, and `GET /v1/radar/{area}/computed/{start}/{end}/{epoch}/{z}/{x}/{y}.png` relays their tiles. They are moved along the motion of the showers by the gateway, marked `X-Radar-Computed: 1`, and never listed in `frames`: they are not measures. A gateway without them answers as before (`computed` is `null`).
- **Rain forecast map, where its steps are read**: the series `vigie_api_rain_nowcast_frames_total{source="gateway|portal"}` of
  `GET /internal/metrics` counts the steps of the six-hour rain map (AROME-PI) made since the start, by where they were read: the
  gateway, which sends no request to the Météo-France portal, or the portal. Until now a map served entirely by the gateway showed
  `calls_24h: 0` and nothing said how much it worked. No answer of the API changes.
- **Daily check of what the instance serves** (`tools/check_served_points.py`, a job of the live-feeds workflow at 05:53 UTC): it
  asks the running instance for 12 witness places (`/v1/point`, web profile), every radar area and `/v1/health`, and fails when a
  block is empty, `null` or `unavailable` although every source behind it is healthy and covers the place, or when a time stopped
  moving (a radar image over 30 minutes old, a run of AROME-PI over 6 hours, a town summary over 2 hours, archives that no longer
  write). A block outside its area is never counted; an empty block whose source is down is reported without failing (the server's
  alerts watch that). Defects already known are listed in `KNOWN`, reported without failing, and reported as gone once fixed. The
  matrix of the places and blocks is in the summary of the run. About 20 requests to the instance, none to a provider.
- **Ski pistes**: add `tools/build_ski_pistes.py`, bundled IGN `RGE ALTI HIGHRES` + OpenStreetMap downhill piste catalogues for 15 pilot French Alpine ski areas (`app/data/ski-pistes/`, ODbL 1.0 + Licence Ouverte 2.0), and read-only `GET /v1/ski/pistes` and `GET /v1/ski/pistes/{area_id}` endpoints with 360-degree horizon profiles, terrain exposure, Winstral `Sx` wind shelter and lift matching (`open_status` always `null`, ADR 0109).
- **Surf**: the profile of the sea floor in front of each surf spot of Nouvelle-Aquitaine, read once in the lidar survey Litto3D
  2020-2022 (Shom - IGN, Licence Ouverte 2.0) and bundled as `app/data/surf-seabed-profiles.json.gz`, with a notice. It is not served yet:
  `tools/build_seabed_profiles.py` builds it from the archives one at a time and deletes each after reading.
- **Surf**: `GET /v1/surf/spots/{id}/seabed` serves the profile of the sea floor in front of a spot (five profiles of 121 points, a
  point without a value stays `null`, with its survey date, its vertical reference and its credit); a spot outside the survey answers
  `status: "not_surveyed"`. Cacheable for a day. [ADR 0084](docs/decisions/0084-home-assistant-card-surf-and-beach-pages.md).
- **Tides (surge prediction, offline module)**: add pure-NumPy `SurgeTCN` inference (`app/services/surge_prediction.py`) with bundled ADR 0105-aligned `+24 h` and `+48 h` weights (`~219 KiB` each, zero PyTorch/ONNX dependency) and strict fallback to ADR 0017 or plain tide, leaving `GET /v1/tides` and official *vagues-submersion* warnings unchanged until 48 h weather and 60 h hourly REFMAR feeds are wired (ADR 0108).
- Offline horizon builder (`tools/build_horizon_profiles.py`) gains `--fill-far-copernicus` backed by a pure-Python `COP-DEM-GLO-30-F` COG reader (`tools/copernicus_cog.py`) that fills only far-field cross-border nodata gaps without mixing near-field datums, recording `far_fill_source`, `far_filled_pct`, and mandatory DLR/Airbus/Copernicus notices when used (ADR 0106).
- **Terrain horizon builder**: added offline tool `tools/build_horizon_profiles.py` to generate 180-byte horizon profiles from IGN RGE ALTI (`wms-r` BIL32 and altimetry endpoint, zero Terrarium dependency), verified the IGN Géoplateforme API terms of use (`cartes.gouv.fr/cgu/`, 2024-10-15) in `app/commercial.py`, and recorded the Copernicus DEM `COP-DEM-GLO-30-F` licence check in ADR 0106.
- **Terrain horizon**: added `app/services/terrain_horizon.py` (pure NumPy, DEM-agnostic, no network calls) for 180-byte horizon profiles, topographic shadows, SVF, slope/aspect/TPI and 8-sector Winstral Sx, with the DEM licence audit recorded in ADR 0106 (no API endpoint or frame change yet).
- **Tides**: Added `GET /v1/tides/field` and `GET /v1/tides/field/grid` (`vtid-1` binary format) serving a 0.25 degree open-ocean EOT20 harmonic grid (8 dominant constituents, 66 S to 66 N, quantized to 5 mm) for client-side animated tide map layers without per-frame API calls ([ADR 0104](docs/decisions/0104-tide-map-wave-and-height-layers.md)).
- `GET /v1/towns/weather` lists the 251 ski areas and the 3,624 beaches of France after its 3,832 towns (ADR 0095): two columns at the
  end of a row, `kind` (`town`, `beach`, `ski_area`) and `place_id` (the identifier of `GET /v1/beaches` or `GET /v1/ski/areas`), so
  that a map can draw them as it draws a town. 7,707 rows, 4,887 nodes, 50 requests of 100 places a read (26 to the gateway, 24 to the
  self-hosted Open-Meteo), 100 an hour; the ceiling of our own `towns_weather` goes from 135 to 170 requests an hour.
- **Weather of the towns**: `GET /v1/towns/weather` has two columns at the end of each row, `grid_lat` and `grid_lon` (in `fields` and `units`, degrees): the node of the weather grid the town is read at, the very two numbers asked of the instance, so a client no longer rounds the town's position itself (the API rounds half to even, JavaScript's `Math.round` half up: 22 of the 2,165 towns fall on another node, 1,933 nodes against 1,937). They are known before the first read and `null` only for a town no instance of ours reads. They add 24 KB to the answer (+9.5 %) and 10 KB gzipped (+13.1 %). A client that reads a row by the name of a column is not affected. [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
- **Weather of the towns**: `GET /v1/towns/weather` has a field `oldest_time_utc`: the oldest `time_utc` of the rows (null when no town has a reading), so a client can tell that one batch keeps failing, which `stale` (the newest reading) does not say. The pages of the contract say what `count`, `read_count` (rows that have a reading: 2,165) and `towns_weather.read` of `GET /v1/health` (readings held, one per node and source: 1,933) count, and that a client reads the age of a town from that row's `time_utc`. [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
- **Weather of the towns**: `GET /v1/towns/weather` has a column `rain_3h_mm` (added at the end of `fields` and `units`): the rain of the three hours that start at the start of the hour of the reading, mm, the sum the maps add up for the rain of a pill at "now" (`sumOf(next3)`). It is `null` when one of the three hours has no amount, never a smaller sum. The instances are asked four hourly steps (`forecast_hours=4`). A client that reads a row by the name of a column is not affected. [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
- **Monitoring**: `vigie_api_visitor_distinct_cells_current_hour` and `vigie_api_visitor_distinct_cells_last_hour` (no label) count the distinct forecast cells of 0.05 degrees that visitors asked `GET /v1/point` and `GET /v1/points` for, this UTC hour so far and in the hour before: the number the cap of the weather cache has to be sized on. The read-ahead of the main towns and `/v1/watched-points` do not count. A cell is a whole number kept in memory for the hour and dropped when it ends, never in a label, a log line or an answer; the set holds at most 32 768 cells, so a count that reads that is "at least".

### Changed

- **`cell` takes a node only**: with `cell`, `GET /v1/point`, `/v1/avalanches` and `/v1/drought` answer 422 when `lat` and `lon` are
  not a node of the grid of that width (a raw position), as `forecast_grid` does; before, the position was read as it was. The
  site and the app send nodes. ADR 0092, amendment of 2026-12-20.
- **Drought metric, what one outcome is**: the help of `vigie_api_provider_availability_outcomes_total` now says one outcome per
  answer of zones kept, not per collection: when VigiEau's second request for a point (with its commune) is refused, fails or is
  not JSON, the first answer is the one kept and counted, and no failure is counted; the list of departments gives none. The
  counting itself is unchanged, and now tested on the second request.
- **Weather of France, day 3 temperatures from Open-Meteo's public answer**: the minimum and maximum temperature of day 3 (today + 3) of a point in France now come from Open-Meteo's `best_match` instead of the Météo-France models, which were further off at that range against observations (2.18 against 1.58 °C on the minimum, 1.79 against 1.40 °C on the maximum, 8 stations over a year; ADR 0028 amended). The other fields and days are unchanged; no extra request.
- **Home Assistant card, the nights of the days of the clouds style**: each night is shaded from the top of the clouds to just
  above the amounts, under the icons, the clouds and the veil, darker in the light theme so that it shows there as in the dark
  one; every figure of the days still reads at 4.5:1 in both themes.
- **Home Assistant card, the frost and the storm on the home page**: a storm shows the same in the three styles of the hours and
  the days, a bolt on each stormy hour and after the name of each stormy day: AROME's lightning over the hours it covers, and
  past them or outside France a weather code of storm (95 to 99), counted as likely; the drawn sky took its bolt from the code
  alone, and missed the storms AROME saw. The temperatures below 0 °C have colours of their own in the whole card (lavender,
  violet, then magenta as it gets colder) from the figure written "0°" ("0,4°" is not frost); the curves of the clouds and of
  the drawn sky mark 0 °C with a dashed line where they go through it, which gives way to the figures written across it; the
  feels-like and the water of the sea are coloured as the air. Every degree reads at 4.5:1 at least on the card and on the tiles
  of the strips, in both themes; a figure on a column of the clouds style is made to read on the column where it is, under the
  whole figure (across the edge of a night or of two days, on both), and the scene of the beach, dark in both themes, writes its
  temperatures in the dark theme's colours.
- **Home Assistant card, as high as its page**: a page longer than the card's 824 px (the Surf and Wind tabs of the Sea page,
  the risks of the place, the tabs of the Mountain page on a phone) no longer scrolls inside the card, which cut the table of the
  area of a station at its last row on a dashboard: the card grows with it, and comes back to 824 px on a shorter page. The home
  page and the Beach tab still fit the 824 px. In a sections view the card asks for the height of its content (`rows: auto`).
- **Home Assistant card, the layout of the classic and clouds strips of the home page**: each hour and each day has a small
  header, tinted from plain to gold by its sunshine, as the drawn sky, its label reading on it at 4.5:1 or more (white in the dark
  theme, on a darker gold, the drawn sky's too; in the light theme the accent of now and today darkened); the classic tiles
  write their figures in the colours of their steps,
  with the UV from 3; the clouds style draws its rain in a veil at the finest step of the answer, as the drawn sky
  (its scale in the title of the days in the colours of the veil), with its amount under each hour, and writes its wind and its
  gust 5 km/h or more above it in their colours, as the classic style. The old drawing is not kept as a setting.
- **Home Assistant card, light theme**: the first class of the radar is written in a deeper blue in the figures of the strips and the tables, the rain from 0.1 mm/h and the chance of rain from 30 % alike (one scale everywhere): its base is #356d8b, in place of the radar's #a6cee3, which once made readable came out a pale grey-blue (#536772). Each figure still reads at 4.5:1 at least where it is written: the strips write it #326884, the tables of the Sea and the Mountain #30627d. The dark theme and the colours of the radar do not change.
- **Home Assistant card, the path of the moon is its real height** (drawn sky): it was a half-parabola four fifths of the band for
  every night; it now rises to the height the moon really reaches at the place (the `altitude_deg` the API already gives for each
  pass), on the same scale as the sun's arc, so the two can be read against each other. In the hours the height is written beside
  the moon's disc. An answer without `altitude_deg` keeps the old drawing.
- **Home Assistant card, the Mountain page in three tabs** (sketch B of 2026-12-19, as the Sea page): **Area** (open first) has the avalanche level and the snow
  on the ground in a summary, a ribbon of the next 72 hours at the top (the freezing level between the lines of the top and the base of the area, the wind and
  its gusts, the precipitation of the hour) with one cursor, and the table of the hours centred on it; **Avalanche** has the bulletin; **Altitude** keeps the
  tiles, the snow on the ground from the top down, the 24 hours at the top and at the base and the days. The tab and the hour are kept while the page stays;
  the stations and the page opened from a ski area of the Map page work as before. Nothing that no source serves is drawn (no webcam, no rain and snow limit,
  no slope angle, no snow of the hour: only the precipitation).
- **Home Assistant card, the figures of the strips of the home page**: a figure takes the colour of its step, as in the tables
  of the Sea and the Mountain. In the classic and clouds styles: the wind and the gusts from 20 km/h (the hours of the clouds
  style write a gust from 60 km/h only), the rain in the classes of the radar (a day in the class of its wettest hour), the
  chance of rain from 30 %, the sunshine of a day from 1 hour in golds, and in the classic style the fresh snow from 1 cm in
  lavenders. In the drawn sky, the rain of the hours and of the days takes the classes of the radar; its wind stays white on its
  band, and its gusts keep their own colours from 60 and 80 km/h in the pills and the line. Each reads at 4.5:1 at least on the
  grounds of the strips in both themes, and in the clouds style on its column where it is written (the sunshine of the days on
  the gold of a sunny column). The temperatures keep the colours of their scale. No dash any more: an unknown value is left out, the bar of the classic
  days and the line under the rain of the clouds style are gone, and the gust of the drawn sky sits in a small chip after the
  speed instead of after a dash.
- **Home Assistant card, the arc of the sun is its real height** (drawn sky): until now it was a parabola of the same height every
  day; it now follows the height the sun really reaches at the place, low in winter and high in summer, on a scale that goes to
  the highest day of the year there. Two dotted lines behind it show the highest and the lowest days of the year, so that a day
  reads between its two seasons. In the hours, a taller band (62 px instead of 34) also writes the highest height of each day
  in degrees and graduates the band at 30 and 60 degrees; the moon's arc is unchanged.
- **Home Assistant card, the figures of the tables in colour**: in the tables of the Sea and Mountain pages each figure takes the
  colour of its step and stays written (the owner's choice, "the digit coloured"): the wind and the gusts in the five steps of the
  Vigie website (from 20 km/h), the rain of an hour in the classes of the radar, the temperature on its ramp, the waves by the
  classes of Douglas (from 0.5 m) and the freezing level against the foot and the top of the station. Every coloured figure reads
  at 4.5:1 at least, in both themes and on the chosen hour. The steps are one table of the card (`SCALES`).
- Home Assistant card, Map page: the beaches and the ski areas of France are pills of the list of the towns, shown and spaced like them, with waves or a mountain before their name; their sheet adds the sea, the tide, the UV and the bathing water of a beach, or the altitudes, the temperature and the snow of a ski area, and a **Beach** or **Mountain** button to their page (left out when the card has not that page, or no surf spot is within 5 km of the beach). The chips of activities over the map are gone: the spots are coloured by their surf verdict, and their sheet has every activity.
- The Home Assistant card's Alerts, Place and Normal? pages are one Place page ("Lieu"): a Summary that fits one screen (the warnings and the massif, the river, the groundwater, the drought and the soils, the risks at the address and in the commune, the normals and records of the month), then the tabs Water & Soil, Risks (the old Alerts page, then Géorisques) and Climate (the old Normal? page). A tab with nothing to show is not in the menu; the Risks tab is always there, as the Alerts page was, and the Climate tab is there whenever the old Normal? page had something to draw. A dashboard that lists `alerts`, `place` or `normal` (in `pages` or `start_page`) opens the page on the tab of that page, and the editor offers the page once.
- **Home Assistant card and integration, rain of the hour**: the card's words, colours and dashed levels follow the bounds the API words the rain of now with (ADR 0101): light under 2 mm/h, moderate under 8, heavy from 8 (were 1 and 3). The sensor in the format of Météo-France's integration keeps that integration's words, from 0.2, 1.6 and 6 mm/h: it imitates that integration for the cards and automations written for it, which may count on those classes. The bars of the hour rise by the square root of the rate, as in the app. The bar of now and the first slot of the integration read the strongest class of the radar of the place and of 1 km around it, as the code of now does. The amounts of the quarter hours take the colour of the class of the radar of their mean rate, as on the website, and a peak of 1 strike is said in the singular.
- **Home Assistant integration, the rain of now every 5 minutes**: where the rain is given by 5 minutes (metropolitan France,
  Martinique, Guadeloupe), the entry reads `/v1/rain/soon` at 3 min 30 s past each 5-minute boundary, just after each image of
  Météo-France's radar is out, and its rain sensor, its "it is raining" (`wet_now`) and the condition of its weather entity
  follow it; `/v1/point` is still read every 10 minutes. Read every 10 minutes at any minute, a shower of 5 or 10 minutes was
  shown after it had passed. The weather code is set from the radar as the API sets it (`custom_components/vigie/rain_now.py`,
  checked against the API's rule by its own tests). One more small request every 5 minutes per entry.
- **Home Assistant card, weather of the towns of the Map page**: the integration read `/v1/points` at the pace of an old limit of the
  public server (one request every 21 seconds, 24 an hour, for 3 a minute and 30 an hour). The server allows 20 a minute and 100 an
  hour for an address, so it now sends one request every 4 seconds at most and 75 an hour, three quarters of the limits, a quarter
  being left to the other clients of the house. A 429 still waits for its `Retry-After`.
- **Home Assistant card, weather of the towns of the Map page**: at the moment "now" the pills come first from the API's summary
  of the towns (`GET /v1/towns/weather`, one answer for about 3,800 towns, asked again after 5 minutes with its `ETag`), as on the
  website: a town whose cell the summary holds needs no `/v1/points`, which only reads the other cells, the other moments and the
  sheet of a town. The rain of a pill drawn from the summary is the model's 3 hours; once its cell is read in full, as on the
  website, the rain of the next hour comes from the 5-minute nowcast (PIAF, in France), then the model's hours after it (vigie-web's rule); the credit then names both sources. A
  forecast the integration kept (it now says how old each reading is, `age_s`) never draws "now" over a newer row. A row
  read more than 2 hours ago, or a summary the API says is `stale`, is not drawn: those cells are read as before.
- **Home Assistant integration 0.13.0**: what is listed here for the card and the integration since 0.12.0 (with 1.7.0-rc.1), now
  offered to everybody by the Marketplace of Home Assistant and by HACS. A card set up with 0.12.0 keeps its settings: its Alerts
  and Normal? pages are now tabs of the Place page.
- The `europe` radar (`GET /v1/radar/europe`) is now one mosaic that joins Météo-France's rain rate (where its radars measure well) and EUMETNET OPERA's composite (elsewhere), so the picture no longer changes with the view; its attribution credits both sources ([ADR 0088](docs/decisions/0088-one-merged-radar-mosaic-over-europe.md)).
- The weather of the cells of the 600 most populous towns is read ahead for `GET /v1/points` (from the self-hosted Open-Meteo and the gateway only, never the public API), so that a map of a continent does not wait for them.
- **Weather of the towns**: the cells of the main towns are read ahead 30 seconds after the start of the API (they were read one interval later, and only after a client had asked), so that the pills of a map no longer take close to a minute to draw after a deployment (ADR 0087, amended).
- **Monitoring**: the read-ahead of the main towns has an interval in `vigie_api_scheduler_job_interval_seconds{job="points_warm"}` (840 s, the pause after a pass), on an instance that runs it, so a rule that divides the last duration of a job by its interval now covers it: it fires on a pass of more than 420 s.
- **What leaves the API or stays in it is kept to about 1 km** (ADR 0102). Géorisques is given the position of `GET /v1/risks/place` to 0.01°, unless the client asks for the status at the address with `precision=address` (0.0001°, as before); the answer says which in `precision`. Where the node of 0.01° is at sea (a town of the coast, such as Étretat), the eight nodes around it are asked in a fixed order, up to the first that has a report, and `queried` names the point Géorisques was asked. `POST /v1/zones` and `POST /v1/watched-points` write their point to 0.01°. The answers are still worked out at the position asked. `/v1/stream` still follows a position to 11 m, until the Home Assistant integration takes a node of 0.01°.
- Shorten the vigie-meteo gateway frames cache TTL from 120 s to 45 s, expose per-frame completeness and versioned tile stamps (`{epoch}-0` while waiting for OPERA, `{epoch}` once complete) on `GET /v1/radar/{area}`, keep bare provisional tile URLs uncached and non-immutable (`max-age=60`, `X-Radar-Complete: 0`), and keep `GET /v1/point` outside France on the newest complete `europe` mosaic without crediting OPERA when none is complete.
- **Radar**: the rain tiles of the maps (radar mosaics and PIAF) ask the gateway for its smooth style, whose colours run between the
  thresholds of the legend instead of nine flat colours. The legend, the wet pixels and the values of the API do not change; a gateway
  that does not know this style keeps answering the flat colours.
- **The weather of now, as heavy as the radar measures it**: where the radar of Météo-France measures rain on the place
  (`rain_nowcast.wet_now_source` `radar`), `current.weather_code` of `GET /v1/point` takes the intensity of the strongest class
  measured within 1 km, the pixel of the place included, for the model's rain (61, 63, 65) and showers (80, 81, 82): slight below
  2 mm/h, moderate below 8, heavy from 8, the bounds of the WMO set on the classes of the radar. A dry code turned into rain takes
  the same rate and bounds (they replace the pixel first and 2.5 and 7.6 mm/h). The model's drizzle becomes rain at a moderate or
  heavy rate; thunderstorms, snow and freezing rain stay the model's, and a rain now said only by the forecast's step with a shower
  within 5 km keeps the model's code. The model said a slight rain under a shower of 16 to 32 mm/h. The weather entity of Home
  Assistant follows (`pouring` under heavy rain). ADR 0101, amending ADR 0082.
- **It rains now, a few minutes earlier**: in metropolitan France and Corsica, `wet_now` of `GET /v1/point` and
  `GET /v1/rain/soon` is also true when the forecast's step of now is at least 0.1 mm/h and the latest radar image measured at
  least 0.5 mm/h within 5 km (new `radar_far_mm_h`, also an attribute of the rain sensor of Home Assistant); rain measured on the
  place still says rain whatever the forecast says, and the weather code of now follows. Brief showers were told once over.
  ADR 0100, amending ADR 0082.
- Home Assistant card: Sea opens on a beach panorama and hourly table. Beach, Surf and Wind share the beach and selected hour, chosen on a ribbon of the next 72 hours (tide with its high and low waters and coefficients, swell by the score of Vigie, wind and gusts under one cursor; the integration keeps the beaches' high and low waters that far, it kept a day and a half) with an hourly table centred on it. Switch between available survey profiles and compare mean wind with gusts in knots or km/h. Shore fishing is hidden in the card and on its map.
- **`calls_24h` says what it counts**: the field of `GET /v1/health` and `GET /v1/providers` (and the series
  `vigie_api_provider_calls_total`) counts the requests sent to a provider's own API, the ones held to its quota. The requests to the
  self-hosted Open-Meteo instance were never in it, on purpose (they would use up the public budget several times over a day): they
  are in `self_hosted.calls` and `vigie_api_open_meteo_self_hosted_calls_total`. Only the descriptions and the documentation change;
  no number does.
- **Tide map field**: Upgraded `GET /v1/tides/field` and `/v1/tides/field/grid` from `EOT20` (`66 S` to `66 N`, 2-cell coastal ring) to `FES2022b` (`80 S` to `80 N`, `1.53 MB`, 8 dominant constituents, 1-cell coastal ring) so the animated tide map matches the coastal tide model and hugs shorelines cleanly (ADR 0104, ADR 0105).
- **Tides**: Upgraded `GET /v1/tides`, `GET /v1/tides/coast`, surf spots and tide correction to a two-layer engine: Layer 1 uses 67 validated French REFMAR stations fitted with 49-constituent FES nodal harmonics (`app/data/tides-harmonics-fr.json.gz`, adaptive 15 km open-coast / 3–4 km bay-or-estuary radius), and Layer 2 uses `FES2022b` 1/30-degree coastal constants (`app/data/tides-fes2022b.npz`, 80 S to 80 N, IDW interpolation) with a unified 50-constituent nodal table (`app/data/tides-arguments.npz`, max error 0.094 mm vs `pyTMD 3.0.9`). Open-ocean visualization endpoints from ADR 0104 keep `tides-eot20-ocean.npz` and EOT20 credit intact ([ADR 0105](docs/decisions/0105-tides-fes2022b-and-refmar-harmonics.md)).
- `GET /v1/towns/weather` lists 1,200 more places of the site's base map (ADR 0090, amendment): 3,832 rows, 3,600 nodes, 36 requests of 100
  places a read, 72 requests an hour at two reads an hour (50 before), under the same ceiling of 135. Every row of the list before is kept,
  unchanged. Replayed over the site's views, the share of pills whose cell is in the answer goes from 81 to 96 % in France, 94 to 99.8 % in
  Europe and 87 to 96 % in the world.
- `GET /v1/towns/weather` lists 467 more places, the cities, towns and villages the base map of the site names where the 2,165 towns of the list leave a cell of the weather grid without a town (ADR 0090): 2,632 rows, 2,400 nodes, 24 requests of 100 places a read (96 an hour). The rows have an `id` starting with `bm-` and no population; the first 2,165 rows are the same. The own ceiling of `towns_weather` is 135 requests an hour, not 120.
- **Weather of the towns**: `GET /v1/towns/weather` is sent with `Cache-Control: public, max-age=300, stale-while-revalidate=900` (the grace was an hour, `3600`): a cache may serve a copy at most 5 + 15 minutes old while it asks again, on top of the age of the readings, which is what a map that says "now" needs now that the list is read every 15 minutes. [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
- **Weather of the towns**: the list of 2,165 towns is read every 15 minutes (at 7, 22, 37 and 52 minutes past the hour; it was once an hour at 7 past), still only for an answer somebody asked for within the last day, because the `current` of the instances moves by quarters of an hour. That is 80 requests an hour to our own gateway and Open-Meteo instance (32 and 48; none to the public API) instead of 20. `stale` is true past 30 minutes (it was 2 hours) and `vigie_api_scheduler_job_interval_seconds{job="towns"}` says 900. [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
- **Weather of the towns**: `rain_3h_mm` of `GET /v1/towns/weather` is `null` unless the three consecutive hours each have an amount that is a finite number and not negative (a negative amount used to be read as 0, as `GET /v1/points` does; now the sum is `null` and the place is left to `GET /v1/points`). A `NaN` or an infinity in any value of an instance's answer is now a missing value (it used to be kept and could stop the answer from being written). [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
- **Weather of the towns**: the list is read twice an hour, at 7 and 47 minutes past (it was every 15 minutes, at 7, 22, 37 and 52 past,
  since the change of the same day), still only for an answer somebody asked for within the last day: the rain of a town moves at the
  whole hour and with a new run of a model, not with the quarters of the instances' `current`, and the run of Météo-France's AROME of
  the hour reaches the gateway's instance 33 to 43 minutes after its hour. That is 48 requests an hour and 1,152 a day to our own gateway
  and Open-Meteo instance (none to the public API) instead of 96 and 2,304. `stale` is true past an hour (it was 30 minutes),
  `vigie_api_scheduler_job_interval_seconds{job="towns"}` says 1800, and `Cache-Control` is unchanged (`max-age` and
  `stale-while-revalidate` together are the 20 minutes between the read of 47 past and the next). [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
- **Credits**: each service of the WMO registry says whose words its credit is in (`wording`, as the table of credits), and
  its table reads without the API's packages, so that the site can say in French the credits written by Vigie and keep the issuers'
  own words as they are.

### Fixed

- **Activities overview, no wait every five minutes**: the coastal warnings of every spot are asked again every five minutes,
  which takes seconds (about 17 on the server, up to 30 at the turn of the hour), and a request for `GET /v1/activities/overview`
  that came in meanwhile waited for them, up to the time-out of an app. The overview worked out last, no older than ten minutes,
  is now the answer while the next one is worked out once in the background (the warm-up waits for it instead of asking again).
- **Call budgets**: a collector built outside the aggregator and attached to it later spends from the budget of its quota when
  that quota is shared with other providers, as if it had been built with them. None of the collectors attached today has a
  shared quota, so nothing changes yet.
- **An avalanche level that changes during the day is kept**: a Météo-France bulletin that says "indice de risque limité
  évoluant en marqué" (`EVOLURISQUE1`/`EVOLURISQUE2`) gave only its first level in `danger_ratings`, under a maximum that said the
  second; both are now given for each band (`earlier`, then `later`). The Mountain page of the card says them as "first" and
  "then", never as a morning and an afternoon that no bulletin gives; it keeps the highest levels when it draws three (the upper
  bands came first), writes the same level at both parts of the day once, ends bands that stay under the maximum of a bulletin
  with that maximum, and never draws its square under one of the bulletin's bands.
- **The times of `GET /v1/cap/alerts` write UTC as `-00:00`**, as OASIS CAP 1.2 requires (§3.2.1, §3.2.2, §3.3.2: "The timezone for
  UTC MUST be represented as "-00:00""): `sent` and `effective` were written `+00:00`. The same instant, in whole seconds; only the
  sign changes. `generated_at`, the time of the JSON envelope of this API, is not a CAP element and is written as before.
- **The words on the card's drawn sky read at 4.5:1**: the temperatures, the light in W/m², the rain in mm and the headers
  written on the painting of the sky (`forecast_style: sky`) keep their colour and stand on a solid halo of the sky's night,
  as the labels of the tide map do (a temperature read 2.6:1 on the blue of a sunny hour); the figures drawn on it (the 30 and
  60 degrees of the sun's band, its highest height, the moon's) are written in full on the same halo instead of 60 % or 95 %
  of white, and "km/h" in the wind's band in full white. On the home page, the hours under the arc of the sun and the levels
  of the clouds take the third grey of the text instead of the fourth (3.8:1); the N of the wind's compass takes the second,
  written over the arrow on a halo with no tick over it (the tick ran into it); and in the light theme the figures of the
  gauges and the word of the UV are made to read on their tinted ground, and the peak of light of the Clouds style is written
  in the colour of the text with a gold dot before it (1.6:1 in gold).
- **The card's light theme reads on a white card**: its accent, greens, rain blues, the steps of the altitude ramp and the
  gold and orange of the levels were too pale (the accent at 4.1:1 on white and 3.4:1 on a chosen chip, the hours of
  sunshine at 2.0:1). They are darkened in the palette, each keeping its hue, to 4.5:1 as a text and 3:1 as a mark; the hours
  of sunshine and the fresh snow are written in the colour of the text with a dot of their tint before them. The snow keeps
  its pale blue (2.6:1 on white), apart from the solid blue of the rain: its marks get a darker edge that reads at 3:1. In
  the dark theme only what was under those lines changes: the name of the beach's cross-section (1.1:1 on the sand) sits on
  a plate of the card's colour, the "0°" of the Mountain curves takes a stronger grey, the records of the normals and the
  tide curve of the Surf tab get a casing, the night bars of the surf ribbons and the tide's level lines and fronts are made
  more opaque; and the frieze of the Surf tab shades its nights, as the ribbon above it does, in both themes.
- **The rain radar of the card's Map page plays its first loop with its images**: Play asked every image at once and stepped
  every 600 ms without waiting for them, so while the integration was still relaying their tiles, most images of the first loop
  could come empty. The newest image now stays shown until the oldest has its tiles, and each step waits for those of the next
  image, at most 1.8 s, as on the website.
- **`cell` worked out by a client**: `0.05000000000000001` or `0.010000000000000002` (a rounding error, relative `1e-9`) is
  taken as `0.05` or `0.01` instead of a 422, and the answer (`query.cell`) gives the API's own width (ADR 0092).
- **Cells of the main towns read ahead**: a flow of many different places (10,000 nodes spread over 2,500 forecast cells in the test) no longer pushes the cells of the main towns read ahead for `GET /v1/points` out of the forecast caches; before, every one of their entries was dropped and the next map paid for them again. The entries a read ahead reads are held against the cap of their cache for an hour, for half the cache at most; the other half is always the visitors' (ADR 0098, amendment of 2026-12-19; ADR 0087).
- **The department of a point in metropolitan France**: it was found with the shapes of Natural Earth (1:10 million, simplified
  to 500 m), which put 27 of the 987 communes of the towns list in a neighbour (Boulogne-Billancourt, Montreuil, Vincennes in
  Paris, Dinard in the Côtes-d'Armor, Gisors in the Oise...) and 141 of the 3,125 beaches in no department, so a warning of the
  department was missed or a neighbour's given. A point is now placed with the departments of the IGN (ADMIN EXPRESS COG CARTO,
  Licence Ouverte 2.0, `app/data/departments-fr.geojson.gz`, 457 KiB), simplified together so that neighbours keep one border
  (within 90 m of the IGN's); a point on the sand or at sea takes the nearest department. A warning is still drawn with the
  light shapes. Every commune and every beach of the list is now in its own department, one each.
- **Drought**: a place with no active restriction zone no longer reads "unavailable" for want of a commune. Asked for a latitude and a
  longitude alone, VigiEau finds the department only from the zones at the point, so with no zone it answered `unavailable` with no
  date (Lyon and Clermont-Ferrand on 18 December 2026) and the answer was kept an hour. Such
  a point is now asked once more with a commune of the department that holds it, found offline, and VigiEau's own `confirmed_none` is
  read when it says so; it stays `unavailable` when no commune is found or the second answer is no better, and nothing is ever read as
  "no restriction" unless VigiEau says it. An answer that is `unavailable` is now kept five minutes instead of an hour in the cache of
  the API (a client that keeps the answer longer shows it longer). The new
  `vigie_api_provider_availability_outcomes_total{provider, status}` counts what the source said, once per collection (the answer
  kept, not each request), without any place.
- **Drought**: an answer of VigiEau read in part no longer reads "no restriction". With no zone, a point is `confirmed_none`
  (`restrictions_in_force: false`) only when VigiEau says `confirmed_none` for each of the three water types; an answer that leaves a
  type out, or says `available` for a type with no zone of it, is now `unavailable`, and a type left out is listed `unavailable` in
  `availability`, so that a client that tells the types one by one never says "none" for it. A point whose grid node is in another
  department (Ivry-sur-Seine, in the 94, has its node in Paris) is no longer asked again with a commune of the node's department, and
  keeps its own cache entry, so a confirmation read for one department is never served to a point of another.
- **Drought restrictions, the first answer kept when the second is malformed**: a zone whose `usages` is given but is not a list
  is now a malformed VigiEau answer (`ValueError`), so the request asked again with the commune keeps the first answer instead
  of failing with a `TypeError` and leaving the point without a drought block.
- The credit of the FES2022b tide (`attribution` of `/v1/tides`, `/v1/tides/field`, `/v1/tides/coast`, the surf spots) now links the AVISO License Agreement and says the material is adapted, as the licence asks of an adapted extract; `SOURCES.md` no longer lists FES2022 as "not used yet" nor EOT20 as the tide in service.
- **Fine nodes and gateway failures**: a new `0.01°` node whose two parts the gateway did not give no longer takes a place in the
  hourly ceiling of new nodes. Before, 260 places asked together during an outage of a few milliseconds used the 256 places of the
  hour, and every new node got the forecast of its `0.05°` cell for an hour. `vigie_api_fine_forecast_nodes_total` counts these
  nodes as `given_back`. ADR 0098, amendment of 2026-12-20.
- **River discharge, a cell whose discharge is unavailable is not a failure**: the Open-Meteo Flood API answers a series of
  nothing but `null` for some cells (Reykjavik, other cells of the coast of Iceland). Such an answer says the discharge is
  unavailable there, not that no river flows there (a coast, an island and a hole of the model run all answer the same). It was
  counted as a `parse` error of `open_meteo_flood` on every visit (150 in 24 hours on the public server), and three in a row opened
  the circuit breaker shared by every point. The empty answer is now kept for the cell for six hours, as long as an answer with a
  discharge, like an inland cell of the marine source: `flood_risk` stays `null` there and no error is counted. An answer that is
  not a series, a failing HTTP status or a body that is not JSON still count.
- **River discharge, every series read on the dates of the answer**: the reader of the Open-Meteo Flood answer took the highest of
  the ensemble maximum series without checking its length, so a series one day short could hide the peak of the week (0.63
  instead of 2.92 m3/s in a test built from an answer read for Sydney), and the answer for one day was read as the week. Each
  series given must now have one value per date of `daily.time` (or as many values as the discharge when there are no dates),
  and the collector checks it got the seven days it asked for: anything else is a malformed answer (a `parse` error). A `null`
  past the last date is no longer read as a day without a maximum. Every series asked is checked before a `null` makes the
  discharge unavailable, so a missing or malformed series is never hidden behind it, and a mean given as `null` instead of a
  list is malformed. `river_discharge_mean_m3s` and `anomaly_ratio` are now `null` when a day of the period has no mean,
  instead of a mean of the other days that could leave out the day of the peak; the discharge and the maximum are kept.
- **River discharge, no value of another day or series given as the one asked**: the reader of the Open-Meteo Flood answer
  dropped the `null` values before taking the first one, so a `null` for the day gave the next day's discharge as today's; it
  took the highest discharge when the ensemble maximum was missing; it read a string as a series, digit by digit, and failed on
  a single number with a `TypeError`. A `null` for the day, or an ensemble maximum missing for a day, now makes the discharge
  unavailable for the cell (`flood_risk` stays `null`, kept six hours like a series of nothing but `null`, no error counted); an
  answer without the maximum, or with a series that is not a list of numbers and nulls, is a malformed answer (a `parse` error).
  No field changes. Every series of 45 cells read on 2026-12-19 was either whole or nothing but `null`.
- **Grid of the provider that answered**: `forecast_grid_deg` of `GET /v1/point` is the grid of the provider that gave the weather
  (MET Norway's when Open-Meteo failed, AROME-OM's overseas), not always Open-Meteo's. The same grid at every configuration of
  today, so no answer changes. ADR 0098, amendment of 2026-12-20.
- **Freezing level (iso 0)**: `freezing_level_m` of the hours of `GET /v1/point` now comes from GFS 0.25° alone, asked without
  the altitude, so a place asked at its top and at its foot has one level (ADR 0103). It was `best_match`'s (ICON's), which on a
  mountain cell gave a height near the model's own ground: 1,870 m above Chamonix and 2,150 m at Val Thorens on 2026-12-21 at
  7:00 (Paris time), when Vigie's temperatures at the top and the foot put 0 °C near 1,190 m and 1,050 m, and another level at
  the foot (1,230 and 1,390 m). The field keeps its name. The levels are read once per cell, whatever the altitude, and kept 6
  hours; a read that fails or gives no level is tried again after 10 minutes, and meanwhile the hours have none, never another
  model's. The hourly part weighs 1.7 (17 variables), plus 1 for the levels of its cell.
- **Home Assistant card, the air and the rain of the Beach tab go as far as its table**: the integration kept 48 hours of the air
  at the spot while the table of the Beach tab goes to 72, so past 48 hours it showed "–" for the air and the rain while the wind,
  the waves and the tide went on, though the instance gave them. It keeps the 72 hours now.
- **Home Assistant card, Mountain page**: the freezing level of an hour that contradicts the temperatures of the top or of the foot (above an altitude where the air is below 0 °C, or under one where it is above) is no longer drawn as the model's. The ribbon, the table and the Altitude tab show what the temperatures say instead: 0 °C under the foot or above the top (triangles beside that end's line, `<` and `>` in the table), or between them, placed by Vigie on a straight line between the two temperatures (a dotted line, `≈` in the table, to the nearest 50 m), with a note under the table. Below 0 °C at the foot and above it at the top (an inversion), the model's level stays and the note says the foot is colder. The tile of the Altitude tab names where the level goes from the model's levels the temperatures agree with alone, in the 72 hours of the ribbon. The wind of the ribbon, the table and the days is named for what it is, the wind 10 m above the ground of the model's cell (« Vent (10 m) », "wind at 10 m"), no longer the wind "at the top". On a card 300 px wide, a title of the Mountain page and the word beside it (the day of the snow, the legend of the days) no longer cut each other: the word goes under the title, whole; and the words under a figure of the tiles are no longer cut after two lines.
- **Home Assistant card, three things that overlapped or were cut on a wide card**: the pill of a warning or of the season went
  over the tabs of the home page on a card of 700 to 880 px (a section of a dashboard in a window of 1,100 to 1,200 px); a long
  one ("Orange waves and flooding") is now drawn smaller when the tabs beside it would be too narrow for their icons; the word
  "Swell (m) · Vigie score" of the ribbon of the Sea page was written over the bars of a big swell, it now has its own row; and
  "No rain in the next hour" was cut on a card of 660 to 700 px. The check of the demo now measures the home page from 640 to
  960 px wide, its head (with the longest pill too) and the words of the ribbon.
- **Home Assistant card, the moon's disc sits on its arc**: a moon higher than the sun's highest day (a full moon in winter) had
  its arc held at the top of the band and its disc a little under it, more and more as the moon rose through the month. The arc is
  no longer flattened and the disc is on its top at every height, going a little over the band when the moon is that high.
- Home Assistant card, Mountain page: the line of the data, under every tab, names the sources of what the page draws, and what of Météo-France beside its name (its models AROME and ARPEGE, its avalanche bulletin, its snow); it no longer names Copernicus for the air quality the credit of the weather carries, which the page does not draw (Copernicus stays for the ground of a ski area abroad).
- Home Assistant card, Mountain page: the credit under the Avalanche tab no longer names the snow on the ground, which that tab does not draw; the word beside a title ("yesterday", the issuer of the bulletin) stays whole on a narrow card, the title being cut first; the words of the 72-hour ribbon are drawn over the line of the cursor, the hours under it stay inside it, the base's words go under their line when the area is low and the freezing level far below, and a day is named only where its hours leave room for it; the table of the hours gives the precipitation of each hour at the top, in mm. The check that the pages fit the card now opens the three tabs of the Mountain page.
- **Home Assistant card, every page**: an unknown value is no longer written as a dash; it is left out with its words, as on the website (a cell of a table stays empty, a low or a high alone says which). Ranges such as « 14 h – 16 h » stay.
- **Home Assistant card, Sea page**: the hours and the days to come of the Surf tab start now whatever the hour chosen, as the Beach tab. The years of the survey of the sea floor are the ones the API gives; without a survey the note no longer speaks of one, a sand bar is said not found only when Vigie worked the profiles out, and the credit of the survey says « Shom - IGN, 2025 », Litto3D, its licence and that it is not for navigation.
- **Home Assistant card, the figures of the graduations of the drawn sky**: the "30°" and "60°" of the lines that cross the
  sky of the hours are written in the case of now, just over their lines, inside its left edge, or its right one where the light
  of the hour or another figure is written there; they were drawn an hour and 40 px left of the case and never seen.
- **Home Assistant card, rain tile**: under an overcast hour (code 3) with the snow the API sets now (71), the tile said « Il pleut ». A code that says no precipitation now leaves the kind to the weather now, so it says « Il neige »; an hour of rain still comes first.
- **Home Assistant card, the browser's storage no longer fills up**: the card kept the last answer of each request in the
  browser's storage for good, so each point picked on the Map page added some 62,000 characters and the storage was full at the
  80th point, for Home Assistant and the other cards too. It now keeps its 12 latest answers and 1,000,000 characters at most,
  removes those too old to be drawn when it loads, and touches no other key.
- **Home Assistant card, figures of the days that read where they are written**: the line of the sunshine of a day takes its
  colour from the ground where it is written (it was read 4 px above it, on a part of the column with less gold); a day without
  sun of the classic style writes its "0 h" in a grey that reads on its tile (3.9:1 in the dark theme before); the "0°" of the
  freezing line of the days of the clouds style reads on its column and its night (3.7:1 in the light theme). Each reads at
  4.5:1 at least in both themes.
- **Home Assistant card, Surf tab**: past the first 27 hours, an hour chosen now shows the swell, the wind and the breaking point from the hourly outlook of the same forecast, as the Beach and Wind tabs do, instead of « swell height unknown ». With no height of the sea at all, the note no longer speaks of a breaking point.
- **Home Assistant card, Sea page**: the years of the survey of the sea floor are read as whole years only (« 2020/2022 » is two years, « 20201 » none), and with the floor surveyed but the tide unknown the note of the Surf tab no longer speaks of a breaking point it does not draw.
- **Home Assistant card, rain of now**: when the radar says wet with no rate it can read, the card says « Il pleut » with no strength, as the website does, instead of making up « faible », and draws a dashed outline rather than a bar of a rain measured. The strengths of the next steps are still said, from the first one known (« Il pleut, puis forte »).
- Home Assistant card, home page: with the rain of the hour and the pill of the season at once, a phone's card no longer scrolls by 5 to 10 px; at its tightest, what is still over brings the blocks closer (2 px apart at least), then flattens the curve of the days (12 px at most). Place page, Climate tab: the distance of the station beside the title of its day is left out where it would be cut (in English at 390 px).
- **Home Assistant card, the beaches and ski areas of the Map page no longer take a village's pill, and the biggest ski area comes
  first**: they came after the towns but before the villages, all with one order and ties taken by name, so a beach or a ski area
  could take a village's room (Ciboure by the beach of Hendaye) and, between ski areas, Les Chosalets (1 lift) came before Les
  Grands Montets (7). As on the website: they come after every town, the villages too; the ski areas with the most lifts first,
  then the biggest drop, then the beaches. The integration gives the size of each ski area with its place (its lifts and its drop,
  from the instance's `/v1/ski/snow-summary`, read once a day); without it, the ski areas are ranked by name, and the integration
  asks for it again 5 minutes later.
- Home Assistant card, Map page: the sheet of a spot no longer has a button to the Sea page while the card shows a place chosen, which has no Sea page.
- **Home Assistant card, the ski areas nearby are no longer cut**: on the Mountain page, a long name of a nearby area ("Aiguille du Midi (Chamonix)") went past the button between 340 and 390 px and ended in an ellipsis; it now takes a second line, and the heights and distance keep their place.
- **Home Assistant card**, Mountain page: the words of the 0 °C level on the section no longer sit across the slope (a level just above the foot met the right flank); they move left, into the sky or inside the mountain, clear of the other words.
- **Home Assistant card, tide field layers**: "Now" follows the clock (a drawing the clock has left says its own hour, never
  "Now"); the check every 5 seconds no longer draws again what has not changed; the 3D prisms keep to the sea and keep their
  height on the screen at a coastal zoom; a grid slice that is missing or could not be loaded is said in the panel, in French
  and in English (the integration answers 404 for a missing slice, 502 for a failure of the instance); the model and the
  credit come from the answer, with no default name, and the credits of the card know FES2022 (AVISO) and REFMAR (Shom), the
  tide models of vigie-api#428, on the Sea page as on the Map page; arguments past their validity window are said; the legend
  shows a key for each line drawn, and the light theme draws its lines dark on a white casing, 3:1 or more at the pixel for
  nine pixels of a line in ten on its relief and water (vigie-api#427 follow-up).
- **Home Assistant card, 3D tide columns over the islands**: an island narrower than a cell of the tide grid (Oléron, Belle-Île)
  is sea for the model, and a column stood over it. The quarters of a column with at least 5 % of land under them, an island or a
  cape of the coast, are no longer drawn. The land comes from the borders of Natural Earth, already in the repository; a very small
  island they do not have at this scale can still be under a column.
- Home Assistant integration: a box of the Map page holding more beaches and ski areas than one answer gives (Brittany alone holds 1,157) gets them spread over it rather than the first in alphabetical order; after a summary of the towns that could not be read, the next ask waits for it while none is held instead of answering without any place once more; a position or a box given as a text or a boolean is refused (`vigie/card/towns`, `vigie/card/town_places`, `vigie/card/data_at`, the places kept).
- Home Assistant card, the pills of the towns: a reading that does not say day or night takes the Sun of its cell, as on the website, and a forecast drawn at "now" gives way to the summary's row as soon as it is more than 15 minutes old.
- **A hazard served stale ends with its notice, and a stale Kp is as old as its measurement**: an NWS alert is no longer served past
  the later of its `expires` and `ends`, the rule `GET /v1/vigilances` follows, and a tsunami event past the end of its latest message,
  even while the last answer of the source is served stale (a Tornado Warning that expired 30 minutes after it was read was still
  served RED for the 6 hours of the source's ceiling). The `fetched_age_s` of a stale Kp is counted from the start of its 3-hour
  interval (`time_tag`), not from the read of the file, and its ceiling of 3 hours applies to that age. While the sources answer, the
  answers are unchanged, byte for byte.
- **Health of the sources**: the fresh snow of the ski areas (`ski_snowfall`) is now a source of `GET /v1/health`,
  `GET /v1/providers`, the metrics and the hourly history like the others, and, on an instance that runs the pre-alert pilot, its
  ECMWF reader (`ecmwf_opendata`) is counted in the metrics: their failures, circuit breaker and quota were seen nowhere. The
  reader of the pilot stays out of the public lists (`GET /v1/providers`, `GET /v1/health`, the hourly history): the pilot is for
  testers who are told what it is, not for the public (ADR 0011, amendment 5). The fresh snow is built at the start (the list of
  areas, about 0.1 s, nothing read from a provider) rather than at its first request, so it is listed from the start.
- **Answers kept for a restart when the database is locked**: 40 s after a restart, the answers of 14 countries were not kept for
  the next one (`database is locked`), and their waits took nearly every thread of the process. The first pass of the warnings
  archive, which writes every warning in force in one transaction, is the likely holder of the lock (not observed directly). The
  archive now leaves the lock every 250 warnings, one pass at a time, and the kept answers are written one at a time, again a
  little later when the database is locked.
- **Answers kept for a restart, no position written**: a cache key with a whole degree (`48,2`, as `coord_str(48.0)` writes it),
  a `repr` float or a coordinate named in a query (`lat=48`) is now taken for a position, as `48.85,2.35` was, and never written.
  No source whose answers are kept reads under a position today: the guard is there for the next one.
- **Answers kept for a restart, a source taken off the list**: the rows of a source no longer in the list of the sources whose answers
  are kept are deleted the first time a process opens the database. Nothing read them again, and they took the room of the others
  in the table (64 MiB at most), up to refusing their new rows.
- **Answers kept for a restart, two writers at once**: the size of the table `collector_kept` is read under the write lock
  (`BEGIN IMMEDIATE`), so two writers (two threads, or two processes on one database) can no longer both find room for the last row
  and pass the maximum of the table.
- **Answers read back after a restart say so**: the pollen index (`/v1/pollen-index`), the sargassum bulletin
  (`/v1/sargassum/gases`) and the storm and tsunami forecasts (`/v1/geojson/hazards/{hazard_id}/forecast`) served from a copy kept before a restart
  (ADR 0099), or from a last answer after a failure, carry `stale: true` and their age (`fetched_age_s`), as the other sources do;
  the two first are cached 5 minutes instead of 30. A hazard source whose daily budget is spent is listed stale and capped by age
  like one that failed.
- **Warnings after a restart, the newest answer**: a copy of a national service kept from before a restart (ADR 0099) also gives way
  to MeteoAlarm when MeteoAlarm serves its own last answer after a failure and that answer is more recent, not only when it answers:
  a hiccup of MeteoAlarm no longer brings back a copy hours older.
- **Terrain, MOS and storm-surge modules (not served yet)**: a position index next to missing elevations is `None` instead of an average that took in the `-1e6` sentinel; the horizon builder keeps the observer on its own grid past 1 m of gap, names its cached grids by place and radius, and never caches a service error; a calibration set too small for its coverage is refused, an interval never crosses, rain and wind never go below 0, and a model whose objective is not a plain sum is refused; the storm-surge coverage counts only the weather and the gauge. ADR 0106, 0107 and 0108 record what this review found.
- **Wind of the days overseas**: past the horizon of AROME-OM (about 38 hours) the days of `daily` in the overseas territories are
  Open-Meteo's, which carry no wind direction and no gust: `wind_deg` and `gust_max` were `null` on every day (seen at
  Fort-de-France, Pointe-à-Pitre, Cayenne and Saint-Denis on 2026-12-20). They now come from the model's hours where they cover a day,
  else from Open-Meteo's hourly part (full points only), as in metropolitan France.
- **Surf and activities overviews, the tide worked out once for all the spots**: the overviews asked the tide model the same
  hours for each of the 171 spots (1,026 times for the activities, on 9 sets of times), about 13 s of server time for the
  activities overview and 6 s for the surf overview, every five minutes. The part that depends on the hours only is now worked
  out once per overview and forgotten after it: 2.5 s and 2.3 s, the same answers to the byte.
- **Point, hours of the Météo-France models** (ADR 0091): past its 6 hours, an Open-Meteo hourly part that could not be read again (a
  failure, an open circuit, a used-up budget) was served from its expired entry without saying so: the UV index, the rain probability,
  the freezing level, the past pressure and the 3-hourly hours of a series hours or days old, as if fresh, in France and overseas. They
  are now left unknown, as when the part fails cold; the answer held for a late instance of our own still stands in within its grace
  (ADR 0039). "One request more per cell and per 6 hours" is the cost of a part that answers, not a ceiling (a failing part: see the
  entry of ADR 0094).
- **`GET /v1/point` no longer waits for the river discharge**: the answer waited for the GloFAS read (Open-Meteo flood API) for as
  long as it took, up to its time-out of 6 s, whenever its circuit let a request through (one probe a minute while the source is
  down). It now waits at most 0.6 s; later than that `flood_risk` is `null` in that answer (not known in time), the read goes on
  in its own task and fills the cache, and the next answer for the same cell has the value. No request is added.
- **Point, a failing hourly part** (ADR 0094): when Open-Meteo's hourly part of a cell failed, nothing was kept, so it was asked again
  at each full `GET /v1/point` and each place of `GET /v1/points` of that cell, and with nobody else asking, three such points opened the
  circuit of the whole collector for a minute. A read that fails is now kept a minute per cell (the delay of the collector's circuit):
  ten full points of one cell within a minute ask it once instead of ten times, and a part that answers again is read at the first full
  point after that minute. The failure is kept by the read itself, even when its client hung up; a read made ahead of any visitor (the
  main towns) keeps nothing, nor does a visitor who joined it. A point Open-Meteo serves whole no longer
  shows the hours of an expired hourly part as fresh: past its 6 hours, a part that cannot be read again gives no hours, as in France
  and overseas since ADR 0091; the answer held for a late instance of our own still stands in. No field, type, route, quota or time to
  live changes.
- **Point, hours of France and of the overseas territories**: with `compact=false`, `hourly[].uv_index` and
  `hourly[].precipitation_probability_pct` were `null` for every hour served by the Météo-France models (they have neither): they now
  come from Open-Meteo's hourly part, which a full point in France already read (no request more), hour by hour and never over a value
  the models gave. In the overseas territories (AROME-OM) that part is read for a full point and for `GET /v1/points` (one request
  more per cell and per 6 hours while it answers; a failure kept a minute per cell, ADR 0094) and also gives `pressure_history` (the 24 hours before the current one) and `medium_hourly`, which
  were `null`; the other missing fields of those hours and the current apparent temperature stay unknown.
- The tiles of the images computed between two radar images have a call budget of their own (1,500 a minute): asked in number, they no longer use up the budget of the measured tiles and of the measured rain of a point ([ADR 0111](docs/decisions/0111-computed-radar-images-between-two-measured-ones.md)).
- A radar mosaic whose newest image is more than 30 minutes old is answered as `unavailable` instead of `ok`, so a client does not draw an old rain; on 14/12/2026 the gateway stopped reading Météo-France's files and `/v1/radar/france` kept listing the images of that day for four days.
- The forecast rain of the world and of Europe (every 3 hours) now lists the step in progress too, not only the ones after "now": the map had no image of the current time for two hours out of three, and showed no forecast rain outside France then.
- **Daily check of what the instance serves**: 66 to 72 hours in `hourly` is normal (the series of a cell is kept 6 hours and served from
  the current hour), so only fewer than 60 is reported; its first run on GitHub had called 71 hours in France empty.
- Ski pistes: `exposure_cardinal` and `exposure_class` follow one rule (flat below 2 degrees of mean slope, the class being the group of the 8-sector side), so no stretch says "flat" in one and a side in the other; the 15 pilot areas are re-derived offline (ADR 0109 amendment).
- **Fresh snow of the ski areas**: the gateway (France) and the self-hosted Open-Meteo (elsewhere) are now two sources, each with its
  circuit breaker: `meteofrance_ski_snowfall`, a French source, and `ski_snowfall`. With one for both, a failure was counted only when
  every batch of both failed, so the gateway down while Open-Meteo answered looked healthy. A source with no instance of ours is
  listed in `disabled_sources` of `GET /v1/health`, with the variable to set.
- **The counts of the snapshot agree with the hazards it lists when every hazard source is stale**: `global_status` of
  `GET /v1/snapshot` (and `HEAD` fields 6 to 9 of the frame) gave `max_severity` and the counts as unknown while the snapshot listed
  hazards from the last answers of stale sources. They now count those hazards, as the level of `GET /v1/point` already did;
  with no source answering fresh and nothing listed they stay unknown, never an all-clear drawn from old lists. While a source
  answers, nothing changes.
- **The level of a watched zone of `GET /v1/snapshot` is unknown when no hazard source answered**: `zones[].local_alert_level` was
  `GREEN` with every hazard source down, an all-clear drawn from no answer. It now follows the rule of the level of `GET /v1/point`:
  `GREEN` only when a source answered fresh, the highest hazard listed inside the radius (from a stale answer too), else `null`.
  The dashboard says "unknown". While a source answers, the answers are unchanged.
- **Avalanche bulletins and nuclear notices served stale say their age**: `/v1/avalanches` (and its `cell_regions`), the `avalanche`
  summary of `/v1/point` and `/v1/nuclear/notices` carry `fetched_age_s` right after `stale` when it is true, as the other sources do;
  a copy kept before a restart (ADR 0099) can be up to 48 hours old. A fresh answer reads as before.
- **Hazards and space weather served stale are said so**: when a hazard source (earthquakes, GDACS, the NWS alerts, volcanoes,
  cyclones, tsunamis) fails after a good read, its last answer is still served but no longer counted among the sources that
  answered: `hazards_coverage` of `GET /v1/point` says `partial` (or `unavailable`), and the new `hazards_sources_stale` (point) and
  `hazard_sources_stale` (`global_status`) list it with the age of its answer. The Kp of NOAA SWPC served after a failure is marked
  `stale` with `fetched_age_s` (`space_weather`; `space_weather_stale` and `space_weather_fetched_age_s` in `global_status`). Past
  24 h for the volcanoes, 6 h for the other hazard sources and 3 h for the Kp, nothing is served, as when the source never answered.
  While the sources answer, the answers are unchanged, byte for byte.
- **Every route that serves the hazards or the Kp says when they are stale**: `GET /v1/geojson/hazards` gives `stale` and
  `fetched_age_s` in the properties of a hazard whose source is served stale, and `hazard_sources_stale` in its metadata;
  `GET /v1/cap/alerts` sends such a message at the time of the answer it repeats (`sent`), says so in `note`, and gives the `stale`
  and `fetched_age_s` parameters (`status` stays `Actual`: CAP 1.2 has no status for old information); `GET /v1/events` lists
  `hazard_sources_stale`; the frame of the displays has a `STALE|provider|fetched_age_s` line for the Kp and for each stale hazard
  source (`docs/embedded-frame.md`). A hazard served stale is no longer written to the history as seen again. While the sources
  answer, the answers are unchanged, byte for byte.
- **A report served stale never wins over a fresh one**: when the same event comes from a source served stale (a storm of the NHC
  read back after a restart) and from a fresh one (GDACS read now), the hazard takes the fresh report's level, value and place; its
  id stays the first-hand one. Past the maximum age of a copy read back after a restart, what it gave back beside the answer (the
  storms and their forecasts, the tsunami events) goes with it.
- **A message that NOAA repeats in its alerts file is kept once** (`/v1/sky/aurora`, `messages`): the same product code and serial number, for example `K04W:5466`, came back three times and the same text three times on the Sky page.
- Terrain sunshine: the observer stands on the elevation grid it looks across (a point altitude from another model is refused), and sunrise and sunset behind the relief use the Sun's upper limb with standard refraction; checked against US Naval Observatory times and hand-worked IGN profiles at Chamonix (ADR 0106 amendment).
- **Tides**: three places where [#428](https://github.com/Axellum/vigie-api/pull/428) gave a wrong tide are corrected ([ADR 0105](docs/decisions/0105-tides-fes2022b-and-refmar-harmonics.md), corrections of 21/12). The gauges of Cancale and Le Pouldu, whose low waters are held on a floor, and the one of Mimizan, whose range is not the sea's (11 places, three surf spots of the Landes among them: a range of 0.75, a low water of -0.99 m for -1.52 m), are no longer bundled (Cancale: the low water of 21/12 was -2.49 m at 22:41 instead of -3.71 m at 23:21, as at Saint-Malo; 14 places were touched); a gauge of an estuary or a river applies within 1 km only (it gave its tide to 19 places of open coast at Le Pouldu); ten cells of the Golfe du Morbihan and of La Rance, where FES2022b amplifies the open sea (Vannes 7.1 m of range for 4.3 m, Lyvet 13.9 m for 9.6 m), are dropped. `calibration.station_name` is a name ("Ciboure"), not the gauge's code.
- `GET /v1/health` says in `towns_weather` how many requests one read of the list takes on the grid in force (`requests_a_read`) and how
  many the ceiling lets it take (`requests_allowed`); the service logs a warning at start when the first is more, which a grid finer than
  0.05 degree gives (`VIGIE_GRID_FORECAST_DEG`: 58 for 51 at 0.025). The list of the towns refuses a beach or a ski area whose identifier is
  its prefix alone and a town under the identifier of a beach or a ski area. `tools/build_towns.py` refuses an authority of the IGN without
  a readable INSEE code instead of taking the place for French, and its help gives `--no-base-map --no-places` for the list of ADR 0052
  alone (ADR 0095).
- `tools/build_towns.py` counts the requests of a read of the towns as the service sends them: a town goes to the instance of its own
  position, not of its node's. Three towns just outside the box of France (London twice, Lucca) sit at a node inside it, so the list of
  2,632 rows took 25 requests a read, not the 24 counted (ADR 0090, amendment).
- **Cells of the main towns held after a restart**: the cells read ahead for `GET /v1/points` are read again every 14 minutes whoever
  asked. Before, a restarted process read them once and then waited for a client of `/v1/points`; an hour later a flow of places
  pushed every one of their entries out (0 of 602 hourly entries left in the test). ADR 0087, amendment of 2026-12-20.
- **Towns, reads at their minutes only** (ADR 0091): with the scheduler on, a visitor's request of `GET /v1/towns/weather` read the
  list again once the answer was 30 minutes old, so from 37 past a third read an hour came ten minutes before the scheduler's read at
  47 (108 requests an hour instead of 72 with steady visitors); a request now reads only an answer an hour old, which the scheduler's
  reads never leave. A reading whose time is earlier than the one held for its node (an instance gone back to an older run) no longer
  replaces it, after a restart too. The README called `rain_3h_mm` the rain of the "next three hours": it is the rain of the three hours
  from the start of the hour in progress.
- **Towns, after a restart and with a failing batch** (ADR 0093): who asked for `GET /v1/towns/weather` was kept in memory only, so
  after a restart the scheduler read nothing until a visitor asked (seen on the public server on 2026-12-19: restarted at 06:05 UTC, no
  read at 06:07 and still none at 06:19). When a visitor last asked is now written with the readings and read back when it is less
  than a day ago: the scheduler reads at the next of 7 and 47 past, and still reads nothing for a list nobody asked for within a day; a
  file of an earlier version is read back as before. A batch that keeps failing kept its towns' last reading at any age while `stale`
  followed the newest one; a reading more than an hour older than the read that made the answer is now served as a town no reading
  reached (its weather `null`): a town keeps its weather through one missed read and loses it at the second, and while `stale` is
  `false` no row is two hours old. No field, type, route, quota or time to live changes.
- **A tsunami message of `GET /v1/vigilances` ends with its hazard, also when the answer is served stale**: a threat message of the
  PTWC has no CAP `expires`, and it stayed listed for as long as the last answer of the centres was served stale (6 hours), while its
  hazard ended three hours after it was sent. It now ends there too; its `expires_utc` stays null, the centre's word.
- **Vigicrues**: when the flow address does not answer JSON (on 2026-12-17 the site sent its service addresses to its home page), the error now says what came back, for example "the flow address was redirected to https://www.vigicrues.gouv.fr/ (text/html), not to the flow: the site may be down or in maintenance", instead of `JSONDecodeError: Expecting value: line 1 column 1 (char 0)`. The error is still counted as an unreadable answer, and the last flow is still served as stale.

### Security

- **`cell` is `0.01` or `0.05`**: on `GET /v1/point`, `GET /v1/avalanches` and `GET /v1/drought`, `cell` was any width up to 0.1°,
  so with `cell=0.0001` a raw position passed as the node of its cell. Only the grids the API serves are taken now (422 otherwise).
  A 422 no longer repeats the value it refuses: the place of `at=` is named by its rank, and FastAPI's error keeps the parameter
  without its value (ADR 0092, amended).
- **Server log**: the image runs uvicorn with `--no-access-log --log-level warning`, so the API writes no line per request,
  nor for a WebSocket that opens, and the positions asked (`lat`, `lon`, `at`) are no longer kept in the log of the container;
  warnings and errors are still written. `scripts/run.ps1` and the READMEs run it the same way (`tests/test_no_access_log.py`).
- **An error published by the API no longer gives the request, the position or a private host**: the last error of a source
  (`GET /v1/health`, `GET /v1/providers`, the hours and the month of a source), `GET /v1/scheduler/status` and the `detail` of a 503
  repeated the whole URL of the failed request, whose query held the position asked (`lat=…&lon=…`) and whose host could be on a
  private network (the Météo-France gateway, a self-hosted Open-Meteo). They now keep the type of the error and the HTTP status, a
  public host without its path, and say `[internal host]`, `[address]` or `[position]` for the rest. The hours already written are
  cleaned when they are served. The logs of the instance keep the whole message.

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
