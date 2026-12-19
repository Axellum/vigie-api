# 0094. A failing hourly part is kept a minute per cell, and no point gets expired hours

- Status: accepted. Completes [ADR 0091](0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md) (its points 4 and 5, and two of
  the questions it left for a decision of their own) and the amendment of 2026-12-18 of
  [ADR 0040](0040-point-hourly-weather-and-air-series.md) (the hourly part of Open-Meteo that completes a point in France and overseas).
- Date: 2026-12-19. Amended the same day after a review of #339: the failure is kept by the read that failed, not by a caller who
  joined it (point 1, "Kept by the read that failed").

## Context

Open-Meteo's hourly part (`OpenMeteoCollector.fetch_hourly`: 24 past hours, 72 ahead, the precipitation up to the 14th day) is read
for every full `GET /v1/point` (`compact=false`), for every place of `GET /v1/points`, and ahead of any visitor for the cells of the main
towns (`warm_point`, ADR 0087). It is kept 6 hours per cell when it answers. ADR 0091 left two things as they were:

1. **A failing part was asked again at each full point of its cell.** Nothing was kept when it failed, and the circuit of the collector
   does not stop it: the circuit is one for the three parts (now, daily, hourly), and every answer of another part closes it again.
   With nobody else asking, three full points of the failing cell opened the circuit, and for a minute every part of the collector was
   refused, the "now" part of every point Open-Meteo serves included.
2. **A point that Open-Meteo serves whole** (outside the boxes of the Météo-France models, or where they cannot be read) still asked the
   part with its expired entry as a fallback (`_fetch_weather_sources`, and `warm_point`). Past its 6 hours and failing, the part was
   served from that entry, of whatever age the cache held, and the answer said nothing of it: `weather_provider` "Open-Meteo",
   `fallback_used` false, since the current conditions and the days were read fresh.

Both were reproduced by tests that fail on `main` at `8c38d1a` (`tests/test_point_hourly_part_failure.py`), and measured by the same
scenarios run on both sides, with simulated answers and a simulated clock (requests for the hourly part of the cell asked):

| Full points of one cell while its part fails | `main` | Here |
|---|---|---|
| Paris (models), 10 within a minute, another cell read between two | 10 | 1 |
| Paris (models), 10 within a minute, nobody else | 3, then the circuit opens | 1, the circuit stays closed |
| Madrid (Open-Meteo whole), 10 within a minute, another cell between two | 10 | 1 |
| The same three, 10 points 10 s apart (90 s) | 10, 4 (circuit open), 10 | 2, 2, 2 |
| The same three, 60 points 10 s apart (10 minutes) | 60, 12 (circuit open), 60 | 10, 10 (circuit open), 10 |
| The same three, 60 points 60 s apart (an hour) | 60, 60 (circuit open), 60 | 60, 60 (circuit open), 60 |

After the ten full points of Paris with nobody else asking, a compact point of Madrid had no weather on `main` (the circuit was open and
MET Norway, the fallback, was down too in the test); it has Open-Meteo's here.

Over the 7 days before 2026-12-19, the public history of this source (`GET /v1/providers/open_meteo_hd/history`) counts 117,664 reads,
7 failures (timeouts) and one outage, all on 2026-12-18: failures are rare and short, and what matters is that one does not turn into a
request at each point, nor deprive the points longer than it lasts.

## Decision

