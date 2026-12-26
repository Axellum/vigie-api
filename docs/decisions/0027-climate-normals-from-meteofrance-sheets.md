# 0027. Climate normals and records from the Météo-France station sheets

- Status: accepted
- Date: 2026-11-17

## Context

"Is it normal?" (lot E3 of the product plan) needs, for a place, what a month usually looks like and how far a day can go.
The plan first named ERA5 (through Open-Meteo or Copernicus). In France, Météo-France publishes the answer itself: the
"Fiches climatologiques" on data.gouv.fr, one sheet per station (1,578 on 2026-11-17, metropolitan France and overseas),
with the monthly normals 1991-2020 (or a shorter period, named block by block) and the records with their day, under
Licence Ouverte 2.0 (commercial use allowed, source and date named). The sheets are refreshed monthly; each is a small
semicolon text file (about 6 KB).

## Decision

1. **The sheets are bundled, not fetched per request.** `tools/build_climate_normals.py` reads every sheet (the list of
   stations and the resources of the dataset, since the list misses a few sheets) and writes
   `app/data/meteofrance-climate-normals.json.gz` (about 650 KB). `GET /v1/climate/normals` asks no provider. The bundle is
   rebuilt by hand when a fresher edition is wanted, as for the other bundled data.
2. **Only the sheet's values are served, with their period.** Mean maximum, minimum and mean temperature, rain of the month,
   average days of rain (1 mm), frost (Tn <= 0 °C) and heat (Tx >= 30 °C), sunshine; records of heat, cold, rain in one day and
   gust, with their day and the span of years they cover. A value the sheet marks missing is `null`; a `.` is the sheet's zero.
3. **What Vigie adds is named in `derived`:**
   - the station: the nearest one **that still measures** within `max_distance_km` (50 km by default), else the nearest one
     there. A station "still measures" when its records run to within 45 days of the latest edition of the sheets (about 330
     stations stopped earlier: their normals stay valid, their records do not move any more);
   - its distance;
   - `comparison`, when the caller gives a value (`tmax`, `tmin`, `rain_mm`): the difference with the normal of the month and
     whether the value goes past the record of the month. Rain of one day is set only against the record: the normal is the
     rain of a whole month. `beats_record` is `null` for a station that stopped measuring.
4. **The route does not fetch today's value itself.** The client already has it (`/v1/point`, its own sensors, Home
   Assistant) and passes it; this keeps the route free of any provider call and of any guess about which value of the day is
   meant (observed, forecast, at which hour).
5. **Outside the sheets nothing is estimated**: farther than `max_distance_km` from any sheet, `status` is
   `outside_coverage` with the distance to the nearest one. ERA5 for the rest of the world stays an open option of lot E3.

## Consequences

- A normal is the mean of the month, not of one day: a mild day in early November against the November mean reads warmer than
  it is against the first days of the month. The answer says so (`note`).
- The station can stand at another altitude than the place (`station.altitude_m`); in the mountains the difference can be
  several degrees. Choosing by altitude as well as distance is left for a measured follow-up (done: amendment below).
- The bundle ages by one month at most behind Météo-France when rebuilt monthly; `dataset_updated` and `sheet_edited` say which
  edition answers.

## Amendment (2026-12-27): a station near the altitude of the place

On 2026-12-26 the page of Saint-Denis (La Réunion) said "heat record of the month beaten": 30 °C forecast by the sea, set against the
record of the nearest station, 1,069 m up (29.2 °C). The next one, at the airport, 8 m, is 3 km farther.

1. `GET /v1/climate/normals` takes `elevation`, the altitude of the place. The nearest station that still measures **within 200 m of
   that altitude** (and within `max_distance_km`) goes first. When there is none, the station of before answers, with
   `station.altitude_near` false, and no temperature is compared. Rain still is. Without `elevation` nothing changes.
2. `GET /v1/point` gives the altitude its temperatures are for, `forecast_elevation_m`, so that a client has it to give.

Measured on the sheets themselves, each of the 1,248 stations that still measure taken as the place and its December and July normal
maxima read at the station the rule picks among the others (mean error; days are not measured):

| Rule | all, December | all, July | the 272 whose nearest is more than 200 m off, December | the same, July |
|---|---|---|---|---|
| nearest (before) | 0.89 °C | 1.33 °C | 2.20 °C | 3.33 °C |
| within 100 m | 0.49 | 0.68 | 0.67 | 0.77 |
| **within 200 m** | 0.57 | 0.82 | 0.77 | 1.05 |
| within 300 m | 0.64 | 0.91 | 1.10 | 1.46 |

Within 200 m, the last two columns are of the 257 of the 272 that have such a station (before, those 257: 2.18 and 3.30 °C).

200 m keeps an answer for 1,211 of the 1,248 (1,178 at 100 m). Left as it is: the altitude is the node's of the forecast grid, not the
exact place's; overseas it is that of Open-Meteo's terrain, not of AROME-OM's own (at La Réunion, about 260 m off the mean of the
2.5 km cell at 2 of 11 nodes); two shores of an island at the same altitude can still differ.
