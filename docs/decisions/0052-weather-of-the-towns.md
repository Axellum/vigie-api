# 0052. The weather of a fixed list of towns, read in batches once an hour and served as one answer

- Status: accepted. The list is amended by [ADR 0090](0090-towns-list-with-the-places-of-the-base-map.md) and [ADR 0095](0095-beaches-and-ski-areas-of-france-in-the-towns-list.md). Adds a route next to [ADR 0047](0047-weather-of-several-places.md) (`GET /v1/points`), which stays as it is. Amended by [ADR 0089](0089-towns-weather-rain-of-three-hours-every-15-minutes.md): the column `rain_3h_mm`, a read every 15 minutes (not once an hour), `stale` at 30 minutes; and, the same day, the columns `grid_lat` and `grid_lon`, the field `oldest_time_utc`, `stale-while-revalidate=900`; and, the same day again, two reads an hour at 7 and 47 minutes past (not four), `stale` at an hour. Amended by
  [ADR 0091](0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md): reads at those minutes only with the scheduler on, and no town goes back in time. Amended by
  [ADR 0093](0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md): who asked is kept across a restart, and a batch that misses two reads in a row has its towns served without weather.
- Date: 2026-11-29

## Context

The maps of the site, of the Android app and of the Home Assistant card draw a pill per town they name: the sky, the temperature,
the rain, a strong wind. The towns are the labels of the base map in view (OpenFreeMap), so each client asked `GET /v1/points` for the
towns that came into view, a few cells at a time. The first view of a map waited for tens of readings. The speed audit of 2026-11-29
measured this as the slowest step of opening a map, after the wind and rain images (made ahead since the change before this one).

The answers are the same for every visitor: Paris has one weather at a time. Reading them before anyone asks, once for all the
clients, removes the wait. It also stops the requests from growing with the number of visitors.

Two limits shape the choice:

- The public Open-Meteo API allows 10,000 calls a day for the whole instance (`app/collectors/budget.py`). Two thousand towns an hour
  would be 48,000 a day. It is not possible there, and it would take the quota from the points.
- The instance of the public server has its own Open-Meteo (world, [ADR 0039](0039-self-hosted-open-meteo-first-public-api-as-fallback.md)) and the vigie-meteo
  gateway (Météo-France models over France, [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md)). Both take a list of
  coordinates in one request. Measured on 2026-11-29 on the instance of the public server: 100 places in 15.8 s when the instance
  read them from its disk, 50 ms once they were in its memory.

## Decision

1. **A fixed list of towns, bundled** (`app/data/towns.json.gz`, 50 KB, rebuilt by `tools/build_towns.py`): the 1,047 communes of
   France of at least 10,000 inhabitants, overseas departments included, placed at their town hall (Liste des communes de France,
   data.gouv.fr, Licence Ouverte 2.0), and the 1,118 populated places of Natural Earth of `SCALERANK` at most 4 elsewhere (public
   domain). That makes 2,165 towns in 195 countries. Both files are pinned by their SHA-256. The choice is ours and is credited as ours
   (`towns_list`). Nothing is read from these sources while the API runs.
2. **Read only from instances of our own, never from the public Open-Meteo API.** In the box of metropolitan France and Corsica the
   source is the gateway with `models=meteofrance_seamless`, the source `GET /v1/point` reads there. Elsewhere, the overseas departments
   included, it is the self-hosted Open-Meteo (`best_match`). A URL of `open-meteo.com` in `VIGIE_OPEN_METEO_FORECAST_URL` is refused
   for this. Without either instance the answer is `not_configured` and nothing is asked.
3. **In batches, at the nodes of the grid.** A town is asked at the node of the forecast grid it falls in (0.05 degree, as
   `GET /v1/point`); two towns of one node share one reading. That gives 1,933 nodes, in batches of 100, two at a time: about 20
   requests an hour. The requests go through `BaseCollector._get` (`towns_weather`), counted and held to a ceiling of our own of 120
   an hour, which protects the instances. Measured on 2026-11-29 on the public server with the real list: the 20 batches in
   104 s when the instances read from their disk (the slowest batch 21 s), 1.8 s once in their memory, 1,933 places answered and
   none without a temperature.
4. **Once an hour, only when wanted.** With the scheduler on, the list is read at 7 minutes past the hour, when the instances have the
   new hour of their models, and only while a visitor asked for the answer within the last day. Without the scheduler, an answer more
   than an hour old is read again in the background when it is asked for. The answer held is served meanwhile.
5. **One answer, already serialized** (`GET /v1/towns/weather`, contract in [`docs/towns-weather.md`](../towns-weather.md)): one row
   per town, the columns named once in `fields`, largest population first, so that a client can take the first rows. It is 245 KB of
   JSON (54 KB gzipped) for 2,165 rows. It has a strong `ETag`, and a client that sends it back gets a 304. The bytes are made again
   only when a read ends or when `stale` changes.
6. **Nothing is made up.** Each value is the source's, in its unit, or `null`: a unit that is not the expected one leaves the field
   `null`, and no neighbour's value is copied. A batch that fails keeps its towns' previous readings with their own time. An answer is
   never older than the one before. `stale` says when the newest reading is more than 2 hours old.
7. **Kept across a restart.** The last readings are written to `towns-weather.json` in `VIGIE_MAP_IMAGES_DIR` (`/data/map-images` in
   the Docker image) and read back at the start. A restart serves them at once.

## Consequences

- A map can load the weather of every town it may name in one request, and draw the pills of the towns in view without waiting.
  The clients adopt it in their own changes: the site, the Android app and the Home Assistant card are not changed here. `GET /v1/points`
  stays for a place the list does not hold.
- The list does not follow the labels of the base map. A town the base map names but the list lacks has no pill from this answer, and a
  client may still ask `GET /v1/points` for it. A base map of our own (ADR 0051, in progress) could name the towns of this list.
- The public Open-Meteo quota is not touched. On an instance without the gateway and the self-hosted Open-Meteo the route says
  `not_configured`, and the clients keep `GET /v1/points`.
- The overseas departments are read from the self-hosted Open-Meteo's own blend, not from AROME-OM: their pills may differ from
  `GET /v1/point` there, which reads AROME-OM through the gateway ([ADR 0033](0033-weather-of-the-overseas-territories-from-arome-om.md)).
  Reading them from the gateway's AROME-OM is left for later.
- What is not verified: that the dataset's own sources (INSEE's code and populations, the positions of the town halls) add no condition
  beyond the licence the dataset states (`SOURCES.md`, `towns_list`).
