# Recorded SMHI answers

Real answers of SMHI's open data service of impact-based weather warnings, recorded on **2026-11-30 at 11:17 UTC** and played back
by the tests (no test reaches the network).

| File | From | Kept |
| --- | --- | --- |
| `warning-2026-11-30.json` | `https://opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json` | all of it (87 KB): 11 warnings and messages, 15 areas, each with a polygon in WGS 84: eight messages of a risk of water shortage (one county each, no end), four yellow warnings of wind at sea, two of black ice and one of wind in the mountains, with their Swedish and English texts |
| `warning-2026-11-30.headers.txt` | the response headers | `ETag` and `Last-Modified` (the collector sends them back in a conditional request) |
| `events-2026-11-30.json` | `https://opendata-download-warnings.smhi.se/ibww/api/version/1/metadata/events.json` | all of it: SMHI's list of the 16 events |
| `warninglevels-2026-11-30.json` | `https://opendata-download-warnings.smhi.se/ibww/api/version/1/metadata/warninglevels.json` | all of it: the 4 levels (red, yellow, orange, message) |

Only yellow warnings and messages were in force that day: orange and red were not seen, and follow SMHI's list of levels.

Terms: SMHI's terms of its impact-based warnings and messages (the information must not be changed, and its source must always be
given). See `SOURCES.md`.
