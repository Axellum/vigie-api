# Recorded GeoSphere Austria answers

Real answers of GeoSphere Austria's Warn API (`https://warnungen.zamg.at/wsapp/api`, specification
`https://openapi.hub.geosphere.at/warnapi/v1/openapi.json`), recorded on **2026-11-30 at 12:13 UTC** and played back by the tests
(no test reaches the network). Coordinates are in MGI / Austria Lambert (`EPSG:31287`), as the specification says.

| File | From | Kept |
| --- | --- | --- |
| `warnstatus-2026-11-30.json` | `getWarnstatus` | all of it (31 KB): one warning, `w20c202611300v31`, yellow (`wlevel` 1), cold (`wtype` 7), 2 December 2026 from 00:00 to 23:59 in Vienna, over 1,164 municipalities merged into one MultiPolygon |
| `warnstatus-2026-11-30.headers.txt` | the response headers | no `ETag`, no `Last-Modified`, no `Cache-Control` on a `GET` (a `HEAD` gives a `Last-Modified`; the collector does not use it) |
| `gewitterauto-2026-11-30.json` | `getGewitterAuto` | all of it: no automated thunderstorm warning that day |
| `coords-de-2026-11-30.json`, `coords-en-2026-11-30.json` | `getWarningsForCoords?lon=15.48839&lat=47.69655&lang=de` (and `en`) | all of it: the municipality of Neuberg an der Mürz (62144), its outline, and the words of the same warning in German and English (`text` only; `auswirkungen`, `empfehlungen`, `meteotext` and `updategrund` were empty). The point is the one the collector picks inside the warning |
| `coords-outside-2026-11-30.json` | `getWarningsForCoords?lon=2.35&lat=48.85&lang=de` | the answer to a point outside Austria: HTTP 404 and `{"type":"Error","msg":"Could not find municipal for coords."}` |
| `rtconfig-de-2026-11-30.json`, `rtconfig-en-2026-11-30.json` | `getRTConfig?lang=de` (and `en`), the configuration GeoSphere's own warning map reads | all of it: the names of the seven warning types in German and English, which `EVENT_NAMES` copies and `tools/check_live_feeds.py` compares with the live answer |

No automated thunderstorm warning was in force: the tests of `getGewitterAuto` use the example of the specification (one feature,
`"gemeinde": "1234"`, `"intensitaet": 1`, a MultiPoint), in a FeatureCollection as the live answer is. Only yellow and only cold
were seen; the other levels and types follow the tables of the specification (`WarnLevel`, `WarnType`).

Licence: CC BY 4.0 (the dataset page `https://data.hub.geosphere.at/en/dataset/warnungen-v1` and the specification). See
`SOURCES.md`.
