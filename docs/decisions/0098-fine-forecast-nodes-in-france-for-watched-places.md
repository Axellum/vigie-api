# 0098. Fine 0.01 degree forecast nodes in France for watched places

- Status: accepted.
- Date: 2026-12-19

## Context

By default, `GET /v1/point` snaps the weather forecast to the `0.05` degree grid (about 5 km, `DEFAULT_FORECAST_GRID_DEG` in
`app/collectors/grid.py`), both for `OpenMeteoCollector` and for `MeteoFranceWeatherCollector` (the `vigie-meteo` gateway,
`models=meteofrance_seamless`, [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md)). Only the rain of the next hour
from Météo-France's PIAF nowcast (`MeteoGatewayRainCollector`) is read on a `0.01` degree grid (about 1 km, kept 300 s).

Passing `cell=0.01` on `GET /v1/point` ([ADR 0092](0092-the-place-of-a-grid-cell-picks-its-own-region.md)) tells the API the width
of the client's cell for `drought.cell_part` only: measured on the public API on 2026-12-19, two `0.01` degree nodes 2.8 km apart
above Grenoble that share the `0.05` degree cell `(45.20, 5.75)` — valley floor `(45.19, 5.73)` (~215 m) and Chartreuse slope
`(45.21, 5.75)` (~950 m) — receive their own 5-minute PIAF rain, while their temperature, wind, gusts, hours and first four days
are identical because `MeteoFranceWeatherCollector` snaps both nodes to `(45.20, 5.75)`.

Behind the `vigie-meteo` gateway, `GET /v1/forecast?models=meteofrance_seamless` is answered by a self-hosted Open-Meteo instance
that synchronises Météo-France's AROME France HD (~1.5 km, up to about +51 hours) and ARPEGE Europe (11 km, up to 4 days), with a
90 m elevation grid: asking it for a `0.01` degree node spends zero Météo-France portal quota and zero public Open-Meteo quota.

Opening `0.01` degree everywhere or by default is not wanted:

1. **Privacy ([ADR 0092](0092-the-place-of-a-grid-cell-picks-its-own-region.md))**: a client that follows the grid rule sends only
   a grid node, never a raw GPS position, and never a node finer than the forecast served there. Outside metropolitan France and
   Corsica, the forecast remains on the `0.05` degree grid.
2. **Default callers and caches**: the list of towns (`GET /v1/towns/weather`), the map (`GET /v1/points`), the Home Assistant
   card, the mobile app and ordinary unkept places on the site must keep sharing the `0.05` degree cells, and watched-place reads
   at `0.01` degree must never evict the 600 warmed town cells ([ADR 0087](0087-points-of-the-main-towns-read-ahead.md)) from
   `MeteoFranceWeatherCollector`.

## Decision

1. **Explicit parameter `forecast_grid` on `GET /v1/point`**:
   - Omitted (`None`, the default): nothing changes. Every forecast collector snaps to `0.05` degree (`VIGIE_GRID_FORECAST_DEG`),
     and any WGS84 position is accepted as before.
   - Provided: only `0.01` (`FINE_FORECAST_GRID_DEG`) and `0.05` (`DEFAULT_FORECAST_GRID_DEG`) are accepted (422 otherwise).
   - **Node check ([ADR 0092](0092-the-place-of-a-grid-cell-picks-its-own-region.md))**: `(lat, lon)` must already lie on a node of
     `forecast_grid` (within `1e-9` degree; `is_grid_node`). A raw position (for example 3-decimal `45.924, 6.869` or 4-decimal GPS
     coordinates) is rejected with HTTP 422 before `visitor_cells` or any collector runs.
   - **Metropolitan France and Corsica, and up to about 5 km beyond their borders, for `0.01`**: `forecast_grid=0.01` is
     accepted inside `in_france_box` where `"FR"` matches in `CountryIndex.countries_for_point` (mainland, Corsica and coastal
     waters/islands) or lies within `0.05` degree of the bundled `"FR"` polygon (`is_in_fine_forecast_france`). That `0.05`
     degree margin covers the full land-border offset (up to `0.0404` degree / 4.3 km at Villerupt, plus `0.005` degree to the
     nearest `0.01` degree node) between the API's Natural Earth border and the site's IGN border
     ([ADR 0096](0096-the-sites-land-borders-of-france-from-the-ign.md)), verified across all 4,651 French rows of
     `app/data/towns.json.gz` and all vertices of the site's `FR` border. Because the API keeps Natural Earth's simplified
     border rather than the site's 100 m IGN border (ADR 0096), a foreign locality within ~5 km of the French land border (such
     as Monaco, Geneva or Basel) also lies inside that `0.05` degree margin. That is the contract, and it is kept (decided on
     2026-12-19): such a place is read from the gateway at its node as a French one is, the gateway being asked in the whole of
     `in_france_box` as it already is for the `0.05` degree cells; the site checks its own IGN border before asking
     `forecast_grid=0.01`. Everywhere else (foreign cities inside `in_france_box` beyond ~5 km such as Saarbrücken, London,
     Dover, Jersey, Brussels, Barcelona, Turin, Lausanne or Luxembourg, the rest of the world, and overseas territories where
     AROME-OM is `0.025` degree rather than AROME France HD), `forecast_grid=0.01` returns HTTP 422, and clients send a `0.05`
     degree node as today.
