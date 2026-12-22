# 0112. For four kinds of slow sources, an answer that just expired is served while it is read again

- Status: accepted
- Date: 2026-12-22

## Context

A collector keeps an answer for its lifetime. The first caller after that waits for the provider (`BaseCollector._fetch_ex`), and
so does everybody who joins the same request. For most sources that is a few hundred milliseconds. For some it is not.

Measured on the public instance over the 7 days before 2026-12-22 (the histograms of `/internal/metrics`):

| Route | Requests | Over 5 s | Over 30 s | The provider behind it |
|---|---:|---:|---:|---|
| `/v1/pollen-index` | 3,677 | 331 (9.0 %) | 80 | Atmo Data's WFS: 17.5 s on average, 6 of 29 reads over 30 s in a day |
| `/v1/stations/wind` | 22,246 | 1,312 (5.9 %) | 258 | nine networks asked together: the slowest decides (GeoSphere: 18 timeouts of 20 s in a day) |
| `/v1/soil-moisture` | 1,248 | 48 (3.8 %) | 1 | the SIM2 file of Météo-France, 11.5 s on average |

The pollen index and the soil moisture change once a day. The networks of stations publish every 6 or 10 minutes, and each reading
says when it was measured. In these cases the visitor waited for an answer that was, nearly always, the one already held.

## Decision

1. A collector may name a delay, `refresh_behind_s` (0 by default: nothing changes). For that long after the end of its lifetime, an
   answer is served **at once**, and the provider is read again behind the caller. One request is sent whatever the number of
   callers, as before; the next caller gets the new answer.
2. Four kinds of sources name one:

   | Source | Lifetime | Delay | Oldest answer served this way |
   |---|---:|---:|---:|
   | `atmo_pollen` | 1 h | 3 h | 4 h |
   | `meteofrance_sim` | 3 h | 3 h | 6 h |
   | the networks of stations of other countries (ADR 0065) | 10 min | 10 min | 20 min |
   | `meteofrance_obs` | 6 min | 6 min | 12 min |

3. **Never the warnings, the hazards, nor the weather of a point.** There the caller waits, as before: an answer a few minutes older
   can matter. `tests/test_refresh_behind.py` lists the sources that do it and fails when another one is added without this document.
4. **`stale` keeps its meaning.** An answer served this way is not `stale`: nothing failed. When the read behind it fails, the next
   answers say `stale` (where the route has the field: `/v1/soil-moisture` has none), still at once, and the circuit breaker counts the
   failures as before. A read refused by our own budget counts the same way for `stale`, not for the circuit. The failure is kept with
   the answer it could not replace, key by key: the list of stations of a network and its measures are two keys. While the reads of a
   key keep failing, nobody waits for one more failure. After hours without a caller, an old failure counts for nothing: the caller
   waits for a fresh answer.
5. Past the delay, on the first read after a start, and for a caller that asks for a refresh or refuses an old answer, nothing
   changes.
6. The reads served this way are counted apart: `vigie_api_provider_cache_requests_total{outcome="behind"}`.

## Consequences

- No request more to any provider: the read that a caller waited for is the same one, sent at the same moment.
- With few callers an answer can be older than before by the delay at most. The time of each station's reading is in the answer
  (`measured_utc`, `age_minutes`), and a reading that is too old still leaves the map.
- The first pollen read after a restart is still slow.

## Not chosen

- **The same for every source**: the lifetimes were chosen for each source with its evidence, and a warning must not be served late.
- **`GET /v1/events`** (386 of 2,981 requests over 5 s in the same week): it holds the official warnings. Its slowest reads are those
  of the registry of the WMO (94 of 7,931 requests over 10 s in a day), to be looked at on their own.
- **`GET /v1/water/levels`** (294 of 712 over 5 s): the readings are asked by place, so nearly every request is a first one. Keeping
  an expired answer would not help it.
