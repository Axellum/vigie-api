# 0039. Open-Meteo for the world: a self-hosted instance first, the public API as a fallback

- Status: accepted
- Date: 2026-11-22
- Number: given by `scripts/prochain_adr.py` on 2026-11-22.

## Context

Outside France the forecast, the sea, the surf spots and the air quality come from the public Open-Meteo API, whose free
plan allows 10,000 calls a day (`OPEN_METEO_QUOTA`). The more places the site and the screens follow, the closer the API
gets to that ceiling, and the free plan is for non-commercial use only.

Open-Meteo publishes its model data in a public bucket (CC BY 4.0) and its server as open source (AGPLv3): the same
answers can be served by an instance of our own. Measured on 2026-11-22 on a small ARM virtual machine (4 cores, 24 GB):

| | |
| --- | --- |
| Disk | about 83 GB for a pruned set of models (ECMWF IFS 9 km, GFS, the GEFS and ECMWF ensembles, CAMS, ICON-EU and D2, and regional models of North America, Japan and northern Europe) plus the 90 m terrain |
| Continuous sync | half a core, about 500 MB of memory |
| Speed | about 7 requests a second from the disk, 790 to 840 once the data is in memory |
| Quality | 0.99 °C mean error of the temperature at 49 airports (METAR), against 0.97 °C for the public API |

The instance can still stop, lag behind a run, or lack a model the public API has (GloFAS for the floods is not in the
bucket).

## Decision

1. Every Open-Meteo URL can point to a self-hosted instance: `VIGIE_OPEN_METEO_FORECAST_URL` and
   `VIGIE_OPEN_METEO_MARINE_URL` (already there) and `VIGIE_OPEN_METEO_AIR_QUALITY_URL` (new). The flood API stays public.
2. When such a URL is set, the request goes to the instance first (`app/collectors/open_meteo_hosts.py`). It is not counted
   in the public quota.
3. The same request goes to the public API, counted as before, when the instance cannot be reached in 5 seconds (2 seconds
   to open a connection, tried once more; it is then left aside for 15 seconds, 60 until 2026-11-24), answers an error or no
   JSON, or answers without a single value. The public API is the
   fallback, not a second source: the answer used is one or the other, never a mix.
4. `VIGIE_OPEN_METEO_PUBLIC_FALLBACK=0` turns the fallback off (for a test of the instance alone).
5. The credit stays "Open-Meteo" (CC BY 4.0): the data is theirs. The server runs unmodified, so the AGPLv3 asks nothing more
   of this API.

## Consequences

- The public quota is spent only on the fallbacks; with no URL set nothing changes.
- A place the instance answers with nulls (a model it does not sync) costs one request to each.
- The counters `self_hosted_calls` and `public_fallbacks` of each collector say how often the fallback is used (in memory,
  not in the health answer yet; in it since the amendment below).

## Amendment (2026-11-30): a late instance hands back the answer already held

**Seen on the server on 2026-11-30.** The API asked the public API 69 times between its restart at 08:24 and 10:02, none
between 10:02 and 10:16 (times as read on the server). The only fallbacks in its log were 6 reads of the world instance that timed out between 08:50:07
and 08:50:10, just after the instance rewrote a run of ECMWF IFS (45.6 GB in 17 minutes, then GFS until 08:48): the first reads
of a new run are cold. Each timeout set the instance aside for 15 seconds, and every request of those seconds went to the
public API (the fallbacks on an answer without data are logged at a level that was off, so they could not be counted). Outside
those minutes the instance answered 40 random points in 0.18 s (median), 0.63 s at most.

**Decision.** Point 3 changes for a request that the instance does not answer:

1. A read that times out once the connection is open is **late**, not unreachable: the instance is set aside only after
   `SELF_HOSTED_LATE_BEFORE_PAUSE` (3) late reads in a row, then again at each late read until it answers. A failed
   connection still sets it aside for 15 seconds at once.
2. When the instance is late, unreachable or set aside, the answer the collector already holds for the same request (its
   cache entry) is served instead of asking the public API, as long as it expired less than `KEPT_ANSWER_GRACE_S` (30 minutes)
   ago. It is served **stale**, like an expired entry when the call budget is used up (`Fetched.kept`; the forecast says
   "Open-Meteo (stale cache)"), whatever the caller says about stale values, and it is not a failure of the provider (the
   circuit breaker does not see it: the instance is ours). The entry is not refreshed, so the next read asks the instance again.
3. For the weather of a point, such a held answer is kept as it is: MET Norway, whose product has no UV, no gusts, no 15-minute
   rain and no rain probability, is not asked to replace it (it still is when the budget is used up).
4. The public API is still asked, as before, when nothing recent enough is held, and when the instance answers an error, no
   JSON, or no value at all: those answers say something about the place or the model, not about a slow minute.
5. Each Open-Meteo collector reports its counters since the start in `GET /v1/health` and `GET /v1/providers`
   (`self_hosted`: requests sent to the instance, late, unreachable, held answers served, public requests and their reason:
   `late`, `unreachable`, `set_aside`, `error`, `no_data`), summed in `providers_summary.self_hosted_open_meteo`.

**Not measured.** How long the cold minutes last after a sync (one burst seen, at 08:50), so the 30 minutes of grace is chosen,
not measured: `public_fallback_reasons.late` and `set_aside` in the health say how often a request still went public because
nothing recent enough was held. The timeout of 5 seconds is unchanged: a longer one would make every visitor of those minutes
wait longer, for an answer that is held anyway.

**Consequence.** In those minutes a visitor gets the answer of the previous refresh (the current conditions are at most 45
minutes old, their lifetime being 15), marked stale, rather than the public API's. The public fallback stays on
(`VIGIE_OPEN_METEO_PUBLIC_FALLBACK`); turning it off is a later step, once the counters have been read on the server.
