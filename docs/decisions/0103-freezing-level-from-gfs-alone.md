# 0103. The freezing level comes from GFS alone, the same at every altitude of a place

- Status: accepted. Changes the source of `freezing_level_m`, first given by `best_match` of Open-Meteo.
- Date: 2026-12-21

## Context

`freezing_level_m` is in the hours of `/v1/point` (`hourly`, `hourly_all`). The models of Météo-France do not give it, so it was
read from the hourly part of Open-Meteo (`freezing_level_height`, model `best_match`) and set on their hours too
(`with_freezing_level`).

The Montagne page of the Home Assistant card, of the site and of the Android app asks `/v1/point` twice for a ski area: at the
altitude of its top and at that of its foot. Both answers carried a freezing level, and on 2026-12-21 they did not agree. At
07:00 (Paris time):

| Place | Top, foot | Freezing level asked at the top | Asked at the foot | Temperature at the top, at the foot (AROME) |
|---|---|---|---|---|
| Chamonix (45.95, 6.85) | 2486 m, 1047 m | 1870 m | 1230 m | −8.1 °C, +0.9 °C |
| Val Thorens (45.25, 6.60) | 3226 m, 886 m | 2150 m | 1390 m | −13.3 °C, +2.0 °C |

The card drew 1870 m at Chamonix, about 600 m above the level where the temperatures of the same answer cross 0 °C. `best_match`
is ICON there; the altitude asked changes the cell Open-Meteo picks and ICON's freezing level stays close to the ground of its own
cell in the mountains.

### What was measured

15 requests to the public Open-Meteo API on 2026-12-21 between 07:31 and 07:33, 8 seconds apart; nothing to Météo-France's
portal, nothing to Vigie's API. Four mountain places (Chamonix, Val Thorens, Font-Romeu, La Bresse) at their top and foot, two
lowland places (Paris, Lyon), hour by hour over 72 hours (the hours of the four mountain places added up). For each source:

- ICON (`icon_seamless`, the same as `best_match` here) asked at the top, then at the foot;
- GFS 0.25° (`gfs_global`), asked at the top, at the foot and without an altitude;
- the freezing level interpolated in the profile of the pressure levels of AROME and ARPEGE (`meteofrance_seamless`).

Each was set against what the temperatures of Vigie (AROME, at the top and at the foot) say:

| Source | Top below 0 °C, foot above (187 hours): the level is between the two | Median gap to the level drawn between the two temperatures | Both below 0 °C (97 hours): the level is at the foot or under it |
|---|---|---|---|
| ICON, asked at the top | 171 | **+647 m** (mean of the gaps, either way, 585 m) | 33 |
| ICON, asked at the foot | 165 | +86 m (248 m) | 45 |
| GFS 0.25° | 129 | −137 m (271 m) | **83** |
| AROME profile, interpolated | 164 | +55 m (333 m) | 53 |

- GFS gave **the same level at the top, at the foot and without an altitude**, every hour. ICON gave two, up to 1000 m apart.
- In the lowlands, against the AROME profile, every 3 hours: Paris, ICON 105 m away on average, GFS 129 m; Lyon, ICON 138 m,
  GFS 184 m.
- The AROME profile is not reliable in the mountains: the levels below the ground of the model are extrapolated (at Val Thorens,
  1000 hPa at +13 °C), and Vigie's own Open-Meteo instances do not sync the pressure levels.
- GFS goes down to 120–500 m on some nights in the mountains (Val Thorens, 24/12 at 01:00: 120 m), where cold air fills the
  valleys of a cell of about 25 km.

## Decision

**The freezing level is that of GFS 0.25° alone (`models=gfs_global`), asked without an altitude.**

- It is read in a request of its own (`freezing_level_height`, 78 hours ahead, 24 behind, weight 1), made with the hourly part and
  kept with it (`OpenMeteoCollector._freezing_levels`). The hourly part no longer asks for it: 17 variables, weight 1.7.
- Every hour of the hourly part gets the level of GFS of the same hour, or none (`with_freezing_levels`). The hours of a model asked
  by its name (`model=icon_d2`…) keep the level of GFS too. The hours of the Météo-France models get it as before
  (`with_freezing_level`).
- A place therefore has one freezing level, the same whatever `elevation` is asked. The top and the foot of a ski area ask the
  same request.
- When GFS cannot be read (an error, a timeout), the hours have no freezing level (`null`); the forecast is served as it is and the
  breaker of the source does not count it. Never another model's. Read with the hourly part, the level is not asked again before
  it: a failure leaves the hours of that cell without a level until the part is read again (6 hours at most). A read ahead of the
  main towns asks our own instance only, as for the rest of the part (ADR 0087).
- The field keeps its name, `freezing_level_m`. Its description says where it comes from and that it may disagree with
  `temp_c` in a valley or near a summit.

GFS was chosen over the interpolated profile because it is already synced by Vigie's instance of Open-Meteo outside France, needs no
pressure levels and agrees best with the temperatures when the whole slope is below 0 °C; and over ICON asked at a single altitude
because GFS gives the same answer at every altitude by construction, while ICON depends on the cell the altitude picks.

## Consequences

- Chamonix at 07:00 on 2026-12-21: 1250 m, between the foot (1047 m, +0.9 °C) and the top (2486 m, −8.1 °C), instead of 1870 m.
  Val Thorens: 1180 m instead of 2150 m.
- **The level can still contradict the temperatures**: on 58 of the 187 hours with the top below 0 °C and the foot above, GFS was
  below the foot, never above the top; the foot was then at +0.9 °C in the median, +3.4 °C at most. The clients do not draw a level that contradicts the temperatures
  they show: the card, the site and the app write instead what the temperatures say (0 °C below the foot, or above the top). That
  is done in the clients.
- In the lowlands the level is a little further from AROME's profile than ICON's was (about 25 to 45 m on average at Paris and
  Lyon).
- One more request per read of the hourly part, of weight 1, to the same instance; the top and the foot of a ski area ask the same
  URL. Read with the hourly part, it is kept as long as it (6 hours).
- Which instance the API of the server reads (`VIGIE_OPEN_METEO_FORECAST_URL`) is set in `~/vigie/api.env` on the server, not in
  this repository: **not verified** here. The world instance syncs `ncep_gfs025` with `freezing_level_height`
  (`meteo_france_api/deploy/oracle/docker-compose.yml`); whether it answers `models=gfs_global` is **not verified** either. If it
  does not, the request goes to the public API like any request the instance cannot answer, counted by the fallback metric and its
  alert. To check after the deployment.
- Overseas (AROME outre-mer), the hours still have no freezing level, as before.
