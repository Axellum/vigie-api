# The weather of the towns: `GET /v1/towns/weather`

*[Lire cette page en français](towns-weather.fr.md)*

The contract of the answer ([ADR 0052](decisions/0052-weather-of-the-towns.md)). The code is `app/services/towns_weather.py`, the
tests `tests/test_towns_weather.py`. Any change of a field, of its order or of its meaning updates this page, the code and the tests
in the same change.

## What it is for

A map that names towns (the site, the Android app, the Home Assistant card) draws a pill per town: the sky, the temperature, the rain,
a strong wind. Until now each town was read one cell at a time when it came into view (`GET /v1/points`). This answer gives the
same fields for a **fixed list of 3,832 towns** in one request, read before anyone asks. A client draws the towns of the list that are
in view and keeps `GET /v1/points` for a place the list does not hold.

## Request

```
GET /v1/towns/weather
If-None-Match: "<the ETag of the answer the client holds>"   (optional)
```

No parameter. The answer is the same for every client.

| Header of the answer | Value |
| --- | --- |
| `Content-Type` | `application/json` |
| `ETag` | a strong tag of the bytes (`"` + 32 hex digits + `"`); it changes when a reading or `stale` changes |
| `Cache-Control` | `public, max-age=300, stale-while-revalidate=900` |

With an `If-None-Match` that names the current tag (or `*`), the answer is `304 Not Modified` with no body and the same headers.

## Answer

```json
{
  "status": "ok",
  "generated_utc": 1795936500,
  "generated_at": "2026-11-29T07:15:00Z",
  "stale": false,
  "oldest_time_utc": 1795935600,
  "count": 3832,
  "read_count": 3832,
  "grid_deg": 0.05,
  "fields": ["id", "name", "name_fr", "country", "lat", "lon", "population",
             "source", "time_utc", "temp_c", "weather_code", "is_day", "wind_kmh", "wind_dir_deg", "gust_kmh", "rain_1h_mm", "rain_3h_mm", "grid_lat", "grid_lon"],
  "units": {"temp_c": "°C", "wind_kmh": "km/h", "gust_kmh": "km/h", "wind_dir_deg": "degree", "rain_1h_mm": "mm", "rain_3h_mm": "mm", "time_utc": "s", "grid_lat": "degree", "grid_lon": "degree"},
  "sources": {
    "meteofrance": "Source: Météo-France, modèles AROME et ARPEGE (https://portail-api.meteofrance.fr), through an Open-Meteo server ...",
    "open-meteo": "Weather data by Open-Meteo.com (https://open-meteo.com/)"
  },
  "towns": [
    ["ne-Q1490", "Tokyo", null, "JP", 35.687, 139.7495, 35676000, "open-meteo", 1795936500, 11.1, 0, true, 10.5, 333, 46.4, 0.0, 0.0, 35.7, 139.75],
    ["fr-75056", "Paris", null, "FR", 48.857, 2.352, 2103778, "meteofrance", 1795936500, 4.0, 53, false, 8.2, 165, 18.4, 0.0, 1.3, 48.85, 2.35]
  ],
  "note": "The weather of a fixed list of towns ... Not for safety.",
  "attribution": "Source: Météo-France, modèles AROME et ARPEGE ... | Weather data by Open-Meteo.com (https://open-meteo.com/) | Towns: chosen by Vigie from ..."
}
```

| Field | Meaning |
| --- | --- |
| `status` | `ok` once read. `pending` before the first read after a start with nothing on disk: the towns are listed, their weather is `null`, and a read has started. `not_configured`: the instance has neither the gateway (`VIGIE_METEO_GATEWAY_URL`) nor a self-hosted Open-Meteo (`VIGIE_OPEN_METEO_FORECAST_URL` that is not `open-meteo.com`); the towns are listed with `null` weather |
| `generated_utc`, `generated_at` | When the last read ended (Unix seconds, ISO 8601 UTC); `null` before the first |
| `stale` | `true` when the **newest** reading of the answer is more than 60 minutes old (the instances did not answer: a read was missed; between two reads it is at most about 49 minutes old). It says nothing of a single batch that keeps failing while the others are read: `stale` stays `false`, and its towns keep their reading through one missed read and are served without weather from the second (below, [ADR 0093](decisions/0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md)). **A client that needs the age of a town reads that row's `time_utc`** (column 8), not `stale` |
| `oldest_time_utc` | The oldest `time_utc` of the rows (Unix seconds): the time of the town that has gone longest without a new reading; `null` when no town has a reading (a reading too old to be served, below, counts as none). A time, not an age, so the answer and its tag do not change with the clock: the age is the time now minus this. A client that wants "nothing here is more than N minutes old" compares it with the clock; one that wants the age of one town reads that row's `time_utc` |
| `count` | The number of rows (every town of the list, always; `towns_weather.towns` of `GET /v1/health`) |
| `read_count` | The number of **rows** that have a reading. Two towns of one node of the grid share one reading and both count (2,165 on 2026-12-18). It is not the number of readings: `towns_weather.read` of `GET /v1/health` counts the readings held, one per node and source (1,933 that day); a reading too old to be served (below) still counts there, not in `read_count` |
| `grid_deg` | The step of the weather grid: a town is read at the node it falls in, and two towns of one node share one reading |
| `fields` | The columns of each row of `towns`, in this order (below) |
| `units` | The unit of each column that has one |
| `sources` | The credit of each source that gave a reading in this answer, keyed by the value of the `source` column |
| `towns` | One row per town, **largest population first** |
| `note` | What the answer is, and is not |
| `attribution` | The credits to show with the data: each source that answered, then the list of towns |

