# 0082. "It rains now" measured by the radar

- Status: accepted. Amended by [ADR 0100](0100-rain-now-forecast-with-a-shower-close-by.md) (a shower close by) and
  [ADR 0101](0101-rain-now-intensity-measured-by-the-radar.md) (the intensity). Builds on ADR 0063 (the rain soon for alerts) and ADR 0050 (the radar of the Antilles extended by Vigie).
- Date: 2026-12-13

## Context

On 2026-12-13, between 14:05 and 14:40 UTC, a shower crossed the south-west of France. Under it, the radar mosaic of Météo-France
measured 0.5 to 8 mm/h for twenty minutes. At the same places:

- `GET /v1/point` answered PIAF steps of 0 mm/h at "now" (at 14:17 UTC: twelve rates of 0 but one of 0.24 mm/h half an hour
  ahead), `rain_expected_60m` false, and the model's weather code 3 (overcast).
- A Home Assistant entry said "cloudy, no rain, next rain in 30 to 40 minutes" all through the shower; each new reading pushed
  the "next rain" further.
- The alert "rain in 15 minutes" of the Vigie app was sent at 14:14 UTC, from one PIAF reading that saw the rain at the next step;
  the next reading did not see it any more, and the app drew a dry sky.

The tiles of PIAF were compared with the radar images of the same times over a box of 170 km around the shower: they agree best
at the same time (no shift of the forecast in time), and the values of `rain_nowcast` agree with the tiles cell by cell (no shift in
space). The cause is when PIAF is published: **15 to 19 minutes after its time**. The run read at 14:10 UTC was made at about
13:50; its step of "now" was a forecast made 20 minutes before, and the shower had grown since. The run of 14:15, read at 14:32,
did have the shower over the places at 14:20 and 14:25, steps already over when it was published.

The radar mosaic is published about **2 minutes** after the end of its 5 minutes of rain. It measures what the forecast can only
foresee.

## Decision

**Whether it rains now is read on the latest radar image**, where the rain of the next minutes comes from Météo-France (metropolitan
France and Corsica, where PIAF is read; Martinique and Guadeloupe, where the radar is extended). The forecast keeps the steps
ahead: "rain in 12 minutes" still comes from PIAF (or the radar extended in the Antilles).

**What is read.** The tiles the gateway draws for the radar map, through the same collector and cache (`MeteoFranceRadarCollector.tile`),
at zoom 9: one pixel is about 220 m, and up to that zoom the gateway draws one 500 m cell of the mosaic per pixel, without pooling.
The index of the palette of a tile is the intensity class of the cell; it is turned back into the lowest rate of its class with the
legend the gateway gives with its images (0.1, 0.5, 1, 2, 4, 8, 16, 32, 64 mm/h). Nothing finer than the classes of the map is read,
so "it rains" on the API is "the map shows a colour there".

**The rule.** It rains at a place when the latest image, ending at most 15 minutes ago:

- measured at least 0.1 mm/h (the first class) in the pixel of the place, or
- measured at least 0.5 mm/h (the second class) within 1 km of it.

The drops measured some hundreds of metres up drift with the wind before they reach the ground, and a place lies anywhere in its
500 m cell: a real shower 800 m away counts. The lightest class at the edge of the disc does not: it is the frayed edge of a shower,
often rain that does not reach the ground. When the tiles of the latest image cannot be read, the image before it is read if it is
recent enough; with no image of the last 15 minutes nothing is said (unknown, never dry).

**Where it goes.**

- `GET /v1/rain/soon`: `wet_now` is the radar's (`wet_now_source` `radar`, else `forecast`); the radar takes the place of the
  forecast's step of now when the start and the end of the rain are worked out: rain measured starts with the current step; no rain
  measured means the current step is not rain, whatever the forecast said. Rain measured that the forecast has neither at the
  current step nor at the next one is rain it has not seen: its end is not known (`rain_ends_utc` null). New fields: `radar_utc`,
  `radar_mm_h`, `radar_near_mm_h`; the rule's numbers are in the answer (`radar_wet_at_mm_h`, `radar_wet_near_mm_h`,
  `radar_near_m`). The alerts of vigie-web read `wet_now` and `rain_starts_utc` and need no change: a shower the forecast missed is
  told when the radar sees it on the place.
- `rain_nowcast` of `GET /v1/point` (compact or not): the same `wet_now`, `wet_now_source`, `radar_utc`, `radar_mm_h`,
  `radar_near_mm_h`. `rain_expected_60m` is also true when the radar measures rain now. The steps (`rate_5m_mm_h`, `mm_per_step`)
  stay the forecast's, as the source gave them.
- `current.weather_code` of `GET /v1/point`: rain measured turns a code without precipitation into rain (61, 63, 65 by the WMO
  bounds of 2.5 and 7.6 mm/h, or snow 71, 73, 75 under 0.5 °C); nothing measured within 1 km turns a code of rain (61 to 65, 80
  to 82) into 3 (overcast). Drizzle (too fine for the radar), freezing rain, snow and thunderstorms stay the model's. When the code
  is changed, `current.model_weather_code` keeps the model's.
- The frame: `ZONE` field 16 of the `GPS` zone is `0` while the radar measures rain there; field 13 is the code above.
- The Home Assistant integration: the weather entity follows `current.weather_code` (so it says "rainy" under a shower the model
  does not have); the first slot of the Météo-France-style "rain in the hour" and "next rain" sensors is the radar's, as
  Météo-France's own product starts with its radar; the rain sensor gives the new fields as attributes. The card says "it is
  raining" from `wet_now` while the radar image is at most 20 minutes old, and its bars of the hour take the radar's step of now.

## Consequences

- **Cost.** One more read per place: the radar frames (already read by `/v1/point` for its tiles) and one tile of zoom 9, rarely
  two to four when the 1 km disc crosses the edge of a tile. A tile covers about 56 km and is kept in memory (600 tiles): the
  places of one area share it. No new provider, no new request to Météo-France.
- **The radar may not see a place.** A place beyond the range of the radars is drawn transparent, like a dry one. Only the places
  where the rain of the next minutes is Météo-France's are read, where the mosaic covers the land; PIAF itself is drawn from that
  mosaic. A place of the PIAF box outside France, near the edge of the mosaic, may read dry where it is not seen.
- **A class, not a rate.** `radar_mm_h` is the lowest rate of a class: 0.5 means "0.5 to 1 mm/h". It is enough to say whether it
  rains; the amounts of the hour stay the forecast's.
- **Clients that count the rain themselves** (Meridien, the Android app, the site's home page) read the steps of `rain_nowcast`
  today; they should read `wet_now` for "it rains now" and the steps after now for "rain in N min". Each in its own repository.

## Alternatives not taken

- **A point reading in the gateway** (`GET /v1/radar/france/point`): the exact accumulation of the cell, not a class. It needs a
  new route in vigie-meteo and its deployment; the classes are enough for "it rains", and they match the map people see.
- **The two latest images** ("wet when either is"): it would hold "it rains" 5 minutes after the end of each shower; the alerts
  already have their own 30 minutes of dry spell to tell a new shower.
- **The pixel of the place alone**: on 2026-12-13 a shower was at 600 m of a place one image before it reached it; the 500 m cell and
  the drift of the drops make the pixel alone too strict.
- **Correcting the forecast's steps with the radar**: the steps would no longer be the source's; the forecast keeps what it says.
