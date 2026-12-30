# 0125. The rain of tomorrow to the fifth day in France, told by several models

- Status: proposed. Off by default; the owner decides whether an instance turns it on.
- Date: 2026-12-25
- Relates to: [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0080](0080-hourly-values-labelled-by-the-start-of-their-hour.md), [ADR 0119](0119-the-european-chance-of-rain-in-france.md), [ADR 0120](0120-the-chance-of-rain-of-an-hour-corrected.md)
- Amends: [ADR 0121](0121-the-mean-of-several-models-for-the-rain-in-shadow.md), whose 60 days of files were to come before anything is served
- Amended by: [ADR 0147](0147-when-a-model-of-a-mean-is-missing.md): with one model missing, the rest goes on (decision 6)
- Extended by: [ADR 0149](0149-the-sixth-to-the-eighth-day-told-by-two-models.md): the sixth to the eighth day, off by default

## Context

One model announces many small rains that do not come: today a third of the rains Vigie announces for tomorrow stay dry, and nearly half in three days (0.2 mm or more in three hours). The mean of several models has fewer
(ADR 0121). But a mean is not a forecast to show as it is: it spreads the rain over too many hours, and it flattens the strong ones. The owner prefers to miss a fine rain and to announce a strong one a little too often.

### What was tried, in this order

The rule, the scores and the ten days to show were written before any score. Costs: a false alarm 1; a missed rain 0.25 under 1 mm in three hours, 1.5 up to 5 mm, 4 above.

1. **Chosen on one autumn** (90 days from 2026-09-22, 300 gauges, the models of the instance): five ways to use the mean and six thresholds. The plain mean announces 28 % too many wet steps: dropped at once.
2. **The one the rule named failed its verdict**, on nine other months (2025-12-22 to 2026-09-20, 98 gauges). It took its amount from the wet models: too many wet days (1.23 times those measured in three days), 20 % too much water, half of the
   strong rains lost on the fifth day. It is not proposed.
3. **The second of the autumn was then looked at**: the mean decides whether it rains, the served model says how much. This choice was made **after** the verdict, so the nine months do not prove it. On them it misses, by little,
   the gate of the wet days on the next day (1.07 to 1.11 times those measured) and in three days (1.12 to 1.14), that of the water on the next day (1.16 times, for 1.15 allowed) and on the fifth (0.83, for 0.85), and that of the error of the day on the next day (1.38 to 1.39 mm).
4. **So it was tried once more, by gates written before**, on the 1,340 gauges of France never used: it passes them all, on the five days. They are other places but the same autumn as the choice.

| 1,340 gauges, autumn 2026 | next day | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| Alarms that were false (%) | 32 to **29** | 40 to **34** | 45 to **40** | 49 to **45** | 55 to **52** |
| Rains found (%) | 60 to 63 | 58 to 60 | 55 to 59 | 57 to **51** | 49 to **45** |
| 5 mm in three hours found (%) | 44 to 45 | 35 to 35 | 29 to 30 | 20 to 20 | 15 to 15 |
| Wet days, announced over measured | 1.02 to 1.02 | 1.09 to 1.05 | 1.07 to 1.08 | 1.13 to 1.08 | 1.11 to 1.08 |
| Water, announced over measured | 1.07 to **1.14** | 1.01 to 1.05 | 1.02 to 1.09 | 1.00 to 1.02 | 1.03 to 1.06 |
| Mean error of the day (mm) | 2.03 to 2.06 | 2.39 to 2.35 | 2.71 to 2.64 | 2.91 to 2.93 | 3.41 to 3.43 |
| Cost | -8.5 % | -11.8 % | -10.5 % | -9.0 % | -8.3 % |

(served to proposed; the 95 % intervals of the cost, weeks drawn again, are all under zero.)

**What gets worse**: fewer rains found on the fourth and fifth days; a little too much water on the next day; a few more false alarms at 1 mm. **In summer** (the nine months) there is no gain on the next day (cost +2.6 %) nor in three days (-0.1 %).

5. **A guard was added last**, on seeing "0 mm" beside a high chance of rain: where 70 % of ECMWF's members or more have rain, the rain of the served model is not taken away. 70 % is what was called a contradiction before; it was not searched for. On the autumn's 300 gauges, days with "0 mm" and 70 % or
   more, as served, without and with the guard: 4.1, 5.4 and 2.4 % on the next day, 0.7, 2.6 and 0.6 % on the fifth. False alarms there: 32.0 to 27.5 % on the next day, 51.7 to 47.3 % on the fifth, with more rain found, but on the fifth day (49.7 to 49.0 %). It could not be tried on the 1,340 gauges.

### Hour by hour

Asked for after the choice, by a rule written before the scores: the same 300 gauges, 0.2 mm or more in the hour. The 70 % guard is not in this trial.

