# 0124. The temperature of the next five days as the mean of seven models, worked out in shadow

- Status: proposed
- Date: 2026-12-25
- Relates to: [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0116](0116-learned-daily-minimum-in-shadow.md), [ADR 0121](0121-the-mean-of-several-models-for-the-rain-in-shadow.md), [ADR 0122](0122-the-chance-of-rain-learned-on-six-models-in-shadow.md)

## Context

A trial of 2026-12-25, away from the server and **provisional**, compared ways of forecasting the temperature over a year at 99 French stations. Mean error, in °C:

| | next day | in 2 days | in 3 days | in 5 days |
|---|---|---|---|---|
| mean of seven models | 1.17 | 1.30 | 1.41 | 1.74 |
| what Vigie serves | 1.31 | 1.46 | 1.61 | 2.09 |

Its programme is not in this repository. Read there since: the seven are `meteofrance_seamless`, `ecmwf_ifs`, `ecmwf_aifs025_single`, `gfs_seamless`, `icon_seamless`, `gem_seamless` and `ukmo_seamless`. They are the models of decision 3, with **two differences**:

- **Four were read under names that chain several models**, the finest first: the American, the German, the Canadian and the British. Over France, that is ICON-D2 before ICON-EU and, where they reach, the British 2 km model and the Canadian regional one. The shadow reads one model of each.
- **At 5 days the mean of the trial is that of six models**, without Météo-France, whose models have stopped. The German is still in it, by its global model, which the same name chains. In shadow both have stopped (decision 6): five models, not six.

So the table is not a measure of this list: not for the first two days, where the finer models speak, nor for the fifth. The list is kept, by the owner's decision of 2026-12-25: the files will say what this one is worth. The trial asked Open-Meteo's public API for the height of each station, as the shadow does (decision 5).

An older measure ([2026-10](../measurements/forecast-models-2026-10.md)) goes the same way over two months, with eight models, **but not for the highest of the day**: there the mean shows no gain the next day (in France it does a little worse), and gains less than 0.2 °C in 2 and 3 days. It also saw that AIFS, whose steps are six hours long, is about 1.4 °C too cold on the highest of the day:
a gain on the mean error can hide a loss on the hottest and the coldest hours, which matter most. That is what the rule below is about.

## Decision

1. The mean is worked out **in shadow** at the 279 public stations of ADR 0116, hour by hour from the midnight (UTC) of the turn to the end of the fifth day and a day more, and stored next to the database beside **the value that is
   served** and what each model said. No route serves it, no field reads it.
2. It is **off unless the owner turns it on** (`VIGIE_TEMPERATURE_MEAN_SHADOW=1`), and needs the gateway and an Open-Meteo of the instance's own: **the public API is never asked**.
3. **The list is one setting**, `MODELS` in `app/services/temperature_mean.py`: `meteofrance_seamless`, `ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu`, `ecmwf_aifs025_single`, `gem_global`, `ukmo_global_deterministic_10km`.
   **The British model is asked of the gateway**, like Météo-France's: in the United Kingdom and Ireland, `best_match` puts it before ECMWF, so next to the world's models it would change what is served there (0.9 to 1.5 °C on average in London, Dublin, Cardiff and Edinburgh, on a trial
   instance). Nobody asks the Open-Meteo of the gateway for `best_match`.
   `VIGIE_TEMPERATURE_MEAN_MODELS` names others without a new version. A file tells its list, and is never read with another one.
4. **No weight is learned**: each model counts for one. It counts for less only so that the curve has no step (6 and 7).
5. **The height comes before the mean.** Each request carries the height of the station. Open-Meteo brings each model from the ground of its own grid to that height, at 6.5 °C a kilometre (`GenericReader.swift` of its version 1.8.0, for the temperature
   at 2 m of each of the models added here), from the terrain that its `sync` copies with the model. **Not for AIFS**: its terrain is in the folder of another model, `ecmwf_ifs025/static`, which no `sync` brings and which has to be there. Without it the answer still says it is for the height that was asked: on a trial instance, 2.1 °C away on average at the 41 stations above 800 m, 11.5 °C at most. An answer for another height is refused.
   Read on 2026-12-25 in Open-Meteo's public files, for AIFS, the Canadian and the British: their ground is 77 to 100 m away from the stations on average, and 238 to 321 m above 800 m; brought to the station, what they say is
   closer together above 800 m (a standard deviation of 1.49 °C instead of 1.72) and the same in the plain. **6.5 °C a kilometre is an average**: under an inversion, in a winter valley, it goes the wrong way. The rule looks at the mountains apart.
