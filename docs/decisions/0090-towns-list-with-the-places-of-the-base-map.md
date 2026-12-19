# 0090. The list of the towns adds the places the base map names where it has none

- Status: accepted. Amends [ADR 0052](0052-weather-of-the-towns.md) (the weather of the towns) on the list, and [ADR 0089](0089-towns-weather-rain-of-three-hours-every-15-minutes.md) on the ceiling of requests of one read. Amended on the same day by its section of 2026-12-18: the list takes 36 requests a read instead of 24; and on 2026-12-19 by its last section: the ceiling is 170 an hour ([ADR 0095](0095-beaches-and-ski-areas-of-france-in-the-towns-list.md)).
- Date: 2026-12-18

## Context

The site's pills of "now" are meant to be drawn from `GET /v1/towns/weather`, the snapshot read every 15 minutes, and not from one
`GET /v1/points` per cell. A pill is drawn for a place the **base map** names (its tiles, `src/lib/townMarkers.ts` of vigie-web), at the
cell of the weather grid (0.05 degree) of its position. The snapshot only holds the cells of the 2,165 towns of its list (ADR 0052:
communes of France of at least 10,000 inhabitants, Natural Earth's main places). So the cell of a pill is often not in the snapshot,
and the pill waits for its own request.

Measured on 2026-12-18, on the site's own bench (`vigie-web`, PR 332), on the views of the two scenarios of the pill's measure:

| View | Pills | Cells in the snapshot |
| --- | --- | --- |
| France, zoom 5.3 | 42 | 22 (52 %) |
| Europe, zoom 3.6 | 57 | 32 (56 %) |
| the Alps, zoom 7 | 24 | 15 (63 %) |

The wait itself is not the snapshot's: the menu gestures of the bench and the 0.9 s of the camera make most of the 1.8 s, and reading
the base map costs 3 to 6 ms. What the snapshot changes is the pills' own requests: at full coverage the last pill came 140 ms earlier in
France and about 500 ms earlier in Europe on the bench. **The coverage of the catalogue is what decides**, so this ADR widens the
catalogue and nothing else.

## Decision

1. **A third source of rows: the places of the base map.** `tools/build_towns.py` reads the tiles of the site's base map (the 1,586
   tiles of `/data/basemap/20261122/light/`: the world to zoom 5, France and the overseas departments to zoom 8) with
   `tools/base_map_places.py`: the `place` layer, classes `city`, `town` and `village`. The tiles are the planet of OpenFreeMap
   (© OpenStreetMap contributors, ODbL 1.0); the manifest and the tiles are pinned by digests in the tool, and the tool says so when
   they differ. It does not touch the network when its tiles are in the cache.
2. **A place is added only for a cell the list lacks, and a cell is only added if a map asks it.** The tool replays the way the site
   picks its pills (class by zoom: city from 3, town from 5, village from 6.5; the capital, then the class, then the rank first; the
   greedy placement of boxes in a 1440 x 900 window; 95 at most), over 4,764 views: France from zoom 5 to 8.5 every 0.75 x 1 degree,
   Europe from zoom 3 to 5.5 every 3 x 4, the world at zooms 3, 4 and 5 every 6 x 8. Each cell is scored by the number of views that
   draw a pill in it. Cells are taken best first.
3. **Within what a read may ask.** A read is `ceil(nodes of a source / 100)` requests per source (the gateway inside the box of
   metropolitan France, the self-hosted Open-Meteo elsewhere, ADR 0052). The reads of an hour are four (at 7, 22, 37 and 52 past) and one more may
   come in the same hour (a restart, a read made up after a stale answer): the requests of a read are at most
   `floor(0.9 x ceiling / 5)`. With the ceiling at 120 that is 21; **at 135 it is 24**, which is what the list asks (`max_batches_a_read()`
   in the tool, checked by a test against the bundled list and `BATCH_SIZE`). The ceiling `towns_weather` of `app/collectors/budget.py`
   goes from 120 to **135 an hour** (121 held to 90 %): 96 requests an hour, 120 with the read more. It is the ceiling of our own, not
   the sources': nothing goes to the public Open-Meteo API. It is a separate commit, so it can be reverted alone: at 120 the same tool
   gives 21 requests a read and 167 added cells instead of 467.
