# `rain-six-models.npz`: the chance of rain of the next five days, learned on six models

Notice of the model read by `app/services/rain_six_models.py`. Learned and scored on 2026-12-25, away from the server. **In shadow: nothing of it is served** (ADR 0122).

## What it works out

The chance of at least 0.2 mm, and of at least 1 mm, in each three hours (UTC) of the next five days: one logistic regression a day ahead and an amount, ten in all. No trees: they were no better, and worse on the fifth day.

Its models: Météo-France (`meteofrance_seamless`, AROME then ARPEGE; up to the third day), ICON-EU (`dwd_icon_eu`; up to the fourth), then IFS (`ecmwf_ifs`), GFS (`ncep_gfs013`), AIFS (`ecmwf_aifs025_single`) and GEM (`gem_global`).

Its numbers, 37 with six models: the root of the rain of each model in these three hours, in those before and in those after; which models are missing; the share of the models with 0.2, 1 and 5 mm or more; the root of their mean, of their
median and of their highest, and how far apart they are; what they said a day earlier for the same hours (the root of their mean, and the share with 0.2 and 1 mm or more; not on the fifth day); the hour; the height of the place. Neither the
position nor the name of the station is one of them, **nor the day of the year**: three months cannot teach a season.

**Learned with holes**: each case was seen once whole, and once with one to all but one of its models taken away at random. A missing model takes the mean of those that are there, and is told as missing. What is not known of the hours before, of the
hours after or of the day earlier is taken from the three hours themselves.

## The file

`thresholds_mm`: the two amounts. For each day ahead from 1 to 5, `<ahead>/names`: the numbers, in the order they are given, checked when the file is read; `<ahead>/weights`, `(2, 1 + numbers)`: for each amount the constant, then the weight of each
number as it is (the learning works on numbers brought to the same scale; this was undone in the file).

`tests/fixtures/rain_six/control.npz` holds 1,000 cases drawn by the learning, half of them with models taken away, and its own chances: the code gives them again to a millionth.

## Data

- **Forecasts**: the runs of 00 UTC of 2026-09-22 to 12-24, read in [Open-Meteo](https://open-meteo.com/)'s archive of the runs (CC BY 4.0): AROME and ARPEGE, Météo-France (Licence Ouverte 2.0); ICON, Deutscher Wetterdienst (CC BY 4.0); IFS and AIFS,
  ECMWF (CC BY 4.0); GFS, NOAA ("can be used as desired"); GEM, Data Source: Environment and Climate Change Canada. No API that is closed to commercial use was read.
- **Stations**: Météo-France's hourly measures (Licence Ouverte 2.0) at 300 rain gauges of 95 departments, drawn at random; the three hours wholly measured only. About 210,000 cases a day ahead.

## Scores

By departments and dates kept out of the learning (five groups of each, blocks of ten days, three days left out on both sides). The file itself was then learned on everything, and has no score of its own.

Share of the alarms that were false, with as much rain found as by the rain Vigie serves; then the gain on the usual frequency (Brier score):

| | next three days | fourth day | fifth day |
| --- | ---: | ---: | ---: |
| 0.2 mm or more: what is served | 39.4 % | 48.1 % | 55.0 % |
| **this calculation** | **28.8 %** (0.420) | **39.7 %** (0.308) | **43.4 %** (0.244) |
| without ECMWF's IFS | 29.2 % | 40.5 % | 43.6 % |
| without ECMWF's AIFS | 28.9 % | 41.4 % | 46.8 % |
| without GEM | 29.3 % | 40.6 % | 44.4 % |
| without Météo-France | 29.2 % | | |
| 1 mm or more: what is served | 50.8 % | 60.7 % | 67.8 % |
| **this calculation** | **35.9 %** (0.435) | **48.7 %** (0.303) | **54.7 %** (0.230) |

On average, what is announced is 0.5 to 2 points away from what fell.

## Limits

- **One autumn only**: no winter cold, no summer storm. The rule of ADR 0122 judges it on 60 days of winter.
- Learned on the runs of 00 UTC. The server reads each model as it finds it at 4, 10, 16 and 22 h UTC: the turn of 10 UTC is the closest to the learning.
- What a model said a day earlier is missing in the learning for three cases in four on the third day for Météo-France, and always on the fourth for ICON-EU, which stop before: the same holds on the server.
- "Rain" is the amount in a gauge. Metropolitan France and Corsica only.
