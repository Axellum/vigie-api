# 0091. The towns are read at their minutes only and never go back in time; no expired hourly part completes a point

- Status: accepted. Amends [ADR 0089](0089-towns-weather-rain-of-three-hours-every-15-minutes.md) (the weather of the towns, its third
  change) and the amendment of 2026-12-18 of [ADR 0040](0040-point-hourly-weather-and-air-series.md) (the UV index and the rain
  probability of the hours, from Open-Meteo, in France and overseas).
  Its point 2 is amended by [ADR 0093](0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md): who asked for the towns is kept across a
  restart, and the age of a town whose batch keeps failing is bounded.
  Its points 4 and 5 are completed by [ADR 0094](0094-a-failing-hourly-part-is-kept-a-minute-and-no-point-gets-expired-hours.md): a failing hourly part is kept a
  minute per cell, and a point Open-Meteo serves whole gets no expired hours either.
- Date: 2026-12-18

## Context

An outside review of two pull requests merged on 2026-12-18, [#321](https://github.com/Axellum/vigie-api/pull/321) (the rain of three
hours of the towns) and [#325](https://github.com/Axellum/vigie-api/pull/325) (the UV index, the rain probability, the past pressure and
the 3-hourly hours of a point in France and overseas), read each at its own head and listed what to correct. Both were changed since
(#326, #329, #333). Each point was checked again on `main` at `1c77a19`, by a test or a script that runs on it; this ADR records the
points that still held, what was changed, and what the documents said that was not so.

| Point of the review | On `main` at `1c77a19` | Here |
|---|---|---|
| A `NaN` or an infinity among the three amounts gave `rain_3h_mm` 0.0, "dry" | Already corrected by #326: `_number` refuses both and `rain_of_hours` needs three finite amounts; the review's own case gives `null` (pinned by a test since #326) | nothing |
| A visitor's request can start a read off the minutes of the scheduler | Holds: with a visitor every minute, reads at 7, **37** and 47 past | 1 |
| After a restart, without a visitor or with a failing batch, nothing bounds the age; the README's "next three hours" | Holds for the documents | 2 |
| A reading older than the one held can replace it | Holds: an instance that answers an earlier `current.time` made the towns older | 3 |
| An expired hourly part completes the hours of a point without saying so | Holds: past its 6 hours and failing, the part was served from its expired entry, in France and overseas | 4 |
| The new requests of #325 bounded at 148 a day | Does not hold: a failing part is asked again at each full point | 5 |
| `medium_hourly` and a point asked with `elevation` | The documents left both out | 5 |

## Decision

1. **With the scheduler on, a visitor's request reads the towns again only when the answer is an hour old** (`STALE_S`), not 30
   minutes (`REFRESH_S`, still the rule without the scheduler). The scheduler's loop says it runs (`TownsWeatherService.scheduled`, set
   and cleared by `_towns_loop`). Its reads are 20 and 40 minutes apart, so the answer is about 40 minutes old at most when the next
   one lands, and a request no longer adds a read between them. Before, from 37 past (the read of 7 past being 30 minutes old) a
   visitor started a read ten minutes before the scheduler's of 47 past: **three reads an hour with steady visitors, 108 requests an
   hour instead of the 72** counted by ADR 0089 and ADR 0090 (36 requests a read), 864 more a day, all to our own instances and within
   the ceiling of `towns_weather` (135 an hour, not changed). A request still reads at once an answer the scheduler did not keep:
   nobody asked within a day, a restart read back an older one, or its reads failed. No quota, ceiling or time to live is changed; the
   hour is the existing `STALE_S`.
