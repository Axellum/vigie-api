# 0133. The direction of the wind of the next three days in France, told by three models

- Status: accepted on 2026-12-30, **as a trial** (first proposed on 2026-12-26). Off by default; the owner decides whether an instance turns it on.
- Date: 2026-12-30
- Relates to: [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0129](0129-the-temperature-in-two-and-three-days-told-by-four-models.md)
- Amended by: [ADR 0147](0147-when-a-model-of-a-mean-is-missing.md): with one model missing, the rest goes on

## Context

The direction of the wind of the hours, in France, is that of `meteofrance_seamless`: AROME up to 51 hours, then ARPEGE. After 72 hours it is that of Open-Meteo's `best_match`, and so is the direction of the third day until the evening. A trial away from the server asked whether other models can help with the humidity, the clouds and the direction. The rule was written before the
scores. **Only the direction passed**: nothing changes for the two others.

The trial: this autumn (87 or 88 days from 2026-09-24), the run of 00 UTC, 727 French stations, the hours with a measured wind of 10 km/h or more. The figures below are those of the recipe of this ADR, passage and hours of disagreement included.

| Mean against served | next day | in 2 days | in 3 days |
|---|---|---|---|
| Mean error of the direction | 18.0° for 20.0° (-10 %) | 20.9° for 23.9° (-13 %) | 23.2° for 27.2° (-15 %) |
| Gain and its interval (weeks, widened for three questions) | 8.9 to 11.7 % | 11.9 to 13.9 % | 12.1 to 17.2 % |
| Mountains (800 m and more), coast, plain | 3, 11, 13 % | 9, 13, 15 % | 10, 14, 17 % |
| Measured wind of 40 km/h and more | 8 % | 11 % | 11 % |
| Right arrow out of eight | 65.8 for 63.3 % | 62.0 for 58.5 % | 59.1 for 54.6 % |
| Arrow the wrong way (more than 90° off) | 1.9 for 2.8 % | 3.1 for 4.4 % | 3.9 for 5.7 % |

### What this does not prove

- **In three days, "served" is ARPEGE in this table**, not the `best_match` a visitor is given after 72 hours. The gain over that one was not measured, and the winter will be judged against ARPEGE too.
- **One autumn**, which also chose the recipe. No winter, no summer: sea breezes and the winds of storms are missing.
- Winds under 10 km/h were not judged: a wind vane says little there.
- The trial read the runs of 00 UTC alone; what is served can be some hours older or newer.
- The trial compared arrows, not what a visitor makes of them. The gain is real and small: two to five arrows more out of a hundred.

## Decision

1. `VIGIE_WIND_DIRECTION_MEAN=1` turns it on (read at start, **off by default**). It needs the vigie-meteo gateway and an Open-Meteo of the instance's own; the public API is never asked.
2. In France, from **tomorrow to the third day** (local days), the direction of an hour is that of the plain mean of the winds of `meteofrance_seamless`, `ecmwf_ifs` and `dwd_icon_eu`, as vectors. **The speed and the gusts do not change.** The mean of vectors is shorter than
   the winds it is made of: its length is not a speed to serve.
3. **Where the models do not agree, the direction is Météo-France's**, after 72 hours too: when the mean is half as long as the mean of the three speeds, or less. Two opposite models and a third across leave a third of it. This was the case of 1 to 2 % of the hours of the trial.
4. **The passage takes six hours on each side** (`SEAM_FADE_HOURS`), turning by the shorter way: from Météo-France's direction after midnight, back to the one served there after the third day.
5. The direction of each of the three days is worked out again from its hours, with Météo-France's speeds, in every answer, compact or not. That of the day after them keeps its own: the passage moves five of its hours at most, and they are not all known there.
6. **The three days in full, or nothing changes**: an hour that one of the three models lacks, an instance that does not answer or is late, and what was served until then is served. A read that fails leaves the last good one in place for six hours.
7. **It is judged on the winter**, by a rule written before this code and read once, after 2027-04-01: the days from 2026-12-28 to 2027-03-27, but for the weeks kept aside for other trials. Each of the three days must gain 6, 7 and 8 % at least, on 60 days at least, with an interval above zero and a gain
   before and after 2027-02-08; no loss over 5 % in the mountains, on the coast, in the plain or in a wind of 40 km/h, a gain from 20 km/h on, as many right arrows, and at most half a point more of
   arrows the wrong way. The summer is judged by the same rule.
   **It may be served before that**, as a trial: this ADR first said it would wait, and the owner chose on 2026-12-30 not to. The rule, the days and
   the single read do not change: they compare forecasts kept outside this service, which what is served does not touch. One of the three days fails, and it is turned off.
8. **Going back**: `VIGIE_WIND_DIRECTION_MEAN=0` and a restart. Nothing is stored.

What is left alone: now and today, the days after the third but for the passage, an altitude asked by the caller, places out of France.

## Consequences

- **Requests**: one more by cell and by hour, asked with the others and waited for one second at most; 4.9 kB, 22 ms on an instance of the size of ours. None to the public API.
- **Memory**: 2.8 kB a cell, 5.8 MB at most (2,048 cells).
- With the chance of rain, the rain and the temperature of several models all on, the small reads can hold five of the six places of the instance at once, for two seconds at most each.
- The speed is one model's and the direction three models'. When a front passes at another hour in each, the arrow can turn earlier or later than the speed changes.
- An answer given before the models could be read has Météo-France's direction, the next one the mean.
- At midnight tomorrow becomes today, and goes back to Météo-France's direction.
- An old copy is not seen: Open-Meteo goes on answering with the last run it has until it lacks an hour of the third day.

## Not chosen

- **A correction learnt at each station**: 6 to 9 % better at the station, 1.5 % worse at its neighbours 25 km away.
- **ICON-D2 for the first two days**: a little better in the trial (12 % the next day for 10), but it does not cover the west and the south of France.
- **The mean of the speeds as well**: another question, not in this trial.
