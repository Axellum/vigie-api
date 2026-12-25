# 0121. The rain of the next five days as the mean of several models, worked out in shadow

- Status: proposed. Amended by [ADR 0125](0125-the-rain-of-the-next-days-told-by-several-models.md): the rain may be served before the 60 days, and is judged on them after.
- Date: 2026-12-25
- Relates to: [ADR 0010](0010-forecast-model-blend.md), [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0116](0116-learned-daily-minimum-in-shadow.md), [ADR 0119](0119-the-european-chance-of-rain-in-france.md), [ADR 0120](0120-the-chance-of-rain-of-an-hour-corrected.md)

## Context

In France `/v1/point` serves the rain of one source at a time: Météo-France's models, then Open-Meteo's `best_match`. The chance of rain is the one of ECMWF's ensemble (ADR 0119, ADR 0120).

Two trials of 2026-12-25 compared this with the plain mean of four models, with rules written before the scores: rain of 0.2 mm or more in three hours at public rain gauges of Météo-France.
Share of the alarms that were false, with as much rain found as by what is served:

| | One year, 98 gauges: served | mean | difference (95 % interval, weeks drawn again) | One autumn, 300 gauges: served | mean | difference |
|---|---|---|---|---|---|---|
| next day | 34 % | 30 % | -4.1 points (-5.2 to -3.1) | 33 % | 28 % | -5.0 (-6.8 to -3.2) |
| in two days | 42 % | 37 % | -5.3 (-6.5 to -4.1) | 40 % | 34 % | -6.0 (-7.8 to -3.5) |
| in three days | 46 % | 39 % | -7.1 (-8.5 to -5.5) | 46 % | 38 % | -7.7 (-9.9 to -5.4) |
| in five days (ECMWF and GFS alone) | 60 % | 54 % | -6.3 (-8.3 to -3.9) | 55 % | 52 % | -2.6 (-4.1 to -1.2) |

- The year came from Open-Meteo's free API, with models close to those of the instance but not the same (`icon_seamless` and `gfs_seamless`). That API is not for commercial use: it may answer a
  question, not feed what an instance serves.
- The autumn (2026-09-22 to 12-24, runs of 00 UTC) came from Open-Meteo's open archive of the runs (CC BY 4.0): AROME then ARPEGE, ECMWF IFS, GFS and ICON-EU, those of the instance. It was
  made second, by the same rules, because the models of the first were not the same. What is served on the fifth day was taken as ECMWF IFS, and the share as the one of the 9 km ensemble,
  finer than the `ecmwf_ifs025` of the instance.

For the chance of rain, the mean turned into a chance does **not** beat ECMWF's corrected share. The two together do, by little when both come from the same run: 0.9 point of Brier gain more
over the autumn (0.4 to 1.2), 1.5 over the hours of the year where they had the same age (0.1 to 2.7), and nothing proven on the fifth day. With a share older than the models, as in the whole of the
year's trial, the gain looked larger (3.4): a part of it was the age.

No copy of what each model said at the stations is kept: the open archive holds about three months.

## Decision

1. The rain of each three hours (UTC) of the next five days is worked out **in shadow** at the 279 public stations of ADR 0116: the mean, without any weight, of `meteofrance_seamless`,
   `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu` for three days, then of `ecmwf_ifs` and `ncep_gfs013`, the only two that reach the end of the fifth. It is stored next to the database, served by
   no route and read by no field. What `/v1/point` serves does not change.
2. **Nothing is learned here.** What each model said, `best_match` and the share of ECMWF's members with rain are stored beside the mean, for a year: a calculation can then be learned on
   forecasts of our own.
3. It is **off unless the owner turns it on** (`VIGIE_RAIN_MEAN_SHADOW=1`), and needs the gateway and an Open-Meteo of the instance's own. **The public API is never asked**.
4. Four turns a day, ten hours after each run, an hour after those of the daily minimum.
5. What is missing stays missing: without one of its models, three hours have no mean. When a model says nothing at any station for a whole day, the turn has failed: it is tried again
   every five minutes for two hours, then left without a file.
6. **How it will be judged, written before the first file.** After 60 days, against Météo-France's hourly files, on the three hours that were wholly measured, 0.2 mm or more, by the turn of 10 UTC,
   the first to read the runs of 00 UTC. The three others are given apart.
   - *The amount* is worth serving if, with as much rain found as by what is served (`meteofrance_seamless` for three days, `best_match` after), it gives at least 2 points fewer false alarms on the
     next day and on the third, both 95 % intervals (days, then weeks drawn again) on the right side, and if it is not worse at 1 mm.
   - *The chance* is worth changing if the mean and the share together, by a logistic line of three numbers learned on other departments and other weeks, gain at least 1 point of Brier over
     the share alone corrected the same way, over the five days, proven by the same intervals. The two must come from the **same run**: the ensemble reaches the instance about twelve hours after
     it starts (ADR 0120), two after the turn of 10 UTC, so the share is the one read at 16 UTC. What the turn of 10 UTC alone would give, with an older share, is given apart and
     decides nothing. The autumn's trial makes this gain unlikely: it is tried again, not expected.
   - Otherwise it is dropped, and the files are kept for the learning.
   - A winter says nothing of summer storms: what passes is served in the cold season only, until the same rule is passed on a summer.

## Consequences

- 24 requests a day to the gateway and 48 to the self-hosted Open-Meteo, 1.6 s a turn for the 279 stations (run once against them on 2026-12-25); none to a provider. The visitors come first,
  as in ADR 0116. About 41 KB a turn, 65 MB for the 400 days kept.
- The turns of ADR 0116 are now shared by both (`app/services/station_turns.py`). What the daily minimum asks and stores does not change.
- Past 144 hours the steps of the ensemble are longer: the share of the end of the fifth day may be carried over from its neighbours.
- If the mean is served one day, it will be named in `derived`: it is a calculation, not a provider's forecast (ADR 0001).

## Not chosen

- **The learned calculation of the same trial** (23 % of false alarms on the next day instead of 30, with seven models): learned on the free API. It has to be learned again on forecasts that
  may be used; the files of this shadow are made for it.
- **Three models the instance does not hold** (ECMWF's AIFS, UKMO, GEM), which took the year's mean of the next day from 30 to 28 %: they are new sources.
- **Weights**: they would have to be learned, on a season at least.
