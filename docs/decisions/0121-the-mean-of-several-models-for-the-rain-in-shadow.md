# 0121. The rain of the next five days as the mean of several models, worked out in shadow

- Status: proposed
- Date: 2026-12-25
- Relates to: [ADR 0010](0010-forecast-model-blend.md), [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0116](0116-learned-daily-minimum-in-shadow.md), [ADR 0119](0119-the-european-chance-of-rain-in-france.md), [ADR 0120](0120-the-chance-of-rain-of-an-hour-corrected.md)

## Context

In France `/v1/point` serves the rain of one source at a time: Météo-France's models, then Open-Meteo's `best_match`. The chance of rain is the one of ECMWF's ensemble (ADR 0119, ADR 0120).

A trial of 2026-12-25 compared this with the plain mean of the four models the instance already holds, with rules written before the scores: 98 rain gauges of Météo-France, one year, rain
of 0.2 mm or more in three hours. Share of the alarms that were false, with as much rain found as by what is served:

| | served | mean of the four models | difference (95 % interval, weeks drawn again) |
|---|---|---|---|
| next day | 34 % | 30 % | -4.1 points (-5.2 to -3.1) |
| in two days | 42 % | 37 % | -5.3 (-6.5 to -4.1) |
| in three days | 46 % | 39 % | -7.1 (-8.5 to -5.5) |
| in five days (ECMWF and GFS alone) | 60 % | 54 % | -6.3 (-8.3 to -3.9) |

For the chance of rain, over 30 runs of a year at 92 gauges, the mean turned into a chance is **not** proven better than ECMWF's corrected share: 31.9 against 32.5 points of Brier gain, and
clearly worse on the fifth day. **The two together** are: 35.9, 3.4 points more (2.3 to 4.6). The models were fresher than the ensemble there, which helps them; over the hours where both had the
same age the gain was 1.5 point (0.1 to 2.7).

These forecasts came from Open-Meteo's free API, which is not for commercial use: they may answer a question, not feed what an instance serves. And no copy of what each model said at the
stations is kept: Open-Meteo's open archive of the runs holds about three months.

## Decision

1. The rain of each three hours (UTC) of the next five days is worked out **in shadow** at the 279 public stations of ADR 0116: the mean, without any weight, of `meteofrance_seamless`,
   `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu` for three days, then of `ecmwf_ifs` and `ncep_gfs013`, the only two that reach the end of the fifth. It is stored next to the database, served by
   no route and read by no field. What `/v1/point` serves does not change.
2. **Nothing is learned here.** What each model said, `best_match` and the share of ECMWF's members with rain are stored beside the mean, for a year: a calculation can then be learned on
   forecasts of our own.
3. It is **off unless the owner turns it on** (`VIGIE_RAIN_MEAN_SHADOW=1`), and needs the gateway and an Open-Meteo of the instance's own. **The public API is never asked**.
4. Four turns a day, ten hours after each run, an hour after those of the daily minimum.
5. What is missing stays missing: without one of its models, three hours have no mean.
6. **How it will be judged, written before the first file.** After 60 days, against Météo-France's hourly files, on the three hours that were wholly measured, 0.2 mm or more, by the turn of 10 UTC,
   the first to read the runs of 00 UTC. The three others are given apart.
   - *The amount* is worth serving if, with as much rain found as by what is served (`meteofrance_seamless` for three days, `best_match` after), it gives at least 2 points fewer false alarms on the
     next day and on the third, both 95 % intervals (days, then weeks drawn again) on the right side, and if it is not worse at 1 mm.
   - *The chance* is worth changing if the mean and the share together, by a logistic line of three numbers learned on other departments and other weeks, gain at least 1 point of Brier over
     the share alone corrected the same way, over the five days, proven by the same intervals.
   - Otherwise it is dropped, and the files are kept for the learning.
   - A winter says nothing of summer storms: what passes is served in the cold season only, until the same rule is passed on a summer.

## Consequences

- 24 requests a day to the gateway and 48 to the self-hosted Open-Meteo, 1.6 s a turn for the 279 stations (run once against them on 2026-12-25); none to a provider. The visitors come first,
  as in ADR 0116. About 41 KB a turn, 65 MB for the 400 days kept.
- The turns of ADR 0116 are now shared by both (`app/services/station_turns.py`). What the daily minimum asks and stores does not change.
- If the mean is served one day, it will be named in `derived`: it is a calculation, not a provider's forecast (ADR 0001).

## Not chosen

- **The learned calculation of the same trial** (23 % of false alarms on the next day instead of 30, with seven models): learned on the free API. It has to be learned again on forecasts that
  may be used; the files of this shadow are made for it.
- **Three models the instance does not hold** (ECMWF's AIFS, UKMO, GEM), which take the mean of the next day from 30 to 28 %: they are new sources.
- **Weights**: they would have to be learned, on a season at least.
