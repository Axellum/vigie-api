# 0129. The temperature in two and three days in France, told by four models from October to April

- Status: proposed. Off by default; the owner decides whether an instance turns it on.
- Date: 2026-12-26
- Relates to: [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0116](0116-learned-daily-minimum-in-shadow.md), [ADR 0125](0125-the-rain-of-the-next-days-told-by-several-models.md), [ADR 0126](0126-the-temperature-corrected-by-the-stations-around-in-shadow.md)
- Amends: [ADR 0124](0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md), whose files were to come before anything is served
- Amended by: [ADR 0147](0147-when-a-model-of-a-mean-is-missing.md): with one model missing, the rest goes on (decision 6)

## Context

ADR 0124 works out the mean of seven models in shadow and will be read after a winter and a summer, in the autumn of 2027 at the soonest. A trial away from the server asked whether a narrower part of it can help before.

### What was tried, in this order

A year (from 2025-12-21) of forecasts of 99 French stations, against what Vigie serves, the change of model after 48 hours under 500 m included. The four models are those the instance copies: Météo-France, ECMWF IFS, GFS and ICON.

1. **The rule of ADR 0124, on the whole year: it does not pass.** On the fifth day only three of the four are left, and the rule wants four. And the four days together hid the next day: there, 5.9 points more of the days at 30 °C were missed. This was
   found by a second, independent calculation, after a first reading had said that everything passed.
2. **A narrower question, written before its scores**: October to April, the next day to the third, each day judged alone. As a whole **it does not pass either: the next day fails, the second and the third pass every test**.

| October to April, mean against served | next day | in 2 days | in 3 days |
|---|---|---|---|
| Mean error of the hours (°C) | 1.14 for 1.24 (-7.3 %) | 1.30 for 1.38 (-6.4 %) | 1.40 for 1.53 (-8.1 %) |
| Its 95 % interval, weeks and departments, the farther end of the two | -9.2 to -5.6 % | -8.2 to -4.8 % | -9.7 to -6.6 % |
| Coast, inland, 500 to 800 m, mountains | -5.6, -11.1, -1.1, -2.1 % | -7.1, -3.6, -12.2, -9.4 % | -9.4, -6.9, -11.2, -9.3 % |
| Frost, threat score | 64.3 for 63.1 | 62.9 for 60.0 | 60.8 for 58.9 |
| Frost missed; false alarms | -0.5 point; 12 for 13 % | -0.3 point; 14 for 19 % | +1.0 point; 17 for 21 % |
| -5 °C or less, threat score | 48.7 for 43.8 | 44.5 for 42.4 | 44.1 for 40.9 |
| 25 °C or more, threat score | **47.3 for 57.4** | 39.9 for 37.4 | 32.2 for 31.6 |
| 25 °C or more, missed | **+22.1 points** | -1.7 point | +1.4 point |

### What this does not prove

- **Keeping two days out of three is a choice made after the scores.** The winter errors had been seen already, too. It is a reason to try, not a proof: decision 7 is the proof.
- One year, 99 stations; the days at 25 °C are few (about 290).
- Forecasts of the trial are 48 and 72 hours old at each hour. What is served in two and three days is 24 to 96 hours old, by the hour it is read.
- The trial read the German and the American models under names that chain finer ones. Read again with ICON-EU alone at 1,751 stations, this autumn only and with three models, the gain is about the same (10 % in two days, 11 % in three). GFS was not read again under the name of the instance.
- The passage of the first hours (decision 3) was not in the trial.

## Decision

1. `VIGIE_TEMPERATURE_MEAN=1` turns it on (read at start, **off by default**). It needs the vigie-meteo gateway and an Open-Meteo of the instance's own; the public API is never asked.
2. In France, **the temperature of the day after tomorrow and of the day after it** (local days) is the plain mean of `meteofrance_seamless`, `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu`: the first four names of ADR 0124, by its own calculation (`mean_of`). The three others stay in shadow: they are not in the trial of this list, and the licence of the British model is still to be settled.
3. **The passage takes six hours on each side** (`SEAM_FADE_HOURS`): from Météo-France's models at the start of the first day, back to what is served there after the second. Both seams are in `seams_utc`. Tomorrow keeps every one of its hours.
4. **The lowest and the highest of the two days are those of their hours**, in every answer, compact or not. Those of the day after them follow the five hours the passage moves, where the hours of that day are known (not in a compact answer, which has none of them and keeps the day of the source). The felt temperature moves by as much as the temperature; the dew point stays, and is never above it.
5. **From October to April only**, by the dates of the two days: both are in these months, or nothing is asked and nothing changes. The months are in the code, so that nobody has to remember to turn it off.
6. **No hole when a source fails.** Both days have the four models at every hour, or what was served until then is served: a model that stops short, an hour missing, an instance that does not answer or is late, an unknown height. A read that fails leaves the last good one in place for six hours.
7. **It is judged after 30 days, then 60**, on the files of ADR 0124, so `VIGIE_TEMPERATURE_MEAN_SHADOW=1` has to be on too: they keep each model and what is served without this mean, so the four are compared as here, on days 2 and 3. It is turned off if the mean error of either day is not lower, or if the frost missed on either is higher by more than 2 points, from 100 frosts on.
8. **Going back**: `VIGIE_TEMPERATURE_MEAN=0` and a restart. Nothing is stored.

What is left alone: today, tomorrow, the days after the third but for the five hours of the passage, an altitude asked by the caller (a slope read at several heights keeps one model), the rain, the wind, the weather codes, places out of France.

**The height.** The models are read by cell of 0.05°, at the height of the cell, and brought to that of the place at 6.5 °C a kilometre: what Open-Meteo itself takes from the ground of a model to the height asked. ADR 0124 says where that is wrong (a valley under an inversion).

## Consequences

- One small request more by cell and by hour, asked with the others; it waits one second at most. With the chance of rain and the rain of several models, the small reads can hold four of the six places of the instance at once, where they held three.
- An answer given before the models could be read has the temperature served until then, the next one the mean: a step of some tenths of a degree can be seen between the two.
- **At midnight the day after tomorrow becomes tomorrow, and goes back from the mean to Météo-France's models.** On the trial, from October to April, the two differ on the highest of the day by 0.6 °C for half of the days, by 1.7 °C or more for one in ten, by 2 °C or more for 7 %. A day already moves when a new run comes; this adds to it.
- **An old copy is not seen.** Open-Meteo goes on answering with the last run it has when its copy of a model stops: that model stays in the mean until it lacks an hour of the third day. The shadow of ADR 0124 sees it and says so in the log.
- The weather codes stay the served model's: near 0 °C, a code of snow can go with a mean of 1 or 2 °C.
- ADR 0124 goes on unchanged, with its seven models and its own rule.

## Not chosen

- **The seven models**: not judged day by day and by season here, and the British one may not be served yet.
- **The next day as well, but for mild days**: a rule made on the very scores that failed.
- **The mean where only three models answer**: another mean, which did not pass the tests of the year.
