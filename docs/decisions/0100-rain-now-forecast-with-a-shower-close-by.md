# 0100. "It rains now": the forecast's step of now, with a shower close by

- Status: accepted. Amends ADR 0082 ("it rains now" measured by the radar).
- Date: 2026-12-20

## Context

ADR 0082 reads "it rains now" on the latest radar image: rain in the pixel of the place, or at least 0.5 mm/h within 1 km. An image
covers 5 minutes and can be read 2 to 3 minutes after its end, so a shower is told at the earliest some minutes after it began. On
2026-12-20 a test place in France had thirteen brief showers in one day (5 to 20 minutes each, up to 8 mm/h), and a Home Assistant entry
showed several of them once they were over.

The entry read the API every 10 minutes. Reading the rain of now every 5 minutes, 3 min 30 s after each image (a change of the
integration only), helps, but a shower of 5 minutes is still told after it. Replayed minute by minute on the images the API keeps,
read every 5 minutes as Home Assistant now reads them, in the morning (07:15 to 10:10 UTC, six showers, 50 minutes of rain measured
on the place; the forecast's step of now as a display that reads it showed it) and in the afternoon (10:19 to 14:30 UTC, seven
showers, 70 minutes; the forecast's step of now of each answer of `/v1/rain/soon`):

| Rule, read every 5 minutes | Minutes of rain told while it rained (morning, afternoon) | "Rain" told more than 5 min from any rain | Delay at the start of a shower (mean) |
|---|---|---|---|
| ADR 0082 | 13, 19 | 15, 29 min | 8.0, 9.0 min |
| ADR 0082, or the forecast's step of now (PIAF, at least 0.1 mm/h) with at least 0.5 mm/h within 5 km | 28, 43 | 15, 29 min | 4.4, 5.6 min |
| the same with a disc of 2 km | 20, 29 | 15, 29 min | 6.0, 7.6 min |
| ADR 0082, or the forecast's step of now alone | 31, 44 | 20, 29 min | 3.8, 4.9 min |

"Rain" told far from any rain is mostly the tail of a shower already over (an image is read up to 8.5 minutes after its end): the
same for every rule. In the afternoon the forecast's step with a shower within 5 km said "rain" five times where the radar alone did
not, and the radar measured rain on the place within the next 10 minutes all five times.

The forecast's step of now is a forecast made a quarter of an hour before (PIAF is published 15 to 19 minutes after its time): alone
it missed the shower of 2026-12-13 that ADR 0082 is about, and it says rain where none falls. But where the radar sees a shower a few
kilometres away, a forecast that puts it on the place now is most often right, a few minutes before the radar can measure it there.

## Decision

It rains now at a place, where the radar is read (ADR 0082), when:

- the latest image measured rain on the place (ADR 0082, unchanged: whatever the forecast says), or
- the forecast's 5-minute step holding now is at least 0.1 mm/h **and** the latest image measured at least 0.5 mm/h within 5 km.

A forecast of rain with nothing of 0.5 mm/h within 5 km is still not rain now, and a shower within 5 km the forecast does not put on
the place now is still not rain now (2026-12-13: PIAF said dry, the shower was not told before the radar measured it there).

The second way holds in metropolitan France and Corsica only, where the steps are PIAF's, a forecast of its own. In Martinique and
Guadeloupe the steps of the half hour are the radar extended by Vigie, not a forecast, and nothing was measured there: the radar
alone decides (ADR 0082), and the disc of 5 km is not read.

**Where it goes.**

- `wet_now` of `GET /v1/rain/soon` and of `rain_nowcast` of `GET /v1/point` keep `wet_now_source` `radar`: the radar was read and
  decides (the card of Home Assistant and the app use `wet_now` only from the radar). New field `radar_far_mm_h`, the strongest class
  within 5 km, as `radar_near_mm_h`; the numbers of the rule are in the answer of `/v1/rain/soon` (`radar_wet_far_mm_h`,
  `radar_far_m`, `forecast_wet_now_mm_h`).
- `current.weather_code` of `GET /v1/point` follows: rain now turns a code without precipitation into rain at the rate measured on
  the place, else at the rate of the forecast's step; a code of rain is turned into an overcast sky only when it does not rain now.
- When the forecast's step and a shower close by say it rains, the end of that rain is the forecast's (`rain_ends_utc`).
- The frame: `ZONE` field 16 of the `GPS` zone follows `wet_now`, as before.
- The Home Assistant integration sets the weather code of now the same way between two reads of `/v1/point`
  (`custom_components/vigie/rain_now.py`, checked against the API's by `tests/test_home_assistant_contract.py`).

## Consequences

- **Cost.** The disc of 5 km (about 23 pixels at zoom 9) needs up to four tiles instead of one or two, from the same cache as the
  radar map. The tiles of the place (1 km) and those only the wider disc needs are asked together; the latter are waited for at
  most 1 second once the former are in, within the 4 seconds of the whole reading. One of them that is not served in time, fails
  or is not a drawing of the gateway leaves `radar_far_mm_h` null and the rule of ADR 0082 alone, never the reading of the place.
- **"Rain" a few minutes early or for nothing.** When the forecast's shower does not reach the place, "it rains" can be told for a
  step of 5 minutes. On the day above this did not add any "rain" far from all rain; it is bounded by the 5 km disc.
- **Clients.** Those that read `wet_now` (the card and the integration of Home Assistant, the app, the alerts of vigie-web through
  `/v1/rain/soon`, field 16 of the frame) tell a shower a few minutes earlier. Those that count the steps themselves are unchanged.
  When it rains this way the radar measured nothing on the place, so the step of now keeps the forecast's rate: the first slot of
  the integration's "rain in the hour" is the forecast's step, and the card and the app take the stronger of the forecast's step
  and the radar's rate.

## Alternatives not taken

- **The forecast's step of now alone** ("rain if the radar or the forecast says so"): the best delay (3.8 and 4.9 min), but 5 more
  minutes of "rain" far from any rain in the morning and 4 more minutes of "rain" outside rain in the afternoon: the forecast alone
  says rain where none falls.
- **A disc of 2 km**: fewer minutes told (20 against 28, 29 against 43) for no fewer false "rain".
- **Only the cadence of Home Assistant** (every 5 minutes, after each image): taken as well, in the integration; alone it tells a
  shower 8 to 9 minutes after it starts on average.