6. **An hour a model does not reach** is the mean of the others. Over the six hours before its end, or on each side of a hole, its weight goes down to nothing, a sixth an hour (the `SEAM_FADE_HOURS` of what is served).
   From the turn of 11 UTC, Météo-France ends on the fourth day and ICON-EU as the fifth begins: seven models for three days, five on the fifth.
7. **A model that is missing does not stop the others.** Each is asked alone, and one that has just gone silent is asked again every five minutes for half an hour. Then what it said at the last turn is taken, with its age. A copy that has stopped answers the same values
   for ever: values that have not changed since a turn have the age of that turn. A model counts for one up to 12 hours (the Canadian has two runs a day), two thirds at 18, a third at 24, nothing from 30 on; when it is back it goes up a third a turn. So the mean does not jump either
   from one turn to the next when a model stops or returns. The file and the log say which counted for less.
8. **At least four models at an hour**, or that hour has no mean, which is stored as unknown. Four is more than half of the seven, so that no minority of them speaks for the whole; it is what the fifth day has left when one of its five is missing; and it is what the instance copies today.
   It is a choice, not a measure: the files keep each model, so that another minimum can be tried on them.
9. **The served value is made by the functions that make `temp_hourly` of `/v1/point`** (`with_later_temperatures`, `with_temp_hours`, `temp_hourly_of`), from `meteofrance_seamless` and `best_match` read at the same minute: a change of what is served is followed by itself. When one of the
   two is missing it is unknown. It is taken at the position and the height of the station, as the mean is; a visitor gets the nearest point of a grid.
10. Four turns a day, at 5, 11, 17 and 23 UTC: eleven hours after each run, when the slowest of the models is out, and an hour after the rain. A file tells when they were last asked (`read_utc`; one that had answered at once was read half an hour earlier at most) and when the mean was worked out (`worked_out_utc`).

## How it will be judged, written before the first file

No score is worked out before the end, except to see that the files are there.

- **Which days.** Counting starts on the first day whose turn of 11 UTC has the seven models, each counting for one. From then on **every** day counts, with the models it had, but for the ones said below: it is what would have been served. It is read **once**, on the first day when there are at least 60 days of
  December to February, 60 of June to August and 180 in all. A change of the list starts the count again.
  When Météo-France or `best_match` did not answer, the served value is unknown: that day is not compared, does not count towards the 60, 60 and 180, and the number of such days is given.
- **Which turn.** The one of 11 UTC, the first to read the runs of 00 UTC. The three others are given apart and decide nothing.
- **Against what.** Météo-France's hourly measures and daily extremes at the 279 stations. Day *n* is the *n*-th UTC day after the one of the turn, and days 1, 2, 3 and 5 decide in 1 to 4; the fourth is given. An hour or a day counts when the measure, the mean and the served value are all there; the mean may be missing at 5 % at most of
  the hours that have the two others, on each of these days, or it is not served. The lowest and the highest of a day are those of the hourly values between the hours of the official ones (18 UTC the day before to 18 UTC for the lowest, 6 UTC to 6 UTC the day after for the highest; the first hour left out and the last one in, 24 values), the same way for both forecasts, each rounded to the tenth first.
- **Proven** means that the two 95 % intervals of the difference, weeks drawn again and departments drawn again, are both on the same side of zero.

All of these, or it is not served:

1. *The mean error of the hours* is at least 5 % lower than that of what is served, and proven lower, on **each** of the four days.
2. *Frost* (a measured or forecast lowest of 0 °C or less) and *great heat* (a highest of 30 °C or more), the four days together: the threat score (found, over found, missed and false) is not proven lower nor lower by more than 1 point, and the share that is missed is not higher by more than 2 points. An average that smooths the
   extremes fails here. The same two tests decide at 35 °C or more and at -5 °C or less when at least 200 days of a station were measured there; under that, the figures are given and decide nothing.
