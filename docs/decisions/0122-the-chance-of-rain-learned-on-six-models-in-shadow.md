# 0122. The chance of rain of the next five days learned on six models, worked out in shadow

- Status: proposed
- Date: 2026-12-25
- Relates to: [ADR 0116](0116-learned-daily-minimum-in-shadow.md), [ADR 0119](0119-the-european-chance-of-rain-in-france.md), [ADR 0120](0120-the-chance-of-rain-of-an-hour-corrected.md), [ADR 0121](0121-the-mean-of-several-models-for-the-rain-in-shadow.md)

## Context

[ADR 0121](0121-the-mean-of-several-models-for-the-rain-in-shadow.md) put aside a learned calculation, because it had been learned on an API that is not for commercial use. It has been learned again on
open data (Open-Meteo's archive of the runs, CC BY 4.0), and a trial of 2026-12-25 looked at which models are worth adding, with rules written before the scores: 300 rain gauges of
Météo-France, 2026-09-22 to 12-24, runs of 00 UTC, each case scored by a calculation that had seen neither its department nor its dates. Of the models that reach the fifth day,
two earned their place, by that rule and by their licence: ECMWF's AIFS and Canada's GEM.

Share of the alarms that were false, with as much rain found as by the rain Vigie serves (0.2 mm or more in three hours):

| | what is served | mean of the models of ADR 0121 | learned on them | learned on the six |
|---|---|---|---|---|
| next day | 32.8 % | 27.7 % | 24.7 % | 23.7 % |
| in two days | 39.6 % | 33.5 % | 29.9 % | 29.3 % |
| in three days | 45.9 % | 38.2 % | 34.6 % | 32.6 % |
| in five days | 55.0 % | 51.0 % | 49.0 % | 43.1 % |

On the fifth day these had ICON's global model, which this instance does not copy: without it, 43.4 %, no proven difference. The fourth day, looked at afterwards: 39.7 % against 48.1 % for what is served.

The calculation stored here was learned **with holes**: each case once whole, once with one or more models taken away at random. It costs 0.3 point when nothing is missing (28.8 % over the first three days, 28.5
without the holes), and then a missing model costs little: 29.2 % without Météo-France, 29.2 without ECMWF, 30.0 without both. Over 470 combinations of what is missing, of the day and
of the amount, it was proven better than the plain forecast of a model that was left in 459, and worse in none.

Taking what a missing model had said **a day earlier** was measured too, over the first three days: it is no help when one is missing (29.2 to 29.7 % against 28.9 to 29.3 %), and a real one when a single model is left (33.0 to 34.0 % against 33.6 to
38.3 %), where the chances stay honest as well. What was said six or twelve hours earlier, the usual case here, was not measured: the archive read held one run a day.

The first pass of that trial also read the **day of the year**. Over three months a calculation cannot learn a season: it drew a line through it and was at times worse than the plain mean. It was taken away, and everything was worked out again.

## Decision

1. The chance of 0.2 mm or more, and of 1 mm or more, in each three hours (UTC) of the next five days is worked out **in shadow** at the 279 public stations of ADR 0116, by a logistic regression a day ahead
   (`app/data/rain-six-models.md`), from `meteofrance_seamless`, `dwd_icon_eu`, `ecmwf_ifs`, `ncep_gfs013`, `ecmwf_aifs025_single` and `gem_global`. It is stored next to the database, served by no route and read by no field.
2. It is **off unless the owner turns it on** (`VIGIE_RAIN_SIX_SHADOW=1`), and that one setting turns it off. The gateway and an Open-Meteo of the instance's own are needed: **the public API is never asked**.
3. The stations, the hours and the turns are those of ADR 0121, so that the two are compared case by case.
4. **A missing model does not stop the others.** Each is asked alone. One that has just gone silent (no answer, or an answer without a value) is asked again, alone, every five minutes for half an hour. Then what it said at
   the last turn is taken, and the file tells its age (`age_h`). Past 24 hours it is left out, and the calculation does without it. One that was silent already at the last turn is not waited for again.
5. **A copy that has stopped is found by its values.** Open-Meteo goes on answering with the last run it copied, and does not say which: values that have not changed since a turn have the age of that turn, under
   the same limit of 24 hours. The Canadian model has two runs a day: an age of six hours is its usual one. The answer for Météo-France joins two models, AROME then ARPEGE: one of them stopping alone is not seen.
   A forecast without a drop at any station cannot be told from an old one: it is taken as new, unless the model was already left out. One that comes back in a dry spell can then stay out until it announces rain somewhere.
6. **What is served never depends on it.** Its reads go beside the circuit breakers of the weather, it has its own file and its own loop, and its errors are only logged.
7. **How it will be judged, written before the first file.** On the first 60 days for which three files are there, neither sooner nor on others: the turn of 10 UTC of this shadow, the first to read the runs of 00 UTC, and the turns of 10 and 16 UTC of the one of ADR 0121. The
   same days serve for the three questions below, and how many were left out, and why, is told; against Météo-France's hourly files, on the three
   hours that were wholly measured. The three other turns are given apart and decide nothing. On these days a file counts even when models are missing: it is what would be served. The chances are those of the file, never worked out again.
   - *Against the mean*, the one stored by ADR 0121 at the same turn, on the cases both have: with as much rain found as by that mean, at least 2 points fewer false alarms at 0.2 mm on the next day and on the third, both 95 % intervals (days,
     then weeks drawn again) on the right side; and at 1 mm, on the same two days, not proven worse (neither interval wholly on the wrong side).
   - *Against ECMWF's share*, at 0.2 mm, all five days together: at least 1 point of Brier gain more, proven by the same intervals. The two are brought to three hours **the same way**, each by a logistic line a day ahead learned on other
     departments and other weeks of the same 60 days, from the logit of its chance kept within 1 and 99 %, as in ADR 0120: where that bound is put weighs more than the point asked for. The share is the one ADR 0121 stores at 16 UTC, which comes from the same run. The chance that is served is the one of a single hour (ADR 0120): it is not compared with three hours as it is.
   - *It has to be honest* as it is stored, without that line: at each of the two amounts, all five days together, in each tenth of the chances (0 to 10 %, 10 to 20 %...) with 1,000 cases or more, what is announced is within 5 points of what fell.
   - All three, or it is not served, and the files are kept to learn it again on forecasts of our own.
   - A winter says nothing of summer storms: what passes is served in the cold season only, until the same rule is passed on a summer.

## Consequences

- **Two more models to copy**, by a change of the Open-Meteo of the instance, not of this repository: the rain alone of `ecmwf_aifs025_single` and `cmc_gem_gdps_15km` (served under the name `gem_global`). Without
  it the two are missing at each turn, and the calculation works on the four others.
- The first copy, the memory and the reading were measured on 2026-12-25 on a machine of the same kind as the server (arm64, the same image, one core, 1.5 GB), away from it; the rest is estimated from the size of the files:

  | | AIFS | GEM |
  |---|---|---|
  | first copy | 34 MB in 2 s | 203 MB in 4 s |
  | then, a run (estimated) | 27 to 54 MB, four times a day | 85 to 280 MB, twice a day |
  | a day (estimated) | 0.1 to 0.2 GB | 0.2 to 0.6 GB |
  | disk, files of the last days kept (estimated) | about 0.1 GB | about 0.4 GB |
  | memory of the copy, at its highest | 57 MB | 277 MB, most of it the cache of the files |
  | reading the 279 stations | 0.1 s | 0.1 s |

  A run rewrites the whole files of its period: that is what is downloaded, not the run alone.
- 24 requests a day to the gateway and 120 to the self-hosted Open-Meteo when every model answers; one that goes silent is asked again up to six times at that turn, then once a turn. None to a provider. The calculation takes 0.2 s a turn on a desktop computer, with 5 MB of memory and 5 MB of answers to read; its
  file is about 121 KB (195 MB for the 400 days that are kept).
- **Licences**, read at their source on 2026-12-25. [ECMWF's open data](https://www.ecmwf.int/en/forecasts/datasets/open-data), AIFS included: CC BY 4.0, commercial use allowed, ECMWF named and the changes said. [Environment and Climate Change
  Canada](https://eccc-msc.github.io/open-data/en/licence/), version 2.1.1: commercial use allowed, with "Data Source: Environment and Climate Change Canada". Nothing is shown, so nothing is credited yet: the day the
  chance is served, both credits come with it, and it is named in `derived` (ADR 0001).
- One autumn of learning. Winter, spring and summer have been seen by the trial of the first calculation only, on older forecasts.

## Not chosen

- **The share of ECMWF's members as a seventh number.** It would cost nothing. At 0.2 mm it gave 0.4 to 1.3 point, not proven; at 1 mm, 0.9 on the second day and 3.2 on the fifth, proven. That was on 50 days, with a finer ensemble than the one of the
  instance. The files of ADR 0121 hold it: it can be tried on them, and it is the first thing to try next.
- **The Danish and Dutch HARMONIE models** passed the rule on the next day, the only one they reach, and added nothing once the others were there.
- **UKMO's model**: with these six it added nothing, and its licence (CC BY-SA) raises a question for a paid product.
- **ICON's global model**, for the fifth day alone: about 0.4 GB more a day.
- **Decision trees**: no better than the regression, and worse on the fifth day.
- **Reading the age of each run from Open-Meteo**: its API gives it only with a key set on the server. The values are enough to find a copy that has stopped.
