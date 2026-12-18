# 0089. The weather of the towns serves the rain of the next three hours and is read every 15 minutes

- Status: accepted. Amends [ADR 0052](0052-weather-of-the-towns.md) (the weather of the towns) on its columns, its rhythm and its `stale`.
- Date: 2026-12-18

## Context

`GET /v1/towns/weather` (ADR 0052) gives the conditions now of the 2,165 towns of the list in one answer, ready, 75 KB gzipped. No
client asks for it yet. The maps of the site read the towns one cell at a time through `GET /v1/points` (five or six requests of
`/data/towns.json`, about 1.1 MB decoded and 2.5 s to the last pill, measured on the public server on 2026-12-18); the next change
of each client is to draw the pills from this answer first and keep `GET /v1/points` for the detail. Three things stood in the way.

- **The rain it gave is not the rain a pill adds up.** The answer has `rain_1h_mm`, the hour in progress. The site (`readAt` of
  `townWeather.ts`) and the card of Home Assistant (`townReadAt` of `vigie-card.js`) show at "now" the sum of the three hours that start at
  the start of the hour in progress (`sumOf(next3)`). A map that took the first rain from the answer and the second from
  `GET /v1/points` would change its number when the cell arrives.
- **Its rhythm is an hour, the `current` of the instances is a quarter of an hour.** Open-Meteo gives `current` as a value of a quarter
  of an hour (`interval: 900`). Read once an hour at 7 past, a pill showed conditions up to 67 minutes old, and its three hours of rain
  began at the hour of that reading, up to an hour behind.
- **`rain_1h_mm` was `null` on every town on 2026-12-18 at 09:01 UTC.** It was looked for before building on it: it is not a gap of the
  reading. The answer was `pending` (`generated_utc` null), because the answer is read only for someone who asked for it within the last
  day and nobody had; **every** column of the weather was `null`, not only the rain. Read again at 11:24 UTC after a first visit, it had
  a `rain_1h_mm` for all the 2,165 towns, 383 of them above zero. `tests/test_towns_weather.py` now pins that a pending answer has no
  weather column at all.

## Decision

1. **A column `rain_3h_mm`, at the end of `fields` and `units`.** The rain of the three hours that start at the start of the hour of
   the reading (`time_utc`), in mm, two decimals. It is the sum of three hourly amounts, each as `GET /v1/points` reads it (never below
   zero, two decimals: `OpenMeteoCollector.parse_hourly`, [ADR 0080](0080-hourly-values-labelled-by-the-start-of-their-hour.md)), so
   it is the `sumOf(next3)` of the site and the card. A client that reads a row by the name of a column does not break: nothing of the
   answer moves, the column is added at the end (`docs/towns-weather.md` already said so). No reader of the answer exists in the
   repository but the tests (checked on 2026-12-18 in `app/`, `custom_components/`, `tests/`, `tests_ha/` and by the clients).
2. **Four hours are asked, no fewer.** Open-Meteo labels an amount by the end of its hour and `forecast_hours` starts at the hour in
   progress: asked on the public server's gateway and self-hosted instance on 2026-12-18 at 11:26 UTC with `forecast_hours=4`, both
   answered `11:00, 12:00, 13:00, 14:00`. The three hours of a pill (11:00 to 14:00) are the amounts labelled 12:00, 13:00 and 14:00:
   with three hours asked the last would be missing, at any minute of the hour.
3. **A missing hour makes the sum `null`, never a smaller sum.** If one of the three amounts is absent, in another unit or not a number,
   `rain_3h_mm` is `null` (rule 1 of `AGENTS.md`), where a map adds up `0` for an hour nobody gave. That is the one difference with
   the maps' sum, and it only shows where the source gave no hour: none of the 20 places recorded for the test lacks one.
4. **Parity.** `tests/test_towns_weather.py::test_the_rain_of_three_hours_is_the_sum_the_maps_make_of_the_next_three_hours` takes
   twenty places read from the real instances on 2026-12-18 (`tests/fixtures/towns_weather/*-four-hours.json`), ten in France and ten
   elsewhere, with and without rain, and checks that the column equals `sumOf(next3)` worked out as the site does it from the hours
   `GET /v1/points` gives for the same answer (the formula is in the test).
5. **Every 15 minutes, from 7 past.** With the scheduler on, the list is read at 7, 22, 37 and 52 minutes past the hour
   (`REFRESH_S = 900`, `READ_MINUTE = 7`), still only while someone asked for the answer within the last day. Without the scheduler an
   answer older than 15 minutes is read again in the background when it is asked for. A read at the quarter takes the new hour of
   the models and each new quarter in the minutes after it. `stale` is true when the newest reading is more than `STALE_S = 30` minutes
   old (a reading is at most about 24 minutes old when the next one lands, a missed read passes 30).
   `vigie_api_scheduler_job_interval_seconds{job="towns"}` is the constant (it was written as 3600 by hand): it says 900.
6. **What does not change.** The answer carries no `wet_now`, no PIAF and no radar value: the snapshot is a model forecast read from
   our own instances, as before. The clients and `custom_components/` are not changed here.

## The known difference with the rain of the site in France

