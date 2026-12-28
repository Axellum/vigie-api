# 0067. The beaches and the ski areas outside France, from OpenStreetMap and the Copernicus DEM

- Status: accepted. Extends [ADR 0049](0049-beaches-and-ski-areas-of-france.md) to other countries: sixteen built (Belgium, Luxembourg,
  Switzerland, Austria, Italy, Spain, Andorra, Canada, Germany, Portugal, Greece, Croatia, the Netherlands, the United Kingdom, Norway,
  the United States). France keeps its files and its sources. The weather at a beach, and a surf verdict outside France, are **not**
  decided here.
- Date: 2026-11-30 (the first nine countries); 2026-12-01 (six more, the outlines drawn as relations, the territories, the names in other
  scripts; the five areas the files of France now hold; the United States); corrected on 2026-12-28 (the beaches with no water beside them, at
  the end)

## Context

`GET /v1/beaches` and `GET /v1/ski/areas` answered for France only ([ADR 0049](0049-beaches-and-ski-areas-of-france.md)). A traveller
from France goes to the beaches of Belgium, Spain or Italy and skis in Switzerland, Austria, Italy or Andorra; a French speaker lives in
Belgium, Luxembourg, Switzerland or Quebec. The French build leans on three things of the IGN that stop at the border: the beaches of the
BD TOPO, its land and sea limit (to tell a sea beach from a lake), its lifts and the RGE ALTI (the heights of a ski area). Outside France
only OpenStreetMap is left for the places, and a terrain model is needed for the heights.

The amount of data was read on taginfo (Geofabrik) for the report of 2026-11-30: enough beaches for the countries of the south, enough ski
areas for Switzerland, Austria, Italy and Germany, few surf spots anywhere.

## Decision

1. **Two more bundled files, built offline** (`app/data/beaches-abroad.json.gz`, `app/data/ski-areas-abroad.json.gz`,
   `tools/build_beaches_ski_areas_abroad.py`), read with the files of France by the same routes. Every beach and every area gains a
   `country` (ISO 3166-1; `FR` for the files of France, overseas included). Nothing is asked of a source when the API answers.
2. **The countries**, in this order: Belgium, Luxembourg, Switzerland (the French-speaking neighbours first), Austria, Italy, Spain,
   Andorra, Canada (for Quebec, asked next), Germany, Portugal, Greece, Croatia, the Netherlands, the United Kingdom, Norway and the United
   States. The order is also the one a place on a border is given its country: the first country whose OpenStreetMap area holds it. A place
   the files of France already hold is not written again. The United States are asked **state by state** (51 questions with the District of
   Columbia; one question for the whole country ended in a 504 of the instance on 2026-12-01), their places still `US`; a territory (Puerto
   Rico, Guam, the US Virgin Islands) is not a state and is not asked. The OpenStreetMap areas of the United Kingdom, the Netherlands and
   Norway hold territories that have an ISO 3166-1 code of their own (the British islands of the Caribbean and of the South Atlantic, Aruba,
   Curaçao, Sint Maarten and the Caribbean Netherlands, Svalbard and Jan Mayen): only the places within a box drawn around the country's
   home are written (`HOME_BOXES`), the others are left out rather than given a code that is not theirs, and the build says how many.
