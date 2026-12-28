# 0049. The beaches and the ski areas of France, built offline from the IGN and OpenStreetMap

- Status: accepted. Point 6 is amended by [ADR 0059](0059-heights-of-the-ski-areas-from-the-rge-alti.md) (the heights). Amends point 2 of [ADR 0021](0021-sea-places-catalogue-from-open-data.md): generic beaches are now listed, in a
  catalogue of their own and not among the places of the coast. The weather at a beach or at the top of a ski area is **not** decided here.
- Date: 2026-11-28; corrected on 2026-12-01 (the ski areas drawn as relations) and on 2026-12-28 (the beaches with no water beside them), at
  the end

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

## Corrected on 2026-12-01: the ski areas drawn as relations

Point 6 takes a multipolygon as an outline, but the build gave none: its question asked for the tags and the geometry (`out geom tags`),
which leaves out the members of a relation, so the 15 relations of its answer had no outline and were left out. The 245 areas of the file
were all ways. The build abroad had the same error (ADR 0067, point 3), corrected the same way here: the relations that came without their
members are asked again **by their identifiers** in one more question (`outlines_query`, `out geom`), and only the same relation with its
members takes the place of the one without. The question of the places is unchanged, so its answer in the cache stays good. Overpass is
asked one request at a time (`overpass_gently` of the build abroad; `--overpass-url` names the instance).

Built from the cache of 2026-11-28 (the same OpenStreetMap data, the same IGN lifts and heights: the beaches file is the same bytes), with
the outlines asked of the VK Maps instance on 2026-12-01 (15 relations of 15 with their outline):

- **260 ski areas** (245 before), 227 with lifts (213); 157 of the 2,890 lifts in no named area (335); 47 KiB gzipped (42). The 245 ways
  are unchanged.
- The 15 relations, with the IGN's lifts of France inside them: Les Portes du Soleil 158 (920 to 2,244 m), Evasion Mont Blanc 100, Espace
  Haute Maurienne Vanoise 77 (up to 2,949 m), Le Grand Massif 64, Espace Liberté 48, Villages 39, Avoriaz 35, Le Grand Sancy 34, Flaine
  25, Station de ski de Super-Besse 21, Chamrousse 17, Domaine Autrans - Méaudre 15, Plateau du Revard 6, Champéry – Les Crosets –
  Champoussin – Morgins 3, Estación de esquí de Candanchú 0.
- **Five of them were in the file of the other countries**, which leaves out what the files of France hold (ADR 0067): they are now
  listed once, as French, and that file goes from 1,481 to 1,476 areas. For three it is better: Avoriaz had 2 lifts as `CH` and has 35,
  Les Portes du Soleil 52 (Swiss) and 158 (French), Espace Liberté 18 and 48. **For two it is worse**, as for Grandvalira (ADR 0067):
  Champéry – Les Crosets – Champoussin – Morgins (Switzerland) had 32 lifts from 1,034 to 2,216 m and has 3, from 1,854 to 2,151 m;
  Candanchú (Spain) had 24 lifts from 1,522 to 2,230 m and has none and no height. Their OpenStreetMap outline reaches France, and an area
  across the border counts its French lifts only (point 6). Not decided here: which file an area across the border belongs to.
- **Known**: Chamrousse is listed twice, because OpenStreetMap draws it twice (the relation "Chamrousse" and the way "Domaine Skiable
  Chamrousse", the same 17 lifts). An area may hold others, whose lifts it counts too: Le Grand Massif holds Flaine and Villages, Les
  Portes du Soleil holds Avoriaz, Espace Liberté and Champéry, as Les 3 Vallées holds Val Thorens.

## Corrected on 2026-12-28: a beach is beside water

Point 4 said "a lake, a river" of every beach far from the sea, and nothing looked whether there was one: the map of the site showed
« Cannonball Cove », a scenery of a theme park, as a beach in the fields east of Paris. The 431 beaches said on a lake or a
river were measured against the waters of the BD TOPO, and the 51 doubtful ones looked at on the aerial photographs of the IGN. What a beach
now needs, in `tools/build_beaches_ski_areas.py`:

- **A beach that is not by the sea has water beside its point**: a surface of 1 ha or more within 150 m, or any surface or river within
  50 m (`surface_hydrographique` and `troncon_hydrographique` of the BD TOPO). Real beaches stand back from their lake (67 m at Bellecin,
  114 m at Seltz) and none of those looked at was lost. In a theme park of OpenStreetMap (`tourism=theme_park`) only a surface of 1 ha or
  more counts: the ponds there are part of the scenery.
- **Beside a pond and nothing else, someone says that people bathe there**: a still water under 3 ha with no river within 50 m makes a beach
  only when the file of the bathing sites watched by the ministry in charge of health ("Qualité des sites de baignade", already read for the
  sea) has one within 1 km, or when OpenStreetMap says `sport=swimming`. « Bussy Plage », in a town east of Paris, is a summer event of three
  weeks beside a pond of 1.2 ha. The rule stops at ponds: of the 416 beaches on a lake or a river, 105 are more than 1 km from an official
  site, and most of those are real beaches of a river or of a large lake that nobody watches.
- **A name that says there is no beach any more, or none open to all, is not a beach** ("Ancienne plage de…", "N'existe plus aujourd'hui",
  "Accès réglementé").
- **`water` is `inland` beside a lake, even near the sea limit**: the IGN's limit goes up the rivers with a tide, and a lake a few hundred
  metres from such a river was "by the sea". A beach more than 300 m from the limit and within 50 m of a lake or a pond of 1 ha or more is on
  that lake.

Built from the same data (OpenStreetMap of 2026-11-28 16:04 UTC, the IGN read the same day; the waters and the theme parks read on
2026-12-28; the ski areas file is the same bytes): **3,604 beaches** (3,625 before), 2,260 of the IGN and 1,344 of OpenStreetMap; 3,192 by the
sea and 412 on a lake or a river.

- **12 beaches had no water beside them**: four fields and a forest the BD TOPO names a beach (la Carrière, la Grévière, l'Île aux Bœufs,
  l'Île Thibaud, the Dunes du Crohot Noir) and one in the lagoon of Mayotte (Chalé); two riding tracks, a garden, a campsite and two sceneries
  of theme parks (Cannonball Cove, Plage des naufragés) of OpenStreetMap.
- **5 names** said it themselves: two of the IGN, three of OpenStreetMap.
- **4 beaches had a pond only**: Bussy Plage, the Zone de Pêche (a fishing pond) and the Ponton ARBL of OpenStreetMap, and the Valence Plage of
  the IGN (the ponds of a park). The site of Puanson, a pool of a river in Ardèche, is kept by its `sport=swimming`.
- **1 beach went from the sea to a lake**: Bègles Plage, beside the Garonne (the Ponton ARBL, beside the Loire, was "by the sea" too).

They were errors of the sources for the 21 left out, and of our rule for what was said by the sea. The list of the towns (ADR 0095) follows: 7,686 rows,
3,603 beaches, 4,875 nodes of the weather grid, 50 requests a read as before.

The errors named under "Result" are settled: the Dunes du Crohot Noir (in the forest), the beach of the Salins du Midi (closed to the public)
and Chalé (in the lagoon, 5 km off) are left out. **Not checked**: that the water beside a beach is one where people bathe, nor that bathing is
allowed there.
