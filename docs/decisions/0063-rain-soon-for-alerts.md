# 0063. The rain soon at many places, for alerts

- Status: accepted. Builds on ADR 0050 (the radar of the Antilles extended by Vigie) and on the PIAF rain of `rain_nowcast`.
- Date: 2026-11-30

## Context

The Vigie app tells people about the official warnings of their saved places (the bells, served by vigie-web). The next step is
alerts on criteria, the first one being "rain in 12 minutes" at a saved place. The engine that sends them lives in vigie-web, next to
the bells: it holds the devices, the quiet hours and the history. It needs, every 5 minutes and for every place someone follows, the
rain of the next minutes and when it starts and stops.

What existed did not fit:

- `GET /v1/point` answers one place, with everything around it (hazards, marine, air).
- `GET /v1/points` answers 40 places, but reads the whole weather of each (current conditions, hours, days). Asked every 5 minutes
  for every followed place, it would read forecasts nobody looks at.
- Neither says when the rain starts or stops: each client reads the steps its own way.

## Decision

`GET /v1/rain/soon?at=lat,lon&at=…`, 1 to 100 places, answers for each place:

- `status`:
  - `ok` when its steps were read;
  - `outside` where no rain of the next minutes is read (only metropolitan France and Corsica, Martinique and Guadeloupe have
    one);
  - `unknown` when the place is covered but its rain cannot be read now (gateway down, run too old, not configured, the budget
    reached, a reading slower than 10 s). An `unknown` place has no step, and is never to be read as dry.
- The steps, as `rain_nowcast` of `/v1/point` reads them, with the same collectors, cells (0.01 degree) and caches:
  - Météo-France PIAF through the vigie-meteo gateway: twelve 5-minute rates from the current 5-minute boundary;
  - in Martinique and Guadeloupe, Météo-France's radar extended by Vigie (ADR 0050): six rates from the end of the latest image.
- What Vigie reads in them, named in `derived`:
  - `wet_now`: whether the step holding the time of the answer is wet;
  - `rain_starts_utc`: the start of the first wet step not yet over;
  - `rain_ends_utc`: the start of the first dry step after it, null when the rain lasts to the end of the steps;
  - `max_mm_h`: the highest rate of the steps not yet over.

**A step is wet above 0.7 mm/h.** Alone, such a step makes its quarter of an hour at least 0.06 mm once rounded to 0.01 mm as
`/v1/point` rounds it, above the 0.05 mm threshold of `rain_expected_60m`. So an alert built on this route never says "rain at 10:15"
in a quarter of an hour that the app, reading `/v1/point`, calls dry. 0.6 was the first idea and was not enough: 0.61 / 12 rounds to
0.05. The other way round is accepted: a drizzle spread over a quarter of an hour can be "rain expected" in `/v1/point` with no wet step
here (a missed light alert rather than a false one). The threshold is the answer's `wet_rate_mm_h`. The measures of the alerts will
tell whether it must change; it is not a query parameter, so that every client reads the same thing.

The answer is `Cache-Control: no-store`: it is read at a time (`generated_utc`) and its steps move every 5 minutes. The places are read
16 at a time.

## Consequences

- **No weather provider is asked.** A place costs what the rain of `/v1/point` costs there: a gateway call for a cell not read in the
  last 5 minutes (120 s in the Antilles), nothing otherwise. PIAF itself is read once per run by the gateway, whatever the number of
  places.
- **The budget is shared.** The PIAF points of the instance stay under `meteofrance_piaf` of `app/collectors/budget.py`: 3,000 every
  5 minutes, held to 2,700, for `/v1/point`, `/v1/points` and this route together. Beyond it, places are `unknown`. That is the
  ceiling of the distinct cells the alerts can follow on one instance. If it is ever reached, the next step is to read the whole PIAF
  map of a run from the gateway, as `GET /v1/shortterm/grid` already does for AROME-PI (ADR 0062), rather than raising the ceiling.
- **Commercial use**: PIAF is `not_verified` in `app/commercial.py`, like the rest of `rain_nowcast`. Nothing changes here; an app that
  charges for these alerts must settle it first.
- The engine of the alerts (vigie-web) decides what is news: a rain that starts after a dry spell, once per event, the quiet hours.
  This route only says what the steps hold. **Not for safety**, and not an official warning: a notification built on it says it is
  calculated by Vigie.