3. **The places are OpenStreetMap's**, asked through Overpass: the named `natural=beach` (private or disused left out, two of the same name
   closer than 1.5 km merged, as in France), the named `landuse=winter_sports` with an outline, the lifts for skiers (`aerialway` drag
   lifts, chairlifts, gondolas, cable cars, mixed lifts and moving carpets; not a cable for goods nor a zip line, not a disused one). **One
   question a country** for these. The question asks for the tags and the geometry (`out geom tags`), which leaves out the members of a
   relation: the ski areas drawn as relations are asked again **by their identifiers** in one more question (`out geom`, which keeps them).
   Two names are the same beach's when they are the same once their accents, case and signs are set aside, in every script (a Greek name
   too), and once a French "Plage de" at their start is set aside, as in France. Then, for the coastline, the bounds of the country's
   coastline ways (one more question a country: OpenStreetMap draws a country's area out to its territorial waters), and **one question a
   box** of 2° that holds a beach and lies within 0.1° of those bounds; the beaches of a box farther from every coastline way are `inland`
   without a question. Asked for the whole of Spain at once, the coastline measure took Overpass more than the 1,070 s it gave it
   (2026-11-30); every box of 2° of Canada and of the United States that holds a lake beach would have been hundreds of questions. A box
   Overpass cannot finish, or that no endpoint answers, is asked again in four, down to 0.25°. Overpass is asked **one request at a time**,
   the endpoints in turn and the wait between two doubling from 1 to 16 minutes (six requests at most): on 2026-11-30, at capacity all
   evening, the main server stopped taking our connections for a while after the quicker retries of `overpass` in `tools/build_spots.py`
   (three an endpoint, two endpoints on that server). Its usage policy (the public instances listed on the OpenStreetMap wiki, read on
   2026-12-01) asks a user to keep within 10 minutes of processing a day, which a build of many countries goes far beyond: the endpoint is a
   choice of the build (`--overpass-url`), and an instance whose policy allows such a use is to be asked. A pause after each question
   downloaded (30 s after a country, 10 s between two boxes), every answer kept.
4. **`water`**: `sea` when Overpass finds the beach's outline (or its point) within 1 km of OpenStreetMap's `natural=coastline`, `inland`
   otherwise. In France the distance is from the beach's point to the IGN's line; here it is from the outline, which a long beach needs.
   The 1 km stays a setting of ours.
5. **The lifts of an area** are the OpenStreetMap lifts whose middle is inside it, whatever country they stand in (the lifts of every
   country asked are put together, so an area across a border counts them all). **`foot_m` and `top_m`** are the lowest and the highest
   ground at the ends of those lifts in the **Copernicus DEM GLO-90** (Copernicus WorldDEM-90), read through the `/v1/elevation` endpoint of
   an Open-Meteo server of our own that holds it, 100 points a question, each answer kept. It is a surface model at 90 m (trees and
   buildings are in it): the measure against the RGE ALTI is under "Result". An area with no lift with a height has `null`.
6. **The surf spots** (`sport=surfing`) are counted by the build and **not served**: the surf verdicts are not extended
   outside France. Their swell comes from Open-Meteo's free API, `forbidden` for a commercial use in `app/commercial.py`; a verdict
   abroad waits for a swell whose commercial use is allowed.
7. **The fresh snow of the ski areas** ([ADR 0074](0074-fresh-snow-of-the-ski-areas.md)) reads every area of `GET /v1/ski/areas`, so the
   areas abroad too, as that ADR provides: those outside the box of metropolitan France and Corsica from the self-hosted Open-Meteo, those
   inside it (the Alps of Switzerland and Italy, the Pyrenees of Spain and Andorra) from the gateway. On the files of 2026-12-01 with the
   United States (2,339 areas, 2,298 nodes of the grid) it is 25 requests a refresh instead of 3 (9 to the gateway, 16 to the self-hosted
   Open-Meteo, which answered the hourly snowfall at Zermatt and at Axamer Lizum that day), only while the answer is asked for; its credit
   adds the Copernicus DEM (the heights asked).
8. **Licences**: both files are databases made with OpenStreetMap, shared under the ODbL with their notices
   (`app/data/beaches-abroad.NOTICE.md`, `app/data/ski-areas-abroad.NOTICE.md`). The licence of the Copernicus DEM was read (the
   licences of the Copernicus contributing missions, COP-DEM-GLO-90-F: reproduce, distribute and adapt, free of charge, with a notice and a
   sentence on liability, no clause against a commercial use); the ski areas carry its credit (`copernicus_dem`), `allowed` in
   `app/commercial.py`. The public api.open-meteo.com is not used for it (free for a non-commercial use only).

## What this does not decide

- **Whether a beach is monitored or clean outside France.** The EEA's yearly status of the bathing waters (CC BY 4.0 in its metadata,
  read on 2026-11-30) could say it for the countries of Europe; its download did not answer that day, and whether it gives the position of
  each site was not checked.
- **A layer of the website.** The website shows neither route today, in France either; the Android app lists the beaches and the ski areas
  near a place without a France-only filter.
- **The surf verdicts, the pistes, the snow, the weather at the top**: as in ADR 0049.
- **The other countries** (Morocco, the rest of Europe, the territories of the United States): a later list.
- **Which file an area across the border belongs to**: the files of France hold every area whose OpenStreetMap outline reaches France,
  with its French lifts only; the build abroad leaves it out (Grandvalira, Champéry, Candanchú: see the result).

## Result (measured on 2026-11-30 and 2026-12-01)

**The heights**: at the 5,780 ends of the IGN's 2,890 lifts of France, the Copernicus DEM (our server's copy) against the RGE ALTI the
French files use: a mean difference of -3.3 m and a median of -2.2 m; half the ends within 6.4 m, 93.3 % within 25 m, 99.3 % within 50 m,
the largest 108 m. A station on a needle reads low, a 90 m cell taking in the slopes around it: the top of the Aiguille du Midi is 3,685 m
in the DEM and 3,771 m in the RGE ALTI. So `top_m` outside France may be some tens of metres under the station on a sharp summit.

