# `near-stations.npz`: how much of the error of the stations around to carry over

Notice of the recipe read by `app/services/near_stations.py`. Learned and scored on 2026-12-25, away from the server. **In shadow: nothing of it is served** (ADR 0126).

## What it works out

What to add to the temperature of AROME HD, at the height of the place, 1 to 24 hours ahead. The error of a station is what it measured minus what was forecast. A place gets the mean of the errors of 10 stations within 150 km, each counting for
`exp(-km / 50) × exp(-height difference / 300 m) × exp(-difference of nearness to the sea / 0.3)`, the nearness to the sea being `exp(-km to the sea / 10)`. Five numbers (`near_stations.SIGNALS`) tell it: at the last hour, over the last 3, over the last 24, at the same hour of the day before, at that hour over 14 days. A straight
line for each hour ahead makes the correction.

## What is in the file

`names` and `coefficients` (a row an hour ahead: the five numbers and the constant); the 1,015 stations that are read: `station` (Météo-France's number), `lat`, `lon`, `alt_m`, `sea_km`, `judged` (the 150 where the correction is scored, neighbours of nobody), `kind` of those (`coast`, `mountain`, `plain`). The 865 others are all the neighbours of the 150.

## What the shadow stores

A file a turn, `near-stations-shadow/<day>/<turn>.npz`. Temperatures are whole tenths or hundredths, -32768 where there is none.

- `station`, `measured_tenths`, `forecast_tenths` (AROME HD), `aside`: the 24 hours that end with the turn, at the 1,015 stations;
- `judged`, `kind`, `neighbour` (their ten stations, 0 for none), `used` (which of them told their error of the hour of the turn);
- `arome_tenths`, `served_tenths`, `corrected_hundredths`, `signals_hundredths`, `reason` (a row of `reasons`): the 24 hours to come, at the 150;
- `read_utc` (when the forecast was asked, 0 if it was not read), `worked_out_utc`, `same_since_utc` (since which turn the forecast says the same), `seconds`.

## Data

- **Forecasts**: the runs of AROME HD, 2026-09-21 to 2026-12-20, each used from the time it was put online, read in [Open-Meteo](https://open-meteo.com/)'s archive of the runs (CC BY 4.0; Météo-France, Licence Ouverte 2.0).
- **Measures**: Météo-France's hourly files (Licence Ouverte 2.0), stations with 95 % of the hours.
- **Learning**: 1,630 stations, 2026-10-06 to 2026-11-14. The 150 were drawn at random (50 within 10 km of the sea, 40 at 800 m and above, 60 others), more than 15 km apart, and kept out.

## Scores

At the 150, 2026-11-20 to 2026-12-20, read once: the table of ADR 0126. Errors of more than 3 °C go from 7.6 to 4.6 % of the hours 1 to 3 hours ahead, from 9.0 to 8.0 % at 13 to 24.
Learned on the second period and scored on the first, the gain is 16, 6, 3 and 3 %: up to 6 hours it holds, past that it is small. With measures an hour older, 16 and 9 % instead of 20 and 11.

The code of the server on the inputs of the trial gives the same numbers to 0.000002 °C, and to 0.09 °C at most with the forecasts and the measures in tenths, as they are read there.

## Limits

- Learned and scored on one autumn: nothing on the summer, on storms, nor on a cold winter.
- The error is the one at a station, in the open: a street or the bottom of a hollow may do otherwise.
- Metropolitan France and Corsica only.
