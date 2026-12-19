# 0089. The weather of the towns serves the rain of the next three hours and is read every 15 minutes

- Status: accepted. Amends [ADR 0052](0052-weather-of-the-towns.md) (the weather of the towns) on its columns, its rhythm and its `stale`. Amended on the same day by its own last two sections (the node of each town, the oldest reading, a stricter sum, a shorter grace of the caches, a count of the cells of `/v1/points`; then two reads an hour, at 7 and 47 minutes past, instead of four, and `stale` at an hour). Amended by
  [ADR 0091](0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md): with the scheduler on, a visitor's request reads the list only once it is an hour old,
  a reading never replaces a newer one, and what a restart does (the "at most 15 minutes later" of the Consequences was not so). Amended by
  [ADR 0093](0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md): after a restart the scheduler reads without waiting for a visitor, and a batch that misses two reads in a row has its towns served without weather.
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
   the reading (`time_utc`), in mm, two decimals. It is the sum of three hourly amounts, each rounded to two decimals as `GET /v1/points` reads it
   (`OpenMeteoCollector.parse_hourly`, [ADR 0080](0080-hourly-values-labelled-by-the-start-of-their-hour.md); a negative amount is no
   longer read as 0, see the last section), so it is the `sumOf(next3)` of the site and the card. A client that reads a row by the name of a column does not break: nothing of the
   answer moves, the column is added at the end (`docs/towns-weather.md` already said so). No reader of the answer exists in the
   repository but the tests (checked on 2026-12-18 in `app/`, `custom_components/`, `tests/`, `tests_ha/` and by the clients).
2. **Four hours are asked, no fewer.** Open-Meteo labels an amount by the end of its hour and `forecast_hours` starts at the hour in
   progress: asked on the public server's gateway and self-hosted instance on 2026-12-18 at 11:26 UTC with `forecast_hours=4`, both
   answered `11:00, 12:00, 13:00, 14:00`. The three hours of a pill (11:00 to 14:00) are the amounts labelled 12:00, 13:00 and 14:00:
   with three hours asked the last would be missing, at any minute of the hour.
3. **A missing hour makes the sum `null`, never a smaller sum.** If one of the three amounts is absent, in another unit, not a number
   or (last section) negative, `rain_3h_mm` is `null` (rule 1 of `AGENTS.md`), where a map adds up `0` for an hour nobody gave. That is the one difference with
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

## Amendment of 2026-12-18, second change: the node of each town, the oldest reading, a stricter sum, a shorter grace, a count of cells

