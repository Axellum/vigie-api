# Recorded answers

Real answers of the public instance, kept as they came, for the tests of the integration. `tests/test_home_assistant_contract.py`
checks each one against the API's model of its route (in the API's own CI), so they cannot drift from the real shape; a new file
here must match one of the prefixes that test knows.

| Files | Route | Read |
| --- | --- | --- |
| `vigilances_haute_corse.json` | `GET /v1/vigilances` | earlier, for a point of Haute-Corse |
| `earthquakes_istanbul_2026-10-25.json`, `prealert_istanbul_2026-10-25.json` | `GET /v1/earthquakes`, `GET /v1/experimental/prealert` | 2026-10-25, Istanbul |
| `point_*`, `tides_*`, `normals_*`, `vigilances_biarritz_*` | `GET /v1/point?compact=false&marine=true`, `/v1/tides`, `/v1/climate/normals`, `/v1/vigilances` | 2026-11-22 around 13:11 UTC, Biarritz and Tokyo |
| `stationwind_biarritz_2026-11-22.json` | `GET /v1/stations/wind?bbox=` (a box around Biarritz) | same read |
| `spots_2026-11-22.json`, `activities_biarritz-plage-des-corsaires_2026-11-22.json` | `GET /v1/surf/spots`, `GET /v1/activities/{spot_id}` | same read |
| `point_chamonix_2026-11-22.json`, `point_angouleme_2026-11-22.json` | `GET /v1/point?compact=false&marine=true` | 2026-11-22 around 20:16 UTC, Chamonix (an avalanche bulletin at 4 of 5, a drought watch) and Angoulême (drought restrictions): the lines of the season of the card |
| `forestfire_biarritz_2026-11-22.json` | `GET /v1/forest-fire` | 2026-11-22, Biarritz: out of season (Météo-France publishes it from June to September) |
| `avalanches_chamonix_2026-11-27.json`, `avalanches_gourette_2026-11-27.json`, `avalanches_stubai_2026-11-27.json` | `GET /v1/avalanches` | 2026-11-27 around 12:25 UTC, Chamonix (Météo-France, Mont-Blanc: 2 below 2,700 m, 3 above), Gourette (Météo-France, Aspe-Ossau: 2 at every altitude) and the Stubai valley (Avalanche.report: 1 below 2,400 m, 2 above, aspects and a trend): the Mountain page of the card |
| `surfspot_biarritz-plage-des-corsaires_2026-11-27.json`, `activities_biarritz-plage-des-corsaires_2026-11-27.json`, `seaplaces_biarritz-plage-des-corsaires_2026-11-27.json` | `GET /v1/surf/spots/{spot_id}?days=2`, `GET /v1/activities/{spot_id}`, `GET /v1/sea/places?type=bathing&near_lat=&near_lon=&radius_km=2` | 2026-11-27 at 17:11 UTC, the Plage des Corsaires (Biarritz): a beach of the Sea page of the card |
| `activitiesoverview_2026-11-28.json`, `surfoverview_2026-11-28.json`, `seaplaces_catalogue_basque_2026-11-28.json` | `GET /v1/activities/overview`, `GET /v1/surf/overview`, `GET /v1/sea/places?bbox=-1.9,43.3,-1.2,43.8&limit=500` | 2026-11-28 around 11:05 UTC: the 171 spots of the instance with their verdicts and their hour, and the 93 places of a box around Biarritz (the catalogue of the Map page of the card, ADR 0048) |
| `points_basque_2026-11-28.json` | `GET /v1/points?at=…&hours=40&days=4` (five cells of the weather grid: Biarritz, Bayonne, Anglet, Saint-Jean-de-Luz, Dax) | 2026-11-28 at 15:49 UTC |
| `windfield_2026-11-28.json`, `seabuoys_2026-11-28.json` | `GET /v1/wind/field`, `GET /v1/sea/buoys` | 2026-11-28 at 16:20 UTC: the three grids of the forecast wind of 16 UTC (run of 12 UTC) and the ten buoys of Météo-France, for the wind layers of the Map page of the card |
| `radar_france_2026-11-28.json` | `GET /v1/radar/france` | 2026-11-28 at 16:55 UTC: the last 3 hours of the Météo-France radar images over France and their legend, for the rain radar of the Map page of the card |
| `pollenindex_biarritz_2026-11-29.json`, `pollenindex_chamonix_2026-11-29.json` | `GET /v1/pollen-index` | Worked out by this repository's service from Atmo France's open WFS read on 2026-11-29 at about 11:40 UTC: not recorded from a running instance, the route being new. Out of season: every level is 1 |
| `soilmoisture_biarritz_2026-11-29.json`, `soilmoisture_chamonix_2026-11-29.json` | `GET /v1/soil-moisture` | The same, from Météo-France's SIM2 file of 2026-11-28 read on 2026-11-29: Biarritz "very dry" (-1.32), Chamonix "extremely wet" (+1.89) |
| `climaterecent_biarritz_2026-11-29.json`, `climaterecent_chamonix_2026-11-29.json` | `GET /v1/climate/recent?days=1` | 2026-11-29 around 15:00 UTC: what Biarritz-Pays-Basque (2.5 km) and Les Houches (6.4 km, no wind measured) measured on 2026-11-28, for the Normal? page of the card |
| `sargassumgases_le-robert_2026-11-28.json` | `GET /v1/sargassum/gases` | Worked out by this repository's service (API ADR 0060) from Madininair's public bulletin of 2026-11-28, read on 2026-11-29, for Le Robert (Martinique): 16 sites, the highest H2S level 3 ("medium") |
| `snow_chamonix_2026-11-29.json` | `GET /v1/snow/depth` (Chamonix, 1,350 to 2,400 m) | Worked out by this repository's service from the two files of Météo-France read on 2026-11-29 at 08:41 UTC (the snow model of 2026-11-28 and the snow stations), at 09:00 UTC: not recorded from a running instance, the route being new |
| `risks_nimes_2026-11-29.json`, `water_nimes_2026-11-29.json` | `GET /v1/risks/place`, `GET /v1/water/levels` (Nîmes, the city centre) | Worked out by this repository's services from the answers of Géorisques and Hub'Eau recorded on 2026-11-29 (`tests/fixtures/georisques`, `tests/fixtures/hubeau`), at 12:00 UTC: not recorded from a running instance, the routes being new (ADR 0057) |
| `eclipses_biarritz_2026-11-29.json`, `eclipse_2027-08-02_biarritz_2026-11-29.json` | `GET /v1/sky/eclipses`, `GET /v1/sky/eclipses/{date}` | 2026-11-29 at 17:07 UTC, Biarritz: the eclipses of 2026-2035 and the next one it sees, partial on 2027-08-02 (73 % of the Sun hidden), the clouds of the ten past years (the ensemble reaches 14 days ahead) |
| `point_lorient_2026-12-11.json` | `GET /v1/point?compact=false&marine=true` | 2026-12-11 at 07:15 UTC, Lorient (the town centre): `temp_hourly` with its 336 hours, none unknown, for the one temperature curve of the days of the card |
| `skiareas_chamonix_2026-12-13.json`, `skiareas_cauterets_2026-12-13.json` | `GET /v1/ski/areas?near_lat=&near_lon=&radius_km=30&limit=12` | 2026-12-13 at 10:59 UTC, around the centre of Chamonix (42 areas within 30 km, the Aiguille du Midi's 0.2 km away) and a point of the valley of Cauterets (11 areas: Luz Ardiden 2.9 km away, Cauterets 3.1 km): where a station of the Mountain page takes its altitudes |
| `earthquakes_biarritz_2026-11-22.json` | `GET /v1/earthquakes` (300 km, magnitude 4.5, 24 h: what the integration asks) | 2026-11-22 around 18:28 UTC, Biarritz: none that day |

The places are public places (a city centre, a beach), never the home of anyone. The tests that read the weather freeze the clock
just after the read, because "the next hours" and "the next high tide" are relative to now.