### The columns of a row

| # | Column | Type | Meaning |
| --- | --- | --- | --- |
| 0 | `id` | string | `fr-<INSEE code>` for a commune of France, `ne-<Wikidata id>` for a place of Natural Earth (else `ne-<name>-<country>`). Stable from one answer to the next |
| 1 | `name` | string | The name as the source writes it (the commune's official name; Natural Earth's `NAME`) |
| 2 | `name_fr` | string or null | Natural Earth's French name when it differs from `name`; `null` otherwise (always `null` for a commune) |
| 3 | `country` | string | ISO 3166-1 alpha-2. The overseas departments have their own code (`GP`, `MQ`, `GF`, `RE`, `YT`) |
| 4 | `lat` | number | The town's position (the town hall for a commune), 4 decimals at most |
| 5 | `lon` | number | |
| 6 | `population` | integer or null | The population the source gives (the commune's; Natural Earth's `POP_MAX`, its own estimate of the urban area) |
| 7 | `source` | string or null | `meteofrance` (the gateway, Météo-France models, metropolitan France and Corsica) or `open-meteo` (the self-hosted Open-Meteo, elsewhere); `null` when no reading reached the town, or when its reading is too old to be served (below) |
| 8 | `time_utc` | integer or null | The time of the conditions (Unix seconds; Open-Meteo's `current.time`, a quarter hour) |
| 9 | `temp_c` | number or null | Temperature at 2 m, °C, 1 decimal |
| 10 | `weather_code` | integer or null | WMO weather code, as Open-Meteo gives it |
| 11 | `is_day` | boolean or null | Day or night at the node |
| 12 | `wind_kmh` | number or null | Mean wind at 10 m, km/h, 1 decimal |
| 13 | `wind_dir_deg` | integer or null | Where the wind comes from, degrees (0 to 359) |
| 14 | `gust_kmh` | number or null | Gust at 10 m, km/h, 1 decimal |
| 15 | `rain_1h_mm` | number or null | Rain of the hour in progress (the hourly amount that ends at the next whole hour), mm, 2 decimals |
| 16 | `rain_3h_mm` | number or null | Rain of the three hours that start at the start of the hour in progress (the hour in progress and the two after it), mm, 2 decimals: the sum of three hourly amounts, each rounded to 2 decimals as `GET /v1/points` rounds it. It is the sum the maps add up for the rain of a pill at "now" (`sumOf(next3)` of the site, `next3` of the card), **not** the rain of the next 60 minutes that the site and the card work out from the 5-minute rates once they hold the cell (below). `null` unless the three consecutive hours each have an amount that is a finite number and not negative: one that is missing, not a number or below zero makes the whole column `null`, never the sum of the others, and no zero stands for an hour nobody gave (a map that counts it as 0 would show a smaller number; `GET /v1/points` clamps a negative amount to 0, this column says `null` and leaves the place to `GET /v1/points`) |
| 17 | `grid_lat` | number or null | Latitude of the node of the weather grid (`grid_deg`) the town is read at, degrees, 4 decimals at most: **the very number the API asked of the instance** for this town. Two towns of one node have the same two numbers (and share a reading). Take the node from here rather than rounding `lat` and `lon` yourself: the API rounds half to even (Python) and JavaScript's `Math.round` rounds half up, so a town on a half step falls on another node there (22 of the 2,165 towns, among them Dhaka, Surakarta, Ulan-Ude, Sousse and Bayonne: 1,933 distinct nodes by the API's rounding, 1,937 by JavaScript's). It is a fact of the town, not of a reading, so it is there before the first read; `null` only for a town no instance of ours reads (the same towns whose `source` stays `null` for ever) |
| 18 | `grid_lon` | number or null | Longitude of that node, degrees, 4 decimals at most (`-180` to `180`) |

A value the source did not give, or gave in another unit, is `null`: nothing is converted, estimated or copied from a neighbour.
Columns 7 to 16 are all `null` together when no reading reached the town, or when its reading is too old to be served (below); columns 17 and 18 (the node) are known without a reading and are `null` only for a town no instance of ours reads. When a batch fails, its towns keep their previous reading
with its own `time_utc`, so the rows of one answer may have different times (`oldest_time_utc` gives the oldest), but not for ever:
a reading more than an hour (`STALE_S`) older than the end of the read that made the answer (`generated_utc`) is not served, and
its town's columns 7 to 16 are `null` until a read reaches it again ([ADR 0093](decisions/0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md)). Read at 7 and 47 past, a town keeps its
weather through one missed read (49 minutes old at most when the next read lands) and loses it at the second (64 or 69 minutes).
The age is taken at the read, not with the clock, so the answer and its tag still change only with a read or `stale`; while
`stale` is `false`, no row is two hours old. A reading whose `time_utc` is earlier than the one held for its node (an instance gone back to an
older run) does not replace it: no town goes back in time ([ADR 0091](decisions/0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md)).

A client reads a row by the position of the name in `fields`, not by a fixed index: a column may be **added at the end** without notice;
a column is never removed, renamed or moved without a new ADR.

## When it changes

Twice an hour, at 7 and 47 minutes past the hour, with the scheduler on (`VIGIE_SCHEDULER=1`), and only while a visitor asked
for the answer within the last day ([ADR 0089](decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md), third change; it was every 15 minutes, at 7, 22, 37 and 52 past, on
2026-12-18). The rain of a town moves at the whole hour and when a model has a new run, not with the quarters of the instances'
`current`: the read at 7 past takes the new hour, the read at 47 past the run of Météo-France's AROME of the hour, which reaches the
gateway's instance 33 to 43 minutes after its hour. A request reads the answer again in the background, and gets it as it is
meanwhile, when it is more than 30 minutes old without the scheduler and more than an hour old with it: the scheduler's reads never
leave it that old, so with the scheduler on a request adds no read between them, and reads only an answer nobody asked for within a
day, one read back after a restart or one whose reads failed ([ADR 0091](decisions/0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md)). A restart reads back the
readings of the last day and serves them at once, and when a visitor last asked ([ADR 0093](decisions/0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md)): the
scheduler reads at the next of 7 and 47 past without waiting for a request, if someone asked within the day. Who asked is
written at each read, so a restart forgets the requests since the last read (40 minutes at most). A request reads at once an
answer read back that is an hour old. Nobody asking, nothing is read and nothing bounds the age of the answer: `stale` says so after
an hour, and each row says its own `time_utc`. A client can ask every 5 minutes (`max-age`) with `If-None-Match`: a
304 costs a few hundred bytes; asking more often than twice an hour only finds the same answer.
`stale-while-revalidate` is 900 s: with `max-age` that is 20 minutes, the shortest time between two reads (47 past to 7 past), so a cache that holds the answer serves a copy that has missed one read at most while it asks again, on top of the age of the readings themselves (about 49 minutes at most, a missed read excepted). A client that wants a fresher "now" asks with `If-None-Match`; it does not need another header.

## Size

When the list had 2,165 rows, every one read, 19 columns: 276 KB of JSON, 86 KB gzipped (`gzip -6`), measured on 2026-12-18 by serializing the readings of the answer of the public server (it does not serve `rain_3h_mm` yet: that column was filled with `rain_1h_mm` for the measure). The two columns of the node are 24 KB of it and 10 KB gzipped (+9.5 % of the bytes, +13.1 % of the gzipped answer). The figure that stood here, 54 KB gzipped on 2026-11-29, is not one a measure of 2026-12-18 reproduces (75 KB for the 16 columns the public server serves, `gzip -6`). With the 467 rows of [ADR 0090](decisions/0090-towns-list-with-the-places-of-the-base-map.md), 2,632 rows, the public server sent it in 112 KB gzipped on 2026-12-18 at about 18:00 UTC
(`Accept-Encoding: gzip`, through its proxy; the 105 KB that stood here were worked out). With the 1,200 rows more of its amendment of the same day, 3,832 rows: 498 KB of JSON and 164 KB gzipped (`gzip -6`), measured
offline on 2026-12-18 by serializing a read of the service whose instances answer recorded items with values drawn at random; the same
measure gives 340 KB and 112 KB for the 2,632 rows, as the public server sent them. The list itself is
`app/data/towns.json.gz` (90 KB), rebuilt by `tools/build_towns.py` from two pinned files and the tiles of the base map (see `SOURCES.md`,
`towns_list`).

## The rows that come from the base map

The first 2,165 rows are the towns of [ADR 0052](decisions/0052-weather-of-the-towns.md): the communes of France of at least 10,000
inhabitants and Natural Earth's main places, largest population first. The 1,667 that follow (`id` starts with `bm-`, `population` null) are
places the base map of the site names, added by [ADR 0090](decisions/0090-towns-list-with-the-places-of-the-base-map.md) (467, then 1,200 more by its amendment of the same day) for the cells a map
asks and the list lacked: a map that draws the weather of a town reads its cell here when the cell is in the answer, and through
`GET /v1/points` when it is not. A `bm-` row is where the map draws the place, so it can be a town the list already holds, a few kilometres
away and in the next cell of the grid (London, Marseille): a client that draws one pill per town of the list leaves the `bm-` rows out.
A place read at the cell of two zooms of the map has two rows (`bm-<id>`, `bm-<id>-2`).

## What it is not

A model forecast of the conditions now at a grid node of about 5 km, not a measure at the town, and **not for safety**. The official
warnings are `GET /v1/vigilances`; the full forecast of a place is `GET /v1/point` or `GET /v1/points`.