4. **The rows added come after all the rows of ADR 0052, which do not move.** The 2,165 first rows are byte for byte those of the
   list the repository held (the tool rebuilt that list with the same sha256 before the change). A row added has the `id`
   `bm-<id of the feature of the tile>` (`bm-<id>-2` for the same place at a second cell: the tile positions are rounded for the zoom
   of the tile, 300 m at zoom 5, so one place can give two cells at two zooms), the names the tile gives (`name_en`, else `name:latin`,
   else `name`; `name_fr` when it differs), the country of its position (Natural Earth's borders, `CountryIndex`; none, no row), the
   position rounded so that it falls in the cell the map asks, and `population` null. The order of the rows by population is that of
   the first 2,165 rows, so `app/services/points_warm.py` (it warms the first 600 cells of the list) is not changed.
5. **Nothing is guessed.** A cell the map asks that no place of the base map reaches stays out; the tool never takes the nearest
   town's value for a place (coast, mountain). A client that does not find the cell of a pill in the answer keeps `GET /v1/points`.

## What it gives

Measured on 2026-12-18 by the same replay of the site's pills (the share of pills whose cell is in the list, over the 4,764 views):

| | List of ADR 0052 | 21 requests (167 cells) | **24 requests (467 cells), this list** | 27 requests (767 cells) |
| --- | --- | --- | --- | --- |
| France | 45 % | 66 % | **81 %** | 87 % |
| Europe | 54 % | 86 % | **94 %** | 99 % |
| the world | 51 % | 76 % | **87 %** | 89 % |

On the named views of the bench: France at zoom 5.3 goes from 54 % to **100 %**, Europe at zoom 3.6 from 62 % to **98 %**; Paris and
Lyon at zoom 6.5 from 69 % to 100 %; the Alps at zoom 7 from 36 % to **86 %** (51 % with 21 requests, 98 % with 27); Spain at zoom 5 from
36 % to 96 %; Italy from 48 % to 98 %; Germany from 54 % to 100 %; the United Kingdom from 38 % to 94 %; the Mediterranean from 31 % to
84 %. The replay was checked against the bench before use: France at zoom 5.3 gave 41 pills, 22 in the list (the bench: 42 and 22),
Europe at zoom 3.6 gave 56 pills, 35 in the list where the bench counted 57 and 32; and its reader of the tiles against another
reader on all the tiles: the same counts by zoom and class, the same positions (59,708 points).

The list is 2,632 rows (62 KB, 204 countries), **2,400 cells** (900 for the gateway, 1,500 for the self-hosted Open-Meteo) against 1,933:
24 requests of 100 a read (9 and 15), against 20 (8 and 12). That is **96 requests an hour** (36 and 60; 9,600 places), against 80, and
none to the public API. The answer is about 305 KB of JSON (worked out from the mean row of the answer of the day, not measured). The time of a read was
95.7 s with 20 requests (ADR 0089): with 24 it was not measured, and it is meant to stay in the 15 minutes (`AlertLoopSlow` fires above half of them).

## What it does not give

- **The views are a sweep Vigie designed**, not what visitors look at (the API and the site hold no telemetry of the views, on purpose).
  Where visitors really go can differ: the share of pills covered is a share of the sweep.
- **The replay only holds the tiles of the site's own base map**: the world to zoom 5, France to zoom 8. Beyond, the site draws live
  tiles of OpenFreeMap that were not replayed (the places of zoom 5 stand in for them outside France). A desktop window only.
- **Duplicates.** 295 of the 467 places added are towns the list already holds, at another node (same name within 15 km, a few
  kilometres apart: London 0.9 km, Marseille 0.6 km, Bern 3.7 km): the base map draws the place where OpenStreetMap puts it, the list holds the
  town where its source does, and the two fall in neighbouring cells. Only about 172 are towns the list did not hold. The rows are
  kept, because it is the cell of the map's pill that has to be in the answer. A client that draws one pill per town of the list leaves
  the `bm-` rows out (`docs/towns-weather.md`).
- **The effect in production is not measured**: the tests and the replay are on the repository and the tiles, the list is not
  deployed, and `VIGIE_BUDGET_FRACTION` of the server was not read (the ceiling counted here is the 0.9 of the code). The time of the
  pills on the site follows the site's change (vigie-web PR 332), which waits for this list and the API serving the rain of three hours.
- **A third source for the list.** The places are OpenStreetMap data, like the surf spots, the beaches and the ski areas the repository
  already keeps, read once, offline, when the list is rebuilt, through the tiles the site already serves. The ODbL 1.0 asks for the
  credit and that a database made from it is shared under it too: the list is (`app/data/towns.NOTICE.md`, `app/attribution.py`,
  `SOURCES.md`).

## Consequences

- The list is rebuilt with `python tools/build_towns.py` (the tiles are downloaded once into the cache, `--no-base-map` rebuilds the list
  of ADR 0052 alone, `--max-batches` changes the requests a read may take).
- A change of the ceiling `towns_weather`, of `BATCH_SIZE` or of the rhythm of the reads moves the number of rows the tool may add: the test
  `test_one_read_of_the_shipped_list_fits_the_ceiling_with_a_read_more` fails if the list asks more than the ceiling gives.
- To go further: 27 requests a read (767 cells) gives the Alps 98 % and Spain, Italy, Germany 100 %, at a ceiling of 150 an hour (4 reads of 27 is 108,
  and 135 with the read more, held to 90 %). That is the lever, not taken here: the 3 more requests a read are 12 more requests an hour
  to the gateway and the instances, for 2 to 6 points of pills more.
- `app/services/towns_weather.py` and the answer's contract are not changed: the rows are rows. The text `NOTE` of the answer still
  says the list is chosen from the communes and Natural Earth; it is left for the change that is in review on the same file.

## Amendment of 2026-12-18: 36 requests a read

**Why.** The same day, [ADR 0089](0089-towns-weather-rain-of-three-hours-every-15-minutes.md) (its last section) moved the reads from
four an hour to two, at 7 and 47 past, and left the ceiling `towns_weather` at 135 an hour (121 held to 90 %). Over the two reads of an hour
and one more, `max_batches_a_read()` gives 40 requests a read, where the list took 24. The replay of decision 2 was run again for longer
lists, offline, with the same tool and the same tiles (`tools/build_towns.py --offline --max-batches N`; at 24 it rebuilds the bundled list
with the same sha256 with the count of the tool before; see below). The share of pills whose cell is in the list, over the 4,764 views, and on named views of a desktop window:

| Requests a read | 24 (before) | 27 | 30 | 33 | **36, this list** | 40 |
| --- | --- | --- | --- | --- | --- | --- |
| Nodes read (gateway + self-hosted Open-Meteo) | 2,400 (898 + 1,502) | 2,700 | 3,000 | 3,300 | **3,600 (1,400 + 2,200)** | 4,000 |
| Requests an hour, two reads | 48 (50 sent, see below) | 54 | 60 | 66 | **72** | 80 |
| France, all views | 81 % | 87 % | 92 % | 92 % | **96 %** | 98 % |
| Europe | 94 % | 99 % | 99.6 % | 99.7 % | **99.8 %** | 100 % |
| the world | 87 % | 89 % | 91 % | 95 % | **96 %** | 99 % |
| the Alps, zoom 7 | 86 % | 98 % | 98 % | 98 % | **100 %** | 100 % |
| the Mediterranean, zoom 5 | 84 % | 98 % | 98 % | 100 % | **100 %** | 100 % |
| the United Kingdom, zoom 5.5 | 94 % | 94 % | 94 % | 94 % | **100 %** | 100 % |
| Brittany (48.2, -3.0), zoom 8 | 45 % | 51 % | 68 % | 68 % | **98 %** | 98 % |
| Provence (43.6, 5.5), zoom 8 | 62 % | 70 % | 88 % | 88 % | **100 %** | 100 % |

France at zoom 5.3, Paris and Lyon at zoom 6.5 and Germany were at 100 % with 24 requests already, Spain and Italy reach it with 27, and
Europe at zoom 3.6 stays at 98 % at every length.

**Decision.** The list takes **36 requests a read**, chosen on 2026-12-18 between 27, 36 and 40. The step that counts is from 33 to 36,
where France seen close (zoom 8) goes to 98 to 100 %; 40 adds 2 points in France and 3 in the world for 8 requests an hour more. The list is
3,832 rows (90 KB, 210 countries) and **3,600 cells** (1,400 for the gateway, 2,200 for the self-hosted Open-Meteo): 36 requests a read
(14 and 22). The 2,165 rows of ADR 0052 do not move, and the 467 rows of the list before are all kept, unchanged; the 1,200 rows added are
places of the base map like them, and the places of the base map (1,667 rows, from the 2,166th) are ordered by how often a map asks their
cell, so the old and the new ones mix (the first row that differs from the list before is the 2,603rd).

**A request more than counted.** The list of 2,632 rows took **25 requests a read, not 24**: 9 to the gateway and 16 to the
self-hosted Open-Meteo (898 and 1,502 nodes). The tool gave a cell to the gateway when the node of the cell is inside the box of France,
where the service sends a town to the gateway when the town itself is: three towns are just outside the box at a node inside it
(London twice, at 51.50 N, and Lucca, at 10.50 E), so the service reads their two nodes from the self-hosted Open-Meteo, whose
1,502 nodes take 16 requests. Four reads an hour were 100 requests, not 96, and two reads 50, not 48, all under the ceiling. The tool
now counts the nodes as the service sends them (`nodes_by_source`: the instance of a town's own position, a node once per instance;
the position of the row for a place added), a test checks it on London, and the tests of the bundled list count the requests of the
service itself (`TownsWeatherService`), not the cells of the list. The lists of the table above were built with that count, and a read
of the list of 36 by the service, against instances replaced in the test, sends 14 requests to the gateway (1,400 nodes) and 22 to the
self-hosted Open-Meteo (2,200).

**Cost.** Two reads an hour of 36 requests: **72 requests an hour (28 to the gateway, 44 to the self-hosted Open-Meteo), 1,728 a day (672
and 1,056)**, against 50 and 1,200 with the list before (25 requests a read, counted as 24), and 100 and 2,400 in the morning of the same day
(four reads of it, counted as 96 and 2,304). None goes to
the public API. With a read more in the hour, 108 of the 121 held. **The ceiling is not changed.** `max_batches_a_read()` still gives 40:
the tool's default is what the ceiling allows, the list is 36 by choice, so it is rebuilt with `python tools/build_towns.py --max-batches 36`,
and the test `test_the_shipped_list_takes_36_requests_a_read_14_to_the_gateway_and_22_to_the_self_hosted_open_meteo` fails on a list rebuilt
without it. The lever of the consequences above (27 requests a read at a ceiling of 150) is overtaken: with two reads an hour, 135 allows 40.

**Time of a read.** With 24 requests the public server read the list in 21 s at 16:47 UTC (its first read after a restart) and in 1 s at
17:07 UTC on 2026-12-18 (the duration of the job in its metrics), after 70 to 105 s earlier that day. With 36 it is not measured. `stale`
(after an hour) and `AlertLoopSlow` (a read of more than 15 minutes) leave room for a read of several minutes.

**Size.** The answer was 112 KB gzipped with 2,632 rows, as the public server sent it on 2026-12-18 at about 18:00 UTC
(`Accept-Encoding: gzip`, through its proxy); with 3,832 rows it is 164 KB gzipped (498 KB of JSON), measured offline by serializing a read of the service whose instances answer
recorded items with values drawn at random (the same measure gives 112 KB for the 2,632 rows, as the public server sent).
The site's route `/data/towns-now.json` (vigie-web) sent 36.6 KB gzipped at the same time; in proportion to the rows that is about 53 KB (not measured).

**What it does not give.** The limits above hold: the views are a sweep Vigie designed, in a desktop window; outside France beyond zoom 5
the places of zoom 5 stand in for the live tiles; and the time of the pills on the site is not measured with this list, on the bench or in
production.

## Amendment of 2026-12-19: a ceiling of 170 an hour

[ADR 0095](0095-beaches-and-ski-areas-of-france-in-the-towns-list.md) adds the 251 ski areas and the 3,624 beaches of France after the
towns of this list, which do not move: a read takes **50 requests** (26 to the gateway, 24 to the self-hosted Open-Meteo) instead of 36.
The two reads of an hour and one more, which a sliding hour can hold, are 150, over the 121 that the ceiling of 135 held to 90 % lets
through. The owner chose on 2026-12-19 (around 08:19 UTC) to raise the ceiling `towns_weather` to **170 requests an hour** (153 held),
the batches left at 100 places ("Plafond à 170"), against batches of 200 places to the gateway or fewer beaches. `max_batches_a_read()`
now gives 51; the towns keep their 36 requests (14 and 22), the tool's default since ADR 0095 (`TOWNS_MAX_BATCHES`), and the places of the base map
are still chosen on the towns alone. The usual hour takes 100 requests instead of 72; none goes to the public API.
