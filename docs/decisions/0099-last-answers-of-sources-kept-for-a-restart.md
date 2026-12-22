# 0099. The last answers of 22 sources are kept for a restart, and served stale up to a maximum age

- Status: accepted. The maintainer approved the proposal as it was written on 2026-12-19 at 20:44 UTC ("Oui, tel quel
  (Recommandé)": yes, as it is). Its four deviations are listed under "What the code adds to the proposal".
- Date: 2026-12-19

## Context

The answers of a collector are held in memory (`BaseCollector._cache`, `app/collectors/base.py`). When a provider fails, the
expired entry is served `stale` (ADR 0094). A restart (every deployment) empties that memory. If a source with no second provider
is down during a deployment, its answer is gone until it comes back: the warnings of its country become `unavailable`, and
`/v1/avalanches` answers 503. Only the weather of the towns (`towns_weather_readings`, ADR 0052), the rail travel of Great Britain
(`TravelStore`) and the map images (`VIGIE_MAP_IMAGES_DIR`) survive a restart today.

`get_health` reports on `_cache` and is the subject of ADR 0097: it must not change here.

## Decision

1. **Which sources**: the 22 sources of `KEPT_MAX_AGE_S` (`app/collectors/kept.py`). All have **fixed keys, never a position**:
   - France: `meteofrance_vigilance`, `meteofrance_vigilance_overseas`, `vigicrues_flow`, `meteofrance_bra`, `atmo_pollen`,
     `madininair_sargassum`, `asnr_nuclear_notices`;
   - elsewhere: `meteoalarm_atom` (also the fallback of Météo-France, the DWD, the KNMI, the SMHI and GeoSphere), `dwd_cap`,
     `knmi_warnings`, `smhi_warnings`, `geosphere_warnings`, `eccc_alerts`, `noaa_nws`, `metservice_cap`;
   - the avalanche bulletins `slf_avalanche`, `euregio_avalanche` and `nve_avalanche`;
   - `nhc_storms`, `jtwc_storms`, `tsunami_warning_centers` and `gdacs_global`.

   A key that holds a latitude and a longitude (`stations:48.85,2.35`) is never written, whatever the source (`names_a_position`).
   Such keys would write to disk the places the visitors asked about, and their number has no bound. The sources read by position
   (`vigieau`, `georisques`, `hubeau_*`), the weather and the forecasts (which have their own fallbacks), the earthquakes (two
   providers for each other) and the maps (already on disk) are left out.
2. **Where**: a table `collector_kept` in the database of the instance (`VIGIE_DB_PATH`, `vigie.db`). It has one row per
   (source, key), replaced at each new answer, with the columns `provider_id`, `cache_key`, `read_utc` (the wall-clock time of the
   read), `schema` (the name of the type written) and `value`. The value is the answer as JSON (pydantic `TypeAdapter` of the type
   the collector holds, the `T` of `BaseCollector[T]`) compressed with zlib. A storage with no file keeps nothing. Bounds: 2 MB
   compressed a row and 64 MB for the table. A row past either bound is not written, and a warning is logged.
3. **When it is written**: after each **fresh** answer of the provider, in a thread (`clock.run_blocking`). An answer whose
   content did not change (same SHA-256 as the last one written) is not written again. A stale answer is never written. The sizes
   of a real instance are read in the table itself: `SELECT provider_id, cache_key, length(value) FROM collector_kept` on its
   `vigie.db`. The first write of each key is also logged at the `INFO` level, which the default logging of the instance does not
   show: uvicorn configures only its own loggers, and the application's show from `WARNING` up (checked on 2026-12-19).
4. **When it is read**: **nothing at the start**. The copy is read only when the provider fails (error, open circuit, budget used
   up) **and** memory has nothing for the key, which happens only after a restart. A read of the copy is one SQLite query of a few
   milliseconds. The copy is then held in memory apart from `_cache` (`_kept_read`), so `get_health` counts nothing more than
   before (ADR 0097). A key with no copy that can be served is not read again. The first answer of the provider replaces the copy
   and ends it. After a restart, the first request still asks the provider.
5. **Always stale**: a copy read back is served through the existing `stale` path (`Fetched(stale=True, restored=True)`), even
   when it was read a minute before the restart. Its age is counted from `read_utc` (wall clock), not from the clock of the
   process: `fetched_age_s` of a vigilance coverage, and `hazards_sources_stale` of `/v1/point` for the hazard sources (#365).
   The clients already show `stale` as such.
6. **Maximum age** of a copy read back. Past it, the source is `unavailable`, as when nothing was kept:
   - warnings, storms, tsunamis, Vigicrues and GDACS: **6 h**. Météo-France issues its map at least at 06:00 and 16:00 and at
     each change; past 6 hours, the absence of an old warning says nothing useful;
   - avalanche bulletins (BRA, SLF, Euregio, NVE): **36 h**. One bulletin a day, valid until the next one;
   - Atmo pollens and Madininair sargassum: **48 h**. Their bulletins cover the day and the next two;
   - ASNR notices: **7 days**. They are published for weeks.

   These ages change nothing for memory: there, a stale answer is still served without limit while the process runs (the subject
   of ADR 0097), and #365 sets the ceilings of the hazard sources.
7. **On by default**, `VIGIE_KEPT_ANSWERS=0` turns it off. The test suite turns it off (`tests/conftest.py`), because all its
   tests share one database; `tests/test_kept_answers.py` turns it on, each test with a database of its own.

## What the code adds to the proposal

1. **What a collector holds apart is kept with its answer.** The NWS keeps its vigilances, the NHC, the JTWC and the tsunami
   centres keep their storms, forecasts and messages outside `_cache` (`last_vigilances`, `last_state`). A copy without them
   would give a hazard but no vigilance of the United States, and a storm with no track. Such a collector names the type of that
   state (`kept_state_type`), gives it (`_kept_state`) and takes it back with the copy (`_restore_kept_state`). A copy already past
   its maximum age at the restart gives back nothing, its state included.
2. **What pydantic does not write is written beside it.** The private attributes of a model (the shape of a warning's area,
   `Vigilance._shape`; the key that tells the same storm in two sources, `HazardAlert._event_key`) are written in the same row, a
   shape as WKB, and set again on the models read back, in the same order. Without them, a point inside a warning area read back
   would not be told of it. The SLF keeps its areas without their spatial index (`kept_type = SLFKeptFeed`), and builds it again
   when it reads the copy.
3. **A national copy gives way to MeteoAlarm.** MeteoAlarm stands in for Météo-France, the DWD, the KNMI, the SMHI and
   GeoSphere when they give no answer. A copy read back says `stale`, not `unavailable`, so it would have kept a fresh MeteoAlarm
   out. When MeteoAlarm answers, the national entry says `unavailable` with a note that its copy gave way, and MeteoAlarm's answer
   is served. When MeteoAlarm cannot answer either, the copy is served.
4. **The time of an unchanged answer moves.** When the provider keeps giving the same answer, only `read_utc` is updated, at most
   every 15 minutes (`TOUCH_EVERY_S`). Without that, a warning map unchanged for 8 hours and confirmed a minute before a restart
   would be read back as 8 hours old and not served. The age of a copy is therefore at most 15 minutes more than the truth, never
   less.

## Amendment of 2026-12-22: when the database is locked

On 2026-12-21, 40 s after a restart, the answers of 14 countries were not kept (`database is locked`), in two groups of 7 at 5 s
from each other: 7 writes waited in the 8 threads of the process, the whole `busy_timeout`, twice. Another writer held the lock for
about 10 s, on a disk with much more to write than usual. The likely one, not observed directly, is the first pass of the archive
of the warnings after a restart: it writes every warning in force again (about 2,700) and did so in one transaction.

- The archive writes 250 warnings a transaction and leaves the lock 120 ms between two. One pass at a time: two
  passes in batches could otherwise mix, and the older one put back the former text of a warning. An
  answer does not wait for the pass of another one.
- The kept answers are written one at a time (`KeptAnswers.keep`): one thread at most waits for the lock, and the
  other reads wait for their turn without a thread. An answer that finds the
  database locked waits in memory with those that come after it, the newest per key, and is tried again for about ten minutes,
  outside the read it comes from. A restart during that time loses it, as before.

## Measurements

No real source was read for this decision. The sizes below come from the answers recorded for the tests of each source: every
answer the 26 test files of these sources read (806 tests) was written and read back, and all 22 sources gave back the same answer,
private attributes and state included.

| Source | Keys in the tests | JSON (KB) | Compressed (KB) | Write (ms) | Read back (ms) |
|---|---:|---:|---:|---:|---:|
| `eccc_alerts` | 1 | 196.9 | 40.8 | 8.1 | 5.5 |
| `vigicrues_flow` | 1 | 96.7 | 40.6 | 7.9 | 4.9 |
| `knmi_warnings` | 1 | 139.3 | 38.2 | 10.7 | 6.3 |
| `smhi_warnings` | 1 | 116.8 | 36.6 | 5.9 | 4.1 |
| `nve_avalanche` | 1 | 324.3 | 33.0 | 7.1 | 3.9 |
| `geosphere_warnings` | 1 | 83.3 | 24.8 | 3.3 | 2.0 |
| `slf_avalanche` | 1 | 52.9 | 13.4 | 3.0 | 1.4 |
| `euregio_avalanche` | 1 | 455.5 | 10.9 | 9.9 | 8.8 |
| `dwd_cap` | 1 | 68.1 | 10.0 | 2.1 | 1.6 |
| `asnr_nuclear_notices` | 1 | 37.9 | 7.3 | 0.8 | 0.4 |
| `nhc_storms` | 1 | 21.5 | 6.9 | 2.0 | 1.0 |
| `noaa_nws` | 1 | 28.6 | 6.7 | 0.7 | 0.6 |
| `meteoalarm_atom` | 8 | 51.9 | 6.2 | 1.4 | 0.9 |
| `tsunami_warning_centers` | 1 | 9.5 | 1.8 | 1.8 | 0.5 |
| `meteofrance_bra` | 4 | 4.1 | 1.6 | 0.2 | 0.1 |
| `jtwc_storms` | 1 | 10.3 | 1.6 | 0.4 | 0.3 |
| `meteofrance_vigilance` | 1 | 5.2 | 1.0 | 0.2 | 0.1 |
| `metservice_cap` | 1 | 3.7 | 0.9 | 0.2 | 0.1 |
| `madininair_sargassum` | 1 | 4.8 | 0.7 | 0.2 | 0.2 |
| `meteofrance_vigilance_overseas` | 3 | 1.4 | 0.6 | 0.1 | 0.1 |
| `atmo_pollen` | 1 | 5.2 | 0.5 | 0.3 | 0.2 |
| `gdacs_global` | 1 | 0.6 | 0.4 | 0.1 | 0.0 |

The largest answer of each source, measured on one PC. The table would hold about 330 KB for these answers. A real instance has
more keys (about 38 MeteoAlarm countries, 36 massifs of the BRA) and can have larger answers (every alert of the United States on
a stormy day): the proposal estimated a few MB, and the table of a real instance gives the real figures (point 3). The bounds
(2 MB a row, 64 MB in all) are far above both.

## Consequences

- A deployment during the outage of one of these sources no longer turns it from `stale` into `unavailable` (or a 503), for
  6 hours to 7 days depending on the source. With no outage during a deployment, nothing changes: the answers are those of the
  provider, and the copy is only written.
- `vigie.db` and its nightly export grow by a few hundred KB to a few MB. A row is written at each change of an answer; between
  changes, at most one update of `read_utc` per key every 15 minutes (about 100 keys: at most about 400 small updates an hour).
- Each test of these 22 sources also checks that the answers it reads can be written and read back whole
  (`_answers_kept_whole` in `tests/conftest.py`). A private attribute of a type that cannot be written, or a model the reading no
  longer rebuilds, fails the tests of its source.
- `get_health` is unchanged: a copy read back counts for nothing in it, as when nothing was kept.

## Alternatives

- **A file of its own (`kept.db`)**: outside the nightly export and with no lock shared with the rest of the database. Not chosen:
  little data, and one file to back up and to read.
- **Reading every copy at the start**: the copies would be in `_cache` at once. Not chosen: it would change what `get_health`
  reports (ADR 0097) and would make a copy look like a fresh answer until its time ran out.
- **Keeping the keys that name a position**, for the points an instance watches: left for a later decision, because it writes
  the places asked about to disk.
