# 0151. An icon says when the scenarios disagree with it, from the fourth to the thirteenth day in France

- Status: proposed, **off by default, on trial**. Nothing is to be shown to everybody before the reading of February 2027 described below, and the owner's yes.
- Date: 2026-12-31
- Relates to: [ADR 0127](0127-the-weather-code-of-a-day-is-that-of-its-daytime.md) (the code of a day), [ADR 0149](0149-the-sixth-to-the-eighth-day-told-by-two-models.md) (the days six to eight)

## Context

From the fourth day on, the icon of a day is often wrong, and nothing tells a sure one from a guess. ECMWF runs 51 scenarios of the same days. Over 47 days of one autumn (55 French stations, the days four to fourteen),
an icon made from ECMWF's single forecast was right:

| Scenarios that agree with the icon | Icon right, of 100 | On the days kept for the examination |
|---|---|---|
| under 40 % | 35 | 29 |
| 40 to 75 % | 67 | 70 |
| 75 % and more | 90 | 93 |

The two cuts were chosen after all of these days had been seen, and one autumn is one autumn. A rule to check them once, on 39 winter days and 60 stations drawn beforehand, was written on 2026-12-27, before any of it was read. The archive keeps
some 94 days, so it is read between 25 February and 10 March 2027.

## Decision

1. A new field of the days of `GET /v1/point` with `compact=false`, `icon_certainty`: `low`, `medium` or `high`, the cuts above. An agreement is the part of the scenarios with 1 mm or more from 8:00 to 20:00, Paris time, when the icon shows rain or
   snow (code 51 and more), and the rest of it when it shows a dry day. The key is **left out** when it is unknown: before the fourth day, out of metropolitan France, without a run of the last 36 hours, and always without the setting.
   A key left out never means a sure day; `high` does.
2. **Off by default**: `VIGIE_ICON_CERTAINTY_FILE` names the file; without it nothing changes. A client that shows it does so behind a setting of its own, off too, until the reading of February.
3. **The scenarios are read by a program beside the API** (`sidecars/scenario_share`, an image of its own), run by a timer in the morning. It writes one file of 80 kB; the API reads that file and asks nobody.
   - Its reader, `omfiles`, is under the GPL, version 2 only, which cannot be combined with the AGPL, version 3, of the API. The two programs share a file of numbers, no code. The program is under the MIT licence.
   - **The reader can crash**: on Windows it ended with an access violation in most of the reads of the whole country, with its asynchronous and its ordinary reader alike. The likely cause, not proven, is a decoder that reads a few bytes past
     the end of its buffer. On Linux (x86-64), three reads of three ended well; the image was then built and read once on x86-64 and once on ARM64. In the API such a crash would stop the service; here the file of the day before stays, and the next turn of the timer tries again.
   - Its memory and its time are not the API's.
4. It reads the **whole of metropolitan France**, never a place.

## Consequences

- One read a day: 35 MB, some 770 requests, 17 s, 4 s of processor, 100 MB of memory (measured on a PC under Linux on 2026-12-31, not on the server). A read is cut at 100 MB.
- The API takes 0.4 MB of memory and, for a place, the nearest of 8,417 points.
- **The archive may go without a word.** Its page says that ensemble models are not published on AWS, yet the files of this one are there each day since 2026-10-31. Without them the levels stop after 36 hours, and nothing else changes.
  `vigie_api_icon_certainty_run_timestamp_seconds` gives the age of the run held.
- **The icon served is not quite the one of the trial**, which was that of ECMWF's single forecast. Where their settings are on, the days four and five are told by IFS and GFS (ADR 0125) and the days six to eight by
  the mean of two models (ADR 0149). The level is about the icon served, whatever tells it; how often that one is right has not been measured, and the rule of February asks for a week of comparison of the two icons before anything is turned on for everybody.
- At midnight the days move by one while the run stays: the thirteenth day has no level until the run of the morning.

## Going back

Take the setting away and restart. Nothing is stored but the file.

## Not chosen

- **Reading the scenarios in the API**: the licence, the crash and the memory above.
- **A self-hosted Open-Meteo**: its synchronisation cannot copy the scenarios.
- **ECMWF's own open data**: one field of the world for each scenario and each step, many times the bytes.
- **The whole file**: 517 MB a day.
