# 0075. The gusts and hail soon at many places, for alerts

- Status: accepted. Builds on ADR 0031 (AROME-PI's short term of a point) and on ADR 0063 (the rain soon, the same idea for PIAF).
- Date: 2026-11-30

## Context

The alerts of the Vigie app (vigie-web) already tell the rain about to start (ADR 0063), a good slot at a spot and the fresh snow of
a ski area (ADR 0074). The next ones are "strong gusts" and "hail possible" at a saved place, within the next 6 hours, from
Météo-France's AROME-PI model. The engine of the alerts needs, every few minutes and for every place someone follows, the gusts and the
hail diagnostic of the next steps.

What existed did not fit:

- `short_term` of `GET /v1/point` has them, for one place, with everything around it (hazards, marine, air).
- `GET /v1/points` reads the whole weather of 40 places and has no `short_term`.
- `short_term` gives levels with thresholds of our own for the gusts (60 and 90 km/h), while the alerts let each person choose
  theirs (70 km/h by default).

## Decision

`GET /v1/gusts-hail/soon?at=lat,lon&at=…`, 1 to 100 places, answers for each place:

- `status`:
  - `ok` when its steps were read;
  - `outside` where AROME-PI is not read (outside the box of metropolitan France and Corsica, or off the model's map: the gateway
    answers 404);
  - `unknown` when the place is covered but its steps cannot be read now (gateway down, budget reached, a reading slower than 10 s,
    or a run so old that every step is past). An `unknown` place has no step, and is never to be read as calm.
- The steps not yet past, as `short_term` of `/v1/point` reads them, with the same collector, cells (0.05 degree) and cache (5
  minutes): the end of each 15 minutes, its strongest gust (km/h) and its hail diagnostic (kg/m2), each the worst of a block of about
  4 x 3 km; and `run_utc`, the run they come from.
- What Vigie reads in them, named in `derived`: the strongest gust and the end of the first step that reaches it, the hail level with
  Météo-France's thresholds (`small_hail` from 8 kg/m2, `hail` from 16, as `short_term`), the highest diagnostic, the end of the
  first step with small hail or more, and the horizon.

**No threshold on the gusts in the answer.** The engine compares the steps with the threshold of each rule, so a person who asks
80 km/h and one who asks 60 km/h read the same answer, and the threshold can change after the measures of the alerts without a change
here. The hail thresholds are Météo-France's own (its diagnostic of the type of precipitation) and are given in the answer
(`hail_small_kg_m2`, `hail_kg_m2`).

**How old a run may be is the client's choice.** The steps already past are left out, so an old run has fewer steps; `run_utc` says
which run it is. A run is made every hour and published about 20 minutes later: Vigie's alerts pause a place whose run is older than
2 h 30 (one run missed by the gateway is tolerated).

The answer is `Cache-Control: no-store`: it is read at a time (`generated_utc`). The places are read 16 at a time.

## Consequences

- **No weather provider is asked.** A place costs what `short_term` of `/v1/point` costs there: a gateway call for a cell not read in
  the last 5 minutes, nothing otherwise. AROME-PI itself is read once per run by the gateway (120 requests an hour), whatever the number
  of places.
- **The budget is shared.** The AROME-PI points of the instance stay under `meteofrance_shortterm` of `app/collectors/budget.py`:
  3,000 every 5 minutes, held to 2,700, for `/v1/point` and this route together. Beyond it, places are `unknown`. That is the ceiling
  of the distinct cells (0.05 degree, about 5 km) the alerts can follow on one instance. If it is ever reached, the next step is to
  read the gusts and the hail of a whole step from the gateway's map (`GET /v1/shortterm/grid` already gives its rain, ADR 0062).
- **Commercial use**: AROME-PI is `allowed` in `app/commercial.py` (Licence Ouverte 2.0). Nothing changes here.
- The engine of the alerts (vigie-web) decides what is news: an episode told once, the threshold of return, the quiet hours. This
  route only says what the steps hold. **Not for safety**, and not an official warning: a notification built on it says it is
  calculated by Vigie from a model.
