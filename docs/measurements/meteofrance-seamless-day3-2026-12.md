# `meteofrance_seamless` at day 3: daily minimum and maximum against observations (December 2026)

A measurement and a proposal, not a change: `/v1/point` still serves `meteofrance_seamless` for the days it covers (today and
the next three, `app/collectors/meteofrance_weather.py`). Which model to serve is the maintainer's decision.

## Why

A review of the MOS bench (ADR 0107) found, at day 3, a mean absolute error on the daily minimum of 2.18 °C for
`meteofrance_seamless` against 1.76 °C for Open-Meteo's `best_match` (12 stations). That bench compared climatological
windows (18-06 UTC for the forecast minimum, 18-18 UTC for the observed one), not the local day `/v1/point` serves. This
note measures again on what the API serves.

## Method

- **Forecasts**: Open-Meteo previous-runs API (`previous-runs-api.open-meteo.com`, read on 2026-12-21), hourly
  `temperature_2m_previous_day1` and `_previous_day3` for `models=meteofrance_seamless` and for `best_match`, at the
  station's coordinates (the same coordinates and model elevation for both). `previous_dayN` gives, for each hour, the run
  issued about N days before that hour: a local day mixes runs 72 to 95 hours ahead at day 3 (24 to 47 hours at day 1).
- **Daily values as served**: minimum and maximum of the 24 hourly values of the local day (Europe/Paris, 00 to 24 h), which is
  how Open-Meteo builds `temperature_2m_min` / `temperature_2m_max` with `timezone=auto`, the request `/v1/point` sends.
- **One truth for both models**: Météo-France hourly observations (`H_<dept>_latest-2025-2026.csv.gz`, base climatological
  data, Licence Ouverte), temperature `T` at the hour, the same 24 local hours; values flagged doubtful (quality 2) left out.
  A variant uses the hourly extremes `TN` / `TX` (the true minimum and maximum of each hour); it changes the levels, not the
  conclusion.
- **Same days for both**: a station-day is kept only when the observation and the four forecast series have all 24 hours.
- **Stations**: 12 synoptic stations (Paris-Montsouris, Lyon-Bron, Marignane, Nice, Brest-Guipavas, Strasbourg-Entzheim,
  Toulouse-Blagnac, Bordeaux-Mérignac, Lille-Lesquin, Bastia, Chamonix, La Rochelle-Île de Ré), 2025-12-15 to 2026-12-10,
  4 319 station-days. **At 4 of them (Brest, Marignane, Bordeaux, La Rochelle) `best_match` returned exactly the
  `meteofrance_seamless` series** (100 % of hours identical, at day 1 and day 3), so they cannot tell the two apart; the
  figures below are for the **8 other stations, 2 876 station-days**.
- **Uncertainty**: 95 % interval of the paired difference of absolute errors, bootstrap over blocks of 21 consecutive days
  (2 000 draws, all stations of a block drawn together).

## Results (8 stations, truth = hourly `T`, local day)

| | `meteofrance_seamless` MAE (bias) | `best_match` MAE (bias) | MAE difference (95 % interval) |
|---|---:|---:|---:|
| Daily minimum, day 1 | 1.31 °C (+0.55) | 1.37 °C (+0.79) | −0.05 °C [−0.14 ; +0.04] |
| Daily minimum, day 3 | **2.18 °C (+1.29)** | 1.58 °C (+0.49) | **+0.60 °C [+0.31 ; +0.91]** |
| Daily maximum, day 1 | 1.16 °C (−0.12) | 1.09 °C (−0.27) | +0.07 °C [+0.01 ; +0.13] |
| Daily maximum, day 3 | **1.79 °C (−0.25)** | 1.40 °C (−0.59) | **+0.39 °C [+0.27 ; +0.53]** |

- With the true hourly extremes as truth: minimum at day 3 +0.66 °C [+0.34 ; +1.00], maximum at day 3 +0.31 °C
  [+0.16 ; +0.45]; day 1 not significant.
- With all 12 stations (the 4 identical ones included): minimum at day 3 2.05 against 1.65 °C, +0.40 °C [+0.21 ; +0.61];
  maximum at day 3 +0.26 °C [+0.18 ; +0.35].
- By station, day 3: `meteofrance_seamless` is worse at 7 of the 8 stations for the minimum (Lyon-Bron 2.54 against 1.31,
  Strasbourg 2.53 against 1.28) and 7 of 8 for the maximum; it is better at Chamonix for the minimum (3.92 against 4.09) and
  at Bastia for the maximum (0.99 against 1.07).
- By season, minimum at day 3: winter 1.77 against 1.65, spring 1.92 against 1.57, **summer 3.01 against 1.57**, autumn 1.98
  against 1.52. The day-3 minimum of `meteofrance_seamless` (ARPEGE beyond AROME's ~51 hours) runs warm (+1.29 °C on average).

## Verdict

**Confirmed**: on the local day the API serves, at day 3, `meteofrance_seamless` is worse than `best_match` on the daily
minimum (about +0.6 °C of mean absolute error, 38 % more) and on the daily maximum (about +0.4 °C, 28 % more), with
intervals well clear of zero. At day 1 the two are level.

## Proposal (not applied)

Serve the minimum and maximum temperature of **day 3** from `best_match` (Open-Meteo's public API), keeping
`meteofrance_seamless` for today, day 1 and day 2. `merge_france_bundle` already receives `best_match`'s days for every
point in France (`public_daily`), so this costs no extra request; the weather code, rain and wind of day 3 would need the
same measurement before moving with them.

Before deciding:
- **Day 2 is not measured** (`previous_day2` was not in the bench). A day-2 answer served in the afternoon uses runs about 48
  to 72 hours ahead, partly ARPEGE: measure it the same way.
- `best_match` is a moving blend chosen by Open-Meteo; at 4 of these 12 points it is `meteofrance_seamless` itself. The gain
  holds where they differ; it says nothing of a point where they are equal.
- One year, 8 effective stations, one mountain station; the bias of `meteofrance_seamless` at day 3 is strongest in summer.
- Commercial use of Open-Meteo's public API needs its paid plan (already the case for the days after day 3).
