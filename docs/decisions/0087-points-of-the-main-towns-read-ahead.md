# 0087. The cells of the main towns are read ahead for `GET /v1/points`

- Status: accepted. Adds a background read next to [ADR 0047](0047-weather-of-several-places.md) (`GET /v1/points`) and [ADR 0052](0052-weather-of-the-towns.md) (the list of towns), which stay as they are.
- Date: 2026-12-17

## Context

The home map of the site draws a pill per town of the base map in view, and asks `GET /v1/points` for their cells. On 2026-12-17 a full-screen map over North America took 9 to 15 s to draw all its pills. Measured that day on the public server:

- the self-hosted Open-Meteo answers a cell in 5 to 18 ms, and 40 cells in one request in 0.56 s;
- `GET /v1/points` on 40 cells nobody had asked recently took 2.1 s on the API alone, about 52 ms of processor a cell (the parsing of the hourly series is the main part), on one thread, so that concurrent requests wait for each other; the same 40 cells asked again took 67 ms;
- the site added about 2.5 s for 40 cells.

The API already caches the three parts of a place's forecast (the "now" part 15 minutes, the daily part 1 hour, the hourly part 6 hours), so the cost is paid by the first visitor of a cell. The towns of a wide map are the most populous ones, and they are the same for every visitor.

## Decision

1. **A background read of the cells of the 600 most populous towns of the list of ADR 0052**, into the cache entries `/v1/points` reads (`AggregatorService.warm_point`: the same parts, from the same collectors). A town is read at the node of the forecast grid it falls in; two towns of one node share a cell.
2. **One pass every 14 minutes**, a little under the 15 minutes of the "now" part. A pass reads again only what has expired.
3. **Only when it is useful**: when a client asked `/v1/points` within the last day, and on an instance that has its own Open-Meteo (`VIGIE_OPEN_METEO_FORECAST_URL`, not the public API).
4. **Never from the public API or MET Norway.** The read goes through `without_public_fallback`: a late or silent instance leaves the cell cold, and the first client who asks it pays what it would have paid. The public quota (10,000 calls a day, ADR 0039) is kept for the places clients ask. A pass stops after 5 cells in a row that could not be read.
5. **Two cells at a time**, one place yielding to the event loop between two cells, so that a client's request is served between them.

## Consequences

- A map over a continent finds the cells of its main towns ready: about 3 ms a cell instead of about 50 ms. Towns the list does not hold (smaller towns named at a high zoom) are still read when a client asks.
- Memory: about 165 kB a cell (measured 2026-11-24), about 100 MB for 600 cells (measured again on 2026-12-22: about 270 kB and 160 MB), and 1,800 of the 4,096 entries the forecast collector keeps. Processor: about 30 s for a cold pass after a restart (600 cells at about 50 ms, measured on a cold cell); the cost of a pass that only reads the "now" part again is not measured.
- Requests to our own instance: about 600 of the "now" part every 14 minutes, plus the daily part every hour and the hourly part every 6 hours: about 3,300 an hour in all. None in the public quota.
- `GET /v1/health` (`scheduler`) says when the last pass ran, how many cells it read and failed, and why it stopped early.
- Not measured here: the effect on a visitor's screen after the deployment (to be measured the same way as above), and how many of the towns a base map names are in the list.

## Amendment (2026-12-18): the first pass is 30 seconds after the start

The first pass used to come one interval (14 minutes) after the start of the process, and only if a client had asked `/v1/points` since the start (the memory of the clients is in the process). The cache is not kept across a restart and every deployment is one, so for the next quarter of an hour (and until somebody had asked, then one interval more) every cell of a map was cold: seen on 2026-12-18 after three restarts in the morning, a map of the towns around New York or Tokyo took close to a minute to draw its pills (ten cold cells: 7 s through the site, the page asks ten at a time, all together), and 0.2 to 0.5 s once a pass had run (measured the same day on the public server, Mexico City, New York and Tokyo).

The first pass now runs 30 seconds after the start, whatever the clients: a restarted process knows nothing of the day's clients, and the instance had some before it. The conditions of point 3 that do not depend on that memory stay: no pass on an instance without its own Open-Meteo, never the public API. The next passes are as before, one every 14 minutes and only when a client asked within the day. Cost: the 30 s of processor of a cold pass (about 100 MB of cache) once per start.

## Amendment (2026-12-19): the entries read ahead are held in the caches

The cells read ahead shared the 4,096 entries of the forecast collector with every place a visitor asks, and the cap of the cache drops the oldest refreshed entry: a flow of many different places (2,500 cells or more) pushed every one of them out, and the next map paid for them again. The entries a pass reads are now held against that cap for an hour after the last pass that read them, for half the cache at most ([ADR 0098](0098-fine-forecast-nodes-in-france-for-watched-places.md), amendment of 2026-12-19, where the measurement and the test are).

## Amendment (2026-12-20): every pass runs, whoever asked

The first condition of point 3 (a client asked `/v1/points` within the last day) is dropped; the second stays: an instance with its own Open-Meteo, never the public API. That memory of the clients is in the process, so after a restart only the first pass ran until a client asked, and an hour later the hold of the entries it had read (amendment of 2026-12-19) was over: a flow of places pushed them out. Measured with `tests/test_fine_forecast_hardening.py` before the change (adversarial review of vigie-api#367, 2026-12-20): a restart, nobody asking `/v1/points` for an hour, then 2,500 cells asked: 0 of the 602 hourly entries of the towns (6 hours each) and 0 of their 1,806 entries were left. After it, all of them, and a client who asks for a town afterwards reads its hours from the cache.

Who asks `/v1/points`, read in the clients' code on 2026-12-20: only the server of the site (vigie-web), for the pills of the towns at another hour than now or missing from its summary, for the weather along a route, and for the alerts of a route as a fallback. The app (it reads the site's `/data/towns.json`), the Home Assistant card, Méridien and the Windows app never ask it. The holding of the towns must not wait for such a request.

Cost: the passes of the hours nobody asked, about 3,300 requests an hour to our own instance (point 3 of the consequences), none in the public quota, and the processor of the parts read again. Not measured: how many hours a day no client asked `/v1/points` on the public server.
