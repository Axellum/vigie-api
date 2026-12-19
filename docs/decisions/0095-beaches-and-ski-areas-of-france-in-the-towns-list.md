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
2. **France only, by the point.** A place is kept when its point is in France or one of its overseas territories; its country is that
   one (`FR`, `GP`, `MQ`, `GF`, `RE`, `YT`, `BL`, `MF`, `PM`). Natural Earth's borders (`CountryIndex`, as for the places of the base map)
   tell it where they put the point in one French territory alone. They are coarse (a point within 2 km of a border counts in both
   countries, and some fall on the wrong side), so the 60 places they do not settle, near a border or at sea, are asked of the IGN:
   `tools/build_towns.py` asks the WFS of the Géoplateforme whether the outline of a French territorial authority of the BD TOPO
   (`collectivite_territoriale`: the departments, the single authorities, those overseas) meets a square of 0.001 degree around the point,
   one question a place, every answer kept in its cache (and the codes recorded for the tests in
   `tests/fixtures/towns_weather/ign_authorities.json`). The square takes a beach whose point lies on the sand or in the water just off its
   commune (47 m at most, measured on 2026-12-19) and leaves out the nearest place abroad (the Larvotto, in Monaco, 235 m from Beausoleil; a
   ski area abroad, 406 m at least); an overseas authority gives the territory (978: Saint-Martin). Nine areas across the border whose point
   is abroad (Champéry, Claviere, Courmayeur, Dôle-Tuffes, Espace Liberté, Candanchú, Grandvalira, La Thuile, Riserva Bianca) and one beach
   (the Larvotto) stay out; the snow park of Super-Châtel, which Natural Earth puts in Switzerland, and five beaches of Cap-d'Ail and Menton,
   which it puts in Monaco or in Italy, are in. **251 ski areas and 3,624 beaches**: the list goes from 3,832 rows to **7,707**.
3. **Two columns at the end of a row** of the answer, after the node (a column is only ever added at the end, nothing is renamed, removed
   or moved): `kind`, `town`, `beach` or `ski_area`, and `place_id`, the identifier of the place in its catalogue (`null` for a town), which
   a client sends to the page of the beach or the area. The file of the list has the same two columns after its seven; a list written
   before them is read as towns. A row of another width than the fields of its file is refused when the list is read, and so is a row
   whose `kind` and `place_id` disagree: a town has none, a beach or a ski area has the identifier of its catalogue (`beach-…`, `ski-…`),
   which is also its `id`.
4. **Read like a town.** A place is read at the node of the weather grid of its own point, from the instance of its own position (the
   gateway in the box of metropolitan France and Corsica, the self-hosted Open-Meteo overseas), and shares the reading of a town or of
   another place at the same node. The weather of a ski area is the model's at the node, not at the height of its lifts
   (`GET /v1/point?elevation=` gives that).
5. **The 3,832 towns do not move.** The places of the base map are still chosen on the towns alone, up to 36 requests a read: that is
   now the tool's default (`TOWNS_MAX_BATCHES`); before, the default was what the ceiling allows, and a rebuild that forgot
   `--max-batches 36` let the base map fill it, then the places came on top (58 requests a read, measured by the review). Their rows, and the
   seven columns of every town, are those of the list before, byte for byte (checked when the list was rebuilt). The first 600 cells that
   `app/services/points_warm.py` warms are unchanged. The tool refuses to write a list whose read takes more requests than
   `max_batches_a_read()`.
6. **How a map draws them is the client's.** The answer only says what a row is. `docs/towns-weather.md` suggests a rule, counted on the
   list (a ski area from zoom 7, a beach from zoom 9, after the towns, one pill per node, "Weather" or "Beach"/"Mountain" on a touch),
   and leaves each client free.

## Cost

Counted as the service sends the requests (a node once per instance, 100 places a request), and checked by one read of the list by
`TownsWeatherService` against instances replaced in a test:

| | Nodes, gateway + self-hosted Open-Meteo | Requests a read | An hour (two reads) |
| --- | --- | --- | --- |
| The list before | 1,400 + 2,200 | 36 (14 + 22) | 72 |
| The places added | +1,162 + 125 | +14 (+12 + 2) | +28 |
| **This list** | **2,562 + 2,325** | **50 (26 + 24)** | **100** |

