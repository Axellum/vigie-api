# 0049. The beaches and the ski areas of France, built offline from the IGN and OpenStreetMap

- Status: accepted. Amends point 2 of [ADR 0021](0021-sea-places-catalogue-from-open-data.md): generic beaches are now listed, in a
  catalogue of their own and not among the places of the coast. The weather at a beach or at the top of a ski area is **not** decided here.
- Date: 2026-11-28

## Context

A phone that travels asks two questions the API could not answer: **which beaches are near me**, and **which ski areas, and how high do
they go**. The places of the coast ([ADR 0021](0021-sea-places-catalogue-from-open-data.md)) stop at metropolitan France and leave the
generic beaches out on purpose, and no list of ski areas existed. The overseas departments, where many people of metropolitan France travel
or have family, had nothing at all.

Two open sources cover it, and neither alone:

- the IGN's **BD TOPO** (Licence Ouverte 2.0), read through the WFS of the Géoplateforme: 2,355 points of nature `Plage` (2,278 of them
  named), 2,951 cable transports in service with the height of their points, and the land and sea limit at high water (40,422 lines), for
  metropolitan France and the overseas departments. It names few beaches overseas: 8 in Martinique, where OpenStreetMap adds 64. It has
  the lifts, but no ski area;
- **OpenStreetMap** (ODbL 1.0): 3,162 named beaches that are not private or disused, and the named ski areas with their outline
  (`landuse=winter_sports`), the only open source that names them.

## Decision

1. **Two bundled files, built offline** (`app/data/beaches.json.gz`, `app/data/ski-areas.json.gz`, `tools/build_beaches_ski_areas.py`),
   as the places of the coast are. The API reads nothing from the sources when it answers. Each file says when the OpenStreetMap data was
   taken (`osm_data_utc`) and when the IGN was read (`ign_read_utc`).
2. **A beach is a named beach of the IGN, or a named beach of OpenStreetMap that the IGN does not hold.** An OpenStreetMap beach within
   200 m of any IGN beach, or within 1.5 km of a kept beach of the same name (compared without "Plage de", accents or capitals), is that
   beach; the IGN's point is kept. A beach tagged private or disused is left out, and so is the name of a whole stretch of coast that
   the BD TOPO files as a beach ("Côte d'Opale", "Côte Fleurie", "Plages du Débarquement": 9 names). The two distances are settings
   of ours.
3. **Only where the BD TOPO reaches**: metropolitan France with Corsica, the French West Indies (with Saint-Martin and Saint-Barthélemy),
   French Guiana, La Réunion, Mayotte, Saint-Pierre-et-Miquelon. OpenStreetMap places French Polynesia, New Caledonia and the French
   Southern Lands in France too, but no IGN coastline is there to tell a sea beach from a lake; their 130 beaches are left out rather than
   guessed about.
4. **`water`**: `sea` within 1 km of the IGN's land and sea limit at high water (`limite_terre_mer` of level `Plus hautes eaux`),
   `inland` (a lake, a river) otherwise. The IGN's line rather than the OpenStreetMap coastline: it comes from the same source as the
   beaches it sorts, it covers the overseas departments the same way, and on the day of the build Overpass, which the OpenStreetMap
   coastline of all France would have needed, was out of service for hours. The 1 km is a setting of ours.
5. **No locality.** Every beach has a name; ADR 0021's `near` (the nearest locality) served the unnamed slipways and is not given here.
6. **A ski area is a named `landuse=winter_sports` of OpenStreetMap with an outline** (a way or a multipolygon). Its lifts are the IGN's
   lifts in service whose middle is inside it: drag lifts, chairlifts, gondolas and cable cars, other lifts and moving carpets; a cable for
   goods and a zip line are not lifts. `foot_m` and `top_m` are the lowest and the highest height of the points of those lifts, as the IGN
   measured them: the height a skier reaches by lift, not the summit nor the bottom of the lowest piste. An area with no measured lift has
   `null`, never a guess. An area across the border counts its French lifts only. The outline, simplified to about 50 m, is kept in the
   file to tell the distance to the edge of the area (`0` inside) and is not returned.
