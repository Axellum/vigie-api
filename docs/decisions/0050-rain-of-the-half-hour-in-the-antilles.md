# 0050. The rain of the next half hour in Martinique and Guadeloupe, from Météo-France's radar extended by Vigie

- Status: accepted. Completes [ADR 0037](0037-radar-mosaics-of-the-overseas-areas.md) (the overseas radar mosaics): the ANTILLES mosaic now gives a
  short forecast too, in Martinique and Guadeloupe only. La Réunion and New Caledonia are **not** decided here.
- Date: 2026-11-28

## Context

In metropolitan France `rain_nowcast` gives the rain of the next hour from Météo-France PIAF. PIAF covers metropolitan France only.
In the Antilles the model of the islands, AROME-OM ([ADR 0033](0033-weather-of-the-overseas-territories-from-arome-om.md)), gives
hourly rain, so `rain_nowcast.mm_per_step` was `null` there: the apps could not say "rain in 10 minutes". The showers of the islands
are short and move fast with the trade wind. An hourly model does not catch them; the radar sees them.

Météo-France publishes the ANTILLES radar mosaic every 5 minutes, the image the API already relays as tiles (ADR 0037). It is a
measure, not a forecast. A forecast was made from it on a bench, outside this repository: the latest image moved along the motion of
the showers of each island, measured over the last 30 minutes, then compared with what the radar saw afterwards. On 11 hours of
images of both islands (28 November 2026), the vigie-meteo gateway's own documentation gives these figures for the first 30 minutes:
a CSI of 0.28 at the towns, against 0.14 for the rain left where it is and 0.01 for AROME-OM's hourly rain. Beyond 30 minutes the
CSI falls to 0.05. The method was then written into the gateway (`GET /v1/radar/antilles/nowcast`), and its code was replayed on the
140 images of the bench: same rain-or-dry verdict as the bench for 99.97 % of the steps, same score within 0.01.

## Decision

1. **A collector of the gateway's half hour** (`app/collectors/radar_half_hour.py`, provider `meteofrance_radar_nowcast`): for a point
   in Martinique or Guadeloupe (the boxes of the gateway, drawn on the bench), six 5-minute rates (mm/h, 0 under 0.5 mm/h) from the
   end of the latest radar image. The answer is kept 2 minutes per cell of the rain grid (0.01 degree). A copy whose first step is
   more than 20 minutes old is not used. A step the radars do not see makes the whole half hour unknown: it is never completed.
2. **`rain_nowcast` gives the half hour in the islands, and says so.** `horizon_minutes` is 30 (60 everywhere else, and in older
   answers that lack it). `rate_5m_mm_h` holds the six rates, `mm_per_step` their two quarter-hour sums, `start_utc` the end of the
   image. `max_mm_h` is the highest rate. `rain_expected_60m` is `true` when a step has more than 0.05 mm, else `null`: a dry half
   hour says nothing of the rest of the hour. The block's credit is that of the radar extended by Vigie alone. The half hour takes
   the place of the weather provider's rain of the hour there (an hourly model, or Open-Meteo's interpolated 15-minute rain when
   AROME-OM fails).
3. **Nothing beyond 30 minutes.** The measures support 30 minutes, not 60. The API gives no third or fourth quarter-hour, and the
   clients say "in the next half hour", not "in the hour".
4. **Screens that read an hour stay unknown.** The embedded frame (`RAIN5M`, `ZONE` fields 16 to 18) needs four quarter-hours: for such
   a GPS point it leaves them empty. The zones of `/v1/dashboard` keep their weather provider's rain. In the Home Assistant
   integration the "rain in the hour" sensor and the Météo-France-style "next rain" sensor stay unknown. The card draws the half hour
   with its own words.
5. **On with the gateway.** The collector exists when `VIGIE_METEO_GATEWAY_URL` is set, and `VIGIE_METEO_GATEWAY_OVERSEAS=0` turns it
   off with the rest of the overseas weather. It has its own line in `/v1/health` and a ceiling of our own of 3,000 points every 5
   minutes. It sends no request to Météo-France: the gateway reads the radar files it already reads for the tiles.

## Consequences

- In Martinique and Guadeloupe the apps can say "rain in 10 minutes" or "no rain in the next half hour", credited to "Météo-France's
  radar, extended by Vigie". It is a forecast of ours made from a Météo-France measure, not a Météo-France forecast, and the credit
  says so. **Not for safety.**
- The score of 11 hours of one day is not a season. The bench runs until 5 December 2026; its later figures may change the threshold
  or the horizon.
- The Antilles boxes are drawn twice, in the gateway and in this API (this API's are 0.01 degree inside the gateway's, so that a point
  moved to its cell is still served). A change of the islands served is a change in both repositories.
- Saint-Martin and Saint-Barthélemy lie inside the ANTILLES grid but outside the bench's boxes: they keep their weather provider's rain.
