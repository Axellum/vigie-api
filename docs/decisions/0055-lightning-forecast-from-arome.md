# 0055. The lightning forecast of Météo-France's AROME model around a point, and the sky by level in the card

- Status: accepted. Adds `storms` to `GET /v1/point` (France only, optional) and two places of the Home Assistant card
  ([ADR 0042](0042-home-assistant-weather-of-the-place-and-card.md)): the 48-hour block of the Details page and the rain tile of the home
  page. The official thunderstorm warnings (`nearby_hazards`) and the probabilities of PE-AROME ([ADR 0032](0032-ensemble-probabilities-from-meteo-france.md))
  are unchanged.
- Date: 2026-11-29

## Context

Vigie told the rain, the wind and the official warnings, but not **when a storm may come** outside a warning: the PE-AROME line
"Orage" of the card is the share of members whose radar reflectivity passes 40 dBZ, a strong shower as much as a storm. The AROME API
of Météo-France's portal, already read for the rain and wind maps with the same key, offers more. Read on 2026-11-29 (`DescribeCoverage`
and one file of each):

- `LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___<run>_PT1H`: the lightning strike density the model forecasts,
  cumulated over each hour, per km2 (GRIB2 discipline 0, category 17, number 4, an accumulation of one hour). The grid of France at 0.025
  degree (37.5 to 55.4 N, 12 W to 16 E), one file of about 1.4 MB per hour; a run every 3 hours, to +51 hours, served 2 h 30 to 4 hours
  after its hour. An average over 3 hours exists too; the hourly one is enough and finer.
- `CONVECTIVE_AVAILABLE_POTENTIAL_ENERGY` (CAPE, J/kg): the energy a rising parcel of air would find. A condition of a storm, not a
  forecast of one: high CAPE often brings nothing.
- The low, middle and high cloud cover. Vigie already serves it, hour by hour, from Open-Meteo (`hourly[].cloud_*_pct`): nothing to read.

The WCS cuts a box, but a box is a request: one per point and per hour would cost the 50 requests a minute of the key at once. The
grid of France read once per run costs about 50 requests and serves every point.

Owner's choice (2026-11-29, four sketches on the real card): **A**, in the 48-hour block of the Details page, a band of the sky (three
rows: high, middle, low clouds) above the columns and a bolt on the stormy hours; **C**, on the home page, the rain tile says when a
storm may come within a day, and the columns of the 24 hours carry a bolt.

## Decision

1. **A collector reads the hourly lightning of the newest run served** (`meteofrance_lightning`), one file per hour of the next 48,
   2 seconds apart (30 a minute at most, under the 45 the budget of the key leaves, shared with the maps). It tries the newest run that
   may be out, then the two before; a run that answers 404 is not asked again for 15 minutes. The hours already read of a run are kept,
   so a new hour costs one request. Nothing is asked until a point in France is.
2. **The grid is kept in blocks of 0.1 degree** (the largest value of 4 x 4 points), about 10 MB for 48 hours. A file whose parameter,
   accumulation, grid or run is not the expected one is refused.
3. **A point gets the largest value of its block and the eight around** (an area of about 30 km), per 100 km2, for each hour not
   entirely past. A storm is a small thing that moves: the value at the exact node would miss most of them, and the model does not
   place them to a few kilometres.
4. **Levels of ours**: `possible` from 0.1, `likely` from 1, `strong` from 5 strikes per 100 km2 in the hour. `next_24h` gives the first
   and last hours of the next 24 at `possible` or above and the peak. These thresholds are **not calibrated**: at the end of November
   there was no storm to compare them with (the largest value over France of the hour read, 18 UTC of the run of 06 UTC on 2026-11-29, was 0.08 per 100 km2, in the Gers). To be read
   again on the first storms of spring.
5. **A model forecast, never a warning**: `storms` is never part of `local_alert_level`, its note and its credit say so, and the warnings
   of Météo-France stay in `nearby_hazards`. Outside the domain of AROME, without a key, or before a first run is read, `storms` is
   null. The compact profile keeps `next_24h` without the hours.
6. **CAPE is not read.** Neither sketch chosen uses it, and an energy is hard to say in a short sentence without overselling it; the
   lightning of the model already includes the storms CAPE would let happen.
7. **The card**: on the Details page, the 48-hour block gets the band of the sky (from the hourly cloud cover already served) and a bolt
   on each hour at `possible` or above (pale yellow, yellow, orange by level). On the home page, a storm in progress, or a storm within
   24 hours when no rain comes within the hour, turns the rain tile into a storm tile ("Storm possible tomorrow, from 09:00 to 16:00",
   the peak and its value); the columns of the 24 hours carry a bolt. Without `storms` (outside France, an older API), the card is as
   before.

## Consequences

- A household in France sees a day ahead when the model puts lightning near them, and the sky by level for two days.
- About 400 requests a day of the key of Météo-France when points in France are asked; none otherwise.
- Not measured, so not claimed: how often a storm the model forecasts happens within 30 km; whether the levels fit the storms of
  summer. Until then the card says "possible" and "likely", not "storm".
- To reopen: the thresholds after a season of storms; CAPE if a clear way to show it is found; the lightning on the map.
