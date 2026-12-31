# Run your own Vigie API

*[Lire cette page en français](run.fr.md)*

The setup of an instance of your own: Docker, Python, every setting, and the calls it makes to the providers. The routes and the answers are in [The Vigie API](api.md). **You do not need any of this for Home Assistant**: the public instance is enough.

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
| `VIGIE_TIDE_CORRECTION` | `off` | `on` makes `GET /v1/tides` correct the modelled tide with the nearest REFMAR tide gauge unless a request says `correct=false` (by default only `correct=true` does, and REFMAR is asked only then). See [ADR 0017](decisions/0017-tide-corrected-by-the-nearest-gauge.md). |
| `VIGIE_SURF_CORRECTION` | `off` | `on` makes `GET /v1/surf/spots/{id}` multiply the height of the whole sea by the factor found against a wave buoy, at the eight spots that have one, unless a request says `correct=false` (by default only `correct=true` does). This route only: the overview and the activity verdicts never use it. See [ADR 0023](decisions/0023-sea-height-corrected-at-eight-spots-only-if-asked.md). |
| `VIGIE_ENABLE_SIMULATION` | `0` | `1` enables `POST /v1/simulate` (and the dashboard buttons). The route has no authentication and writes the simulated alerts into the hazard history: enable it only on an instance that trusted clients alone can reach. |
| `VIGIE_ENABLE_WATCHED_POINTS_WRITE` | `0` | `1` enables `POST` and `DELETE` of `/v1/watched-points` (403 otherwise; the reads always work). The routes have no authentication and a watched point is personal: enable it only on an instance that trusted clients alone can reach, and block the two routes in the reverse proxy of a public instance. |
| `VIGIE_CLIENT_COUNT` | `0` | `1` counts, each day, how many different clients read `/v1` (not `/v1/health`), under the first word of their `User-Agent` (`HomeAssistant`, `okhttp`...). The addresses live in memory only, under a key drawn for the day and forgotten at midnight; the database gets a count per day and family (table `client_usage`), no address, no header, no path. Read it with `python -m app.client_usage` (in the container: `podman exec vigie-api python -m app.client_usage`). A count of addresses is an order of magnitude, not a number of people ([ADR 0085](decisions/0085-anonymous-count-of-the-clients-by-day.md)). It reads the address in `X-Forwarded-For`: turn it on only behind a proxy that sets it. |
| `VIGIE_STREAM_MAX_CONNECTIONS` | `500` | The most connections to `WS /v1/stream` open at once on the instance; the next one is answered 503 with `Retry-After`. `0` gives the default: the stream always has a bound. |
| `VIGIE_ADMIN_TOKEN` | none | When set, every request that is not a read (`POST`, `PUT`, `PATCH`, `DELETE`) must carry `Authorization: Bearer <token>`, else the answer is 401; the reads never need it. Unset or blank: nothing changes (the network is trusted). It stacks with the two switches above: a disabled route stays 403. Compared in constant time; it appears in no log and no answer (`GET /v1/health` only says `admin_token_set`). A shared secret in a header: put TLS in front of any instance that is not on a trusted network. |
| `VIGIE_ENABLE_RAINVIEWER` | `1`; `0` in the Docker image | `0` stops asking RainViewer (the radar fields of `/v1/point` stay unknown). Its free API is for personal and educational use: set `0` on an instance that serves other people. |
| `VIGIE_ENABLE_EMSC_REGIONAL` | `1` | `0` stops the second EMSC request, the earthquakes of magnitude 3 and above of the last 24 hours around the Mediterranean (latitude 27 to 52, longitude -12 to 46; [ADR 0076](decisions/0076-felt-earthquakes-around-the-mediterranean.md)): the map, the lists and `GET /v1/earthquakes?min_magnitude=3` then show the earthquakes of 4.5 and above only. At most 288 requests and about 0.8 MB a day. |
| `VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE` | `3.0` | The smallest magnitude of that request, from `2.0` to `4.5` (another value is ignored). A lower floor lists more events: the request keeps the newest 200. |
| `VIGIE_ENABLE_METSERVICE` | `1` (also in the Docker image) | `0` stops asking MetService (New Zealand): a position there then gets no source, and the answer says it is turned off. Its feed says CC BY 4.0 but the website terms it points to allow personal use only and forbid resupply, and which one governs is not verified: set `0` on an instance that serves other people unless MetService agrees. |
| `VIGIE_ENABLE_SMARTRAVELLER` | `0` (also in the Docker image) | `1` asks Smartraveller (Australia) again. Off by default since 2026-11-22: the protection of its server answers neither the TLS client of the image nor the addresses of hosting providers, so every read timed out or was refused. Off, Australia is listed with the reason it is not read (`ministries[].why_not_read` of `GET /v1/travel`) and the source appears in `disabled_sources` of `GET /v1/health`. |
| `VIGIE_WMO_SOURCES` | `verified` | Which national services of the WMO registry are read for the countries that have no source of their own: `verified` (only those whose own terms were read and allow relaying them), `all` (every service that is not excluded, for an instance only its owner uses) or `off`. An unknown value means `verified`. See ["More countries, through the WMO registry"](api.md#more-countries-through-the-wmo-registry). |
| `VIGIE_CONTACT` | none | E-mail address or URL added to the `User-Agent` sent to the providers. MET Norway and NOAA require an identifying contact: set it. |
| `VIGIE_CAP_SENDER` | `vigie-api` | `sender` of the CAP alerts. |
| `VIGIE_GRID_FORECAST_DEG` | `0.05` | Grid (degrees, about 5 km) the position is snapped to before the Open-Meteo forecast and MET Norway are asked. |
| `VIGIE_GRID_AIR_QUALITY_DEG` | `0.1` | Same, for Open-Meteo Air Quality (about 11 km). |
| `VIGIE_GRID_FLOOD_DEG` | `0.1` | Same, for Open-Meteo Flood (GloFAS). |
| `VIGIE_GRID_MARINE_DEG` | `0.1` | Same, for Open-Meteo Marine. |
| `VIGIE_GRID_RAIN_NOWCAST_DEG` | `0.01` | Same, for the Météo-France PIAF rain of the next hour read through the vigie-meteo gateway: about 1 km, the grid of PIAF, so that a shower smaller than the forecast grid is not missed. |
| `VIGIE_GRID_ELEVATION_M` | `50` | Elevation step (metres, 1 to 1000) to which `GET /v1/point?elevation=` is snapped before calling weather providers and building cache keys. |
| `VIGIE_EMMA_GEOMETRIES` | none | Path of a gzipped GeoJSON of MeteoAlarm `EMMA_ID` shapes that you built yourself (`python tools/build_geometries.py --emma`; by default `app/data/local/emma_id.geojson.gz` is read when it exists). It lets warnings that name only `EMMA_ID` codes be matched to a point. Not bundled: see [`SOURCES.md`](../SOURCES.md). |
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
| `VIGIE_RAIN_MODEL_SHADOW` | `0` | `1` works out, at each radar image, the rain at the ground and the chances of rain over 90 minutes at the public gauges of metropolitan France, **in shadow**: stored in `rain-shadow/` next to the database for 30 days, served to nobody, to be compared with what the gauges measured ([ADR 0113](decisions/0113-learned-rain-in-shadow.md)). Needs `VIGIE_METEO_GATEWAY_URL` (a vigie-meteo with `METEO_RAIN_MODEL_SHADOW=1`) and the key of the stations, whose package is then asked every 6 minutes all day. |
| `VIGIE_RAIN_ALOFT_SHADOW` | `0` | With the one above, `1` works out each image a second time with the terrain, the wind, the humidity and the clouds above (NOAA's GFS, about 300 MB a day), **in shadow** too: written in the same files, served to nobody ([ADR 0114](decisions/0114-terrain-and-air-above-in-the-learned-rain.md)). |
| `VIGIE_RAIN_FORECASTS_SHADOW` | `0` | With `VIGIE_RAIN_MODEL_SHADOW`, `1` works out the chances of the next 90 minutes again with what two models forecast, AROME-PI (from the same gateway) and the DWD's ICON-D2-RUC (about 150 MB a day), **in shadow** too: written in the same files, served to nobody ([ADR 0115](decisions/0115-two-rain-forecasts-in-the-learned-rain.md)). |
| `VIGIE_RAIN_TOGETHER_SHADOW` | `0` | With the three above, `1` works out the chances of rain once more, told at once of the terrain, of the air above, of the two forecasts and of whether the showers on their way grow or fade, **in shadow** too: written in the same files, served to nobody, without another request ([ADR 0117](decisions/0117-the-three-additions-at-once-in-the-learned-rain.md)). Needs a vigie-meteo whose file holds `change`. |
| `VIGIE_RAIN_SIX_HOURS_SHADOW` | `0` | With `VIGIE_RAIN_FORECASTS_SHADOW` and the forecast rain map (`VIGIE_METEOFRANCE_API_KEY`), `1` works out the chances of rain of five more windows, from 90 minutes to 6 hours, **in shadow** too: written in the same files, served to nobody. It reads the rest of the runs of AROME-PI and ICON-D2-RUC (about 250 MB more a day from the DWD) and some hours of AROME from Météo-France's portal (about 100 requests a day) ([ADR 0118](decisions/0118-the-learned-rain-up-to-six-hours.md)). |
| `VIGIE_LIGHTNING_SHADOW` | `0` | `1` reads, every five minutes, the lightning seen by Meteosat over France and around, from the DWD's public GeoServer, **in shadow**: stored in `lightning-shadow/` next to the database for 30 days, served to nobody, to learn how reliable and how late the source is ([ADR 0064](decisions/0064-lightning-seen-by-meteosat-read-in-shadow.md)). No key; 576 requests a day. With `VIGIE_LIGHTNING=1` too, the last hour is served (`GET /v1/lightning/recent`). |
| `VIGIE_LIGHTNING` | `0` | `1` serves the lightning of the last hour that `VIGIE_LIGHTNING_SHADOW=1` reads: `GET /v1/lightning/recent` ([ADR 0137](decisions/0137-the-lightning-of-the-last-hour-for-the-map.md)). No request more to the source; alone, it does nothing. Off, the route does not exist. |
| `VIGIE_DAILY_MINIMUM_SHADOW` | `0` | `1` works out, four times a day, the lowest temperature of each of the next three days at 279 public stations of metropolitan France, learned on what four models forecast, **in shadow**: stored in `daily-minimum-shadow/` next to the database for 120 days, served to nobody, to be compared with what the stations measured ([ADR 0116](decisions/0116-learned-daily-minimum-in-shadow.md)). Needs `VIGIE_METEO_GATEWAY_URL` and an Open-Meteo of your own (`VIGIE_OPEN_METEO_FORECAST_URL`) that has `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu`: 24 requests a day to each, none to the public API. |
| `VIGIE_RAIN_MEAN` | `0` | `1` lets several models tell the rain of tomorrow to the fifth day in France: their mean says whether it rains, the model served until then how much ([ADR 0125](decisions/0125-the-rain-of-the-next-days-told-by-several-models.md)). Needs `VIGIE_METEO_GATEWAY_URL` and an Open-Meteo of your own (`VIGIE_OPEN_METEO_FORECAST_URL`) that has `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu`: one request more by place and by hour, none to the public API. With one of the models missing the rest goes on up to the third day, but for ICON-EU tomorrow ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md)); without an answer, the rain is served as before. To be turned off by hand on 1 June: no summer has proved it. |
| `VIGIE_RAIN_MEAN_WEEK` | `0` | `1` goes on with the sixth to the eighth day, from October to April: the mean of ECMWF's IFS and AIFS says whether it rains from 8:00 to 20:00 ([ADR 0149](decisions/0149-the-sixth-to-the-eighth-day-told-by-two-models.md)). Only with `VIGIE_RAIN_MEAN=1`, whose request takes one model more (`ecmwf_aifs025_single`) and three days more: no request is added. To be judged on a winter before it is turned on. |
| `VIGIE_RAIN_MEAN_SHADOW` | `0` | `1` works out, four times a day, the rain of each three hours of the next five days at the same 279 stations, as the plain mean of several models, **in shadow**: stored with what each model said in `rain-mean-shadow/` next to the database for 400 days (about 65 MB), served to nobody, to be compared with the rain gauges ([ADR 0121](decisions/0121-the-mean-of-several-models-for-the-rain-in-shadow.md)). Needs the same two servers as the one above, the second with `ecmwf_ifs025`'s chance of rain too: 24 requests a day to the first, 48 to the second, none to the public API. |
| `VIGIE_RAIN_SIX_SHADOW` | `0` | `1` works out, four times a day, the chance of 0.2 mm and of 1 mm of rain in each three hours of the next five days at the same 279 stations, by a calculation learned on six models, **in shadow**: stored with what each model said and how old it was in `rain-six-shadow/` next to the database for 400 days (about 195 MB), served to nobody, to be compared with the rain gauges ([ADR 0122](decisions/0122-the-chance-of-rain-learned-on-six-models-in-shadow.md)). Needs the same two servers as the one above, the second with the rain of `ecmwf_aifs025_single` and `cmc_gem_gdps_15km` too (without them it works on the four others): 24 requests a day to the first and 120 to the second when every model answers, none to the public API. |
| `VIGIE_WIND_DIRECTION_MEAN` | `0` | `1` makes the direction of the wind of the next three days in France the mean of three models ([ADR 0133](decisions/0133-the-direction-of-the-wind-told-by-three-models.md)); the speed and the gusts stay Météo-France's. Needs `VIGIE_METEO_GATEWAY_URL` and an Open-Meteo of your own (`VIGIE_OPEN_METEO_FORECAST_URL`) that has the wind of `ecmwf_ifs` and `dwd_icon_eu`: one request more by place and by hour, none to the public API. With one of the two others missing the rest goes on ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md)); else the direction is served as before. |
| `VIGIE_GUST_MEAN` | `0` | `1` makes the gusts of the next two days in France come from three models ([ADR 0145](decisions/0145-the-gusts-of-the-next-two-days-told-by-three-models.md)). A strong gust that Météo-France's models announce is never lowered. Same needs and same single request as `VIGIE_WIND_DIRECTION_MEAN`, for the two together. With one of the two others missing the rest goes on ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md)); else the gusts are served as before. |
| `VIGIE_ICON_CERTAINTY_FILE` | none | On trial: the file of the program `sidecars/scenario_share`, run once a day beside the API. With it, `icon_certainty` says how far ECMWF's 51 scenarios agree with the icon of the fourth to the thirteenth day in France ([ADR 0151](decisions/0151-an-icon-says-when-the-scenarios-disagree.md)). No request of the API; past 36 hours without a new run, nothing is said. |
| `VIGIE_TEMPERATURE_MEAN` | `0` | `1` makes the temperature in two and three days in France, from October to April, the mean of four models ([ADR 0129](decisions/0129-the-temperature-in-two-and-three-days-told-by-four-models.md)). Needs `VIGIE_METEO_GATEWAY_URL` and an Open-Meteo of your own (`VIGIE_OPEN_METEO_FORECAST_URL`) that has `ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu` and, to stand in, `ecmwf_aifs025_single`: one request more by place and by hour, none to the public API. With a model missing the rest goes on ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md)); without Météo-France's, or with too few left, the temperature is served as before. |
| `VIGIE_TEMPERATURE_MEAN_LATER` | `0` | `1` goes on with the fourth and the fifth day, the mean of ECMWF's IFS and AIFS ([ADR 0146](decisions/0146-the-temperature-in-four-and-five-days-told-by-two-models.md)). Only with `VIGIE_TEMPERATURE_MEAN=1`, whose request takes one name more (`best_match`) and two days more: no request is added. A frost of the forecast served is never told warmer. |
| `VIGIE_TEMPERATURE_MEAN_WEEK` | `0` | `1` goes on with the sixth to the eighth day, by the same two models and with the same guard ([ADR 0149](decisions/0149-the-sixth-to-the-eighth-day-told-by-two-models.md)). Only with `VIGIE_TEMPERATURE_MEAN_LATER=1`, whose request takes three days more: no request is added. To be judged on a winter before it is turned on. |
| `VIGIE_TEMPERATURE_MEAN_SHADOW` | `0` | `1` works out, four times a day, the temperature of each hour of the next five days at the same 279 stations as the mean of seven models brought to the height of the station, **in shadow**: stored with what each model said, its age and what Vigie serves in `temperature-mean-shadow/` next to the database for 500 days (about 780 MB), served to nobody, to be compared with the thermometers ([ADR 0124](decisions/0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md)). Needs the same two servers, the first with the temperature of `ukmo_global_deterministic_10km` too, the second with that of `ecmwf_aifs025_single` and `cmc_gem_gdps_15km` (without them, the mean is the one of the four others and stops on the fourth day): 48 requests a day to the first and 144 to the second when every model answers, none to the public API. |
| `VIGIE_TEMPERATURE_MEAN_MODELS` | the seven of the ADR | The models of that mean, by their Open-Meteo names separated by commas, four at least. `meteofrance_seamless` and `ukmo_global_deterministic_10km` are read from the gateway. |
| `VIGIE_NEAR_STATIONS_SHADOW` | `0` | `1` works out, eight times a day, the temperature of each of the next 24 hours at 150 public stations of metropolitan France, corrected by the recent error of the forecast at the stations around, **in shadow**: stored with what Vigie serves and what was measured in `near-stations-shadow/` next to the database for 400 days (about 290 MB), served to nobody ([ADR 0126](decisions/0126-the-temperature-corrected-by-the-stations-around-in-shadow.md)). Needs the vigie-meteo gateway and the key of Météo-France's stations: 168 requests a day to the first and 24 to the second, none to Open-Meteo's public API. The corrections come after a week. |
| `VIGIE_CLOUD_IMAGE` | `0` | `1` takes the clouds of now in metropolitan France from the image of Meteosat, faded into the forecast over four hours ([ADR 0134](decisions/0134-the-clouds-of-now-seen-by-meteosat.md)). One image is read every 15 minutes for everyone (96 requests a day to EUMETSAT, about 1 MB). Needs the vigie-meteo gateway (its radar tells where it is dry) and the key of Météo-France's stations (they tell where there is mist). By night it adds clouds but does not clear a sky the forecast says overcast. When the image is missing or more than 50 minutes old, the answers are as before. |
| `VIGIE_CLOUD_IMAGE_SHADOW` | `0` | `1` reads the same image and stores, each hour, at 117 stations that measure the cloud cover, what is served and what the image would change, **in shadow**: `cloud-image-shadow/` next to the database for 400 days (about 40 MB), served to nobody. Same needs, and 72 requests a day more to the gateway. The two can be on together: one image is read. |
| `VIGIE_PREALERT_TR` | `0` | `1` runs the **unofficial pre-alert pilot for Turkey** ([ADR 0011](decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) and its amendment): each new ECMWF open data run (2 a day, 144 requests to ECMWF's mirror on AWS, about 110 MB) is turned into a level per province, stored in the database, and answered by the **experimental** route `GET /v1/experimental/prealert?lat=&lon=` (a test for testers, **not an official warning**; 404 when off). Off, nothing is downloaded. Needs the optional `eccodes` (in the Docker image; `pip install .[prealert]` otherwise). |
| `VIGIE_FIRMS_REFRESH_MINUTES` | `60` | How long a reading of the fires is kept before the next check, 10 to 360. FIRMS writes its files once an hour, so 30 minutes cost more requests (134 a day against 86) and no more bytes (`docs/data-sources.md`). Once the start-up reading is done, nobody asking costs nothing. |
| `VIGIE_CANDHIS_API_KEY` | _(unset)_ | The access key of the CANDHIS API (Cerema), asked by e-mail to the Candhis team: it makes `GET /v1/surf/spots/{id}/buoy` answer the latest record of the nearest wave buoy (three requests an hour at most, whatever the number of clients; the key goes in a header, never in a URL, and is never shown). Without it that route says `not_configured` and `GET /v1/health` lists the source in `disabled_sources`. A value that is not shaped as a key (8-4-4-4-12 hexadecimal digits) is not used. |
| `VIGIE_KNMI_API_KEY` | _(unset)_ | A key of the Open Data API of the KNMI Data Platform (a registered key, asked on developer.dataplatform.knmi.nl): the warnings of the Netherlands then come from KNMI itself (its public weather warnings, with polygons), MeteoAlarm standing in when KNMI gives no answer (six requests an hour at most, and only while the Netherlands are asked for), and `GET /v1/stations/wind` reads the 10-minute wind of the Dutch stations (`knmi_stations`, ADR 0065; three requests every 10 minutes, whatever the number of clients). The key goes in a header to the API only, never in a URL, and is never shown. Without it MeteoAlarm answers for the Netherlands, the Dutch stations are off, and `GET /v1/health` lists both sources in `disabled_sources`. |
| `VIGIE_METEO_GATEWAY_URL` | _(unset)_ | The address of a self-hosted [vigie-meteo](https://github.com/Axellum/vigie-meteo) gateway (`http://host:port`). In France it gives the rain of the next hour from Météo-France PIAF, in 5-minute steps (`rain_nowcast.rate_5m_mm_h`, the frame's `RAIN5M`), instead of Open-Meteo's 15-minute steps; when the gateway has no full hour for a point, Open-Meteo's rain stays. With it, a point in France also gets its current conditions, its 15-minute rain and its first four days from the Météo-France models AROME and ARPEGE through the same gateway (`VIGIE_METEO_GATEWAY_WEATHER`), the pressure and the weather code coming from ARPEGE, the radar mosaics of Météo-France as tiles (`GET /v1/radar/france`, and `antilles`, `reunion`, `new-caledonia`), and the next hours (hail, gusts, reduced visibility, type of precipitation, `short_term` of `GET /v1/point`) from the AROME-PI model. It also gives the probabilities of rain, snow, gusts, hail and storm of the next hours and days (`probabilities` of `GET /v1/point`) from the PE-AROME and PE-ARPEGE ensembles. Without it `GET /v1/health` lists the sources in `disabled_sources`. A value that is not an http(s) address is not used. |
| `VIGIE_METEO_GATEWAY_WEATHER` | `1` | `0`, `false`, `no` or `off` keeps the current conditions and the days of France on Open-Meteo's public API even with `VIGIE_METEO_GATEWAY_URL` set (the PIAF rain stays). Open-Meteo's public API also stays the source of the rain probability, of the days after the fourth and of the hourly cloud cover in France, and the answer for any point outside metropolitan France and Corsica. |
| `VIGIE_SURF_WIND_METEOFRANCE` | `1` | `0`, `false`, `no` or `off` leaves the wind of the surf spots, of their activities and of their lines for the displays to Open-Meteo. By default, where the gateway gives the weather of France (the two rows above), their next 72 hours are those of the weather of the same place ([ADR 0152](decisions/0152-the-wind-of-a-beach-is-that-of-the-weather.md)). No request to a provider either way. |
| `VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES` | `1024` | Maximum number of cached `0.01°` gateway forecast entries (at least `2`; two entries per node, `now` and `daily`, so `1024` holds up to 512 fine nodes at once, isolated from the `0.05°` cell cache) for `GET /v1/point?forecast_grid=0.01` in metropolitan France and Corsica ([ADR 0098](decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md)). |
| `VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR` | half the nodes the fine cache holds (`256`) | How many `0.01°` nodes the fine cache does not hold yet are read from the gateway over any hour (`0`: none). Past it, a new node is answered with the forecast of its `0.05°` cell, without an error, and `forecast_grid_deg` of the answer says `0.05`; a node already held is still refreshed at its node ([ADR 0098](decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md), amendment of 2026-12-19). |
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
| `VIGIE_KEPT_ANSWERS` | `1` | The last answer of 22 warning, avalanche, storm and bulletin sources with no second provider (Météo-France vigilance and its overseas feeds, Vigicrues, the avalanche bulletins, MeteoAlarm and the national warning services, the NHC, the JTWC, the tsunami centres, GDACS, Atmo pollens, Madininair, the ASNR notices) is kept in the table `collector_kept` of `VIGIE_DB_PATH` and read back only when the source fails with nothing in memory, after a restart: it is served `stale`, with the age of its read, up to 6 hours (36 hours for the avalanche bulletins, 48 hours for the pollens and the sargassum, 7 days for the ASNR notices). Never a key that names a position; at most 2 MB a row and 64 MB in all ([ADR 0099](decisions/0099-last-answers-of-sources-kept-for-a-restart.md)). `0`, `false`, `no` or `off` keeps them in memory only. |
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
[`docs/architecture.md`](architecture.md) and [`docs/data-sources.md`](data-sources.md)).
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
[`docs/data-sources.md`](data-sources.md) has the measures.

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