Asked for by the work that draws the site's pills from the answer, after the first change was merged
([vigie-api#321](https://github.com/Axellum/vigie-api/pull/321)). It changes the answer by two columns and a field added at the end,
and tightens what was already served; nothing is removed or moved.

1. **`grid_lat` and `grid_lon`, the last two columns.** The node of the weather grid (`grid_deg`, 0.05) the town is read at: the very
   pair asked of the instance (`node_of`, `snap_to_grid`), in degrees, in `units`. Why: the API rounds half to even (Python `round`) and a
   map's `Math.round` rounds half up, so a town on a half step falls on another node. Measured on the bundled list on 2026-12-18 with
   both roundings: **22 of the 2,165 towns** (Dhaka, Surakarta, Ulan-Ude, Sousse, Thunder Bay, Bayonne, Grasse, Suresnes, Alès…) and
   **1,933 distinct nodes by the API's rounding against 1,937 by JavaScript's**. A client that takes the node from the answer no longer
   guesses it, and it knows which cell holds a town's reading. The node is a fact of the town, not of a reading: it is there before
   the first read (a `pending` answer has it) and `null` only for a town no instance of ours reads (the towns whose `source` is `null` for
   ever). Two towns of one node have the same two numbers. A test pins that, for twenty real places and a town on a half step, every pair
   named in a row is a pair sent to the instance that gave the reading, and that every pair sent is named by a row.
   - **Cost, measured** on 2026-12-18 by serializing the readings of the public server's answer with the service's own code (rain_3h_mm
     filled with `rain_1h_mm`, since the public server does not serve it yet): 251,787 bytes for 17 columns, 275,593 for 19 (**+9.5 %**,
     +23.8 KB); gzipped at level 6, 75,722 against 85,670 bytes (**+13.1 %**, +9.9 KB; +13.3 % at level 9). Against the 16 columns the
     public server really serves (243,063 bytes, 75,008 gzipped), the two columns alone are +9.8 % and +12.9 %. Under the 15 % at
     which a table of nodes and one index per town would have been proposed, so the columns are served as they are. (That table was
     tried on the 16 columns the public server serves: **+17.2 %** gzipped, worse, because 1,933 nodes serve 2,165 towns, nearly a table row each.)
   - **Compatibility.** A client that reads a row by the name of a column, or by a position of the first 17 columns, is unchanged. One
     that takes `grid_lat` and `grid_lon` from `fields` when they are there and falls back on its own rounding when they are not works
     with an API that does not serve them yet.
2. **`oldest_time_utc`, a field of the answer.** The oldest `time_utc` of the rows (`null` when none is read). `stale` follows the
   newest reading (`_is_stale`), so a batch that keeps failing, whose towns keep an old reading, does not make the answer stale while
   the others are read. The field is a time and not an age, so the bytes and the entity tag do not change with the clock. The contract
   page says that a client reads the age of a town from that row's `time_utc`.
3. **`rain_3h_mm` needs three finite, non-negative amounts.** The three amounts are the ones labelled one, two and three hours after the
   start of the hour of the reading (consecutive by construction: a gap is a missing amount, not the next one along). Open-Meteo's
   precipitation at a time is the amount of the hour that ENDS then, which the maps read as the hour that starts an hour earlier
   (ADR 0080): the same three amounts, the 2nd to the 4th step of an answer that starts at the hour in progress, as the parity test
   shows on twenty real places. A missing amount, a `NaN` or an infinity (`_number` now refuses both everywhere) or a **negative** amount
   makes the sum `null`. The negative one used to be read as 0, as `GET /v1/points` does: a pill that showed the summary's 0 where the
   source said something else would hide what the source said; `null` sends the client to `GET /v1/points`.
4. **What the counts count.** `count` is the number of rows. `read_count` is the number of **rows** that have a reading (2,165 on
   2026-12-18, two towns of one node counting twice). `towns_weather.read` of `GET /v1/health` is the number of readings held, one
   per node and source (1,933). The contract page and the docstring of `status()` say so, and a test pins the three.
5. **`stale-while-revalidate=900`, not 3600.** `max-age=300` stays. A cache may serve a copy for one read period more while it asks again:
   at most 5 + 15 minutes after it was fetched, on top of the readings' own age (about 24 minutes). An hour of grace made sense for
   a list read once an hour; for a "now" read every quarter it showed an answer more than an hour old to a client that came back after a
   while. This is for every client of the answer, not for the site.
6. **`vigie_api_points_cells_total{reason="in_summary"|"not_in_summary"}`.** Each distinct 0.05-degree cell of a `GET /v1/points`
   request is counted once, by whether it is one of the nodes the answer names in `grid_lat`/`grid_lon`. A count with a label of two
   values: no place, no cell, no visitor reaches the series. **It is an upper bound of the cells a map's pills ask for because the
   summary does not hold them, not the site's fallback rate**: the Home Assistant card, the apps and any script ask `GET /v1/points`
   as well, and are counted. `in_summary` is not the number of requests the summary saved either. The town list, `tools/build_towns.py`
   and the catalogue are not changed; whether to add towns from the tiles of a map is a separate lot, not decided here.

**Not done, kept as a follow-up.** Comparing, over 24 hours, the values the instances give at the minutes 7, 22, 37 and 52 past each
hour (the four reads of the scheduler), to see whether one minute of the quarter is better than another. The poll of the first change
(12 samples in 44 minutes) only shows that a quarter is published within a few minutes.

## Amendment of 2026-12-18, third change: two reads an hour, at 7 and 47 minutes past

Decided by the owner on 2026-12-18 after a read-only audit of the rhythm of the models the public server serves, made the same day by
Gemini at the owner's request and kept outside this repository ("Cadence réelle des modèles météo servis par Vigie", sections 2 and 4).
It changes when the list is read and when the answer says `stale`; no column, no field and no value of a row changes.

**What the audit measured.**

- **A client's view over two hours** (section 2): 25 samples, one every 5 minutes from 12:24 to 14:26 UTC, of Paris and Lyon on the
  gateway's instance (`meteofrance_seamless`) and of New York on the self-hosted Open-Meteo. Within one quarter hour `current` never
  changed (0 times in 48), even just after a new run was written: it moves with the quarter. Of the 7 changes of quarter at the minutes of
  the scheduler (12:37 to 14:22), 3 brought nothing new to the columns of this answer in Paris and 3 in Lyon. `rain_1h_mm` and
  `rain_3h_mm` moved only at a change of hour that came with a new run: 2 times in 7 in Lyon (rain), 0 and 1 in Paris (dry), never in
  New York. The temperature of `current` is worked out between two hours, not given by a model every quarter: a straight line between
  the two hourly values gave the same tenth in 13, 15 and 16 of the 25 samples (Paris, Lyon, New York) and was never more than 0.1 to
  0.2 °C off.
- **The run that moves the rain** (sections 1 and 2): the hourly run of AROME by 15 minutes (`meteofrance_arome_france_hd_15min`) changed
  the first hours of `meteofrance_seamless` as soon as it came (Lyon, the hour ending at 14:00: 0.2 then 1.1 mm). It came every hour over
  48 hours (46 runs). The run of 11:00 was published by its source 32.7 minutes after its hour and reached the instance 57.4 minutes after
  it, because the instance looked for new runs once an hour.
- **Its recommendation** (section 4): not every 15 minutes while the instances take their models once an hour; every 30 minutes (7 and
  37 past) as the compromise, or once an hour.

**Decision.**

1. **Two reads an hour, at 7 and 47 minutes past** (`READ_MINUTES = (7, 47)`). `REFRESH_S` is their mean period, 1,800 s: the age at
   which an answer is read again without the scheduler, and what `vigie_api_scheduler_job_interval_seconds{job="towns"}` says. The rain
   of a town moves at the whole hour and when a run comes, not with the quarters, so the two minutes are chosen for those two moments:
   - **7 past** takes the new hour (the hour in progress and its three hours of rain move then). It stays the minute ADR 0052 chose and
     this ADR kept (an instance replaced a reading between 3 and 7 minutes after the hour, Tokyo). While the instance looks for runs once an hour
     it also takes the run of AROME that comes at about 57 past.
   - **47 past, not 37.** The gateway's instance is being made to look for the runs of Météo-France every 10 minutes (a change of
     vigie-meteo made the same day, not of this repository). The run of AROME of the hour should then reach it 33 to 43 minutes after its
     hour: 32.7 minutes until it is published (one run measured, the 11:00 one) and up to 10 minutes until the instance looks. A read at
     37 past would take it only when it comes in the first 4 of those 10 minutes, and leave it otherwise until 7 past the next hour, 24 to
     34 minutes after it came; a read at 47 past takes it 4 to 14 minutes after it came. On the self-hosted Open-Meteo, HRRR came at about
     43 past in the audit (taken at 47) and MET Nordic at about 8 past (it waits for the read at 47). **The 33 to 43 minutes are worked out,
     not measured** with the instance looking every 10 minutes: if a run comes later than 47 past, the read at 7 past takes it, as it
     does today.
   - What the uneven gaps (40 and 20 minutes) cost: the temperature and the wind of a pill, worked out between two hours, are up to 49
     minutes old, where reads at 7 and 37 past would leave them at most about 39.
2. **`stale` after an hour** (`STALE_S = 3600`; it was 30 minutes). A read takes the quarter of `current` it falls in: read at 7 past, the
   newest reading is the whole hour's, and it is 49 minutes old when the read of 47 past lands (a read of the list takes about two
   minutes: 105 s on the public server on 2026-12-18 at 15:23 UTC, `last_refresh_s` of `GET /v1/health`, 24 requests). A missed read
   makes it 64 minutes old (the read of 47 past missed) or 69 (the read of 7 past missed). With 30 minutes the answer would say `stale`
   during most of the 40 minutes after each read at 7 past, and the site, which leaves an answer that is not `stale: false`, would read
   its towns one cell at a time again for that time.
