# 0149. The sixth to the eighth day in France, told by ECMWF's two models from October to April

- Corrected by: [ADR 0150](0150-the-hours-go-through-the-extremes-of-the-steps.md): the lowest and highest of the steps, not those of Open-Meteo's day
- Status: accepted, **off by default**. On as a trial on the owner's instance since 2026-12-30, before the judgment and at the owner's choice.
- Date: 2026-12-30
- Relates to: [ADR 0119](0119-the-european-chance-of-rain-in-france.md), [ADR 0127](0127-the-weather-code-of-a-day-is-that-of-its-daytime.md), [ADR 0148](0148-how-the-means-are-told-and-an-honest-status.md)
- Extends: [ADR 0146](0146-the-temperature-in-four-and-five-days-told-by-two-models.md) (temperature), [ADR 0125](0125-the-rain-of-the-next-days-told-by-several-models.md) (rain), [ADR 0147](0147-when-a-model-of-a-mean-is-missing.md) (a model missing)

## Context

From the sixth day on, a place in France is told by Open-Meteo's `best_match`, which is ECMWF's IFS alone there. Its icon shows rain far too often.

A trial, by a rule written before any measure was read, compared what is served with means of several models: forecasts of 00 UTC, days of 2026-10-01 to 12-24. What it learned came from half of 853 French stations up to 14 November;
it was scored once on the other half, from 18 November to 24 December. The days are local ones, today being day 0. The icon served is the one that is shown: rain from 0.1 mm in one hour of the daytime.

| Days 6 to 8 | served | the mean of IFS and AIFS |
|---|---|---|
| Temperature, mean error of the lowest and the highest (°C) | 2.68 | 2.25 (-16 %, 99 % interval 12 to 21); frosts missed 39 % for 33 |
| **The same, with the guards of ADR 0146** | 2.68 | **-11 %** (95 % interval 8 to 14); frosts missed **30 %** for 33, false ones 48 % for 47 |
| **The icon**: days wrong of 100 (rain shown or not, 1 mm or more from 8:00 to 20:00) | 29.6 | **21.4** (-28 %, 95 % interval 21 to 35) |
| Days with rain shown; measured (%) | 40; 24 | 30; 24 |
| Rains shown that did not come (%) | 57 | 46 |
| Days of 1 mm missed; of 5 mm missed (%) | 29; 17 | 32; 18 |
| Days of 10 mm in 24 hours missed (%) | 65.5 | 65.6 |
| Water, told over measured | 0.96 | 0.92 |

**A part of this comes from the threshold, not from the mean.** With a threshold learned for each, so that both show as many days of rain as are measured, 26.2 days of 100 are wrong as served and 21.4 with the mean: -18 % (99 % interval 13 to 24),
which is the measure that the rule had named. On the days of the learning the gain is smaller: 16 % against the icon as shown (95 % interval 7 to 26), and 5 % with both thresholds learned, not proven (99 % interval -5 to 16).

### A model missing

By a rule written before these scores: a lower error (the whole 95 % interval), the same sense on the days of the learning, frosts missed not more than 2 points higher, days of 10 mm missed not more than 3 points higher.

| What is left | Temperature | Rain |
|---|---|---|
| Without IFS: AIFS and GFS | -12 %; frosts missed 25 %: **kept** | 21.0 days wrong, but 10 mm missed 68.8 %: refused |
| Without IFS: AIFS alone | -11 %; 27 %: not needed | 19.7 days wrong; 10 mm missed 67.2 %: **kept** |
| Without AIFS: IFS and GFS | -5 %; 27 %: passes, see below | 24.6 days wrong; 65.7 %: **kept** |

### What this does not prove

- **That it is worth telling, day by day.** Against the season alone, the temperature of the mean is proven better up to the seventh day, not on the eighth (+8 %, -11 to 25). Rain or no rain is not proven better on any of the three: 19 % on the sixth (-14 to 37), 9 % on the seventh,
  -5 % on the eighth, where "always dry" is wrong 23 times of 100 and the mean 24. It is better than what is served, no more.
