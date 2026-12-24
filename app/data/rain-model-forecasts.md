# `rain-model-forecasts.npz`: the chances of rain, told of two rain forecasts

Notice of the model read by `app/services/rain_forecasts.py`. Learned and scored on 2026-12-24, away from the server. **In shadow: nothing of it is served** (ADR 0115).

## What it works out

The chances of at least 0.2 mm in the gauge in the half hours `0-30`, `30-60` and `60-90` minutes after the radar image: 300 trees each (scikit-learn, `HistGradientBoostingClassifier`,
two forests of 150 put end to end at half weight), copied into tables and read with NumPy alone.

37 inputs: the four chances of the first calculation (`rain-model.npz`), the age of the forecasts, then 16 numbers for each of the two models: the rain it gives in each of the three
half hours to come and in the one just past, as a mean within 3, 10 and 30 km of the place and as the highest block within 10 km. Their order is the one of `rain_forecasts.NAMES`.
Neither the position nor the name of the station is one of them.

## What the shadow stores

In the file of the first calculation: `chances_forecasts` (three bytes, `0-30`, `30-60`, `60-90`; divide by 200), `forecast_run` (the hour of the run, UTC seconds), `forecast_german` (whether
ICON-D2-RUC was there) and `seconds_forecasts`.

## Data

- **AROME-PI**, Météo-France (Licence Ouverte 2.0), and **ICON-D2-RUC**, Deutscher Wetterdienst (CC BY 4.0): the rain by 15 minutes, read in [Open-Meteo](https://open-meteo.com/)'s archive of the
  runs (CC BY 4.0), brought to blocks of 0.04 degree. ICON-D2-RUC from 2026-10-15 on only: before, its numbers are empty. The hours were checked against the DWD's own files.
- **Radar**: EUMETNET OPERA's composite (CC BY 4.0), from which the first calculation was worked out, and its chances set right for this radar by one line a question.
- **Stations**: Météo-France's 6-minute rains and hourly measures (Licence Ouverte 2.0).
- **Learning**: 2,069 moments of 92 days, 2026-09-21 to 2026-12-23, at 1,740 gauges, 60, 90 and 120 minutes after the hour of the run.

## Scores

By weeks and gauges kept out of the learning, from 2026-10-15 on (68 days, 860,000 cases a half hour, rain in 10.1 %). The file itself was then learned on everything.

| | 0-30 min | 30-60 min | 60-90 min |
| --- | ---: | ---: | ---: |
| False alarms when 65 % of the rains are found, without a forecast | 16.8 % | 27.7 % | 37.4 % |
| The same, with both | 14.9 % | 23.6 % | 30.6 % |
| Gain on the usual frequency (Brier score), without | 0.596 | 0.514 | 0.442 |
| The same, with both | 0.613 | 0.546 | 0.494 |

Outside ICON-D2-RUC: 20.6, 30.6 and 39.3 % of false alarms with both, the same as with AROME-PI alone.

## Limits

- **Provisional with Météo-France's radar**, the one the server uses: 37 moments of 2026-12-22 and 23, one weak episode. Its gain in Brier score there: 0.330, 0.265 and 0.218, against 0.324, 0.240 and
  0.179 for the first calculation; false alarms 60.4, 69.9 and 76.6 % against 61.2, 71.8 and 79.3 %. The shadow is there to measure this.
- One season only: no winter cold, no summer storm.
- Learned at three ages of the run, 60, 90 and 120 minutes at the image. On the server they go from 35 to 90 minutes, and up to 150 when a run is late or missing: under 60, about four images in ten, the
  trees were never tried. The scores of the shadow are to be read by age (`forecast_run`).
- Learned on the runs of 0, 3, 6... 21 h UTC, the ones the archive keeps; the server uses all 24.
- "Rain" is 0.2 mm in a gauge. Metropolitan France and Corsica only.