The site does not show `rain_3h_mm` once it holds the cell of a town. At "now" it shows `nowcastRainMm`: the 5-minute rates of PIAF
(Météo-France's radar and model nowcast) for the next hour, then the model's hours that PIAF does not cover. The card adds up `next3`
everywhere and already shows what the snapshot gives. So a pill of the site in France **can change number or drop when the
cell of its town arrives** after the snapshot. The size was
measured on 2026-12-18 at about 09:01 UTC on 50 places (25 in the box of France, where the site has PIAF, and 25 elsewhere, where it has
none), comparing the sum of the three hours with `nowcastRainMm`, with the drop shown from 0.2 mm:

| | France box (25) | elsewhere (25) |
|---|---|---|
| the drop appears or disappears | 4 | 0 |
| the figure or the drop changes | 7 | 0 |
| mean / largest gap | 0.42 mm / 8.6 mm (Nice: 11.98 against 3.39 mm) | 0 / 0 |

Outside the box of PIAF the two are the same sum. The choice was the owner's (2026-12-18): the snapshot serves the model's sum, the
site keeps `nowcastRainMm` once it has the cell; the other choice (PIAF in the snapshot) would have cost 770 to 1,020 more requests of the
gateway every read and was refused, as was `wet_now`.

## Why every 15 minutes: what the instances gave over an hour

Read on 2026-12-18 from the instances of the public server, read-only, every 4 minutes from 11:26:59 to 12:10:59 UTC (12 samples, 24
requests): six places with the parameters of the code (`forecast_hours=4`), Paris, Marseille and Lyon on the gateway, Tokyo, New York and
São Paulo on the self-hosted Open-Meteo.

- `current.time` went `11:15`, `11:30`, `11:45`, `12:00`, and each quarter was there at the first sample after its time (those samples
  came 0:59, 1:59 and 2:59 after it), so a quarter is published within a few minutes.
- At each of the three changes of quarter the temperature, the weather code, the wind or the gust was different in 17 of the 18 cases
  (6 places, 3 changes); the one that did not change is New York at 12:00.
- Five more times the instance changed what it said **under the same time** (the three places of the gateway between 11:54:59 and
  11:58:59, Tokyo between 12:02:59 and 12:06:59, New York between 11:38:59 and 11:42:59). The time of `current` does not tell a client
  that its reading was replaced, so the list is read again whether or not the time moved.
- Tokyo changed between 12:02:59 and 12:06:59, after the hour: a read at 3 past the hour would have taken the reading before it.
  `READ_MINUTE` stays at 7, the minute ADR 0052 chose.
- Not shown: whether a quarter is an output of a model of its own or an interpolation between two hours. What is shown is that the
  instance gives another value each quarter, which an hourly read does not carry: it left a pill's conditions up to 67 minutes old,
  four quarters behind the instance, where the read every 15 minutes leaves them at most about 24.

## Cost

A read is 20 requests of 100 places: **8 to the gateway (768 nodes) and 12 to the self-hosted Open-Meteo (1,165 nodes)**, 1,933 places,
two at a time (the numbers come from the bundled list and `BATCH_SIZE`). Every 15 minutes that is **80 requests an hour (32 and 48) and
7,732 places**, against 20 and 1,933 before. None goes to the public Open-Meteo API (the towns never ask it). The time of a read was
95.7 s on the public server on 2026-12-18 at 11:24 UTC (`last_refresh_s` of `GET /v1/health`), the read that a first visit started
after a day without one; the longest read of the scheduler in the last 7 days was 70.7 s (`max_over_time` of
`vigie_api_scheduler_job_last_duration_seconds{exported_job="towns"}` in the server's metrics). ADR 0052 measured 104 s cold and 1.8 s
once the instances hold the places in memory; a read every 15 minutes is meant to keep them there, which was not measured. `AlertLoopSlow` divides the last duration of a job by the interval of
the job and fires above 0.5: 95.7 / 900 = 0.11. The own ceiling `towns_weather` (120 requests an hour, held to 90 %, `budget.py`) is
not raised: 80 is under 108, with room for one more read in the same hour. The load of the gateway itself was not measured: it gets the
same 8 requests as before, four times as often, each asking two more hourly steps. The column adds 8.8 KB of JSON to the answer
(252,461 bytes against 243,653 for the same 2,165 rows; the public answer was 243,063 bytes, 75,008 gzipped at level 6, on
2026-12-18). Gzipped, the column added 0.3 KB on the recorded readings repeated over the list (59,018 against 58,685 bytes); its
weight on real, more varied values was not measured.

## Consequences

- The clients can draw their first pills from this answer without a number that moves when the cell arrives, except in France as above.
- A restart keeps the readings written to disk by the former version: they have no `rain_3h_mm` (`null`, not worked out) until the
  first read, at most 15 minutes later.
- A pill's three hours begin at the hour of the reading: between the last read of an hour (at 52) and the first of the next (at 7) the
  window is the hour before for up to 15 minutes. A client that needs the exact minute reads `GET /v1/points`.
- Three hours for a pill is a decision of the maps; if they change it the column changes with them (an ADR).
