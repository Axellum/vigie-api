# 0126. The temperature of the next 24 hours corrected by the stations around, worked out in shadow

- Status: proposed
- Date: 2026-12-25
- Relates to: [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0116](0116-learned-daily-minimum-in-shadow.md), [ADR 0124](0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md)

## Context

When AROME is two degrees too warm at the stations around a place, it is often too warm at that place too, and for some hours more. A trial of 2026-12-25, away from the server, learned how much of that error to carry over: on 1,630 stations
from 6 October to 14 November, scored once at 150 others, whose own measures were hidden, from 20 November to 20 December. Its rule was written before the scores. Mean error, in °C:

| hours ahead | AROME HD | corrected | less error (95 % interval) | coast | mountains | plain |
|---|---|---|---|---|---|---|
| 1 to 3 | 1.13 | 0.90 | 20 % (17 to 23) | 13 % | 22 % | 25 % |
| 4 to 6 | 1.17 | 1.04 | 11 % (9 to 14) | 6 % | 15 % | 12 % |
| 7 to 12 | 1.21 | 1.12 | 8 % (5 to 10) | 4 %, not proven | 11 % | 7 % |
| 13 to 24 | 1.28 | 1.19 | 7 % (5 to 9) | 3 %, not proven | 10 % | 7 % |

Three things were not known. They were measured before writing this.

- **What is served is not AROME HD.** For its first hours `meteofrance_seamless` is an AROME worked out again every hour, a little better already. Against that one, over 62 moments of the same month, 1 to 3 hours ahead the gain is **16 %** (12 to 20) and not 20 %; on the
  coast 7 % (1 to 12). Past 6 hours the two forecasts are the same.
- **Does the gain survive the mean of several models (ADR 0124)?** At 36 other stations, drawn at random for an earlier trial, where six of its seven models had been kept (neither the Canadian nor the British), the same recipe applied to the mean takes 31, 24, 21 and 19 % off its error, as much as it takes off AROME alone there. In the plain, 28, 15, 10
  and 10 %. On the coast (8 stations) 10 % up to 3 hours, and nothing proven after. Their figures do not compare with the table: other stations, fewer neighbours, and a few mountains with very large errors. Their own errors of October and November were among those the recipe was learned on; the month that is scored was not.
- **The temperatures that already come from elsewhere** (`with_later_temperatures`) begin 48 hours ahead: nothing in common with these 24 hours.

It is one autumn month, and the stations are new but the weather is the same as when the idea was tried. Hence a judgement on the server, in the conditions of the server.

## Decision

1. The correction is worked out **in shadow** at those 150 public stations, eight times a day, for each of the next 24 hours, and stored next to the database beside what AROME says, **what is served** and what was measured. No route serves it, no field reads it.
2. It is **off unless the owner turns it on** (`VIGIE_NEAR_STATIONS_SHADOW=1`), and needs the vigie-meteo gateway and the key of Météo-France's stations. **Open-Meteo's public API is never asked.**
3. **The recipe is the one of the trial, not learned again** (`app/data/near-stations.npz`, notice in `app/data/near-stations.md`). The code of the server was run on the inputs of the trial: 608 moments, 2,185,800 forecasts, a largest difference of 0.000002 °C.
4. **It corrects AROME HD, the forecast it was learned on, and is judged against what is served.** The two are asked in the same requests.
5. **A station is never corrected with its own measure**: the 150 are nobody's neighbours, themselves included. Their measures are only read to judge.
6. **The real hours of arrival.** A turn is at 20 minutes past the hour. On six packages of 2026-12-25, 95 stations in 100 had sent their measure within 5 minutes and 99 within 10. What is late is not there, as it would not be for a visitor.
7. **Where something is missing there is no correction, never a part of one**, and the file says which of these it was: no forecast; a forecast that has said the same for 12 hours; no station within 150 km; no measure around at this hour; too few measures before (a station needs 8 days of the last 14 at an hour of the
   day). A measure is set aside when it is outside -45 to 50 °C, more than 15 °C away from the forecast, or the same tenth for 12 hours: none was in the 3.9 million of the trial.