1,287 nodes more, none of them read before: 1,065 that the beaches bring and no town had (2 of them a ski area has too), 222 that only
the ski areas bring. The 499 overseas beaches go to the self-hosted Open-Meteo, at 149 nodes, 125 of which no town had; the other beaches
and every ski area go to the gateway. 538 beaches fall at a node a town already had.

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
takes 24 requests a read instead of 22. **The margin is three requests**: a request sent again on a new connection after the instance
closed the one it went on (`httpx.RemoteProtocolError`) is counted twice (`app/collectors/base.py`), so four of those in the worst hour
leave the last batch of its third read refused, its places keeping their reading of before for one read (ADR 0093). That hour needs the
read at 7 past to be slow and the one at 7 past the next hour quick; a wider margin is a ceiling over 170, which is the owner's to give.

## What it gives and what it does not

- Every map that reads the answer can draw a beach or a ski area of France as it draws a town, with the same weather now, and send a
  touch to the page of the place by `place_id`.
- **The answer doubles**: 1,258 KB of JSON and 320 KB gzipped for 7,707 rows, against 527 KB and 161 KB for the 3,832 towns with the same
  21 columns (measured offline on 2026-12-19 by serializing a read with readings drawn at random; not measured on the public server). The
  site serves its own shorter copy, one row per cell (`/data/towns-now.json` of vigie-web): it grows with the 1,287 cells, not with the rows.
- **A client that drew every row as a town now draws the places too.** The site reads the answer by cell and does not; a client that draws
  one pill per row keeps the rows of kind `town` until it draws the places on purpose.
- **The time of a read is not measured with this list.** Our own code takes 0.08 s for the list before and 0.11 to 0.14 s for this one (a read
  against instances replaced in a test); the time of the instances is not: on the public server a read of the list before took 207.6 s on
  2026-12-19 at 08:07 UTC (the duration of its last read in `GET /v1/health`), most of it the self-hosted Open-Meteo reading its disk.
- **The IGN's borders decide only where Natural Earth's do not.** A place Natural Earth puts in one French territory alone, so more than
  2 km from a border on its outlines, is taken as it says. A first version of this decision asked no one and gave the French country to
  every place Natural Earth put in two countries: the review of the pull request found that it kept Candanchú (in Spain) and left out five
  French beaches, and the IGN settles both.
- The catalogues are those of 2026-11-28: a beach or an area added to OpenStreetMap or the BD TOPO since is not a row until the catalogue
  and then the list are rebuilt (the list says the sha256 of each catalogue it was built from, and a test fails when they differ).

## Consequences

- The list is rebuilt with `python tools/build_towns.py --cache-dir DIR` (the towns take 36 requests and the beaches and ski areas come by
  default; `--no-places` leaves them out; `--offline` builds from what `DIR` holds, the IGN's answers included). A change of
  `app/data/beaches.json.gz` or `app/data/ski-areas.json.gz` asks for it (`test_the_list_file_says_where_the_places_of_the_base_map_come_from`),
  and a place the IGN was not asked about when the list was built fails the test that rebuilds its beaches and ski areas from the recorded
  answers.
- The tool checks the ceiling on the grid of 0.05 degree; the service counts again on the grid of the deployment
  (`VIGIE_GRID_FORECAST_DEG`), which may be finer and give more nodes (58 requests a read at 0.025 degree, for 51). `GET /v1/health` gives
  both figures (`requests_a_read` and `requests_allowed` of `towns_weather`), and the service logs a warning at start when the first is
  more: it still reads the list, and the batches past the ceiling in the worst hour are refused, their places keeping their reading of
  before (ADR 0093).
- After the update that brings the beaches and ski areas, the answer kept on disk (`restore`) holds the towns only: the places are in the
  answer without weather until the next read, at 7 or 47 minutes past (at most 40 minutes). Deploying a few minutes before one of those
  shortens it; the answer is not marked stale meanwhile.
- The credit of the list (`towns_list`) names the IGN's BD TOPO and OpenStreetMap for the beaches and ski areas, and the list stays under
  the ODbL 1.0 (`app/data/towns.NOTICE.md`).
