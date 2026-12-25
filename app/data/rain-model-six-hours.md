# `rain-model-six-hours.npz`: the chances of rain from 90 minutes to 6 hours

Notice of the model read by `app/services/rain_six_hours.py`. Learned and scored on 2026-12-24, away from the server. **In shadow: nothing of it is served** (ADR 0118).

## What it works out

The chances of at least 0.2 mm in the gauge in five windows after the radar image, in minutes: `90-120`, `120-180`, `180-240`, `240-300` and `300-360`. The first one lasts half an hour, the others an hour. 150 trees each
(scikit-learn, `HistGradientBoostingClassifier`), copied into tables and read with NumPy alone; the format is the one of [`rain-model.md`](rain-model.md).

122 or 123 inputs, 56 for the last window: the hour, the day of the year, the altitude and the age of the runs; what three rain forecasts give around the place in the window, before it and after it; what the first two of them
give for the 90 minutes to come and the half hour just past; then the inputs and the four chances of the first calculation (`rain-model.npz`). The last window does without these: there, what the radar and the gauges say brought
less than the rule asked for. Their order is told in `rain_six_hours.py`. Neither the position nor the name of the station is one of them.

## What the shadow stores

In the file of the first calculation:

- `chances_six_hours`: five bytes, one a window; divide by 200;
- `forecast_six_hours`: what a forecast map would show in the same windows, the mean of AROME-PI within 3 km, or the one of AROME where AROME-PI stops. Five bytes in tenths of a millimetre: 254 is 25.4 mm or more, 255 nothing known.
  It is there to be compared with;
- `six_hours_run` (the hour of the run of AROME-PI and ICON-D2-RUC, UTC seconds), `six_hours_german` (whether ICON-D2-RUC was there), `six_hours_hourly_run` (the run of AROME, 0 when there was none) and `seconds_six_hours`.

## Data

- **AROME-PI** and **AROME**, Météo-France (Licence Ouverte 2.0), and **ICON-D2-RUC**, Deutscher Wetterdienst (CC BY 4.0): the rain by 15 minutes, and by the hour for AROME, read in [Open-Meteo](https://open-meteo.com/)'s archive of
  the runs (CC BY 4.0), brought to blocks of 0.04 degree. ICON-D2-RUC from 2026-10-15 on only: before, its numbers are empty.
- **Radar**: EUMETNET OPERA's composite (CC BY 4.0), from which the first calculation was worked out.
- **Stations**: Météo-France's 6-minute rains and hourly measures (Licence Ouverte 2.0).
- **Learning**: 92 days, 2026-09-21 to 2026-12-23, at 1,740 gauges, one and two hours after the runs of 0, 3, 6... 21 h UTC; AROME from the run three hours older, as it comes out about four hours after its hour.

## Scores

By weeks and gauges kept out of the learning, from 2026-10-15 on (68 days, about 572,000 cases a window, rain in 10.0 % of them for the first one and 13.9 % for the others). The file itself was then learned on everything.

| | 90-120 min | 2-3 h | 3-4 h | 4-5 h | 5-6 h |
| --- | ---: | ---: | ---: | ---: | ---: |
| False alarms when 65 % of the rains are found: AROME-PI, then AROME, as a map would show them | 48.8 % | 39.8 % | 40.8 % | 42.1 % | 42.2 % |
| The three forecasts together, set right by a line | 39.5 % | 31.8 % | 32.9 % | 35.2 % | 36.5 % |
| The radar and the gauges alone | 44.4 % | 45.9 % | 53.6 % | 58.7 % | 62.5 % |
| **All of it** | **33.2 %** | **28.2 %** | **29.8 %** | **31.7 %** | **32.8 %** |
| Gain on the usual frequency (Brier score), the three forecasts set right | 0.413 | 0.450 | 0.442 | 0.422 | 0.410 |
| The same, **all of it** | 0.476 | 0.494 | 0.481 | 0.464 | 0.453 |

The figures of the last window are those of the calculation kept there, without the radar and the gauges. The chances hold what they say: when they say 75 %, it rains 73 or 74 times in a hundred.

## Limits

- One season only: no winter cold, no summer storm.
- Learned with OPERA's radar. The server uses Météo-France's own.
- Rain that forms on the spot stays hard: when the radar is dry around the place, 47 to 72 % of false alarms remain.
- Outside ICON-D2-RUC (the west of France, mostly), 37 to 43 % of false alarms, against 45 to 53 % for the forecasts as a map would show them.
- Learned at two ages of the runs, 60 and 120 minutes at the image, with an AROME of four and five hours. On the server AROME-PI and ICON-D2-RUC go from 35 to 90 minutes, up to 150 when a run is late, and AROME from three
  hours and a half to seven, more when a run is missing. The scores of the shadow are to be read by age.
- Learned on AROME at 0.01 degree. The server reads it at 0.025 degree: over 30 hours at 1,740 gauges the two say the same, but for the highest block, 1 % lower.
- "Rain" is 0.2 mm in a gauge. Metropolitan France and Corsica only.