3. **The header stays `public, max-age=300, stale-while-revalidate=900`, for a new reason.** The rule of the second change was a grace of
   one read period; with gaps of 40 and 20 minutes there is no one period. The rule is now that `max-age` and `stale-while-revalidate`
   together (20 minutes) stay within the shortest time between two reads (47 past to 7 past), so that a copy a cache serves while it asks
   again has missed one read at most. A grace of 30 minutes would let a cache serve, once, a copy that has missed two. The code works the
   number out from `READ_MINUTES` (`SHORTEST_GAP_S`).
4. **The scheduler waits through `clock.sleep`**, which is `asyncio.sleep`, so that a test plays the loop itself for four simulated hours:
   it reads at 7 and 47 past and at no other minute. The tests also pin the next read from any moment of an hour, the bounds of `stale`
   and the header.

**Cost.** A read is 24 requests of 100 places, 2 at a time: 9 to the gateway and 15 to the self-hosted Open-Meteo, 2,400 nodes
([ADR 0090](0090-towns-list-with-the-places-of-the-base-map.md)). Two reads an hour are **48 requests an hour (18 and 30) and 1,152 a day
(432 and 720)**, against 96 an hour and 2,304 a day every 15 minutes; 4,800 places an hour instead of 9,600. None goes to the public
Open-Meteo API. `AlertLoopSlow` (the last duration over the interval, above 0.5): 105 / 1,800 = 0.06; it would fire on a read of more
than 15 minutes, which is still under the 20 minutes before the next read.

