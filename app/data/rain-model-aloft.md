# `rain-model-aloft.npz`: the learned rain, told of the terrain and of the air above

Notice of the model read by `app/services/rain_aloft.py`. Learned and scored on 2026-12-23, away from the server. **In shadow: nothing of it is served**
(ADR 0114). The questions, the format of the tables and the first 68 inputs are those of [`rain-model.npz`](rain-model.md).

## What it is told besides

34 numbers, in the order of `NAMES` in `app/services/rain_aloft.py`: 10 of the terrain (`rain-terrain.md`), 15 of the air above and 9 of the clouds (NOAA's GFS:
hour nearest to the image and two hours later, from a run started at least four hours and a half before the image). Neither the position nor the name of the
station is one of them. 250 trees a question.

## What the shadow stores

In the files of the first calculation: `chances_aloft` (as `chances`), `gfs_run` and `gfs_hour` (UTC seconds), `seconds_aloft`. They are not there when the hour of
GFS was not.

## Data

The archives of `rain-model.md`, from April 2021 on (GFS is not in NOAA's archive in this form before): 207 days, 1,821 gauges, 2,971,540 cases. The days: 45 rainy ones,
114 dry, middling and rainy ones, and the 48 of the test of `rain-model.md`. The trees of the file were learned on all of them.

## Scores

Days cut in two halves at random, each scored by trees learned on the other; a third of the gauges kept for the score, never seen in the learning. "Gain" is
the Brier score against the usual frequency; the interval comes from drawing the days again 2,000 times. False alarms are compared where both find 65 % of the rains.

| Question | Gain without | Gain with | Difference | False alarms without | with |
| --- | ---: | ---: | --- | ---: | ---: |
| `now` | 0.683 | 0.688 | +0.0047 [+0.0039; +0.0055] | 8.3 % | 7.9 % |
| `0-30` | 0.656 | 0.662 | +0.0062 [+0.0052; +0.0073] | 11.1 % | 10.4 % |
| `30-60` | 0.555 | 0.567 | +0.0111 [+0.0099; +0.0123] | 23.2 % | 22.0 % |
| `60-90` | 0.476 | 0.494 | +0.0179 [+0.0163; +0.0196] | 33.9 % | 31.7 % |

These days hold more rain than usual: compare the columns with each other, not with the scores of `rain-model.md`.

**Seen besides on the live data of December 2026**, by the trees of the file, 156 images of the 19th, 21st, 22nd and the first hours of the 23rd, 268,768 cases, with the run
of GFS that was out: a reading, not a verdict (three days of rain, three images in four from the 22nd). False alarms where each finds 65 % of the rains:

| Question | First model, in shadow (`rain-model.npz`) | The same inputs, learned again on the same days | With the terrain and the air above |
| --- | ---: | ---: | ---: |
| `now` | 28.1 % | 27.0 % | 25.8 % |
| `0-30` | 31.2 % | 29.9 % | 28.5 % |
| `30-60` | 43.4 % | 42.0 % | 38.9 % |
| `60-90` | 52.4 % | 51.5 % | 47.5 % |

## Limits

- These days all served before, in the learning, the settings or a score of an earlier trial, never for these numbers: there is no set left that nobody had looked at. The live
  data of the shadow is that test.
- GFS is a forecast on a 25 km grid: a shower is smaller than its cell.
- The gauges of December were in the learning, so the trees could know a place by its terrain. Learned again without the 578 gauges of the score, `60-90` keeps the gain:
  55.3 % of false alarms without the terrain and the air above, 52.4 % with them.
- The heights are those of a 2 km grid. Metropolitan France and Corsica only.
