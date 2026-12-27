# <img src="docs/logo.svg" alt="" width="40" height="40" align="top"> Vigie API

*[Lire ce document en français](README.fr.md)*

<!-- The parts between the ha-marketplace markers are left out of the page the Home Assistant Marketplace shows (2026.12 and later):
they are about the API. tests_ha/test_files.py holds what stays. -->
<!-- ha-marketplace:exclude-start -->
Official weather warnings and natural hazards from around the world, gathered from public sources and served by
one API: JSON, GeoJSON, OASIS CAP 1.2, or a compact text frame for small screens.

**Live demo: [vigie.auxfilsdesidees.fr](https://vigie.auxfilsdesidees.fr)**, the Vigie website, runs on this API
([vigie-web](https://github.com/Axellum/vigie-web)). [Try it](#try-it) · [Endpoints](#endpoints) ·
[Run your own](#run) · [Home Assistant](#home-assistant) · [Licence and data](#licence-data-and-credits)

**Card demo: [axellum.github.io/vigie-api](https://axellum.github.io/vigie-api/)**, the Home Assistant card without Home
Assistant, on answers of the API recorded at three public places.

**Start here**

| You want | Go to |
| :--- | :--- |
| Vigie in Home Assistant: warnings, weather and a card | **[Install Vigie in Home Assistant](docs/install-home-assistant.md)**, five steps, no key |
| A screen with no Home Assistant | [Meridien](https://github.com/Axellum/meridien), early days |
| A map of the warnings in your browser | [vigie.auxfilsdesidees.fr](https://vigie.auxfilsdesidees.fr) |
| The API itself | [Try it](#try-it), then [run your own](#run) |

| The website, [vigie-web](https://github.com/Axellum/vigie-web) | A screen without Home Assistant, [Meridien](https://github.com/Axellum/meridien) |
| :---: | :---: |
| ![The world map of the Vigie website: the point of the moment, the alerts the strongest first, the hazards on the map](docs/images/website-en.png) | ![Meridien rendered on a PC, in French: the time, 11 degrees, rain in 15 minutes, the curve of the hours and five days](docs/images/meridien.png) |

<!-- ha-marketplace:exclude-end -->

In Home Assistant, Vigie gives the official weather warnings of a place, its weather, the rain of the next hour, the earthquakes near it
and a dashboard card.

A personal project, made with the help of AI and shared in case it helps someone. It comes as is, with
no promise of support, availability or accuracy. It is not an official warning service: follow the warnings
of your national authorities ([before you rely on it](#before-you-rely-on-it)).

<!-- ha-marketplace:exclude-start -->
## Try it

The public instance behind the website answers the read routes, with no key:

```
curl "https://vigie.auxfilsdesidees.fr/v1/vigilances?lat=44.9334&lon=4.8924"   # the official warnings in force at a point
curl "https://vigie.auxfilsdesidees.fr/v1/geojson/hazards"                     # the active hazards of the world, GeoJSON
curl "https://vigie.auxfilsdesidees.fr/v1/vigilances/countries"                # the countries served, and the service for each
```

It is one small personal server with a limit per address: enough to try the API or feed a screen at home, not
to build a service on. For that, [run your own](#run) (a Docker image, or Python on Windows and Linux).

Do you use the Vigie API in a project? [Tell us in an issue](https://github.com/Axellum/vigie-api/issues), if you like: it helps to
know what it is used for, and what to be careful with when something changes. Issues are public: leave out keys and home positions.

## What it gathers

It gathers world natural hazards (earthquakes, tsunamis, volcanoes, cyclones, tornadoes, floods, fires,
geomagnetic storms), weather (current conditions, 15-minute rain, forecast, marine, river discharge,
air quality) and the official weather warnings of the national services (MeteoAlarm in Europe, the Deutscher
Wetterdienst in Germany, Environment and Climate Change Canada, MetService in New Zealand, the National Weather
Service in the United States, and Vigicrues for the rivers of France) from public sources, and serves them to:

- **a standalone weather and alert screen**, no Home Assistant needed: an ESP32-P4 display fetches a compact text
  frame ([`docs/embedded-frame.md`](docs/embedded-frame.md)), see [Meridien](https://github.com/Axellum/meridien)
  (early days; the first one, [vigie-display](https://github.com/Axellum/vigie-display), is set aside);
- **a home automation screen tied to Home Assistant**, such as
  [M5-Tab5-ESPHome-LVGL](https://github.com/Axellum/M5-Tab5-ESPHome-LVGL) (M5Stack Tab5, Waveshare 7B);
- **Home Assistant itself**, through its integration (`custom_components/vigie`, see [Home Assistant](#home-assistant)):
  sensors and events to start automations;
- **an Android app**, in [vigie-web](https://github.com/Axellum/vigie-web) (in testing, not released yet);
- any other client, website or script.

It sticks to the international standards: GeoJSON (IETF RFC 7946), OASIS CAP 1.2 for the warnings, the levels and
words of the issuing services left as they are, the national services listed in the WMO registry, UTC timestamps.

<!-- ha-marketplace:exclude-end -->

## Before you rely on it

> **This is not an official warning service.** The alerts are relayed from public feeds. They can be
> late, incomplete or wrong, and must not be the only thing a decision rests on. **GDACS alerts are
> automatic and do not replace official warnings.** Follow the warnings of your national authorities.

> **No fabricated data.** When a provider does not supply a value, the API reports it as unknown
> (`null` in JSON, an empty field in the frame). It never shows a plausible default. See
> [ADR 0001](docs/decisions/0001-two-repos-no-fabricated-data-frame-format.md).

<!-- ha-marketplace:exclude-start -->
## Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /v1/embedded/frame` | Compact text frame for the displays ([contract](docs/embedded-frame.md)); with `spot=<surf spot id>` it also carries that spot's activities (`SEA`, `ACT`, `CRIT` lines). |
| `GET /v1/snapshot` | Watched zones (weather) and world hazards, compact JSON. Served from bytes kept ready (at most 90 s), with an `ETag`: `If-None-Match` gets a 304, as for `GET /v1/geojson/hazards` and `GET /v1/events`. |
| `GET /v1/point?lat=&lon=` | Weather at one GPS position, marine (`marine=true`), river discharge, air quality, space weather, nearby hazards. `elevation=` computes the weather at that altitude (the top of a ski area). `forecast_grid=0.01` reads the Météo-France forecast at a `0.01°` grid node in metropolitan France and Corsica for watched places ([ADR 0098](docs/decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md); `0.05°` by default everywhere). |
| `GET /v1/points?at=lat,lon&at=…` | The weather of up to 40 places in one request, for the weather icons of a map: at each place, the current conditions, the rain of the next hour, the coming hours (`hours`, 36 by default) and days (`days`, 5) of `/v1/point`, read from the same sources and caches ([ADR 0047](docs/decisions/0047-weather-of-several-places.md)). `at=lat,lon,elevation` gives a place's weather at that altitude, as `/v1/point?elevation=`, with its `elevation_m`, the low clouds of its hours and its hour by hour temperature (`temp_hourly`) (the top and the foot of a ski area in one request). No hazards: ask `/v1/point` for the place opened. |
| `GET /v1/rain/soon?at=lat,lon&at=…` | When the rain of the next minutes starts and stops at up to 100 places in one request, for alerts such as "rain in 12 minutes": the 5-minute steps of Météo-France PIAF (metropolitan France and Corsica, 60 minutes) or of Météo-France's radar extended by Vigie (Martinique and Guadeloupe, 30 minutes), read from the same sources and caches as `rain_nowcast` of `/v1/point`, and when a wet step (above 0.7 mm/h) starts and ends in them; whether it rains now is measured on the latest image of Météo-France's radar when it can be read ([ADR 0082](docs/decisions/0082-rain-now-measured-by-the-radar.md)). Elsewhere `outside`; a covered place that cannot be read now is `unknown`, never dry ([ADR 0063](docs/decisions/0063-rain-soon-for-alerts.md)). A forecast, not an official warning. |
| `GET /v1/gusts-hail/soon?at=lat,lon&at=…` | The strongest gust and the hail diagnostic of each 15 minutes of the next hours (up to 6) at up to 100 places in one request, for alerts such as "gusts of 85 km/h around 15:30" or "hail possible": the steps of Météo-France's AROME-PI model (metropolitan France and Corsica), read from the same gateway and cache as `short_term` of `/v1/point`, with the strongest gust and when it comes, and the hail level (Météo-France's thresholds, 8 and 16 kg/m2) and when it first comes; no threshold of its own on the gusts. Elsewhere `outside`; a covered place that cannot be read now is `unknown`, never calm ([ADR 0075](docs/decisions/0075-gusts-and-hail-soon-for-alerts.md)). A model forecast, not an official warning. |
| `GET /v1/geojson/hazards` | Active hazards as GeoJSON (RFC 7946): one point each. `has_forecast` says whether a storm or a tsunami has a forecast; `near_places` and `derived` say what an earthquake, a volcanic event or a wildfire is close to (calculated by Vigie). See "Places near a hazard" below. |
| `GET /v1/geojson/hazards/{id}/forecast` | The forecast of a hazard as GeoJSON: the cone, track and positions of a tropical cyclone, the epicentre and arrival times of a tsunami. See "Storms and tsunamis" below. |
| `GET /v1/nuclear/notices?lat=&lon=&radius_km=&days=` | The ASNR's notices of incidents in the French nuclear installations, newest first (title, text, date and link as the ASNR gives them, in French), with the `site` each names and the `ines_level` its text states, both worked out by Vigie and listed in `derived` (`null` when the text does not say, never a guess). With a position, the notices whose site lies within `radius_km`. **Not a hazard and never an alert**: an incident at INES level 0 or 1 is not a danger to the public, and a real accident goes through the prefecture and FR-Alert. ADR 0079. |
| `GET /v1/earthquakes?lat=&lon=` | The earthquakes (USGS and EMSC, merged) within `radius_km` of a position over the last `hours`, the strongest first, with their distance; `min_magnitude` filters them (4.5 by default; `3` also lists the felt earthquakes around the Mediterranean, ADR 0076). No weather provider is asked. Not an official warning. |
| `GET /v1/sky/aurora?lat=&lon=` | The aurora: NOAA SWPC's data as it gives it (OVATION summary, Kp observed and predicted for 3 days, solar wind, geomagnetic messages) and, for a place, **Vigie's own estimate** of the chance to see one hour by hour over the coming night, with its best window (magnetic latitude, Kp, darkness, Moon, forecast clouds; [ADR 0013](docs/decisions/0013-aurora-estimate.md), measured on past nights). Not an official forecast. |
| `GET /v1/sky/aurora.geojson` | SWPC's OVATION aurora forecast (30 to 90 minutes ahead) as map bands (GeoJSON). |
| `GET /v1/sky/eclipses?year_from=&year_to=&lat=&lon=` | NASA's solar eclipses (2001 to 2100; by default the next ten years) as NASA states them and, for a place, what it sees of each: contacts, share of the Sun hidden, totality or annularity, computed by Vigie from NASA's Besselian elements and checked against NASA's tables ([the check](docs/measurements/eclipse-2027-08-02.md)). |
| `GET /v1/sky/eclipses/{date}?lat=&lon=` | One eclipse; for a place, also the Moon on the Sun's disc from the first contact to the last and the clouds of the hour of the maximum: the forecast within 48 hours, the ECMWF ensemble within 14 days, the same hours of the last ten years at any date ahead. |
| `GET /v1/sky/eclipses/{date}.geojson` | Its map (GeoJSON), drawn by Vigie: bands of the share of the Sun hidden, the path of totality or annularity and its central line. |
| `GET /v1/fires?bbox=w,s,e,n`, `GET /v1/fires/grid` | The active fires seen by NASA FIRMS (VIIRS, NOAA-20 and NOAA-21): the detections of a box as GeoJSON, or counted per cell for small zooms. No key needed (404 only on an instance that turned the source off with `VIGIE_ENABLE_FIRMS=0`). See "Active fires" below. |
| `GET /v1/tides?lat=&lon=`, `GET /v1/tides/coast?bbox=w,s,e,n` | The tide at a coastal point (heights, high and low waters, ranges, the tide now, an estimated French coefficient), or the tide now along the coasts of a box: **computed by Vigie** from the FES2022b ocean tide model (and the harmonic constants of the REFMAR gauge where one covers the point), no provider asked; with `prediction=official`, the official prediction of Kartverket (Norway) or NOAA CO-OPS (United States) where it covers the point. **Not for navigation.** See "Tides" below. |
| `GET /v1/surf/spots`, `GET /v1/surf/spots/{id}?days=`, `GET /v1/surf/overview` | The surf spots of the French Atlantic and Channel coasts (OpenStreetMap), and the hourly forecast of one: swell (Météo-France MFWAM), wind, tide, and **a rating of ours**, explained criterion by criterion, with the best slot of the next three days; the overview gives every spot's current hour and best slot at once. **Not for safety.** See "Surf" below. |
| `GET /v1/surf/buoys`, `GET /v1/surf/spots/{id}/buoy?compare=`, `GET /v1/surf/stations`, `GET /v1/surf/spots/{id}/station?compare=` | The nearest CANDHIS wave buoy and Météo-France coastal weather station of each surf spot, their latest real-time wave and 6-minute wind observations, and their live comparison (`compare=true`) against the spot's MFWAM wave and hourly wind forecasts. **Not for safety.** |
| `GET /v1/stations/wind?bbox=&limit=` | The wind measured now by every ground station of a box (latest observation: mean, gust, direction), with its position, name, altitude and network, strongest first: for a map. Météo-France every 6 minutes (the same package as the coastal stations, so no extra request to Météo-France) and, since ADR 0065, the 10-minute networks of other countries' national services (Switzerland, Germany, Austria, Denmark, Finland, Canada, the Netherlands with a key), each read once per publication for every client. **Not for safety.** |
| `GET /v1/lightning/recent` | The lightning Meteosat saw in the last hour over France and around: place, age and size of each flash, time of the newest image, and why when it is not known (never an empty list then). Off by default: the route only exists with `VIGIE_LIGHTNING=1` and `VIGIE_LIGHTNING_SHADOW=1` |
| `GET /v1/stations/sea-level?bbox=` | The sea level measured now by the tide gauges of other countries' national services in a box (latest measure of each, in metres against the reference the service names, `datum`), with the service's own predicted tide when it publishes one and the difference of the two (the surge, calculated by Vigie): Denmark (DMI), Finland (FMI), Norway (Kartverket, with its predicted tide) and the United States (NOAA CO-OPS), each read once each time it publishes (every 6 or 10 minutes) for every client (ADR 0072). France's gauges are not listed here. Not for navigation. |
| `GET /v1/towns/weather` | The conditions now (temperature, weather code, wind, gust, rain of the hour in progress and of the three hours from its start) of a fixed list of 3,832 towns (the communes of France of at least 10,000 inhabitants, the main places of the world, and the places the base map names where those leave a cell of the grid without a town, ADR 0090) and of the 3,875 beaches and ski areas of France (`kind`, `place_id`, ADR 0095) in one answer, for the pills of a map; read twice an hour (7 and 47 minutes past) in batches from the gateway and a self-hosted Open-Meteo only, never the public API (ADR 0052, contract in [`docs/towns-weather.md`](docs/towns-weather.md)). `ETag` and 304. `not_configured` without `VIGIE_METEO_GATEWAY_URL` or a self-hosted `VIGIE_OPEN_METEO_FORECAST_URL`. |
| `GET /v1/ski/snowfall` | The snowfall forecast of the next 24 and 48 hours at the top of every ski area of `GET /v1/ski/areas` in one answer, and when the snow starts and ends, for alerts on fresh snow; read once an hour in batches from the gateway and a self-hosted Open-Meteo only, never the public API (ADR 0074). `ETag` and 304. `not_configured` without `VIGIE_METEO_GATEWAY_URL` or a self-hosted `VIGIE_OPEN_METEO_FORECAST_URL`. |
| `GET /v1/wind/field`, `GET /v1/wind/field/{level}/{stamp}.png` | The wind **forecast** at 10 m by Météo-France's AROME (France, 0.025 degree served at 0.05) and ARPEGE (Europe 0.1 served at 0.2, world 0.25 served at 0.5), as three PNG images (red: east component, green: north component, blue: where the model has a value) for a map that animates the wind: `image` of a level is the step nearest to now, `frames` are all its steps of the time axis of the map (every hour to +48 h over France, every 3 hours elsewhere), made in the background for every client (ADR 0038, ADR 0062). Needs `VIGIE_METEOFRANCE_API_KEY` (`not_configured` without it, `VIGIE_WIND_FIELD=0` turns it off). |
| `GET /v1/rain/field`, `GET /v1/rain/field/{level}/{stamp}.png` | Forecast 1-hour total precipitation overlays worldwide (`world` ARPEGE 0.25, `europe` ARPEGE 0.1, `france` AROME 0.025) at every step of the time axis of the map (every hour from +1 h to +48 h over France, every 3 hours elsewhere), rendered as lightweight Web Mercator RGBA PNGs (Licence Ouverte 2.0, ADR 0041, ADR 0062), and `nowcast`: the rain of the next 6 hours every 15 minutes (AROME-PI, France and Corsica, in mm/h). Needs `VIGIE_METEOFRANCE_API_KEY` (`not_configured` without it, `VIGIE_RAIN_FIELD=0` turns it off). A forecast, not a radar measure. |
| `GET /v1/cloud/field`, `GET /v1/cloud/field/{level}/{stamp}.png` | The forecast low, medium and high cloud cover of Météo-France's AROME over France (0.025 degree served at 0.05), one RGBA PNG an hour to +48 h (red: low, green: medium, blue: high cloud cover, `percent = byte / 255 * 100`; alpha: where the model has a value), Web Mercator, for a map that draws the three layers (Licence Ouverte 2.0, ADR 0062). Needs `VIGIE_METEOFRANCE_API_KEY` (`not_configured` without it, `VIGIE_CLOUD_FIELD=0` turns it off). A forecast, not a sky observation. |
| `GET /v1/rain/observed`, `GET /v1/rain/observed/tiles/{stamp}/{z}/{x}/{y}.png` | Global **observed** satellite precipitation rate (NASA GIBS GPM IMERG 30-minute average, ~10 km resolution, typically 4–6 h behind real time, CC0 / U.S. public domain, keyless, ADR 0043): active observed frames (last 6 hours) and proxied 256 px Web Mercator PNG tiles (zooms 0–6, bounded in-memory LRU cache, strict stamp allowlist). Satellite estimate, not a ground weather radar; turned off with `VIGIE_OBSERVED_RAIN=0`. |
| `GET /v1/radar/france/nowcast`, `GET /v1/radar/france/nowcast/tiles/{epoch}/{z}/{x}/{y}.png` | Météo-France PIAF rain nowcast (5-minute steps, +5 min up to +90 min) over France as 256 px Web Mercator PNG tiles, relayed from a `vigie-meteo` gateway (`VIGIE_METEO_GATEWAY_URL`, ADR 0041). A forecast, not a radar measure. |
| `GET /v1/activities/{id}?days=&wind_min_kn=&wind_max_kn=` | For a surf spot, a verdict hour by hour (`good`, `possible`, `poor`) for **surf, kite or wing or windsurf, boat and shore fishing**, with the criteria behind it, the best daylight slot of the next 24 hours, the tide (high and low waters, **estimated** coefficient) and the coastal warnings that cap it. **Every verdict is a rule of ours**, its thresholds in `rules`. **Not for safety.** See "Activities" below. |
| `GET /v1/activities/overview?wind_min_kn=&wind_max_kn=` | The same verdicts for **every surf spot in one request**, cut to the headline of each activity, the verdict of the current hour and the highest official coastal warning level: for a list or a ranking. No request added to a provider. **Not for safety.** See "Activities" below. |
| `GET /v1/cap/alerts` | Active hazards as OASIS CAP 1.2. |
| `GET /v1/vigilances?lat=&lon=` or `?country=FR` or `?source=tsunami` | Official weather warnings that cover a point, or all those of a country (MeteoAlarm, DWD, ECCC, MetService, NWS, Vigicrues, and the national services of the WMO registry), or the tsunami messages in force, the issuer's words untouched. See below. |
| `GET /v1/vigilances/countries` | The countries this instance serves with its settings, the sources that answer for each, and whether their licence is verified. With `?uncovered=true`, every other country of the world too, each with the reason nothing is read for it. |
| `GET /v1/vigilances.geojson` | The same warnings as GeoJSON, the shape of each area as geometry. |
| `GET /v1/events` or `?country=CH` | Events instead of lines: the warnings of one phenomenon, level and region grouped, the earthquakes of one sequence, each other hazard, the warnings and hazards themselves inside, untouched; an impact score (`min_impact=60`: what counts in a world view) and a family (`families=`). See "Events instead of lines" below. |
| `GET /v1/families` | The sixteen families of phenomena (wind, rain and floods, ..., space weather) and what each holds. |
| `GET /v1/vigilances/archive`, `GET /v1/vigilances/archive/stats` | Every official warning this instance saw, kept as it was served, filtered by country, area, source, phenomenon, level and period, with the hours each source was read; and what the archive weighs per day (counted at most every five minutes). See "The archive of the official warnings" below. |
| `GET /v1/travel` | The travel advice of five foreign ministries (United Kingdom, United States, Canada, Australia, the Netherlands): each one's level for each country in its own words, and whether they disagree (Vigie's comparison, not an official level). See "Travel advice" below. |
| `GET /v1/travel/{country}` | One country: every ministry's advice with its text untouched, the date of its version, when Vigie read it, and the versions this instance has archived. |
| `GET /v1/travel/health` | The ECDC's recent publications on communicable disease threats, in its words, and the CDC's travel notices (title, its own level, date and link only, never their text); the countries each one names are matched by Vigie. The WHO is linked, not read. |
| `GET/POST /v1/zones`, `DELETE /v1/zones/{id}` | Watched zones (the watchlist). A zone needs its `utc_offset_s`. |
| `GET/POST /v1/watched-points`, `DELETE /v1/watched-points/{id}` | The points you watch (a place, a fault, a volcano...), each with a radius. **Personal**: listed here and in the status, never in the hazards. `POST` and `DELETE` are **off** (403) unless `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1`. |
| `GET /v1/watched-points/status?days=7` | For each watched point, the events within its radius over the last days, and `quiet` only when every hazard source answered and was read without a gap. |
| `GET /v1/history` | Hazard history stored in SQLite. |
| `GET /v1/health`, `GET /v1/providers` | Health, circuit breaker and cache state of each provider, and its calls, weight and quota over 24 hours; for an Open-Meteo collector, its use of a self-hosted instance since the start (`self_hosted`: requests, late ones, held answers served, public requests and why), summed in `providers_summary.self_hosted_open_meteo`. `providers_summary.circuits_open` lists the sources whose circuit breaker is open now, `france_circuits_open` those of them that serve France; `provider_history` says when the hourly history was last written. |
| `GET /v1/providers/{provider_id}/history?hours=48` | The hours of one source as this instance counted them (1 to 744, the current one included): reads, failures, outages (its circuit breaker opening), requests, budget refusals, the self-hosted Open-Meteo counts and the last failure of each hour (ADR 0069). 404 for a source this instance does not have. |
| `GET /v1/providers/month?month=YYYY-MM` | Every source over a UTC month (the current one by default): its reads, failures and their share, outages, hours with a failure or in which every read failed, and its last error. `hours_observed` counts the hours the instance ran and counted; a gap there is a restart, not an outage. |
| `GET /v1/health/live` | `{"status": "ok"}` while the process answers; it reads no provider, database or archive (for a container health check). |
| `GET/POST /v1/scheduler/...` | State of the optional background scheduler, run one cycle now. |
| `POST /v1/simulate` | Inject a **simulated** scenario for testing (always labelled as a simulation). **Off by default**: it answers 403 unless `VIGIE_ENABLE_SIMULATION=1`. |
| `WS /v1/stream` | WebSocket with the initial state and alert pushes; a client can also follow a point and be told when its official warnings change. |
| `GET /dashboard` | Web supervision page. |
| `GET /docs` | Interactive OpenAPI documentation. |
| `GET /v1/history/catnat` | The French decrees that recognised a natural disaster, by commune (GASPAR, 1982 to 2025, bundled). |
| `GET /v1/climate/normals`, `GET /v1/climate/recent` | The normals and records of a month, and the last days measured, at the Météo-France station nearest a point. |
| `GET /v1/forest-fire` | The forest fire danger of a French department for the next two days (Météo des forêts, in season). |
| `GET /v1/snow/depth`, `GET /v1/ski/snow-summary` | The modelled snow depth from the base to the top of a place of the French massifs; a summary for every ski area. |
| `GET /v1/ski/pistes`, `GET /v1/ski/pistes/{area_id}` | The pistes, lifts, exposure and wind shelter of pilot ski areas (bundled). |
| `GET /v1/hiking/shelters`, `GET /v1/hiking/shelters/map` | The mountain refuges and shelters of France (IGN, bundled), near a point or all for a map. |
| `GET /v1/pollen-index`, `GET /v1/pollens` | The official pollen index of a French commune (AASQA, Atmo France); the pollen forecast for Europe (CAMS). |
| `GET /v1/soil-moisture` | The moisture of the soil at a point of metropolitan France (SIM2 of Météo-France, 8 km). |
| `GET /v1/drought`, `GET /v1/drought/departments` | The drought restrictions at a point of France, and the highest level by department (VigiEau). |
| `GET /v1/water/levels` | The rivers and the groundwater measured near a point of France (Hub'Eau). |
| `GET /v1/risks/place` | The natural and technological risks the State knows at a place in France (Géorisques). |
| `GET /v1/sargassum/gases` | The gases of the stranded sargassum in Martinique (Madininair). |
| `GET /v1/avalanches` | The avalanche bulletins at a point: Switzerland, Euregio, Norway, France. |
| `GET /v1/tides/field`, `GET /v1/tides/field/grid` | The tide constants of the open ocean, for a client that draws the tide on a map. |
| `GET /v1/surf/spots/{spot_id}/seabed` | The sea floor under a surf spot, in five profiles (where a survey covers it). |
| `GET /v1/beaches/map` | Every beach of the catalogue in one compact answer for a map. |
| `GET /v1/beaches/tides` | The high and low waters of the next two days at every beach of France, in one compact answer for a map. |
| `GET /v1/sea/buoys` | The latest record of the moored buoys of Météo-France. |
| `GET /v1/radar/{area}`, `GET /v1/radar/{area}/tiles/...`, `GET /v1/radar/{area}/computed/...` | The radar images of an area and their tiles, measured, or **computed** between two measures for an animation. |
| `GET /v1/scheduler/status` | The state of the scheduler that reads the sources on its own. |

**The API has no authentication by default.** Run it on a trusted network. Do not expose it to the Internet as is:
anyone who can reach it can add or delete watched zones and watched points and trigger collection cycles. Put a reverse proxy
that authenticates in front of it if you must. **`VIGIE_ADMIN_TOKEN`** is a first step: when it is set, every route that changes something
(`POST`, `PUT`, `PATCH`, `DELETE`: today `/v1/zones`, `/v1/watched-points`, `/v1/scheduler/trigger` and `/v1/simulate`) needs
`Authorization: Bearer <token>` and answers 401 without it; the reads never need it. Not set, nothing changes. The token is a shared secret in
a header: put TLS in front of an instance that is not on a trusted network ([`docs/architecture.md`](docs/architecture.md), [ADR 0009](docs/decisions/0009-every-border-a-reason-per-country-and-the-admin-token.md)).

**On a public instance, `POST` and `DELETE` of `/v1/watched-points` must not be reachable from the Internet**, like `POST /v1/zones` and
`POST /v1/simulate`: put the instance behind a reverse proxy that blocks them (the reads can stay open). Because a watched point is personal
(a home, for example), these two routes are also **off by default**: they answer 403 until the instance sets `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1`
(`GET /v1/health` reports `watched_points_write_enabled`), which is for an instance that trusted clients alone can reach.

## Official weather warnings

`GET /v1/vigilances` gives the warnings that the national weather services publish: **MeteoAlarm** (EUMETNET) for
39 European countries, the **Deutscher Wetterdienst** for Germany, **Environment and Climate Change Canada**,
**MetService** for New Zealand, the **National Weather Service** for the United States, and **Vigicrues** for the
river floods of France, and, for more countries, the national services of the WMO registry (below). It relays them; it does not issue any. The words of the issuer (headline, description and
instruction, in every language it wrote) are returned untouched.

**One source answers for a country.** Germany is the DWD (MeteoAlarm's copy of the German warnings is not asked for,
unless the DWD gives no answer); Canada and New Zealand have their own service; the other European countries are
MeteoAlarm's. France has two, which say two things: MeteoAlarm a colour per département, Vigicrues a colour per
**section of river**. A MeteoAlarm "flooding" warning that a Vigicrues section of the same answer says at the same
level or higher is left out; otherwise it stays ([`docs/data-sources.md`](docs/data-sources.md)).

```
GET /v1/vigilances?lat=44.9334&lon=4.8924      the warnings whose area contains this exact point
GET /v1/vigilances?country=FR&lang=fr          every warning of a country, the texts in French only
GET /v1/vigilances.geojson?lat=..&lon=..       the same, as GeoJSON (the shape of each area is the geometry)
GET /v1/vigilances?lat=..&lon=..&river_radius_km=10   how far a river section still counts (default 5, at most 50)
```

Real answer for a point in the Drôme (France), cut: the feeds of 2026-10-20 played back by the tests.

```json
{
  "query": {"lat": 44.9334, "lon": 4.8924, "country": null, "river_radius_km": 5.0},
  "countries": ["FR"],
  "vigilances": [{
    "id": "meteoalarm:b77d3bc0-76a2-4886-8da8-bac8d99f57fc:6-0-1",
    "source": "meteoalarm", "country": "FR",
    "attribution": "Source: EUMETNET – MeteoAlarm (https://meteoalarm.org/en/live/), ... | Issued by METEO-FRANCE",
    "identifier": "2.49.0.0.250.1.FR.20261020114209.041024",
    "sent_utc": 1792489329, "onset_utc": 1792533600, "expires_utc": 1792620000,
    "message_type": "Alert", "status": "new",
    "level": "YELLOW", "level_original": "Yellow",
    "phenomenon": "flood", "phenomenon_original": "Flooding", "event": "Moderate flooding warning",
    "issuer": "METEO-FRANCE",
    "texts": [{"language": "fr-FR", "headline": "Vigilance jaune inondations", "description": "...", "instruction": "..."}],
    "area": {"description": "Drôme", "geocodes": [{"scheme": "NUTS3", "value": "FR713"}, ...], "has_polygon": false, "localization": "geocode"},
    "link": "https://feeds.meteoalarm.org/api/v1/warnings/feeds-france/b77d3bc0-...",
    "derived": ["status", "level", "phenomenon"]
  }],
  "coverage": [{"source": "meteoalarm", "country": "FR", "status": "ok", "warnings_in_feed": 15, "warnings_not_matchable": 0}],
  "attribution": "...", "disclaimer": "Time delays between this website and the www.meteoalarm.org website are possible. ..."
}
```

A river section is a **line**: the same route for Nîmes (Gard), 3.9 km from the Vistre, which Vigicrues had in
orange that day (cut; the official bulletin of the territory said the same: "Vistre et Vidourle restent en
vigilance orange"). The département's own MeteoAlarm "flooding", also orange, is left out of this answer because the
section says it, finer.

```json
{
  "vigilances": [{
    "id": "vigicrues:GA32", "source": "vigicrues", "country": "FR",
    "attribution": "Source: Vigicrues, Service central d'hydrométéorologie et d'appui à la prévision des inondations (SCHAPI), https://www.vigicrues.gouv.fr. Licence Ouverte 2.0 | Last update of the flow: 2026-10-20T07:55:15+00:00",
    "level": "ORANGE", "level_original": "3", "phenomenon": "flood",
    "area": {"description": "Vistre", "geocodes": [{"scheme": "VIGICRUES_SECTION", "value": "GA32"}, ...], "has_polygon": false, "localization": "line"},
    "distance_km": 3.93,
    "web": "https://www.vigicrues.gouv.fr/bulletin_local/20#GA32",
    "derived": ["level", "phenomenon"]
  }],
  "coverage": [{"source": "meteoalarm", "country": "FR", "status": "ok", ...}, {"source": "vigicrues", "country": "FR", "status": "ok", ...}]
}
```

- **The source's words and the API's fields are told apart.** `level` (GREEN, YELLOW, ORANGE, RED), `phenomenon`
  (wind, rain, thunderstorm, snow-ice, heat, cold, flood, avalanche, coastal, fire, fog, other) and `status`
  (new, update, cancel) are the API's own and are named in `derived`; the tables are in
  [`docs/data-sources.md`](docs/data-sources.md). A word no table covers gives `null`. `level_original`,
  `phenomenon_original`, `event` and `texts` are the source's.
- **Show the credit and the notice.** Every warning has its `attribution`, and the answer has the `disclaimer`
  that the terms of MeteoAlarm oblige a redistributor to publish. This is not an official warning service. Only the
  sources that answered are credited.
- **A warning that cannot be matched to a point says so.** A point is matched by the polygon of the warning, by the
  shape of its area code, or, for a river section, by its distance to the line (`river_radius_km`, `distance_km` in
  the answer). Warnings of France, Belgium, Germany, Canada and of the countries that send polygons (for example
  Switzerland and Norway) are matched. Warnings that name only MeteoAlarm `EMMA_ID` codes (Italy,
  Austria, Poland...) are listed by `country=` but **not matched to a point**: the shapes of these codes have no stated
  licence and are not bundled ([`SOURCES.md`](SOURCES.md)). For a point, `coverage[].warnings_not_matchable` counts them, so an empty
  list is not read as "nothing to fear". The same goes for the NWS alerts that name zones instead of a polygon.
  An operator can build the `EMMA_ID` shapes for his own instance (`tools/build_geometries.py --emma`, then
  `VIGIE_EMMA_GEOMETRIES`).
- **Push.** On `WS /v1/stream`, send `{"action": "follow", "lat": 44.9334, "lon": 4.8924}`: the answer is a
  `vigilance_state` (what the route would give), then, with `VIGIE_SCHEDULER=1`, a `vigilance_push` each time a
  warning for that point `appeared`, was `upgraded` (`previous_level` says from what) or `ended`.
  `{"action": "unfollow", ...}` stops it. The watched zones are followed by the scheduler too and their changes go to
  every client. Nothing is pushed for what was already there when a point is first followed.
- **Few requests.** Only the sources of the countries that are needed are asked (the country of a point is found
  offline), each cached as long as its rhythm allows (MeteoAlarm 180 s, DWD 120 s and asked conditionally, ECCC and
  MetService 300 s, Vigicrues a look at a 330-byte image every 15 minutes and the 2.2 MB flow only when it changed);
  a CAP document, which holds the issuer's words, is asked once and only for a
  warning that an answer returns; the NWS needs no request of its own. See "Calls to the providers" below.
- The embedded frame of the displays does **not** change.

### More countries, through the WMO registry

The World Meteorological Organization keeps a registry of the national services that publish CAP warnings (the Severe
Weather Information Centre: 140 services in 135 countries on 2026-10-20). For a country that has **no source of its own**
the API reads the service of that registry, with the same rules (one source answers, the issuer's words untouched, the
fields of the API named in `derived`). `VIGIE_WMO_SOURCES` picks which services are read, because each issuer's own terms
count and most were not found or restrict copying ([`SOURCES.md`](SOURCES.md), one row for each of the 28 services that were
looked at):

- `verified` (the default): only the **7 services whose own terms were read and allow relaying them**: Algeria, Argentina,
  Barbados, Jamaica, Mexico, the Philippines, and Spain (AEMET instead of MeteoAlarm, because AEMET's feed gives polygons
  where MeteoAlarm's gives codes: 34 against 0 on 2026-10-20, [ADR 0006](docs/decisions/0006-wmo-registry-services.md)).
- `all`: every service that is not excluded, 95 services in 94 countries. Only for an instance that only its owner uses: 88 of
  them have terms that are unknown or restrict copying. Hong Kong and China are never read.
- `off`: none.

```
GET /v1/vigilances/countries                   the countries this instance serves with its settings: the sources, and whether the licence is verified
GET /v1/vigilances?country=MX                  the warnings of Mexico (SMN), polygons, the texts in Spanish as written
GET /v1/vigilances?lat=38.9067&lon=1.4206      Ibiza: the AEMET warnings whose polygon contains the point
```

Real answer for Ibiza at 18:34 UTC on 2026-10-20 (the feeds were read live; cut):

```json
{
  "query": {"lat": 38.9067, "lon": 1.4206, "country": null, "river_radius_km": 5.0},
  "countries": ["ES"],
  "vigilances": [{
    "id": "swic:es-aemet-es:2.49.0.0.724.0.ES.20261020172954.645301PRP120201792517394:0.0",
    "source": "swic", "country": "ES",
    "attribution": "Source: AEMET (Agencia Estatal de Meteorología), Spain. Información elaborada por la Agencia Estatal de Meteorología. © AEMET | Warnings of a national meteorological service, from the registry of the WMO Severe Weather Information Centre (https://severeweather.wmo.int). The issuer's own terms apply to each warning",
    "identifier": "2.49.0.0.724.0.ES.20261020172954.645301PRP120201792517394",
    "onset_utc": 1792515600, "expires_utc": 1792526399, "message_type": "Alert", "status": "new",
    "level": "YELLOW", "level_original": "amarillo",
    "phenomenon": "rain", "phenomenon_original": "Aviso de lluvias de nivel amarillo",
    "event": "Aviso de lluvias de nivel amarillo", "issuer": "AEMET. Agencia Estatal de Meteorología",
    "texts": [{"language": "es-ES", "headline": "Aviso de lluvias de nivel amarillo. Ibiza y Formentera", "description": "Precipitación acumulada en una hora: 20 mm. ...", "instruction": "..."},
              {"language": "en-GB", "headline": "Moderate rain warning. Ibiza y Formentera", "description": "...", "instruction": "..."}],
    "area": {"description": "Ibiza y Formentera", "geocodes": [{"scheme": "AEMET-Meteoalerta zona", "value": "645301"}], "has_polygon": true, "localization": "polygon"},
    "derived": ["status", "level", "phenomenon"]
  }],
  "coverage": [{"source": "swic", "source_id": "es-aemet-es", "country": "ES", "status": "ok", "warnings_in_feed": 19, "warnings_not_matchable": 0}]
}
```

- **A service that does not answer is not "nothing in force".** Each service is its own line of `coverage` (`source: "swic"`,
  `source_id`): `ok`, `stale` (its last answer, marked), or `unavailable`. On the same day the Philippines' feed did not
  answer in time from the test PC, and the API said `unavailable` for it, never an empty list.
- **Warnings that name only codes** (the Philippines, India) are listed by `country=` and counted in
  `coverage[].warnings_not_matchable`; they are not placed on a point. A warning with a polygon or a circle is matched.
- **`level` and `phenomenon` are derived** from a colour the issuer writes (`amarillo`, `Alerta Roja`...) or the CAP
  severity (`Minor` gives no level), and from the event words in English, Spanish, Portuguese and French; anything else is
  `null`. The issuer's `event`, `texts` in every language and `level_original` stay as written.
- **What it costs**: a service is asked every 6 minutes at most, with conditional requests (`304`) where the server gives a
  validator, and each CAP document is read once. A simulated day of the scheduler (`tests/test_swic_sobriety.py`): **2,010
  requests and 10.6 MB** for the 7 services of the default, **36,924 requests and 51 MB** for `all` with a followed point
  in each of the 94 countries (the worst case; the number of clients adds nothing). A ceiling of 50,000 requests a day
  covers the whole set. [`docs/data-sources.md`](docs/data-sources.md) has the rhythm and its reasons.

### A country with no source says why

The borders hold every country (Natural Earth, 244 of them), so a position in Japan, Australia or China finds its country. The answer names it
and says why nothing is read there, in `uncovered` and in `note`, with a stable `reason_code` that a client can translate:

```
GET /v1/vigilances?lat=35.6762&lon=139.6503      Tokyo (cut)
{
  "countries": [], "vigilances": [], "coverage": [],
  "uncovered": [{"country": "JP", "name": "Japan", "covered": false, "reason_code": "law_restricts",
                 "reason": "Japanese law reserves the giving of warnings to the Japan Meteorological Agency (Meteorological Service Act, article 23): this instance reads none of its warnings."}],
  "note": "Japan (JP): Japanese law reserves ... The countries this instance reads: GET /v1/vigilances/countries."
}
GET /v1/vigilances?country=JP                    the same uncovered and note, for the country asked (200; a code that is no country is a 404)
GET /v1/vigilances/countries?uncovered=true      every country, the ones with a source unchanged
```

The codes: `no_source` (no official warning feed is read for the country: none was found, or nothing more is known), `licence_unverified`, `terms_restrict`,
`terms_contradictory`, `redistribution_forbidden`, `law_restricts` and `source_off`. **A reason is written only when it was read**: where, and what is
not verified, is in [`SOURCES.md`](SOURCES.md), "Countries with no source". A position at sea, further than about 25 km from a coast, is in no country and
says so. [ADR 0009](docs/decisions/0009-every-border-a-reason-per-country-and-the-admin-token.md).

### The archive of the official warnings

Every warning a source lists when the instance reads it is **archived**, in force or not (a cancellation, a warning past its end), so
that the warnings of the past can be read again. The archive keeps the warning **as `GET /v1/vigilances` served it**: the issuer's
words untouched in every language, `level` and `phenomenon` the API's own (named in `derived`), and when the instance first and last
saw it. One item per message and per area: a warning seen again is the same item, an update of the source is a new one. It sends
**no request of its own** to any provider.

```
GET /v1/vigilances/archive?country=ME&min_level=ORANGE          the orange and red warnings of Montenegro the instance saw
GET /v1/vigilances/archive?area=FR813&since=1792400000           the warnings of the Hérault (NUTS3 code) since a date
GET /v1/vigilances/archive?phenomenon=wind&source=dwd&limit=50   the DWD's wind warnings, 50 at a time (`offset` for the next page)
GET /v1/vigilances/archive/stats?days=30                          what the archive took in per day, and what it weighs on disk
```

Filters: `country`, `area` (a code, `NUTS3:FR101` or `FR101`, or a part of the area's name), `source` (`swic:<service>` for one service
of the WMO registry), `phenomenon`, `level`, `min_level`, and `since` / `until` (UTC epoch seconds: the warnings whose period, from
the onset to the later of end and expiry, overlaps them). The newest first seen come first. A real item, archived on 2026-10-28 (cut):

```json
{
  "first_seen_utc": 1793220818, "last_seen_utc": 1793220818,
  "vigilance": {
    "id": "meteoalarm:cb8fa408-3c1c-4166-87d4-8bc4419bf9f3:0-0-1", "source": "meteoalarm", "country": "ME",
    "identifier": "2.49.0.1.499.0.1793173001904", "onset_utc": 1793170800, "expires_utc": 1793228340,
    "level": "ORANGE", "level_original": "Orange", "phenomenon": "wind", "phenomenon_original": "Wind",
    "issuer": "Zavod za hidrometeorologiju i seizmologiju",
    "texts": [{"language": "cnr", "headline": "Upozorenje na vjetar", "description": "Udari vjetra >17 m/s (>50km/h ili oko 8 Bofora)"},
              {"language": "en-GB", "headline": "Wind Warning", "description": "Wind gusts >17 m/s (>50km/h or about 8 Beauforts)"}],
    "area": {"description": "Adriatic coast", "geocodes": [{"scheme": "EMMA_ID", "value": "ME002"}]},
    "derived": ["status", "level", "phenomenon"]
  }
}
```

- **A period without a warning is not a period without danger** unless the source was read then: an instance reads a source only
  for a country that is needed (a watched zone, a followed point, a recent request). `reads` says, per UTC day, in which hours each
  source was read with success for the country asked.
- **A MeteoAlarm warning has its words when the instance had read its CAP document**, which it does only for a warning an answer
  returns (at most 40 new ones per request): the archived item is rewritten when the document comes, and keeps its words once it has
  them. A warning that ended before anyone asked for its country keeps its fields without its words.
- `last_seen_utc` is right to within ten minutes. The shape of an area, when the source gives one, is kept once whatever the number
  of warnings that share it.
- **Measured over a real day** (every served country asked every 10 minutes, 28-29 October 2026): 1,308 new warnings, 4.8 MB on
  disk, about 1.8 GB a year at that rate ([report](docs/measurements/vigilance-archive-2026-10.md)).
- **How long**: `VIGIE_ARCHIVE_KEEP_DAYS` (0, the default, keeps everything); `keep_days` in the answers. `GET /v1/health` reports
  `vigilance_archive` (how many warnings, since when, the last write or error).

## Events instead of lines

`GET /v1/events` groups what the other routes list one by one ([ADR 0012](docs/decisions/0012-events-and-impact.md)):

- **Official warnings** of one country, one phenomenon (the API's own; the source's word when it is `other` or unknown) and one level
  are one event when their periods overlap and their areas are close (each within 300 km of another). Areas whose shape this
  instance does not know make an event of their own, split by state for the UGC zones of the NWS, never a guessed place.
- **Earthquakes** of one sequence (each within 100 km and 6 hours of another) are one event.
- **A tsunami** of the warning centres is one event with the official messages that carry its VTEC code.
- **Any other hazard** (a cyclone, a volcano, a GDACS alert) is an event of its own. The hazards that only the NWS reports are left
  out when the US warnings are in the answer: they are the same alerts.

```
GET /v1/events                         the hazards of the world and the warnings of every country this instance serves
GET /v1/events?country=CH              the warnings and hazards of one country (404 for a country with no source)
GET /v1/events?compact=true            without the warnings and hazards themselves (their ids stay in `alert_ids`)
GET /v1/events?lang=fr,en              the texts of the warnings in these languages only (a filter, never a translation)
GET /v1/events?min_impact=60           a world view of what counts (see the impact below)
GET /v1/events?families=wind,rain-flood  only these families of phenomena
GET /v1/families                       the sixteen families and what each holds
```

The contract. An event is **ours**: `family`, `impact` and `impact_reasons`, `title`, `level`, `areas_count`, the period and `bbox` are
worked out by Vigie and listed in `derived`; `alerts` holds the warnings exactly as `GET /v1/vigilances` serves them, `hazards` the hazards as `GET /v1/geojson/hazards`
describes them, untouched. The title is English and ours: a client writes its own in its language from `phenomenon` (or `category`),
`country`, `areas_count` and `area_names`; the source's words for the phenomenon are in `phenomenon_words`, as given. The strongest impact
comes first, then the highest level, then the broadest. Two real events of the world view on 2026-10-28 at 21:15 UTC (cut):

```json
{
  "events": [
    {
      "id": "warnings:f47b33705da9b6af", "kind": "warnings", "phenomenon": "cold", "category": null, "family": "cold",
      "impact": 23, "impact_reasons": ["official yellow warning", "13 areas"], "level": "YELLOW", "title": "Cold · Switzerland · 13 areas", "country": "CH", "areas_count": 13,
      "area_names": ["Vispertal - Nanztal", "Lötschental - Naters", "Val d'Hérens", "Turtmanntal", "Locarnese", "..."],
      "phenomenon_words": ["Low-temperature"], "start_utc": 1793228400, "end_utc": 1793257200,
      "bbox": [7.3399, 45.8198, 9.3, 46.4988], "sources": ["meteoalarm"],
      "alert_ids": ["meteoalarm:0345d287-62ca-4d59-8424-02388eb1d661:0-0-0", "..."],
      "alerts": [{"id": "meteoalarm:0345d287-62ca-4d59-8424-02388eb1d661:0-0-0", "source": "meteoalarm", "level": "YELLOW",
                  "level_original": "Yellow", "phenomenon": "cold", "phenomenon_original": "Low-temperature",
                  "area": {"description": "Vispertal - Nanztal"}, "...": "every field of GET /v1/vigilances"}],
      "hazards": [], "attribution": "Source: EUMETNET – MeteoAlarm ...",
      "derived": ["family", "impact", "impact_reasons", "level", "title", "areas_count", "start_utc", "end_utc", "bbox"]
    },
    {
      "id": "earthquakes:9293c7eacac23a2f", "kind": "earthquakes", "phenomenon": null, "category": "EARTHQUAKE", "family": "earthquake",
      "impact": 35, "impact_reasons": ["earthquake of magnitude 5.5 (yellow)", "7 earthquakes in the sequence"], "level": "YELLOW",
      "title": "7 earthquakes · strongest: M 5.5 - Reykjanes Ridge", "country": null, "areas_count": null,
      "start_utc": 1793187469, "end_utc": 1793216732, "bbox": [-32.44, 58.056, -32.01, 58.95], "sources": ["USGS", "EMSC"],
      "alerts": [], "hazards": [{"id": "usgs_us7000ttnc", "title": "M 5.5 - Reykjanes Ridge", "value_primary": 5.5, "...": "..."}],
      "derived": ["family", "impact", "impact_reasons", "level", "title", "start_utc", "end_utc", "bbox"]
    }
  ],
  "counts": {"events": 95, "by_family": {"...": "..."}, "by_level": {"RED": 5, "ORANGE": 19, "YELLOW": 54, "GREEN": 16, "unknown": 1}},
  "coverage": ["... one line per source and country, as in GET /v1/vigilances ..."],
  "hazard_sources_answered": 8, "hazard_sources_total": 8
}
```

That evening the world view held 95 events instead of 528 warnings in force and 46 hazards: the 13 Swiss "Low-temperature" areas
are one event, the 7 earthquakes of the Reykjanes Ridge one sequence. `counts.by_level` counts the green apart, so that a client
leaves it out of its counters. `coverage` says which source did not answer: its warnings are missing, which is not "nothing in force".

**The impact score**, 0 to 100, ranks the events; it is ours, not a probability and not an official level (the table and its reasons:
[ADR 0012](docs/decisions/0012-events-and-impact.md)). An official warning is 90 red, 60 orange, 20 yellow, 0 green (10 when its level
is unknown), plus one point per doubling of its areas, up to 9; a tsunami message 100 to 30; an earthquake 85, 60, 30 or 5 by the API's
severity (PAGER, magnitude, tsunami flag), plus one per earthquake of its sequence, up to 5; a tropical cyclone 60 at least; a volcano
85 at warning and 60 at watch; a GDACS alert 90 red and 65 orange. **`min_impact=60` is the world view**: the official orange and red, GDACS
orange and red, an earthquake rated orange or red, every cyclone, a volcano at watch or warning, every tsunami message. "Felt" is not
read by this API, so it does not count.

**The families** (`family`, `GET /v1/families`, `families=`): `wind`, `rain-flood`, `thunderstorm`, `snow-ice`, `heat`, `cold`, `fog`,
`fire`, `coastal`, `earthquake`, `volcano`, `cyclone`, `tsunami`, `air` (empty: no air-quality warning is read), `space`, and `other`. They group
the API's phenomena and hazard categories, each in exactly one family; the source's words stay in each warning.

**What a world view costs**: without `country`, every country the instance serves is read (39 MeteoAlarm feeds, the national services,
the 7 services of the WMO registry), through the same caches as `GET /v1/vigilances?country=`: a feed is asked at most once per its
cache lifetime (180 s for MeteoAlarm) whatever the number of clients, and at most 40 new CAP documents per request
(`tests/test_events.py`). The first world view after a quiet spell waits for the slowest feed (66 s on the PC on 2026-10-28; 7 to 18 s
afterwards): ask it from a server that keeps the answer, not from each browser.

## Travel advice

`GET /v1/travel` and `GET /v1/travel/{country}` relay what foreign ministries advise their citizens: the FCDO (United Kingdom,
GOV.UK), the Department of State (United States), Global Affairs Canada and NederlandWereldwijd (the Netherlands), each read from its
open feed, whole, an hour at a time; Smartraveller (Australia) too, on an instance that turns it on (`VIGIE_ENABLE_SMARTRAVELLER`, off
by default: its server refuses hosting providers). Each level stays in the ministry's own words, its text untouched, with the date of
its version (`published_utc`) and when Vigie read it (`checked_utc`). Germany, France and Australia when it is off are listed with the
reason they are not read (`ministries[].why_not_read`).

```
GET /v1/travel            every country, each ministry's level, and the comparison
GET /v1/travel/UG         Uganda: the texts, the comparison and the archive
```

```json
{
  "country": "UG",
  "comparison": {"compared": ["au", "ca", "nl", "us"], "disagree": true, "gap": 2, "strictest": ["us"], "laxest": ["au", "nl"],
                 "derived": ["compared", "disagree", "gap", "strictest", "laxest"]},
  "advices": [{
    "ministry": "us", "title": "Uganda", "level": 4, "level_texts": {"en": "Level 4: Do Not Travel"},
    "common_min": 4, "common_max": 4, "published_utc": 1780531200, "checked_utc": 1793220512,
    "url": "https://travel.state.gov/content/tsg_aem/us/en/home/international-travel/travel-advisories/destination.uga.html",
    "summary": [{"language": "en", "format": "html", "content": "..."}],
    "derived": ["country", "part", "common_min", "common_max"], "attribution": "Source: Bureau of Consular Affairs, U.S. Department of State (https://travel.state.gov)"
  }]
}
```

- **What is Vigie's** is listed in `derived`: the country code (each ministry names its destinations its own way), the `part` flag (an
  advice for "Gaza" or the "Azores" is not the advice of the whole country), and a **common scale** (`common_min`, `common_max`: 1 normal
  precautions to 4 avoid all travel) that lets the ministries be compared. It is **not an official level**. The FCDO has no numbered scale:
  its statuses give a range ("no advice against travel" is 1 to 2). Two ministries **disagree** when their ranges cannot meet.
- **No shape is drawn**: the areas a ministry advises against inside a country are in its text only.
- **The archive** (`history`) starts the day the instance first reads the ministries: each new version of an advice is kept, the first
  one marked `first`. The FCDO publishes its own history of changes: it is in `source_history`, as given.
- The FCDO's 226 pages are read once, then only the ones that change; until that first read is over (a minute or two), the FCDO says
  `loading`. The tables, the costs and the licences: [`docs/data-sources.md`](docs/data-sources.md) and [`SOURCES.md`](SOURCES.md).
- **Health**: `GET /v1/travel/health` relays the latest publications of the ECDC (European Centre for Disease Prevention and Control) on
  communicable disease threats, each with its title, summary, date and link as given (CC BY 4.0), and the CDC's (Centers for
  Disease Control and Prevention) Travel Health Notices, each with its title as given, its own level (1 to 4, `level`, with the CDC's
  words in `level_text`: its scale, not the ministries' and not comparable with them), its date and its link, **never its text**: the
  CDC says some of the material of its sites belongs to third parties and a notice does not mark which ([`SOURCES.md`](SOURCES.md)).
  Neither feed names a country: `countries` is **matched by Vigie** on the names in the title (for the ECDC, and the summary; in
  `derived`), and a country can be named for another reason than a threat there. `GET /v1/travel/{country}` carries the items that
  name the country (`health`). The WHO is listed with the reason it is linked, not read.

## Storms and tsunamis

`GET /v1/geojson/hazards` also lists the **tropical cyclones** of the National Hurricane Center (NHC) and, outside its basins, of the Joint Typhoon Warning Center (JTWC, not the WMO's regional centre; [ADR 0077](docs/decisions/0077-tropical-cyclones-of-the-jtwc.md)) and the **tsunami
messages** of the U.S. Tsunami Warning Centers (the NTWC for the United States and Canada, the PTWC for the Pacific and
the Caribbean). Each is one **point** like every other hazard (a storm at its current position, a tsunami at the
epicentre), with the usual properties and `has_forecast`. The forecast is another route, so that a map fetches it only for
the storm a visitor opens:

```
GET /v1/geojson/hazards/nhc_al092026/forecast             the cone, track and forecast positions of a storm
GET /v1/geojson/hazards/tsunami_pheb_26282000/forecast    the epicentre and the arrival times of a tsunami
GET /v1/vigilances?source=tsunami                         every tsunami message in force, the centre's words untouched
```

- **The forecast is a FeatureCollection** (RFC 7946) with `source`, `issued_utc`, `advisory`, `advisory_url` and `attribution`;
  each feature has `properties.kind`: `cone` (Polygon), `track` (LineString), `position` (Point with `valid_utc`, `wind_kt`,
  `pressure_hpa`...) and `watch_warning` for a storm; `epicentre` and `eta` (Point with `eta_utc`) for a tsunami. A cone across
  the date line is cut in two as RFC 7946 asks. Coordinates have 3 decimals; a pressure the NHC does not give is `null`.
  Hurricane Isaias's advisory 13A weighs 22.7 kB. A hazard with no forecast answers an empty collection and a `reason`; an
  unknown id is a 404.
- **An information statement is not an alert.** The tsunami centres issue many that say there is no threat: they are never shown.
  A cancellation, a test, a threat class the tables do not know, and the "final" message of an event are none either.
- **The levels are ours** (the words are the centres'): a storm by its wind (34 kt yellow, 64 orange, 96 red); a domestic
  tsunami message by its category (watch yellow, advisory orange, warning red); a PTWC threat message by its wave-height
  class (0.3-1 m yellow, 1-3 m or a potential threat orange, over 3 m red). The tables: [`docs/data-sources.md`](docs/data-sources.md).
- **One event once.** GDACS reports the same storms and the NWS relays the domestic tsunami messages: they are told to be one
  event by the storm's name and season or the message's VTEC code, and the source that observes it gives the level.
- **Not an official warning.** The PTWC says its threat messages are for national authorities, who decide the alert level
  for each country. A tsunami message names its coasts by zone code or country, with no shape: it is listed by `country=US`
  or `CA`, or by `source=tsunami`, and never matched to a point.
- **Few requests.** tsunami.gov and the NHC are asked conditionally: 960 and 240 requests a day (all but the first a `304` of a few
  hundred bytes), 230 kB and 116 kB on a quiet day; a message once, a bundle once per advisory.
  [ADR 0005](docs/decisions/0005-tsunamis-and-storms.md).

## Active fires

`GET /v1/fires` and `GET /v1/fires/grid` serve the active fires seen by the VIIRS instruments of NOAA-20 and NOAA-21 (the near
real-time product of [NASA FIRMS](https://www.earthdata.nasa.gov/data/tools/firms), 375 m pixels). **They need no key**: the
instance reads the static files that FIRMS publishes. An instance that turned the source off (`VIGIE_ENABLE_FIRMS=0`, see "Configuration")
answers 404 and `GET /v1/health` lists the source in `disabled_sources`. The fires are not in `GET /v1/geojson/hazards`, which a map loads
whole.

```
GET /v1/fires?bbox=28,-22,38,-12                          the detections of a box, the strongest first (at most 1,000)
GET /v1/fires?bbox=170,-25,-170,-10&hours=12&min_confidence=nominal   across the antimeridian, the last 12 hours
GET /v1/fires/grid?cell_deg=5                             the world counted per cell of 5 degrees
GET /v1/point?lat=-15.4&lon=28.3&fire_radius_km=50        fires_nearby: count, nearest distance, highest power
```

- **The fields are the file's**: `acq_utc`, `satellite`, `instrument`, `confidence` (`low`, `nominal`, `high`), `frp_mw` (fire radiative
  power), `bright_ti4_k`, `bright_ti5_k`, `scan_km`, `track_km`, `daynight`, `version`. A value the file does not give is `null`.
- **The limits**: `bbox` is `west,south,east,north` (a west greater than the east crosses the antimeridian; latitudes within -90
  and 90, `south < north`); `hours` up to the window of the files the instance reads (48 by default, `VIGIE_FIRMS_WINDOW_HOURS`; more is a 422); `limit` 1,000 by default and 5,000 at most (the grid: 5,000 and 20,000); `cell_deg` 0.25,
  0.5, 1, 2, 5 or 10. Anything else is a 422. `metadata` says how many detections matched and whether the answer was cut.
- **A detection is not an alert.** It is a satellite pixel that looks like a fire: no detection is not the absence of fire (a satellite
  passes a few times a day, clouds hide the ground), and NASA does not advise these data for tactical decisions or local conditions.
  The data are published about 3 hours after the observation; the static files hold the near real-time version only, so the
  ultra real-time detections of the United States and Canada (within minutes) are not in them. `fires_nearby` is named in `derived` and
  never raises `local_alert_level`.
- **The credit** NASA asks for (`attribution`) and its disclaimer (`disclaimer`) are in every answer.
- **Few requests, and a server that stalls.** FIRMS writes each file once an hour, and its server stalls at times (14 % of the
  checks sent from one PC got no answer in 40 seconds). The instance checks a file at most every 60 minutes
  (`VIGIE_FIRMS_REFRESH_MINUTES`), only when someone asks (and once at start-up), with one request that is closed after its headers when
  nothing changed, and reads only the bytes added to a file that grew (checked against its `ETag`). A day with 1,000 clients is about 86
  requests and 56 MB by simulation, with no key and no transaction (the first version: 60 reads, 2,160 transactions, 170 MB). A read that
  gets no byte for 25 seconds fails; that source is asked again after 1, 2, 5, then every 10 minutes, and its last reading is still served,
  with `stale` true. A request never waits for FIRMS once something was read.
  [ADR 0007](docs/decisions/0007-active-fires-from-nasa-firms.md).
- **The key is optional, and never shown.** With `VIGIE_FIRMS_MAP_KEY`, a source whose file could not be read is read from the area API
  instead. The key is in the URL of those requests: it is redacted from every error, from `last_error` and from the logs. Keep it out of
  the repository and of the commands you share.

## Tides

`GET /v1/tides` and `GET /v1/tides/coast` compute the tide **locally**, from the harmonic constants of the **FES2022b** ocean tide model
(CNES, LEGOS, NOVELTIS, CLS, distributed by AVISO+; adapted, under the AVISO License Agreement) bundled in `app/data`, and, where a
validated REFMAR gauge covers the point (`GET /v1/tides` only), from the constants of that gauge (see `app/data/README.md`). No provider is asked and no
quota is spent ([ADR 0015](docs/decisions/0015-tides-from-a-global-model.md), [ADR 0105](docs/decisions/0105-tides-fes2022b-and-refmar-harmonics.md)).

```
GET /v1/tides?lat=43.48&lon=-1.56                          the next two days at Biarritz, every 30 minutes
GET /v1/tides?lat=48.64&lon=-2.03&start=2026-11-03&days=3&interval_minutes=10
GET /v1/tides/coast?bbox=-6,43,3,51.5                      the tide now along the coasts of a box, for a map
```

- **What is computed**: the heights every `interval_minutes` (10, 15, 30 or 60) over `days` (up to 7) from `start` (default: now,
  rounded down to the hour), the high and low waters with the range of each tide, the tide now (height, rising or falling, next high and
  low water), and an **estimated** French coefficient (100 times the range of each tide at Brest divided by 6.10 m: ours, unofficial; the
  official coefficient is SHOM's and is not used). Times are UTC epoch seconds; heights are relative to the **model's mean sea level**,
  not to the chart datum of a port.
- **Where**: a point gets the tide of the model cells around it (1/30 degree), the nearest within 30 km, between 80 S and 80 N; elsewhere, a 404.
- **How good it is, measured** ([report](docs/measurements/tides-2026-10.md)): on the coasts of France, against the REFMAR tide gauges,
  9 ports of 10 pass the criterion fixed beforehand (high and low waters within 3 to 18 minutes, Le Havre 23); in the United States,
  against NOAA, 5 of 10: inside a harbour, a bay or a sound the model gives the earlier tide of the open coast (New York 67 minutes,
  Pensacola more than two hours), and in Puget Sound it is wrong. Every answer says so (`limits`). **Not for navigation.**
- **The official prediction, on request** (`?prediction=official`, [ADR 0073](docs/decisions/0073-official-tide-predictions-where-open.md)): on the coast of Norway (north of 66 N too),
  Kartverket's prediction for the tidal zone of the point; within 10 km of a harmonic station of NOAA CO-OPS, its prediction there.
  The heights, the high and low waters and the mean sea level are the service's, as it published them (a height between two of its
  own is interpolated, and said); `prediction` says which service answered, or why the model did. Two requests a day for a place,
  whatever the number of clients. Without `prediction`, the model answers, as before.

## Surf

`GET /v1/surf/spots` lists the 51 spots of `app/data/surf-spots.json`, built once from OpenStreetMap by `tools/build_spots.py`
(**ODbL 1.0**, "© OpenStreetMap contributors", `app/data/surf-spots.NOTICE.md`). `GET /v1/surf/spots/{id}?days=3` (1 to 7) gives the
forecast of one, hour by hour.

```
GET /v1/surf/spots                                         the spots, with the direction each beach faces
GET /v1/surf/spots/soorts-hossegor-plage-sud-point-d-or    the next three days at Hossegor
GET /v1/surf/overview                                      every spot now, and its best slot of the next three days
```

- **As the providers give it**: the sea state, the primary and secondary swell (height, period, direction) and the wind waves of
  Météo-France's MFWAM model (Copernicus Marine, through Open-Meteo Marine), the wind and its gusts (Open-Meteo), sunrise and sunset.
- **Worked out by Vigie** (`derived`): the direction the beach faces (from the OpenStreetMap coastline), the swell's angle to it and its
  power, the wind relative to the coast (offshore, onshore, cross-shore), the tide at the spot (FES2022b, as `GET /v1/tides`), and **a
  rating of ours**, 2 points at most per criterion, every threshold in `rules` and every criterion shown with its value. The **best slot**
  is the daylight hour of the next 72 with the best share of points.
- **Not known, so `null`**: the bottom of a spot (sand, reef), the tide and the swell it works best with. No open source gives them and
  none is guessed; the tide does not count in the rating until a spot's best tide is given with a source.
- **Calls**: two requests per spot, kept 3 hours (swell) and 1 hour (wind): at most 34 a day per spot, whatever the number of clients.
- **Height of the sea, corrected on request** (`?correct=true`, [ADR 0023](docs/decisions/0023-sea-height-corrected-at-eight-spots-only-if-asked.md)): the model reads about 10 % under the CANDHIS wave buoys ([measure](docs/measurements/surf-error-2026-11.md)). At the eight spots whose factor met the criterion written before the measure, the height of the whole sea (`hours[].waves.height_m`) is multiplied by it, the model's value stays in `waves_model_height_m`, and `correction` says what was done or why not. Nothing else changes (the swell, the rating, the best slot, the overview and the activity verdicts are the model's). The factor brings the forecast closer to a buoy that can be 25 km from the spot. Off by default.

**Not for safety and not for navigation**: look at the sea on the spot, the flags and the lifeguards before going in.

## Places of the coast

`GET /v1/sea/places` lists the ports, slipways, anchorages, dive sites and monitored bathing sites of the French coast (about 4,000
places, metropolitan France with Corsica, each within 2 km of the OpenStreetMap coastline; the bathing sites of the five overseas
departments too), from `app/data/sea-places.json.gz`, built once
by `tools/build_places.py` from OpenStreetMap (**ODbL 1.0**), the Sandre ports and the sanitary quality of the bathing sites (both Licence
Ouverte) (`app/data/sea-places.NOTICE.md`, [ADR 0021](docs/decisions/0021-sea-places-catalogue-from-open-data.md)). Nothing is asked of a
source when you ask. **A catalogue, not a forecast**: it says where places are, not whether they can be used or whether the water is safe today.

```
GET /v1/sea/places?near_lat=44.66&near_lon=-1.17&radius_km=10&limit=5   the nearest places around Arcachon, nearest first, with their distance
GET /v1/sea/places?type=slipway&type=port&bbox=-2,47,-1,48            the slipways and ports of a box (west,south,east,north)
GET /v1/sea/places?q=joinville                                          by a word of the name, the nearest locality or the commune
GET /v1/sea/places/{id}                                                 one place
GET /v1/sea/communes?min_bathing=3                                      the communes with at least three bathing sites
GET /v1/sea/communes/{commune_id}                                       one commune (soorts-hossegor-40304): its bathing sites and its ports in one answer
```

## Beaches and ski areas

`GET /v1/beaches` lists the named beaches of France, overseas departments included (about 3,600, each by the sea or on a lake or a
river), and `GET /v1/ski/areas` the named ski areas (about 250), each with its lifts and the lowest and highest points they reach.
Both read files built once by `tools/build_beaches_ski_areas.py` from the IGN's BD TOPO (**Licence Ouverte 2.0**) and OpenStreetMap
(**ODbL 1.0**) (`app/data/beaches.NOTICE.md`, `app/data/ski-areas.NOTICE.md`, [ADR 0049](docs/decisions/0049-beaches-and-ski-areas-of-france.md)). Nothing is asked of a source when you
ask. **A catalogue, not a forecast**: whether a beach is monitored or a ski area open is not given.

They also list those of sixteen other countries, Belgium, Luxembourg, Switzerland, Austria, Italy, Spain, Andorra, Canada, Germany,
Portugal, Greece, Croatia, the Netherlands, the United Kingdom, Norway and the United States (about 21,000 beaches and 2,100 ski areas, each
with its `country`), from OpenStreetMap alone, with the heights of the lift stations from the Copernicus DEM GLO-90
(`tools/build_beaches_ski_areas_abroad.py`, `app/data/beaches-abroad.NOTICE.md`, `app/data/ski-areas-abroad.NOTICE.md`,
[ADR 0067](docs/decisions/0067-beaches-and-ski-areas-outside-france.md)).

```
GET /v1/beaches?near_lat=14.44&near_lon=-60.88&radius_km=5         the beaches around Sainte-Anne (Martinique), nearest first
GET /v1/beaches?bbox=-1.6,46.0,-1.0,46.4&water=sea                the sea beaches of a box (west,south,east,north)
GET /v1/ski/areas?near_lat=45.30&near_lon=6.58                    the ski areas within 30 km, nearest edge first (0 inside)
GET /v1/ski/areas?q=chamonix                                       by a word of the name
GET /v1/ski/areas?near_lat=46.02&near_lon=7.75                    Zermatt (Switzerland): the same answer outside France
```

## Activities

`GET /v1/activities/{id}` answers, for one surf spot, the question the surf page leaves open: **should I go?** For surf, kite or wing or
windsurf, boat and shore fishing, each hour from now gets a verdict, `good`, `possible` or `poor` (`null` when too little is known), with
the criteria behind it.

```
GET /v1/activities/soorts-hossegor-plage-sud-point-d-or                                       the next two days at Hossegor
GET /v1/activities/soorts-hossegor-plage-sud-point-d-or?days=1&wind_min_kn=15&wind_max_kn=30  for a kite that wants 15 to 30 knots
```

- **Every verdict is a rule of ours**, written in `rules` with its thresholds, from the swell and the wind of the surf forecast, the tide
  computed by Vigie and the official coastal warnings. Only the Beaufort scale, the colours of a warning and the SNSM's advice on the
  coefficient come from an official source. It knows neither the beach nor the person: the wind range of the kite is the one you ask for
  (default 12 to 25 knots).
- **The day**: `verdict` is the best of the daylight hours of the next 24 hours, `best_slot` the longest run of consecutive daylight hours
  at that verdict (none when it is `poor`), `detail` the criteria of its first hour.
- **Shore fishing** is judged in the two hours before a low water, with the coefficient **estimated** by Vigie (not SHOM's); 100 and over
  is `possible` at best, since the SNSM warns of a danger.
- **Warnings**: a red official coastal warning (in France the wave-submersion vigilance) makes everything `poor`; an orange one keeps the
  boat and the shore fishing at `possible` at best. When the warnings could not be read, `vigilance.status` is `unknown` and nothing is
  capped.
- **Calls**: none more than the surf page's (the same swell and wind answers); the tide is computed and the warnings are the cached ones.
- **Every spot in one request**: `GET /v1/activities/overview?wind_min_kn=&wind_max_kn=` gives the headline of the four activities of all the
  spots (verdict, why it is not `good`, best slot, the verdict of the current hour), the highest official coastal warning level
  (`coastal_level`) and whether the warnings could be read (`warnings`), for a list or a ranking. The same rules and the same code as the
  route of one spot; a spot the wave model gave nothing for is left out.
  [ADR 0016](docs/decisions/0016-activity-verdicts-from-rules-of-ours.md).

**Not for safety and not for navigation**: look at the sea on the spot, the flags and the lifeguards, read the tide tables and the official
warnings.

## Places near a hazard, and watched points

An earthquake, a volcanic event or a wildfire says what it is close to. Each hazard of `/v1/geojson/hazards` (and of `/v1/history`, and of
`/v1/snapshot` and `/v1/point` with `compact=false`) carries `near_places`, nearest first, and names it in `derived`:

```json
"near_places": [
  {"name": "Azuero Fault Zone", "kind": "fault", "distance_km": 4.3, "sources": ["GEM"]}
],
"derived": ["near_places"]
```

M 7.7 of Panama, 9 October 2026, USGS `us6000u18k`: the distance to the mapped surface trace, checked against a second computation
(Vincenty on the ellipsoid, to the original trace: 4.19 km).

- **It is calculated by Vigie**, not reported by a source, and it **never changes a `severity`**. Show it as "calculated by Vigie".
  `[]` means nothing is near; `null` means it was not worked out (a hazard that is compared with nothing, such as a storm or a flood; the fault
  file cannot be read; a simulated alert; or the compact profile of `/v1/snapshot` and `/v1/point`, which keeps to 16 KiB, and so the
  hazards pushed on `/v1/stream`).
- **Three sets of reference places.** The active faults that have a name, from the GEM Global Active Faults Database (earthquakes and volcanic
  events, at most 70 km deep, within 10 km); the volcanoes that the hazard sources themselves report (an earthquake within 20 km of one); and
  the active fires detected by NASA FIRMS in the last 24 hours (a wildfire within 50 km, when FIRMS is on and has a recent reading; its credit
  goes into `attribution` and the response carries NASA's `disclaimer`). **No list of the world's volcanoes is bundled** (the Smithsonian list has an unclear licence): Etna is named only while GDACS or the USGS
  report it.
- **The points you watch are never in `near_places`.** The hazards are shared with every client, a public website included, and a watched point
  is personal (a home, for example): its name would leak, and anyone who could write a point could make any text appear in everyone's hazards.
  A watched point is listed by `/v1/watched-points` and its status, and nowhere else.
- **The radii are settings, not facts any source publishes** (`VIGIE_NEAR_*` below).
- **A fault is named only if the database names it.** More than half of its traces have no name, and they are the Mediterranean and Asia: the North
  Anatolian Fault is not named in the file. The mention is the distance to the *mapped surface trace*, not a statement that the earthquake happened on that fault.
- **The faults are CC BY-SA 4.0** (Styron and Pagani, 2020), a file of their own with its notice: [`app/data/README.md`](app/data/README.md),
  [`SOURCES.md`](SOURCES.md). The credit is in the `attribution` of the hazard that names one.

```
POST /v1/watched-points   {"name": "Etna", "kind": "volcano", "lat": 37.751, "lon": 14.994, "radius_km": 30}
GET  /v1/watched-points/status?days=7
```

`status` lists, for each point, the events within its radius over the last days (an earthquake by the time it happened, any other hazard by the last
time the API saw it active) and a `state`: `events`; `quiet` (nothing happened, **and every hazard source answered and has been read without a gap since
`quiet_since_utc`**); or `unknown`, with `unreachable_sources`. The API only knows what it saw: an instance started an hour ago says so
(`window_covered: false`) instead of "nothing in the last week".

Like `/v1/zones`, the watched-point routes have no authentication, and the list and the status are readable by anyone who can reach the API:
do not watch your home on an instance that others can read. **`POST` and `DELETE` are off unless `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1`** (403
with a message otherwise; the reads always work), and on a public instance they must be blocked by a reverse proxy, as for `/v1/zones` and
`/v1/simulate`. Details, numbers and what is not verified: [`docs/data-sources.md`](docs/data-sources.md) and
[ADR 0008](docs/decisions/0008-sensitive-points.md).

<!-- ha-marketplace:exclude-end -->

## Home Assistant

`custom_components/vigie` is a Home Assistant integration that connects Home Assistant to any Vigie API instance
(the public instance `https://vigie.auxfilsdesidees.fr` is prefilled, or your own): no API key, no account and no YAML
needed. **There is no server to install**: the API it reads already runs on the public instance.

<!-- ha-marketplace:exclude-start -->
[![Open Vigie in the Marketplace, or in HACS before Home Assistant 2026.11](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Axellum&repository=vigie-api&category=integration)
[![Once it is installed, add the Vigie integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=vigie)

The first button adds Vigie to your Home Assistant; the second one, once it is installed, opens its form.
<!-- ha-marketplace:exclude-end -->

| Home: gauges, 5-min rain, 70 h & 14 days | Sea: waves, tides and activity verdicts | Mountain: snow depth, top/base & avalanches |
| :---: | :---: | :---: |
| <img src="docs/images/ha-card-home-en.png" alt="Vigie Home Assistant card, Home page: clock, weather, wind/pressure/humidity/air gauges, solar arc, rain in the next hour, 70-hour and 14-day strips" width="260"> | <img src="docs/images/ha-card-sea-en.png" alt="Vigie Home Assistant card, Sea page: waves, swell, wind, rip currents, water quality, surf/kite/boat/shore fishing verdicts and 24-hour tide curve" width="260"> | <img src="docs/images/ha-card-mountain-en.png" alt="Vigie Home Assistant card, Mountain page: freezing level, fresh snow, snow depth from base to top, avalanche bulletin and 24-hour top/base curve" width="260"> |

What the integration provides for each watched place (one entry per place):

- **Official warnings & automations**: a maximum-level sensor (`none`, `yellow`, `orange`, `red`, following the rule
  "unknown is not none"), a "warning active" binary sensor, an event entity (`new`, `upgraded`, `ended`) to trigger
  automations, plus Météo-France-compatible sensors for existing cards ([ADR 0046](docs/decisions/0046-home-assistant-meteo-france-format-sensors.md)).
- **Nearby earthquakes**: a strongest-earthquake sensor and a `new_earthquake` event entity (USGS and EMSC), kept
  separate from official weather warnings.
- **Weather of the place** (on by default, optional): a `weather` entity and five sensors — rain in the next hour
  (5-minute PIAF steps in metropolitan France), next rain, strongest gust of the next hours, next high tide, and gap to the normal
  of the month ([ADR 0042](docs/decisions/0042-home-assistant-weather-of-the-place-and-card.md)).
- **Built-in dashboard card (`vigie-card`)**: ships with the integration and loads automatically with no manual
  dashboard resource to add ([ADR 0044](docs/decisions/0044-home-assistant-card-as-a-dashboard-resource.md)). It
  organises the place across swipeable pages (*Home*, *Day*, *Alerts*, *Place*, *Sea*, *Map*, *Mountain*, *Normal?*).
  Try it live in the browser: **[axellum.github.io/vigie-api](https://axellum.github.io/vigie-api/)**.

**Install in five steps** (Home Assistant Marketplace 2026.11+, HACS, or by hand):
**[Install Vigie in Home Assistant](docs/install-home-assistant.md)** (with screenshots). Full documentation
(options, entities, automation examples, card configuration and limits): [`docs/home-assistant.md`](docs/home-assistant.md).
It comes as is, like the rest of the project, and it is not an official warning service either.

<!-- ha-marketplace:exclude-start -->
## Run

Python 3.12 or newer (the CI covers 3.12 and 3.13).

```
git clone https://github.com/Axellum/vigie-api && cd vigie-api
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt     (Windows)
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8080 --no-access-log --log-level warning
```

(Linux, macOS: `.venv/bin/python` in place of `.venv\Scripts\python`)

`--no-access-log --log-level warning`, as in the image: uvicorn writes no line per request, nor for a WebSocket that opens, so
the positions asked are not kept in a log; warnings and errors are still written.

On Windows, `scripts\run.ps1` does all of this (see below). Then open
`http://localhost:8080/dashboard` or `http://localhost:8080/v1/embedded/frame`.

### With Docker

```
docker build -t vigie-api .
docker run --rm -p 8080:8080 -v vigie-data:/data -e VIGIE_CONTACT=you@example.org vigie-api
```

The image (`python:3.13-slim`, built for linux/amd64 by the CI) runs as a non-root user, keeps its
database in the `/data` volume and has a health check on `/v1/health/live`. RainViewer is off in the image; add
`-e VIGIE_ENABLE_RAINVIEWER=1` for a personal instance. NASA FIRMS (the active fires) is on, also in the image:
it downloads about 56 MB a day when someone asks the fire routes, and `-e VIGIE_ENABLE_FIRMS=0` turns it off. The publication workflow pushes
`ghcr.io/axellum/vigie-api` when a version tag (`v*`) is created.

### Configuration

All settings are optional environment variables.

| Variable | Default | Meaning |
| --- | --- | --- |
| `VIGIE_DB_PATH` | `vigie.db` in the repository root (git-ignored); `/data/vigie.db` in the Docker image | SQLite file (watchlist, history, last snapshot). |
| `VIGIE_SCHEDULER` | `0` | `1` starts the background scheduler (refresh every 90 s, WebSocket push). |
| `VIGIE_ARCHIVE_KEEP_DAYS` | `0` | How many days an archived official warning is kept after the instance last saw it (`GET /v1/vigilances/archive`); `0` keeps everything. Older warnings, the shapes no warning uses any more and the older reads are deleted once a day. |
| `VIGIE_PROVIDER_HISTORY_KEEP_DAYS` | `400` | How many days of the hourly history of each source are kept (`GET /v1/providers/{provider_id}/history`, `GET /v1/providers/month`, ADR 0069); `0` keeps everything. Older hours are deleted once a day. |
| `VIGIE_PREALERT_TR_KEEP_DAYS` | `120` | How many days of the runs of the unofficial pre-alert for Turkey are kept (table `prealert_tr_levels`, only with `VIGIE_PREALERT_TR=1`); `0` keeps everything. Older runs are deleted when a new one is stored. |
| `VIGIE_FORECAST_ARCHIVE_KEEP_DAYS` | `90` | How many days an archived surf forecast (the values forecast for a spot, with the instant they were issued; no request is added) is kept; `0` keeps everything. About 6,500 rows a day for the 51 spots. |
| `VIGIE_TIDE_CORRECTION` | `off` | `on` makes `GET /v1/tides` correct the modelled tide with the nearest REFMAR tide gauge unless a request says `correct=false` (by default only `correct=true` does, and REFMAR is asked only then). See [ADR 0017](docs/decisions/0017-tide-corrected-by-the-nearest-gauge.md). |
| `VIGIE_SURF_CORRECTION` | `off` | `on` makes `GET /v1/surf/spots/{id}` multiply the height of the whole sea by the factor found against a wave buoy, at the eight spots that have one, unless a request says `correct=false` (by default only `correct=true` does). This route only: the overview and the activity verdicts never use it. See [ADR 0023](docs/decisions/0023-sea-height-corrected-at-eight-spots-only-if-asked.md). |
| `VIGIE_ENABLE_SIMULATION` | `0` | `1` enables `POST /v1/simulate` (and the dashboard buttons). The route has no authentication and writes the simulated alerts into the hazard history: enable it only on an instance that trusted clients alone can reach. |
| `VIGIE_ENABLE_WATCHED_POINTS_WRITE` | `0` | `1` enables `POST` and `DELETE` of `/v1/watched-points` (403 otherwise; the reads always work). The routes have no authentication and a watched point is personal: enable it only on an instance that trusted clients alone can reach, and block the two routes in the reverse proxy of a public instance. |
| `VIGIE_CLIENT_COUNT` | `0` | `1` counts, each day, how many different clients read `/v1` (not `/v1/health`), under the first word of their `User-Agent` (`HomeAssistant`, `okhttp`...). The addresses live in memory only, under a key drawn for the day and forgotten at midnight; the database gets a count per day and family (table `client_usage`), no address, no header, no path. Read it with `python -m app.client_usage` (in the container: `podman exec vigie-api python -m app.client_usage`). A count of addresses is an order of magnitude, not a number of people ([ADR 0085](docs/decisions/0085-anonymous-count-of-the-clients-by-day.md)). It reads the address in `X-Forwarded-For`: turn it on only behind a proxy that sets it. |
| `VIGIE_STREAM_MAX_CONNECTIONS` | `500` | The most connections to `WS /v1/stream` open at once on the instance; the next one is answered 503 with `Retry-After`. `0` gives the default: the stream always has a bound. |
| `VIGIE_ADMIN_TOKEN` | none | When set, every request that is not a read (`POST`, `PUT`, `PATCH`, `DELETE`) must carry `Authorization: Bearer <token>`, else the answer is 401; the reads never need it. Unset or blank: nothing changes (the network is trusted). It stacks with the two switches above: a disabled route stays 403. Compared in constant time; it appears in no log and no answer (`GET /v1/health` only says `admin_token_set`). A shared secret in a header: put TLS in front of any instance that is not on a trusted network. |
| `VIGIE_ENABLE_RAINVIEWER` | `1`; `0` in the Docker image | `0` stops asking RainViewer (the radar fields of `/v1/point` stay unknown). Its free API is for personal and educational use: set `0` on an instance that serves other people. |
| `VIGIE_ENABLE_EMSC_REGIONAL` | `1` | `0` stops the second EMSC request, the earthquakes of magnitude 3 and above of the last 24 hours around the Mediterranean (latitude 27 to 52, longitude -12 to 46; [ADR 0076](docs/decisions/0076-felt-earthquakes-around-the-mediterranean.md)): the map, the lists and `GET /v1/earthquakes?min_magnitude=3` then show the earthquakes of 4.5 and above only. At most 288 requests and about 0.8 MB a day. |
| `VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE` | `3.0` | The smallest magnitude of that request, from `2.0` to `4.5` (another value is ignored). A lower floor lists more events: the request keeps the newest 200. |
| `VIGIE_ENABLE_METSERVICE` | `1` (also in the Docker image) | `0` stops asking MetService (New Zealand): a position there then gets no source, and the answer says it is turned off. Its feed says CC BY 4.0 but the website terms it points to allow personal use only and forbid resupply, and which one governs is not verified: set `0` on an instance that serves other people unless MetService agrees. |
| `VIGIE_ENABLE_SMARTRAVELLER` | `0` (also in the Docker image) | `1` asks Smartraveller (Australia) again. Off by default since 2026-11-22: the protection of its server answers neither the TLS client of the image nor the addresses of hosting providers, so every read timed out or was refused. Off, Australia is listed with the reason it is not read (`ministries[].why_not_read` of `GET /v1/travel`) and the source appears in `disabled_sources` of `GET /v1/health`. |
| `VIGIE_WMO_SOURCES` | `verified` | Which national services of the WMO registry are read for the countries that have no source of their own: `verified` (only those whose own terms were read and allow relaying them), `all` (every service that is not excluded, for an instance only its owner uses) or `off`. An unknown value means `verified`. See "More countries, through the WMO registry". |
| `VIGIE_CONTACT` | none | E-mail address or URL added to the `User-Agent` sent to the providers. MET Norway and NOAA require an identifying contact: set it. |
| `VIGIE_CAP_SENDER` | `vigie-api` | `sender` of the CAP alerts. |
| `VIGIE_GRID_FORECAST_DEG` | `0.05` | Grid (degrees, about 5 km) the position is snapped to before the Open-Meteo forecast and MET Norway are asked. |
| `VIGIE_GRID_AIR_QUALITY_DEG` | `0.1` | Same, for Open-Meteo Air Quality (about 11 km). |
| `VIGIE_GRID_FLOOD_DEG` | `0.1` | Same, for Open-Meteo Flood (GloFAS). |
| `VIGIE_GRID_MARINE_DEG` | `0.1` | Same, for Open-Meteo Marine. |
| `VIGIE_GRID_RAIN_NOWCAST_DEG` | `0.01` | Same, for the Météo-France PIAF rain of the next hour read through the vigie-meteo gateway: about 1 km, the grid of PIAF, so that a shower smaller than the forecast grid is not missed. |
| `VIGIE_GRID_ELEVATION_M` | `50` | Elevation step (metres, 1 to 1000) to which `GET /v1/point?elevation=` is snapped before calling weather providers and building cache keys. |
| `VIGIE_EMMA_GEOMETRIES` | none | Path of a gzipped GeoJSON of MeteoAlarm `EMMA_ID` shapes that you built yourself (`python tools/build_geometries.py --emma`; by default `app/data/local/emma_id.geojson.gz` is read when it exists). It lets warnings that name only `EMMA_ID` codes be matched to a point. Not bundled: see [`SOURCES.md`](SOURCES.md). |
| `VIGIE_NEAR_FAULT_KM` | `10` | An earthquake or volcanic event within this distance (km) of the mapped trace of a named active fault is near it (0.1 to 100). A setting, not a published fact. |
| `VIGIE_NEAR_FAULT_MAX_DEPTH_KM` | `70` | An earthquake deeper than this (km) is not compared with the faults (1 to 1000). |
| `VIGIE_NEAR_VOLCANO_KM` | `20` | An earthquake within this distance (km) of a volcano that a hazard source reports is near it (0.1 to 500). |
| `VIGIE_NEAR_FIRE_KM` | `50` | A wildfire within this distance (km) of a NASA FIRMS detection in the last 24 hours is near an active fire (0.1 to 500). |
| `VIGIE_NEAR_MAX_PLACES` | `5` | At most this many places under a hazard, the nearest first (1 to 20). |
| `VIGIE_WATCHED_POINTS_MAX` | `50` | The most watched points the instance keeps (1 to 500). A new one over the limit is answered 409. |
| `VIGIE_QUIET_MAX_GAP_S` | `900` | A hazard source not read for longer than this (seconds, 60 to 86,400) breaks the run of readings that a watched point's `quiet` rests on. |
| `VIGIE_BUDGET_FRACTION` | `0.9` | Part of each published provider quota (Open-Meteo 10,000 calls a day, MET Norway, RainViewer) the API lets through. Beyond it the cache is served, flagged stale. |
| `VIGIE_CALLER_SHARE` | `0.2` | Part of that budget one caller may use for the places it asks for (weather, air, sea, rivers, clouds of an eclipse, drought, tides, natural risks of a position), so that the others keep theirs; at least 65 % of a limit counted over less than an hour (40 % for the drought). Beyond it the caller gets what the cache holds, flagged stale, or the fallback source of the weather and the tides; without either the value is said missing. What an Open-Meteo instance of your own answers does not count. A caller is the first address of `X-Forwarded-For` (an IPv6 address counts by its /56), kept in memory only as a hash: behind a reverse proxy, let the proxy set that header. A request without it is not limited by a share. `1`: no caller is. |
| `VIGIE_ENABLE_FIRMS` | `1` | `0` turns the active fires off: `GET /v1/fires` and `GET /v1/fires/grid` answer 404, `fires_nearby` of `/v1/point` is null and `GET /v1/health` lists the source in `disabled_sources`. On by default: the instance then downloads about 56 MB a day when someone asks the fire routes (`docs/data-sources.md`). |
| `VIGIE_FIRMS_MAP_KEY` | none | Optional. The free `MAP_KEY` of [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/api/map_key/). The static files need no key, so without it nothing is missing; with it, a source whose file could not be read is read from the area API instead (today and yesterday, 72 of the 5,000 transactions the key is allowed in 10 minutes). The key is in the URL of every such request: the API never prints it (errors, `last_error`, logs), but keep it out of the repository, of your shell history and of the commands you share. A value that is not letters and digits is not used, and the log says so. |
| `VIGIE_FIRMS_SOURCES` | `VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT` | The FIRMS products read: one of them, or both (one halves the volume). Anything else is ignored (Suomi NPP stops on 2026-11-02, MODIS has another layout). |
| `VIGIE_FIRMS_WINDOW_HOURS` | `48` | The file read: `24` or `48` hours. It is also how far back `hours` can go on this instance (more is a 422). The files of 24 hours cost about two thirds of the bytes (36 MB a day against 56). Anything else is ignored. |
| `VIGIE_RAIN_MODEL_SHADOW` | `0` | `1` works out, at each radar image, the rain at the ground and the chances of rain over 90 minutes at the public gauges of metropolitan France, **in shadow**: stored in `rain-shadow/` next to the database for 30 days, served to nobody, to be compared with what the gauges measured ([ADR 0113](docs/decisions/0113-learned-rain-in-shadow.md)). Needs `VIGIE_METEO_GATEWAY_URL` (a vigie-meteo with `METEO_RAIN_MODEL_SHADOW=1`) and the key of the stations, whose package is then asked every 6 minutes all day. |
| `VIGIE_RAIN_ALOFT_SHADOW` | `0` | With the one above, `1` works out each image a second time with the terrain, the wind, the humidity and the clouds above (NOAA's GFS, about 300 MB a day), **in shadow** too: written in the same files, served to nobody ([ADR 0114](docs/decisions/0114-terrain-and-air-above-in-the-learned-rain.md)). |
| `VIGIE_RAIN_FORECASTS_SHADOW` | `0` | With `VIGIE_RAIN_MODEL_SHADOW`, `1` works out the chances of the next 90 minutes again with what two models forecast, AROME-PI (from the same gateway) and the DWD's ICON-D2-RUC (about 150 MB a day), **in shadow** too: written in the same files, served to nobody ([ADR 0115](docs/decisions/0115-two-rain-forecasts-in-the-learned-rain.md)). |
| `VIGIE_RAIN_TOGETHER_SHADOW` | `0` | With the three above, `1` works out the chances of rain once more, told at once of the terrain, of the air above, of the two forecasts and of whether the showers on their way grow or fade, **in shadow** too: written in the same files, served to nobody, without another request ([ADR 0117](docs/decisions/0117-the-three-additions-at-once-in-the-learned-rain.md)). Needs a vigie-meteo whose file holds `change`. |
| `VIGIE_RAIN_SIX_HOURS_SHADOW` | `0` | With `VIGIE_RAIN_FORECASTS_SHADOW` and the forecast rain map (`VIGIE_METEOFRANCE_API_KEY`), `1` works out the chances of rain of five more windows, from 90 minutes to 6 hours, **in shadow** too: written in the same files, served to nobody. It reads the rest of the runs of AROME-PI and ICON-D2-RUC (about 250 MB more a day from the DWD) and some hours of AROME from Météo-France's portal (about 100 requests a day) ([ADR 0118](docs/decisions/0118-the-learned-rain-up-to-six-hours.md)). |
| `VIGIE_LIGHTNING_SHADOW` | `0` | `1` reads, every five minutes, the lightning seen by Meteosat over France and around, from the DWD's public GeoServer, **in shadow**: stored in `lightning-shadow/` next to the database for 30 days, served to nobody, to learn how reliable and how late the source is ([ADR 0064](docs/decisions/0064-lightning-seen-by-meteosat-read-in-shadow.md)). No key; 576 requests a day. With `VIGIE_LIGHTNING=1` too, the last hour is served (`GET /v1/lightning/recent`). |
| `VIGIE_LIGHTNING` | `0` | `1` serves the lightning of the last hour that `VIGIE_LIGHTNING_SHADOW=1` reads: `GET /v1/lightning/recent` ([ADR 0137](docs/decisions/0137-the-lightning-of-the-last-hour-for-the-map.md)). No request more to the source; alone, it does nothing. Off, the route does not exist. |
| `VIGIE_DAILY_MINIMUM_SHADOW` | `0` | `1` works out, four times a day, the lowest temperature of each of the next three days at 279 public stations of metropolitan France, learned on what four models forecast, **in shadow**: stored in `daily-minimum-shadow/` next to the database for 120 days, served to nobody, to be compared with what the stations measured ([ADR 0116](docs/decisions/0116-learned-daily-minimum-in-shadow.md)). Needs `VIGIE_METEO_GATEWAY_URL` and an Open-Meteo of your own (`VIGIE_OPEN_METEO_FORECAST_URL`) that has `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu`: 24 requests a day to each, none to the public API. |
| `VIGIE_RAIN_MEAN` | `0` | `1` lets several models tell the rain of tomorrow to the fifth day in France: their mean says whether it rains, the model served until then how much ([ADR 0125](docs/decisions/0125-the-rain-of-the-next-days-told-by-several-models.md)). Needs `VIGIE_METEO_GATEWAY_URL` and an Open-Meteo of your own (`VIGIE_OPEN_METEO_FORECAST_URL`) that has `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu`: one request more by place and by hour, none to the public API. Without an answer, the rain is served as before. To be turned off by hand on 1 June: no summer has proved it. |
| `VIGIE_RAIN_MEAN_SHADOW` | `0` | `1` works out, four times a day, the rain of each three hours of the next five days at the same 279 stations, as the plain mean of several models, **in shadow**: stored with what each model said in `rain-mean-shadow/` next to the database for 400 days (about 65 MB), served to nobody, to be compared with the rain gauges ([ADR 0121](docs/decisions/0121-the-mean-of-several-models-for-the-rain-in-shadow.md)). Needs the same two servers as the one above, the second with `ecmwf_ifs025`'s chance of rain too: 24 requests a day to the first, 48 to the second, none to the public API. |
| `VIGIE_RAIN_SIX_SHADOW` | `0` | `1` works out, four times a day, the chance of 0.2 mm and of 1 mm of rain in each three hours of the next five days at the same 279 stations, by a calculation learned on six models, **in shadow**: stored with what each model said and how old it was in `rain-six-shadow/` next to the database for 400 days (about 195 MB), served to nobody, to be compared with the rain gauges ([ADR 0122](docs/decisions/0122-the-chance-of-rain-learned-on-six-models-in-shadow.md)). Needs the same two servers as the one above, the second with the rain of `ecmwf_aifs025_single` and `cmc_gem_gdps_15km` too (without them it works on the four others): 24 requests a day to the first and 120 to the second when every model answers, none to the public API. |
| `VIGIE_TEMPERATURE_MEAN` | `0` | `1` makes the temperature in two and three days in France, from October to April, the mean of four models ([ADR 0129](docs/decisions/0129-the-temperature-in-two-and-three-days-told-by-four-models.md)). Needs `VIGIE_METEO_GATEWAY_URL` and an Open-Meteo of your own (`VIGIE_OPEN_METEO_FORECAST_URL`) that has `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu`: one request more by place and by hour, none to the public API. When one of the four is missing, the temperature is served as before. |
| `VIGIE_TEMPERATURE_MEAN_SHADOW` | `0` | `1` works out, four times a day, the temperature of each hour of the next five days at the same 279 stations as the mean of seven models brought to the height of the station, **in shadow**: stored with what each model said, its age and what Vigie serves in `temperature-mean-shadow/` next to the database for 500 days (about 780 MB), served to nobody, to be compared with the thermometers ([ADR 0124](docs/decisions/0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md)). Needs the same two servers, the first with the temperature of `ukmo_global_deterministic_10km` too, the second with that of `ecmwf_aifs025_single` and `cmc_gem_gdps_15km` (without them, the mean is the one of the four others and stops on the fourth day): 48 requests a day to the first and 144 to the second when every model answers, none to the public API. |
| `VIGIE_TEMPERATURE_MEAN_MODELS` | the seven of the ADR | The models of that mean, by their Open-Meteo names separated by commas, four at least. `meteofrance_seamless` and `ukmo_global_deterministic_10km` are read from the gateway. |
| `VIGIE_NEAR_STATIONS_SHADOW` | `0` | `1` works out, eight times a day, the temperature of each of the next 24 hours at 150 public stations of metropolitan France, corrected by the recent error of the forecast at the stations around, **in shadow**: stored with what Vigie serves and what was measured in `near-stations-shadow/` next to the database for 400 days (about 290 MB), served to nobody ([ADR 0126](docs/decisions/0126-the-temperature-corrected-by-the-stations-around-in-shadow.md)). Needs the vigie-meteo gateway and the key of Météo-France's stations: 168 requests a day to the first and 24 to the second, none to Open-Meteo's public API. The corrections come after a week. |
| `VIGIE_CLOUD_IMAGE` | `0` | `1` takes the clouds of now in metropolitan France from the image of Meteosat, faded into the forecast over four hours ([ADR 0134](docs/decisions/0134-the-clouds-of-now-seen-by-meteosat.md)). One image is read every 15 minutes for everyone (96 requests a day to EUMETSAT, about 1 MB). Needs the vigie-meteo gateway (its radar tells where it is dry) and the key of Météo-France's stations (they tell where there is mist). By night it adds clouds but does not clear a sky the forecast says overcast. When the image is missing or more than 50 minutes old, the answers are as before. |
| `VIGIE_CLOUD_IMAGE_SHADOW` | `0` | `1` reads the same image and stores, each hour, at 117 stations that measure the cloud cover, what is served and what the image would change, **in shadow**: `cloud-image-shadow/` next to the database for 400 days (about 40 MB), served to nobody. Same needs, and 72 requests a day more to the gateway. The two can be on together: one image is read. |
| `VIGIE_PREALERT_TR` | `0` | `1` runs the **unofficial pre-alert pilot for Turkey** ([ADR 0011](docs/decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) and its amendment): each new ECMWF open data run (2 a day, 144 requests to ECMWF's mirror on AWS, about 110 MB) is turned into a level per province, stored in the database, and answered by the **experimental** route `GET /v1/experimental/prealert?lat=&lon=` (a test for testers, **not an official warning**; 404 when off). Off, nothing is downloaded. Needs the optional `eccodes` (in the Docker image; `pip install .[prealert]` otherwise). |
| `VIGIE_FIRMS_REFRESH_MINUTES` | `60` | How long a reading of the fires is kept before the next check, 10 to 360. FIRMS writes its files once an hour, so 30 minutes cost more requests (134 a day against 86) and no more bytes (`docs/data-sources.md`). Once the start-up reading is done, nobody asking costs nothing. |
| `VIGIE_CANDHIS_API_KEY` | _(unset)_ | The access key of the CANDHIS API (Cerema), asked by e-mail to the Candhis team: it makes `GET /v1/surf/spots/{id}/buoy` answer the latest record of the nearest wave buoy (three requests an hour at most, whatever the number of clients; the key goes in a header, never in a URL, and is never shown). Without it that route says `not_configured` and `GET /v1/health` lists the source in `disabled_sources`. A value that is not shaped as a key (8-4-4-4-12 hexadecimal digits) is not used. |
| `VIGIE_KNMI_API_KEY` | _(unset)_ | A key of the Open Data API of the KNMI Data Platform (a registered key, asked on developer.dataplatform.knmi.nl): the warnings of the Netherlands then come from KNMI itself (its public weather warnings, with polygons), MeteoAlarm standing in when KNMI gives no answer (six requests an hour at most, and only while the Netherlands are asked for), and `GET /v1/stations/wind` reads the 10-minute wind of the Dutch stations (`knmi_stations`, ADR 0065; three requests every 10 minutes, whatever the number of clients). The key goes in a header to the API only, never in a URL, and is never shown. Without it MeteoAlarm answers for the Netherlands, the Dutch stations are off, and `GET /v1/health` lists both sources in `disabled_sources`. |
| `VIGIE_METEO_GATEWAY_URL` | _(unset)_ | The address of a self-hosted [vigie-meteo](https://github.com/Axellum/vigie-meteo) gateway (`http://host:port`). In France it gives the rain of the next hour from Météo-France PIAF, in 5-minute steps (`rain_nowcast.rate_5m_mm_h`, the frame's `RAIN5M`), instead of Open-Meteo's 15-minute steps; when the gateway has no full hour for a point, Open-Meteo's rain stays. With it, a point in France also gets its current conditions, its 15-minute rain and its first four days from the Météo-France models AROME and ARPEGE through the same gateway (`VIGIE_METEO_GATEWAY_WEATHER`), the pressure and the weather code coming from ARPEGE, the radar mosaics of Météo-France as tiles (`GET /v1/radar/france`, and `antilles`, `reunion`, `new-caledonia`), and the next hours (hail, gusts, reduced visibility, type of precipitation, `short_term` of `GET /v1/point`) from the AROME-PI model. It also gives the probabilities of rain, snow, gusts, hail and storm of the next hours and days (`probabilities` of `GET /v1/point`) from the PE-AROME and PE-ARPEGE ensembles. Without it `GET /v1/health` lists the sources in `disabled_sources`. A value that is not an http(s) address is not used. |
| `VIGIE_METEO_GATEWAY_WEATHER` | `1` | `0`, `false`, `no` or `off` keeps the current conditions and the days of France on Open-Meteo's public API even with `VIGIE_METEO_GATEWAY_URL` set (the PIAF rain stays). Open-Meteo's public API also stays the source of the rain probability, of the days after the fourth and of the hourly cloud cover in France, and the answer for any point outside metropolitan France and Corsica. |
| `VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES` | `1024` | Maximum number of cached `0.01°` gateway forecast entries (at least `2`; two entries per node, `now` and `daily`, so `1024` holds up to 512 fine nodes at once, isolated from the `0.05°` cell cache) for `GET /v1/point?forecast_grid=0.01` in metropolitan France and Corsica ([ADR 0098](docs/decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md)). |
| `VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR` | half the nodes the fine cache holds (`256`) | How many `0.01°` nodes the fine cache does not hold yet are read from the gateway over any hour (`0`: none). Past it, a new node is answered with the forecast of its `0.05°` cell, without an error, and `forecast_grid_deg` of the answer says `0.05`; a node already held is still refreshed at its node ([ADR 0098](docs/decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md), amendment of 2026-12-19). |
| `VIGIE_METEO_GATEWAY_OVERSEAS` | `1` | `0`, `false`, `no` or `off` keeps the weather of the overseas territories (Guadeloupe, Martinique, Saint-Martin, Saint-Barthélemy, French Guiana, La Réunion, Mayotte, New Caledonia, the Society, western Tuamotu and Austral islands) on Open-Meteo's public API even with `VIGIE_METEO_GATEWAY_URL` set. Otherwise the current conditions and the complete local days of such a point come from Météo-France's AROME Outre-mer model through the gateway (`weather_provider` says so); the rain probability, the UV maximum, the other days and the hourly cloud cover stay Open-Meteo's. See ADR 0033. In Martinique and Guadeloupe it also switches off the rain of the next half hour (`rain_nowcast` with `horizon_minutes` 30: Météo-France's radar mosaic extended 30 minutes by the gateway, ADR 0050). |
| `VIGIE_METEOFRANCE_UV_API_KEY` | _(unset; falls back to `VIGIE_METEOFRANCE_API_KEY`)_ | Optional. The API key of `portail-api.meteofrance.fr` for `PaquetENVIRONNEMENT` (PHEALTH model): the UV index of France comes from Météo-France (maximum of today and tomorrow; the index of the current hour is calculated by Vigie from it and the height of the Sun) instead of Open-Meteo. Three requests an hour. Without it `GET /v1/health` lists `meteofrance_uv` in `disabled_sources`. |
| `VIGIE_METEOFRANCE_API_KEY` | _(unset)_ | Optional. The API key of `portail-api.meteofrance.fr` (`DPVigilance/v1`, Licence Ouverte 2.0): when set, France's official warnings (`GET /v1/vigilances?country=FR` and position queries in France) are read directly from Météo-France (`/cartevigilance/encours` and `/textesvigilance/encours`, with sub-daily time slots and coastal `Vagues-submersion` domains) instead of MeteoAlarm, and MeteoAlarm stands in automatically if Météo-France gives no answer. Sent in the `apikey` header, never in a URL, and redacted in errors and logs. Without it, France continues to use MeteoAlarm + Vigicrues. |
| `VIGIE_METEOFRANCE_VIGILANCE_OVERSEAS` | `1` | Optional. With `VIGIE_METEOFRANCE_API_KEY`, the official warnings of the overseas territories (Guadeloupe, Martinique, Guyane, La Réunion, Mayotte, Saint-Martin, Saint-Barthélemy, Saint-Pierre-et-Miquelon, French Polynesia, New Caledonia) are read from the overseas entry points of `DPVigilance/v1`, three requests at most every 5 minutes (ADR 0036). `0`, `false`, `no` or `off` turns them off; `GET /v1/health` then lists `meteofrance_vigilance_overseas` in `disabled_sources`. |
| `VIGIE_METEOFRANCE_WIND_API_KEY` | _(unset; falls back to `VIGIE_METEOFRANCE_API_KEY`)_ | Optional. The API key of `portail-api.meteofrance.fr` for the AROME and ARPEGE WCS (Licence Ouverte 2.0): the forecast wind of the map, `GET /v1/wind/field` (a new run is about 100 requests, spaced out: ADR 0062). |
| `VIGIE_WIND_FIELD` | `1` | `0`, `false`, `no` or `off` turns `GET /v1/wind/field` off (`status` `not_configured`, no request to the portal). |
| `VIGIE_METEOFRANCE_RAIN_API_KEY` | _(unset; falls back to `VIGIE_METEOFRANCE_API_KEY`)_ | Optional. The API key of `portail-api.meteofrance.fr` for the AROME and ARPEGE WCS (`_PT1H`, Licence Ouverte 2.0): forecast precipitation overlays for the map, `GET /v1/rain/field` (a new run is 48 requests for AROME and 30 for ARPEGE, spaced out: ADR 0062). |
| `VIGIE_RAIN_FIELD` | `1` | `0`, `false`, `no` or `off` turns `GET /v1/rain/field` off (`status` `not_configured`, no request to the portal), the quarter-hour rain (`nowcast`) with it. |
| `VIGIE_RAIN_NOWCAST` | `1` | `0`, `false`, `no` or `off` turns only the rain every 15 minutes (`nowcast` of `GET /v1/rain/field`, AROME-PI) off; it uses `VIGIE_METEOFRANCE_RAIN_API_KEY`, else `VIGIE_METEOFRANCE_API_KEY`. With `VIGIE_METEO_GATEWAY_URL` its steps are read from the gateway's grid (`GET /v1/shortterm/grid`, no request to the portal), else, or when the gateway cannot give them, from the portal (about 22 requests an hour). |
| `VIGIE_METEOFRANCE_CLOUD_API_KEY` | _(unset; falls back to `VIGIE_METEOFRANCE_API_KEY`)_ | Optional. The API key of `portail-api.meteofrance.fr` for the AROME WCS (Licence Ouverte 2.0): the forecast cloud cover of the map, `GET /v1/cloud/field` (a new run is 147 requests, spaced out: ADR 0062). |
| `VIGIE_CLOUD_FIELD` | `1` | `0`, `false`, `no` or `off` turns `GET /v1/cloud/field` off (`status` `not_configured`, no request to the portal). |
| `VIGIE_AROME_OPEN_DATA` | `1` | `0`, `false`, `no` or `off` turns off the second way of the wind, rain and cloud maps: when a request to the portal fails, the France grid (AROME) is read from Météo-France's AROME packages on data.gouv.fr for 10 minutes (no key; ADR 0070). |
| `VIGIE_STORMS` | `1` | `0`, `false`, `no` or `off` turns off the lightning forecast of AROME (`storms` of `GET /v1/point` stays null, no request to the portal; ADR 0055). It needs `VIGIE_METEOFRANCE_API_KEY`. |
| `VIGIE_MAP_IMAGES_DIR` | `map-images` beside `VIGIE_DB_PATH` when it is set (`/data/map-images` in the Docker image), else none | The folder where the images of `GET /v1/wind/field` and `GET /v1/rain/field` are kept, read back at the start so that a restart does not make them again and their addresses stay valid (images of the last 6 hours, a few MB). `0`, `false`, `no` or `off` keeps them in memory only. With the scheduler on (`VIGIE_SCHEDULER`), the images of the next hour are also made 5 minutes before the half past, for a map a visitor asked for within the last day. |
| `VIGIE_KEPT_ANSWERS` | `1` | The last answer of 22 warning, avalanche, storm and bulletin sources with no second provider (Météo-France vigilance and its overseas feeds, Vigicrues, the avalanche bulletins, MeteoAlarm and the national warning services, the NHC, the JTWC, the tsunami centres, GDACS, Atmo pollens, Madininair, the ASNR notices) is kept in the table `collector_kept` of `VIGIE_DB_PATH` and read back only when the source fails with nothing in memory, after a restart: it is served `stale`, with the age of its read, up to 6 hours (36 hours for the avalanche bulletins, 48 hours for the pollens and the sargassum, 7 days for the ASNR notices). Never a key that names a position; at most 2 MB a row and 64 MB in all ([ADR 0099](docs/decisions/0099-last-answers-of-sources-kept-for-a-restart.md)). `0`, `false`, `no` or `off` keeps them in memory only. |
| `VIGIE_OBSERVED_RAIN` | `1` | Optional, keyless. `0`, `false`, `no` or `off` turns `GET /v1/rain/observed` (NASA GIBS GPM IMERG 30-minute observed satellite precipitation tiles, ADR 0043) off (`status` `disabled`, no request to NASA GIBS). |
| `VIGIE_METEOFRANCE_OBS_API_KEY` | _(unset; falls back to `VIGIE_METEOFRANCE_API_KEY`)_ | Optional. The API key of `portail-api.meteofrance.fr` (`DPPaquetObs/v2`, Licence Ouverte 2.0): when set (or when `VIGIE_METEOFRANCE_API_KEY` is subscribed to `DPPaquetObs`), `GET /v1/surf/spots/{id}/station` answers the latest 6-minute observation of the nearest coastal ground station, `GET /v1/stations/wind` the wind of every station of a box, and `measured_fog` of `GET /v1/point` the fog a near station measures in France (`/paquet/stations/infrahoraire-6m`, at most one request every 6 minutes for all clients). Without it, those routes answer `not_configured` and `GET /v1/health` lists `meteofrance_obs` in `disabled_sources`. |
| `VIGIE_SEA_LEVEL_NETWORKS` | `all` | The networks of other countries' tide gauges that `GET /v1/stations/sea-level` reads (ADR 0072): `all` (or unset), `none`, or a comma-separated list of their ids (`dmi_sea_level`, `fmi_sea_level`, `kartverket_sea_level`, `coops_sea_level`). A network left out is listed in `disabled_sources` of `/v1/health`. |
| `VIGIE_STATION_NETWORKS` | `all` | The networks of other countries' ground stations that `GET /v1/stations/wind` reads (ADR 0065): `all` (or unset), `none`, or a comma-separated list of their ids (`meteoswiss_smn`, `dwd_stations`, `geosphere_tawes`, `dmi_stations`, `fmi_stations`, `eccc_swob`, `knmi_stations`). No key; each network is asked only when the route is, once per publication for every client. A network left out is listed in `disabled_sources` of `GET /v1/health`. |
| `VIGIE_OPEN_METEO_FORECAST_URL` | `https://api.open-meteo.com/v1/forecast` | Optional. Base URL of the Open-Meteo forecast endpoint (for example a self-hosted Open-Meteo instance). Used by both the weather collector and the surf wind collector. |
| `VIGIE_OPEN_METEO_MARINE_URL` | `https://marine-api.open-meteo.com/v1/marine` | Optional. Base URL of the Open-Meteo Marine endpoint (for example a self-hosted Open-Meteo instance). Used by both the marine collector and the surf swell collector. |
| `VIGIE_OPEN_METEO_AIR_QUALITY_URL` | `https://air-quality-api.open-meteo.com/v1/air-quality` | Optional. Base URL of the Open-Meteo Air Quality endpoint (for example a self-hosted Open-Meteo instance). Used by the air quality collector. |
| `VIGIE_OPEN_METEO_PUBLIC_FALLBACK` | `1` | When one of the three Open-Meteo URLs above points to a self-hosted instance, the request goes there first, outside the public quota, and to the public API when the instance answers an error or has no value for the place, or does not answer in time and no answer to the same request is held (one that expired less than 30 minutes ago is served instead, stale) (ADR 0039 and its amendment). `0` turns that public fallback off while still serving a kept answer within the 30-minute grace when the instance is slow or unreachable. |
| `VIGIE_OPEN_METEO_LOCAL_CONCURRENCY` | `6` | Maximum number of concurrent in-flight requests per self-hosted Open-Meteo host (`scheme://netloc`), shared across the weather, marine, surf and air quality collectors so bursts after a large model refresh do not saturate the instance's disk. `0` disables the cap. |

No API key is needed by any provider but CANDHIS (`VIGIE_CANDHIS_API_KEY`), KNMI's stations and its optional warnings (`VIGIE_KNMI_API_KEY`) and the optional direct Météo-France vigilance collector (`VIGIE_METEOFRANCE_API_KEY`; NASA FIRMS also accepts an optional one: `VIGIE_FIRMS_MAP_KEY`). A grid value outside 0.0001 to 10 degrees is ignored (the
default is used). Only the request sent to the provider and the cache key use the snapped point: the
response still reports the exact position of the client, and the distances to the hazards use it.

### Calls to the providers

The calls to the providers should not grow with the number of clients: they depend on the number of
distinct 5 km cells asked for and on how fast each source really changes (grids, one cache entry per
cell, one request for simultaneous callers, TTLs from each source's rhythm, a call budget; see
[`docs/architecture.md`](docs/architecture.md) and [`docs/data-sources.md`](docs/data-sources.md)).
`tests/test_call_sobriety.py` plays a simulated day with the scheduler on and its 5 default zones,
and 1,000 clients on 50 points (20 each, polling every 30 minutes, 10 points are harbours that also ask
for the marine conditions; no two points share a cell, so the grids do not help), against a simulated
upstream, and counts the requests each source receives:

| Source | Calls a day, before | after |
| --- | ---: | ---: |
| Open-Meteo forecast | 17,212 | 6,167 |
| Open-Meteo air quality | 7,182 | 1,320 |
| Open-Meteo river discharge | 6,122 | 200 |
| Open-Meteo marine | 2,216 | 240 |
| **Open-Meteo, weighted** (the free quota is 10,000 a day) | **46,502** | **8,412** |
| USGS earthquakes, EMSC | 1,980 each | 1,393 each |
| EMSC felt earthquakes around the Mediterranean (ADR 0076; new, so no "before") | none | 286 (795 kB) |
| NOAA NWS alerts | 1,069 | 705 |
| GDACS | 676 | 474 |
| RainViewer | 662 | 144 |
| NOAA SWPC | 403 | 286 |
| tsunami.gov (list of bulletins, conditional) | n/a | 1,393 (330 kB) |
| NOAA National Hurricane Center (active storms, conditional) | n/a | 286 (140 kB) |
| USGS volcanoes | 212 | 144 |
| MeteoAlarm feeds (France and Iceland: the countries of two of the five zones) | n/a | 640 |
| MeteoAlarm CAP documents | n/a | 0 |
| Vigicrues (Paris is in France): reads of the flow, 2.2 MB each, only when a publication changed it (was 138, 310 MB, while a section is orange; 46, 103 MB, on a calm day) | n/a | 4 (9.1 MB) |
| Vigicrues: looks at the publication image, about 330 bytes each (a section orange: every 5 minutes; calm: 15) | n/a | 240 (88 on a calm day) |
| DWD, ECCC, MetService (no zone in Germany, Canada or New Zealand) | n/a | 0 |

"Before" is `main` at commit 1864e25 (same simulation, measured once); "after" is this code. The
heaviest Open-Meteo hour weighs 2,305 before and 412 after (quota 5,000), the heaviest minute 497
and 231 (quota 600). With clients polling every 15 minutes instead, before becomes 54,766 and after
8,667: the load of the clients hardly changes the "after". The 55 distinct cells of this scenario use
84 % of the free quota; beyond that the budget stops the requests and serves the cache, flagged stale.
Play it yourself: `python -m tests.simulation` (about 20 seconds).

The official warnings add one MeteoAlarm feed per needed country, 320 requests a day when the scheduler keeps it
fresh (a 180 s cache, asked again at the next 90 s cycle), and nothing for the NWS: its answer is the hazards' own,
which the same simulated day confirms (705 calls with or without the warnings).
`tests/test_vigilance_sobriety.py` plays 500 clients on 50 positions of four countries for 6 hours: 6,000 answers cost
320 feed requests (80 per country) and 4 CAP documents.

A zone, a followed point or a client in **Germany** costs the DWD 480 requests a day (479 of them `304`, a few
hundred bytes) and no longer the German MeteoAlarm feed (320 a day); in **Canada** ECCC 240 (31 KB each with
gzip); in **New Zealand** MetService 240 (239 `304`). However many people read the warnings, a source is asked at
most once per cache lifetime (720, 288, 288 and 288 a day for DWD, ECCC, MetService and Vigicrues, whose requests are
330-byte looks at an image). `tests/test_national_sobriety.py` plays these days.

**Vigicrues** is the heavy one: its flow weighs 2.2 MB, is not compressed, has no validator, ignores `Range` and takes
no filter, and no lighter endpoint carries the level. So the collector asks (`HEAD`) the national map image that the
same publication regenerates, every 15 minutes (5 while a section is orange or red), and reads the flow only when the
image changed, and at the latest after 12 hours. On the simulated day of the five default zones that is 4 reads and
9.1 MB (9.0 MB on a calm day; 6.8 MB a day once started: the two publications, at 10 a.m. and 4 p.m., and one safety
read) against 138 reads and 310 MB (46 and 103 MB calm) before. A flood published at 4 p.m. is served at the next
look: 16.5 minutes later at most when calm, 6 in a flood (`test_a_flood_published_in_the_afternoon_is_served_within_one_look_and_nothing_is_lost`).
[`docs/data-sources.md`](docs/data-sources.md) has the measures.

### Run on Windows (a PC that serves the display)

The display fetches `http://<PC address>:8080/v1/embedded/frame`. Give the PC a fixed address in the
router so this URL does not change. Below, `<repository folder>` is the folder where you cloned this
repository.

1. **Start the API**, from any folder, in a normal (not administrator) PowerShell:

   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File <repository folder>\scripts\run.ps1
   ```

   The script creates `.venv` in the repository on the first run, installs `requirements.txt`
   (again only when the file changes) and starts `uvicorn app.main:app --host 0.0.0.0 --port 8080 --no-access-log --log-level warning`.
   Options: `-Port`, `-BindAddress`, `-LogFile <file>`, `-NoInstall`. Stop it with Ctrl+C.

2. **Allow the display to reach it.** Windows Firewall blocks inbound connections by default. Run
   this one line **once, in PowerShell opened as administrator** (it opens TCP 8080 on the
   Private network profile, for the local subnet only):

   ```
   New-NetFirewallRule -DisplayName "Vigie API 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private -RemoteAddress LocalSubnet
   ```

   The home network must be set as *Private* in Windows (Settings, Network and Internet). To
   remove the rule later: `Remove-NetFirewallRule -DisplayName "Vigie API 8080"`.

3. **Check from another device** on the same network:

   ```
   Invoke-WebRequest http://<PC address>:8080/v1/health -UseBasicParsing
   ```

4. **Start it at logon** with Task Scheduler (nothing is created by the repository). Task
   Scheduler, *Create Task...* (not *Basic Task*):

   - *General*: name `Vigie API`; "Run only when user is logged on".
   - *Triggers*: New, "At log on", specific user: you.
   - *Actions*: New, "Start a program". Program: `powershell.exe`. Arguments:
     `-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "<repository folder>\scripts\run.ps1" -LogFile "<repository folder>\logs\vigie-api.log"`.
     Start in: `<repository folder>`.
   - *Settings*: "If the task fails, restart every" 1 minute, 3 attempts; untick "Stop the task if
     it runs longer than". If the repository folder is on another drive, that drive must be available
     at logon. If the repository folder is renamed or moved, update the paths above. The server output
     goes to `logs\vigie-api.log` (git-ignored); stop the server by ending the task in Task Scheduler.

## Develop

```
python -m pytest              # no test touches the network
python -m ruff check .        # lint
python tools/capture_frame.py frame.txt     # write a REAL frame (uses the live providers)
python tools/fake_instance.py               # a fake instance whose warnings you choose (to try the Home Assistant integration)
python tools/check_live_feeds.py            # ask each real provider once, check the parsers still read it
python tools/build_geometries.py            # rebuild app/data (borders and NUTS shapes) from Natural Earth and Wikidata
```

`tools/capture_frame.py` starts the application in-process, fetches
`/v1/embedded/frame?device_type=waveshare-7b` from the real providers and writes it to the given
file. It is used to produce the test fixture of the display repository.

CI (`.github/workflows/`):

- `ci.yml`, on `main` and on every pull request that is ready: ruff and pytest on Python 3.12 and 3.13, and a
  job that builds the Docker image, runs it and asks `/v1/health` and `/v1/embedded/frame`. A draft runs ruff and
  pytest on Python 3.13 only; on `main`, a newer commit replaces the run that waits, never the one in progress.
- `secret-scan.yml`: gitleaks over the whole git history, on every pull request and push to `main`.
- `live-feeds.yml`: every Monday and on demand, never in a pull request, `tools/check_live_feeds.py` asks
  each real provider once (MeteoAlarm, the NWS warnings, the DWD, ECCC, MetService, Vigicrues, the NHC, the JTWC and the tsunami centres included). A red run means a provider changed its
  format, removed an endpoint, or sent a level or phenomenon word the tables do not know.
- `home-assistant.yml`: the Home Assistant integration (`custom_components/vigie`), only when it changes, and weekly:
  its tests (`tests_ha/`, in an environment of their own: Python 3.14 and the Home Assistant release they pin), hassfest
  and the HACS validation.
- `publish-image.yml`: pushes the Docker image to `ghcr.io/axellum/vigie-api` when a `v*` tag is pushed.

## Data sources

| Domain | Source |
| --- | --- |
| Earthquakes | USGS, EMSC / SeismicPortal, GDACS |
| Disasters | GDACS, NOAA NWS, USGS Volcano Hazards Program, NOAA National Hurricane Center (tropical cyclones), NOAA U.S. Tsunami Warning Centers (tsunami messages) |
| Official weather warnings | MeteoAlarm (EUMETNET, 39 European countries), Deutscher Wetterdienst (Germany), Environment and Climate Change Canada, MetService (New Zealand), NOAA NWS (United States), Vigicrues (river floods of France), the national services of the WMO Severe Weather Information Centre registry (7 read by default: Algeria, Argentina, Barbados, Jamaica, Mexico, the Philippines, Spain) |
| Active faults (`near_places`) | GEM Global Active Faults Database, the traces that have a name (CC BY-SA 4.0, bundled) |
| Space weather | NOAA SWPC |
| Weather | Open-Meteo (primary), MET Norway (fallback), RainViewer (radar) |
| Marine, river discharge, air quality | Open-Meteo Marine, Flood (GloFAS), Air Quality (CAMS) |
| Tides (computed) | FES2022b ocean tide model (CNES, LEGOS, NOVELTIS, CLS, distributed by AVISO+, AVISO License Agreement, adapted and bundled) and REFMAR harmonic constants (SHOM); measured against REFMAR and NOAA CO-OPS |

Licence, terms, credit, quota and clauses of each source, and what is not verified: [`SOURCES.md`](SOURCES.md).
How each one is cached and what it costs in calls: [`docs/data-sources.md`](docs/data-sources.md).

<!-- ha-marketplace:exclude-end -->

## Licence, data and credits

The code is free software under the [GNU Affero General Public License, version 3 or later](LICENSE), **except the Home
Assistant integration and its card** ([`custom_components/vigie/`](custom_components/vigie)), which stay under the
[MIT licence](custom_components/vigie/LICENSE) (MapLibre, which the card carries, keeps its own, BSD). In short (the text of the licence is what counts):

- use it, change it and run it for yourself as you like;
- if you pass it on, or let others use a version you changed over a network, offer them its source under the same licence;
- what was published under the MIT licence before this change stays under it;
- the licence gives no right to use the name Vigie or its logo as your own brand: please give a changed version another name.

Copyright © 2026 Axel Duviella. <!-- vie-privee-ok -->

**The data is not covered by it**: it belongs to each
provider and stays under that provider's own terms. [`SOURCES.md`](SOURCES.md) lists, for each source,
the licence, the terms, the credit it asks for, its quota, and what could not be verified.

- Every block of data in the JSON responses carries an `attribution` field with the credit its source
  asks for (the compact frame has no such field). The texts are declared in
  [`app/attribution.py`](app/attribution.py).
<!-- ha-marketplace:exclude-start -->
- Whether each source's terms allow **commercial use** (for the paid app to come: the website and this API stay
  free) is declared once in [`app/commercial.py`](app/commercial.py) and listed in
  [`SOURCES.md`](SOURCES.md#commercial-use-for-the-paid-app-to-come): allowed, forbidden or not verified. A new source
  cannot be added without its line (a test fails).
- **Open-Meteo's free API may only be used for non-commercial purposes**
  ([terms](https://open-meteo.com/en/terms)), within 10,000 calls a day, with a link to Open-Meteo wherever
  its data is shown. This project is personal and non-commercial. **Do not use it commercially without
  a paid Open-Meteo plan**, and check the terms of the other providers.
- RainViewer's free API is for personal and educational use only. Turn it off on an instance that relays
  its data to others (`VIGIE_ENABLE_RAINVIEWER=0`; the Docker image does).
- MetService (New Zealand) publishes its warnings as CC BY 4.0 under a Code of Practice, but the website terms it points
  to allow personal use only and forbid resupply. Fine for one home; ask MetService before relaying its warnings to
  other people, or turn it off on an instance that serves them (`VIGIE_ENABLE_METSERVICE=0`; on by default, the Docker
  image keeps it on) ([`SOURCES.md`](SOURCES.md)).
- The file of named active faults (`app/data/gem-active-faults.geojson.gz`, used for `near_places`) is **CC BY-SA 4.0**
  (GEM Global Active Faults Database, Styron and Pagani 2020), not the licence of the code: share-alike, with its notice beside it
  ([`app/data/README.md`](app/data/README.md), [`SOURCES.md`](SOURCES.md)).
- The national services of the WMO registry (`VIGIE_WMO_SOURCES`): the terms of each issuer count, and most were not found or
  restrict copying. The default reads only the 7 whose own terms were read and allow relaying them; `all` is for an instance
  that only its owner uses. Hong Kong and China are never read ([`SOURCES.md`](SOURCES.md)).

## Documentation

- [`SOURCES.md`](SOURCES.md): the sources, their licences, credits and quotas.
- [`docs/architecture.md`](docs/architecture.md): components, data flow, limits.
- [`docs/embedded-frame.md`](docs/embedded-frame.md): the frame contract (single source of truth).
- [`docs/data-sources.md`](docs/data-sources.md): how each source is used, cache and call volume.
- [`docs/install-home-assistant.md`](docs/install-home-assistant.md): install the Home Assistant integration, step by step.
- [`docs/home-assistant.md`](docs/home-assistant.md): the Home Assistant integration in full.
- [`docs/decisions/`](docs/decisions): architecture decision records.
- [`CHANGELOG.md`](CHANGELOG.md), [`AGENTS.md`](AGENTS.md) (guide for AI coding agents).
<!-- ha-marketplace:exclude-end -->