- **One autumn**, about five spells of weather in the days scored. No winter, spring nor summer.
- The guards of the temperature, the way the rain is told and the table of the missing models were scored **after** the single read of the trial, on the same days: they choose, they do not prove.
- What is served was rebuilt from the kept forecasts. It is 0.6 to 0.8 °C away from what the instance really served, from 22 to 28 December.
- The best of all for the rain was AIFS alone. It is not chosen on these days: the mean is what the rule of the trial named.

## Decision

1. Two settings, both read at start and **off by default**: `VIGIE_TEMPERATURE_MEAN_WEEK=1`, only with `VIGIE_TEMPERATURE_MEAN_LATER=1`, and `VIGIE_RAIN_MEAN_WEEK=1`, only with `VIGIE_RAIN_MEAN=1`. In France, from October to April.
2. **Temperature**: the calculation of ADR 0146 goes on to the eighth day, with its two guards (a frost served is never told warmer, an hour at 25 °C never cooler) but it is back at what is served when the eighth day ends (see "Corrected" below). No seam is added before the sixth day.
   **The lowest and the highest of these days are the mean of those that each model says of the day**, never within those of the hours shown.
3. **Rain**: the hour of a rain is not known so far ahead, so the daytime (8:00 to 20:00, ADR 0127) is told as a whole:
   - the mean of the two is under **1.7 mm** over these twelve hours: no rain in them, unless 70 % of ECMWF's members or more have some, or their share is unknown (the guard of ADR 0125; it changes one day in 200);
   - else `best_match` has 0.2 mm or more: its hours are kept as they are;
   - else: the mean, in the hours where it stands out.

   The night stays. As long as IFS, which is `best_match` there, is one of the two, a daytime with 3.4 mm or more in it is never told dry; with AIFS alone it can be. The icon, the codes of the hours and the total of the day, from midnight to midnight, follow.
4. **A model missing**, by day for the rain, for the five days together for the temperature:
   - temperature: without IFS, AIFS and GFS; without AIFS, what was served. IFS and GFS passed the rule here, but not on the fifth day (ADR 0147): it would take one more passage in the middle of the week for a gain of 5 %. When IFS stops after the fifth day, the fourth and the fifth keep it and the three others are as served;
   - rain: without IFS, AIFS alone; without AIFS, IFS and GFS; else what was served.

   Then, as in ADR 0147: the last read of the cell for six hours, then what was served.
5. **Left alone**: a day with snow, and a daytime with thunder, freezing rain or snow in what is served, IFS, GFS or ICON-EU (the instance has no snow of AIFS: a snow that AIFS alone sees is told dry, or as rain); every other day, the wind, the chance of rain.
6. `means` of `/v1/health` says both, as `temperature_week` and `rain_week`.
7. **Nothing after the eighth day**: the mean of these two did not pass the rule there. That of four models did, for the temperature alone (-16 %); what is shown so far ahead is still to be chosen.
8. **The season ends** by 1 May: the rain day by day, the temperature for the three days at once as soon as the eighth is in May.

## How it is judged

Written on 2026-12-30, before any score of these days.

- **No new recording**: the forecasts of each model are kept every evening for all of the stations, and what the instance serves twice a day at 150 points. The settings can stay off.
- **Days told**: 2026-12-31 to 2027-02-28, without 3 to 11 January nor 7 to 15 February, which are kept for another trial: 42 days. Stations of France, without the 60 kept for the trial of February.
- **One read, on 2027-03-03**. No score before, not even a partial one. Intervals: blocks of seven days drawn again.
- **Temperature passes** if, over the three days, its error is lower by 5 % or more (the whole 99 % interval above 0), frosts missed are not more than 2 points higher, and it loses not more than 3 % in the mountains, on the coast or elsewhere.
- **Rain passes** if the days with a wrong icon are fewer by 10 % or more (the whole 99 % interval above 0), the days of 5 mm shown dry and the days of 10 mm missed are not more than 3 points higher, and it loses not more than 3 % in the mountains, on the coast or elsewhere.
- Each is judged alone. One that fails stays off, or is turned off. One that passes is proposed to the owner. The calculation is first checked against what a copy of the service gives for the same run.
- Neither is served from May to September: no summer was read.

