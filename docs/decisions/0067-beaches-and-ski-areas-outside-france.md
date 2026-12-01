# 0067. The beaches and the ski areas outside France, from OpenStreetMap and the Copernicus DEM

- Status: accepted. Extends [ADR 0049](0049-beaches-and-ski-areas-of-france.md) to other countries: nine built (Belgium, Luxembourg,
  Switzerland, Austria, Italy, Spain, Andorra, Germany, Portugal), seven more the tool asks for and that are not built yet (see "Result").
  France keeps its files and its sources. The weather at a beach, and a surf verdict outside France, are **not** decided here.
- Date: 2026-11-30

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
   Andorra, Canada (for Quebec, asked next), Germany, Portugal, Greece, Croatia, the Netherlands, the United Kingdom, Norway and the
   United States. The order is also the one a place on a border is given its country: the first country whose
   OpenStreetMap area holds it. A place the files of France already hold is not written again.
3. **The places are OpenStreetMap's**, asked through Overpass: the named `natural=beach` (private or disused left out, two of the same name
   closer than 1.5 km merged, as in France), the named `landuse=winter_sports` with an outline, the lifts for skiers (`aerialway` drag
   lifts, chairlifts, gondolas, cable cars, mixed lifts and moving carpets; not a cable for goods nor a zip line, not a disused one). **One
   question a country** for these. Then, for the coastline, the bounds of the country's coastline ways (one more question a country:
   OpenStreetMap draws a country's area out to its territorial waters), and **one question a box** of 2° that holds a beach and lies within
   0.1° of those bounds; the beaches of a box farther from every coastline way are `inland` without a question. Asked for the whole of Spain
   at once, the coastline measure took Overpass more than the 1,070 s it gave it (2026-11-30); every box of 2° of Canada and of the United
   States that holds a lake beach would have been hundreds of questions. A box Overpass cannot finish, or that no endpoint answers, is asked
   again in four, down to 0.25°. Overpass is asked **one request at a time**, the endpoints in turn and the wait between two doubling from 1
   to 16 minutes (six requests at most): on 2026-11-30, at capacity all evening, the main server stopped taking our connections for a while
   after the quicker retries of `overpass` in `tools/build_spots.py` (three an endpoint, two endpoints on that server). Its usage policy
   (the public instances listed on the OpenStreetMap wiki, read on 2026-12-01) asks a user to keep within 10 minutes of processing a day,
   which a build of many countries goes far beyond: the endpoint is a choice of the build (`--overpass-url`), and an instance whose policy
   allows such a use is to be asked. A pause after each question downloaded (30 s after a country, 10 s between two boxes), every answer
   kept.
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
7. **The fresh snow of the ski areas** ([ADR 0074](0074-fresh-snow-of-the-ski-areas.md)) reads every area of `GET /v1/ski/areas`, so
   the areas abroad too, as that ADR provides: those outside the box of metropolitan France and Corsica from the self-hosted Open-Meteo,
   those inside it (the Alps of Switzerland and Italy, the Pyrenees of Spain and Andorra) from the gateway. On the files of 2026-12-01 it is
   13 requests a refresh instead of 3 (8 to the gateway, 5 to the self-hosted Open-Meteo, which answered the hourly snowfall at Zermatt and
   at Axamer Lizum that day), only while the answer is asked for; its credit adds the Copernicus DEM (the heights asked).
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
- **The seven countries not built yet** (Canada first, for Quebec, then Greece, Croatia, the Netherlands, the United Kingdom, Norway and
  the United States): the tool asks for them and keeps every answer, so a later build goes on from its cache; it needs an Overpass
  instance that takes a country's question (see "Result"). **The other countries** (Morocco, the rest of Europe): a later list.

## Result (measured on 2026-11-30 and 2026-12-01)

