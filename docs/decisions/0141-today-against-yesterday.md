# 0141. Today's warmest hour is compared with yesterday's

- Status: accepted
- Date: 2026-12-27

## Context

"6° cooler than yesterday" helps to dress in the morning. `/v1/point` gave no temperature of a past hour, and the maximum of a day
(`daily[].tmax`) is that of 24 hours: on the Landes coast, 26 December 2026 had its warmest hour near 22:00 (14 °C) after an afternoon
at 11 °C. Two such maxima compared would have said nothing of a day 3 °C warmer.

Tried on past forecasts of Météo-France's models and the hourly measures of its stations, 23 September to 24 December 2026. The mention
was called right when the stations measured a difference of at least 1 °C the same way.

| What is compared, at 80 stations (6,857 days) | Said | Right | The other way |
|---|---|---|---|
| in the morning, from 2 °C | 54 % of the days | 86 % | 4.9 % |
| **in the morning, from 3 °C** | **31 %** | **95 %** | **1.8 %** |
| in the morning, from 4 °C | 17 % | 98 % | 0.4 % |

"In the morning": yesterday from the hours the latest runs have rewritten, as `past_hours` gives them, today from the run of 0:00 UTC. The
temperature at the same hour of the day before is a poor guide: at 8:00, when it was 3 °C away, the day did not follow in 47 % of the
cases (1,765 stations, the same autumn).

## Decision

1. `/v1/point` (`compact=false`) carries `compared_with_yesterday`: the warmest of the hours 8:00 to 20:00, local time, of today and of
   yesterday, their difference, and `notable`, true from 3 °C written as a whole figure (2.5 °C). The API decides, so that
   every client says the same thing. `today_hours_c` and `yesterday_hours_c` are the 24 hours of each day, for a page that draws them.
2. Both days come from one answer of one source, for one place and one altitude (`app/collectors/yesterday.py`). Yesterday is what the
   models have calculated, not what a station measured: a station is rarely at the place, and its own offset would be told as a change of
   weather. A client must not call it a measure.
3. Every hour compared must be known, on both days. Else the key is left out: overseas (AROME-OM gives no past hour) and with MET Norway.
4. The mention ends at 20:00 (`until_utc`): the day is over, and an answer kept from the day before must not be told the next morning. The
   key stays until midnight, for the page opened to look at the two days; `date` says which day it speaks of.
5. The answers already asked for the hours carry 48 past hours instead of 24. The other series keep their 24.

## Consequences

- No request more. Read on the server on 2026-12-27, the answer of the gateway's Open-Meteo is 16 % larger (11.5 to 13.3 kB) and as
  quick; the 48 hours are there. The key itself is about 390 bytes of `/v1/point`. The weight counted for a request is unchanged: our rule counts whole days, not past hours.
- Outside metropolitan France, and in spring and summer, the rule is a definition, not a result.
- On the day the clocks change, the hours before the change are read one hour off, `until_utc` too until then; the day after, the 0:00 of
  yesterday only.
- A client that shows another moment than now does not show it: it speaks of today.