**Going back**: the setting to `0` and a restart. Nothing is stored.

## Consequences

- **Requests: none more.** That of the rain takes one model and three days more (17 to 29 kB, 5.5 to 6.7 ms on the instance), that of the temperature three days more.
- **Data: none more.** Read on the instance on 2026-12-30: AIFS has its temperature and its rain up to 2027-01-14, without a hole; they are copied since ADR 0122 and 0124.
- The rain of a daytime can stop at 8:00 and start again at 20:00, where the night keeps a rain that the day lost.
- **A cloudy icon can stand beside a large total** when the rain is that of the night (La Rochelle, seen on the copy below: 11.7 mm, and no rain from 8:00 to 20:00). `night_rain`, which says it for the first days, stops at the fifth.
- At midnight the sixth day becomes the fifth, and its rain goes from the rule of the daytime to that of the three hours.

## Corrected on 30 December 2026, the day it was turned on

**The first point below was itself wrong and was never served**: the day of Open-Meteo can have the highest of the evening before. See ADR 0150, which also moves `day_high` and `night_low`. The ninth day stays as written here.

The owner turned both settings on, as a trial, on 30 December at 20:10 (Paris). Two faults were seen at once, in sixteen places, and are ours, not the models':

- **The highest of the days was that of the curve.** So far ahead IFS gives one hour of six, and its curve, drawn between them, misses its own warmest hour: by 0.4 to 0.9 °C on average from the seventh to the ninth day, by 3 at the most.
  IFS says its lowest and highest of the day beside, and they were not read. The trial had taken the mean of the lowest and highest of each model, not those of the mean of the curves: the code now does the same, with what IFS says.
  AIFS gives nothing more than its hours.
- **The ninth day moved**: its first hours were those of the passage, and its lowest and highest were taken again from its curve (Perpignan, 15.8 to 13.1 °C). The passage now takes the last five hours of the eighth day, to the hours of the answer itself
  (the weather is kept for six hours and the models for one: they can be of two runs), and the ninth is as without the settings,
  but for `night_low` where the night was coldest in the evening before.

After it, in the same sixteen places at the same moment: days 0 to 5 the same, no hour nor day changed from the ninth on, no day narrower than its curve, no frost told warmer. The fourth and the fifth day (ADR 0146) keep the extremes of their curve.

**What it does not change**: `day_high` and `night_low` (ADR 0142) stay those of the hours, so that they agree with the curve. The site, the Android app and most pages of the card write these two when they are whole, not `tmin` and `tmax`:
in their lists the highest of these days is still that of the curve, as it was before the settings. Whether they should follow what the models say of the day, from the sixth day on, is another decision.

**What the judgment can say of it**: the forecasts kept every evening have the hours, not what IFS says of the day. The rule above stays as written, with the hours on both sides, as in the trial. The error, with its sign, of the lowest and highest really
served at 150 points is read beside it, from the day this correction is served.

## Not chosen

- **Four or nine models**: a temperature a little nearer (-18 %), more false icons (22.0 and 22.2 days wrong).
- **The 51 members**: not proven better than the two models, and 500 MB a day.
- **The amounts of the mean**: 14 % nearer over the day, but no better than the served ones drawn toward the season; a lower water and flattened rains.
- **The wind, the gusts and the clouds**: nothing passed.

## Tried with sources cut on purpose

On a local copy of the service, sixteen places of France, in full and compact, on 30 December 2026: IFS, AIFS or GFS cut alone, IFS and AIFS together, our Open-Meteo refusing, answering after 12 s or
giving half an answer, the gateway refusing, everything refusing. Every answer was a 200. Of the 48 days told, 25 or 26, by the try, had a rain icon instead of 35; no frost was told warmer while the two settings were at work. Once the
models had been read (the first answer of a cold cell can come before them, ADR 0125), days 0 to 5 were the same as with the two settings off, without an outage and with each of these nine. When our Open-Meteo refuses on a cold start, these days are missing, as they are without the settings.
