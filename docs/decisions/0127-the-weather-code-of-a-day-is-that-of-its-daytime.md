# 0127. The weather code of a day is that of its daytime, 8:00 to 20:00

- Status: accepted
- Date: 2026-12-26, amended on 2026-12-27

## Context

`daily[].code` of `/v1/point`, the zones of `/v1/snapshot` and the `DAY` lines of the frame carried the most severe code of the 24
hours, as Open-Meteo gives it. Every client draws the icon of the day from it. A shower at 3:00 made a rainy day of a dry one.

A trial on one year (2025-12 to 2026-12) compared rules on past forecasts and the hourly measures of public stations of metropolitan
France. The figures below are those of 43 stations, forecast one, three and five days ahead, with the mean
rain of several models of ADR 0125, but without its guard of 70 % of the members, and codes of rain worked out from the amounts.
A false day of rain had under 0.2 mm from 8:00 to 20:00; a true one 1 mm or more; a strong one 10 mm, or 5 mm in one hour.

| Rule | False days of rain, a year and a place | True ones missed | Strong ones missed |
|---|---|---|---|
| Most severe code of the 24 hours (before) | 44, 54, 63 | 5, 7, 17 % | 2, 4, 10 % |
| **Most severe code from 8:00 to 20:00** | **22, 32, 44** | **9, 12, 23 %** | **3, 6, 12 %** |
| Dominant weather, and the rain when it counts | 10, 17, 24 | 20, 26, 37 % | 7, 13, 19 % |

With a false day of rain counted 1, a missed one 1.5 and a missed strong one 4, the last two rules cannot be told apart one and three
days ahead; five days ahead the rule kept costs a little more (19.1 against 18.0 for 100 days, the gap being 0.1 to 2.1). The owner chose the one that misses fewer strong rains.

## Decision

1. The code of a day is the most severe code of the twelve hours that start from 8:00 to 19:00, local time of the place. Same rule
   everywhere, for every source, compact or not (`app/collectors/day_code.py`).
2. **Only the code changes.** `rain_mm`, `rain_probability_pct`, the wind and the temperatures still cover 24 hours; the hours keep their codes.
3. The codes of the hours come with the days in the requests that exist already. For Open-Meteo, `weather_code` is asked by the hour
   instead of by the day, for the 14 days: 10 variables still, the weight stays 1.0. From the Météo-France models, 25 more hours are
   always asked, so that the third day has its daytime; they were already with ADR 0125.
4. A day that lacks an hour of its daytime takes the code its source gives for the day, else none: a missing hour is not taken for a
   fine one. MET Norway, whose first day starts now and whose later steps last six hours, uses the steps whose middle is in the
   daytime, else what is left of the day. AROME-OM uses the hours of the daytime whose code is known.

## Consequences

- **A rain of the night alone no longer shows in the icon of the day**, today included: in the evening, a storm forecast at 22:00 is in
  the hours, the total and the warnings, not in the icon. A mention of a strong rain at night would be another change.
- MET Norway alone, the last resort, has no past hour: from 20:00 on, its code of today is that of the hours left, so a rain of the
  evening shows then.
- Open-Meteo writes a whole answer with one UTC offset: past a change of time, the daytime of the days after it is read one hour off, as
  their rain totals already were.
- A day can show a dry icon beside a rain total above 0.
- The trial covers one year, not the snow nor the storms, and only metropolitan France; elsewhere the rule is a definition, not a result.
  The rule kept was compared after the first results were known. To be scored again on what the instance really served, about 2027-01-24.
- Going back is a revert: nothing is stored.

## Amendment of 2026-12-27: no rain drawn on a dry hour

Open-Meteo gives a code and an amount for each hour, and they do not always agree: on 2026-12-27 a day near Lille had the drizzle icon beside
a total of 0.0 mm and 7 hours of sun.

1. An hour under 0.1 mm whose code tells drizzle or rain (51 to 55, 61 to 65, 80 to 82) takes the code of the clouds at its end, at the
   limits of Open-Meteo, overcast when they are unknown (`app/collectors/dry_code.py`). An unknown amount changes nothing.
2. The code of a day is taken from those hours. Where the hours come without their rain (Open-Meteo's daily part: one more variable would
   raise the weight of the request), a day whose total is under 0.1 mm has only dry hours; a wetter day keeps the codes as they come, but for point 3.
3. A day said dry never draws rain: under 0.5 mm in all, with less than one chance in two of rain (or a chance that is not known), a code
   of drizzle or rain becomes the most severe code of its daytime but those (snow and freezing rain stay). The clients write "dry" by the same two bounds. The owner
   chose this rule on 2026-12-27, before and after in hand.
4. Snow, freezing rain, fog and thunder keep their code. No amount changes.
5. When it rains now (`rain_nowcast.wet_now`), the hour in progress takes the code of `current` if its own is dry. The same day, on the
   coast of the Landes, the radar saw rain in an hour forecast at 0.0 mm: there the amount was the wrong one, and it stays so.
   The code of the day does not follow the rain of now either.

A drizzle of less than 0.1 mm in the hour is no longer drawn: small rains may be missed, on purpose. A day made of such hours alone can
have a dry icon beside a total. Not covered: `current` (its amount may cover 15 minutes only, too short to call it dry), the towns of the
map, and the hours of MET Norway when it stands in (its days follow point 3).