**The counts** of the build of 2026-12-01 (OpenStreetMap data of 2026-11-30 and 2026-12-01: `osm_data_utc`, the oldest answer, is
2026-11-30 10:48 UTC), against the counts of taginfo (Geofabrik) read for the report of 2026-11-30, which count every element with the
tag, named or not:

| Country | `natural=beach` on taginfo | named, asked | written (by the sea) | `landuse=winter_sports` on taginfo | named, asked | written (with lifts) | lifts in them | `sport=surfing` on taginfo / asked |
|---|---|---|---|---|---|---|---|---|
| Belgium | 206 | 46 | 40 (3) | 5 | 4 | 4 (4) | 13 | 9 / 9 |
| Luxembourg | not read | 6 | 5 (0) | not read | 0 | 0 | 0 | not read / 0 |
| Switzerland | 661 | 131 | 123 (0) | 304 | 299 | 289 (274) | 1,583 | 10 / 10 |
| Austria | 593 | 69 | 66 (0) | 296 | 281 | 280 (267) | 2,813 | 10 / 10 |
| Italy | 6,294 | 2,328 | 2,124 (1,936) | 227 | 209 | 196 (172) | 2,187 | 51 / 51 |
| Spain | 5,393 | 4,761 | 4,604 (4,461) | 37 | 36 | 34 (30) | 356 | 65 / 106 |
| Andorra | not read | 0 | 0 | not read | 3 | 1 (1) | 11 | not read / 0 |
| Canada | not read | 1,749 | 1,711 (902) | not read | 230 | 230 (159) | 692 | not read / 22 |
| Germany | 6,308 | 1,075 | 996 (242) | 251 | 221 | 214 (197) | 681 | 63 / 63 |
| Portugal | 1,487 | 1,049 | 1,006 (757) | 1 | 1 | 1 (1) | 4 | 93 / 93 |
| Greece | 6,734 | 2,938 | 2,811 (2,795) | 8 | 8 | 8 (8) | 47 | 13 / 13 |
| Croatia | 3,032 | 859 | 817 (790) | 2 | 2 | 2 (2) | 4 | 2 / 2 |
| The Netherlands | 2,412 | 225 | 198 (55) | 11 | 10 | 10 (6) | 22 | 18 / 18 |
| The United Kingdom | 6,799 | 1,377 | 1,333 (1,288) | 25 | 18 | 18 (14) | 87 | 18 / 19 |
| Norway | 4,911 | 759 | 728 (589) | 251 | 189 | 189 (122) | 451 | 4 / 4 |
| The United States | 20,893 | 4,543 | 4,334 (2,502) | 635 | 603 | 603 (432) | 2,937 | 87 / 87 |

In all, 20,896 beaches (16,320 by the sea, 4,576 inland) and 2,079 ski areas (1,689 with lifts); 14,379 lifts, 3,873 of them in no named
area; all 28,758 lift ends have a height (the highest top, 3,909 m, is Breckenridge Resort in the United States, then Zermatt -
Breuil-Cervinia at 3,882 m; the lowest foot, -1 m, De Uithof in the Netherlands). The files weigh 661 KiB and 327 KiB (gzip). Without the
United States (the build before them, the same day): 16,562 beaches and 1,476 ski areas. **Quebec**, in one more question (the places of
Canada inside the area `ISO3166-2=CA-QC`, OpenStreetMap data of 2026-12-01): 281 beaches (84 by the sea) and 74 ski areas (58 with lifts,
228 lifts), Mont Tremblant, Mont-Sainte-Anne, Le Massif, Mont Orford and Bromont among them. Where the counts part:

