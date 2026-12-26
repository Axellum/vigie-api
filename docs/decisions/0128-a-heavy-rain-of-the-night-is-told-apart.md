# 0128. A heavy rain of the night is told apart from the icon of the day

- Status: accepted
- Date: 2026-12-26

## Context

Since ADR 0127 the weather code of a day is that of its daytime, 8:00 to 20:00. A heavy rain at 23:00 or at 4:00 shows in the hours and
in the rain total, no longer in the icon.

The trial of ADR 0127 also scored a mention for the night, its rule written before the results: the rain served reaches 2.5 mm in one
hour, or 10 mm in all, between 20:00 and 8:00. On one year at 98 stations of metropolitan France, a night of truly heavy rain (10 mm, or
5 mm in one hour) came 14 times a year and a place.

| Forecast | Mentions, a year and a place | Heavy nights told | Mentions with under 1 mm measured |
|---|---|---|---|
| one day ahead | 24 | 72 % | 11 % |
| three days ahead | 17 | 53 % | 13 % |
| five days ahead | 9 | 28 % | 21 % |

The rows are the only ones scored: today, the second and the fourth day were not. The trial read the rain of ADR 0125 over the whole
night, while the service stops at the midnight that ends the fifth day; without it from there on, the last row reads 11, 29 % and 27 %.
The trial did not leave the hours of snow out.

## Decision

1. Each day of `/v1/point` (`compact=false`) carries `night_rain`: the rain of the night that follows it (`rain_mm`), its wettest hour
   (`peak_mm_h`) and `heavy`, true from 2.5 mm in one hour or 10 mm in all. The API decides, so that every client says the same thing.
2. It is worked out from `rain_hourly` and `code_hourly` of the same answer (`app/collectors/night_rain.py`): no request more, and the
   mention cannot disagree with the hours shown.
3. An hour of snow does not count as rain; an hour whose code is unknown does.
4. Only from today to the fifth day after it, the last one scored. A night with an unknown hour is unknown, not dry: the key is left out.
5. `heavy` is judged on the figures told, rounded to 0.1 mm, so that they never contradict it.

## Consequences

- The clients say "Nuit pluvieuse", "Rainy night", not "heavy rain": elsewhere in Vigie a heavy rain starts at a much higher rate, and
  `heavy` only means that the night is worth a mention.
- Once the night has begun, what is left of it is told. After midnight, the night in progress belongs to the day before, which is no
  longer in the answer: its rain is in the hours only.
- It is a forecast, not a warning: nothing is notified, `local_alert_level` does not change.
- The compact answer, the snapshot, `/v1/points` and the frame of the displays do not carry it.
- Where the hours stop early, so do the nights: about 38 hours overseas (AROME-OM alone), none from MET Norway, the last resort.
- Outside metropolitan France the rule is a definition, not a result.
