# 0147. When a model of a mean is missing: the rest, a stand-in, then what was served

- Status: accepted.
- Date: 2026-12-30
- Relates to: [ADR 0039](0039-self-hosted-open-meteo-first-public-api-as-fallback.md), [ADR 0140](0140-an-empty-or-old-answer-is-not-green.md)
- Amends: [ADR 0125](0125-the-rain-of-the-next-days-told-by-several-models.md) (decision 6), [ADR 0129](0129-the-temperature-in-two-and-three-days-told-by-four-models.md) (decision 6), [ADR 0133](0133-the-direction-of-the-wind-told-by-three-models.md), [ADR 0145](0145-the-gusts-of-the-next-two-days-told-by-three-models.md) (decision 6), [ADR 0146](0146-the-temperature-in-four-and-five-days-told-by-two-models.md) (decision 6)

## Context

Each of these forecasts is the mean of several models. Until now one hour missing in one of them was enough to give the whole mean up, and to go back to a single model. The owner asked that what is worked out here should hold, even if less precise, when a source is lost.

A mean of three is another forecast than a mean of four. So each case was scored on the trial of its own decision, against what is served without any mean, by a rule written before the scores:

- the mean error is lower (the whole 95 % interval, weeks drawn again);
- temperature: frosts missed, and days at 25 °C or more missed, not more than 2 points higher;
- rain: a lower cost, no more false alarms, not more than 5 points of the strong rains lost;
- gusts: the error of the hour not higher, the days with 50 and 70 km/h found as often to 1 point, their false alarms not more than 3 points higher;
- direction: the four gates of ADR 0133.

### The temperature in two and three days (99 stations, October to April)

Mean error of the hours (°C); frosts missed; days at 25 °C or more missed (%).

| What is told | in 2 days | in 3 days | |
|---|---|---|---|
| What is served without the mean | 1.38; 30; 59 | 1.53; 30; 65 | |
| The four models | 1.30; 30; 58 | 1.40; 32; 66 | |
| Without GFS: the three others | 1.28; 30; 57 | 1.39; 31; 61 | kept |
| Without ICON-EU: AIFS in its place | 1.30; 29; 61 | 1.40; 31; 66 | kept |
| Without IFS: AIFS in its place | 1.27; **33**; 58 | 1.36; **35**; 66 | refused |
| The same, a frost of Météo-France's models kept | 1.29; 26; 58 | 1.39; 27; 66 | kept |
| Without IFS nor AIFS, the frost kept | 1.33; 27; 51 | 1.44; 27; 60 | kept |
| Without ICON-EU nor AIFS | 1.37; 28; 55 | 1.47; 30; 63 | refused: not proven in 2 days |
| Two of the three missing, AIFS there (the frost kept without IFS) | 1.29 to 1.34 | 1.39 to 1.44 | kept |
| AIFS alone with Météo-France's | 1.36; 32; 54 | 1.45; 33; 57 | refused |

### The others

| | What is told | Result |
|---|---|---|
| Temperature in 5 days | without IFS: AIFS and GFS, with the two guards | 1.85 °C for 2.02; frosts missed 28 % for 41: kept |
| | without AIFS: IFS and GFS | 1.96 °C, not proven: refused |
| Rain, next day to the third | one of the three others missing (300 gauges in autumn, 98 over nine months) | cost 3 to 14 % lower, kept; but the next day without ICON-EU is not proven over the nine months: refused |
| Rain, fourth and fifth day | one of the two missing | a single model: 4 to 15 points of the rains lost: refused |
| Gusts, next day | without IFS; without ICON-EU | 6.66 and 6.43 km/h for 6.67; days with 70 km/h found 59 and 54 % for 49: kept |
| Gusts, in 2 days | the same | 7.53 and 7.34 for 7.67; 56 and 52 % for 48: kept |
| Direction, three days | without IFS; without ICON-EU | 8 to 11 % nearer, for 10 to 15 with the three: kept |

Without IFS the gusts of the next day are no nearer by the hour, only better at finding the strong ones.

## Decision

1. The steps, for every one of these forecasts:

   1. every model: as decided before, to the digit;
   2. **a model missing**: the mean of the rest, with the stand-in and the guard of the tables above;
   3. our instance not answering: the last read of the cell, for six hours (as before). An answer that came with too many models missing takes the place of that read;
   4. then, or with too many missing, **what was served without any mean**, hours of the French models or of `best_match`;
   5. then the last answer held, marked `stale`, and at last no weather, said as such: this service never makes a number up.
2. A model is missing as soon as it lacks one hour of the days told. It is then left out of all of them; the rain is told day by day, and leaves it out of that day only. No day is made of two different means.
3. `ecmwf_aifs025_single` is asked with the three others (`VIGIE_TEMPERATURE_MEAN=1`), in the same request.
4. No setting of its own: this is part of each forecast, and stops with it.
5. The judgments written before are of the full means, and do not change.

## Consequences

- **The step when a model goes or comes back is smaller than it was**: half of the hours move by 0.2 to 0.4 °C, one in ten by 0.5 to 1.2; going back to the single model moved them by 0.6 and 1.5 to 1.7.
- With the frost kept, more frosts are told that do not come (20 to 22 % for 16 to 17).
- Requests: none more.

## What this does not solve

- **The gateway of Météo-France's models is under all of these forecasts**: without it the weather of France comes from Open-Meteo, without any mean.
- **Our Open-Meteo is common to all of the other models.** When it stops, every mean goes back at once, after six hours at most, to the French models.
- **A model whose copy stopped is not missing**: Open-Meteo goes on answering with its last run. It stays in the mean until it lacks an hour. Said in ADR 0129, still open.
- The scores are those of the trials: one year, or one autumn for the wind, with the same stations.

## Tried with sources cut on purpose

On a local copy of the service, eight places of France, in full and compact, on 30 December 2026: each model cut alone, two of them, all of them, our Open-Meteo refusing, answering after 12 s or
giving half an answer, the gateway refusing or slow, and everything refusing at once. Every answer was a 200 with its weather and no hour newly empty; no strong gust of Météo-France's models was
lowered while they answered; each time the means stopped, the answer was the one the means turned off give with the same source cut. Not tried so: an outage longer than the six hours of the last good
read, which only the tests cover.
