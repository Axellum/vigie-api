# `rain-model-together.npz`: the chances of rain, told of the three additions at once

Notice of the model read by `app/services/rain_together.py`. Learned on 2026-12-25, away from the server, after a trial of 2026-12-24. **In shadow: nothing of it is served** (ADR 0117).

## What it works out

Two steps, seven questions, in one file (scikit-learn, `HistGradientBoostingClassifier`, copied into tables and read with NumPy alone; the format is the one of [`rain-model.md`](rain-model.md)):

- `first/now`, `first/0-30`, `first/30-60`, `first/60-90`: the four questions of `rain-model.npz`, 250 trees each. They are told of its 68 inputs, of the 34 numbers of `rain-model-aloft.npz`, and of whether the showers
  on their way grow or fade.
- `second/0-30`, `second/30-60`, `second/60-90`: the chances of the half hours to come, corrected with what AROME-PI and ICON-D2-RUC forecast. The 37 inputs of `rain-model-forecasts.npz`, where the four chances are those
  of the first step; 300 trees each, two forests of 150 put end to end at half weight.

**Whether the showers grow or fade**: 12 numbers the gateway works out (`change`, `app/rain_model.py` of vigie-meteo). At the gauge, then where the rain of the middle of each half hour to come is now (15, 45 and 75 minutes
upstream, in a straight line): the difference between the image and the one of 10 minutes before, once that one has been moved, of the rain blurred over 2 km, blurred over 5.5 km, and of the highest within 5 km. Each question
was learned with the six numbers of its own way: its start and its end (`now`: those of the first half hour).

## What the shadow stores

In the file of the first calculation: `chances_change` (four bytes: the first step), `chances_together` (three bytes, `0-30`, `30-60`, `60-90`: the second) and `seconds_together`; divide the chances by 200. `chances_change` is there
when the hour of GFS was, `chances_together` when a run of AROME-PI was there as well. `gfs_run`, `forecast_run` and `forecast_german`, written by the two other calculations, hold for this one.

## Data

- **First step**: the days of [`rain-model-aloft.md`](rain-model-aloft.md): 207 days of April 2021 to 2024, 1,821 gauges, 2,971,540 cases, Météo-France's radar.
- **Second step**: the autumn of [`rain-model-forecasts.md`](rain-model-forecasts.md): 2026-09-21 to 2026-12-23, 1,740 gauges, EUMETNET OPERA's radar composite, for which the chances of the first step were set right by one line a
  question. The first step never saw that autumn. The forecasts of AROME-PI of 2026-09-21 are missing: Open-Meteo's archive keeps three months, and that day had just left it. The rest is what `rain-model-forecasts.npz` learned on.

## Scores

Those of the trial, by trees learned the same way without the weeks and the gauges of the score, from 2026-10-15 on (68 days, 860,000 cases a half hour). **The file itself was then learned on everything, and has no score of its own.**

| | 0-30 min | 30-60 min | 60-90 min |
| --- | ---: | ---: | ---: |
| False alarms when 65 % of the rains are found, `rain-model-forecasts.npz` | 14.9 % | 23.6 % | 30.6 % |
| The same, with the three additions | 13.5 % | 21.8 % | 29.1 % |
| Gain on the usual frequency (Brier score), `rain-model-forecasts.npz` | 0.613 | 0.546 | 0.494 |
| The same, with the three additions | 0.626 | 0.560 | 0.507 |

Over four seasons, without the forecasts (their archives start in the autumn of 2026): the terrain, the air above and the change of the showers bring the false alarms of `60-90` from 33.9 to 31.0 %, and from 41.6 to 38.7 % in summer.

## Limits

- **Provisional with Météo-France's radar**, the one the server uses: 37 moments of 2026-12-22 and 23, one weak episode. False alarms 58.2, 66.8 and 74.1 %, against 60.5, 69.9 and 76.6 % for `rain-model-forecasts.npz`. On that episode alone
  the change of the showers brings nothing one can see. The shadow is there to measure this.
- Part of the progress over `rain-model-forecasts.npz` comes from a first step learned on more days, not from the additions: 23.0 % of false alarms on average become 22.5 % by that alone, and 21.4 % with everything.
- The second step knows one autumn only: no winter cold, no summer storm. The ages of the runs are those of `rain-model-forecasts.md`.
- "Rain" is 0.2 mm in a gauge. Metropolitan France and Corsica only.