**The heights**: at the 5,780 ends of the IGN's 2,890 lifts of France, the Copernicus DEM (our server's copy) against the RGE ALTI the
French files use: a mean difference of -3.3 m and a median of -2.2 m; half the ends within 6.4 m, 93.3 % within 25 m, 99.3 % within 50 m,
the largest 108 m. A station on a needle reads low, a 90 m cell taking in the slopes around it: the top of the Aiguille du Midi is 3,685 m
in the DEM and 3,771 m in the RGE ALTI. So `top_m` outside France may be some tens of metres under the station on a sharp summit.

**The counts** of the build of 2026-12-01 (OpenStreetMap data of 2026-11-30), against the counts of taginfo (Geofabrik) read for the
report of 2026-11-30, which count every element with the tag, named or not:

| Country | `natural=beach` on taginfo | named, asked | written (by the sea) | `landuse=winter_sports` on taginfo | named, asked | written (with lifts) | lifts in them | `sport=surfing` on taginfo / asked |
|---|---|---|---|---|---|---|---|---|
| Belgium | 206 | 46 | 40 (3) | 5 | 4 | 4 (4) | 13 | 9 / 9 |
| Luxembourg | not read | 6 | 5 (0) | not read | 0 | 0 | 0 | not read / 0 |
| Switzerland | 661 | 131 | 123 (0) | 304 | 299 | 288 (273) | 1,577 | 10 / 10 |
| Austria | 593 | 69 | 66 (0) | 296 | 281 | 263 (250) | 2,159 | 10 / 10 |
| Italy | 6,294 | 2,328 | 2,124 (1,936) | 227 | 209 | 170 (146) | 1,115 | 51 / 51 |
| Spain | 5,393 | 4,761 | 4,605 (4,443) | 37 | 36 | 28 (26) | 306 | 65 / 106 |
| Andorra | not read | 0 | 0 | not read | 3 | 1 (1) | 11 | not read / 0 |
| Germany | 6,308 | 1,075 | 996 (237) | 251 | 221 | 196 (179) | 615 | 63 / 63 |
| Portugal | 1,487 | 1,049 | 1,006 (749) | 1 | 1 | 0 | 0 | 93 / 93 |

In all, 8,965 beaches (7,368 by the sea, 1,597 inland) and 950 ski areas (879 with lifts); 8,746 lifts, 2,961 of them in no named area;
all 17,492 lift ends have a height. The files weigh 279 KiB and 140 KiB (gzip). Where the counts part:

- **Beaches**: taginfo counts the beaches with no name, which are not kept (most of Germany's and Italy's). A named beach drawn in pieces
  is written once, a private or disused one is left out.
- **Ski areas**: 74 relations have no closed outline (70 multipolygons that do not close, 4 relations of type `site`) and are left out as
  in France: Portugal's only area (Serra da Estrela) is one of them. 16 are in the files of France already (6 of Switzerland, 8 of Italy,
  1 of Spain, 1 of Andorra: Grandvalira, whose outline reaches France, stays `FR`), 14 were given to an earlier country of the order (an
  area across a border).
- **Surf spots** are counted, not written (point 6). Spain's 106 against taginfo's 65 is not explained (not verified).
- **A known error**: in Belgium 11 of the 40 beaches are horse tracks (8), a pétanque ground, a beach volleyball court and a playground
  tagged `natural=beach`; no tag tells them apart, and they are kept as the French build keeps such places. The Belgian coast itself has
  3 named beaches in OpenStreetMap (an unnamed beach is not kept): around Ostend, 2 within 25 km.
- **A beach drawn twice under two names** is written twice: at San Sebastián, "Kontxa hondartza" (Basque) and "La Concha" (Spanish)
  are two OpenStreetMap elements on one beach; only two pieces of the same name are merged.

**The seven countries not built.** On the night of 2026-11-30 to 2026-12-01 no Overpass instance could take their questions:
overpass-api.de no longer took our connections (after a build that went far beyond its 10 minutes of processing a day), the instance of
private.coffee answered a question on Luxembourg's beaches with a 504 after 140 s, and the VK Maps instance, whose policy sets no limit,
ends a question at about a minute (504), less than a country's question needs (Luxembourg's beaches took it 31 s). Greece's country
question and coastline bounds are in the build's cache with part of its boxes.