3. *The hottest and the coldest*: on the days when the measured **or either forecast** lowest is 0 °C or less, the mean error of the lowest, the four days together, is not proven higher nor higher by more than 2 %; the same for the highest at 30 °C or more. Choosing the days by the measure alone would favour the forecast that exaggerates.
4. *Nowhere worse*: the mean error of the hours, the four days together, is not proven higher in any of these groups, nor higher by more than 2 %: **the coast** (the sea at less than 10 km: 15 stations), inland under 500 m, 500 to 800 m (22), **the mountains** (800 m and above: 41); each of them in winter, in summer
   and over the rest of the year.
5. *No restless curve*: from one turn of 11 UTC to the next day's, the forecast of the same hour (day *n* + 1 of the first, day *n* of the second, *n* from 1 to 4 together) moves by an absolute change that is, on average, no larger than that of what is served.

If it is dropped, the files are kept: they can teach something else. If 4 alone fails, in one group, serving it everywhere but there is a new decision, not this one.

## Consequences

- **What the Open-Meteo of the instance has to copy**, a change of its deployment and not of this repository. The first four models are there. Three temperatures are missing. Until they are copied, the mean is the one of four models, stops with Météo-France on the fourth day, and **its days do not count**. Sizes read on 2026-12-25 in the public files of Open-Meteo; what is downloaded is
  estimated from them, because a run rewrites the whole files of its period:

  | `temperature_2m` of | a run | a day | disk |
  |---|---|---|---|
  | `ecmwf_aifs025_single` | 40 to 80 MB, 4 a day | 0.2 to 0.3 GB | about 0.1 GB |
  | `cmc_gem_gdps_15km` (answers as `gem_global`) | 0.3 to 0.7 GB, 2 a day | 0.6 to 1.4 GB | about 0.7 GB |
  | `ukmo_global_deterministic_10km` | 0.5 to 0.95 GB, 4 a day | 2 to 4 GB | 1 to 1.5 GB |

  The memory, measured on a trial instance without the cache of the files: 98 MB for the British model, 112 MB for the two others with their rain. The British one is copied next to the models of the gateway, the two others next to the world's.
- **The British model is in**, by the owner's decision of 2026-12-25: what is worked out here is not sold. ADR 0122 had left it out for its licence (CC BY-SA) and because it added nothing to the rain. That licence asks for the credit, and for the same licence on what is made from it and shared: nothing to do while the files stay in shadow, **to be settled before the mean is served**, free or paid. Taking it out is one name less in the setting, starts the count of the rule again, and leaves the fourth and fifth days a model less to spare.
- 48 requests a day to the gateway and 144 to the self-hosted Open-Meteo when every model answers, none to a provider, beside the circuit breakers of the weather in Vigie. At the gateway, a failure does count in the breaker that all it asks its Open-Meteo shares: one a model at most, every five minutes, and any good answer in between clears it. A turn has 7 MB of answers to read and 0.4 s of calculation; its file is about 390 KB, **about 780 MB for the 500 days kept**. Measured on real values
  of the three models and on made-up ones for the others.
- Asking each model alone, then only what is missing, is now shared with the rain of six models (`OneByOne` in `app/services/station_turns.py`). What that one asks and stores does not change.
- A copy that had already stopped before the first turn is taken for new until the turns after show that it does not change. The answer for Météo-France joins two models: one of them stopping alone is not seen.
- The wind is not touched, nor the daily minimum of ADR 0116, whose learned calculation has its own rule. If both pass one day, the lowest of the day and the curve of the hours will have to agree.
- If the mean is served one day, it is named in `derived` and each model is credited (ADR 0001); where it stops, it gives way to what is served today over the same six hours.

## Not chosen

- **Weights learned on past errors.** A year of files is kept to learn them; in the measure of 2026-10 they gained 0.01 to 0.08 °C over the plain mean, on one autumn month.
- **The median**: no better than the mean in the measure of 2026-10.
- **Leaving out an hour as soon as one of the seven is missing**, as ADR 0121 does: a model that stops for a day would leave a day without a forecast.
- **A slope worked out from the models themselves instead of 6.5 °C a kilometre**: it may be better under an inversion, and is worth trying on the files if the mountains fail.
- **ICON's global model** for the fifth day: about 1.6 GB more a day.
