# 0047. The weather of several places in one request, for the weather icons of a map

- Status: accepted
- Date: 2026-11-28
- Number: given by `scripts/prochain_adr.py` on 2026-11-28.

## Context

The map of the site is to show the weather of the towns it displays, as small icons (an icon, the temperature, the rain of the
next hours, a strong gust), with a short card on hover and the dashboard card of Home Assistant on a click. A map of France at
the zoom of the home page shows thirty to forty towns. The API had no request for more than one place: `/v1/point` answers one
place with its hazards, marine, air and fires, and the server in front of it limits it to 10 requests a minute and 120 an hour
per address (sketches of 2026-11-28: 12 of 55 towns could not be read in a row before the limit).

Two ways were weighed: asking a weather model for many coordinates at once (Open-Meteo takes lists), or reading each place as
`/v1/point` reads it. The first is cheaper per place, but in France `/v1/point` reads the Météo-France models through the gateway,
adds the PIAF rain of the next hour and keeps each forecast cell in a cache: an icon read another way would disagree with the card
opened on a click.

## Decision

1. **`GET /v1/points`** takes 1 to 40 places as repeated `at=lat,lon` (WGS84) and answers, for each, in the order asked: its
   position, offset, provider, `current`, `rain_nowcast` (without the radar), `hours` coming hours (1 to 72, 36 by default; the
   fields an icon and a short card draw) and `days` days (1 to 14, 5 by default). Anything else is refused with a 422.
2. **Each place is read as `/v1/point` (`compact=false`) reads it**: `fetch_weather_with_fallback` with its hours, the same
   sources, fallbacks, grid and caches. A place therefore agrees with `/v1/point` there, costs what `/v1/point` would cost, and
   nothing when its cell was read in the last minutes; two places of one cell share one reading (the collectors join the
   requests in flight).
3. **Bounded**: at most 8 places are read at a time, and a place is waited for at most 25 s. A place whose reading fails or takes
   longer has `current` null and empty lists; it never takes another's weather, and the others keep theirs.
4. **The weather only.** No hazards, marine, air or fires: the place opened on a click asks `/v1/point`, as now.

## Consequences

- A map of 40 towns costs one request to the API instead of 40, and the providers no more than 40 points would (less once the
  cells are in the cache).
- The server in front of the API needs its own limit for `/v1/points` (one request can read 40 places); it is set with the map of
  the site (vigie-web), whose server reads the towns for its visitors and keeps them in its own cache.
- `rain_nowcast` has no radar tile here: the radar of the map is its own layer.

## Amendment of 2026-12-22: a place at an altitude

The Pistes page of the Android app draws a ski area in section from the weather of its top and of its foot, two reads of
`/v1/point?elevation=`. Those reads wait their turn at the share of `/v1/point` the app keeps under the server's 10 a minute, and the
second area opened within a minute waited 40 to 54 s for one of its ends (measured on a phone on 2026-12-22).

1. **`at=lat,lon,elevation`**: a third number is the altitude, in metres, the weather of that place is computed for, checked and
   snapped to 50 m as `elevation` of `/v1/point` (-500 to 9,000 m; anything else, or a fourth number, is refused with a 422 that
   names the place by its rank only). The place is read as `/v1/point?elevation=` reads it: the same call, the same cache entries,
   the same values, one reading of the providers per altitude, as two `/v1/point` would cost. Its weather code of now and its rain of
   now are those of `/v1/point` too, read on the radar where its rain is measured (ADR 0082, 0100 and 0101): the section draws the
   weather of now at each end. Its `rain_nowcast` therefore carries the fields of the rain of now (`wet_now`, `wet_now_source`,
   `radar_utc`, `radar_*_mm_h`) that point 1 of the decision leaves out; not the link of the radar tiles. A place without an
   altitude keeps the model's code of now and its `rain_nowcast` without the radar, as it always did (point 3).
2. **Such a place says its altitude** (`elevation_m`, the snapped one) and gives the low cloud cover of its hours (`cloud_low_pct`),
   which the section draws, and the hour by hour temperature over the days of `/v1/point?compact=false&elevation=`
   (`temp_hourly`: the same function on the same reading), which the curve of the days at the top draws. A client that asked an
   altitude and finds no `elevation_m` is talking to an instance without this amendment, and reads `/v1/point` instead.
   `temp_hourly` came the same day, after a review found that the app's top lost that curve: a place with an `elevation_m` but
   no `temp_hourly` key comes from the instance deployed in between, and a client that needs the curve reads `/v1/point` there
   too. A place at an altitude that could not be read keeps the key, null.
3. **A place asked without an altitude reads as it always did, byte for byte**: no `elevation_m`, no `cloud_low_pct`, no
   `temp_hourly` (the site, the Home Assistant card and the screens read this route; `tests/test_points_elevation.py` compares
   three answers with the ones recorded before the change).
4. The limits of the server in front of the API are unchanged: the top and the foot are one request of `/v1/points` (20 a minute
   and 100 an hour for an address) instead of two of `/v1/point` (10 a minute and 120 an hour). A request still reads the providers
   for 40 places at most, but these may now be 40 altitudes of one position rather than 40 cells.
5. The count of the cells the towns summary holds (ADR 0089) leaves the places at an altitude out of the summary: the summary is
   read at the altitude of its cells, so it could never give them.
