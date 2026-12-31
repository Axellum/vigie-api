# 0145. The gusts of the next two days in France, told by three models without lowering a strong one

- Status: accepted, **as a trial**. Off by default; the owner decides whether an instance turns it on.
- Date: 2026-12-30
- Relates to: [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0133](0133-the-direction-of-the-wind-told-by-three-models.md)
- Amended by: [ADR 0147](0147-when-a-model-of-a-mean-is-missing.md): with one model missing, the rest goes on; [ADR 0152](0152-the-wind-of-a-beach-is-that-of-the-weather.md): the beaches of France tell them too

## Context

The gusts of the hours, in France, are those of `meteofrance_seamless`: AROME up to 51 hours, then ARPEGE. The plain mean of several models has a lower error, but it flattens the strong gusts, those that matter.

An earlier trial, away from the server, wrote a curve that gives the mean of three models as many strong gusts as the forecast served ("the stretch"). Its curves come from the forecasts of 2026-09-24 to 2026-11-10 alone, and never from a measure. It is to be judged on a new winter (one read after 2027-03-31).

Before serving anything, it was scored again on what this service would really do: 727 French stations, 88 days from 2026-09-24, the runs of 00 UTC. **As it is, it was refused**: the hourly error is lower and there are fewer false alarms, but fewer windy days are announced (days with a gust of 70 km/h, the next day: 44 % found for 49).

So a guard was added: from 40 km/h said by Météo-France's models, what is told is the higher of the two forecasts.

| Told against served | next day | in 2 days |
|---|---|---|
| Mean error of the hour (km/h) | 6.33 for 6.67 | 7.12 for 7.67 |
| Mean error of the strongest of the day (km/h) | 7.36 for 7.73 | 8.10 for 8.44 |
| Days with 50 km/h: found / false alarms (%) | 74/16 for 68/14 | 72/18 for 67/17 |
| Days with 70 km/h: found / false alarms (%) | 57/24 for 49/23 | 54/28 for 48/28 |
| Hours with 50 km/h: found / false alarms (%) | 71/33 for 62/29 | 67/38 for 58/36 |

In Germany (269 stations, hours only, where nothing had been chosen), the hourly error was 6 and 8 % lower, and more gusts of 70 km/h were found (42 % for 30 the next day) with fewer false alarms (49 % for 55).

### What this does not prove

- **The guard was chosen after the scores were read**, on the same autumn and with the same storms, six of them. Only Germany had not been used, and it often had the same storms. This is why it is a trial.
- One autumn: no winter, no summer. Sea breezes and the gusts of thunderstorms are missing.
- The guard only ever adds strong gusts to those served, so false alarms rise: 33 % of the hours announced at 50 km/h for 29 the next day.
- The curve of the next day was made with ICON-D2 where it exists; ICON-EU is read here, in these tables too.

## Decision

1. `VIGIE_GUST_MEAN=1` turns it on (read at start, **off by default**), apart from the setting of the direction. The same needs, and one read for both.
2. In France, the gusts of **tomorrow and of the day after it** (local days): the mean of `meteofrance_seamless`, `ecmwf_ifs` and `dwd_icon_eu`, through the frozen curve of its day (`app/data/gust-stretch.json`). Open-Meteo gives the gust of the hour before a time: that of an hour is the one at its end, for the three.
3. **The guard**: from 40 km/h said by Météo-France's models, never lower than them; from 30 km/h, more and more so.
4. A gust is never told below the wind of its hour. The `gust_max` of a day is the highest of its hours.
5. The passage takes six hours at both ends, **inside the two days**: no hour around them moves.
6. **The two days in full, or nothing changes**: an hour that one model lacks, an instance that does not answer or is late, and what was served until then is served.
7. **It is judged on the winter**, on the forecasts kept outside this service, which what is served does not touch: the days from 2026-12-28 to 2027-03-27, read once after 2027-04-01, but for the weeks kept aside for other trials. Kept only if, for each of the two days, the hourly error is lower, as many days with 70 km/h are found, and their false alarms are not more than 3 points higher. A day that fails goes back to Météo-France's. The judgment of the stretch alone, written before, stays as it is.
8. **Going back**: `VIGIE_GUST_MEAN=0` and a restart. Nothing is stored.

What is left alone: now and today, the third day and those after it, the wind, the warnings (they come from the weather services), the wind of the surf and of the sea (another source), an altitude asked by the caller, places out of France.

## Consequences

- **Requests**: none more when the direction is told already, else one by cell and by hour. None to the public API. It shares the six places of the instance with the other small reads and with the calculations in shadow: with all of them on and a slow instance, a visitor can wait for a place, two seconds at most. To be watched once it is on.
- **Memory**: 1 kB more a cell.
- The gusts told are a little higher than before on average. A day announced windy by one of the two other models only is told windy more often.
- A gust between 30 and 40 km/h can be told lower than before, when the two other models see less. No warning starts there, but the comfort of a ride or of a ridge is worked out from 30 or 35 km/h on some pages.

## Not chosen

- **The stretch without the guard**: fewer false alarms, but strong days missed.
- **The third day**: after 72 hours, and in the day itself until the evening, a visitor is given `best_match`, not Météo-France's models. The guard would not see its strong gusts: in a check, a day at 90 km/h would have been told 54. Guarding both forecasts found many more windy days (at 688 stations, 58 % for 43 at 70 km/h) at the price of 7 points of false alarms more: to be studied apart.
- **The wind itself**: its hours were nearer, but not its strongest value of the day (5.36 km/h of error for 5.16 the next day, 5.70 for 5.66 in two days).
- **A correction learned at each station**: only good at the station itself.
