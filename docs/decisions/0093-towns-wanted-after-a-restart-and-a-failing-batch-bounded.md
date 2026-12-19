# 0093. Who asked for the towns is kept across a restart; a town whose batch misses two reads is served without weather

- Status: accepted. Amends [ADR 0089](0089-towns-weather-rain-of-three-hours-every-15-minutes.md) and
  [ADR 0091](0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md) (the weather of the towns, `GET /v1/towns/weather`): two of
  the points ADR 0091 described as they were and left for a decision of their own.
- Date: 2026-12-19

## Context

ADR 0091 (point 2) said what a restart and a failing batch do, without changing them:

- the scheduler reads the list at 7 and 47 past only for a list a visitor asked for within the last day (`wanted`, `WANTED_S`). Who asked
  (`last_asked_utc`) was kept in memory only, set by a visitor's request (`answer`). A restart read back the readings of the last day
  but not who asked, so the first read after it waited for a visitor;
- a batch that keeps failing left its towns their last reading, of any age, each with its own `time_utc`, while `stale` follows the
  newest reading of the answer: an answer could say `stale: false` with rows a day old.

The first was seen on the public server on 2026-12-19: restarted at 06:05 UTC on `8c38d1a`, it answered `/v1/health` at 06:11 and
06:19 UTC with `towns_weather.last_refresh_utc` `null` and `generated_utc` 05:47 (the answer read back from disk): no read at 06:07.
Every deployment is a restart.

## Decision

1. **Who asked is kept across a restart.** `last_asked_utc` is written to `towns-weather.json` with the readings, by the same write
   (`_save`, at the end of each read), and `restore` reads it back when it is less than `WANTED_S` (a day) ago. After a restart the
   scheduler reads at the next of 7 and 47 past without waiting for a visitor; a list nobody asked for within a day is still not read.
   - A file of an earlier version has no such field: who asked stays unknown and the first read waits for a visitor, as before, once;
     the next read writes the field. A value that is not a finite number is left aside the same way; the readings of the file are read
     back in both cases.
   - A time to come (a clock set back) is taken as now, so a bad value never makes the list wanted for more than a day.
   - It is written at each read, not at each request (which would write the disk for every visitor): a restart forgets the requests
     since the last read, 40 minutes at most, so the list stops being read up to 40 minutes sooner, never later.
2. **A town whose batch misses two reads in a row is served without weather.** A reading more than `STALE_S` (an hour) older than the
   end of the read that made the answer (`generated_utc`) is served as a town no reading reached: columns 7 to 16 of its row are `null`
   together, as the contract already says of such a town (`source` `null` included). The row stays, with its node (`grid_lat`,
   `grid_lon`), `count` is still every town of the list, and `read_count`, `oldest_time_utc` and `sources` count the rows served. The
   reading stays held, in memory and on disk (`towns_weather.read` of `GET /v1/health` counts it), so that an instance that answers an
   older time still does not take the town back in time (ADR 0091, point 3); the next reading that reaches the town is served again.
   - **The bound is `STALE_S`, the hour of `stale`, with the same margins.** Read at 7 and 47 past (a read takes the quarter hour of
     Open-Meteo's `current` it falls in, and lands about two minutes later), a town that missed one read is 49 minutes old at most when
     the next read lands, one that missed two is 64 or 69 minutes old. The answer is `stale` once a read was missed for the same
     reason (ADR 0089, third change). So a town keeps its weather through one missed read and loses it at the second.
   - **The age is taken at the read, not with the clock.** Between two reads the answer and its entity tag change only with `stale`, as
     the contract says; a restart serves the same rows (the time of the read is written with them).
   - **What a client gets.** While the answer is not `stale` its newest reading is less than an hour old, and so is the read that made
     it (a reading is never later than its read): no row served is two hours old. A batch that fails once does not blink.
   - Without the scheduler (reads on request only, `REFRESH_S`) the same rule holds: a reading more than an hour old at a read is not
     served, whatever the number of reads it missed.
3. Not changed: `STALE_S`, `WANTED_S`, `REFRESH_S`, `READ_MINUTES`, the list of the towns, the requests a read takes, the quotas, the
   ceiling of `towns_weather` and every time to live. No field, type or route of the answer changes; the descriptions of `stale`,
   `read_count`, `source` and of a failing batch in the contract page say the new rule. The schema's description of `stale` said 30
   minutes; it says an hour, the value since ADR 0089's third change.

### Options for point 2

| Option | Why not |
|---|---|
| Leave the town out of `towns` | `count` is "every town of the list, always" in the contract; a row that comes and goes changes it |
| Keep the old values, bounded by `WANTED_S` (a day) | A day-old "now" under `stale: false`; the site already drops a row past 2 hours (`TOWNS_NOW_MAX_AGE_S` of vigie-web), so it would bound nothing a map shows |
| `null` once a reading is `STALE_S` old by the clock | The answer and its tag would change with the clock between two reads; a batch that misses one read would lose its weather for the minutes before the next read; and when every batch fails at once, a `stale` answer would hold no value at all, which changes what `stale` means |
| `null` once a reading is `STALE_S` behind the newest reading | Two missed reads put a town exactly 60 minutes behind (07:00 against 08:00, 07:45 against 08:45): the rule would turn on an equality |
| **`null` once a reading is `STALE_S` older than the read that made the answer** | Chosen: one missed read 49 minutes at most, two 64 or 69, the margins of `stale`; nothing moves with the clock |

## Consequences

- After a deployment the first read of the towns is the scheduler's, at the next of 7 and 47 past (40 minutes at most), whether a
  visitor comes or not. It is a read the scheduler makes anyway: the 72 requests an hour of ADR 0090 do not change.
- A batch that fails twice in a row takes its towns off the maps of the site an hour sooner than the site itself would (it drops a row
  2 hours old): `townsNowFromApi` of vigie-web leaves out a row without a temperature, and the page reads that cell through
  `/data/towns.json`, as for a town the list does not hold. How often that happens on the public server is not measured.
- Left as they were (ADR 0091): the rule of the hourly part for a point Open-Meteo serves whole, and a failing hourly part asked again
  at each full point.