1. **A read of the hourly part that could not be made is kept for the cell, for the delay of the collector's circuit**
   (`recovery_timeout_seconds`, 60 s for Open-Meteo; `_hold_hourly_failure`). Within it, the full points of that cell do not ask the part:
   they get what a failed read gives (no hours from it, or the expired entry for a caller that still accepts one). The first full point
   after the delay asks again; an answer ends the hold at once. A read that could not be made is a failure, a used-up budget, or an
   expired entry served in their place; the answer held while our own instance is late (`kept`, ADR 0039) is not one.
   - **Where**: in `fetch_hourly` only, per cache key (the cell, its altitude, and the model asked by its name in the Netherlands), not in
     `BaseCollector`. The hourly part is the only part read for each point whose failure leaves the point served; the other parts and
     the other sources fall back to another provider or to their own expired entry, and their circuit already does what this does.
   - **Kept by the read that failed**, not by its callers (`OpenMeteoCollector._upstream`). The read runs in a task of its own, shared
     by every caller of the cell (`BaseCollector` joins the requests in flight) and started in the context of the first one; it goes
     on when every caller is gone (a client that hung up), and its failure is kept all the same. As first merged (#339) a caller kept
     the failure in its own name: a visitor who had joined a read ahead of visitors kept it a minute although that read could not ask
     the public API, and a read whose callers were all cancelled kept nothing (both found by a review, pinned by two tests).
   - **Not kept** while the circuit is open (it already keeps every part from being asked until it ends, and a hold would outlast it),
     nor when the read that failed was made ahead of any visitor (`without_public_fallback`, the main towns): it asked our own instance
     only, so its failure says nothing of the public API, which a visitor's read may still ask. A visitor who joined that read goes
     without the hours, as before this decision, and keeps nothing either: the next one, a second later, may ask the public API.
   - **Why the delay of the circuit**: it is the existing answer of the collector to "how long is a failing source left alone", and it
     bounds both costs. A failing cell costs at most one read a minute instead of one per full point; a part that answers again is
     missing at most a minute longer than before (before, the next point read it). A cell asked once a minute or less gains nothing, as
     the last row of the table shows. The time to live of the "now" part (15 minutes) was weighed: at most 4 reads an hour per failing
     cell, but a failure of a few seconds would then cost up to 15 minutes without the hours of the points of that cell. No new constant.
2. **No point gets the hours of an expired hourly part served as fresh** (the rule of ADR 0091, point 4, for a point Open-Meteo serves
   whole). `_fetch_weather_sources` and `warm_point` ask the part with `expired_fallback=False`, as `_france_bundle` and
   `_overseas_bundle` do since ADR 0091: past its 6 hours, a part that cannot be read again gives nothing. The full point then has no
   `hourly` and no `pressure_history` (as when the part fails cold), and the values it gives elsewhere are left out with it: the
   series of the hours up to the 14th day (`rain_hourly`, `sky_hourly`, `temp_hourly`, `code_hourly`), the
   3-hourly hours (`medium_hourly`) and the winds of the days it gives; a place of `GET /v1/points` has no hours. The current conditions
   and the days are served as before. `warm_point` serves nothing (it fills the caches): the argument changes no answer there, and is
   set so that no caller of the service accepts an expired hourly part. The answer held while our own instance is late still stands in,
   up to `KEPT_ANSWER_GRACE_S` (30 minutes) past its 6 hours. No field could say that the hours are old without a change of the
   contract, so they are left out rather than marked.

## Consequences

- While the hourly part of a cell fails, its full points cost one read of the part a minute, not one each; a failure of one cell no
  longer opens the circuit of the whole collector within a minute when nobody else asks.
- A part that answers again is read again at most a minute after; for that minute, the points of the cell have what a failure gives.
- A point Open-Meteo serves whole shows no hours instead of old ones while its part is expired and failing; the site, the card and the
  clients already treat these fields as optional.
- Requests counted as cache misses: a full point within the hold counts a miss (or a stale read, for a caller that accepts the expired
  entry), with no request, as a read refused by an open circuit already did.
- No field, type or route changes; no quota, ceiling or time to live; the 6 hours of the part, the delay of the circuit and the grace of
  a kept answer are the existing ones.
- Out of this decision: the list of the towns and the minutes of their reads (ADR 0089, 0091, 0093); the quotas, ceilings and times to
  live; [#322](https://github.com/Axellum/vigie-api/pull/322) and [#323](https://github.com/Axellum/vigie-api/pull/323).