2. **Gateway read at `0.01` degree, global completion left at `0.05` degree**:
   - With `forecast_grid=0.01`, `MeteoFranceWeatherCollector.fetch_point` snaps to `0.01` degree and asks the `vigie-meteo` gateway
     (`GET /v1/forecast?models=meteofrance_seamless`) at that `0.01` degree node (`now` kept 15 minutes, `daily` + 72-hour
     `hourly` kept 1 hour).
   - `OpenMeteoCollector` (`fetch_daily` and `fetch_hourly`, which supply rain probability, UV, freezing level and days 5 to 14
     from coarser global models) stays on the `0.05` degree grid: zero extra calls to the global Open-Meteo instance or the public
     Open-Meteo quota, and when the gateway fails the public Open-Meteo fallback also stays on the `0.05` degree grid.
   - PIAF 5-minute rain (`MeteoGatewayRainCollector`, already `0.01` degree and 300 s TTL) is untouched.
3. **Bounded, isolated true-LRU fine-node cache**:
   - Fine `0.01` degree nodes that do not already fall on a `0.05` degree multiple use keys `mf-fine-now:<lat>,<lon>` and
     `mf-fine-daily:<lat>,<lon>` inside `MeteoFranceWeatherCollector`, tracked in their own LRU bucket bounded by
     `VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES` (`DEFAULT_FINE_CACHE_MAX_ENTRIES = 1024`, i.e. up to **512 non-coarse fine nodes** held
     at once, two entries each), separate from the `4,096`-entry `0.05` degree bucket and with its own `_fine_evicted_fresh` ring.
     A `0.01` degree node that coincides with a `0.05` degree node (1 in 25, such as warmed city centres) directly shares the
     existing `mf-now` / `mf-daily` cache and in-flight coalescing without duplicate upstream requests or memory.
   - Cache hits promote fine keys in `_fine_keys` (true LRU), so an active watched place's 1-hour `daily` entry stays paired with its
     refreshed 15-minute `now` entry after +15 minutes instead of ageing to the eviction head. Fine reads never evict `0.05` degree
     cells, and `0.05` degree traffic never evicts kept fine nodes. Evictions before TTL still record `evicted_before_ttl` in
     `vigie_api_provider_cache_misses_total` without exposing any coordinate key.

## Load and cache measurements

Measured on 2026-12-19 (CPython 3.13 `tracemalloc` for heap usage of full `now` + 96-hour `daily` entries; simulated clock for
request rates under continuous 5-minute polling of `N` distinct `0.01` degree watched nodes in France; single read-only `/v1/health`
read on the public server for live gateway latency):

| Scenario (`N` distinct `0.01°` nodes in France) | Cold gateway calls | Continuous polling (`<= 5 min` site refresh) | Fine cache entries | Heap (`tracemalloc`) | Météo-France / public Open-Meteo quota |
|---|---:|---:|---:|---:|---:|
| `N = 1` watched place kept open | 2 | 4 to 5 / h (`<= 120 / day`) | 2 | 309 KiB (0.30 MiB) | 0 / +0 |
| `N = 10` (1 browser full, worst case all 10 polled) | 20 | `<= 50 / h` (`0.83 / min`) | 20 | 3,049 KiB (2.98 MiB) | 0 / +0 |
| `N = 21` (1 account full: home + 20 places, worst case) | 42 | `<= 105 / h` (`1.75 / min`) | 42 | 6,386 KiB (6.24 MiB) | 0 / +0 |
| `N = 100` active watched nodes | 200 | `<= 500 / h` (`8.3 / min`) | 200 | 30,245 KiB (29.54 MiB) | 0 / +0 |
| `N = 512` (**default cache cap**, `1,024` entries) | 1,024 | `<= 2,560 / h` (`0.71 / s`) | 1,024 (capped) | 153,960 KiB (150.35 MiB) | 0 / +0 |

Reading time of one full fine point (`compact=false`, `device_type=web`, `forecast_grid=0.01`):

