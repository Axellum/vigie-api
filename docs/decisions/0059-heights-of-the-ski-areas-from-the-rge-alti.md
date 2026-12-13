# 0059. The heights of the ski areas from the ground at their lift stations (IGN, RGE ALTI)

- Status: accepted. Amends point 6 of [ADR 0049](0049-beaches-and-ski-areas-of-france.md): `foot_m` and `top_m` are now the ground at
  the lowest and the highest lift station, not the lowest and the highest point of the lift lines.
- Date: 2026-11-29

## Context

`GET /v1/ski/areas` gives each ski area the lowest and the highest point of its lifts (`foot_m`, `top_m`). Until now they were the
heights the BD TOPO gives the points of each lift line. Those heights are the line's, measured by photogrammetry, not the ground's; and
118 of the 5,780 ends of the 2,890 lifts for skiers have none (`-1000`). The Géoplateforme of the IGN also serves its elevation model, the RGE ALTI, through
an open altimetry service (`data.geopf.fr/altimetrie`, no key). Before changing anything, both were measured against a third source,
the IGN's LiDAR HD ground model, where it exists.

## Measured (2026-11-29)

The two ends of every lift for skiers (5,780 points; 5,662 with a BD TOPO height) were read in the RGE ALTI (`ign_rge_alti_wld`) and in
the LiDAR HD ground model (`ign_lidar_hd_mnt_multi_wld`, 5,648 of them covered):

| Against the LiDAR HD ground | median | median of the gap | 90 % within | 99 % within | largest | more than 50 m |
| --- | --- | --- | --- | --- | --- | --- |
| BD TOPO height of the lift end | +5.9 m | 6.0 m | 9.7 m | 23.7 m | 206 m | 17 |
| RGE ALTI | −0.1 m | 0.5 m | 3.6 m | 9.0 m | 75 m | 1 |

- The BD TOPO's lift ends stand about 6 m above the ground (the cable and its stations, not the ground a skier stands on), and some are
  far from it: against the RGE ALTI, 23 ends are more than 50 m away, up to 392 m (an end of the Dôle, at the Swiss border, where the
  LiDAR HD stops).
- The RGE ALTI answers every one of the 5,780 ends, the 118 that have no BD TOPO height included.
- **A trap of the service**: a question of many points is answered from a coarser grid. The same points asked one by one, by 50 and
  by 120 differed by 0, 0 and up to 0.7 m; by 300 to 400, by tens of metres (the first run of this measure, thrown away). Asked by 50,
  the answers are what a point alone gives.

Per ski area (213 with lifts), the new heights against the old: median −5 m at the foot and −7 m at the top; 90 % of the areas move by
9 m or less at the foot and 14 m or less at the top. A few move a lot, because an end of the BD TOPO was wrong or had no height:
Megève/Saint-Gervais' foot 1,063 → 805 m (its lowest gondola had no height), Dôle-Tuffes' top 1,428 → 1,667 m, Menthières' top
1,109 → 1,181 m, Luchon-Superbagnères' foot 1,406 → 1,464 m, Courmayeur's foot 3,046 → 2,989 m. The highest top is now the
Aiguille du Midi's station, 3,771 m (3,788 m before: the line, not the ground).

## Decision

1. **`foot_m` and `top_m` are the lowest and the highest ground at the ends of the lifts of an area**, read in the RGE ALTI when the file
   is built (`tools/build_beaches_ski_areas.py`). The ends of a lift are its stations: the ground where a skier gets on or off. A point
   in the middle of a cable is not a height a skier reaches.
2. **The BD TOPO's height of an end is kept only where the RGE ALTI has none** (none on 2026-11-29). An end with neither gives no height;
   an area with no lift stays `null`, never a guess.
3. **50 points a question**, one question a second or so, each answer kept in the build's cache under a name made from its points: a
   second build from the same lifts downloads nothing and writes the same bytes (checked).
4. The file says it: `"heights": "rge_alti"` and `lift_ends` (how many ends got their height from the RGE ALTI, from the BD TOPO, or
   none). The answers of `GET /v1/ski/areas` add the credit `ign_rge_alti` (Licence Ouverte 2.0, `allowed` for commercial use in
   `app/commercial.py`; the terms of use of the Géoplateforme services were not read: the data is read once, when the file is built).
   Nothing is asked to the IGN when the API answers.

## What this does not decide

- **The altitudes of the stations of the Mountain page** of the Home Assistant card ([ADR 0053](0053-snow-on-the-ground-of-the-massifs.md)):
  they are the ones the owner types in the card's editor, and stay so. Offering the heights of the nearest ski area there is a later
  choice, with a sketch. *Taken on 2026-12-13 at the owner's request ("the heights should come from the station"): an altitude not
  typed is the one of the station's ski area, the one chosen in the editor, else the one of its name, else the one it stands in; the
  nearest alone is not enough (`docs/home-assistant.md`).*
- **The weather at a height** (`GET /v1/point?elevation=`) is unchanged; the RGE ALTI is not read when the API answers.
- **The IGN's place search** (the geocoding of the Géoplateforme) was measured at the same time, on 60 searches typical of the site
  (the site keeps no log of the real ones): the IGN found 25 places that the search of the site (GeoNames) does not hold (Hossegor,
  Avoriaz, La Mongie, Le Lioran, Cap Ferret, Pointe du Raz, Hell-Bourg, Le Diamant…), and GeoNames the places abroad the IGN does not
  cover. The IGN puts a town at the middle of its territory (Kourou 30 km from the town, Chamonix and Cauterets between 5 and 6 km), so its inhabited place
  (`lieu-dit habité`) would be the one to use. The search is the site's (vigie-web), not the API's; how to show it is the owner's choice.

## Result

From the BD TOPO lifts read on 2026-11-28 and the RGE ALTI read on 2026-11-29: 245 ski areas, 213 with lifts and heights, 32 without
(no lift), as before; every one of the 5,780 lift ends took its height from the RGE ALTI. The beaches' file is unchanged (same bytes).
Checked in `tests/test_build_beaches_ski_areas.py` (the ground at both ends, the BD TOPO kept where the RGE ALTI has none, the cache
required offline, an answer missing points refused) and `tests/test_beaches_ski_areas.py` (the real file: the heights' source, the
count of ends, the Aiguille du Midi's top, the credit).