**The ceiling is not changed.** `towns_weather` stays at 135 requests an hour (held to 90 %: 121), set for four reads an hour and one more
of 24 requests (120); the two reads and one more take 72 of it. `tools/build_towns.py` takes the number of requests a read may have from
that ceiling and from the reads of an hour (`max_batches_a_read`): it was 24, it is now 40 (121 over three reads), while the list shipped
takes 24. The list is not rebuilt here, and letting it grow to 40 requests a read would be a decision of its own. Lowering the ceiling to
**81 an hour** (72 held) would keep that number at 24, still let one read more than the two through in an hour, and cap a burst towards our
instances at 72 requests an hour instead of 121. That is a proposal, not done.

**What it changes for the clients.** No column and no field. `stale` turns true later, after an hour. The site (vigie-web, `townsNow.ts`
and `/data/towns-now.json`) is not changed: it keeps the answer a minute on its server, does not use it unless `stale` is `false`, and
leaves out a row whose `time_utc` is more than two hours old (`TOWNS_NOW_MAX_AGE_S`). With this change a pill drawn from the answer has
conditions up to 49 minutes old instead of about 24, its rain moves at 7 past and with the run of AROME at 47 past, and asking for the
answer more often than twice an hour finds the same bytes (a 304). The Home Assistant integration and its card do not read this answer.
A pill's three hours of rain still begin at the hour of its reading: from the whole hour to the read at 7 past they are the hour before,
as with the reads every 15 minutes.

**The follow-up of the first change** (comparing the values at the minutes 7, 22, 37 and 52) is answered in part by the audit: two hours
of samples, three places, not 24 hours. Comparing what the reads at 7 and 47 past take over a day, once the instance looks for the runs of
Météo-France every 10 minutes, is the follow-up now.

**Later the same day.** The list grew to 36 requests a read (3,600 nodes; [ADR 0090](0090-towns-list-with-the-places-of-the-base-map.md),
its amendment): two reads an hour are 72 requests an hour and 1,728 a day, 108 an hour with a read more, under the same ceiling. The
same amendment found that the list before took 25 requests a read, not the 24 counted above: two reads were 50 requests an hour (18 and
32) and 1,200 a day, four 100.