- Offline `validate_forecast_grid` (`is_grid_node` + `is_in_fine_forecast_france`): **0.15 ms** median (**0.21 ms** p95) on a PC.
- `build_point_response` CPU + serialization on a PC: **1.79 ms** median (**2.55 ms** p95) on a warm fine cache hit (such as the
  +5 min and +10 min refreshes within the 15-minute `now` TTL), **28.30 ms** median (**35.10 ms** p95) on a cold fine node with an
  in-process mock gateway.
- Live `meteofrance_weather` upstream latency reported by `GET /v1/health` on the public server on 2026-12-19: **43.1 ms** (`now`
  and `daily` run in parallel via `asyncio.gather`).

## Consequences

- A watched place in metropolitan France or Corsica asked with its `0.01` degree node and `forecast_grid=0.01` gets the
  temperature, apparent temperature, humidity, wind, gusts and rain of its own node of AROME France HD's `0.01` degree grid
  instead of those of the `0.05` degree node, aligned with its `0.01` degree PIAF 5-minute rain, **as far as AROME France HD
  reaches: about two days, not four**. Read on the gateway's Open-Meteo on 2026-12-19 at 20:15 UTC, over the 25 nodes of
  `0.01` degree of the cell `(45.20, 5.75)`:
  - now: 14 distinct temperatures (4.4 to 9.5 °C), 20 distinct wind speeds (10 to 22 km/h), gusts from 14 to 38 km/h; asked at
    one same altitude (500 m), still 10 temperatures and 14 wind speeds, so the nodes differ by the model and not only by the
    altitude correction;
  - from 47 hours ahead (the end of the third day, and the fourth day), the wind, the gusts and the rain have 2 or 3 values
    over the 25 nodes: they are ARPEGE Europe's (`0.1` degree, about 11 km), and only the altitude correction of the temperature
    still tells two nodes apart;
  - the pressure, the cloud cover and the weather code come from a coarser model at any time (AROME 2.5 km or ARPEGE Europe:
    AROME France HD has none of them): 6 distinct pressures over the 25 nodes.