8. What does not answer, or a package with less than half of the stations, is asked again every five minutes for half an hour, then the turn is written without it.

## How it will be judged, written before the first file

No score is worked out before the end, except to see that the files are there.

- **When.** Once, on the first day **from 1 March 2027 on** with at least 45 days with a correction. A second time on 1 September 2027 for the summer, with at least 45 days of June to August. What is served in between, if it is, is decided on the first; the second can take it back.
- **What counts.** Every turn whose forecast was read within an hour of it, at each hour ahead where the measure and the served value are there. Where there is no correction, the served value takes its place: it is what a visitor would get. The share of the hours with a correction is given, turns of the first eight days left out.
- **Against what.** The measures of the same files, set aside by the same three tests. Compared: what is served; what is served plus the last error around, carried over as it is; what is served plus the mean error of two weeks at the same hour.
- **Groups**: 1 to 3, 4 to 6, 7 to 12, 13 to 24 hours ahead, each on its own; **the coast** (sea within 10 km, 50 stations), **the mountains** (800 m and above, 40) and **the plain** (60) told apart.
- **Proven** means that the 95 % interval of the difference, days and stations drawn again, is on one side of zero.

A group of hours is kept when **all** of these hold. The hours that are not keep what is served.

1. The mean error is at least 3 % lower than that of what is served, and proven lower.
2. It is proven lower than that of each of the two simpler corrections.
3. *Nowhere worse*: on the coast, in the mountains and in the plain, it is neither proven higher nor higher by more than 2 %. If the coast alone fails, serving it everywhere but there is a new decision, not this one.
4. Errors of more than 3 °C are not more frequent.
5. *Frost* (0 °C or less): the threat score (found, over found, missed and false) is not lower by more than 1 point.
6. At least 90 % of the hours have a correction.

**If the mean of ADR 0124 is served before the reading of September**, these files no longer hold what is served over these hours: they have to store that mean at the 150 stations first, and the count starts again from there. It cannot happen before the reading of March, since ADR 0124 asks for a summer.

## Consequences

- **What it asks a day**: 168 requests to the gateway, 24 to Météo-France's packages of stations (24 at the first turn, then three a turn), whose limit is 50 a minute. A turn takes 5 seconds, of which 0.7 of calculation (a real turn from a computer at home, the gateway being the one in service: not measured on the server). Its file was 78 KB at that first turn and is about 90 KB once there are corrections, **0.7 MB a day, about
  290 MB for the 400 days kept**. It holds no measure in memory between turns: the last two weeks are read again from the files, about 120 small ones.
- Every hour can have a correction a week after it is turned on (the first turn already reads a day), and the mean of two weeks is whole after 14 days.
- **To serve it one day** the same calculation would be made for any point: its neighbours are found by the same function, and the errors of all the stations have to be ready. That is not written here.
- **The tide is not one of the numbers.** Asked by the owner, and looked at on the same day: at 80 stations of the Channel and the Atlantic, over three months, the error of AROME between high and low water does not differ by more than what a false tide gives (0.05 °C, for 0.06 by chance), nor at the 32 near wide
  flats. A difference of 0.2 °C would have been seen. Not known: a summer at the bays, for which only a few stations have a year of forecasts here.
- If it is served, the stations and AROME are credited and it is named in `derived` (ADR 0001).

## Not chosen

- **The errors of what is served instead of AROME HD's**: the past hours it tells are those of the hourly AROME, which no archive keeps hour by hour. The recipe could not be proven the same.
- **The last error carried over as it is**: nearly as good up to 3 hours, worse than nothing on the coast past 6.
- **Other coefficients for the coast and the mountains**: tried, no gain.
- **The wind**: tried first, no gain that holds.
