# Recorded KNMI snapshots

Real files of the datasets `KNMI-public-weather-warnings` (`public_warnings_*`) and `maritime-warnings` (`warnings_*`), version 1.0,
of the KNMI Data Platform (<https://dataplatform.knmi.nl/dataset/knmi-public-weather-warnings-1-0>,
<https://dataplatform.knmi.nl/dataset/maritime-warnings-1-0>), downloaded through the Open Data API with a registered key on
**2026-11-30** and played back by the tests (no test reaches the network). Each file is a full snapshot of the warnings, kept whole.

| File | Generated (UTC) | What it holds |
| --- | --- | --- |
| `public_warnings_2026-11-29T234246359987Z.json` | 2026-11-29 23:42:46 | One warning set, `fog`, `warning`, `active`, `Actual`: one part, yellow (`Moderate`, `Likely`, 60-90 %), from 2026-11-29 18:00 to 2026-11-30 09:00, a `MultiPolygon` of six polygons over the north, east and west of the country (not the south-east), Dutch and English texts (75.6 KB) |
| `public_warnings_2026-11-30T024058638696Z.json` | 2026-11-30 02:40:58 | The same set, `expired`, its part `expired` with `response_type` `AllClear` (the last snapshot that holds it) |
| `public_warnings_2026-11-30T094613200388Z.json` | 2026-11-30 09:46:13 | No warning set (`num_warning_sets` 0) |
| `warnings_2026-11-29T083135230391Z.json` | 2026-11-29 08:31:35 | Maritime: the daily heartbeat (`publication_type` `heartbeat`), no warning; the 15 districts with their polygons (29.1 KB) |
| `warnings_2026-11-30T111921301444Z.json` | 2026-11-30 11:19:21 | Maritime: 13 wind warnings, all `level` 1, `active`: 9 of the coastal districts (Flushing, Hook of Holland, IJmuiden, Texel, Rottum, Delfzijl, Harlingen, IJsselmeer, Marken; Zierikzee has none) and 4 of the North Sea (Thames, Humber, Dogger, German Bight). MeteoAlarm's Dutch feed carried the 9 coastal ones the same day, with the same `event_uuid`, when the public weather warnings held none (54.3 KB) |

Not recorded: the answers of the Open Data API itself (the listing of the files and the temporary download address). The tests write
them in the shape seen that day, labelled **synthetic**; a real download address is signed and expires, and is never written here. The
key is never written here either.

Only the phenomenon `fog` has been seen. The other words of `phenomenon` follow the names of the dataset's documentation (fog, road
ice, high temperature, low temperature, rain, snow, thunderstorm, waterspouts, wind) and are **not verified** against real files; the
weekly check (`tools/check_live_feeds.py`, with a key) fails the day a word or a colour no table covers is met.

No `cancelled` maritime warning has been seen in the twelve files from 2026-11-29 00:19 to 2026-11-30 11:19 UTC: the tests that cancel
one change a recorded file (**synthetic**).

Licence of the content: CC BY 4.0, as the pages of both datasets say. See `SOURCES.md`.