- The days after the fourth, the rain probability, the UV index of the hours and the freezing level stay those of the `0.05`
  degree node (Open-Meteo's parts), at that node's altitude: in the mountains the temperature of the fifth day can step away
  from the fourth's (the 25 nodes above lie between 214 and 832 m).
- Without `forecast_grid`, every route and every client behaves identically to before.
- Memory growth from `0.01` degree forecasts is bounded to ~150 MiB at the default `1,024`-entry cap (`512` simultaneous fine
  nodes), adjustable via `VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES`, with zero eviction of `0.05` degree cells.

## Alternatives

- **Overloading `cell=0.01` to switch the forecast grid too**: rejected. `cell` (ADR 0092) describes the square around a node for
  drought and avalanche region matching, including outside metropolitan France (e.g. Antilles 30-minute radar rain at `0.01`
  degree); coupling forecast resolution to `cell` would either silently change existing `cell` callers or fail outside mainland
  France.
- **Snapping raw coordinates to `0.01` degree on the server when `forecast_grid=0.01` is set**: rejected. Accepting raw coordinates
  would let a client send exact GPS positions instead of grid nodes, breaking ADR 0092.
- **Sharing one `4,096`-entry cache between `0.05` and `0.01` degree keys**: rejected. Heavy `0.01` degree traffic could evict the
  600 warmed town cells of ADR 0087.

## Amendment (2026-12-19): an hourly ceiling of new nodes, the cells read ahead held, and the grid that was served

Read again before the parameter went into service, the decision above left three things open:

- nothing bounded how many **new** `0.01` degree nodes are read from the gateway: 10,000 distinct nodes are 20,000 requests
  (measured), up to 25 times what the `0.05` degree cells they fall in cost;
- Open-Meteo's daily and hourly parts stay on the `0.05` degree grid, in `OpenMeteoCollector`'s cache of 4,096 entries, the one
  that holds the cells of the main towns read ahead ([ADR 0087](0087-points-of-the-main-towns-read-ahead.md)): a flow of places
  spread over 2,500 cells or more fills it and pushes those cells out, as it does in the `0.05` degree bucket of
  `MeteoFranceWeatherCollector`. This is older than `forecast_grid` (a flow of plain `0.05` degree cells does the same), but the
  parameter gives one more reason to ask for many places. Measured with the test below, before the change: the 1,794 entries of
  the 600 cells in Open-Meteo's cache and the 24 of the gateway's are all dropped;
- an answer said nothing of the grid it was read at, so a client could not tell a watched place given at its node from one given
  the forecast of its cell (the gateway silent: Open-Meteo's public API, on the `0.05` degree grid).

Decided:

1. **An hourly ceiling of new `0.01` degree nodes.** A node is new when the fine cache holds neither of its two entries and it
   is not being read (a node at an altitude asked has its own entries). `MeteoFranceWeatherCollector` lets in at most
   `VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR` of them over any hour: by default half the nodes the fine cache holds (256 of 512),
   so that within an hour a flow of new nodes never pushes out the half read most lately. Past it, a new node is answered with
   the forecast of its `0.05` degree cell, read as without the parameter (the same cache entries), **without an error**. A node
   the fine cache holds is not counted: it is refreshed at its node as before. A gateway that answers is thus asked, for the
   fine nodes, at most 5 times an hour for each node held (four `now`, one `daily`) and twice for each node let in: 3,072
   requests an hour at the defaults, whatever is asked. While the circuit of the gateway is open no request is sent and nothing
   is counted, so an outage does not use the hour up. `vigie_api_fine_forecast_nodes_total{outcome}` counts the reads: `held`,
   `let_in`, `refused`.
2. **The entries read ahead are held against the cap of the caches.** A read made inside `reading_ahead()`
   (`app/collectors/base.py`; `AggregatorService.warm_point`, the pass of `points_warm`) holds the cache entries it reads for
   `READ_AHEAD_HOLD_S` (one hour, a little over four passes): the cap of the cache (`BaseCollector._record_success`, and the
   `0.05` degree bucket of `MeteoFranceWeatherCollector`) drops the oldest entry that is not held. At most half a cache is held
   (2,048 entries of 4,096; the 600 cells are about 1,800 in Open-Meteo's today), the other half is always the visitors'; a read
   ahead that stopped gives its room back within the hour. This holds for any flow of places, with or without `forecast_grid`.
   Finding the entry to drop costs 56 microseconds at worst (1,794 held entries at the head of a full cache, measured on a desktop
   computer on 2026-12-19), against 0.1 before.
3. **The answer tells the grid that was served.** `forecast_grid_deg` of `GET /v1/point` is the step of the grid node the weather
   was read at: `0.01` when the gateway gave the forecast of the `0.01` degree node asked; the forecast cell of the instance
   (`0.05` by default, `VIGIE_GRID_FORECAST_DEG`) in every other case, also when `forecast_grid=0.01` was asked and the cell was
   given instead (the ceiling above, or the gateway silent); `null` when no weather provider answered. It is the grid of the
   reading, not the resolution of a model: the limits written under Consequences still apply to a node read at `0.01`.

`tests/test_fine_forecast_ceiling.py` pins the three: among them 10,000 new `0.01` degree nodes spread over 2,500 cells after a
pass over the 600 cells of the main towns, which must leave every entry of those cells in both caches and cost a client who
asks for one of them no request.

What this costs: under a flow of new places, a watched place whose node is not in the fine cache is given the forecast of its
cell until the hour has room again, and says so (`forecast_grid_deg` `0.05`). And a cache whose read-ahead half is full keeps
2,048 entries for everything else where it kept 4,096 minus the cells read ahead.

## Amendment (2026-12-20): a node the gateway did not give takes no place in the hour, and the grid said is the provider's

The adversarial review of vigie-api#367 found two defects in the amendment above, reproduced in `tests/test_fine_forecast_hardening.py`
before they were mended:

1. **A new node was counted before the gateway was asked, and stayed counted when it failed.** 260 new nodes asked together while
   the gateway answered 503 for a few milliseconds (its circuit opens after three failures, the requests already sent fail too) used
   256 of the 256 places of the hour, with no node in the fine cache; once the gateway was back every new node got its `0.05` degree
   cell for the rest of the hour (`forecast_grid_deg` `0.05`, measured). Now a node of which neither part entered the fine cache gives
   its place back (`vigie_api_fine_forecast_nodes_total{outcome="given_back"}`). The check and the count stay one step, with no
   `await` between them, so concurrent reads never let in more than the hour has room for: two waves of 300 new nodes, the first
   during an outage, then both together once it is over, give 256 nodes read at their node and 344 at their cell. A node one of whose
   two parts was read keeps its place (it is in the fine cache, and its next read is a held one, not counted), and so does a read cut
   short (its request may still be answered and fill the cache).
2. **`forecast_grid_deg` said the grid of Open-Meteo whoever answered.** It is now the grid of the provider that gave the weather:
   MET Norway's when Open-Meteo failed, AROME-OM's overseas. At every configuration of today they are one grid
   (`VIGIE_GRID_FORECAST_DEG`, which the three collectors read), so no answer changes; the answer said a grid that was not read only
   when a collector is built on another (a test).

Also on 2026-12-20: the cells read ahead are read every 14 minutes whoever asked `/v1/points`, which keeps them held after a restart
([ADR 0087](0087-points-of-the-main-towns-read-ahead.md), amendment of 2026-12-20), and `cell` takes a node only
([ADR 0092](0092-the-place-of-a-grid-cell-picks-its-own-region.md), amendment of 2026-12-20).
