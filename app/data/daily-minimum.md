# `daily-minimum.npz`: the lowest temperature of the next days, learned on four models

Notice of the model read by `app/services/daily_minimum.py`. Learned and scored on 2026-12-24, away from the server. **In shadow: nothing of it is served** (ADR 0116).

## What it works out

The lowest temperature a station measures from midnight to midnight in Paris, one, two and three days ahead. A straight line on the lowest of the 24 hourly temperatures of each of the
four models and on the place, then 100 trees of 15 leaves a day ahead that correct it.

The 13 numbers, in the order of `daily_minimum.NAMES`: the highest hourly temperature of the day for `meteofrance_seamless`, `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu`, brought to the
height of the place, then the lowest; then the place: its height, the distance to the sea, how far above the ground around it is within 2 and 10 km, how uneven that ground is. Neither the
position, the name of the station nor the season is one of them.

## What is in the file

`names`; `line` (a row a day ahead: the constant, the four minima, the place); `1/…`, `2/…` and `3/…`, the trees of each day, end to end, a leaf pointing to itself; and the 279 stations
where the shadow works: `station` (Météo-France's number), `lat`, `lon`, `alt_m`, `sea_km`, `above_2km_m`, `above_10km_m`, `rough_10km_m`.

## What the shadow stores

A file a turn, `daily-minimum-shadow/<day>/<turn>.npz`: `read_utc`, `station`, `day_utc` (the two midnights of each of the three days), `weather` (days, stations, the numbers above
without the place), `line` (the straight line alone), `minimum` (with the trees), `seconds`.

## Data

- **Forecasts**: the runs of 00 UTC, 2026-09-22 to 2026-12-19, read in [Open-Meteo](https://open-meteo.com/)'s archive of the runs (CC BY 4.0): AROME HD then ARPEGE (Météo-France, Licence Ouverte
  2.0), IFS (ECMWF, CC BY 4.0), GFS (NOAA), ICON-EU (Deutscher Wetterdienst, CC BY 4.0).
- **Measures**: Météo-France's hourly files (Licence Ouverte 2.0): the lowest temperature within each hour, not only at the round hours; doubtful values left out.
- **The ground**: Copernicus DEM GLO-90 (WorldDEM-90, DLR and Airbus, licence "Full, Free & Open"), in Open-Meteo's copy.
- **Learning**: 370,771 rows (a station, a day, a day ahead) at 1,400 stations, 2026-09-23 to 2026-12-21. Up to three stations of each department, drawn at random, were kept out: they are the
  279 of the shadow.

## Scores

Mean absolute error on the minimum, in degrees, for the file as it is (thresholds and leaves rounded). MF is `meteofrance_seamless`.

**At the 279 stations of the shadow**, kept out of this learning and of the choices below, over the same 87 to 89 days (the interval draws departments and weeks again). The first trial of
that day, which had settled that the minimum alone was worth learning, had read them:

| | MF | the line | the line and the trees | less error than MF (95 % interval) | plain (223 stations) | coast (15) | above 800 m (41) |
|---|---|---|---|---|---|---|---|
| next day | 1.36 | 1.23 | **1.09** | 20 % (16 to 24) | 1.32 → 1.04 | 1.42 → 1.09 | 1.57 → 1.38 |
| in two days | 1.59 | 1.37 | **1.21** | 24 % (19 to 30) | 1.56 → 1.16 | 1.62 → 1.25 | 1.71 → 1.49 |
| in three days | 1.88 | 1.51 | **1.35** | 28 % (22 to 35) | 1.87 → 1.31 | 1.86 → 1.33 | 1.92 → 1.57 |

**At the 1,400 others**, whole departments and whole periods of nine days kept out in turn, three days left empty on each side: 1.44 → 1.20, 1.66 → 1.33 and 1.97 → 1.50 degrees, 17, 20 and
24 % less than MF. The trees take 7, 7 and 5 % off the error of the line, each interval on the right side.

**What was tried, on the same rows** (next day, in two days, in three days): these trees 1.199, 1.333, 1.502; with the rain and the wind 1.194, 1.326, 1.495; 500 larger trees 1.187, 1.322,
1.500; those with ECMWF's AIFS as a fifth model 1.161, 1.282, 1.442.

## Limits

- Learned on one autumn. Checked, and only checked, on a year of Open-Meteo's archive of previous runs at 86 stations, their departments left out: the error goes from 1.60 to 1.15, 2.40 to
  1.33 and 2.51 to 1.39 degrees in spring, from 1.94 to 1.24, 3.56 to 1.45 and 3.78 to 1.51 in summer. In that archive MF is far too warm on summer nights from the second day on: how
  much of it is in what the gateway serves is not known.
- Not to be trusted yet on a summit: at the highest station of the shadow (2,880 m), on the first turn that was tried, the result was warmer than all four models on the three days.
- Learned on the runs of 00 UTC read at that hour. On the server the runs are of any hour, and AROME covers more or less of the second night: the scores are to be read by turn.
- The error is the one at a station, in the open: not in a courtyard nor at the bottom of a hollow.
- Metropolitan France and Corsica only.