- **Beaches**: taginfo counts the beaches with no name, which are not kept (most of Germany's, Italy's, Greece's, the Netherlands' and the
  United States'). A named beach drawn in pieces is written once, a private or disused one is left out. 103 places in the area of the
  Netherlands (Aruba, Curaçao, Bonaire, Sint Maarten), 74 in that of the United Kingdom (Anguilla, the British Virgin Islands, the Cayman
  Islands, Montserrat, the Turks and Caicos Islands, Ascension, St Helena, Tristan da Cunha) and 7 in that of Norway (Svalbard, Jan Mayen)
  are left out (point 2), one ski area of Svalbard among them.
- **Ski areas**: every relation asked has its outline (248, 110 of them in Norway and 50 in the United States). 21 areas are in the files of
  France already (10 of Switzerland, 8 of Italy, 2 of Spain, 1 of Andorra: Grandvalira, whose outline reaches France, stays `FR`), 14 were
  given to an earlier country of the order (an area across a border: 10 to Austria, 3 to Switzerland, 1 to Spain); none is left out for its
  outline.
- **Surf spots** are counted, not written (point 6). Spain's 106 against taginfo's 65 is not explained (not verified).
- **A known error**: in Belgium 11 of the 40 beaches are horse tracks (8), a pétanque ground, a beach volleyball court and a playground
  tagged `natural=beach`; no tag tells them apart, and they are kept as the French build keeps such places. The Belgian coast itself has
  3 named beaches in OpenStreetMap (an unnamed beach is not kept): around Ostend, 2 within 25 km.
- **A beach drawn twice under two names** is written twice: at San Sebastián, "Kontxa hondartza" (Basque) and "La Concha" (Spanish)
  are two OpenStreetMap elements on one beach; only two pieces of the same name are merged.

**How it was built.** On the night of 2026-11-30 to 2026-12-01 overpass-api.de no longer took our connections (after a build that went far
beyond its 10 minutes of processing a day) and the instance of private.coffee answered a question on Luxembourg's beaches with a 504 after
140 s. The VK Maps instance, whose policy sets no limit, often ends a question at about a minute (504); retried with the waits of point 3,
it answered the country questions of Canada, Greece, Croatia, the Netherlands, the United Kingdom and Norway that night, and the outlines
and the boxes asked again on the morning of 2026-12-01. The 51 states of the United States were answered on 2026-12-01 between 09:14 and
13:51 in one pass (the waits of point 3 taking the 504s), with their 82 coastline boxes.

**Corrected on 2026-12-01.** What this ADR said on 2026-11-30 about the first nine countries was wrong in two places:

- "74 relations have no closed outline": it was the question (point 3), which gave no relation its members. Asked by their identifiers,
  the outlines are all there, and the 74 areas drawn as relations come in: Portugal's only area (Serra da Estrela), 5 more in
  Switzerland, 17 in Austria, 26 in Italy, 7 in Spain, 18 in Germany, with their lifts (1,577 to 1,687 in Switzerland, 2,159 to 2,813 in
  Austria).
- "OpenStreetMap data of 2026-11-30": the files said `osm_data_utc` 2026-06-01. Seven coastline boxes of those countries had been
  answered by an instance whose data were of June and July 2026 (1 of Italy, 2 of Spain, 2 of Germany, 2 of Portugal); they were asked
  again of VK Maps, and the beaches by the sea changed a little (Spain 4,443 to 4,461, Germany 237 to 242, Portugal 749 to 757).

**The relations of France, 2026-12-01.** The build of France had the error of point 3 too, and was corrected the same way (ADR 0049,
"Corrected on 2026-12-01"): its file now holds the 15 areas of France drawn as relations. Five of them were in this file, and the build
abroad, run again from its cache, leaves them out (the counts above are those of that build): Avoriaz, Champéry – Les Crosets –
Champoussin – Morgins, Espace Liberté and Les Portes du Soleil (`CH`, 2, 32, 18 and 52 lifts) and Candanchú (`ES`, 24 lifts). Nothing
else of the files changed; 76 lifts of Switzerland and Spain are now in no named area of this file. Champéry and Candanchú lose their
lifts, as Grandvalira: the French file counts the IGN's lifts of France only.

## Corrected on 2026-12-28: a beach drawn far from any water

The known error above (horse tracks and sports grounds tagged `natural=beach`) is settled by the water instead of by a tag, as in France
(ADR 0049). One more question a country, by the identifiers of its beaches (`dry_query`, 400 at a time): **a beach that is not by the sea and is
drawn as an outline is left out when OpenStreetMap has no water within 150 m of it** (a surface, a river, a canal, a bathing area; a ditch is not
one). A beach that is a point only is kept: 79 of the 102 beaches with no water near were such points, and many are real, put roughly or beside a
reservoir drawn at another level. The names that say a beach is closed or no more are left out too, as in France.

Built from the same data (the answer about the water read on 2026-12-28; the ski areas file is the same bytes): **20,872 beaches** (20,896
before), 16,320 by the sea as before and 4,552 inland. 23 outlines are left out (7 in Belgium, 7 in Germany, 7 in the United States, 1 in
Spain, 1 in Croatia): riding tracks, sports grounds, a bullring, bars and pools; and one name, "Colony Beach (closed)". **Still there**: a
sand pit tagged as a beach within 150 m of a river or a pond, and the beaches inside theme parks (13 of them; some are real beaches of a lake).