2. **What a restart, an absent visitor and a failing batch do, said as it is** (no change of the code):
   - a restart reads back the readings of the last day (`WANTED_S`: a reading a day old or less) and serves them at once. The scheduler
     does not know who asked before the restart (`last_asked_utc` is kept in memory), so the first read waits for a visitor's request:
     at once if the answer read back is an hour old, else at the next of 7 and 47 past. The "first read, at most 15 minutes later" of
     ADR 0089 (Consequences) was not so;
   - nobody asking within a day, nothing is read and nothing bounds the age of the answer; `stale` says so after an hour;
   - a batch that keeps failing leaves its towns their last reading, of any age, each with its own `time_utc` (`oldest_time_utc` says
     the oldest), while `stale` follows the newest reading, as ADR 0089 decided;
   - the README called `rain_3h_mm` the rain "of the next three hours": it is the rain of the three hours **from the start of the hour
     in progress**, that hour included, as ADR 0089 and the contract page say.
3. **A town never goes back in time.** When an instance answers for a node a `current.time` earlier than the reading held (a run taken
   back, an instance restarted on older data), the held reading stays (`newer_reading`): in the read itself (`_collect`, which used
   `by_node.update`) and against the readings read back after a restart (`_read`). A reading of the same time still replaces the held
   one: an instance changes what it says under the same time (ADR 0089).
4. **No expired hourly part completes the hours of the Météo-France models.** `_france_bundle` and `_overseas_bundle` ask Open-Meteo's
   hourly part with `expired_fallback=False`: past its 6 hours, a part that cannot be read again (a failure, an open circuit, a used-up
   budget) gives nothing. The values it gives are then unknown, as when it fails cold: the UV index, the rain probability and the freezing
   level of the hours; overseas the past pressure and `medium_hourly`; in France the hours after the models (`rain_hourly`, `sky_hourly`,
   `temp_hourly`, `code_hourly`), the 3-hourly hours and the winds of the days it gives. Before, `fetch` handed back the expired entry
   without its stale flag, of whatever age, and a point showed the values of a series hours or days old as fresh; no field of the answer
   could say so without a change of the contract, so the values are left out rather than marked. The answer held while our own instance
   is late (`kept`) still stands in, as it does for every part (ADR 0039): it is at most `KEPT_ANSWER_GRACE_S` (30 minutes) past its 6
   hours. The point itself is still served by the models. The path of a point that Open-Meteo serves whole, outside the boxes of the
   models, where the hourly part is the point's own series, is not changed here.
5. **The cost and the reach of the hourly part, said as they are.** The part is kept 6 hours per cell when it answers; when it fails
   nothing is kept, so it is asked again at each full point of the cell (until the circuit of the collector opens). "One request more
   per cell and per 6 hours" (ADR 0040, amendment) is the cost of a part that answers, not a ceiling, and the "148 a day at most" of the
   description of #325, worked out from the misses of the gateway's cache, does not hold: a test reads two full points of one cell after
   the 6 hours, the gateway is asked once and the failing part twice. Overseas, `medium_hourly` goes to the web profile of
   `GET /v1/point` (`device_type=web`) and to `GET /v1/points` with `medium_range`, as everywhere, not to every full point; it starts after
   the last hour of the model, at the first 3-hourly step after +72 hours from the moment the part was read, so between +66 and +72 hours
   from now. With `elevation` AROME-OM is left aside (its route takes no altitude) and the whole overseas point is Open-Meteo's: none of
   the completion applies to it.

## Consequences

- With steady visitors the towns cost the 72 requests an hour ADR 0090 counted again, not 108. A visitor after a quiet day, or after a
  restart that read back an answer an hour old, still gets a read at once.
- A point whose hourly part fails past its 6 hours shows fewer values (`null`) instead of old ones, until the part answers again; the
  site, the card and the clients already treat these fields as optional.
- No field, type or route changes; no quota, ceiling or time to live.
- Left as they were, for a decision of their own: the same rule for the hourly series of a point Open-Meteo serves whole; a bound on the
  age of a town whose batch keeps failing; keeping who asked for the towns across a restart; keeping a failure of the hourly part for a
  while, so that a failing cell is not asked at each point. The first and the last are decided by
  [ADR 0094](0094-a-failing-hourly-part-is-kept-a-minute-and-no-point-gets-expired-hours.md), the two others by
  [ADR 0093](0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md).