| Served to proposed | next day | 2 | 3 | 5 |
|---|---|---|---|---|
| Hours announced that were false, as served (%) | 45 to **43** | 53 to **49** | 59 to **55** | 67 to 67 |
| Wet hours found, as served (%) | 50 to 52 | 49 to 51 | 46 to 50 | 37 to 41 |
| False hours at as many wet hours found, with the threshold moved to 0.5 or 0.6 mm (%) | 45 to 41 | 53 to 48 | 59 to 52 | 67 to 66, not proven |
| Dry hours announced wet, a day and a place | 1.24 to 1.21 | 1.68 to 1.54 | 2.04 to 1.91 | 2.39 to **2.67** |
| Error on the first wet hour of the day (hours) | 3.3 to 3.1 | 3.7 to 3.6 | 4.3 to 3.9 | 5.3 to 5.0 |

A rain the mean adds alone (4 to 5 % of the steps) is right one time in two for its three hours, and one time in three for its hour (41 and 28 % on the fifth day): **the hour looks more precise than it is**, as it does today. The mean made hour by hour has fewer false alarms still with as many wet hours found (38 % on the next day), but
at 0.2 mm it announces 1.2 to 1.3 times too many hours: it needs a threshold of its own, tried on other gauges. It is a next step, not this one.

### Are the 60 days of ADR 0121 needed?

They asked for forecasts kept by the instance itself. The two trials cover more days (a year and an autumn) and find the same gain; the autumn has the models of the instance. What going without loses: proof on what is really served, hour of the turn and age of the runs included; a second winter; and the comparison with `best_match`, which was taken as
ECMWF's IFS on the fourth and fifth days. So it may be served first and judged after, because going back is one setting.

## Decision

1. `VIGIE_RAIN_MEAN=1` turns it on (read at start, **off by default**). It needs the vigie-meteo gateway and an Open-Meteo of the instance's own; the public API is never asked.
2. In France, for each three hours, local, of tomorrow to the fifth day (the trials were by UTC steps and days):
   - the mean of the models is under 0.4 mm: no rain, except where the guard above holds or ECMWF's share is unknown;
   - else the served model has 0.2 mm or more: its hours are kept as they are;
   - else: the mean, in the hours where the models put it. An hour keeps 0.5 mm or more, or the wettest one takes all.

   Models: Météo-France, ECMWF IFS, GFS and ICON-EU for three days; IFS and GFS on the fourth and fifth, where `best_match` is served.
3. **The day is the sum of its hours from midnight to midnight**, in every answer, compact or not. Open-Meteo's total goes from 23:00 to 23:00, so a rain of the last hour was in the next day: the days one to five are all told again from their hours, those the mean does not judge included (but a fourth or fifth day with snow, and a day where the model served lacks an hour). The hours of the third day are all Météo-France's, where they went on with `best_match` after 72 hours while the total was Météo-France's.
4. **The icon follows**: an hour that loses its rain gets the code of its clouds, one that gains some the code of its amount, the day the most severe of its hours. The chance of rain does not change.
5. **What is left alone**: today; the next six hours, past midnight too, which are told by 5 minutes (PIAF) then by quarters of an hour (AROME-PI); every step of time served, none of which becomes three hours; the days after the fifth, the wind, the temperature, places out of France; a day with snow (no gauge was read for it), three hours with thunder or freezing rain, or with snow in one of the models.
6. **No day is ever left empty**: a missing model, a missing hour or a late instance leaves the rain of its hours as it was served.
7. **It is judged after 30 days, then 60**, on the files of ADR 0121 (279 stations). It is turned off if the false alarms, as shown, are not fewer than those of what was served on the next day **and** in three days, or if more than 5 points of the strong rains are lost, from 100 of them on. **The owner turns it off by hand on 1 June**: ADR 0121 keeps what a winter proved for the cold
   season. No date is in the code. It comes back when a summer passes the same rule.
8. **Going back**: `VIGIE_RAIN_MEAN=0` and a restart. Nothing is stored.

## Consequences

- One small request more by cell and by hour, of 5 to 12 ms on the instance, asked with the others: it delays a cold answer only when it is the last. It waits one second at most, and has a queue of one place out of six. The gateway gets no request more: the one of the days asks 25 hours more.
- An answer given before the models could be read (the first second of a cold cell on a slow instance) has the served rain, the next one the new.
- Today and the sixth day keep the total of the source: a rain of tonight's last hour is in the hours and in no total, one of the last hour of the fifth day is in the sixth too.
- 25 hours more are kept by place in the cache of the gateway's days: about 34 KB, 17 MB for the 512 fine nodes at most, and the cells of 0.05° beside.
- The step at midnight between today and tomorrow is 0.50 mm on average instead of 0.49: nothing is faded.
- ADR 0121 goes on in shadow: it is what judges this.

## Not chosen

- **The plain mean, or the mean with a threshold**: the second has the smallest error of the day (1.13 mm instead of 1.38 on the next day) but loses 4 to 8 points of the strong rains.
- **A threshold on the served model alone**: most of the gain by our costs comes from the threshold (91.7 on the autumn, for 90.1 here and 100 as served), but it can only take rain away, never find one the served model has not.
- **Correcting the chance of the day as well**: another figure, with its own trial.
