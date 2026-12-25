# 0120. The chance of rain of one hour, corrected from the rain gauges

- Status: proposed. The owner asked for it on 2026-12-25, after reading what was measured. Changes the meaning of
  `precipitation_probability_pct` of the hours of France, where ADR 0119 applies.
- Date: 2026-12-25

## Context

ECMWF's ensemble, the source of the chance of rain of France (ADR 0119), is read by steps of three hours. For Open-Meteo a member has rain when
it has 0.1 mm an hour, that is 0.3 mm in the step; the share of the members with rain is then carried from one step to the next by a curve for
the hours between. So the "60 %" written under 15:00 is about the three hours around it, and it was read as the chance of that hour.

### What was measured

The same figure, worked out again from the 51 members (and compared with an answer of our instance: 0.14 point apart on average, 0.5 at most),
against the hourly rain of 92 stations of Météo-France, from 9 to 144 hours ahead, rain being 0.2 mm or more in the hour. Two years: 30 runs of
00 UTC from 2025-12-02 to 2026-12-14, 29 from 2023-12-05 to 2024-12-03; 730,000 hours.

| Figure shown for an hour | 0 to 10 % | 10 to 20 | 20 to 30 | 30 to 40 | 40 to 50 | 50 to 60 | 60 to 70 | 70 to 80 | 80 to 90 | 90 to 100 |
|---|---|---|---|---|---|---|---|---|---|---|
| It rained in that hour, as served | 1 % | 7 | 10 | 13 | 18 | 23 | 30 | 37 | 46 | 67 |
| It rained in that hour, corrected | 2 % | 15 | 28 | 39 | 48 | 55 | 61 | 72 | 78 | none |

(12 to 84 hours ahead, both years; the correction of this table was fitted on them, the next one was not.)

A correction of four numbers was fitted on one year and scored on the other, by a rule written before the figures were seen:

| Brier skill | As served | Corrected | Gain, 95 % interval (the runs drawn again) |
|---|---|---|---|
| Fitted on 2025-2026, scored on 2024 | 8.8 | 27.1 | +18.4 (14.2 to 23.6) |
| Fitted on 2024, scored on 2025-2026 | 5.6 | 29.1 | +23.5 (17.8 to 30.6) |

The chance of the **day** was looked at the same way: for 0.5 mm or more, which is where Vigie stops calling a day dry, it was right in both
years (60 to 70 % shown, and it rained 64 and 69 % of those days). It is left as it is.

## Decision

1. **The hours get the chance of rain in that hour alone**, worked out by Vigie from ECMWF's share (`corrected_hour`,
   `app/collectors/rain_chance.py`): `logit(chance) = -1.7618 + 0.1574 d + (0.5787 + 0.0418 d) logit(share)`, `d` being the days from the
   start of the run, the share kept within 1 and 99 %. No member with rain stays 0 (it rained in 0.9 % of those hours).

   | Share of the members | 10 % | 20 | 30 | 40 | 50 | 60 | 70 | 80 | 90 | 100 |
   |---|---|---|---|---|---|---|---|---|---|---|
   | Chance of the hour, 24 h after the start of the run | 5 % | 8 | 11 | 14 | 17 | 21 | 25 | 32 | 44 | 78 |
   | 72 h after it | 6 % | 9 | 13 | 17 | 22 | 27 | 33 | 42 | 56 | 87 |

2. **The share itself is served beside it**, `precipitation_probability_3h_pct`, so that the source's own figure stays readable. It is null
   wherever the chance is not corrected. `/v1/points`, made for maps, serves the corrected chance without it.
3. **The days and the steps of three hours after the third day (`medium_hourly`) are not corrected**, and have no share beside their chance.
4. **It is said to be ours**: the description of the field, a credit (`hourly_rain_chance`) and this page. ECMWF's data are CC BY 4.0, whose
   changes must be said. Where the chance is not ECMWF's (elsewhere in the world, or without an Open-Meteo of one's own) nothing is corrected
   and the new field is null.
5. The answer does not give the start of the run. Our instance had one about 12 hours after its start (seen once, on 2026-12-25) and gets one
   every six: the run is taken as 15 hours old. Three hours more or less change the chance by one point at most.

This is a figure worked out from a source, not one a source gave: rule 1 of `AGENTS.md` asks that nothing be estimated in place of a missing
value. Here no value is missing; a source's figure for three hours is turned into the one its label announces, and the source's own is served too.

### Columns of two or three hours

Some clients draw one column for two or three hours, with the highest of their chances. Set against the rain of the whole column (0.2 mm or more
in one of its hours; both years, the correction fitted on them; no interval was worked out):

| Column | Highest share: mean error, Brier score | Highest corrected chance: mean error, Brier score |
|---|---|---|
| 1 hour | 7.9 points too high, 0.0845 | 0.7 too low, **0.0607** |
| 2 hours | 5.5 too high, 0.0898 | 3.7 too low, **0.0784** |
| 3 hours | 3.8 too high, 0.0961 | 5.9 too low, **0.0921** |

The corrected chance errs less in all three, though it reads a little low in the wide ones: these clients have nothing to change.

## Consequences

- Checked on 2026-12-25 against the instance of the server, read only: on the 27th at Paris the day stays at 84 % and its highest hour goes
  from 84 to 41 %; at Brest on the 26th, 99 % becomes 81 %, and 4 hours of the day are at 30 % or more where 10 were. Berlin does not change.
- The chances of the hours are about two to three times lower than before; 100 % becomes 75 to 90 % depending on the range. The highest hour of
  a day is far under the chance of that day, which is as it should be: rain some time in the day is likelier than rain at a given hour.
- **A client that compares the chance of an hour with a threshold sees fewer hours pass it.** The site and the Android app soften light rain on a
  route when the chance is under 30 %: this will apply to more hours.
- Learnt on runs of 00 UTC only, at stations of mainland France and Corsica; the runs of 06, 12 and 18 UTC are corrected the same way, and so
  are the places of the neighbouring countries inside the box. Neither was measured.
- While ECMWF's chance cannot be read (after a restart, or when the instance is slow; ADR 0119), the hours of France have the chance of
  `best_match`, not corrected, so the same hour can go from 60 to 21 % once it is read. The null share says which of the two it is.
- A step of `medium_hourly` takes the value of the hour that follows its start, as before: on the curve between two steps, nearer to the
  share of the three hours before than to its own. Seen while this was reviewed; left as it is, and to be looked at apart.
- The gauges tell 0.2 mm or more. A drizzle under it counts as no rain.