7. **Nothing of today**: no beach is said monitored, open or clean, no area open or with snow; the answers say so (`note`). The weather of
   a place and at a height is already `GET /v1/point?elevation=`.
8. **Licences**: each file is a database made with OpenStreetMap and is shared under the ODbL with its own notice
   (`app/data/beaches.NOTICE.md`, `app/data/ski-areas.NOTICE.md`); the IGN's rows keep their Licence Ouverte. Every answer carries both
   credits (`ign_bdtopo`, `osm_beaches_ski`), and both are `allowed` for commercial use in `app/commercial.py`. The terms of use of the
   Géoplateforme services were not read: the data is read once, when the files are built.
9. **The routes**: `GET /v1/beaches` filters by distance from a point (`near_lat`, `near_lon`, `radius_km`, 10 km by default, nearest
   first with `distance_km`), by box (`bbox`), by `water` and by a word of the name (`q`); `GET /v1/ski/areas` by distance to the edge
   (30 km by default), box and name. Both page (`limit`, `offset`, at most 500) and are the same for a day
   (`Cache-Control: public, max-age=86400`): they change with a release.

## What this does not decide

- **The weather of a beach or of a ski area** (the sea, the snow at the top): the forecast of a point at a height exists; a product per
  beach or per area is a later decision.
- **Whether a beach is monitored**: the bathing sites of ADR 0021 stay the only places the project calls monitored (in metropolitan
  France, and since 2026-11-29 in the five overseas departments too: see ADR 0021, "Later change").
- **The pistes**: OpenStreetMap draws them (`piste:type`), unevenly; they are not taken.
- **French Polynesia, New Caledonia, Wallis-et-Futuna, the French Southern Lands**: not covered (point 3).

## Result (measured on 2026-11-28)

From the OpenStreetMap data of 2026-11-28 16:04 UTC and the IGN read at 2026-11-28 15:53 UTC:

- **3,625 beaches**: 2,269 of the IGN and 1,356 of OpenStreetMap; 3,193 by the sea and 432 on a lake or a river; 107 KiB gzipped. By
  the sea / inland: metropolitan France 2,699 / 427, the French West Indies 250 / 0 (72 in Martinique, 8 of them the IGN's), Mayotte
  196 / 1, La Réunion 27 / 0, French Guiana 18 / 4, Saint-Pierre-et-Miquelon 3 / 0. Around Sainte-Anne (Martinique), 8 beaches within
  5 km, all by the sea, all of OpenStreetMap.
- **245 ski areas**: 213 with at least one lift, and these 213 have heights; 2,890 lifts for skiers, 335 of them in no named area and 58
  without a height; 42 KiB gzipped. The resort of Val Thorens stands in two areas of OpenStreetMap, « Les 3 Vallées » (162 lifts, 619 to
  3,230 m) and « Val Thorens » (31 lifts, 896 to 3,230 m: its lowest lift is a gondola from 896 m, down in the Maurienne). The highest
  lift top is the Aiguille du Midi's, 3,788 m.
- The same sources give the same bytes: two builds from the cache wrote identical files.

Checked in `tests/test_build_beaches_ski_areas.py` (what is kept, merged, dropped and sorted, on synthetic sources; the paging of the WFS)
and `tests/test_beaches_ski_areas.py` (the real files: both sources and every territory present, ids unique, known beaches and ski areas
found, the search, the paging, the credits, the errors).

**Known errors**: a sea beach whose point lies more than 1 km from the line is said `inland`, as the Grande plage de Gâvres (the centre of
the box of a long curved beach, 1.2 km away) and the Dunes du Crohot Noir (1.8 km). Of the 432 `inland` beaches, 13 lie within 5 km of the
line; their names were read one by one: lakes of the Landes and of the Gironde, rivers, the two errors above, and two not settled (a beach
of the Salins du Midi in the Camargue, Chalé in Mayotte). The 419 others are more than 5 km from the sea. **Not checked**: that `water` is
right in every estuary and lagoon, that every beach can be reached, and that an area whose outline in OpenStreetMap misses some lifts
counts them all.
