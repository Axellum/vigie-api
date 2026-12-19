# 0095. The beaches and the ski areas of France are rows of the list of the towns

- Status: accepted. Amends [ADR 0052](0052-weather-of-the-towns.md) (the weather of the towns) on what a row is, and [ADR 0090](0090-towns-list-with-the-places-of-the-base-map.md) (its list) on the rows and on the ceiling of requests `towns_weather`, raised from 135 to 170 an hour (its section of 2026-12-19).
- Date: 2026-12-19

## Context

The maps of Vigie (the site, the Android app, the Home Assistant card) draw a pill per town with its weather now, read from
`GET /v1/towns/weather`. The beaches and the ski areas have answers of their own (`GET /v1/beaches`, `GET /v1/ski/areas`, and the Sea
page of the card), but no pill: on the card's map they were reached through buttons of activities (surf, kite, boat, fishing). The
owner of the project asked on 2026-12-19 that the beaches and the ski areas be **places like the towns on every map**, and that this be
done once, on the server, by putting them in the list of the towns that every client reads or is about to read; and chose **France
alone** (the catalogues of other countries hold 20,896 beaches and 2,079 areas).

The repository already holds the catalogues of France: `app/data/beaches.json.gz` (3,625 beaches, the IGN's BD TOPO merged with
OpenStreetMap, overseas included) and `app/data/ski-areas.json.gz` (260 areas of OpenStreetMap with the IGN's lifts). They are not a new
source.

## Decision

1. **The rows.** `tools/build_towns.py` adds, after every town, the ski areas and then the beaches of the two catalogues of France, in
   their order, one row each: the identifier of the catalogue as `id` (`ski-…`, `beach-…`, which no town identifier starts with), the
   name, `name_fr` null, the country, the point of the catalogue (4 decimals), `population` null. Nothing is downloaded for them.
2. **France only, by the point.** A place is kept when Natural Earth's borders (`CountryIndex`, as for the places of the base map) put its
   point in France or one of its overseas territories; its country is that one (`FR`, `GP`, `MQ`, `GF`, `RE`, `YT`, `BL`, `MF`, `PM`). The
   catalogue of France holds areas across the border whose point is abroad and four beaches of Monaco: nine areas (Champéry, Claviere,
   Courmayeur, Dôle-Tuffes, Espace Liberté, Grandvalira, La Thuile, Riserva Bianca, and the snow park of Super-Châtel, whose point the coarse
   borders put in Switzerland) and five beaches (four of Monaco, one at the Italian border) stay out. Where the borders give two countries,
   one of them French (Avoriaz, Montgenèvre), the French one is the row's. **251 ski areas and 3,620 beaches**: the list goes from 3,832 rows
   to **7,703**.
3. **Two columns at the end of a row** of the answer, after the node (a column is only ever added at the end, nothing is renamed, removed
   or moved): `kind`, `town`, `beach` or `ski_area`, and `place_id`, the identifier of the place in its catalogue (`null` for a town), which
   a client sends to the page of the beach or the area. The file of the list has the same two columns after its seven; a list written
   before them is read as towns, and a row whose `kind` and `place_id` disagree is refused when the list is read.
4. **Read like a town.** A place is read at the node of the weather grid of its own point, from the instance of its own position (the
   gateway in the box of metropolitan France and Corsica, the self-hosted Open-Meteo overseas), and shares the reading of a town or of
   another place at the same node. The weather of a ski area is the model's at the node, not at the height of its lifts
   (`GET /v1/point?elevation=` gives that).
5. **The 3,832 towns do not move.** The places of the base map are still chosen on the towns alone (`--max-batches 36`): their rows, and
   the seven columns of every town, are those of the list before, byte for byte (checked when the list was rebuilt). The first 600 cells
   that `app/services/points_warm.py` warms are unchanged.
6. **How a map draws them is the client's.** The answer only says what a row is. `docs/towns-weather.md` suggests a rule, counted on the
   list (a ski area from zoom 7, a beach from zoom 9, after the towns, one pill per node, "Weather" or "Beach"/"Mountain" on a touch),
   and leaves each client free.

## Cost

Counted as the service sends the requests (a node once per instance, 100 places a request), and checked by one read of the list by
`TownsWeatherService` against instances replaced in a test:

| | Nodes, gateway + self-hosted Open-Meteo | Requests a read | An hour (two reads) |
| --- | --- | --- | --- |
| The list before | 1,400 + 2,200 | 36 (14 + 22) | 72 |
| The places added | +1,161 + 125 | +14 (+12 + 2) | +28 |
| **This list** | **2,561 + 2,325** | **50 (26 + 24)** | **100** |

1,286 nodes more, none of them read before: 1,065 that the beaches bring and no town had (2 of them a ski area has too), 221 that only
the ski areas bring. The 499 overseas beaches (125 nodes) go to the self-hosted Open-Meteo, the rest to the gateway; 538 beaches fall at a
node a town already had.

**The ceiling.** The ceiling of our own `towns_weather` (`app/collectors/budget.py`) was 135 requests an hour, held to 90 %: 121. Its
hour slides: when the read at 7 past is slow (393 s, the first read after a restart on the public server on 2026-12-18) and the read at 7 past the next
hour quick, the two and the read at 47 past between them fall in one hour. So three reads have to fit, and `max_batches_a_read()` gave
40 requests a read at 135. At 50, the worst hour would hold 150 and the budget would refuse batches of the third read (their towns
keeping their reading of before, ADR 0093). Three ways were put to the owner on 2026-12-19: a ceiling of 170 an hour; batches of 200
places to the gateway only (37 requests a read, the ceiling unchanged); or the ski areas and only the 538 beaches at a node already
read (39). **The owner chose a ceiling of 170 an hour, with the batches left at 100 places** ("Plafond à 170", around 08:19 UTC). Held
to 90 % it is 153: the two reads and one more, 150, fit in it, and `max_batches_a_read()` gives 51. In a usual hour the list takes
**100 requests (52 to the gateway, 48 to the self-hosted Open-Meteo), 2,400 a day (1,248 and 1,152)**, against 72 and 1,728 before;
none goes to the public Open-Meteo API. The self-hosted Open-Meteo, whose disk was already the slow part of a read at 36 requests,
takes 24 requests a read instead of 22.

## What it gives and what it does not

- Every map that reads the answer can draw a beach or a ski area of France as it draws a town, with the same weather now, and send a
  touch to the page of the place by `place_id`.
- **The answer doubles**: 1,257 KB of JSON and 320 KB gzipped for 7,703 rows, against 527 KB and 161 KB for the 3,832 towns with the same
  21 columns (measured offline on 2026-12-19 by serializing a read with readings drawn at random; not measured on the public server). The
  site serves its own shorter copy, one row per cell (`/data/towns-now.json` of vigie-web): it grows with the 1,286 cells, not with the rows.
- **A client that drew every row as a town now draws the places too.** The site reads the answer by cell and does not; a client that draws
  one pill per row keeps the rows of kind `town` until it draws the places on purpose.
- **The time of a read is not measured with this list.** Our own code takes 0.08 s for the list before and 0.11 s for this one (a read
  against instances replaced in a test); the time of the instances is not: on the public server a read of the list before took 207.6 s on
  2026-12-19 at 08:07 UTC (the duration of its last read in `GET /v1/health`), most of it the self-hosted Open-Meteo reading its disk.
- **Natural Earth's borders are coarse** (about a kilometre): a place a few hundred metres from a border can fall on the wrong side. The
  snow park of Super-Châtel is French and left out for that reason; no foreign place was seen kept.
- The catalogues are those of 2026-11-28: a beach or an area added to OpenStreetMap or the BD TOPO since is not a row until the catalogue
  and then the list are rebuilt (the list says the sha256 of each catalogue it was built from, and a test fails when they differ).

## Consequences

- The list is rebuilt with `python tools/build_towns.py --max-batches 36` (the beaches and ski areas come by default, `--no-places` leaves
  them out). A change of `app/data/beaches.json.gz` or `app/data/ski-areas.json.gz` asks for it (`test_the_list_file_says_where_the_places_of_the_base_map_come_from`).
- The credit of the list (`towns_list`) names the IGN's BD TOPO and OpenStreetMap for the beaches and ski areas, and the list stays under
  the ODbL 1.0 (`app/data/towns.NOTICE.md`).
