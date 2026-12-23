# `rain-model.npz`: rain at the ground now, and the chances of rain over the next 90 minutes

Notice of the model read by `app/services/rain_model.py`. Learned and scored on 2026-12-23, away from the server. **In shadow: nothing of it
is served** (ADR 0113).

## What it works out

| Question | "Yes" when the gauge measures at least 0.2 mm | Trees |
| --- | --- | ---: |
| `now` | from 18 minutes before the radar image to 12 minutes after it | 337 |
| `0-30`, `30-60`, `60-90` | in that half hour after the image | 389, 253, 235 |

Boosted decision trees (scikit-learn, `HistGradientBoostingClassifier`), copied into tables and read with NumPy alone: the same probability as
the original to 2 hundred-millionths on 17,384 cases of 10 moments. 68 inputs: 52 from the radar images of the last 15 minutes and the hour and day
(worked out by the gateway, `app/rain_model.py` of vigie-meteo: their order is a contract), 5 of the air at the ground, 11 of the rain of
the neighbouring gauges. Neither the position nor the name of the station is one of them, and a station never informs its own point.

## What the shadow stores

`rain-shadow/<day>/<end of the image, UTC seconds>.npz`, one row a gauge: `station` (Météo-France's number), `chances` (four bytes, `now`,
`0-30`, `30-60`, `60-90`; divide by 200), `seen` (the radar covers the whole path of the rain: **leave out the rows where it is false**);
and `gauges` (how many gave their last five rains), `computed_at`, `seconds`.

## Data

- **Radar**: Météo-France's rain mosaic, 5 minutes, 1 km, 2020 to 2024 (Licence Ouverte 2.0), read in MLCast's copy, `FR-MF-prate` v0.1.0
  ([MLCast](https://github.com/mlcast-community), [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/)), turned into inputs.
- **Stations**: Météo-France's 6-minute rains and hourly measures of 2020 to 2024 on [data.gouv.fr](https://www.data.gouv.fr/) (Licence
  Ouverte 2.0). Only the stations found in the real-time package of 2026-12-23 were used as neighbours.
- **Learning**: 72 days of 2020 and 2021, dry, middling and rainy in equal parts; 36 days of 2022 to stop the trees and set the threshold.
- **Test**: 48 other days of 2023 and 2024, drawn at random (16 dry, 16 middling, 16 rainy), at least two days away from any day used before,
  opened once, after the rules were written: 666,359 cases, rain in 7.7 % of them.

## Scores on the test

- **`now`, threshold 0.587** (set on 2022): 12.7 % of false alarms against 32.3 % for the rule "it rains" of this API worked out again on the same
  1 km images without its PIAF clause, a difference of -19.7 points [-23.0; -17.0]. Rain found: 71.5 % against 73.9 %, -2.4 points
  [-3.9; -0.9]: **it misses a little more rain than the rule**. The radar alone, learned the same way: 22.1 % and 73.3 %.
- **Chances**: when they say 75 %, it rains 71 to 73 times in 100. Gain on the usual frequency (Brier score): 0.670, 0.570 and 0.499, against 0.614, 0.535 and
  0.471 for the radar alone.

## Limits

- On dry days it finds 39 % of the small rains (the rule, 44 %).
- The learning had the air of the last full hour, 15 to 75 minutes old, checked afterwards by Météo-France; the shadow has the air of 6 to 12
  minutes before, unchecked. What this changes is one of the things the shadow is there to measure.
- "Rain" is 0.2 mm in a gauge: a finer drizzle counts as dry. Never compared with PIAF, which the archives do not hold.
- Metropolitan France and Corsica only.
