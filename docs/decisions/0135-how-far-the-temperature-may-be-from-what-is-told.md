# 0135. How far the temperature may be from what is told, for the next three days, off by default

- Status: proposed
- Date: 2026-12-27
- Relates to: [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0124](0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md), [ADR 0129](0129-the-temperature-in-two-and-three-days-told-by-four-models.md)

## Context

Vigie tells one temperature for an hour of tomorrow, and says nothing of how sure it is. The models it reads already say something of it: when they are far apart, the forecast is wrong by more.

A trial away from the server learned a range on the days of 2026-09-24 to 2026-11-10 at one half of the French stations, and tried it on those of 2026-11-14 to 2026-12-21 at 883 stations of the other half, with the three models the server reads (Météo-France's, ECMWF's, ICON-EU). The range holds the measure:

| share of the measures inside | next day | in 2 days | in 3 days |
|---|---|---|---|
| each hour | 84.4 % | 83.1 % | 81.3 % |
| lowest of the day | 81.4 % | 78.9 % | 77.8 % |
| highest of the day | 82.8 % | 81.5 % | 82.3 % |

On the coast, in the mountains and elsewhere, each share is between 75.2 and 88.6 %. The range of an hour is 3.9, 4.4 and 4.7 °C wide on average. Against a range of the same width every day, its score (width, and ten times what the measure is beyond it) is 10.6 to 17.0 % lower. The third of the days with the widest range had errors 1.4 to 1.8 times those of the narrowest third.

**What the trial does not show.** It is one autumn, and those last weeks had already been looked at once, for a neighbouring calculation: it is not a new proof. And the range is too narrow where it matters most:

- **on the days it calls the least sure** (the highest known to 4.5 °C or more, or the lowest to 6 °C or more: 6, 14 and 25 % of the days, with errors about twice those of the others), it holds the highest 58, 66 and 76 % of the time only, and the lowest 74 to 76 %;
- **on the days that stay below zero**, it holds the highest 56 to 63 % of the time.

## Decision

1. `/v1/point` can carry `temperature_range`: for each hour of the next three local days, and for the lowest and the highest of each, the bounds the measure falls in about eight times out of ten (`share_pct` 80). Nothing that was served changes.
2. **Off unless the owner turns it on** (`VIGIE_TEMPERATURE_RANGE=1`). Off, nothing more is read and the answer has the same bytes as before. It needs an Open-Meteo of the instance's own: the public API is not asked.
3. Around the mean of the three models, each bound is a straight line of their standard deviation (`LINES` in `app/services/temperature_range.py`), one for the hours, the lowest and the highest, for each day, above and below 800 m. The range is then widened, where it has to be, to hold the temperature that is served.
4. **A day in full or not at all**, and only from October to March, in metropolitan France, in the full answer of `/v1/point` (not for several places at once). Without a model, an hour or a height, the days stop there.
5. The two world models are read with the reader of ADR 0129: one request for the two settings together.

## The silent check of the winter, written before its first file

**No new shadow.** The files of ADR 0124 (`VIGIE_TEMPERATURE_MEAN_SHADOW=1`) keep, at 279 stations and four times a day, what each of the three models said and what was served. The range is worked out from them afterwards by `bounds`, the very function that would serve it.
**One thing is not in them**: at 500 m and above, the lowest and the highest of the third day are served from another model than the hours of that day (`DAY3_TEMPS_FROM_PUBLIC`), and the files keep the hours only. So these two are judged, on the third day, at the places under 500 m; the 63 others are worked out without the widening, which can only make fewer measures fall inside,
and must hold 70 % of them. The trial took the hours too. Turning that shadow on is the owner's decision; it also starts the count of ADR 0124.

- **Which days.** From the first full day of files to 2027-02-28, at least 45 days, read **once**, from 2027-03-01 on. No day after 2027-02-28 is looked at. The turn of 11 UTC decides. A turn that is not there, or that lacks one of the three models or the served values, is left out, and their number is given.
- **Against what.** Météo-France's hourly measures. The lowest and the highest are those of the 24 hours of the local day, as in the trial.

For the hours, the lowest and the highest, on **each** of the three days, all of these:

1. 75 to 87 % of the measures inside;
2. at least 70 % on the coast (the sea at 10 km or less), in the mountains (800 m and above) and elsewhere; a class without a case fails;
3. at least 70 % where the three models together say 0 °C or less;
4. no week under 60 %, among those that have at least half the cases of an average one;
5. a score at least 3 % better than a range of the same width every day (above and below 800 m apart) which is itself fitted on that same winter, and proven better (weeks drawn again, 95 %);
6. errors at least 1.3 times larger on the widest third of the days of a station than on the narrowest;
7. at least 65 % on the days it calls the least sure: for the lowest, those whose lowest is known to 6 °C or more; for the highest, those whose highest is known to 4.5 °C or more.

A share worked out on fewer than 200 cases decides nothing in 3 and 7. If one of them fails, the range is not served as it is: the lines may be learned again on that winter, and are then to be judged on other days. **Replayed by this rule, the trial would have failed**: 3 for the highest of the first two days and the lowest of the third, 5 for the highest of the third (better, not proven), 7 for the highest of the next day. The hours, and the lowest of the first two days, would have passed. The rule was not made softer for that.

## Consequences

- One request an hour at most for a cell of the cache, of about 4 KB, to the instance's own Open-Meteo; 3 to 5 ms when it was measured. A cold answer waits for it one second at most, beside its other reads.
- The three models had no hole over these three days when read on 2026-12-27.
- The credit names the three models, and only when the range is there.
- The site and the apps show nothing of it yet. A text that shows it only on the least sure days cannot say "eight times out of ten".

## Not chosen

- **A range centred on the temperature that is served**: its score is 4 to 12 % worse.
- **The same width every day**: simpler, and what the rule compares with.
- **The scenarios of the ensemble models**: the instance does not copy them.
- **Spring and summer**: nothing was looked at.
