# 0146. The temperature in four and five days in France, told by ECMWF's two models from October to April

- Status: accepted, **as a trial**. Off by default; the owner decides whether an instance turns it on.
- Date: 2026-12-30
- Relates to: [ADR 0124](0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md)
- Extends: [ADR 0129](0129-the-temperature-in-two-and-three-days-told-by-four-models.md), whose rule wants four models: only three were left on the fifth day of its trial
- Amended by: [ADR 0147](0147-when-a-model-of-a-mean-is-missing.md): with one model missing, the rest goes on
- Extended by: [ADR 0149](0149-the-sixth-to-the-eighth-day-told-by-two-models.md): the sixth to the eighth day, off by default

## Context

After the third day, the temperature of a place in France is Open-Meteo's `best_match`. Read on the instance on 2026-12-30 at six towns: ICON-EU up to its end in the fifth day, then ECMWF IFS; IFS alone in Brest and in Lille.

The trial of ADR 0129 (a year from 2025-12-21, 99 French stations, forecasts five days old) was scored again for this question, from October to April. The list of the two models, ECMWF's IFS and AIFS, had been written before, in an earlier protocol. What is served is rebuilt as the instance serves it: ICON or IFS, by station.

| Fifth day, October to April | served | plain mean | **with the guard** |
|---|---|---|---|
| Mean error of the hours (°C) | 2.02 | 1.73 | **1.78** (-8 to -16 %, by weeks) |
| Mean error of the lowest; of the highest of the day | 2.32; 1.72 | 1.88; 1.69 | **1.99; 1.71** |
| Frost missed; false alarms (%) | 41; 30 | 28; 26 | **25; 34** |
| -5 °C or less missed; false alarms (%) | 72; 48 | 54; 36 | **51; 47** |
| 25 °C or more missed; false alarms (%) | 75; 35 | 81; 26 | 69; 34 |

**Where IFS is what is served, the plain mean missed more frosts** (28 % for 21), since AIFS is warmer in the cold nights. A frost must not be lost to a mean, so a guard was added: at 0 °C or under in what is served, the colder of the two is told. With it, 19 % of the frosts are missed there instead of 21, and the error stays 9 % lower.

**The mean also missed more of the mild afternoons** (25 °C or more, out of season). The same guard holds there, the other way round: from 25 °C in what is served, the warmer of the two is told.

### What this does not prove

- **The two guards were chosen after the scores.** This is why it is a trial.
- **The fourth day was not measured**: it is between the third (ADR 0129, four models) and the fifth, both better.
- With the guard, more frosts are announced that do not come than today (34 % of them for 30).
- The mild days are few (25 °C: 205 cases only). From May to September, the mean missed more days at 30 °C: it is not served.
- One year, 99 stations. ICON was read in the trial under a name that chains finer models, and the station decided between ICON and IFS for the whole day.

## Decision

1. `VIGIE_TEMPERATURE_MEAN_LATER=1` turns it on (read at start, **off by default**), only with `VIGIE_TEMPERATURE_MEAN=1`: the two days of ADR 0129 come first, and do not change.
2. In France, **the temperature of the fourth and of the fifth day** (local days) is the mean of `ecmwf_ifs` and `ecmwf_aifs025_single`, brought to the height of the place as in ADR 0129.
3. **The guard**: where `best_match` is at 0 °C or under, the told temperature is never above it; the guard fades out up to 1 °C. At 25 °C or more it is never below it, fading out down to 24. Both are compared as they were served, at the height of the cell, and as brought to the height of the place: the colder of the two counts for a frost, the warmer for a warm hour. `best_match` is read in the same request, so that a compact answer, which has none of its hours, says the same days as a full one.
4. The passage takes six hours: from the last hour of the third day, then back to what is served after the fifth. The lowest and the highest of a day are those of its hours, the sixth day included when its hours are known. The seams are in `seams_utc`. One exception, for the guard: the lowest of a day served until then can be under every hour that is served (Aurillac, 2026-12-30: -3.4 °C for hours down to -0.6), and when it is a frost, the lowest told is not above it. The same holds for a highest at 25 °C or more.
5. **From October to April only**, by the dates of the days: both in these months, or nothing changes.
6. **Both days in full, or nothing changes** on them: the two days of ADR 0129 then stay as they are without this.
7. **It is judged after 30 days, then 60**, with ADR 0129, on the files of ADR 0124, that keep each model and what is served without the mean: turned off if the mean error of either day is not lower, or if the frost missed on either is higher by more than 2 points, from 100 frosts on.
8. **Going back**: `VIGIE_TEMPERATURE_MEAN_LATER=0` and a restart. Nothing is stored.

## Consequences

- **Requests**: none more. The one of ADR 0129 grows from 4 to 8 kB, and a cell kept by 2 kB.
- The run of 06 and 18 UTC of IFS stops at 144 hours: the older run behind it counts for half of the mean, and its step is not smoothed there. Where the guard holds, what is told is `best_match` with the whole of that step.
- The weather codes stay the served model's: a code of snow can go with 1 or 2 °C.
- At midnight the fourth day becomes the third, and goes from two models to four.

## Not chosen

- **The plain mean**: a little nearer on average, more frosts missed in the north and the west.
- **ICON as a third model**: a lower error (1.68), but 34 % of the frosts missed, and it stops during the fifth day.
- **The sixth and seventh days**: not measured.
