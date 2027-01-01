# Data sources

*[Lire cette page en français](data-sources.fr.md)*

Every provider is public and needs no API key. (NASA FIRMS, the active fires, accepts an optional free one.) The Vigie API is a **personal, non-commercial**
project. This page says **how each source is used**: what is read, how long it is cached and why, how many
calls it costs. The **licence, terms, required credit and published quota** of each source are in
[`SOURCES.md`](../SOURCES.md), the only list of them. Checked on **2026-10-20** by opening the pages
linked below; what could not be checked is marked **not verified**. Terms change: re-check them before
any change of use (sharing the data, commercial use, a public service).

How a source is used: each collector caches its answer for a TTL, wraps the calls in a circuit
breaker (3 failures open it for 60 s) and falls back to its last cached value when allowed.
Simultaneous requests for the same key share one upstream request. Requests carry the
`User-Agent` `vigie-api (<VIGIE_CONTACT>)`; set `VIGIE_CONTACT` to an e-mail address or a URL (see [`run.md`](run.md#configuration)).

**How a TTL is chosen.** It follows the rhythm at which the source really changes, read in its own
documentation (or, where it has none, in the cache headers it sends, read on 2026-10-20). Where
the rhythm could not be verified the earlier TTL is kept and the row says **not verified**. A source
polled for a position is also asked for a grid cell, not for the exact point (see [`run.md`](run.md#configuration),
`VIGIE_GRID_*_DEG`).

## Hazards

| Source | What is read | Cache (TTL) |
| --- | --- | --- |
| **USGS Earthquake Hazards Program**, GeoJSON feed `summary/4.5_day.geojson` ([feed documentation](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php)) | Earthquakes M4.5+ of the last 24 h: magnitude, place, time, depth, tsunami flag, PAGER level. | 60 s: the feed page says "Updated every minute", and the file is sent with `Cache-Control: max-age=60`. |
| **EMSC / SeismicPortal**, FDSN event service ([service](https://www.seismicportal.eu/fdsn-wsevent.html)) | Earthquakes M4.5+, 40 latest. A **second request** (`emsc_regional`, ADR 0076) reads the earthquakes people feel around the Mediterranean: `minmagnitude=3.0`, `starttime` 24 hours back, in the box latitude 27 to 52 and longitude -12 to 46 (metropolitan France and Corsica, Iberia, the Maghreb, Italy, the Balkans, Greece, Turkey, Cyprus, the Levant, the north of Egypt), `orderby=time`, `limit=200`. Parameters checked against the service's page; the box and the 3.0 are our choices. A day of it measured on 2026-12-01: 5 events, 2,780 bytes (43 events and 23 kB over the week of 2026-11-24 to 12-01, at most 8 a day). | World request 60 s: update rhythm **not verified** (the service page documents none; the server answers `max-age=15`). Regional request 300 s: also not verified; the world request carries the earthquakes of 4.5 and above, and a felt one can be five minutes late: at most 288 requests and about 0.8 MB a day, 1,000 clients or none. `VIGIE_ENABLE_EMSC_REGIONAL=0` turns it off, `VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE` (2.0 to 4.5, 3.0 by default) sets its floor. |
| **GDACS** (UN / European Commission JRC), `geteventlist/SEARCH` ([API description](https://www.gdacs.org/gdacsapi/swagger/index.html), [terms of use](https://data.gdacs.org/About/termofuse.aspx)) | Earthquakes, tropical cyclones, floods, volcanoes, wildfires; alert level; severity. One request for every type: the events of the last 30 days at the orange or red level that GDACS still marks current (green = low humanitarian impact, not collected). | 180 s: update rhythm **not verified** (no page documents it). |
| **NOAA National Weather Service**, `api.weather.gov/alerts/active` ([disclaimer](https://www.weather.gov/disclaimer), [API documentation](https://www.weather.gov/documentation/services-web-api)) | Severe and extreme alerts: tornado, hurricane, tsunami, flash flood, fire. | 120 s: update rhythm **not verified**. The API sends `Cache-Control: max-age=5` and documents only that its content "expires based upon the information life cycle". |
| **USGS Volcano Hazards Program**, `volcanoApi/elevated` ([endpoint](https://volcanoes.usgs.gov/vsc/api/volcanoApi/elevated)) | Volcanoes under an elevated alert: aviation colour code, alert level, notice time, position. No VEI is given. | 600 s: update rhythm **not verified** (the endpoint documents none and sends no cache header). |
| **NOAA National Hurricane Center (NHC)**, `www.nhc.noaa.gov/CurrentStorms.json` and the ZIP of each storm's advisory ([GIS data](https://www.nhc.noaa.gov/gis/), [status file reference](https://www.nhc.noaa.gov/productexamples/NHC_Tropical_Cyclone_Status_JSON_File_Reference.pdf)) | The tropical cyclones with an advisory now (Atlantic, eastern and central Pacific): name, classification, position, wind, pressure, movement, advisory number; and from the bundle of the advisory the cone, the track, the forecast positions and the coastal watches and warnings. See "Storms and tsunamis" below. | 300 s: the file is sent with `Cache-Control: max-age=300` and an `ETag`, and the NHC issues an advisory every three to six hours. Asked conditionally; a bundle once per advisory. |
| **Joint Typhoon Warning Center (JTWC)**, `www.metoc.navy.mil/jtwc/rss/jtwc.rss` and the text of each storm's warning (`.../jtwc/products/wp3026web.txt`; [Products and Services Notice](https://www.metoc.navy.mil/jtwc/html/notices.html)) | The tropical cyclones with a warning now **outside the NHC's basins**: the western North Pacific, the north Indian Ocean and the southern hemisphere (the central and eastern Pacific are the NHC's and are not read): classification, name, number, position, wind and gusts, and the forecast positions (12 to 120 hours) from the text of the warning. No cone. The JTWC is the warning centre of the U.S. armed forces, **not the WMO's regional centre** for these basins. See "Storms and tsunamis" below and [ADR 0077](decisions/0077-tropical-cyclones-of-the-jtwc.md). | 600 s (ours): the feed is sent with an `ETag` and a `Last-Modified` and **no** `Cache-Control` (read on 2026-12-01), and the JTWC issues a warning every six hours. Asked conditionally; a text once per warning number. |
| **NOAA U.S. Tsunami Warning Centers** (NTWC, PTWC), `www.tsunami.gov/events/js/previous.js` and the CAP message of each bulletin ([tsunami.gov](https://www.tsunami.gov/), [CAP page](https://www.tsunami.gov/?page=cap)) | The list of the latest bulletins (about forty: of each event, each product, the newest), then the CAP message of the newest bulletin of each alert or threat product, and the text bulletin of a threat message (its table of arrival times). See "Storms and tsunamis" below. | 60 s: update rhythm **not verified** (nothing is published; on 2026-10-20 the list was modified 3 seconds after a bulletin was stored). Asked conditionally (`Last-Modified`); a document once. |
| **NOAA Space Weather Prediction Center**, `noaa-planetary-k-index.json` ([data access](https://www.spaceweather.gov/content/data-access)) | Planetary Kp index (3-hourly): latest value, and the G-scale derived from it. | 300 s: the [product page](https://www.spaceweather.gov/products/planetary-k-index) says the chart "updates every minute" and the file is sent with `max-age=60`; the index has 3-hour intervals, so 5 minutes loses nothing. |
| **VigiEau** (`vigieau`, Ministère de la Transition écologique), `api.vigieau.gouv.fr/api/zones/v2` and `/api/departements` ([OpenAPI spec](https://api.vigieau.gouv.fr/swagger-json)) | Active drought restriction zones (`AEP` drinking water, `SUP` surface water, `SOU` groundwater), native `niveauGravite` (`vigilance`, `alerte`, `alerte_renforcee`, `crise`), prefectural decree PDF links, usage restrictions, per-resource `availability`, and 101-department summaries. Only coordinates inside covered French territories (`FR, GP, MQ, GF, RE, YT`) are asked (`CountryIndex` offline check); the 315 MB bulk GeoJSON is never downloaded. | When VigiEau fails, `/v1/drought` and the `drought` block of `/v1/point` say `stale` and `fetched_age_s`, and "no restriction" read more than 24 hours ago becomes `unavailable`; with nothing kept to serve, `/v1/drought` answers 503 and the block says `unavailable` (null means outside its territories, or no zone found in the part of a cell across a border). 3600 s (1 hour): the datasets on data.gouv.fr declare a `daily` update frequency and the API sends `Cache-Control: no-store`. Coordinates snap to a `0.02°` grid (`VigiEauCollector`) and filter `water_type`/`profile` locally; departmental summaries fetch all 101 departments once per hour. An answer whose status is `unavailable` is kept **300 s** only (`UNAVAILABLE_TTL_SECONDS`): it is not the source's daily data but a gap, and it must not keep a cell empty for an hour. A point with no zone and no date (`unavailable`, `asOf: null` for the three water types) is asked once more with the INSEE code of a commune of the department that holds it, found offline (`commune_of_point`): without a commune VigiEau takes the department from the zones at the point, so with no zone it has none and cannot say that nothing is in force; with one it reads the department from the first digits of the code, and does not check that the point is in that commune (read in `apps/backend/src/zones` of `MTES-MCT/vigieau`, 2026-12-18; its documentation says nothing of it, **not verified** otherwise). The request is for the grid node, so the point is asked again only when the node is in the department of the point; a point whose node is in another department (a cell across a border) keeps the first answer, under a cache key of its own (`pt:<lat>,<lon>:no-commune`), so a confirmation read for one department is never served to another. With no zone the overall status is `confirmed_none` only when VigiEau says `confirmed_none` for each of the three water types (it says `available` for a type only with a zone of that type at the point, `buildZoneTypeAvailability` in the same source); a type an answer leaves out is listed `unavailable`. A client that sends the node of its grid cell says so with `cell` (its width in degrees, `GET /v1/drought` and `GET /v1/point`, ADR 0092): a node outside the territories whose cell reaches into one is read at the 0.02 degree nodes of the cell inside a territory, the nearest first, at most three (`CELL_PART_MAX_NODES`), each asked without a commune; the first that VigiEau places in a zone is the answer, with `cell_part` (where it was read), and an answer without a zone is never taken. Quota (`300` requests / 15 min) enforced in `app/collectors/budget.py`. |

## Storms and tsunamis

A storm or a tsunami is a hazard that is a **point** in `GET /v1/geojson/hazards` (and in the frame, the snapshot and the CAP feed
like any other), and has a forecast beside it in `GET /v1/geojson/hazards/{id}/forecast`. The decisions, and what is not
verified: [ADR 0005](decisions/0005-tsunamis-and-storms.md). Licence and credit: [`SOURCES.md`](../SOURCES.md).

| | Storm (NHC) | Tsunami (NTWC, PTWC) |
| --- | --- | --- |
| Hazard `id` | `nhc_<storm id>` (`nhc_al092026`) | `tsunami_<centre>_<event>` (`tsunami_pheb_26282000`) |
| Category, position | `HURRICANE`, the current position | `TSUNAMI`, the epicentre of the earthquake |
| Time | the advisory | the earthquake |
| Value | the maximum wind in km/h (the NHC gives knots) | none |
| Title | `Hurricane Isaias` (the NHC's classification and name) | `Tsunami 1-3 meters - PANAMA` (the centre's event and the place) |
| `has_forecast` | the bundle of the advisory was read | a message gave an arrival time |
| Forecast `kind` | `cone`, `track`, `position`, `watch_warning` | `epicentre`, `eta` |
| Also | | a vigilance (`source` `tsunami`) in `GET /v1/vigilances` |

The levels are ours; the words are the sources':

| Message | Words of the source | Level |
| --- | --- | --- |
| Storm | maximum wind 96 kt or more (category 3 and above) | red |
| | 64 to 95 kt (hurricane) | orange |
| | 34 to 63 kt (tropical storm) | yellow |
| | less | green |
| Tsunami, domestic (NTWC) | Warning | red |
| | Advisory | orange |
| | Watch | yellow |
| Tsunami, international threat (PTWC) | Tsunami >3.0 meters | red |
| | Tsunami 1-3 meters, Tsunami potential threat | orange |
| | Tsunami 0.3-1 meters | yellow |

**The storms of the JTWC** (western North Pacific, north Indian Ocean, southern hemisphere) are hazards of the same kind as the NHC's: category
`HURRICANE`, `id` `jtwc_<basin letter><number><year>` (`jtwc_w302026`: 30W of 2026), the current position (the warning position, which the text
dates three hours before the warning), the wind in km/h, the same levels from the wind (the table above), a title in the JTWC's words
(`Super Typhoon 30W (In-fa)`), `source` `JTWC`. Their forecast has `position` points (12 to 120 hours: time, position, wind, gusts, and the JTWC's words
on the stage) and a `track` line, and **no cone, no watches or warnings** (the JTWC publishes none in a format read here; the wind radii of its
texts are not read). The central and eastern Pacific, which the feed also lists, are the NHC's and are never read. **The JTWC is the warning centre of
the U.S. armed forces, not the WMO's regional centre for these basins** (RSMC Tokyo, New Delhi, La Réunion, Nadi, the Bureau of Meteorology's
centres): for a storm near you, the national service is the official source. A storm whose text cannot be read has no position and is not shown.

**An information statement is not an alert**, nor is a cancellation, a test or an exercise (only `Actual` messages count), a threat
class that is in no table, or the "final" PTWC message (a CAP with no `info`), which ends the event. A threat message has no end of
its own (no CAP `expires`; its text says the next message will be issued in one hour, or sooner) and counts for three hours after
it was sent (ours), as a hazard and in `GET /v1/vigilances`, where its `expires_utc` stays null, also when the last answer of the
centres is served stale. The 36 information statements of the 40 bulletins of 2026-10-20 are counted and never
downloaded. The list is read, not the per-centre "latest" file: it holds only the newest bulletin of any product, so an
information statement could hide a threat.

**The forecast.** `GET /v1/geojson/hazards/{id}/forecast` is a FeatureCollection (RFC 7946) with `source`, `issued_utc`,
`advisory`, `advisory_url`, `attribution`, `bbox` and, when there is nothing to draw, `reason`. Every feature has
`properties.kind`: `cone` (Polygon, MultiPolygon across the date line), `track` (LineString, MultiLineString across it),
`position` (Point: `tau_h`, `valid_utc`, `wind_kt`, `wind_kmh`, `gust_kt`, `pressure_hpa`, `stage`, `category`) and `watch_warning`
(LineString: `code`, `label`) for a storm; `epicentre` (Point: magnitude, depth, origin time, the messages in force) and `eta`
(Point: `place`, `region`, `eta_utc`; a place with no coordinates has a null geometry) for a tsunami. The coordinates are rounded
to 3 decimals; a pressure the NHC writes as 9999 is `null`. Hurricane Isaias's advisory 13A: a ZIP of 29.5 kB, an answer of 22.7 kB
of which the cone is 21 kB (`tests/test_storm_api.py`).

**One event, once.** GDACS reports the same storms, and the NWS relays the domestic tsunami messages. A storm is recognised by its
name and season (`ISAIAS-26` is `cyclone:isaias:2026`), a tsunami message by its VTEC code; the hazard of the source that observes
the event (the NHC, the JTWC, the tsunami centres) is kept, with **its** level and wind. An NWS alert that carries the VTEC code of a message
of the centres is left out of the warnings of the same answer.

| Day (simulated, `tests/test_storm_sobriety.py`) | Requests | Bytes |
| --- | ---: | ---: |
| tsunami.gov, a quiet day (the scheduler alone; 1,393 with 1,000 clients) | 960, all but the first a `304` | 230 kB |
| tsunami.gov, the day of the Panama earthquake (2026-10-09, four threat messages) | 967: 960 looks at the list (15 read in full), 7 documents | 253 kB |
| NHC, no storm (286 with 1,000 clients) | 240, all but the first a `304` | 116 kB |
| NHC, Hurricane Isaias with a new advisory every three hours | 248: 240 looks and 8 bundles | 387 kB |
| JTWC, no storm (`tests/test_jtwc_sobriety.py`) | 138, all but the first a `304` | 95 kB |
| JTWC, two storms, a new warning of one every six hours | 143: 138 looks and 5 texts | 151 kB |

None of the providers publishes a rate limit (**not verified** that none exists): the calls are counted, not limited. A request that
finds nothing new is a `304` of 239 bytes (tsunami.gov) 484 bytes (the NHC) or 678 bytes (the JTWC, whose feed is 2,378 bytes with no storm); the weekly check (`tools/check_live_feeds.py`)
reads each once.

## Places near a hazard, and watched points

An earthquake, a volcanic event or a wildfire says what it is close to: `near_places` (a list of `name`, `kind`, `distance_km`, `sources`) on every hazard,
named in the hazard's `derived` list. **It is computed by Vigie from reference data and from settings**, not reported by a source, it
never changes a `severity`, and a client should show it as such ("calculated by Vigie"). The decisions, and what is not verified:
[ADR 0008](decisions/0008-sensitive-points.md). Licence and credit: [`SOURCES.md`](../SOURCES.md).

`near_places` is a list when it was worked out (**empty: nothing is near**, an answer, not a gap) and `null` when it was not: the hazard is
compared with nothing (a storm, a flood...), the bundled fault file could not be read, NASA FIRMS is off, unread or older than 24 hours for a
wildfire, the alert is simulated, or the profile is the compact one (see "Cost" below).

**It holds reference places only: the named active faults, the volcanoes that the hazard sources name, and active fire detections from NASA FIRMS.** The points a user watches are never
in it. `near_places` is in the outputs every client shares (`/v1/geojson/hazards`, `/v1/history`, the full `/v1/snapshot` and `/v1/point`; and the
stream and the compact profiles, with `null`), a public website included, and a watched point is personal (a home, for example): its name and
position would leak through the hazards, and anyone who could `POST` a point could make any text appear in everyone's hazards. The watched
points are listed by `/v1/watched-points` and `/v1/watched-points/status` only (below).

### What each hazard is compared with

| Hazard | Active faults | Volcanoes in alert | Active fires (NASA FIRMS) |
| --- | --- | --- | --- |
| Earthquake | yes, if its depth is at most 70 km or unknown | yes | no |
| Volcanic event | yes | no | no |
| Wildfire | no | no | yes, when FIRMS is on and read within 24 hours (`null` otherwise) |
| Tsunami, storm, flood, any other | no (`near_places` is `null`) | no | no |

- **Active faults**: the traces that have a name in the GEM Global Active Faults Database, bundled in `app/data/gem-active-faults.geojson.gz`
  (below). The distance is from the hazard's position to the nearest point of the trace; a fault with several traces is said once, at its nearest.
  **It is the distance to the mapped surface trace.** The depth is not used, and it does not say that the earthquake happened on that fault: an
  earthquake deeper than 70 km is left out for that reason (a trace 4 km from the epicentre of an earthquake 162 km down means nothing).
- **Volcanoes in alert**: only those that a hazard source of the moment names: a USGS elevated alert (`vName`; 4 volcanoes on 2026-10-20: Great
  Sitkin, Shishaldin, Kilauea, Ahyi Seamount) or a GDACS eruption (`eventname`; 2 on that day, Kanlaon and Taal, both no longer current). **There is
  no bundled list of the world's volcanoes**: the Smithsonian Global Volcanism Program's list has an unclear licence, and its owner has not been asked
  yet (a question for the project's owner). So Etna is named only while a source reports it (a user can still watch it as a point of kind
  `volcano`, which is personal and shows in the status only). A volcano the feed gives no name is not named.

### The settings

The radii are **settings, not sourced facts**: no agency publishes the distance at which an epicentre is "near" a fault, and the positions of
the catalogues are uncertain (by how much, for these feeds: not verified). They say how far this instance looks.

| Variable | Default | Meaning |
| --- | --- | --- |
| `VIGIE_NEAR_FAULT_KM` | 10 | An earthquake or volcanic event within this distance of a mapped trace is near the fault (0.1 to 100). A round figure, about 18 times the most the simplification of the traces can move them (0.56 km) |
| `VIGIE_NEAR_FAULT_MAX_DEPTH_KM` | 70 | Deeper earthquakes are not compared with the faults (1 to 1000). 70 km is the usual limit between shallow and intermediate-depth earthquakes (**not verified** against a source in this project) |
| `VIGIE_NEAR_VOLCANO_KM` | 20 | An earthquake within this distance of a volcano in alert is near it (0.1 to 500) |
| `VIGIE_NEAR_FIRE_KM` | 50 | A wildfire within this distance of a NASA FIRMS detection in the last 24 hours is near an active fire (0.1 to 500) |
| `VIGIE_NEAR_MAX_PLACES` | 5 | At most this many places under a hazard, the nearest first (1 to 20) |
| `VIGIE_WATCHED_POINTS_MAX` | 50 | The most watched points an instance keeps (1 to 500); a new one over the limit is a 409 |
| `VIGIE_ENABLE_WATCHED_POINTS_WRITE` | 0 (off) | `1` enables `POST` and `DELETE` of `/v1/watched-points` (403 otherwise; the reads always work). Not a radius: a switch, listed here with its siblings |
| `VIGIE_ADMIN_TOKEN` | none | When set, every request that is not a read (`POST`, `PUT`, `PATCH`, `DELETE`) must carry `Authorization: Bearer <token>`, else 401; the reads never need it. Not a radius: a secret, listed here with the switches. See "Security" in [`architecture.md`](architecture.md) |
| `VIGIE_QUIET_MAX_GAP_S` | 900 | A source not read for longer than this breaks the run of readings that "nothing happened" rests on (60 to 86,400) |

A value that is not a number, or is outside its range, means the default. The radius of a watched point is its own: up to 500 km, 50 by default.

### The fault file

| | |
| --- | --- |
| Source | GEM Global Active Faults Database, `geojson/gem_active_faults_harmonized.geojson`, commit `56816508` of 2021-06-24 (the last of the repository: the database has not changed since) |
| Licence | **CC BY-SA 4.0** (share-alike): the file stays under it, the code keeps its own licence. Notice and statement of the changes: `app/data/gem-active-faults.NOTICE.md` |
| Citation | Styron, Richard, and Marco Pagani. "The GEM Global Active Faults Database." *Earthquake Spectra*, vol. 36, no. 1_suppl, Oct. 2020, pp. 160-180, doi:10.1177/8755293020944182 |
| Built by | `python tools/build_faults.py`: downloads the pinned commit, refuses any other content (git blob id), keeps the traces that have a name |
| Kept | 6,090 traces of 13,696 (26,360 vertices of 154,994); 189 KiB gzipped, 1,083 KiB raw |
| Simplified | Douglas-Peucker, 0.005 degree (the line stays within 0.56 km of the original), coordinates rounded to 3 decimals (110 m), elevation dropped |
| Load, memory | 31 to 36 ms at start, +4.2 MB of memory (Windows, Python 3.13, 5 loads) |

**The traces without a name are not kept** (7,598 of 13,696): the mention is "N km from <name>", and a name the database does not give is not
made up. The consequence is a hole in the Mediterranean and Asia: the traces there come from datasets that give catalogue numbers only. In the file, the
74 traces whose centre is around the North Anatolian Fault (27 to 41 degrees east, 39.5 to 41.5 north) are all unnamed (EMME, `ME_TRCS003`...), and so are the
198 around Greece (19 to 28 east, 36 to 41 north), while 550 of the 629 around Japan are named. **The North Anatolian Fault is not named in
this file**, so an earthquake on it gets no fault under it. The names are the database's, spelled as it spells them (`ROMERAL_FAULT`), with the fault system (`fs_name`)
preferred to the fault (`name`) when both exist. A name damaged by an encoding error (6 names) is treated as no name, not repaired.

### How well the distance is measured

The distance is worked out on a flat map scaled to the latitude of the hazard, then as a great circle (`line_distance_km`, the one used for river sections).
`tests/test_near_places.py` checks it against **a second, independent computation**: Vincenty's formula on the WGS84 ellipsoid, to a dense sampling (100 m) of the
original unsimplified traces (`tests/oracle_geodesy.py`, itself checked against Geoscience Australia's published example, 54,972.271 m). Two real earthquakes:
the M 7.7 of Panama of 9 October 2026 (USGS `us6000u18k`, depth 12.6 km) is **4.3 km from the Azuero Fault Zone** (the oracle: 4.194 km; the API's method on the original trace:
4.210 km; on the simplified bundled trace: 4.26 km, shown as 4.3); the M 4.6 of Assam (`us6000tzth`, depth 10 km) is 3.2 km from the Barapani - Tyrsad Fault (oracle 3.213 km, API 3.210 km on the original trace).

Over the **656 earthquakes of 30 days** (the USGS M4.5+ feed, to 2026-10-20), the same 47 earthquakes have a named fault within 10 km by both methods (before the depth rule),
55 (earthquake, fault) pairs, none found by only one of the two; the bundled file differs from the oracle by **-0.47 to +0.46 km, mean +0.08 km, median +0.05 km**, inside the simplification.
After the depth rule 43 of the 656 have a fault under them (132 of the 656 are deeper than 70 km), most of them aftershocks of the Panama earthquake. Without the name
rule 114 would have one: 67 are near only unnamed traces.

### Cost

Measured on the author's PC (Windows, Python 3.13), not on a server.

| | |
| --- | --- |
| One earthquake against the faults | 15 microseconds (656 real earthquakes in 10 ms) |
| All the hazards of a request, 56 hazards (the merged feeds of 2026-10-20) | 2.5 ms (median of 200 runs). **Measured with up to 50 watched points before they were taken out of `near_places`: 2.7 ms with 5, 4.3 ms with 50. The points no longer cost anything per request here** |
| 639 hazards | about 30 ms (measured with 50 points before they were taken out: 32 ms) |
| The compact `GET /v1/snapshot` and `GET /v1/point` | **carry no `near_places`** (null): a place and the credit of its source on each of 15 hazards would not fit in 16 KiB. The snapshot of the realistic test grows by 480 bytes (the null and the empty `derived` of 15 hazards: 14,457 to 14,937 of 16,384). Ask `compact=false`, `/v1/geojson/hazards`, `/v1/history` or the stream for the places |

### Watched points and their status

`GET/POST /v1/watched-points`, `DELETE /v1/watched-points/{id}`: a name, a kind (`place`, `fault`, `volcano`, `custom`), a position and a radius, stored in SQLite
with the zones. **A watched point is personal and is listed here only**: by `GET /v1/watched-points` and the status below, never in the hazards (see above).
Like `/v1/zones`, the routes have no authentication, and the list and the status are readable by anyone who can reach the API: do not watch your home on an
instance that others can read.

**Writing is off by default.** `POST /v1/watched-points` and `DELETE /v1/watched-points/{id}` answer 403 with a message until the instance sets
`VIGIE_ENABLE_WATCHED_POINTS_WRITE=1` (`1`, `true`, `yes` or `on`; read at each request; `GET /v1/health` reports `watched_points_write_enabled`). The reads
always work. The switch is the same kind as `VIGIE_ENABLE_SIMULATION`, and it is not enough on a public instance: the two write routes must not be reachable
from the Internet, like `POST /v1/zones` and `POST /v1/simulate`, so put the instance behind a reverse proxy that blocks them.

`GET /v1/watched-points/status?days=7` gives, for each point, the events within its radius over the last `days` days (1 to 30) and a `state`:

| `state` | Meaning |
| --- | --- |
| `events` | Something happened within the radius: `events` lists the most recent (20 at most; `events_count` is the total), each with its distance. `unreachable_sources` says which source did not answer: the list may be incomplete |
| `quiet` | Nothing happened, **and the sources vouch for it**: `quiet_since_utc` is the start of the quiet period and `window_covered` says whether it is the whole window |
| `unknown` | Nothing was found, but the sources do not vouch for it: one did not answer (`unreachable_sources`), or none has been read yet |

- **The events** come from the history of hazards the API keeps and from the hazards active now. An earthquake counts by the time it happened; any other hazard (a
  storm, a flood, a volcano in alert) by the last time the API saw it active, because it lasts. A simulated alert never counts. A hazard is compared by its position: the extent of a storm
  or a flood is not known, so one whose centre is farther than the radius is not listed.
- **"Nothing happened" is proved, not assumed.** A point is `quiet` only if every one of the 9 hazard sources (USGS, EMSC, EMSC's request for the felt earthquakes around the Mediterranean (8 when it is turned off), GDACS, the NWS, the USGS volcanoes, the NHC, the JTWC, the tsunami centres) answered at the last
  reading (a stale answer served after a failure does not count), **and** each has been read without a gap longer than `VIGIE_QUIET_MAX_GAP_S` since `quiet_since_utc`. The history holds only what the API saw: an instance
  started an hour ago says "nothing in the last hour" (`window_covered: false`), never "nothing in the last week". The runs are kept in SQLite (`source_runs`), so a restart does not forget them and a long stop breaks them.
- **No part of the world is excused.** The NWS covers the United States and the NHC and the JTWC some oceans, but the API keeps no verified map of what each source could report where, so a source that is down stops
  the claim everywhere: the safe side, not the most precise one.
- The status is computed by Vigie, not reported by a source, and is not an official warning.

## Weather

| Source | What is read | Cache (TTL) |
| --- | --- | --- |
| **Open-Meteo** forecast ([docs](https://open-meteo.com/en/docs)) | **Primary**, except for a point in metropolitan France or Corsica when the Météo-France models are read through the gateway (the two rows below, [ADR 0028](decisions/0028-weather-of-france-from-the-meteo-france-models.md)): it then keeps the rain probability, the days after the fourth and the hourly cloud cover there, and is the fallback. Current conditions, 4 x 15-minute precipitation (`minutely_15`, the source of the frame's short-term rain unless Météo-France PIAF gives it, see below; Open-Meteo documents that it is native only in Central Europe and North America and interpolated from hourly data elsewhere, and that each value is the sum of the 15 minutes before its time; the first time is the start of the quarter-hour of the answer, so the first value is a quarter-hour already over; the answer gives the start of the first as `rain_nowcast.start_utc`, see "Times of the steps" in [embedded-frame.md](embedded-frame.md#rain5m)), daily forecast (weather code, min/max, precipitation sum and probability, wind, UV, sunshine duration, snowfall), and with `compact=false` the hours (72 ahead, 24 past) with the freezing level (`freezing_level_height`, iso 0: GFS 0.25 degree's alone, `models=gfs_global`, asked without the altitude so that every altitude asked at a place has the same level, a request of weight 1 per cell, kept 6 hours, 10 minutes when it gives no level, ADR 0103; until 2026-12-21 it was `best_match`'s, ICON's, which on a mountain cell sat near the model's ground), and the precipitation, the clouds by level and the solar radiation of each of these hours up to the 14th day (`rain_hourly`, `sky_hourly`: the same request asks 14 days, only the first 72 hours are kept whole; in France, in the Netherlands and in the west of Germany the hours of the models come first, Open-Meteo's `best_match` gives the later ones). Each day of `daily` also has `wind_deg` (the direction the wind comes from for most of the day: the mean of the hourly directions weighted by the hourly wind speed, as Open-Meteo's own dominant direction) and `gust_max` (its strongest hourly gust), **ours**, worked out from the hours of that same request (the hourly part, 14 days), so with no variable and no request more: a day needs 18 of its 24 hours known for each, else it is unknown (so are the winds of a day that cancel out, and the last day, cut by the end of the hours; today has its early hours, the request asks 48 past ones, for yesterday, and this series keeps 24). The day is the local date the source gives the hour. From the fourth day the hours are 3-hourly, then 6-hourly (above), so these two figures are as coarse as the hours they come from. In France the hours of the Météo-France models give them for the days they cover, Open-Meteo's for the others; in the overseas territories the hours of AROME-OM give them for the days they cover (18 of their 24 hours), Open-Meteo's for the others (with `compact=false`; without it, the other days: unknown); MET Norway gives none. With `elevation`, every part is asked at that altitude (Open-Meteo's `elevation`: the temperature is corrected for it and the grid cell of the nearest height is chosen, [docs](https://open-meteo.com/en/docs)). In the Netherlands and the west of Germany (the Germans from 49.35 to 53.79 degrees north and 2.19 to 7.66 degrees east, where `best_match` is IFS on our instance), outside the box of the gateway, each part is also asked of DWD ICON-D2 alone (`models=icon_d2`), and its values are used where it has them: the current conditions and the 15-minute rain, the days it covers whole (today and tomorrow: its runs reach 48 hours), its hours; the UV index (it has none) and the later days and hours stay `best_match`'s, and `weather_provider` is `Open-Meteo (DWD ICON-D2)` ([ADR 0071](decisions/0071-icon-d2-named-in-the-netherlands.md), measured against the METAR). Inside the box of the gateway (France), the chance of rain of the days and of the hours is that of ECMWF's ensemble alone (`models=ecmwf_ifs025`, 51 members, 14 days), asked of a self-hosted instance only, in one request per cell kept an hour; without one, or when it has not answered for six hours, it is `best_match`'s, which is NOAA's GEFS in part of the west and the south ([ADR 0119](decisions/0119-the-european-chance-of-rain-in-france.md), measured against rain gauges). That of the hours is then corrected by Vigie, from the rain gauges, for one hour alone, the ensemble's own figure being served beside it ([ADR 0120](decisions/0120-the-chance-of-rain-of-an-hour-corrected.md)). Every hour of `hourly`, `rain_hourly` and `sky_hourly` is the hour that starts at its time: the precipitation, its probability, the gust, the UV index, the radiation and the weather code, which Open-Meteo gives for the hour that ends at their time ("Preceding hour" in the "Valid time" column of its docs), are read at the next time ([ADR 0080](decisions/0080-hourly-values-labelled-by-the-start-of-their-hour.md)). `code_hourly` (the weather code of each hour, 14 days) is read from the same request, so it has the grain of the others: measured on 2026-12-10 on the answer for Lorient, the clouds, the radiation and the rain are really hourly up to about +72 h, then 3-hourly up to +144 h, then 6-hourly (the rain spread in equal parts over the steps), and the weather code beyond +72 h has the same grain. | 15 minutes per cell (0.05 degree): the [docs](https://open-meteo.com/en/docs) say "Current conditions are based on 15-minutely weather model data", and list the model updates (GFS, HRRR, AROME every hour, ICON every 3 hours, IFS every 6 hours); they do not say how often `current` changes. The 4 x 15-minute rain of the frame is at most one TTL old. Which model blend to ask for (`best_match`, or the mean of several) was measured against observations: [ADR 0010](decisions/0010-forecast-model-blend.md). The hourly part of a full point (`compact=false`) is kept 6 hours per cell; past them, a part that cannot be read again gives no hours rather than an expired series, and a read of it that fails is not made again for a minute in its cell ([ADR 0094](decisions/0094-a-failing-hourly-part-is-kept-a-minute-and-no-point-gets-expired-hours.md)). |
| **Open-Meteo Marine** ([docs](https://open-meteo.com/en/docs/marine-weather-api)) | Waves, swell, ocean current and sea surface temperature at a GPS position (the temperature is a model value for a cell of about 8 km, not a measurement at the beach; it is the 9th variable of the request, so the weight stays 1.0). | 1 hour per cell (0.1 degree): the [docs](https://open-meteo.com/en/docs/marine-weather-api) list hourly (some 3-hourly) data from models updated every 6 to 24 hours. |
| **Open-Meteo Marine, MFWAM** (`models=meteofrance_wave`, [docs](https://open-meteo.com/en/docs/marine-weather-api)) and **Open-Meteo forecast**, for the surf spots | The hourly sea state, primary and secondary swell and wind waves of Météo-France's MFWAM model, 7 days; the hourly wind, gusts and direction (served after the first 72 hours, or when Météo-France's are missing) and the sunrise and sunset, 7 days (`open_meteo_surf`, see "Surf") | Per spot (a fixed point, no grid needed): the swell 3 hours (MFWAM is 3-hourly and updated every 12 hours, by the [docs](https://open-meteo.com/en/docs/marine-weather-api)), the wind 1 hour (the models are updated every hour at best). Always 7 days: the days asked are not in the key. |
| **Open-Meteo Flood API**, based on Copernicus GloFAS ([docs](https://open-meteo.com/en/docs/flood-api)) | Daily river discharge, ensemble mean and maximum. | 6 hours per cell (0.1 degree): the [docs](https://open-meteo.com/en/docs/flood-api) list the GloFAS forecast as updated daily. A cell the river network does not cover (Reykjavik, read on 2026-12-18: `200` and seven `null`s) is an answer, not a failure: it is kept the same 6 hours, `flood_risk` is `null` for it and no error is counted. |
| **Open-Meteo Air Quality**, based on Copernicus CAMS ([docs](https://open-meteo.com/en/docs/air-quality-api)) | European AQI, US AQI, PM2.5, PM10, UV, dust; inside CAMS Europe (`30°N–72°N`, `25°W–45°E`), 6 hourly pollens (`alder`, `birch`, `grass`, `mugwort`, `olive`, `ragweed` in grains/m³) over a 4-day forecast window (`1.2` weight in Europe, `1.0` outside). | 1 hour per cell (0.1 degree): the [docs](https://open-meteo.com/en/docs/air-quality-api) list hourly values (Europe, updated every 24 hours; 4-day forecast for pollens) and 3-hourly ones (global, updated every 12 hours). |
| **Météo-France PIAF**, through a vigie-meteo gateway (`GET /v1/rain-nowcast` of [vigie-meteo](https://github.com/Axellum/vigie-meteo); optional, `VIGIE_METEO_GATEWAY_URL`) | In a box around metropolitan France and Corsica: the 5-minute rain rates of the latest PIAF run at the point (snapped to the forecast grid). When the twelve 5-minute steps from the current 5-minute boundary on are all there, they replace Open-Meteo's rain of the next hour (`rain_nowcast`, `rain_next_60m`, the frame's `RAIN5M`); otherwise Open-Meteo's rain stays. An answer whose `source_model` is not `meteofrance-piaf` (the gateway fell back to a model) is refused. | 5 minutes per cell (0.05 degree): PIAF makes a run every 5 minutes, published 10 to 15 minutes after its time (read on the gateway on 2026-11-16). The gateway must read about 18 lead times for twelve of them to be ahead; an expired entry is still used when its slices cover the hour, never completed. The gateway reads one map of France per run, so a point costs no Météo-France request; at most 3,000 points every 5 minutes per instance (`app/collectors/budget.py`), shared with `GET /v1/rain/soon`, which reads the same cells for many places ([ADR 0063](decisions/0063-rain-soon-for-alerts.md)). |
| **Météo-France AROME and ARPEGE**, through a vigie-meteo gateway (`GET /v1/forecast?models=meteofrance_seamless` of [vigie-meteo](https://github.com/Axellum/vigie-meteo), Open-Meteo's format; optional, `VIGIE_METEO_GATEWAY_URL`) | In a box around metropolitan France and Corsica: the current conditions, the 15-minute rain and the first four days (weather code, minimum and maximum temperature, rain total, maximum wind, sunshine duration, snowfall), from AROME HD then ARPEGE Europe. The pressure and the weather code come from ARPEGE (AROME HD has neither); the models have no UV index, no rain probability and no freezing level. The rain probability, the later days, the hourly cloud cover, and for the hours of `compact=false` the freezing level, the UV index, the rain probability and, in France under 500 m, the temperatures from 48 hours ahead on, stay Open-Meteo's (ADR 0028, [ADR 0040](decisions/0040-point-hourly-weather-and-air-series.md), amended on 2026-12-18): its hourly part is read once for them, kept 6 hours per cell; past them, a part that cannot be read again gives nothing rather than an expired series ([ADR 0091](decisions/0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md)), and a read of it that fails is not made again for a minute in its cell ([ADR 0094](decisions/0094-a-failing-hourly-part-is-kept-a-minute-and-no-point-gets-expired-hours.md)). With `elevation` (`GET /v1/point`, or `at=lat,lon,elevation` of `GET /v1/points`), the gateway is asked at that altitude too; AROME-OM below is then left aside (its route takes no altitude) and Open-Meteo gives the weather of the overseas point. With `forecast_grid=0.01` on `GET /v1/point` (accepted on a `0.01` degree node in metropolitan France and Corsica only, never on a raw position; [ADR 0098](decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md)), the gateway is asked at that `0.01` degree node (~1.5 km AROME HD) while Open-Meteo's parts stay on the `0.05` degree grid. | 15 minutes for the current conditions, 1 hour for the days, per cell of the forecast grid (`0.05` degree by default; for explicit `forecast_grid=0.01` nodes in France, an isolated LRU cache capped at `VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES`, `1024` entries / 512 nodes by default). |
| **Météo-France PHEALTH**, daily UV index (`DPPaquetENVIRONNEMENT`, package `UVQ`; optional, a Météo-France key) | The maximum UV index of today and tomorrow on a 0.025-degree grid (real sky and clear sky), one GRIB2 file per run, a run every 3 hours. The UV index of the current hour is calculated by this API from the maximum of the day and the height of the Sun. | One list of the runs an hour, a file (1.9 MB) when the run is new. |
| **Météo-France radar mosaics** of metropolitan France and of the overseas areas (`DPRadar/v1`, mosaics `METROPOLE`, `ANTILLES`, `REUNION`, `NOUVELLE-CALEDONIE`, product `LAME_D_EAU`, 500 m, HDF5), through a vigie-meteo gateway (`GET /v1/radar/frames`, `/v1/radar/{area}/frames` and `/v1/radar/tiles/...` of [vigie-meteo](https://github.com/Axellum/vigie-meteo); optional, `VIGIE_METEO_GATEWAY_URL`; [ADR 0030](decisions/0030-radar-mosaic-of-france-as-tiles.md), [ADR 0037](decisions/0037-radar-mosaics-of-the-overseas-areas.md)) | The rain the radars measured over metropolitan France, one image every 5 minutes (the accumulation of the 5 minutes before its date), the last three hours kept by the gateway, drawn as intensity classes in 256 px Web Mercator tiles. Listed by `GET /v1/radar/{area}` (`france`, `antilles`, `reunion`, `new-caledonia`), relayed by `GET /v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png`; for a point in France or inside the grid of an overseas mosaic `rain_nowcast.radar_tile_url_template` points to the newest image of that area (it replaces RainViewer's there). No mosaic exists for Guyane, Mayotte, French Polynesia or Saint-Pierre-et-Miquelon. Not a forecast. | The gateway reads the date of the newest image then its file (2 MB) once per image, 2 requests per 5 minutes and per area (8 for the four) of the 850 per 5 minutes of the portal; this API asks the gateway for the list every 2 minutes and for each tile it does not hold, and keeps 600 tiles. Licence Ouverte 2.0 (dataset 'Package Radar' of data.gouv.fr). |
| **EUMETNET OPERA composite of the radars of Europe** and **ECCC's North American radar mosaic** (radars of Canada and the United States), through a vigie-meteo gateway (`GET /v1/radar/europe/frames`, `/v1/radar/north-america/frames` and their tiles; optional, `VIGIE_METEO_GATEWAY_URL`; [ADR 0068](decisions/0068-radar-outside-france.md)) | The gateway reads OPERA's composite of the maximum reflectivity (1 km, every 5 minutes, through MeteoGate's Open Radar Data API, without a key) and turns it into rain classes (Marshall-Palmer, nothing under 15 dBZ); the `europe` mosaic it serves joins that with Météo-France's rain rate (where its radars measure well; OPERA is lowered by one class elsewhere, [ADR 0088](decisions/0088-one-merged-radar-mosaic-over-europe.md)); it reads ECCC's mosaic (GeoMet `RADAR_1KM_RRAI`, every 6 minutes) back into rain classes from the colours of its images; both are drawn in the classes and colours of Météo-France's mosaic, the last hour kept. Listed by `GET /v1/radar/{area}` (`europe`, `north-america`), relayed by `GET /v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png`; outside France and the overseas grids, a point of these grids gets that radar in `rain_nowcast.radar_tile_url_template`. Not a forecast. | The gateway asks OPERA one or two times every 5 minutes (2.2 MB a file, about 650 MB a day; 200 requests an hour without a key) and GeoMet two times every 6 minutes; this API asks the gateway for each list every 2 minutes, as for Météo-France's. CC BY 4.0 (OPERA), ECCC Data Server End-use Licence. |
| **Météo-France AROME-PI**, through a vigie-meteo gateway (`GET /v1/shortterm` of [vigie-meteo](https://github.com/Axellum/vigie-meteo), source of `meteofrance_shortterm`; optional, `VIGIE_METEO_GATEWAY_URL`; [ADR 0031](decisions/0031-short-term-hazards-from-arome-pi.md)) | In a box around metropolitan France and Corsica: the strongest gust, the hail diagnostic, the lowest visibility, the type of precipitation (each the worst of a block of about 4 x 3 km) and the amount of precipitation (the mean of that block) of each 15 minutes of the next hours (up to 6); `short_term` of `GET /v1/point` adds levels (gusts 60 and 90 km/h and visibility under 1,000 and 200 m are ours, hail 8 and 16 kg/m2 are Météo-France's) and the first moment each is reached. A model forecast, not an official warning, never part of `local_alert_level`. An answer whose `source_model` is not `meteofrance-arome-pi` or with an impossible value is refused. | 5 minutes per cell (0.05 degree); the model makes a run every hour, complete about 20 minutes after its hour. The gateway reads one map of France per product and step (120 requests an hour, spaced out, out of the 50 a minute of the portal), so a point costs no Météo-France request; at most 3,000 points every 5 minutes per instance (`app/collectors/budget.py`), shared with `GET /v1/gusts-hail/soon`, which reads the same cells for many places ([ADR 0075](decisions/0075-gusts-and-hail-soon-for-alerts.md)). |
| **Météo-France AROME-OM** (AROME Outre-mer), through a vigie-meteo gateway (`GET /v1/overseas` of [vigie-meteo](https://github.com/Axellum/vigie-meteo), source of `meteofrance_overseas`; optional, `VIGIE_METEO_GATEWAY_URL`; [ADR 0033](decisions/0033-weather-of-the-overseas-territories-from-arome-om.md)) | In windows around Guadeloupe, Martinique, Saint-Martin, Saint-Barthélemy, French Guiana, La Réunion, Mayotte, New Caledonia, the Society, western Tuamotu and Austral islands: the temperature, humidity, wind, gusts, pressure, cloud cover and rain of each hour to +48 hours (two runs stitched), at the nearest node of 0.025 degree. The gateway gives the rain and the gust of the hour that ends at a step: the hour of `hourly` that starts there takes them from the next step ([ADR 0080](decisions/0080-hourly-values-labelled-by-the-start-of-their-hour.md)). `GET /v1/point` takes the current conditions and the complete local days from it; the rain probability, the UV maximum, the later days and the hourly cloud cover stay Open-Meteo's, and the weather code is worked out by Vigie from the rain and the cloud cover. For a full point (`compact=false`) Open-Meteo's hourly part (the one read in France, kept 6 hours per cell while it answers, and not asked again for a minute in its cell after a read that fails, [ADR 0094](decisions/0094-a-failing-hourly-part-is-kept-a-minute-and-no-point-gets-expired-hours.md); past its 6 hours a part that cannot be read again gives nothing, [ADR 0091](decisions/0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md)) gives the UV index and the rain probability of each hour, the pressure of the 24 hours before the current one (the model has no hour before it) and the 3-hourly hours up to the 7th day (`medium_hourly`, for `device_type=web` and for `GET /v1/points` with `medium_range` only, from the first 3-hourly step after +72 hours from when the part was read); the other fields of an hour that the model lacks (apparent temperature, dew point, clouds by level, radiation, day or night) stay unknown, and so does the current apparent temperature. With `elevation` (`GET /v1/point`, or `at=lat,lon,elevation` of `GET /v1/points`) the point is Open-Meteo's and none of this applies. An answer whose `source_model` is not `meteofrance-arome-om` or with an impossible value is refused. | 15 minutes per cell (0.05 degree); the model makes a run every 6 hours, complete about 8 hours after its hour. The gateway reads 245 files per run (spaced out, out of the 50 requests a minute of the portal), so a point costs no Météo-France request; at most 3,000 points every 5 minutes per instance (`app/collectors/budget.py`). |
| **Météo-France PE-AROME and PE-ARPEGE** ensembles, through a vigie-meteo gateway (`GET /v1/probabilities` of [vigie-meteo](https://github.com/Axellum/vigie-meteo), source of `meteofrance_ensemble`; optional, `VIGIE_METEO_GATEWAY_URL`; [ADR 0032](decisions/0032-ensemble-probabilities-from-meteo-france.md)) | In a box around metropolitan France and Corsica: from PE-AROME (35 members, 2.5 km), ready-made probabilities in windows of three hours up to 51 hours (rain of 1 and 5 mm, snow of 1 mm, a gust over 30 and 50 knots, hail over 8 kg/m2, a reflectivity over 40 dBZ), the value of the block of about 5 km around the point; from PE-ARPEGE (35 members, 10 km, one service per member), the share of the members whose 24-hour rain reaches 1, 5, 10 and 20 mm, up to 96 hours. `probabilities` of `GET /v1/point` adds `rain_peak_next_24h` (the largest three-hour probability of the next day, not the probability of rain at some time of the day). A model forecast, not an official warning, never part of `local_alert_level`; `daily[].rain_probability_pct` stays Open-Meteo's and is not merged. An answer whose `source_model` is not the expected one or with a value out of 0..100 is refused. | 10 minutes per cell (0.05 degree); a run every 6 hours of each model. The gateway reads one map per product, step and (for PE-ARPEGE) member (119 + 140 requests per run, spaced out, out of the 50 a minute of the portal), so a point costs no Météo-France request; at most 3,000 points every 5 minutes per instance (`app/collectors/budget.py`). |
| **Météo-France AROME, lightning forecast** (`arome/1.0` WCS on `public-api.meteofrance.fr`, coverage `LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___<run>_PT1H`, source of `meteofrance_lightning`; optional, `VIGIE_METEOFRANCE_API_KEY`, off with `VIGIE_STORMS=0`; [ADR 0055](decisions/0055-lightning-forecast-from-arome.md)) | In the domain of AROME (37.5 to 55.4 N, 12 W to 16 E): the lightning strike density the model forecasts for each hour of the next 48 (per km2, cumulated over the hour). The grid of France is read whole, one file per hour (a GRIB2 of about 1.5 MB), and kept as the largest value of each block of 0.1 degree; `storms` of `GET /v1/point` gives, per 100 km2, the largest value of the block of the point and its eight neighbours (about 30 km), a level of ours (`possible` from 0.1, `likely` from 1, `strong` from 5) and the stormy hours of the next 24. A model forecast, not a lightning measure and not an official warning, never part of `local_alert_level`; outside the domain or before a first run is read, `storms` is null. A file whose parameter, accumulation or grid is not the expected one is refused. | 30 minutes for the grids; a run every 3 hours, published 2 h 30 to 4 hours after its hour (read on 2026-11-29). A new run costs one request per hour of the next 48 (2 seconds apart, about 50 per run and 400 a day, of the 50 a minute of the portal, shared with the rain and wind maps); the hours already read are kept, and a point costs no request. Nothing is asked until a point in France is. |
| **Météo-France daily climatological data** (`DPClim/v1`), through a vigie-meteo gateway (`GET /v1/station-daily` of [vigie-meteo](https://github.com/Axellum/vigie-meteo), source of `meteofrance_station_daily`; optional, `VIGIE_METEO_GATEWAY_URL`; [ADR 0034](decisions/0034-recent-days-of-a-station-from-meteo-france-dpclim.md)) | The daily measures of a station for the last days (minimum, maximum and mean temperature, rain, mean wind, highest gust): `GET /v1/climate/recent` takes the nearest station of the climate sheets that still measures (then the next two when it has none) and gives its days with the mean of the month. Yesterday is published from 11:30 UTC; a measure marked doubtful (quality code 2) is left out and named. An answer whose `source_model` is not `meteofrance-dpclim`, for another station or with an impossible value is refused. | The API is asynchronous (an order, then a CSV file); the gateway makes one order (three to four requests of the 50 a minute of the portal) per station and per day at most, spread out, and keeps 14 days per station; this API caches a station one hour and holds a ceiling of 3,000 asks every 5 minutes (`app/collectors/budget.py`). Licence Ouverte 2.0 (licence document of the API). |
| **Météo-France Météo des forêts** (`DPMeteoForets/v1`), through a vigie-meteo gateway (`GET /v1/forests` of [vigie-meteo](https://github.com/Axellum/vigie-meteo), source of `meteofrance_forests`; optional, `VIGIE_METEO_GATEWAY_URL`; [ADR 0035](decisions/0035-forest-fire-danger-from-meteo-france-meteo-des-forets.md)) | The forest fire danger of each metropolitan department in four levels (low, moderate, high, very high) for the two days after the publication: `GET /v1/forest-fire` finds the department of a position offline and gives its levels. Seasonal, June to September: out of season `status` is `out_of_season`, no error. A danger for the department, not a warning and not a fire detected. Format read on the 2024 sample of data.gouv.fr (not on today's file). | The gateway asks for one file every 30 minutes in season, every 6 hours out of it; this API caches a department ten minutes (when the gateway fails, the last answer is served for 24 hours at most, with `stale` and `fetched_age_s`) and holds a ceiling of 3,000 asks every 5 minutes. Licence Ouverte 2.0 (licence document of the API). |
| **Météo-France daily climatology of the posts** (`meteofrance_snow_posts`, one CSV file a department on the same storage, `.../synchro_ftp/BASE/QUOT/Q_<department>_latest-<year-1>-<year>_autres-parametres.csv.gz`; [ADR 0132](decisions/0132-snow-model-stopped-readings-of-the-posts.md)) | The depth of snow on the ground at 06:00 UTC at each post. `GET /v1/snow/depth` gives the near ones when the snow model is more than 14 days old. | 14 files (about 4.5 MB in all), asked every 3 hours with `If-None-Match`, only while the model has stopped and a client asks. No quota is published. Licence Ouverte 2.0 (page of the dataset). |
| **Météo-France snow model of the massifs** and **snow stations** (two yearly CSV files of data.gouv.fr on Météo-France's storage, `meteofrance.s3.sbg.io.cloud.ovh.net/data/REF_CC/NIVO/donnees_nivologiques_<year>.csv.gz` and `.../OBS/NIVOSE/nivo_<year>.csv.gz`; sources of `meteofrance_snow_model` and `meteofrance_nivo`; [ADR 0053](decisions/0053-snow-on-the-ground-of-the-massifs.md)) | The total depth of snow of the newest day, per massif and per altitude every 300 m, on flat ground and on slopes of 20 and 40 degrees facing each of the eight aspects; the newest depth and fresh snow of every snow station. `GET /v1/snow/depth` finds the massif of a position with the shapes of the avalanche bulletins and gives the top, the levels between and the base, and the nearest station that measured; the slopes only with `by_aspect=true`, at the model's own levels. | The files are rewritten once a day (the model at about 03:35 UTC, the stations at about 06:30 UTC, their `Last-Modified` read on 2026-11-29): the model is asked every 3 hours and the stations every hour, both with `If-None-Match` (a 304 when nothing changed), only when a client asks. No quota is published. Licence Ouverte 2.0 (pages of the datasets). |
| **Géorisques** API v1 (`www.georisques.gouv.fr/api/v1/`: `resultats_rapport_risque`, `rga`, `radon`, `zonage_sismique`, `installations_classees`; source of `georisques`; [ADR 0057](decisions/0057-known-risks-and-water-levels-of-a-place.md)) | The report of the risks of a position (12 natural, 6 technological, a status for the commune and at the address), the exposure to the clays, the radon class and the seismic zone of the commune, the classified installations within 5 km and their Seveso status. `GET /v1/risks/place`. The street address of the report is not kept. | Five requests for a place (six or seven where more than 1,000 installations), sent one after the other, kept **a week** per place and served from the copy when Géorisques fails; only when a client asks. Géorisques is given the position to 0.01° (about 1 km), to 0.0001° (about 10 m) only when a client asks for the status at the address (`precision=address`, [ADR 0102](decisions/0102-what-leaves-or-stays-kept-to-a-kilometre.md)). Where that node is at sea (a town of the coast), the eight nodes around it are asked in a fixed order, up to the first that has a report. The answers carry `Cache-Control: no-store` and no validator. 1,000 requests a minute per address are published (data.gouv.fr). The v2 asks for a token and has no report: the v1 is read. |
| **ASNR notices of incidents** (RSS 2.0 `reglementation-controle.asnr.fr/rss/avis-incidents-INB`, source of `asnr_nuclear_notices`; [ADR 0079](decisions/0079-nuclear-incident-notices-of-the-asnr.md)) | The notices of incidents in the French nuclear installations (50 items, the last seven months, 44 kB on 2026-12-01): the ASNR's title, text, date and link as given, in French. The feed has no category and no position: the site a notice names (29 sites of `app/data/nuclear-sites.json`: EDF's open data for the 18 sites of the reactors in operation, Wikidata for the others) and the INES level its text states are Vigie's reading of the words (`derived`), `null` when the text does not say. `GET /v1/nuclear/notices`. **Not a hazard, not a vigilance, never an alert.** | One request with `If-Modified-Since` (the answer has `Last-Modified`, no `ETag`) every **10 minutes** at most, the `s-maxage` the server says (`cache-control: public, s-maxage=600`; kept between 10 minutes and an hour), only when a client asks. A 304 keeps the notices. No quota is published; at most 144 requests a day. Licence Ouverte 2.0. |
| **Hub'Eau** hydrometry v2 and piezometry v1 (`hubeau.eaufrance.fr/api/v2/hydrometrie/` and `/api/v1/niveaux_nappes/`; sources of `hubeau_hydrometry` and `hubeau_piezometry`; [ADR 0057](decisions/0057-known-risks-and-water-levels-of-a-place.md)) | The river stations in service within 20 km, the newest height and flow of all of them, the 48 hours and the monthly mean flows of the nearest one that measures a flow; the nearest groundwater well that measured in the last 60 days, its daily levels since it opened and its newest hourly levels. `GET /v1/water/levels`. | Stations and wells once a day, the readings of a place every 10 minutes (one request for all its stations), the 48 hours of the main one every 15 minutes, its monthly means once a week, the daily levels of a well once a day (about 63 kB compressed for 45 years) and its hourly levels once an hour; only when a client asks. No quota published; answers of 3 to 10 s. |
| **Atmo France pollen index** (open WFS `data.atmo-france.org/geoserver/ind_pol/ows`, layer `ind_pol:ind_national_pol`, source of `atmo_pollen`) and **Météo-France SIM2** (`meteofrance.s3.sbg.io.cloud.ovh.net/data/REF_CC/SIM/QUOT_SIM2_latest.csv.gz`, source of `meteofrance_sim`; [ADR 0058](decisions/0058-pollen-index-and-soil-moisture.md)) | The pollen index (levels 1 to 6 of six taxa) of every commune of metropolitan France and Corsica from today; the soil wetness index and its standardized index over 10 days of the 9,892 cells of 8 km, the last 60 days. `GET /v1/pollen-index` gives the nearest commune of the department of a position, `GET /v1/soil-moisture` the nearest cell. | The pollen file of the whole country is asked once an hour without the shapes (about 1 MB compressed); the SIM2 file (about 20 MB, rewritten once a day with the day before) every 3 hours with `If-None-Match`; both only when a client asks. No quota is published. ODbL for the pollen index (Atmo's terms), Licence Ouverte 2.0 for SIM2. |
| **Madininair sargassum bulletin** (`api-madininair.fr/api/mesures_sargasses/bulletin/public?date_jour=`, source of `madininair_sargassum`; [ADR 0060](decisions/0060-gases-of-the-stranded-sargassum-in-martinique.md)) | The mean H2S and NH3 of the 24 hours of each site of the sargassum network of Martinique, with Madininair's level and the share of the time the sensor worked. `GET /v1/sargassum/gases`, the sites nearest a position first (by the centre of their commune: the API gives no position for the sites). | One bulletin a day, published at noon in Martinique: asked at most every 30 minutes, only when a client asks; before noon the day answers an empty list and the day before is read (two requests). About 7.5 kB. No quota published; the answers carry no validator. Licence Ouverte 2.0 (Madininair's terms of use of its API). |
| **Weather of the towns**, the gateway above (`models=meteofrance_seamless`) in the box of metropolitan France and Corsica and the self-hosted Open-Meteo (`VIGIE_OPEN_METEO_FORECAST_URL`, never the public API) elsewhere (source of `towns_weather`, `GET /v1/towns/weather`; [ADR 0052](decisions/0052-weather-of-the-towns.md), [ADR 0089](decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md), [contract](towns-weather.md)) | The conditions now (`current`: temperature, weather code, day or night, wind, its direction, gust), the hourly rain of the hour in progress and the sum of the rain of the three hours from its start (`rain_3h_mm`; four hourly steps asked, `forecast_hours=4`) of the 7,686 rows of `app/data/towns.json.gz` (3,832 towns, then the 251 ski areas and 3,603 beaches of France), at the node of the forecast grid (0.05 degree) each falls in (served as `grid_lat` and `grid_lon`): 4,875 nodes, 50 requests of 100 places (26 to the gateway, 24 to the self-hosted Open-Meteo), 2 at a time ([ADR 0090](decisions/0090-towns-list-with-the-places-of-the-base-map.md) and its amendment: 1,667 of the towns are places of the base map; [ADR 0095](decisions/0095-beaches-and-ski-areas-of-france-in-the-towns-list.md): the beaches and ski areas, read like the towns). | Two reads an hour for the whole list, at 7 and 47 minutes past the hour (scheduler on; ADR 0089, third change), or when an answer more than 30 minutes old is asked for; nothing when nobody asked for it within the last day (before a restart included: who asked is written with the readings and read back, ADR 0093). That is **100 requests an hour (52 to the gateway, 48 to the self-hosted Open-Meteo; 9,750 places), 2,400 a day (1,248 and 1,152), and none to the public API**, since the list holds the beaches and ski areas of France (50 requests a read, ADR 0095, 2026-12-19); 72 an hour (1,728 a day) with the towns alone (36 requests a read, ADR 0090, amendment of 2026-12-18); 50 an hour with the list before (25 requests a read, counted as 24 until then), 96 an hour (2,304 a day) when the list was read every 15 minutes, on 2026-12-18, 80 before ADR 0090 and 20 an hour before that day; a read of the list before took 70 to 105 s measured on the public server (105 s on 2026-12-18 at 15:23 UTC), then 21 s and 1 s (16:47 and 17:07 UTC); with 36, 84 to 394 s on 2026-12-18 (394 s after a restart) and 208 s on 2026-12-19 at 08:07 UTC (`last_refresh_s` of `GET /v1/health`), most of it the self-hosted Open-Meteo reading its disk; with 50 it is not measured yet. The ceiling of our own is 170 an hour (held to 90 %: 153), raised from 135 by ADR 0095 so that the two reads and one more of 50 requests (150) fit in it: its hour slides, and a slow read at 7 past, the read at 47 past and a quick read at 7 past the next hour can fall in one hour (ADR 0090 had raised it from 120 to 135). The rain of a town moves at the whole hour and when a model has a new run, not with the quarters of Open-Meteo's `current` (`interval: 900`), whose temperature and wind are worked out between two hours: the read at 7 past takes the new hour, the read at 47 past the run of Météo-France's AROME of the hour, which reaches the gateway's instance 33 to 43 minutes after its hour. A batch that fails keeps its towns' previous reading through one missed read; a reading more than an hour older than the read that made the answer is served `null` until the town is read again (ADR 0093). |
| **Fresh snow of the ski areas**, the gateway above (`models=meteofrance_seamless`) in the box of metropolitan France and Corsica and the self-hosted Open-Meteo (`VIGIE_OPEN_METEO_FORECAST_URL`, never the public API) elsewhere (two sources, each with its circuit breaker: `meteofrance_ski_snowfall` for the gateway, a French source, and `ski_snowfall` for the self-hosted Open-Meteo; `GET /v1/ski/snowfall`; [ADR 0074](decisions/0074-fresh-snow-of-the-ski-areas.md)) | The hourly `snowfall` (cm) of the next 48 hours of the ski areas of `GET /v1/ski/areas` (the 260 of France in `app/data/ski-areas.json.gz`, the 2,079 of sixteen other countries in `app/data/ski-areas-abroad.json.gz`, [ADR 0067](decisions/0067-beaches-and-ski-areas-outside-france.md)), each at its top (`elevation=`), at the node of the forecast grid (0.05 degree) it falls in: 25 requests of 100 places at most (9 to the gateway, whose box takes in the Alps of Switzerland and Italy and the Pyrenees of Spain and Andorra, 16 to the self-hosted Open-Meteo; counted on the files of 2026-12-01), 2 at a time to each. | One read an hour for the whole list, when an answer more than an hour old is asked for (no scheduler task); nothing when nobody asks. A batch that fails keeps its areas' previous reading; when every batch of one source fails, its own circuit breaker counts the failure, the other source is read all the same. |
| **MET Norway Locationforecast 2.0**, compact ([terms of service](https://api.met.no/doc/TermsOfService), [licence](https://api.met.no/doc/License)) | **Fallback** when Open-Meteo fails or its call budget is used up: current conditions and hourly series. It has no gust, no apparent temperature, no UV and no 15-minute nowcast: those stay unknown. | Until the `Expires` of each answer (the terms: "don't repeat requests until the time indicated in the `Expires` response header"); 300 s only if an answer has none (**not verified**). |
| **RainViewer**, `weather-maps.json` ([documentation](https://www.rainviewer.com/api/weather-maps-api.html), [changes of 2026](https://rainviewer.com/api/transition-faq.html)) | Latest observed radar frame timestamp and the tile URL template, sent in `/v1/point` only (past frames only; not used by the embedded frame). The API never downloads tiles. Not asked at all when `VIGIE_ENABLE_RAINVIEWER=0` (its free API is for personal use: see [`SOURCES.md`](../SOURCES.md)). | 10 minutes: the [documentation](https://www.rainviewer.com/api/weather-maps-api.html) says the file holds the past 2 hours of radar data with 10-minute intervals. |

The cells of the 600 most populous towns of the list above are also read ahead for `GET /v1/points`, from the self-hosted Open-Meteo and the gateway only, never from the public API or MET Norway ([ADR 0087](decisions/0087-points-of-the-main-towns-read-ahead.md)): one pass every 14 minutes, whoever asked (since 2026-12-20: the entries it reads are held in the caches only while passes read them), on an instance that has its own Open-Meteo. A pass reads again what has expired (the "now" part every 15 minutes, the daily part every hour, the hourly part every 6 hours): about 600 requests of the "now" part per pass, and about 3,300 requests an hour in all with the other two parts (600 cells x 4.3 passes of the "now" part, 600 of the daily part, about 100 of the hourly part), all to our own instance, none in the public quota.

## Fog measured by a near station

`measured_fog` of `GET /v1/point` ([ADR 0123](decisions/0123-fog-measured-by-a-near-station.md); `app/services/measured_fog.py`) reads the
visibility (`vv`) of Météo-France's 6-minute package, the one the wind of the stations comes from, read at most once every
6 minutes for all. About 157 of its
1,830 stations give it, never under 100 m. The nearest usable one is kept: 20 km at most, 50 m of altitude at most from the place,
30 minutes old at most, air humid enough for fog, a value that is not frozen. It is a measure at the station, not a forecast.

## Wind measured by the ground stations of other countries

`GET /v1/stations/wind` lists, beside Météo-France's 6-minute stations, the wind measured by the networks of other countries'
national services ([ADR 0065](decisions/0065-wind-measured-by-other-countries-stations.md)). Each network is read once each time
it publishes, for every station at once, and only when someone asks the route; `VIGIE_STATION_NETWORKS` chooses them (all by
default).

| Network (id) | What is read | Cache | Requests a day |
| --- | --- | --- | --- |
| **MeteoSwiss SwissMetNet** (`meteoswiss_smn`) | `VQHA80.csv`: the latest 10-minute values of every station (`fu3010z0` mean wind, `fu3010z1` gust peak, `dkl010z0` direction, in km/h and degrees; temperature, humidity, QFF), the file the [documentation](https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations) names as "one file with all stations", updated every 10 minutes; the names, altitudes and positions from `ogd-smn_meta_stations.csv` | The file until the next `xx:x9:30` (the documentation: "we recommend scheduling the query to run starting at minute xx:x9"), at least a minute; the list a day | 144 + 1 (`tests/test_meteoswiss_smn.py` replays a day of the site asking every 3 minutes) |
| **DWD station reports** (`dwd_stations`) | The GeoJSON reports of `weather/weather_reports/synoptic/germany/geojson/` on `opendata.dwd.de`: a file every few minutes with the reports received since the last one; each report gives the station's position, name and anemometer height, and the 10-minute mean wind (`windSpeed` under a `timePeriod` of -10), its direction and the gust of the same 10 minutes, in m/s. The reports arrive 10 to 35 minutes after the measure. The Climate Data Center's 10-minute files are not read: one ZIP per station, republished every 25 to 30 minutes, about 13,000 requests a day | The listing 10 minutes; each file is read once (the files of the last 75 minutes at the first look), the newest report of each station kept 2 hours | About 345: 144 listings and each new file once (201 files, 51 MB, on 2026-11-29; `tests/test_dwd_stations.py` replays a day) |
| **GeoSphere Austria TAWES** (`geosphere_tawes`) | `/v1/station/current/tawes-v1-10min` of GeoSphere's Data Hub API: the latest values of every active station in one request (`FF` 10-minute mean wind, `FFX` its peak, `DD` direction, in m/s and degrees; each station at its own latest time); `/metadata` for the name, position, altitude and state of each station | The values 10 minutes; the list a day | At most 145: the values every 10 minutes and the list once (`tests/test_geosphere_stations.py` replays a day; the API allows 240 an hour) |
| **DMI metObs** (`dmi_stations`) | `/v2/metObs/collections/observation/items?period=latest-10-minutes` of `opendataapi.dmi.dk`, once for each of `wind_speed` (10-minute mean at 10 m), `wind_max` (the highest 3-second mean of the 10 minutes) and `wind_dir` (0 is calm), in m/s and degrees; `station/items?status=Active&datetime=<now>` for the name, position, station height and anemometer height. Denmark, Greenland and the Faroe Islands. The observations of `xx:x0` are in the API about 20 seconds later (2026-11-30) | The observations until the next `xx:x1`; the list a day | About 433: three every 10 minutes and the list once (`tests/test_dmi_stations.py` replays a day) |
| **FMI open data WFS** (`fmi_stations`) | The stored query `fmi::observations::weather::multipointcoverage` of `opendata.fmi.fi/wfs` over Finland and the Åland Islands (`bbox=19,59,32,71`), `ws_10min`, `wg_10min` (the 10-minute gust) and `wd_10min`, the last 20 minutes at a 10-minute step: one coverage with the name and position of every station; the latest time with a wind of each is kept. The altitude is not in the answer | 10 minutes | At most 144 (`tests/test_fmi_stations.py` replays a day; the service allows 20,000 a day) |
| **ECCC SWOB** (`eccc_swob`) | `api.weather.gc.ca/collections/swob-realtime/items` of the MSC GeoMet OGC API: the records of one instant, the last `xx:x0` at least 2 minutes old (`datetime=`), with only the properties read (`msc_id-value`, `stn_nam-value`, `date_tm-value`, `avg_wnd_spd_10m_pst10mts` and `max_wnd_spd_10m_pst10mts` with their unit, `avg_wnd_dir_10m_pst10mts`): 720 stations with a wind at 10:00 UTC, 355 at a later instant that was not `xx:00` (2026-11-30); a station that sent the same observation in its minute and hourly files is read once. The records of `xx:x0` are in the API within about a minute (2026-11-30) | Until the next instant is 2 minutes old | At most 144, about 475 KB each at `xx:00` (`tests/test_eccc_swob.py` replays a day; shared with `eccc_alerts` under the MSC usage policy) |
| **KNMI 10-minute observations** (`knmi_stations`) | The newest file of the dataset `10-minute-in-situ-meteorological-observations` of KNMI's Open Data API (`KMDS__OPER_P___10M_OBS_L2_<time>.nc`, NetCDF-4, about 156 KB, every station of the Netherlands, its North Sea platforms and the Caribbean Netherlands): `ff` (10-minute mean at 10 m), `gff` (its gust), `dd`, in m/s and degrees, with the name, position and elevation of each station. The API needs a key (`VIGIE_KNMI_API_KEY`); the file is downloaded from a signed address of KNMI's storage, without the key. The file of `xx:x0` is in the API about 3 minutes 40 seconds later (2026-11-30) | Until the next `xx:x4:30`; a file is downloaded once | About 432: the name of the newest file, its address and the file every 10 minutes (`tests/test_knmi_stations.py` replays a day; a registered key has 1,000 an hour) |

## Sea level measured by the tide gauges of other countries

`GET /v1/stations/sea-level` lists the latest water level measured by the tide gauges of other countries' national services, with
their own predicted tide when they publish one with their measures, and the surge (the level minus that prediction, calculated by Vigie)
([ADR 0072](decisions/0072-sea-level-measured-by-other-countries-gauges.md)). Each network is read once each time it publishes, for
every gauge at once, and only when someone asks the route; `VIGIE_SEA_LEVEL_NETWORKS` chooses them (all by default). The level is the
service's, against the reference it names (`datum`); only the unit is converted.

| Network (id) | What is read | Cache | Requests a day |
| --- | --- | --- | --- |
| **DMI oceanObs** (`dmi_sea_level`) | `/v2/oceanObs/collections/observation/items` of `opendataapi.dmi.dk` for `sealev_dvr` and for `sea_reg` (cm, every 10 minutes, the last 30 minutes: about 40 KB and 120 KB), `sealev_dvr` first and `sea_reg` for the gauges of DMI and the Coastal Authority; `station/items?status=Active&datetime=<now>` for the name, position and owner. 106 gauges on 2026-11-30 (32 with `sealev_dvr`) | The values until the next `xx:x1` (the values of `xx:x0` were in the API less than a minute later, 2026-11-30); the list a day | About 289: two every 10 minutes and the list once (a fair use of 500 every 5 seconds) |
| **FMI open data WFS** (`fmi_sea_level`) | The stored query `fmi::observations::mareograph::instant::multipointcoverage` of `opendata.fmi.fi/wfs`, `WATLEV` (mm, the theoretical mean water), the last 30 minutes at a 10-minute step, with `endtime` (the query refuses a request without it): one coverage with the name and position of the 14 gauges; the latest time with a level of each is kept | 10 minutes | At most 144 (20,000 a day allowed, shared with `fmi_stations`) |
| **Kartverket water level API** (`kartverket_sea_level`) | `vannstand.kartverket.no/tideapi.php?tide_request=stationdata&datatype=all&refcode=msl&interval=10&tzone=0`, the last 40 minutes (about 25 KB): the observations (`flag="obs"`) and the tidal predictions (`flag="pre"`), in cm against mean sea level, of every permanent gauge, with its name and position; the latest observation of each is kept, with the prediction of the same time | 10 minutes (one value every 10 minutes; the newest was 4 to 12 minutes old when read on 2026-11-30) | At most 144 (no published quota; a ceiling of ours, 400) |
| **NOAA CO-OPS IOOS SOS** (`coops_sea_level`) | `opendap.co-ops.nos.noaa.gov/ioos-dif-sos/SOS`, `GetObservation` of `urn:ioos:network:NOAA.NOS.CO-OPS:WaterLevelActive`, `text/csv`, `VerticalDatum==urn:ioos:def:datum:noaa::MSL`, `Meters`, without `eventTime` (about 42 KB): the latest value of every active gauge, with its position; the names from `api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=waterlevels` (about 780 KB) | 6 minutes (one value every 6 minutes); the names a day | About 241 (no published quota; a ceiling of ours, 600) |

## Official weather warnings

The warnings of the national services, relayed by `GET /v1/vigilances` with their words untouched (the model
and its rules: [`architecture.md`](architecture.md)). Licence, credit and what is not verified: the section
"Official weather warnings" of [`SOURCES.md`](../SOURCES.md).

| Source | What is read | Cache (TTL) |
| --- | --- | --- |
| **MeteoAlarm Atom feeds** (EUMETNET), `feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-<country>` ([index of the 39 feeds](https://feeds.meteoalarm.org/)) | One feed per country, asked only for the countries that are needed (below). One entry is one warning for one area: level and type (in the title), times, identifier, message type, event, codes or polygon of the area, link to the CAP document. Entries that are tests or exercises, or have no identifier, are skipped. A feed is from about 1 KB (no warning) to 730 KB (France 146 KB with 34 departments warned, Switzerland 726 KB, on 2026-10-20), without compression. | 180 s. MeteoAlarm publishes **no update rhythm and no cache lifetime** for the feeds (they send `Cache-Control: max-age=0, private, must-revalidate`, no `ETag`, no `Last-Modified`, no `304`): **not verified**. The value comes from the terms of redistribution, which want the delay between the website and the redistributor to be under five minutes on average and ten at most: a 3-minute cache serves a warning at most 3 minutes old. |
| **MeteoAlarm CAP documents**, `feeds.meteoalarm.org/api/v1/warnings/feeds-<country>/<id>` | The words of the issuer: headline, description and instruction in each language (up to 8 for Germany), the name of the issuing service, the web page. One document holds all the areas of one message. | 6 hours: a document is never modified (an update is a new document, with a new address), so this only bounds the memory. A document the server does not have (HTTP 404: every Italian one on 2026-10-20) is remembered 15 minutes, then asked again. |
| **NOAA National Weather Service**, `api.weather.gov/alerts/active?status=actual&severity=Extreme,Severe` | **The answer of the hazards**, read a second way: the same alerts as warnings (CAP fields, UGC and SAME codes, polygon when there is one, the forecast office's headline, description and instruction). | 120 s, as the hazards. **No request of its own** (see below). |
| **NOAA U.S. Tsunami Warning Centers**, the messages the hazards already read | The tsunami messages in force as warnings: the CAP fields as given, the UGC codes of the domestic messages, the countries of the threat messages, no polygon. Listed by `country=US` or `CA`, or all together by `source=tsunami`; an NWS alert with the VTEC code of one of them is left out. | 60 s, as the hazards. **No request of its own.** |
| **DWD** (Deutscher Wetterdienst), `opendata.dwd.de/weather/alerts/cap/DISTRICT_DWD_STAT/Z_CAP_C_EDZW_LATEST_PVW_STATUS_PREMIUMDWD_DISTRICT_MUL.zip` ([open data help](https://www.dwd.de/DE/leistungen/opendata/hilfe.html): the CAP DWD profile 2.1.14, the product overview, the implementation notes) | One ZIP for all of Germany: the **status** (every warning in force at the last production) **by district** (the polygon of an area is the district, with its holes cut out), in the **multilingual** variant (one CAP document per warning, one `info` per language: German, English, French, Spanish, Arabic, Russian, Turkish, Polish). `LATEST` is a name that always points to the newest production. 8 to 16 KB on 2026-10-20 (4 documents, 7 areas), 80 KB at most over the three days of history read. A cancelled warning is no longer listed: cancellations and all-clears are only in the `DIFFERENCE` products, which are not read. Chosen over the `COMMUNEUNION` product (finer, smaller) because that one has no polygon for the sea areas. | 120 s. The DWD produces the status up to once a minute, and at least every ten minutes even if nothing changed (implementation notes); about every 10 minutes was observed on 2026-10-20. It sends no `Cache-Control` but `ETag` and `Last-Modified`, and answers `304` to `If-None-Match` and to `If-Modified-Since` (checked): a refresh that finds nothing new is a few hundred bytes. The delay for a redistributor is not published: **not verified**. |
| **ECCC** (Environment and Climate Change Canada), MSC GeoMet OGC API, `api.weather.gc.ca/collections/weather-alerts/items` ([docs](https://eccc-msc.github.io/open-data/msc-geomet/readme_en/)) | One request lists every alert in force in Canada (`limit=1000`; the next pages are asked only if a stormy day needs them, at most ten): colour, name, texts in English and French, times, province, polygon of the forecast area. 156 KB (31 KB with gzip) for 36 alerts on 2026-10-20. The Datamart CAP files are **not** read: see [`SOURCES.md`](../SOURCES.md). | 300 s. GeoMet sends no `Cache-Control`, no `ETag` and no `Last-Modified`, and ECCC documents no update rhythm for the list (the CAP files are posted as the alerts are issued): **not verified**. One request per refresh, a rate far under the usage policy's 86,400 a day. **Reachability, seen once:** from the author's PC on 2026-10-20 (12:50 to 13:20 UTC) about two connections in three to `api.weather.gc.ca` timed out (21 seconds, the system's limit) while the others were answered in 0.6 second with the whole list, so the answer is fast and the path is what is unreliable. The collector's 6-second timeout is kept: a failed look serves the last list, marked stale, and the next scheduler cycle asks again. It may not happen from another network. |
| **MetService** (New Zealand), `alerts.metservice.com/cap/rss` ([the system](https://about.metservice.com/about-severe-weather-warnings)) | The RSS feed, then the CAP document each item links to (each fetched once, forgotten when it leaves the feed; only addresses under `alerts.metservice.com` are fetched). The format is documented by the issuer ([user guide v1.2](https://www.metservice.com/files/documents/cap/MetService-CAP-Feed-User-Guide-v1.2.pdf)) but **the feed was empty on 2026-10-20: no real item has been seen** (see [`SOURCES.md`](../SOURCES.md), which also says where the licence stands). | 300 s: the feed sends `Cache-Control: max-age=300, must-revalidate` and a `Last-Modified` that answers `If-Modified-Since` with a `304` (checked). |
| **KNMI** (the Netherlands), the datasets `KNMI-public-weather-warnings` and `maritime-warnings` of the KNMI Data Platform, read through its Open Data API ([public weather warnings](https://dataplatform.knmi.nl/dataset/knmi-public-weather-warnings-1-0), [maritime warnings](https://dataplatform.knmi.nl/dataset/maritime-warnings-1-0), [fair use policy](https://developer.dataplatform.knmi.nl/fair-use)); only with a key (`VIGIE_KNMI_API_KEY`) | For each dataset, one request lists the newest JSON file (`maxKeys=1`, newest first); only when its name changed are two more sent: its temporary download address, then the file. Each file is a **full snapshot**. The public weather warnings: a set per phenomenon, a part per area and level, with a polygon, the Dutch and English texts, the impact and the instruction, published when a warning changes and at least once a day (05:30 UTC); only the parts of an `Actual`, `active` set of `warning_type` `warning` are served; the early indications of "potentially dangerous weather" are counted and said in the answer. The maritime warnings: the wind warnings (6 Beaufort and more) of the ten coastal districts (the waters up to 30 nautical miles offshore, the IJsselmeer and the Markermeer, each with a polygon and a Dutch and English description) and of five North Sea districts, published when a warning changes and once a day (about 08:30 UTC); the coastal ones are served (MeteoAlarm's Dutch feed carries them, the public weather warnings do not), the North Sea ones are counted and said. | 600 s: the fair use policy asks not to poll more often than a dataset changes (it points to the Notification Service, not used here); the public weather warnings changed at irregular times, 200 files from 2026-10-13 to 2026-11-30, at most 20 in a day, a median of 89 minutes between two; the maritime warnings, 12 files from 2026-11-29 00:19 to 2026-11-30 11:19 UTC. A file is never downloaded twice. |
| **SMHI** (Sweden), `opendata-download-warnings.smhi.se/ibww/api/version/1/warning.json` ([terms](https://www.smhi.se/data/oppna-data/information-om-oppna-data/villkor-for-anvandning)) | One JSON document of every impact-based warning and message in force: an area per level and place, each with a polygon in WGS 84, the Swedish and English texts under SMHI's titles, the times. Its lists of events, levels and titles are published beside it (`metadata/`). | 300 s, conditional: the server sends an `ETag` and a `Last-Modified` (a `304` when nothing changed, checked); the terms ask to cache as the headers say and not to download the same data again. |
| **GeoSphere Austria**, the Warn API at `warnungen.zamg.at/wsapp/api` ([specification](https://openapi.hub.geosphere.at/warnapi/v1/), [dataset](https://data.hub.geosphere.at/en/dataset/warnungen-v1)) | `getWarnstatus`: every warning in force, one GeoJSON feature per warning (its type, level, start and end, its municipalities merged into one MultiPolygon; 31 KB, 12 KB with gzip, for one warning over 1,164 municipalities on 2026-11-30). `getGewitterAuto`: the automated thunderstorm warnings, one point per municipality, no time and no text. `getWarningsForCoords`: the municipality at a point, its outline and the German or English words of the warnings there; asked once per language for each version of a warning (at a point inside it), and once for the municipality of each automated thunderstorm warning, 30 of these at most per refresh. The coordinates are in MGI / Austria Lambert (`EPSG:31287`, the specification) and are converted to WGS 84 by Vigie (`app/collectors/austria_lambert.py`, checked against PROJ). | 300 s: no `Cache-Control`, `ETag` or `Last-Modified` on a `GET` (checked); the dataset is updated "as needed" (the specification), at irregular times. The words of a version of a warning, and the outline of a municipality, are kept and not asked again. |
| **Vigicrues** (SCHAPI), `www.vigicrues.gouv.fr/services/InfoVigiCru.geojson` ([services v1.1](https://www.vigicrues.gouv.fr/services/v1.1)) | One request for all of France: 337 sections of rivers, a line each, with the colour (1 to 4) of the vigilance. Only the sections above green are returned (19 on 2026-10-20: 17 yellow, 2 orange). 2.2 MB, not compressed. No lighter endpoint carries the level: the others of the documentation give the referential, forecasts and observations. | A look at the publication image every 15 minutes (5 while a section is orange or red); the flow itself only when the image changed, at the latest after 12 hours. The [dataset](https://www.data.gouv.fr/datasets/troncons-de-cours-deau-vigicrues-simplifies-avec-niveau-de-vigilance-crues-2) says the flow follows the vigilance bulletins, twice a day (10 a.m. and 4 p.m.) outside floods and more often during them (the rhythm of the extra bulletins is **not verified**). The server sends `Cache-Control: max-age=120` but no `ETag` and no `Last-Modified`: **no conditional request** on the flow; measured on 2026-10-20 it is not compressed (`gzip, deflate, br` are ignored), a `Range` request is answered with the whole body and no filter is taken. Every read costs the 2.2 MB, so the reads are cut to the publications, using the validators of the national map image the same publication regenerates (`/ftp/img_france.png`, a `HEAD` of about 330 bytes; see [`SOURCES.md`](../SOURCES.md) for what is and is not verified). |

| **WMO Severe Weather Information Centre, registry of services** (`wmo_swic_registry`), `severeweather.wmo.int/v2/json/sources.json` ([the centre](https://severeweather.wmo.int)) | The list of the national services that publish CAP warnings: id, country, name, feed addresses. 140 records on 2026-10-20 (156 KB). Used to know which countries can be served, not as a filter (all are `operating` and `official`). | A day, with `If-Modified-Since`. The registry changed last on 2024-03-18. A snapshot is bundled; if the WMO does not answer it is asked again in an hour. |
| **The services of the registry** (`wmo_swic`), the feeds of `capAlertFeed` and the CAP document of each item | See "The services of the WMO registry" below. | 5 minutes at most per service, longer for a feed that cannot be asked conditionally. |

### Which feeds are asked

A feed is asked **only for a country that is needed**; 39 MeteoAlarm feeds exist, one request of a client never asks for them all. **One source answers for a country** (the reasons: [ADR 0003](decisions/0003-national-source-preferred-rivers-are-lines.md)):

| Country | Asked | Never asked |
| --- | --- | --- |
| Germany | DWD | MeteoAlarm's German feed, unless the DWD gave no answer (then it stands in, and the answer says so) |
| Canada | ECCC | |
| New Zealand | MetService | |
| Austria | GeoSphere Austria's warnings and automated thunderstorm warnings | MeteoAlarm's Austrian feed, unless GeoSphere gave no answer (then it stands in, and the answer says so) |
| France | MeteoAlarm, and Vigicrues | |
| the Netherlands, on an instance with a KNMI key (`VIGIE_KNMI_API_KEY`) | KNMI's public weather warnings and the maritime warnings of its coastal districts (both, or neither) | MeteoAlarm's Dutch feed, unless KNMI gave no answer (then it stands in, and the answer says so); without a key, MeteoAlarm answers |
| Sweden | SMHI's impact-based warnings | MeteoAlarm's Swedish feed, unless SMHI gave no answer (then it stands in, and the answer says so) |
| the other 29 MeteoAlarm countries | MeteoAlarm | |
| the United States | nothing of its own (the NWS answer of the hazards) | |
| Spain | AEMET's own feed, through the registry | MeteoAlarm's Spanish feed, unless AEMET gave no answer (then it stands in, and the answer says so) |
| Norway | MET Norway's and NVE's own feeds, through the registry ([ADR 0066](decisions/0066-national-warnings-before-meteoalarm.md)) | MeteoAlarm's Norwegian feed, unless neither answered |
| Finland | the FMI's own Atom feed (the registry names MeteoAlarm's copy) | MeteoAlarm's Finnish feed, unless the FMI gave no answer |
| Ireland | Met Éireann's own RSS (the registry names MeteoAlarm's copy) | MeteoAlarm's Irish feed, unless Met Éireann gave no answer |
| Croatia | the DHMZ's three CAP documents (today, tomorrow, the day after; the registry names MeteoAlarm's copy) | MeteoAlarm's Croatian feed, unless the DHMZ gave no answer |
| any other country with a verified service of the registry (Algeria, Argentina, Barbados, Jamaica, Mexico, the Philippines) | that service | |
| any other country with a service of the registry, `VIGIE_WMO_SOURCES=all` only | that service | |

- The country of a position is found **offline** (borders bundled in `app/data/`, see [`SOURCES.md`](../SOURCES.md)), without asking any service.
  Every country has a border, also the ones the instance reads nothing for: a position there is answered with the country and why nothing is read
  (`uncovered`, `note`; a stable `reason_code` and a sentence, from the table "Countries with no source" of [`SOURCES.md`](../SOURCES.md)), not with a bare "nothing".
- A request for a position asks the feed of its country (two near a border); a request by `country=` asks that one.
- The scheduler (`VIGIE_SCHEDULER=1`) keeps fresh, every 90 s cycle, the feeds of: the countries of the watched zones, of the positions that clients follow on the WebSocket, and of the 8 countries asked for in the last hour. A feed older than its 180 s is asked again at the next cycle, that is every 270 s: **320 requests a day** per feed.
- A CAP document is asked only for a warning that an answer returns, once, and at most 40 new ones per request (the strongest warnings first); the rest come with the next request. The scheduler asks for none until a warning changes for a followed position.

Measured by `tests/test_vigilance_sobriety.py` (simulated providers serving the feeds recorded on 2026-10-20; run it with `pytest -s`):

| Scenario | MeteoAlarm requests |
| --- | ---: |
| A day of the scheduler on the 5 default zones (Paris: France; Reykjavik: Iceland; Tokyo and Pointe-à-Pitre: no source; San Francisco: the NWS answer of the hazards) | **640** feed requests (320 France + 320 Iceland), 0 CAP documents |
| 500 clients on 50 positions of four countries asking every 30 minutes for 6 hours (6,000 answers) | **320** feed requests (80 for each of four countries in 6 hours, i.e. 320 a day each), 4 CAP documents |
| The simulated day of 1,000 clients of `tests/test_call_sobriety.py`, with the warnings on | **640** feed requests, and NOAA NWS still **705** (the same as without the warnings: the second reading of the answer costs no request) |

The national sources, measured the same way by `tests/test_national_sobriety.py` (the answers recorded on 2026-10-20, one simulated day, the scheduler's 90 s cycle):

| Scenario | Requests a day |
| --- | ---: |
| The 5 default zones: DWD, ECCC, MetService | **0** each (no zone in those countries) |
| The 5 default zones: Vigicrues (Paris is in France), one simulated day with the two publications of 07:55 and 13:55 UTC | **4 reads of the flow and 240 looks at the image** while a section is orange (a look every 6 minutes: 5 minutes of cache looked at every 90 s), **4 and 88** on a calm day (a look every 16.5 minutes); the reads are the start, the two publications and one safety read after 12 hours. The flow weighs 2,245,691 bytes, a look 330: **9.1 MB** and **9.0 MB** a day. Once started a day is **3 reads and 6.8 MB**. Before: 138 reads (310 MB) and 46 (103 MB), the flow being asked every 10.5 or 31.5 minutes |
| A zone, a followed point or a client in **Germany** | **480** to the DWD, 479 of them `304` without a body (the first answer is 16 KB), and **0** to MeteoAlarm for Germany (320 a day before this work) |
| A zone in **Canada** | **240** to GeoMet, 31 KB each with gzip (about 7.5 MB a day) |
| A zone in **New Zealand** | **240** to MetService, 239 of them `304` |
| A zone in the **Netherlands**, on an instance with a KNMI key | at most **288** listings, 144 of each dataset (one per 10-minute cache lifetime, `tests/test_knmi.py`), plus 2 requests per new file (at most 20 files of the public weather warnings in a day were seen), and **0** to MeteoAlarm for the Netherlands; out of a registered key's 1,000 requests an hour |
| A zone in **Sweden** | at most **288** to SMHI (one per 5-minute cache lifetime), conditional: 87 KB (15 KB with gzip) only when the document changed; **0** to MeteoAlarm for Sweden |
| A zone in **Austria** | at most **576** to GeoSphere (its two answers once per 5-minute cache lifetime; computed, `tests/test_geosphere.py` checks the rhythm over an hour), plus 2 per new version of a warning and 1 per new municipality of an automated thunderstorm warning (30 at most in one refresh), and **0** to MeteoAlarm for Austria; a ceiling of ours of 4,000 a day (`app/collectors/budget.py`) |
| The same, with 1,000 reads of the warnings spread over the day (one every 86 s), or 10,000 (one every 9 s) | DWD 520 / 667, ECCC 249 / 278, MetService 247 / 278, Vigicrues 249 / 282 (looks at an image of 330 bytes, the flow being read on its publications only): **never more than one request per cache lifetime** (720, 288, 288 and 288 a day), whatever the number of readers |

For the 5 default zones the new sources add the Vigicrues flow only; a client in Germany costs the DWD instead of the German MeteoAlarm feed.

**A river section is a line.** A position is matched to a section when it lies within `river_radius_km` of the line of the flow, and the distance is returned (`distance_km`). 5 km by default, 50 at most. The reasons for 5 km: the lines of the flow are simplified, the flood plain of a large river is several kilometres wide, and the vigilance is a heads-up, not a flood map of the position; the client sees the distance and can ask for less. The distance is worked out on a plane where longitudes are scaled by the cosine of the latitude (right at the scale of a few tens of kilometres).

**The duplicates.** Two rules keep the same event from being said twice:

1. *A national source is preferred to MeteoAlarm's copy of it* (Germany: DWD). MeteoAlarm's German feed is a copy of the DWD's warnings, in `EMMA_ID` codes with no polygon; the DWD gives the same warnings with their polygons and eight languages. MeteoAlarm is used for Germany only if the DWD gives no answer, and then flagged as a stand-in (`coverage[].note`); its copies are in the answer, not in the pushes.
2. *France: a MeteoAlarm "flooding" warning is left out when a Vigicrues section of the same answer crosses its département at the same level or higher.* MeteoAlarm's "Flooding" (type 12) is Météo-France's "inondation" colour per département, which the data of 2026-10-20 show to follow the Vigicrues colours: every département still warned had a section at the same level or higher. If no section is in the answer (none within the radius, or Vigicrues does not answer), or only a lower one, the département's warning stays. "Rain-flood" (type 13) is another vigilance and always stays. That MeteoAlarm derives its flooding colour from Vigicrues is **deduced** from the data, not read in a current document.

**The archive.** Every warning a source lists when the API reads it is archived (`GET /v1/vigilances/archive`, `app/services/vigilance_archive.py`). The archive reads what the sources already gave and the CAP documents the API already holds: it sends **no request** to any provider, and a MeteoAlarm warning whose document no answer asked for is archived without its words. `tests/test_vigilance_archive.py` plays a day of the scheduler on the five default zones with and without the archive: the same requests.

### The services of the WMO registry

The registry of the WMO's Severe Weather Information Centre lists the national services that publish CAP warnings (140 on
2026-10-20 in 135 countries). A country that has a source of its own keeps it (the rule of ADR 0003); a service of the registry
answers for a country that has none. The decisions and their evidence: [ADR 0006](decisions/0006-wmo-registry-services.md); the
terms of each service: [`SOURCES.md`](../SOURCES.md). **Which services an instance reads** is `VIGIE_WMO_SOURCES`:

| Setting | Services read | Countries (on 2026-10-20) |
| --- | --- | --- |
| `verified` (the default) | the 12 whose reuse terms were read and allow it | 11: Algeria, Argentina, Barbados, Jamaica, Mexico, the Philippines; and, instead of MeteoAlarm, Spain (AEMET), Norway (MET Norway, NVE), Finland (FMI), Ireland (Met Éireann), Croatia (DHMZ) since 2026-11-30 |
| `all` | the 95 that are not excluded and not shadowed by a collector | 94 |
| `off` | none | none |

Of the 140 records, 43 are for countries that already have a collector (the MeteoAlarm countries, the United States, Germany,
Canada, New Zealand), and 2 are never read (Hong Kong, China). Six of the 43 are read all the same, before MeteoAlarm
(`COUNTRY_OVERRIDES`: Spain, Norway's two, Finland, Ireland, Croatia); for the three whose record names MeteoAlarm's copy, the
service's own feed is read instead (`OWN_FEEDS`), and the WMO's copy is not asked. `GET /v1/vigilances/countries` lists what the
instance serves with its setting.

**How a service is read.**

1. Its feeds: the addresses of `capAlertFeed` (205 for the 140 services; 51 services have several, one per language). RSS or Atom;
   an item is read only if it is less than 14 days old, or the index says it is still in force. Links are followed only on the
   feed's own site (on an S3 bucket, on its own host), never to an IP address or `localhost`.
2. For a service on a national host, the WMO's own copy of its feed (`severeweather.wmo.int/v2/cap-alerts/<id>/rss.xml`), to add what
   the feed lacks. On 2026-10-20 only 1 of 260 such addresses answered (the 259 others: HTTP 404), so a miss is remembered for a
   day and three misses in a row pause the copy for an hour. A service whose feed is in the WMO's bucket is not asked twice.
3. The two are merged by CAP `sender` and `identifier`. An `Update` or a `Cancel` removes the alerts its `references` name
   (Argentina chains dozens). Each CAP document is read **once**, whichever feed lists it, and at most 60 new ones per read of a
   service (the rest at the next). The XML is parsed without a DTD or entity.
4. A CAP alert with status other than `Actual`, scope other than `Public`, urgency `Past` or certainty `Unlikely` is not a warning.
   The alerts of the same event in two languages under two identifiers (Russia, Kazakhstan) are one warning with two texts.

**Placing a warning.** A polygon (`lat,lon` pairs, with any white space) is used as it is; a circle is drawn as a 48-point
polygon (cut at the date line, none near a pole); codes only (the Philippines' SAME codes, India's district codes, Thailand's
ISO 3166-2) are kept as `geocodes` and the warning is **counted in `warnings_not_matchable`**, never placed. The identifier
and the geocodes are the issuer's, unchanged, in `/v1/vigilances.geojson` as in the JSON.

**The three derived fields** (in `derived`; a word in no table gives `null`):

| Field | From | Table |
| --- | --- | --- |
| `status` | `msgType` | `Alert` is `new`, `Update` is `update`, `Cancel` is `cancel` |
| `level` | a colour the issuer writes in its own parameter (`awareness_level`, `AEMET-Meteoalerta nivel`, `nivel`: exactly one colour word), else the CAP `severity` | green / verde, yellow / amarillo / amarilla, orange / naranja, red / rojo / roja give `GREEN`, `YELLOW`, `ORANGE`, `RED`. Severity: `Moderate` `YELLOW`, `Severe` `ORANGE`, `Extreme` `RED`; **`Minor` and `Unknown` give `null`** (the services do not agree on what a minor alert is: the DWD calls it yellow, the NWS green, the Philippines' signal 1 is "Minor") |
| `phenomenon` | the `event` words, every language of the alert (they must agree), accents and case ignored, a keyword matches the start of a word, the first rule in this order wins | `avalanche`; `wind` (tropical cyclone, hurricane, typhoon, tornado...); `coastal` (storm surge, tsunami, swell, high seas, marine...); `fire`; `flood`; `other` (sandstorm); `snow-ice`; `thunderstorm`; `cold`; `heat`; `fog`; `rain`; `wind` (wind, gale, gust); `other` (drought, dust). English, Spanish, Portuguese and French only; the full lists are `PHENOMENON_RULES` in `app/collectors/swic_cap.py`. An event in none, or in two languages that disagree, gives `null` |

The issuer's own words (`event`, `texts` in every language, `level_original`, `phenomenon_original`) are passed unchanged.

**Coverage.** Each service is its own line of `coverage[]`, with `source: swic` and its `source_id`: `ok`, `stale` (the last good answer
is served, marked), or `unavailable` (nothing was ever read; never read as "nothing in force"), with a note when only part of its
feeds answered, when its warnings came from the WMO's copy only, or when documents were left for the next read. A service
that is `unavailable` is silent for the push: it ends nothing. The MeteoAlarm copies of Spain, Norway, Finland, Ireland and Croatia appear only if every national service of the country is `unavailable`.

**The rhythm of a service**, and why:

| Rule | Value | Why |
| --- | --- | --- |
| Cache | 5 minutes (`SOURCE_TTL_S`); with the scheduler's 90 s cycle a service is asked every 6 minutes, **240 times a day** | Of 149 feeds asked for their headers on 2026-10-20, 17 sent a `Cache-Control` and 10 an `Expires`. The shortest lifetime announced was 60 s (Spain, Kuwait, Singapore, Thailand, Uruguay; Argentina 60 to 180 s): 5 minutes is five times that, and no feed asked for more. The others announced nothing, `no-store`, or a server default (Mexico: a year) |
| Conditional requests | `If-None-Match` / `If-Modified-Since` when the last answer gave a validator | 138 of the 150 feeds that answered on 2026-10-20 gave one. A `304` weighs a few hundred bytes (Algeria and Spain: 237 of 240) |
| A feed with no validator | 5 minutes per 64 KiB (rounded up) of what it weighs on the wire, 30 minutes at most | It is downloaded whole each time: Trinidad and Tobago's feed is 641 KB of XML (67 KB sent), so every 10 minutes |
| Size caps | an index 2 MB and 1,500 items, a CAP document 1 MB; an error page is not read | China's feed (never read) lists 1,000 items, 1 MB, and each document weighs 89 KiB |
| A service that fails | the third failure in a row waits 60 s, then twice as long up to an hour; an HTTP 4xx waits an hour | One bad feed must not close the others: every service has its own circuit |
| The set | a ceiling of 50,000 requests a day (`wmo_swic`, ours: no service publishes one) | So that a loop cannot hammer a hundred servers; the real use is far below it |

**What it costs** (`tests/test_swic_sobriety.py`, run it with `pytest -s`: a simulated day of the scheduler against the registry
and the feeds as measured on 2026-10-20, `tests/fixtures/swic/profile.json`; nothing touches the network). One followed point in
each country, the worst case a personal instance can ask of this part; the number of clients adds nothing:

| Scenario | Requests a day | Bytes a day |
| --- | ---: | ---: |
| `VIGIE_WMO_SOURCES=verified` (the default): 7 services in 7 countries | **2,010** (feeds 1,680, documents 322, the WMO's copy 7, registry 1) | **10.6 MB** (Philippines 5.2, Mexico 3.4, Argentina 0.8, the other four 1.1 together) |
| `all`: 95 services in 94 countries, one point in each | **36,924** (feeds 35,073, documents 1,824, the WMO's copy 26, registry 1) | **51.1 MB** (Kazakhstan 12.6, Trinidad and Tobago 9.4, Philippines 5.2, Mexico 3.4, Thailand 2.7, Russia 1.9...) |
| The simulated day of 1,000 clients (`python -m tests.simulation`) | the registry once (**1**); no service is asked without a followed point or a watched zone in its country | 21 kB |

The Philippines and Mexico are heavy because their feeds give no validator; a validator would cut them to a few hundred bytes a
request. Nothing is sent to anyone: the services are asked read-only, with the `User-Agent` of the API.

The national feeds read before MeteoAlarm since 2026-11-30 are not in that simulation (it plays back the feeds measured on
2026-10-20). Measured on 2026-11-30: MET Norway's feed (34 KB, `Last-Modified`, two languages), NVE's (3.8 KB, no validator), the
FMI's Atom (2.35 MB, 772 KB compressed, `ETag`, the documents inline), Met Éireann's RSS (3.5 KB, `ETag`), the DHMZ's three CAP
documents (23 to 57 KB each, `ETag` and `Last-Modified`). With a followed point in each of the four countries: at most 288 requests
a day for each of these 8 addresses, a 304 when nothing changed (NVE's is downloaded whole, 3.8 KB), and each CAP document once.
How often the FMI's feed changes was not measured.

### Levels, phenomena and status: the tables

The API derives three fields; they are in `derived` on every warning and the source's own words stay beside them. A word that is in no table gives `null`: it is never guessed. `tools/check_live_feeds.py` fails (weekly) when a feed of France carries a word that is not in a table.

**Level** (`level`, from `level_original`).

| MeteoAlarm word (CAP profile v2.0, `awareness_level`) | NWS word (CAP `severity`) | `level` |
| --- | --- | --- |
| Green (1, Minor): not published in the feeds, but can come in an update that ends a warning | Minor | `GREEN` |
| Yellow (2, Moderate) | Moderate | `YELLOW` |
| Orange (3, Severe) | Severe | `ORANGE` |
| Red (4, Extreme) | Extreme | `RED` |
| any other word | Unknown or any other word | `null` |

The national services, for the same field:

| Source and word | `level` |
| --- | --- |
| **DWD**, CAP `severity` (profile 2.1.14, 2.2.2.6): Minor (a *Wetterwarnung*) | `YELLOW` (**not** `GREEN` as for the NWS: a Minor warning of the DWD is a yellow warning) |
| DWD: Moderate (*markante Wetterwarnung*) | `ORANGE` |
| DWD: Severe (*Unwetterwarnung*) | `RED` |
| DWD: Extreme (*extreme Unwetterwarnung*, violet in the DWD's scale) | `RED` (our scale stops at red; the word `Extreme` stays in `level_original`) |
| **ECCC**, `risk_colour_en`: yellow, orange, red | `YELLOW`, `ORANGE`, `RED` (no other colour is in the table: a statement has none, and gets `null`; only yellow was seen on 2026-10-20) |
| **MetService**, the `ColourCode` parameter (always present, guide 3.2.14.2): Yellow / Orange / Red | `YELLOW` (the Watches and the Severe Thunderstorm Watch), `ORANGE` (the Orange Warnings and the Road Snowfall Warning), `RED` (the Red Warnings and the Severe Thunderstorm Warning). Any other value, or a colour the headline contradicts, gives `null` |
| **GeoSphere**, `wlevel` (the specification: "1=yellow, 2=orange, 3=red") | `YELLOW`, `ORANGE`, `RED`; any other value `null` (only 1 was seen, 2026-11-30). An automated thunderstorm warning has no level: its `intensitaet` (GeoSphere's map draws 1 as a thunderstorm, 2 and 3 as a thunderstorm with hail; no documentation gives it a level) is kept in `level_original`, and `level` is `null` |
| MetService, no `ColourCode`: the words of the headline (the guide lists the twelve) | the colour word ("Heavy Rain Warning - Orange") if it is the only one; "Severe Thunderstorm Warning" `RED`; "Road Snowfall Warning" `ORANGE`; a "Watch" `YELLOW`; anything else `null`. The CAP `severity` is never used: a Severe Thunderstorm Watch is `Moderate` and yellow |
| **KNMI**, the part's `color` (the documentation: one to one with the CAP severity, `Moderate` yellow, `Severe` orange, `Extreme` red) | `YELLOW`, `ORANGE`, `RED`; any other word `null` (only yellow was seen, 2026-11-29) |
| **KNMI**, maritime warnings, the warning's `level` (the documentation: 1 "potentially dangerous/code yellow", 2 "dangerous/code orange", 3 "very dangerous/code red") | `YELLOW`, `ORANGE`, `RED`; any other value `null` (only 1 was seen, 2026-11-29 and 30; MeteoAlarm's copy of the same warnings says yellow) |
| **SMHI**, `warningLevel.code` (SMHI's list: `metadata/warninglevels.json`) | `YELLOW`, `ORANGE`, `RED`; `MESSAGE` ("Meddelande", a message below the yellow warnings, such as a risk of water shortage) gets `null` and is served; any other code `null` |
| **Vigicrues**, `NivInfViCr`: 1 / 2 / 3 / 4 | green (never returned: a green section is no warning) / `YELLOW` / `ORANGE` / `RED` (the colours of the official local bulletins, compared on 2026-10-20) |

**Phenomenon** (`phenomenon`, from `phenomenon_original`).

| `phenomenon` | MeteoAlarm type (CAP profile v2.0, `awareness_type`) | NWS event (the first rule whose words are all in the event name, in this order) |
| --- | --- | --- |
| `wind` | Wind (1) | tornado, hurricane, typhoon, tropical storm, high wind, extreme wind, wind, gale, storm warning |
| `rain` | Rain (10) | rain |
| `thunderstorm` | Thunderstorm (3) | thunderstorm |
| `snow-ice` | Snow-ice (2) | blizzard, winter storm, winter weather, ice storm, snow, freezing rain, sleet |
| `heat` | High-temperature (5) | heat |
| `cold` | Low-temperature (6) | wind chill, extreme cold, freeze, frost |
| `flood` | Flooding (12), Rain-flood (13) | flood (a "flash flood" is a flood) |
| `avalanche` | Avalanches (9) | avalanche |
| `coastal` | CoastalEvent (7), Marine-Hazard (14) | storm surge, coastal flood, lakeshore flood, tsunami, high surf, rip current, beach hazards |
| `fire` | Forest-fire (8) | red flag, fire weather, fire |
| `fog` | Fog (4) | freezing fog, fog |
| `other` | Drought (15) | an event no rule covers (a dust storm, a small craft advisory...) |
| `null` | a type that is not in the profile | no event name |

A "rain-flood" (pluvial flooding) is grouped with the floods and a "marine hazard" with the coastal events: these two choices are ours, the profile does not group the types. The MeteoAlarm word is the one of the entry's title; the CAP elements give the same level and type as `parameter`s.

The national services, for the same field (a word no rule covers is `other`, never a guess; `null` when the source gives no name or number at all):

| `phenomenon` | **DWD**, `eventCode` `II` (profile 2.1.14, section 3.1; the profile says the encoding may change) | **ECCC**, `alert_name_en` (the first rule whose words are all in the name, in this order) | **MetService** (the `<event>` word; the words of the headline only for a word the guide does not list) | **Vigicrues** |
| --- | --- | --- | --- | --- |
| `wind` | 11-16 (coast, sea), 51-58 (gusts, strong wind, storm) | tornado, hurricane, tropical storm, wind | `wind` (also a tornado, in the headline) | |
| `thunderstorm` | 31, 33, 34, 36, 38, 40-42, 44-46, 48, 49, 90-93, 95, 96 (thunderstorms, some with gusts, rain or hail) | thunderstorm | `thunderstorm` (the Severe Thunderstorm Watch and Warning) | |
| `rain` | 61-66 | rainfall, rain | `rain` | |
| `snow-ice` | 70-76, 84-87 (snow, drifts, black ice) | blizzard, blowing snow, snow squall, snowfall, winter storm, freezing rain, freezing drizzle, flash freeze, snow | `snow` (also the Road Snowfall Warning) | |
| `cold` | 22, 82, 83 (frost) | arctic outflow, wind chill, extreme cold, frost | | |
| `heat` | 247, 248 | heat | | |
| `fog` | 59 | fog | | |
| `flood` | | flood | | every section |
| `coastal` | | storm surge, tsunami | | |
| `other` | 79, 88, 89, 246 | any other name | `localStorm` (a local severe event that is not a thunderstorm), any other word | |
| `null` | a number not listed | no name | no word | |

The DWD numbers are the ones of the profile's event table; the rules of ECCC come from the names seen on 2026-10-20 (five kinds in force) and are **not verified** against a complete list of names (ECCC publishes none that was found). MetService's come from its own user guide (the five `<event>` words, the twelve headlines, the `ColourCode` table: sections 3.2.2, 3.2.10 and 3.2.14.2), and **no real item of the feed has been read against them**.

**KNMI** (the Netherlands), the set's `phenomenon`, its words read with hyphens and underscores as spaces, the first rule whose words are all in it: `fog` is `fog`; `ice` or `snow` is `snow-ice`; `high` and `temperature`, or `heat`, is `heat`; `low` and `temperature`, or `cold`, is `cold`; `thunderstorm`, `rain` and `wind` are themselves; `waterspout` is `wind`; any other word is `other`. The documentation names nine phenomena (fog, road ice, high temperature, low temperature, rain, snow, thunderstorm, waterspouts, wind) without their values in the JSON: only `fog` has been seen, so the other rules are **not verified**, and the weekly check fails the day a word lands on `other` or a colour on `null`. The word itself stays in `phenomenon_original` and `event`. The maritime warnings are read with the same rules: their `phenomenon` was `wind` in every file seen (the dataset holds wind warnings only); their `expires` is "administrative", not the end of the conditions (the documentation), so it is kept as `expires_utc` and `ends_utc` stays `null`; their headline is not used (the files hold `n.v.t.` and `n.a.`) and is not kept.

**SMHI** (Sweden), `event.code`, from SMHI's own list of 16 events (`metadata/events.json`, 2026-11-30); the grouping is ours: `THUNDER` is `thunderstorm`; `WIND`, `WIND_MOUNTAINS` and `WIND_SEA` are `wind`; `STRONG_COOLING` is `cold`; `SNOW` and `BLACK_ICE` are `snow-ice`; `RAIN` is `rain`; `HIGH_TEMPERATURES` is `heat`; `ICE_ACCRETION` (at sea), `LOW_SEA_LEVEL` and `HIGH_SEALEVEL` are `coastal`; `HIGH_FLOW` and `FLOODING` are `flood`; `FIRE` is `fire`; `WATER_SHORTAGE` is `other`; a code not in the list is `other`, and the weekly check fails the day one appears. The code stays in `phenomenon_original`, the English name of the event in `event`.

**GeoSphere** (Austria), `wtype`, from the specification's list ("1=storm, 2=rain, 3=snow, 4=black ice, 5=thunderstorm, 6=heat, 7=cold"); the grouping is ours: 1 is `wind`, 2 `rain`, 3 and 4 `snow-ice`, 5 `thunderstorm`, 6 `heat`, 7 `cold`; any other number is `other`. The number stays in `phenomenon_original`; `event` is the English name GeoSphere's warning page gives the type (`getRTConfig`, read on 2026-11-30: Wind, Rain, Snow, Black Ice, Thunderstorm, Heat Stress, Cold Stress), the German one in the German text. An automated thunderstorm warning (`getGewitterAuto`) is `thunderstorm` (GeoSphere's page shows them under that type), with no `phenomenon_original`.

**Status** (`status`, from `message_type`, the CAP `msgType`; also the DWD and MetService): `Alert` is `new`, `Update` is `update`, `Cancel` is `cancel` (the MetService feed holds no cancelled alert, says its guide: the mapping is there in case one is ever served). ECCC (GeoMet has no `msgType`): `status_en` `issued` is `new` and `continued` is `update` (any other word gives `null`); `ended`, the third word seen on 2026-10-20, is an alert that is over but still listed for about an hour: it is skipped, not returned. Vigicrues has none. A cancelled warning, and one whose end (the later of `ends_utc` and `expires_utc`) is past, is not returned: the feeds keep listing expired warnings (the four orange floods of the French feed of 2026-10-20 had ended 12 hours before it was read).

## Active fires (NASA FIRMS)

The detections of the VIIRS instruments of NOAA-20 and NOAA-21 (375 m pixels, the near real-time product) are read from the **static
files** of FIRMS, `firms.modaps.eosdis.nasa.gov/data/active_fire/{folder}/csv/{prefix}_Global_{24h|48h}.csv`, which need **no key**, and
served by `GET /v1/fires`, `GET /v1/fires/grid` and the `fires_nearby` block of `GET /v1/point`. They are not in
`GET /v1/geojson/hazards`. The source is on by default and off with `VIGIE_ENABLE_FIRMS=0` (the routes then answer 404 and
`GET /v1/health` lists the source in `disabled_sources`). A free key (`VIGIE_FIRMS_MAP_KEY`) is optional: it only lets a source whose file
could not be read be read from the area API instead (see "The key"). The decisions: [ADR 0007](decisions/0007-active-fires-from-nasa-firms.md).
Licence, credit and what is not verified: [`SOURCES.md`](../SOURCES.md).

**What is read.** One file per source: the world, over the last 24 or 48 hours (`VIGIE_FIRMS_WINDOW_HOURS`, 48 by default; it is also how far
back `hours` can go on this instance, and asking for more is a 422 that says so). The instance checks each file at each refresh (60 minutes
by default, `VIGIE_FIRMS_REFRESH_MINUTES`) and downloads what changed. A detection is a satellite pixel that looks like a fire: it is not an
alert, and no detection is not the absence of fire. The static files hold the near real-time version (`2.0NRT`) only: the ultra real-time
detections of the United States and Canada, which the area API returns within minutes, are **not in them** (a loss for those two countries
against the first version of this source). Suomi NPP (deliveries cease on 2026-11-02) and MODIS (another layout, 1 km) are not read.

**What a static file is** (measured on 2026-10-20 and again on 2026-10-23, from the development PC and, on the 20th, from a second machine of
the same network):

| Property | What FIRMS does |
| --- | --- |
| Validators | `ETag` (the MD5 of the whole content, equal to the `x-amz-meta-md5` header), `Last-Modified`, `Content-Length`, `Accept-Ranges: bytes` |
| Conditional requests | `If-None-Match` and `If-Modified-Since` get **`200` and the whole file**, never `304` (checked on both days): a client cannot ask "has it changed?" with them, it reads the headers of an ordinary `GET` |
| Compression | none, even with `Accept-Encoding: gzip` |
| `Range` | honoured (`206`); a range that starts at the end of the file is a `416`. `If-Range` is **ignored**: a validator that is not the file's still got a `206` (2026-10-23), so the check of the content is ours |
| Rhythm | each file is rewritten once an hour: NOAA-20 at about :40, NOAA-21 at about :43 (UTC), the 24 h and 48 h files of a source within 2 seconds. Seen over 4 to 5 consecutive writes each, 2026-10-20 from 19:43 to 23:43 UTC |
| Growth | within a UTC day a file only grows: the new file is the old one and the rows added (the file of NOAA-20 written at 20:40 was the one of 19:40 plus 257,185 bytes, byte for byte), by 0.04 to 0.6 MB a write |
| Window | the "24 h" file holds yesterday and the day so far (UTC days), the "48 h" file the two days before and the day so far: at 17:40 UTC on the 23rd the 24 h files began on the 22nd (00:30 and 00:01) and the 48 h files on the 21st (00:01 and 00:13). What happens at midnight was **not observed** |

| File | Size | Taken at |
| --- | ---: | --- |
| NOAA-21, 24 h | 8,541,352 bytes | 2026-10-20 19:43 UTC |
| NOAA-21, 24 h | 9,543,118 bytes | 2026-10-20 23:43 UTC |
| NOAA-20, 24 h | 10,107,672 to 10,409,664 bytes | 2026-10-20 20:40 to 23:40 UTC |
| NOAA-21, 48 h | 12,495,866 to 13,497,632 bytes | 2026-10-20 19:43 to 23:43 UTC |
| NOAA-20, 48 h | 14,353,778 to 14,655,770 bytes | 2026-10-20 20:40 to 23:40 UTC |
| NOAA-20, 24 h and 48 h | 10,862,421 and 16,394,940 bytes | 2026-10-23 17:40 UTC |
| NOAA-21, 24 h and 48 h | 10,941,334 and 16,687,574 bytes | 2026-10-23 17:44 UTC |

The columns are not the area API's: no `instrument`, another order, `confidence` in words (`low`, `nominal`, `high`), `acq_time` with a leading
zero, `daynight` as `D` or `N`; the collector reads both.

**How a refresh reads them.** Each source is handled on its own, and the two at the same time:

1. One `GET` is sent. If the `ETag` is the one held, the connection is closed before the body: the file did not change, and the cost is one
   request and its headers (about 770 bytes).
2. If it changed and the file is the one held plus rows added, **only the added bytes are read** (`Range` from the size held, with `If-Range`): what is held
   plus what came must be the file whose `ETag` was announced (its MD5), or the whole file is read. A wrong file is never assembled. It is the
   `ETag` check that protects, since the server ignores `If-Range`.
3. Otherwise (the first reading, the oldest day that left at midnight, a rewritten file, a server that does not honour `Range`) the file is read
   whole, once.

The file is parsed in a thread; the rows are kept as typed columns sorted by latitude, and the bytes of the last file of each source are kept
too (they are what an added read is checked against).

**When FIRMS stalls.** It does, on any day, and the static files as much as the area API: of 160 `HEAD` requests sent from the development PC to
the four files, one round every 5 minutes from 20:27 to 00:10 UTC (2026-10-20), 22 (14 %) got no answer in 40 seconds, 11 of them in the first
28; the others answered in 2.9 s at the median and 34.5 s at the worst. What the collector does:

- a read ends when **no byte comes for 25 s** (`READ_TIMEOUT_S`) or after **90 s in all** (`TOTAL_DEADLINE_S`), and the source that stalled is
  said to have failed;
- a download that stopped in the middle is **kept** (for 15 minutes at most) and continued with `Range`, not started again;
- a source that failed is asked again after **1, 2, 5, then every 10 minutes**, **it alone**: the other is neither delayed nor read again;
  nothing is asked at all while every source that is not fresh is waiting, so a visitor never costs FIRMS a request in that time;
- the last good reading of a source is **kept and served**, and `stale` is true in the metadata while the last attempt failed, and also when a
  source was not confirmed for longer than its lifetime plus `TOTAL_DEADLINE_S` (the readings are refreshed by requests, not by a timer: the
  first request after hours without one gets the old reading, flagged, and starts the refresh); a request never waits
  for FIRMS once something was read (only the first one does, for 90 seconds at most);
- `metadata.sources[]` says, for each source, when it was last confirmed current (`read_utc`, `null` while never read), `ok`, how (`via`:
  `static` or `area`) and when the file was written (`published_utc`, the detections are from before it); `GET /v1/providers` gives the
  error of the last failed read, the key never in it.

A body shorter than the `Content-Length` announced is an error (and is continued, see above), an answer that is not a FIRMS CSV (an HTML page, a CSV
with no position or time column, more than 16 distinct dates) is refused rather than taken for "no fire", and a row with no readable position or
time is skipped and counted (`skipped_rows`). The generic circuit breaker of the collectors is not used for FIRMS: its rhythm
(three failures, ten minutes) would have overridden the backoff of the source that failed.

**What it costs a day** (`tests/test_fires_sobriety.py`: a simulated day of 1,000 clients on 50 points, the files written hourly and growing by
appended rows, their sizes those of 2026-10-20; the real files of 2026-10-23 weigh about a fifth more, so the byte figures below grow by about as much; not simulated):

| Day | Requests | Transactions of a key | Bytes |
| --- | ---: | ---: | ---: |
| Nobody asks | 0 | 0 | 0 |
| 1,000 clients (or 100: the same), refresh of 60 minutes, files of 48 hours | 86 (38 of them for the added bytes only) | 0 | 55.5 MB |
| The same with the files of 24 hours | 89 | 0 | 36.2 MB |
| The same with a refresh of 30 minutes | 134 | 0 | 55.5 MB |
| The same with a server that answers every range with the whole file | not counted | 0 | 508.8 MB |
| FIRMS down all day (503) | 284 (a head each) | 0 | none |

The first version (one world day of the area API per source, read each hour, 36 transactions of the key each) cost **60 reads, 2,160
transactions and about 170 MB a day** (289 MB at most). This one needs no key and no transaction. How the bytes are made up is in the test: the
first reading of each file, the file read whole once after midnight (the oldest day leaves it), and what is added in between; checking a file
that did not change costs its headers. A refresh every 30 minutes costs requests and no byte: FIRMS writes once an hour. The same day with a
server that did not honour `Range` would cost about ten times as many bytes. Nobody asking, nothing is read: the fires are read when a visitor
asks, not on a timer.

**Seen on a real run** (2026-10-23, a local instance with no key, a refresh every 10 minutes, the files of 48 hours, the development PC): the first reading of
the two files (33.1 MB) took 3.6 s (`latency_ms` of `GET /v1/providers`) and a check that found them unchanged 2.8 s (two requests, each closed after its headers).
At the next writes of FIRMS (18:40:31 UTC for NOAA-20, 18:43:46 for NOAA-21) the instance sent its `GET`, saw a new `ETag`, asked for the bytes after the ones
held (`206`) and read **245,128 and 371,274 bytes**, 616 kB instead of the two files of 16.6 and 17.1 MB, in 2.9 s, with the `ETag` check passing (a second
instance, started nine minutes earlier, took 3.1 s for the same refresh and counted the two extra requests of the ranged read). `GET /v1/fires/grid` for the whole world answered in 0.22 s and `GET /v1/fires?bbox=` for Europe in 0.15 s,
counted from the client, both without key and from the files. One such refresh is what a normal hour costs; the table below is the day.

**Memory and parsing** (the development PC, a Ryzen 9800X3D; a Raspberry Pi or another small machine **not measured**): parsing a file takes 0.36 s (the 24 hour file, 131,000 rows) to 0.58 s (the 48 hour file, 200,000 rows) with the `csv` module (best of 3, 2026-10-23), run in a thread so that the event loop is not held. The rows are kept as typed columns sorted by latitude, 41 bytes a row: 5.4 MB for a file of 24 hours, 8.2 MB for 48 hours. Measured on a local instance with no key, a few minutes after its first reading (the files of 48 hours, 33 MB for the two): the process held **150 MB**, against **96 MB** for the same instance with `VIGIE_ENABLE_FIRMS=0`, so about 54 MB (the columns, 16 MB, and the bytes of the last file of each source, 33 MB), and its **peak was 246 MB** against 113 MB (the first reading, while the file is parsed). A request is answered from the columns: on the same files, the world grid took 0.22 s, a box over Europe 0.15 s, a box over Africa 0.18 s, all three counted from the client.

**When the data arrive.** NASA says up to 3 hours after the observation. In the files read, the newest detection was 2.3 to 3.4 hours older than the
file (2026-10-20 and 2026-10-23, both sources). On the area API, between two reads 46 minutes apart (2026-10-20, 18:10 and 18:56 UTC) the NOAA-20 file gained 1,493
detections: 1,425 acquired between 16:05 and 16:30 over South America and the Atlantic, published between 18:10 and 18:42, so 2 to 2.5 hours after
the pass. The delay over the other regions was **not measured**. A refresh each hour is therefore not slower than the data, since the files are
written once an hour.

**The key.** None is needed. With `VIGIE_FIRMS_MAP_KEY` set (8 to 64 letters and digits; a value that is not a FIRMS key is not used, and the
reason, which never holds it, is logged), a source whose file could not be read is read from the **area API** instead of being left without data:
`firms.modaps.eosdis.nasa.gov/api/area/csv/{MAP_KEY}/{SOURCE}/world/1/{DATE}`, today and yesterday, so at least 24 hours back. That is a second
path to the same near real-time detections (the ultra real-time ones are not merged), **not proven more reliable** (it is the path that stalled
for the deployed instance on a small home server), and it is the only thing that costs transactions: FIRMS allows 5,000 in 10 minutes per key and weighs a
request by its size ("larger transactions may count as multiple requests"); a world day was measured at **36** with `mapkey_status` (2026-10-20
19:21 UTC, the counter at 0 before, 36 after one read of 4,969,942 bytes). `app/collectors/budget.py` knows it (the quota `nasa-firms`, 90 % of
5,000, so 125 reads in 10 minutes). The key is in the URL path of every such request, so it is **never printed**: not in an error, in
`last_error` of `GET /v1/providers`, in the logs of `httpx`, or in any answer. `tests/test_firms_secret.py` looks for it in all of them. Without
a key the area API is never asked.

**The routes.**

| | `GET /v1/fires` | `GET /v1/fires/grid` |
| --- | --- | --- |
| `bbox` | `west,south,east,north`, required | the same, the whole globe by default |
| Window | `hours`, 24 by default, up to the window of the files (48 by default; `VIGIE_FIRMS_WINDOW_HOURS`) | the same |
| Filters | `min_confidence` (`low`, `nominal`, `high`), `min_frp` (MW) | the same |
| Cap | `limit`, 1,000 by default, 5,000 at most; the strongest first | `limit` cells, 5,000 by default, 20,000 at most; the busiest first |
| Cell | | `cell_deg`: 0.25, 0.5, 1, 2, 5 or 10 |
| Answer | a FeatureCollection of points with the fields of the FIRMS file | a FeatureCollection of cell centres: `count`, `max_frp_mw`, `latest_utc` |

A `bbox` must have `-90 <= south < north <= 90` and longitudes within -540 and 540; a west greater than the east crosses the
antimeridian, and a span of 360 degrees or more is the whole globe. Anything else is a 422, and so is an `hours` beyond the window of the files
this instance reads (the answer never claims to cover more than the file does). The metadata of every answer says how
many detections matched (`total_matching`) and whether the answer was cut (`truncated`), when FIRMS was read (`data_read_utc`),
whether the last attempt failed (`stale`), the state of each source (`sources`), and carries NASA's credit (`attribution`) and disclaimer
(`disclaimer`). The answers are sent with `Cache-Control: public, max-age=60`.

`fires_nearby` of `GET /v1/point` (`fire_radius_km`, 50 by default and 500 at most) gives `count_24h`, `nearest_km`,
`max_frp_mw` and `latest_utc` of the detections of the last 24 hours within that radius. It is listed in `derived`, it is ours, and
it never raises `local_alert_level`. It is `null` when the instance turned the source off, nothing has been read yet (the point never waits
for FIRMS), or the oldest reading is older than those 24 hours (it would hold none of them: a count of zero would be made up; the request
starts the refresh).

## Unofficial pre-alert for Turkey (a pilot, off by default, experimental)

`VIGIE_PREALERT_TR=1` runs a pilot ([ADR 0011](decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) and its amendment; `app/prealert/`):
levels computed by Vigie, per province of Turkey, from ECMWF IFS 0.25 degree open data, stored and answered only by the experimental
route `GET /v1/experimental/prealert` (unofficial, for testers; in no other answer).

| Source | What is read | How often, and why | Requests |
| --- | --- | --- | --- |
| **ECMWF IFS open data** on ECMWF's mirror on AWS (`ecmwf_opendata`) | Leads 3 to 72 hours of the newest complete run of 00 or 12 UTC: per lead its JSON index, then one byte range per field (precipitation, gust, the 2 m temperature extremes, precipitation type). The fields are whole-world (0.6 to 1.4 MB each, measured on 2026-10-25) and cut to Turkey after decoding: about 110 MB a run. | A check every 30 minutes: a `HEAD` on the index of lead 72 of the newest runs of the last 30 hours (a run is read once that answers). A run already stored is not read again. The runs of 06 and 18 UTC are not read (the thresholds were learned on the runs of 00 UTC). | About 2 a check (about 100 a day) and 144 a new run (288 a day): about 400 a day and 220 MB. The mirror publishes no limit (it answers "503 Slow Down" when asked too fast): the ceiling of 1,000 a day is ours (`budget.py`). |

How a run becomes levels (local days of UTC+3, the 90 % quantile of a province's grid points, the thresholds frozen on 2026-10-25 in
`app/data/prealert-tr-thresholds.json`) is in the docstrings of `app/prealert/gfs.py` and `app/prealert/levels.py`; the rows go to the
table `prealert_tr_levels` of the database. `tools/backtest_prealert_tr.py` computes the same on past runs of the AWS archives.
Storing a run deletes the runs more than 120 days older (`VIGIE_PREALERT_TR_KEEP_DAYS`, `0` keeps everything), which leaves the
12 weeks of the shadow phase of ADR 0011 at most and time to score it.


## Clouds seen by Meteosat (off by default)

`VIGIE_CLOUD_IMAGE=1` puts them in the sky of now and of the next hours in metropolitan France, `VIGIE_CLOUD_IMAGE_SHADOW=1` stores the difference at 117 stations and shows nothing
([ADR 0134](decisions/0134-the-clouds-of-now-seen-by-meteosat.md); `app/collectors/eumetsat_cloud_mask.py`, `app/services/cloud_image.py`, `app/services/cloud_image_shadow.py`).

| Source | What is read | How often | Volume |
|---|---|---|---|
| **EUMETSAT's EUMETView** (`eumetsat_cloud_mask`), `view.eumetsat.int/geoserver/ows`, WMS layer `msg_fes:clm` | The Cloud Mask over metropolitan France, 410 by 360 cells: cloud, clear land or clear sea | Once every 15 minutes for everyone, 20 minutes after the time of the image (96 a day); 5 minutes after a failure | About 9 KB an image |

An image more than 50 minutes old is not used. The stations of the shadow (`app/data/cloud-stations.json`) are public ones of Météo-France, asked of the gateway once an hour.


## Lightning seen by Meteosat (off by default)

`VIGIE_LIGHTNING_SHADOW=1` reads, every five minutes, the flashes of the Lightning Imager of MTG-I1 between 40 and 53 N, 8 W and 12 E
([ADR 0064](decisions/0064-lightning-seen-by-meteosat-read-in-shadow.md); `app/collectors/dwd_lightning.py`, `app/services/lightning_shadow.py`).

| Source | What is read | How often | Volume |
|---|---|---|---|
| **DWD's public GeoServer** (`dwd_lightning`), `maps.dwd.de/geoserver/dwd/ows`, WFS layer `dwd:Accumulated_Flash_Geometry`, the last 72 hours over Europe | The time of the newest image, then the rows of the images since the last read: number, time and frame of each flash | Every 5 minutes, 2 requests (576 a day); 2 minutes after a failure | About 270 bytes a row; an answer is cut at 20,000 rows and the rest read at once |

The fields and how the time of a flash is worked out are in the docstring of the collector. The flashes are stored in `lightning-shadow/` next to the
database for 30 days. "No flash" is only written of a layer that was read, with the time of its newest image; a read that failed leaves no file.
The newest image read is about 4 minutes old, less than 8 minutes 95 % of the time (measured from 2026-12-23 to 26, ADR 0064).

`VIGIE_LIGHTNING=1` serves the last hour of these reads (`GET /v1/lightning/recent`, [ADR 0137](decisions/0137-the-lightning-of-the-last-hour-for-the-map.md),
`app/services/lightning_recent.py`), without a request more. Each flash is moved 8.9 km to the south and 3.1 km to the west, to be over its rain.


## Learned rain in France (worked out in shadow, off by default, shown to nobody)

`VIGIE_RAIN_MODEL_SHADOW=1` works out, at each radar image, the rain at the ground and the chances of rain over 90 minutes at the public gauges
([ADR 0113](decisions/0113-learned-rain-in-shadow.md); `app/services/rain_shadow.py`; data, scores and limits in `app/data/rain-model.md`). No new source:

| Source | What is read | How often, and why | Requests |
| --- | --- | --- | --- |
| **Météo-France `DPPaquetObs/v2`** (`meteofrance_obs`), the package the stations already come from | The 6-minute rain, temperature, humidity and wind of every station, with or without an anemometer | Once each publication, 6 minutes and a half after its hour, in the cache of the other readers (three tries at most, 90 seconds apart, when it is late or fails) | 240 a day in all, instead of only when a client asks |
| **vigie-meteo gateway** (`meteofrance_radar`) | `GET /v1/rain-model/inputs`: what the radar sees around each gauge at the last image, about 100 KB | At each new image of its list (every 5 minutes), then every 30 seconds until the gateway has worked it out | None to Météo-France |

`VIGIE_RAIN_ALOFT_SHADOW=1` adds a second calculation, told of the terrain and of the air above, to the same files
([ADR 0114](decisions/0114-terrain-and-air-above-in-the-learned-rain.md); `app/services/rain_aloft.py`, `app/services/gfs_ahead.py`; `app/data/rain-model-aloft.md`):

| Source | What is read | How often | Volume |
| --- | --- | --- | --- |
| **NOAA GFS 0.25 degree on AWS** (`noaa_gfs`), `noaa-gfs-bdp-pds.s3.amazonaws.com`, a run at least four hours and a half old | The index of a file, then 11 fields at the hour of the image and 3 two hours later, each by its range of bytes: low, middle and high clouds, wind at 700 and 925 hPa, humidity and vertical motion at 700 hPa, CAPE, water in the column | 28 hours of forecast a day, each ten minutes before the first image that needs it, 16 requests each (448 a day); again after a failure, five minutes later or more | About 11 MB an hour of forecast, 300 MB a day; 0.2 MB of each is kept in memory |
| **Copernicus DEM GLO-90** (`copernicus_dem`), in the repository (`app/data/rain-terrain.md`) | The height and the part of sea of each 0.02 degree | Never asked by the API | 0.6 MB, and 23 MB in memory once worked out |

`VIGIE_RAIN_FORECASTS_SHADOW=1` adds one more, told of what two models forecast, to the same files
([ADR 0115](decisions/0115-two-rain-forecasts-in-the-learned-rain.md); `app/services/rain_forecasts.py`, `app/services/forecasts_ahead.py`; `app/data/rain-model-forecasts.md`):

| Source | What is read | How often | Volume |
| --- | --- | --- | --- |
| **DWD ICON-D2-RUC** (`dwd_rain_forecast`), `opendata.dwd.de/weather/nwp/v1/m/icon-d2-ruc/p/TOT_PREC` | The rain since the start of the run at each quarter of an hour of its first four hours | Each run, one an hour, 40 minutes after its hour: 16 requests, 384 a day; again five minutes later when it is not there, and less and less often when the read was cut short | About 0.4 MB a file, 150 MB a day; 7 MB a run in memory, two runs at a time |
| **vigie-meteo gateway** (`meteofrance_radar`) | `GET /v1/shortterm/grid`: the same quarters of an hour of AROME-PI, on the blocks the gateway keeps for the rain map | The same | None to Météo-France; 7 MB a run in memory |

`VIGIE_RAIN_TOGETHER_SHADOW=1` adds a last one, told of all of this at once and of whether the showers on their way grow or fade
([ADR 0117](decisions/0117-the-three-additions-at-once-in-the-learned-rain.md); `app/services/rain_together.py`; `app/data/rain-model-together.md`). It needs the three others and asks nothing more:
the change of the showers is 12 numbers a gauge in the file the gateway already gives.

`VIGIE_RAIN_SIX_HOURS_SHADOW=1`, with the two forecasts above, goes on to 6 hours, in the same files
([ADR 0118](decisions/0118-the-learned-rain-up-to-six-hours.md); `app/services/rain_six_hours.py`, `app/services/hourly_ahead.py`; `app/data/rain-model-six-hours.md`):

| Source | What is read | How often | Volume |
| --- | --- | --- | --- |
| **DWD ICON-D2-RUC** (`dwd_rain_forecast`) | The quarters of an hour of the same runs from 4 hours to 9 hours and a half | Each run, once its first four hours were read: 23 requests more, 936 a day in all | About 250 MB a day more; 16 MB a run in memory instead of 7 |
| **vigie-meteo gateway** (`meteofrance_radar`) | `GET /v1/shortterm/grid`: the last two hours of the same runs of AROME-PI | The same, 8 requests more | None to Météo-France; 10 MB a run in memory instead of 7 |
| **Météo-France AROME, 0.025 degree** (`meteofrance_rain_field`), the WCS the forecast rain map reads | The rain of each hour the next images look at, from 1 hour and a half to 7 hours after them | Eight hours when a run comes, 3 hours and a half to 4 hours after its own, then one an hour until the next run, 3 hours later: about 100 requests a day with those that come too early, spaced and counted with those of the maps; again ten minutes later when an hour is not published yet | 9 MB in memory at most |

## Learned minimum of the next days in France (worked out in shadow, off by default, shown to nobody)

`VIGIE_DAILY_MINIMUM_SHADOW=1` works out, four times a day, the lowest temperature of each of the next three days at 279 public stations
([ADR 0116](decisions/0116-learned-daily-minimum-in-shadow.md); `app/services/daily_minimum.py`, `app/services/daily_minimum_shadow.py`; data, scores and limits in
`app/data/daily-minimum.md`). No new source, and no request to a provider: both servers are the instance's own.

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **vigie-meteo gateway** (`meteofrance_weather`) | `GET /v1/forecast`: the hourly temperature of `meteofrance_seamless`, today and the next three days, 50 stations a request, at the height of each | At 3, 9, 15 and 21 h UTC, nine hours after each run; after a failure every five minutes, for two hours | 24 a day |
| **Self-hosted Open-Meteo** (`open_meteo_hd`) | The same, of `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu` | The same | 24 a day; never the public API, even when the instance is down |

## Temperature of two of the next days in France told by several models (off by default)

`VIGIE_TEMPERATURE_MEAN=1`: the temperature in two and three days, from October to April ([ADR 0129](decisions/0129-the-temperature-in-two-and-three-days-told-by-four-models.md); `app/services/temperature_mean_served.py`).
`VIGIE_TEMPERATURE_MEAN_LATER=1` as well: the fourth and the fifth day, from ECMWF's two models ([ADR 0146](decisions/0146-the-temperature-in-four-and-five-days-told-by-two-models.md)). The same request then names `best_match` too, for 7 days.
`VIGIE_TEMPERATURE_MEAN_WEEK=1` as well: up to the eighth day, for 10 days asked, with the lowest and highest of the steps of each model (`temperature_2m_min`, `temperature_2m_max`, hourly; [ADR 0150](decisions/0150-the-hours-go-through-the-extremes-of-the-steps.md)) ([ADR 0149](decisions/0149-the-sixth-to-the-eighth-day-told-by-two-models.md)).

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **vigie-meteo gateway** (`meteofrance_weather`) | The hours of `meteofrance_seamless` already read for the point | With the days of the point | None more |
| **Self-hosted Open-Meteo** (`open_meteo_hd`) | `hourly=temperature_2m` of `ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu` and, to stand in ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md)), `ecmwf_aifs025_single`, 5 days | Once an hour at most by cell of 0.05°, kept 6 hours when it cannot be read again; not from May to September | One by cell; never the public API |

## How far the scenarios agree with an icon, in France (on trial, off by default)

`VIGIE_ICON_CERTAINTY_FILE`: `icon_certainty` of the fourth to the thirteenth day ([ADR 0151](decisions/0151-an-icon-says-when-the-scenarios-disagree.md); `app/services/icon_certainty.py`).
The API asks nobody: it reads a file written by a program of its own, `sidecars/scenario_share`.

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **Open-Meteo's archive on AWS** (read by the program, not by the API) | The rain of the 51 scenarios of `ecmwf_ifs_europe_ensemble`, run of 00:00 UTC, for the 8,417 points of metropolitan France | Once a day, at about 7:15 UTC; tried again every hour of the morning until it is there | About 770 ranges of bytes, 35 MB (measured on 2026-12-31) |

## Wind of the next three days in France told by several models (off by default)

`VIGIE_WIND_DIRECTION_MEAN=1`: the direction from tomorrow to the third day; the speed and the gusts do not change ([ADR 0133](decisions/0133-the-direction-of-the-wind-told-by-three-models.md); `app/services/wind_direction_mean.py`).
`VIGIE_GUST_MEAN=1`: the gusts of the first two of these days ([ADR 0145](decisions/0145-the-gusts-of-the-next-two-days-told-by-three-models.md); `app/services/gust_mean.py`). One read serves both.

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **vigie-meteo gateway** (`meteofrance_weather`) | The hours of `meteofrance_seamless` already read for the point | With the days of the point | None more |
| **Self-hosted Open-Meteo** (`open_meteo_hd`) | `hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m` of `ecmwf_ifs` and `dwd_icon_eu`, 5 days | Once an hour at most by cell of 0.05°, kept 6 hours when it cannot be read again | One by cell; never the public API |

## Rain of the next days in France told by several models (off by default)

`VIGIE_RAIN_MEAN=1`: the rain of tomorrow to the fifth day ([ADR 0125](decisions/0125-the-rain-of-the-next-days-told-by-several-models.md); `app/collectors/rain_mean.py`).
`VIGIE_RAIN_MEAN_WEEK=1` as well: up to the eighth day; the same request then names `ecmwf_aifs025_single` too, for 11 days instead of 8 ([ADR 0149](decisions/0149-the-sixth-to-the-eighth-day-told-by-two-models.md)).

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **vigie-meteo gateway** (`meteofrance_weather`) | 25 hours more of the hourly part of `meteofrance_seamless` | With the days of the point; asked without `VIGIE_RAIN_MEAN` too, for the weather code of the third day ([ADR 0127](decisions/0127-the-weather-code-of-a-day-is-that-of-its-daytime.md)) | None more |
| **Self-hosted Open-Meteo** (`open_meteo_hd`) | `hourly=precipitation,snowfall,weather_code,cloud_cover` of `best_match`, `ecmwf_ifs`, `ncep_gfs013` and `dwd_icon_eu`, 8 days | Once an hour at most by cell of 0.05°, kept 6 hours when it cannot be read again | One by cell; never the public API |

## Mean of several models for the rain in France (worked out in shadow, off by default, shown to nobody)

`VIGIE_RAIN_MEAN_SHADOW=1` works out, four times a day, the rain of each three hours of the next five days at the same 279 stations, as the plain mean of
several models ([ADR 0121](decisions/0121-the-mean-of-several-models-for-the-rain-in-shadow.md); `app/services/rain_mean_shadow.py`). No new source, and no request to a
provider: both servers are the instance's own.

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **vigie-meteo gateway** (`meteofrance_weather`) | `GET /v1/forecast`: the hourly rain of `meteofrance_seamless`, today and the next six days, 50 stations a request | At 4, 10, 16 and 22 h UTC, ten hours after each run; after a failure every five minutes, for two hours | 24 a day |
| **Self-hosted Open-Meteo** (`open_meteo_hd`) | The same, of `ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu` and `best_match`; then the chance of rain of `ecmwf_ifs025` | The same | 48 a day; never the public API, even when the instance is down |

## Chance of rain learned on six models in France (worked out in shadow, off by default, shown to nobody)

`VIGIE_RAIN_SIX_SHADOW=1` works out, four times a day, the chance of 0.2 mm and of 1 mm of rain in each three hours of the next five days at the same 279 stations, by a
calculation learned on six models ([ADR 0122](decisions/0122-the-chance-of-rain-learned-on-six-models-in-shadow.md); `app/services/rain_six_shadow.py`, `app/data/rain-six-models.md`). No request to a provider: both
servers are the instance's own. The Open-Meteo has to copy two models more, for their rain alone: ECMWF's AIFS (`ecmwf_aifs025_single`, CC BY 4.0) and Canada's GEM (`cmc_gem_gdps_15km`, [licence of Environment and Climate
Change Canada](https://eccc-msc.github.io/open-data/en/licence/)).

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **vigie-meteo gateway** (`meteofrance_weather`) | `GET /v1/forecast`: the hourly rain of `meteofrance_seamless`, today and the next seven days, 50 stations a request | At 4, 10, 16 and 22 h UTC, ten hours after each run | 24 a day |
| **Self-hosted Open-Meteo** (`open_meteo_hd`) | The same, of `dwd_icon_eu`, `ecmwf_ifs`, `ncep_gfs013`, `ecmwf_aifs025_single` and `gem_global`, one model a request | The same | 120 a day; never the public API, even when the instance is down |

The requests are those of a day when every model answers. One that has just gone silent is asked again, alone, every five minutes for half an hour. Then what it said at the last turn is taken, up to 24 hours old, and past that the calculation does without it.

## Temperature as the mean of seven models in France (worked out in shadow, off by default, shown to nobody)

`VIGIE_TEMPERATURE_MEAN_SHADOW=1` works out, four times a day, the temperature of each hour of the next five days at the same 279 stations, as the mean of seven models, and stores it beside the one that is served
([ADR 0124](decisions/0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md); `app/services/temperature_mean_shadow.py`). No request to a provider: both servers are the instance's own. Three models more have to be copied for their temperature, the first two next to the world's models, the British one next to those of the gateway:
ECMWF's AIFS (`ecmwf_aifs025_single`, CC BY 4.0), Canada's GEM (`cmc_gem_gdps_15km`, [licence of Environment and Climate Change Canada](https://eccc-msc.github.io/open-data/en/licence/)) and the British global model
(`ukmo_global_deterministic_10km`, CC BY-SA: its credit and the same licence go with what is made from it if it is ever served). `VIGIE_TEMPERATURE_MEAN_MODELS` changes the list.

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **vigie-meteo gateway** (`meteofrance_weather`) | `GET /v1/forecast`: the hourly temperature of `meteofrance_seamless` and of `ukmo_global_deterministic_10km` at the height of each station, today and the next six days, one model and 50 stations a request | At 5, 11, 17 and 23 h UTC, eleven hours after each run | 48 a day |
| **Self-hosted Open-Meteo** (`open_meteo_hd`) | The same, of `ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu`, `ecmwf_aifs025_single` and `gem_global`, one model a request, and of `best_match`, for what is served | The same | 144 a day; never the public API, even when the instance is down |

One that has just gone silent is asked again, alone, every five minutes for half an hour. Then what it said at the last turn is taken; past 12 hours it counts for less, and from 30 hours on for nothing.

## Temperature corrected by the stations around in France (worked out in shadow, off by default, shown to nobody)

`VIGIE_NEAR_STATIONS_SHADOW=1` works out, eight times a day, the temperature of each of the next 24 hours at 150 public stations, corrected by the recent error of the forecast at the stations around, and stores it beside the one that is served and what was measured
([ADR 0126](decisions/0126-the-temperature-corrected-by-the-stations-around-in-shadow.md); `app/services/near_stations_shadow.py`; data, scores and limits in `app/data/near-stations.md`). No new source.

| Source | What is read | How often | Requests |
| --- | --- | --- | --- |
| **vigie-meteo gateway** (`meteofrance_weather`) | `GET /v1/forecast`: the hourly temperature of `meteofrance_arome_france_hd` and `meteofrance_seamless` at the height of 1,015 stations, the day before, today and the next day, 50 stations a request | Every three hours from 0 h UTC, 20 minutes after the hour | 168 a day |
| **Météo-France**, package of the 6-minute observations (`meteofrance_obs`) | The temperature measured at each round hour | The same | 24 a day |

## The sky: aurora

`GET /v1/sky/aurora` and `GET /v1/sky/aurora.geojson` ([ADR 0013](decisions/0013-aurora-estimate.md)). Four SWPC files, one copy each for
the whole instance, asked with `If-Modified-Since`. SWPC rewrites them every one to three minutes (their `Last-Modified`, watched for 12
minutes on 2026-10-28) and sends them with `max-age=60`; the cache lifetimes below follow what each one is used for.

| Source | What is read | Cache (TTL) | Requests |
| --- | --- | --- | --- |
| **NOAA SWPC OVATION**, `json/ovation_aurora_latest.json` (`noaa_swpc_ovation`) | The 30 to 90 minute aurora forecast on a one-degree grid, both hemispheres: drawn as map bands (levels ours) once per forecast, and read around a place. | 300 s: the forecast looks 30 to 90 minutes ahead. 0.92 MB, 0.16 MB compressed; parsed in a thread. | 288 a day at most (only when someone asks) |
| **NOAA SWPC Kp forecast**, `products/noaa-planetary-k-index-forecast.json` (`noaa_swpc_kp_forecast`) | The Kp of each 3-hour interval, observed, estimated, then predicted for three days. | 900 s: 3-hour intervals, a 3-day forecast. 7 KB. | 96 a day at most |
| **NOAA SWPC solar wind**, `products/geospace/propagated-solar-wind-1-hour.json` (`noaa_swpc_solar_wind`) | The latest row of the last hour (speed, density, Bt, Bz), shown as it is; the estimate does not use it. | 300 s. 6.5 KB. | 288 a day at most |
| **NOAA SWPC alerts**, `products/alerts.json` (`noaa_swpc_alerts`) | The geomagnetic messages of the last 72 hours, text untouched. | 300 s: messages are issued when something happens. 58 KB, 5.6 KB compressed. | 288 a day at most |
| **Clouds**: the hourly cloud cover of the next 48 hours, in the **daily** request of the Open-Meteo forecast (`hourly=cloud_cover,weather_code`, whole days; 48 hours of clouds are kept), MET Norway's `cloud_area_fraction` when Open-Meteo fails | The cloud factor of the estimate. | The daily part's hour, shared with `/v1/point` for the same cell. | **None more**: one variable in a request that already exists (10 variables, the weight stays 1.0); a place asked only by the aurora route costs the daily request alone, never the "now" one. |

The Sun and the Moon of every hour are computed by `astronomy-engine` (MIT), the magnetic latitude is read from
`app/data/apex-latitudes.json.gz` (IGRF-14, `tools/build_magnetic_latitudes.py`): nothing is asked for them. The estimate itself, its
settings and its measure: [ADR 0013](decisions/0013-aurora-estimate.md) and [the measure](measurements/aurora-2026-10.md).

When a product fails, its last answer is served for 6 hours at most (24 for the Kp forecast) and listed in `stale_sources` with its age;
past that it is in `unavailable`, and an empty `messages` says nothing. The clouds of the night come from an answer 6 hours old at most.

## Surf (spots, swell, wind, tide and a rating of ours)

`GET /v1/surf/spots` lists the spots of `app/data/surf-spots.json`; `GET /v1/surf/spots/{id}` gives the forecast of one, hour by hour
from the current hour for 1 to 7 days (`app/services/surf.py`); `GET /v1/surf/overview` gives every spot in short: its current hour and its
best slot, as the page of the spot gives them for three days.

**The spots** are built once by `tools/build_spots.py` from OpenStreetMap (ODbL, `app/data/surf-spots.NOTICE.md`): an element tagged
`sport=surfing` that is a place, not a business; or a named beach within 1 km of a surf school or club tagged so. The coastline must be
within 650 m (a beach on a lake or on a lagoon behind the dunes is dropped), and two spots closer than 600 m are one. The **facing** (the direction from the beach to the open
sea) is ours: OpenStreetMap draws the coastline with the water on its right, so the facing is the direction of the coastline over 400 m on
each side of the beach, turned 90 degrees to the right. The **bottom**, the **best tide** and the **best swell** of a spot are `null`: no
open source gives them, and none is guessed. A name OpenStreetMap misspells is corrected by the table `tools/surf-spot-corrections.json`,
with the evidence; the spot then keeps OpenStreetMap's name in `osm_name` (one today: "Plage de la Marbellla", Biarritz). OpenStreetMap
is not edited from here.

**Per hour**, as the providers give them: the sea state (`waves`), the primary and secondary swell (height, period, where it comes from)
and the wind waves of MFWAM (the global model, through Open-Meteo: Météo-France's regional model of 0.025 degrees, coupled with AROME, was measured
against buoys and is not used, [ADR 0029](decisions/0029-mfwam-france-measured-against-buoys.md)); the wind at 10 m, its gusts and where it comes from (see below); the sunrise and sunset (Open-Meteo). A value the provider
leaves out is `null`. **Worked out by Vigie** (`derived`): `daylight` (between the sunrise and the sunset Open-Meteo gives), the swell's
`swell_angle_deg` to the facing, its power `swell_power_kw_m` (deep water, 1025 kg/m3 x g² x height² x period / 64 pi, about 0.49 x
height² x period in kW per metre of crest, with the swell period standing for the energy period), the wind `relative` to the coast
(offshore: from the land side within 45 degrees of the facing turned round; onshore: from the sea side within 45 degrees; cross-shore
otherwise), and the tide at the spot (FES2022b, as `GET /v1/tides`): height, rising or falling, and its stage (the third of the range between the
low and high water around the hour).

**The rating is ours** (`rules` in every answer; nobody else's scale): 2 points at most per criterion. Primary swell under 0.5 m: 0, 0.5 to
1 m: 1, 1 to 2.5 m: 2, 2.5 to 4 m: 1, 4 m and over: 0. Period under 8 s: 0, 8 to 11 s: 1, 11 s and over: 2. Swell angle to the facing up to 30
degrees: 2, up to 60: 1, more: 0. Wind under 10 km/h: 2, offshore under 35 km/h: 2, cross-shore under 20 km/h: 1, otherwise 0. A strong wind also limits
the whole rating, whatever the swell: from 30 km/h (35 offshore, or when the direction is not known) it stays under 75 % of what could be scored, from 40 km/h under 50 %, and
`limited_by` says `wind` when `points` are then fewer than the sum of the criteria. Tide: 2 when
the stage is the spot's best, 0 otherwise, **left out** while the spot's best tide is unknown (every spot today). A criterion whose value is
unknown is left out, listed in `unknown`, and lowers `out_of`; without the swell height there is no rating. The **best slot** is the
daylight hour of the next 72 with the highest share of points among those where at least three criteria were scored; the first one on a
tie.

**The wind** of the next 72 hours is that of the weather of the same place, the hours that `GET /v1/point` tells ([ADR 0152](decisions/0152-the-wind-of-a-beach-is-that-of-the-weather.md);
`app/services/beach_wind.py`): Météo-France's AROME then ARPEGE, read through the vigie-meteo gateway, with the direction and the gusts of several models when they are
on. After them, and whenever the gateway has nothing to give, it is Open-Meteo's, which stays asked as it was; the difference between the two fades out over the five hours after
the last one. The page of a spot reads the cache entries of the weather of its cell (0.05 degrees). The overview reads the cells of every spot in one list: one request an
hour and one at midnight to the gateway, and as many to the self-hosted Open-Meteo for the means, asked again after five minutes when one of them fails, the last list served three hours at most. Both servers are the
instance's own: nothing is added to the calls below. Without `VIGIE_METEO_GATEWAY_URL`, or with `VIGIE_SURF_WIND_METEOFRANCE=0`, the wind is Open-Meteo's
(`tests/test_beach_wind.py`).

**Calls.** Two requests per spot: the swell (10 hourly variables, 7 days, one model: weight 1.0) kept 3 hours, the wind (3 hourly and 2
daily variables, 7 days: weight 1.0) kept 1 hour, so at most 9 + 25 = 34 a day per spot whatever the number of clients, and 34 x the number
of spots if every spot is asked all day (`tests/test_surf_sobriety.py`). They share the one Open-Meteo quota and budget.
**The overview** asks every spot in one request per kind (Open-Meteo answers a list, one item per location, and weighs it one call per
location): the swell kept 3 hours, and the wind kept 3 hours too, because the overview is a summary (the hourly wind of a spot, kept 1 hour,
is on its own page). At most 9 + 9 requests a day, each weighing the number of spots: 918 calls a day for the 51 spots, whatever the number
of clients. While these entries are fresh, a spot's page reads its swell from them, and its wind while it is under an hour old, instead of
asking again. The overview is worked out once per hour and per answer (tide and rating of every spot, in a worker thread: 1.6 s for the 171 spots on a PC, measured).
**Kept ready.** When the scheduler runs (`VIGIE_SCHEDULER=1`), its warm cycle (`BackgroundAlertScheduler.run_warm_cycle`, every cycle and just after the turn of the
hour) reads the two every-spot answers again about five minutes before they expire and works the overview out as soon as the hour turns, so that no visitor waits for
either. It uses the same cache entries and the same requests as the route, so the bound above holds (9 + 9 requests a day); it reads nothing unless a client asked for an
overview (or the activities overview, which reads the same entries) within the last day, and a failed read is not tried again for ten minutes
(`tests/test_surf_warm.py`). Without the scheduler nothing changes: the first visitor after an expiry pays, as before.

**The wave buoys (CANDHIS, Cerema).** `GET /v1/surf/spots/{id}/buoy` gives the latest record of the nearest located buoy that has a current
one (`app/collectors/candhis.py`, `app/services/buoys.py`). The API (`https://candhis.cerema.fr/API/v1/`) needs a key, in the `Authorization`
header as it is (no `Bearer`); the guide does not say how long an answer stays valid (the answers carry `Cache-Control: no-store`). Three
requests read every buoy, one per kind (`type` 0 non-directional H1/3, 1 directional Hm0, 2 directional H1/3, `getCampListeTR.php`, which
answers "only the latest hourly record available"), each kept one hour: **at most 72 requests a day** whatever the number of clients, for the
150 a day that the Candhis team announced with the key (the guide states no number; a 429 answers once the quota is reached). A kind that
fails keeps its last answer, and the route says `stale`; with nothing cached it says `unavailable`, never a 5xx. Read on 2026-11-09 (the
answers are in `tests/fixtures/candhis/`): 28 buoys answered for kind 2, 2 for kind 0 and 1 for kind 1; **the date of a record is "YYYY-MM-DD
HH:MM", read as UTC** (the Candhis site heads that column "Heure (TU)"; the guide does not say), and one buoy was dated 23 minutes ahead
of the server's clock, so the date is kept as given and the age is never below 0; a value a buoy has not got is written `999.9999` and
is `null` here; a buoy that has stopped keeps answering with its last record (Royan's was 1.8 days old), so a record older than 3 hours
(`MAX_AGE_S`, a setting of ours) is passed over for the next nearest buoy, and one dated more than 30 minutes ahead of our clock is not
believed. Two answered buoys (`01102`, `08303`) are not in the list of the stations (2024-12-03), so they have no position here and are
not used. The height is H1/3 or Hm0 according to the buoy (`height_kind`), and so is the period (TH1/3 or T02, not the peak period): they
are said, not mixed. Not verified: the convention of the direction (the values read are those of a south-westerly swell, so "from").

**NOAA National Data Buoy Center (`noaa_ndbc`).** Alongside CANDHIS, `GET /v1/surf/spots/{id}/buoy` also checks NOAA NDBC wave
buoys (`app/collectors/ndbc.py`, public domain under the NWS disclaimer `https://www.weather.gov/disclaimer`), requiring no API key.
Two endpoints are asked conditionally (`ETag` and `Last-Modified`, `304 Not Modified` when unchanged):
`https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt` (every 10 minutes at most, matching `Cache-Control: max-age=600`, at most
144 requests a day) for coordinates, UTC timestamps and measurements, and `https://www.ndbc.noaa.gov/activestations.xml` (at most once
a day; falling back cleanly to station IDs as names if unreachable) for station names, types and owners. Per NDBC's Measurements FAQ
(`https://www.ndbc.noaa.gov/faq/measdes.shtml`), `WVHT` is H1/3 (`height_kind="H1/3"`), `DPD` is `peak_period_s` (`<= 0`, seen as `0`
on Korean KMA partner buoys, stays `null`), `APD` is `period_s` (`period_kind="APD"`), `MWD` is wave direction from (`degT`), and
`WTMP` is `sea_temp_c` (`[-3, 45]`); `hmax_m` and `spread_deg` are absent from `latest_obs.txt` and stay `null`. When both CANDHIS
and NDBC are enabled, the nearest current buoy (at most `MAX_AGE_S` old) wins; `attribution` and `licence` follow the chosen source.

## Offshore buoys (Météo-France)

`GET /v1/sea/buoys` lists the latest hourly record of the moored buoys of Météo-France (`meteofrance_buoys`,
`app/collectors/meteofrance_buoys.py`): `https://public-api.meteofrance.fr/public/DPObs/v2/bouees?format=json&date_debut=...`,
asked at most every 30 minutes for the last 6 hours (about 15 kB; 375 kB for the 5 days the API answers without a date). Read on
2026-11-16: 10 buoys, the Gulf of Lion, Provence, PACA, Azur, Ajaccio, Calvi, Porto-Vecchio and Sardinia in the Mediterranean, Gascogne
in the Bay of Biscay and one off the Antilles; none of them is in the NOAA NDBC table. They float 30 to 100 km off the coast and none is
nearer to a surf spot than a real-time CANDHIS buoy, so they are not used for the buoy of a spot (`GET /v1/surf/spots/{id}/buoy`): they
say what the open sea does.

The API documents no field. The units are the ones of `DPPaquetObs` (the same family): `haut_vag` metres -> `wave_height_m` (which
significant height, H1/3 or Hm0, is not stated), `per_moy_vag` seconds -> `wave_period_s` (a mean period), `dir_vag` degrees ->
`wave_from_deg` (convention not stated; WMO practice: where the waves come from), `tmer` and `t` Kelvin -> `sea_temp_c` (kept within
`[-3, 45]`) and `air_temp_c`, `ff` and `rafper` m/s -> `wind_speed_kmh` and `wind_gust_kmh`, `dd` -> `wind_from_deg` (null in a calm),
`pmer` Pa -> `pressure_hpa`. A buoy whose latest record is more than 3 hours old (`max_age_hours`, a setting of ours) is left out. It
needs `VIGIE_METEOFRANCE_API_KEY` (an application of the portal subscribed to `DonneesPubliquesObservation`): without it `status` is
`not_configured` and the source is in `disabled_sources`. **Not verified:** the licence of this API (see `SOURCES.md`).

## Places of the coast (ports, slipways, anchorages, dive sites, bathing sites)

`GET /v1/sea/places` and `GET /v1/sea/places/{id}` read `app/data/sea-places.json.gz`, built by `tools/build_places.py` ([ADR 0021](decisions/0021-sea-places-catalogue-from-open-data.md)).
Nothing is read from a source while the API runs. The sources, one per kind and completed only where it is missing: the **Sandre** ports with
a pleasure-boat activity (Licence Ouverte), plus the OpenStreetMap marinas that no Sandre port is within 1.5 km of; the **slipways**,
**anchorages**, **declared moorings** and **dive sites** of OpenStreetMap (ODbL, `app/data/sea-places.NOTICE.md`); the coastal **bathing
sites** of the "Qualité des sites de baignade" file that TACCT republishes from the Ministry of Health's results (Licence Ouverte 2.0).

What makes a place: metropolitan France with Corsica, **within 2 km of the OpenStreetMap coastline** (a setting of ours); the bathing
sites are those the file calls coastal, in metropolitan France and in the five overseas departments (Guadeloupe, Martinique, Guyane,
La Réunion, Mayotte: the only kind of place listed there); a slipway marked
private, closed, for customers or destination only, and an anchorage or mooring marked private, are left out; two places of one kind closer
than 150 m (slipways) to 600 m (marinas) are one. A place has `near`, the nearest named locality of OpenStreetMap within 6 km, which is
worked out by Vigie (`derived`) and is what an unnamed slipway or anchorage is called after (most are unnamed). `quality` of a bathing site
is the class of the water over the four years 2021 to 2024, not the water of today. `exposure` of a bathing site says whether it faces the open
sea, as that of a beach (below): the answer of the beach beside it, else that of the same rule at the site itself, kept in
`app/data/bathing-exposures.json` ([ADR 0131](decisions/0131-the-beaches-that-face-the-open-sea.md)). **No fee, depth, state or authorisation is given**: no
source says them; an anchorage is a charted area, not a permission to anchor. The filters (`type`, `near_lat`/`near_lon`/`radius_km`, `bbox`,
`q`, `limit`, `offset`) and the answer are in the OpenAPI description. The answer is the same for a day.

`GET /v1/sea/communes` and `GET /v1/sea/communes/{id}` give the same places by **commune** ([ADR 0130](decisions/0130-the-bathing-sites-and-ports-of-a-commune-in-one-answer.md)):
the communes that have a bathing site, and for one of them its bathing sites and its ports in one answer. The commune of a bathing site is
in the reference of its source; its name, its department and the commune of each port come from the **API Découpage Administratif**
(Licence Ouverte 2.0), read once by `tools/build_sea_communes.py`. A port whose point is in the water is given the commune of the land
within 500 m, and none when there are two. Each bathing site has the nearest beach of `GET /v1/beaches` within 300 m, or `null`.

## Beaches and ski areas

`GET /v1/beaches` and `GET /v1/ski/areas` read `app/data/beaches.json.gz` and `app/data/ski-areas.json.gz`, built by
`tools/build_beaches_ski_areas.py` ([ADR 0049](decisions/0049-beaches-and-ski-areas-of-france.md)). Nothing is read from a source while
the API runs.

**Beaches**: the named beaches of the IGN's **BD TOPO** (`detail_orographique` of nature `Plage`, Licence Ouverte 2.0, read through the
WFS of the Géoplateforme), completed by the named `natural=beach` of **OpenStreetMap** that the IGN does not hold (ODbL,
`app/data/beaches.NOTICE.md`): an OpenStreetMap beach within 200 m of any IGN beach, or within 1.5 km of a kept beach of the same name
(compared without "Plage de", accents or capitals), is that beach. A beach tagged private or disused, and the name of a whole
stretch of coast that the BD TOPO files as a beach ("Côte d'Opale", "Plages du Débarquement"), are left out. So are a beach whose name says
that it is no more or not open to all ("Ancienne plage", "N'existe plus", "Accès réglementé"), and a beach far from the sea with no water of the
BD TOPO beside its point (a surface of 1 ha or more within 150 m, or any water within 50 m; in a theme park of OpenStreetMap only the first
counts): a riding track, a field, a scenery. Beside a pond only (a still water under 3 ha, no river within 50 m), a beach is kept when a bathing
site of "Qualité des sites de baignade" is within 1 km or when OpenStreetMap says `sport=swimming`. Only the territories the BD TOPO
covers are kept (metropolitan France with Corsica, the French West Indies, French Guiana, La Réunion, Mayotte, Saint-Pierre-et-Miquelon).
`water` is `sea` within 1 km of the IGN's land and sea limit at high water (`limite_terre_mer` of level `Plus hautes eaux`), `inland`
otherwise, and `inland` too on a lake of 1 ha or more farther than 300 m from that limit, which goes up the rivers with the tide; the Grande
plage of Gâvres, a little farther than 1 km, is set to `sea` by hand. These distances are settings of ours.
`exposure` says whether a beach by the sea faces the open sea: `open`, `sheltered` (a marine lake, a lagoon, a ria, a closed bay), or `null`
when neither is sure. It is worked out from the shape of the same limit, and from the reefs of OpenStreetMap in the West Indies, La Réunion
and Mayotte, never from the name; 451 beaches, 56 of them overseas, that have calm water, or may have it, on the IGN's aerial photographs have none ([ADR 0131](decisions/0131-the-beaches-that-face-the-open-sea.md)).

**Ski areas**: the named `landuse=winter_sports` of OpenStreetMap with an outline (a way or a multipolygon). The lifts in service of the
BD TOPO (`transport_par_cable`: drag lifts, chairlifts, gondolas and cable cars, other lifts and moving carpets; not the cables for goods
nor the zip lines) whose middle is inside an area are its lifts; `foot_m` and `top_m` are the lowest and the highest height the IGN gives
the points of those lifts (`null` when none has one, never a guess). An area across the border counts its French lifts only.
`distance_km` is the distance to the edge of the outline, `0` inside. **No snow, opening, piste or monitoring is given**: no open source
says them here. The filters and the answer are in the OpenAPI description. The answer is the same for a day.

**Outside France** ([ADR 0067](decisions/0067-beaches-and-ski-areas-outside-france.md)): `app/data/beaches-abroad.json.gz` and
`app/data/ski-areas-abroad.json.gz`, built by `tools/build_beaches_ski_areas_abroad.py` for Belgium, Luxembourg, Switzerland, Austria,
Italy, Spain, Andorra, Canada, Germany, Portugal, Greece, Croatia, the Netherlands, the United Kingdom, Norway and the United States
(`country` of each beach and area; the United States asked state by state, the 50 states and the District of Columbia, not the territories
such as Puerto Rico). None of the IGN's data exists there: the
beaches, the ski areas, the lifts (`aerialway`) and the coastline are OpenStreetMap's, asked through Overpass **one question a country**
(the outlines of the ski areas drawn as relations in one more question, by their identifiers), and for the coastline the bounds of the country's
coastline ways, then **one question a box** of 2° that holds a beach and lies within 0.1° of those bounds (the beaches of the other boxes
are `inland` without a question; a box Overpass cannot finish is asked again in four), with a pause between two and every answer kept.
`water` is `sea` when Overpass finds the beach's outline (or point) within 1 km of `natural=coastline`; two beaches of the same name closer
than 1.5 km are one (the names compared on the letters of every script, Greek included). A beach that is not by the sea and is drawn as an
outline is left out when OpenStreetMap has no water within 150 m of it (one more question a country, by the identifiers); one that is a point
only is kept. The OpenStreetMap areas of the United Kingdom, the
Netherlands and Norway hold territories that have an ISO 3166-1 code of their own (islands of the Caribbean and of the South Atlantic, Svalbard and Jan Mayen): their
places are left out, not given the country's code. The lifts of an area are the OpenStreetMap lifts whose middle is inside it, whatever country they stand in; `foot_m`
and `top_m` are the ground at their ends in the **Copernicus DEM GLO-90** (a surface model at 90 m), read through the elevation endpoint of
an Open-Meteo server of our own, 100 points a question. A place the files of France hold is not written again. The surf spots of
OpenStreetMap (`sport=surfing`) are counted by the build and **not served**: the surf verdicts are not extended outside France, because
their swell comes from Open-Meteo's free API, `forbidden` for a commercial use in `app/commercial.py`.

## Activities (verdicts of ours on the surf forecast, the tide and the coastal warnings)

`GET /v1/activities/{id}?days=&wind_min_kn=&wind_max_kn=` (`app/services/activities.py`, [ADR 0016](decisions/0016-activity-verdicts-from-rules-of-ours.md))
gives, for a surf spot, a verdict hour by hour from the current hour for 1 to 3 days (default 2) for `surf`, `kite` (kite, wing, windsurf),
`boat` and `shore_fishing`. **It asks no provider of its own**: the swell and the wind are the two answers the surf page reads
(`surf.fetch`), the sunrise and sunset are in the wind answer, the tide is computed (`tides.tides_at`), and the warnings are
`VigilanceService.for_point`, the cached ones of `GET /v1/vigilances` (`tests/test_activities.py` counts the requests).

`GET /v1/activities/overview?wind_min_kn=&wind_max_kn=` (`app/services/activities_overview.py`) is the same thing for every spot at once. It
reads the two every-spot answers of `GET /v1/surf/overview` (`SurfForecastCollector.fetch_all("swell")` and `("wind")`, the same cache entries,
so **no request is added to a provider**), and asks `for_point` once per spot, kept five minutes (a failing source leaves that spot's
`warnings` at `unknown`; nothing is capped there, and the failure is asked again at the next call). The answer is worked out once per hour,
five minutes and wind range (`tests/test_activities_overview.py` counts the calls).

**Every threshold is ours** and is in `rules` of every answer. What is official: the Beaufort scale (in knots, the lower bound of each
force: 1, 4, 7, 11, 17, 22, 28, 34, 41, 48, 56, 64), the colour of an official warning, and the SNSM's advice on the coefficient (100 and
over is a danger). A verdict is `good`, `possible` or `poor`, the lowest of the criteria of the hour; a criterion whose value is unknown
counts for nothing and is shown with a `null` verdict, except the one an activity cannot be judged without (the wind for the kite and the
boat, the low water and the wind for the shore fishing), which makes the verdict `null`.

| Activity | Criterion | `good` | `possible` | `poor` |
| --- | --- | --- | --- | --- |
| `surf` | share of the points of the surf rating | 75 % and over | 50 % and over | less (`null` with fewer than 3 criteria scored) |
| `surf` | `swell_height` (primary swell) | | | under 0.5 m or 4 m and over (0 points), whatever the other criteria give |
| `kite` | `wind` against the range asked for (default 12 to 25 kn) | within it | within 3 kn of it | further |
| `kite` | `gust_gap` (gusts minus mean wind) | 5 kn or less | 6 to 8 kn | more |
| `kite` | `wind_direction` | onshore, cross-shore | offshore (from the land) | |
| `boat` | `wind_force` (Beaufort of the mean wind, knots rounded) | 4 or less | 5 | 6 and over |
| `boat` | `gust_force` (Beaufort of the gusts) | 5 or less | 6 to 7 | 8 and over |
| `boat`, `shore_fishing` | `sea_height` (significant wave height) | under 1.25 m | under 2.5 m | more |
| `shore_fishing` | `low_water` (middle of the hour before a low water) | within 2 hours of it | | outside |
| `shore_fishing` | `coefficient` (estimated, of the tide that falls to that low water) | 70 to 99 | 50 to 69, and 100 and over | under 50 |
| `shore_fishing` | `wind_force` | 5 or less | 6 | 7 and over |

**The day**: `verdict` is the best verdict among the daylight hours of the next 24 hours (a night hour is never the day's verdict);
`best_slot` the longest run of consecutive daylight hours at that verdict, the first on a tie, none when it is `poor`; `detail` the criteria
of the first hour of the slot, else of the first daylight hour. Without the wind answer there is no daylight, so no verdict of the day.
**The warnings** of phenomenon `coastal` (in France the wave-submersion vigilance), not cancelled, cap the hours they overlap: red makes
every verdict `poor` (`vigilance.red`), orange keeps `boat` and `shore_fishing` at `possible` at best (`vigilance.orange`). When no source
answered for the spot or the call failed, `vigilance.status` is `unknown`: nothing is capped, and an empty list is not "nothing to fear".
**The tide** is `tide.extremes` (high and low waters) and `tide.coefficients_estimated`, as `GET /v1/tides`; where the model has no cell
near the spot or does not reach the dates, `tide` is `null` and `shore_fishing` is `available: false`.

## Tides (computed; REFMAR to correct them, Kartverket and NOAA CO-OPS for the official prediction)

`GET /v1/tides` and `GET /v1/tides/coast` compute the tide: the sum of 34 cosines, from the constants of the FES2022b cells near
a coast and a table of the astronomical arguments, both in `app/data` ([ADR 0015](decisions/0015-tides-from-a-global-model.md) and
[ADR 0105](decisions/0105-tides-fes2022b-and-refmar-harmonics.md), `app/services/tides.py`). Where a validated REFMAR
gauge covers the point, `GET /v1/tides` (not `/coast`) takes the constants of that gauge (`tides-harmonics-fr.json.gz`). The model costs no call and no quota, whatever the number of clients. **One exception**: `GET /v1/tides?correct=true` (not `/coast`, and not by default) corrects the model
with the gap that the nearest REFMAR tide gauge (SHOM, Licence Ouverte 2.0) measured, when there is one within 50 km
([ADR 0017](decisions/0017-tide-corrected-by-the-nearest-gauge.md), `app/services/tide_correction.py`, `app/collectors/refmar.py`):

| What | Cache | Requests |
| --- | --- | --- |
| The raw measures of the last 14 hours of a gauge, `services.data.shom.fr/maregraphie/observation/json/{id}?sources=1` (one value a minute; its newest value was 3 to 20 minutes old when read on 2026-11-08) | 15 minutes per gauge (the correction fades over 12 hours, so a quarter of an hour changes it by millimetres); the last answer is served when REFMAR fails | One per gauge per quarter of an hour, whatever the number of clients, and only for a gauge a client asked a corrected tide of: at most 11 gauges, 1,056 a day. No published quota; counted in `/v1/health` like the others (`shom_refmar`) |

`app/data/refmar-stations.json`: the 11 gauges with their datum offset against the model, built by `tools/measure_tide_correction.py`.

**The official prediction**: `GET /v1/tides?prediction=official` (not `/coast`, and not by default) serves, where a national service
covers the point, its own tide prediction in place of the model ([ADR 0073](decisions/0073-official-tide-predictions-where-open.md),
`app/services/official_tides.py`, `app/collectors/kartverket_tides.py`, `app/collectors/coops_tides.py`). The window read is fixed for a
UTC day (from the day before to 9 days after), so that neither `days` nor `interval_minutes` is in a cache key:

| What | Cache | Requests |
| --- | --- | --- |
| **Kartverket** (`kartverket_tides`), for a point in the boxes of Norway: `vannstand.kartverket.no/tideapi.php?tide_request=locationdata&refcode=msl&tzone=0` at the position snapped to 0.01 degree, `datatype=pre&interval=10` (about 100 KB for the window) and `datatype=tab` (about 3 KB) | A UTC day per position (the window moves at midnight UTC); a position outside its zones a day too | Two per position asked a day (one when it is outside the zones). No published quota; a ceiling of ours, 2,000 a day with `kartverket_sea_level` |
| **NOAA CO-OPS** (`coops_tides`), elsewhere: the prediction stations, `api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=tidepredictions` (about 2 MB, 1,260 harmonic stations of 3,502 on 2026-11-30); the nearest harmonic station within 10 km, `api/prod/datagetter?product=predictions&datum=MSL&units=metric&time_zone=gmt`, `interval=6` (about 90 KB) and `interval=hilo` (about 2 KB) | The list a week; a UTC day per station | The list once a week and two per station asked a day. No published quota; a ceiling of ours, 2,000 a day with `coops_sea_level` |

| What | Where it comes from | Cost |
| --- | --- | --- |
| `tides-fes2022b.npz` (9.1 MB) and `tides-fes2022b-ocean.npz` (1.6 MB): the constants of FES2022b near the coasts, and on the open ocean for the map | Described file by file in [`app/data/README.md`](../app/data/README.md) | Read once |
| `tides-harmonics-fr.json.gz` (26 KB): the constants of 64 REFMAR gauges, 49 constituents each | [ADR 0105](decisions/0105-tides-fes2022b-and-refmar-harmonics.md) | Read once |
| `tides-arguments.npz` (0.2 MB): the nodal factor and the phase of the 50 constituents every 10 days, 2024 to 2045 | `tools/build_refmar_harmonics.py`, with pyTMD 3.0.9 (FES nodal corrections) | The API answers 422 outside these years: rebuild before 2045 |
| `tides-calibration.json`: per REFMAR station, the amplitude and the delay of the tide, kept only where they reduced the error on data not used to fit them | `tools/calibrate_tides.py`: raw minute observations (`sources=1`) from 2026-03-01 to 2026-10-27, 16 days a request (31 allowed), requests 1.5 s apart, about 15 a station, cached, run by hand; nothing at run time | No longer applied while harmonic stations are bundled (ADR 0105) |

- **Checked against pyTMD** by the build tool (7 places, 2026, 2035 and 2044: 3.9 mm at most) and by `tests/test_tides.py` (a fixture of
  pyTMD's own prediction).
- **The correction measured** by `tools/measure_tide_correction.py` from the same downloads ([report](measurements/tide-correction-2026-11.md)).
- **Measured against the sea** by `tools/measure_tides.py`, which asks REFMAR (one request per 16 days per tide gauge) and NOAA CO-OPS
  (two per station) once and keeps the answers in a cache folder ([report](measurements/tides-2026-10.md)). The API never asks them.
- **Answers**: `Cache-Control: public, max-age=300`. `/v1/tides` computes the curve every minute over the window and a day around it
  (a few tens of milliseconds); `/v1/tides/coast` computes at most `limit` cells every 5 minutes over 39 hours, and keeps the 64 last
  answers for five minutes. `/v1/beaches/tides` works out the beaches that face the open sea together once every six hours (about a second, a few
  seconds after a start, while it matches the beaches to their cells) and serves the answer kept (420 KB, 110 KB compressed). Its
  `tide_without_waves` names the beaches and bathing sites whose waves are not known and where the tide holds all the same, from the shape of
  the IGN's coastline (`tools/build_tide_reach.py`, [ADR 0139](decisions/0139-the-tide-without-the-waves.md)).

## The sky: solar eclipses

`GET /v1/sky/eclipses`, `GET /v1/sky/eclipses/{date}` and `GET /v1/sky/eclipses/{date}.geojson`. **No request at run time**: NASA's catalogue
and Besselian elements of the 224 solar eclipses of 2001 to 2100 are bundled (`app/data/solar-eclipses.json.gz`, 31 KB), built once by
`tools/build_eclipses.py` from the Five Millennium Canon's table (the list, NASA's type codes) and the Besselian elements page of each
eclipse (the elements, delta-T, gamma, magnitude, greatest eclipse: the values NASA's path tables and maps use; the canon's file was made in
2006 with an older delta-T, 76.0 s for 2027 against 71.7 s on the page, which moves every time by 4 seconds). The delta-T Vigie uses
is not NASA's but the IERS's, measured, predicted or extrapolated, and the times are UTC (`app/data/eclipse-delta-t.json`, written once a
year by `tools/eclipse_delta_t.py` from `finals2000A.all`, 3.8 MB; [ADR 0061](decisions/0061-eclipse-clouds-and-delta-t.md)): against the
IMCCE, the contacts went from 1 to 16 s early to within 2 s ([the measure](measurements/eclipse-imcce.md)).

| What | How | Cache | Requests |
| --- | --- | --- | --- |
| The list (`/v1/sky/eclipses`) | NASA's values; with a place, its local circumstances for each eclipse, worked out from the elements (Explanatory Supplement, Meeus) in a thread | none needed (a few milliseconds an eclipse) | none |
| One eclipse (`/v1/sky/eclipses/{date}`) | The same, the disc at 60 instants from the first contact to the last, and the clouds of the hour of the maximum | none | **Only** when the maximum is within the next 48 hours: the hourly cloud cover of the daily Open-Meteo request (MET Norway when it fails), the same one as `/v1/point` and the aurora, shared for the same cell. |
| Its clouds further ahead (`here.clouds_ensemble`, `here.clouds_past_years`; `open_meteo_eclipse_clouds`) | Within 14 days of the maximum, the cloud cover of the 51 members of the ECMWF ensemble at the nearest whole hour (Open-Meteo Ensemble API, `start_hour` = `end_hour`); at any date ahead, the same hour, the one before and the one after, on the 15 days around the date in each of the last ten years (ERA5, Open-Meteo Historical API, one request with a date range per "location"). Counted by Vigie: share at 25 % or less, at 75 % or more, median, 10th and 90th percentiles. | the ensemble 6 hours (two runs a day), the past years 30 days, a 0.25-degree cell (the grid of both models) | Only for one eclipse at one place before it, side by side: 5.1 calls (51 members over 10, as Open-Meteo counts its 40-member default request as 4.0) and 10.7 calls (ten 15-day windows) of the shared Open-Meteo quota. |
| The map (`.geojson`) | A 0.5-degree grid of the share hidden (bands, levels ours), the umbra's footprints every 20 s (path), the axis every 30 s (central line), drawn in a thread in about 0.7 s | the last 4 maps, in memory | none |

The method and its check against NASA's path table of 2027-08-02 (0.2 s on the times, 0.12 km on the limits) and against astronomy-engine:
[the measure](measurements/eclipse-2027-08-02.md).

## The sky: the Moon over a point

`moon` of `GET /v1/point` with `compact=false` (none in the compact answer). **No request**: the passes of the Moon over the place, from the
day before to 15 days ahead, are computed by Vigie with `astronomy-engine` (MIT, as the Sun and the Moon of the aurora), at sea level,
refraction included, in a thread (about 25 ms for 16 passes) and kept for the UTC day per place rounded to 0.01 degree (a few seconds on
the times; the cache is in memory, 512 places). A pass is keyed by its transit (the meridian): its rise is searched backwards and its set
forwards, each within 0.7 day, so that a pass that ends the next day is one pass and a day without a rise or without a set needs nothing
special; a transit under the horizon is no pass, a Moon still up 0.7 day away has no rise or no set (`null`, far north or south). At the
transit: its height, its lit fraction, whether it grows, and the side it is lit from as seen from the place (`bright_limb_deg`, degrees
clockwise from the top of the disc: Meeus' position angle of the bright limb, ch. 48, turned by the parallactic angle, 0 or 180 degrees at
the transit), so that a drawing shows it as it is seen, on the right for a waxing Moon in France, on the left in New Caledonia.

Checked against Meeus' short series of the Moon (Astronomical Algorithms, ch. 47) over 2027 at five places (Biarritz, Lille,
Pointe-à-Pitre, Saint-Denis of Réunion, Nouméa; 353 passes each): rise and set within 0.7 minute, height at the transit within 0.1 degree,
lit fraction within 0.1 point (`tests/test_moon.py` keeps one pass of each and the days without a rise or a set).

## Travel advice

The travel advice of five foreign ministries (`app/collectors/travel.py`; licences and credits in [`SOURCES.md`](../SOURCES.md), "Travel
advice"). Each ministry is read **as a whole**: one answer (or a few) holds every destination, so the cost does not grow with the
destinations or the clients.

| Source | What is read | How often, and why | Requests |
| --- | --- | --- | --- |
| **FCDO** (`travel_gb`), GOV.UK Content API | The index (`/api/content/foreign-travel-advice`, 300 kB, `ETag`), then **only the pages whose version is newer than the one kept** (`/api/content/foreign-travel-advice/<page>`, about 66 kB each; the index and the page carry the same date, checked on the 226 pages on 2026-10-28). | The index every hour, conditionally (a `304` when nothing changed). The pages kept survive a restart (table `travel_pages`), so the 226 pages (15 MB) are read once in the life of a database, one after the other, 0.2 s apart (the Content API allows 10 a second). | 24 index requests a day (mostly `304`) and the changed pages: 6 in the 24 hours before 2026-10-28 20:48 UTC, 35 in the 7 days (about 0.4 MB a day). |
| **Department of State** (`travel_us`) | `cadataapi.state.gov/api/TravelAdvisories`: every advice with its text (490 kB, 103 kB gzipped on the wire). | Every hour; the answer has no validator (`Cache-Control: no-cache`): read whole. | 24 a day, about 2.5 MB on the wire. |
| **Global Affairs Canada** (`travel_ca`) | `index-updated.json` (195 kB, `ETag` and `Last-Modified`): every destination and its level in English and French. The text of one destination, `cta-cap-<code>.json` (283 kB for Mexico: it also holds the embassies), **only when that destination is asked for**. | The index every hour, conditionally. A destination's text six hours, then conditionally. | 24 a day (a `304` when nothing changed), plus one per destination asked for per 6 hours. |
| **Smartraveller** (`travel_au`) | `destinations-export`: every destination with its texts (298 kB, 52 kB gzipped; regenerated every 15 minutes, `ETag`). | Every hour, conditionally. | 24 a day when on; **off by default** since 2026-11-22 (`VIGIE_ENABLE_SMARTRAVELLER=1`): the protection of its server answers neither the TLS client of the image nor the addresses of hosting providers. |
| **NederlandWereldwijd** (`travel_nl`) | `/v2/.../traveladvice?output=json&rows=200`, then `offset=200`: every destination with its summary "In het kort" (177 kB and 25 kB; no validator). The page of one destination is not read: the summary is the text served. | Every hour. | 48 a day. |

**The rhythm of the sources.** The recorded answers of 2026-10-28 (versions dated in the last 24 hours / 7 days): the FCDO 6 / 35, Canada
6 / 27, Smartraveller about 7 / 20 (its dates have no time zone), the Netherlands 1 / 25, the Department of State 0 / 13. An advice
stays for weeks: an hour of delay is the trade-off (`TTL_S`).

### Which country an advice is about

Each ministry names its destinations its own way; the conversion to ISO 3166-1 alpha-2 is ours (`app/collectors/travel_codes.py`):
the Department of State's `Category` is a FIPS code (`IZ` is Iraq), so the alpha-3 in the address of the advice is read
(`destination.irq`); the FCDO and Smartraveller give a page name only, looked up in a table of their pages; Canada gives alpha-2 (and
`PT-20`, the Azores, and `IC`, the Canary Islands, which become Portugal and Spain); the Netherlands give alpha-3 (and `XKX`, `BQ-BO`,
`BQ-SA`, `BQ-SE`). The alpha-3 table is the UN M49 list, plus `TWN` and `XKX`. A destination no table knows is **not placed**, never
guessed. An advice about a part of a country (the American "Gaza" and "The West Bank", the Canadian "Azores") is an advice of that
country under its own title; a page about several territories (the FCDO's "Cook Islands, Tokelau and Niue") is the advice of each.
Three codes have no border in `app/data/countries.geojson.gz` (Bonaire, Sint Eustatius and Saba `BQ`, Svalbard and Jan Mayen `SJ`,
Tokelau `TK`): their advice is served, and cannot be drawn.

### The levels, and the common scale (ours)

Each ministry's level is served in its own words (`level_texts`) and, where its scale is numbered or ordered, as its step (`level`, 1 to 4):

| Ministry | Step 1 | Step 2 | Step 3 | Step 4 | Where it is read |
| --- | --- | --- | --- | --- | --- |
| Department of State | Level 1: Exercise Normal Precautions | Level 2: Exercise Increased Caution | Level 3: Reconsider Travel | Level 4: Do Not Travel | The title of the advice (`Iraq - Level 4: Do Not Travel`) |
| Global Affairs Canada | Exercise normal security precautions | Exercise a high degree of caution | Avoid non-essential travel | Avoid all travel | `advisory-state` 0 to 3, worded in `advisory-text` (English and French; "(with regional advisories)" added when `has-regional-advisory` is 1) |
| Smartraveller | Exercise normal safety precautions | Exercise a high degree of caution | Reconsider your need to travel | Do not travel | `field_overall_advice_level` (any other words: no step) |
| NederlandWereldwijd | groen | geel | oranje | rood | The summary's own sentence ("De kleurcode van het reisadvies voor Réunion is groen."), only when the summary names a single colour: 155 of 226 on 2026-10-28; the others name several (a colour per region), and get no step for the whole destination |
| FCDO | (no numbered scale) | | | | `alert_status`: `avoid_all_but_essential_travel_to_parts`, `avoid_all_travel_to_parts`, `avoid_all_but_essential_travel_to_whole_country`, `avoid_all_travel_to_whole_country`, or none |

**The common scale** lets the ministries be compared. It is ours, it is **not an official level**, and every advice that carries it says so
(`common_min`, `common_max` in `derived`): 1 normal precautions, 2 increased caution, 3 avoid non-essential travel, 4 avoid all travel.
The four numbered scales above map step for step. The FCDO's statuses give a range, because it has no step for "normal" or "caution":
against all travel to the whole country is 4; against all but essential travel to the whole country is 3; with no status for the whole
country, 1 to 2 when there is no status at all, and **1 up to the strictest status for parts** otherwise (a status for parts says nothing
of the rest of the country: in Ukraine, on 2026-10-28, the two statuses for parts cover the whole map). A Dutch advice that names several
colours, a level of words no table knows, and an unknown FCDO status give no common step (`null`).

### Health threats (ECDC)

`app/collectors/health.py` reads three RSS feeds of the ECDC, each the ten latest items: the epidemiological updates
(`taxonomy/term/1310`, 6.8 kB), the threat and risk assessments (`1295`, 9.0 kB) and the weekly Communicable disease threats report
(`1505`, 8.9 kB). Each answers `ETag` and `Last-Modified` and a conditional request was answered `304` (measured on 2026-10-28). They
are asked **every hour, conditionally**: 72 requests a day, mostly `304`. The ECDC publishes a report a week (on Fridays) and a few
updates and assessments a month (on 2026-10-28 the ten latest updates spanned seven months): an hour of delay is the trade-off. An
item keeps the ECDC's title, summary (HTML, as given), date and link. **The countries of an item are ours**: the feeds name none, so
`app/services/health.py` looks for the English names of the countries (those of `app/data/countries.geojson.gz`, and the few other
names of `ALIASES`) in the title and the summary, whole words with their capitals, the longest first ("Guinea-Bissau" is not
"Guinea"); `countries` is listed in `derived`.

### Health threats (CDC)

`app/collectors/health_cdc.py` reads one RSS feed of the U.S. CDC, its Travel Health Notices
(`https://wwwnc.cdc.gov/travel/rss/notices.xml`): the 25 latest notices, 22.2 kB, **5.0 kB compressed** (measured on 2026-12-01). It
answers **no `ETag` and no `Last-Modified`** (`Cache-Control: no-cache`), and a request with `If-Modified-Since` was answered `200`
with the whole body: nothing can be asked conditionally today, so the collector sends a plain request, and would use a validator if
the server one day gave one (a test pins it). The CDC adds a few notices a month (the 25 latest span 18 months, six are dated in
the four weeks before 2026-12-01): the feed is asked **every 6 hours**, so **4 requests and about 20 kB on the wire a day** (89 kB
decoded), whatever the number of clients; six hours of delay is the trade-off. It is the least that the source's rhythm allows;
the recorded answer is `tests/fixtures/health/cdc_notices.*`. The feed answers `Content-Type: text/html` for an XML body: the body
is parsed whatever its type says.

**What is kept of an item: its title as given, the level (1 to 4, read from the `Level N` that starts the title: nothing is
guessed when a title has none), its date and its link. Never the `description`**: it is not read, not kept, not sent, because the
CDC says some material of its sites belongs to third parties and a notice does not mark which (`SOURCES.md`). The CDC's own words
for each level (1 "Practice Usual Precautions", 2 "Practice Enhanced Precautions", 3 "Reconsider Nonessential Travel", 4 "Avoid
All Travel") are those of its notices page, read on 2026-12-01. The level is the CDC's scale of 1 to 4, not the ministries' (it is
not compared with them). **The countries of a notice are ours**: the feed names none, so `app/services/health.py` looks for the
English names of the countries in the title only, like for the ECDC; `countries` and `level` are listed in `derived`.

## Call volume

NASA FIRMS adds nothing when nobody asks the fire routes, and with someone asking 86 requests and about 56 MB a day at the refresh of an hour, with no key and no transaction (the first version cost 60 world reads, 2,160 transactions and about 170 MB: see "Active fires").

The services of the WMO registry add, per service that is read, 240 requests a day (a conditional request each 6 minutes), documents
once each and the registry once a day: 2,010 requests and 10.6 MB a day for the 7 services read by default, 36,924 and 51 MB with
`VIGIE_WMO_SOURCES=all` and a followed point in each of the 94 countries (see "The services of the WMO registry").

A refresh happens only when someone asks after the TTL, so the calls per day of a cell are
`86400 / TTL` at most, whatever the number of clients. With the TTLs above, per cell and per day:
at most 96 "now" requests of the forecast (15 minutes) and 24 daily ones (1 hour), 24 air quality
calls (1 hour), 24 marine calls (1 hour) and 4 river discharge calls (6 hours). A GPS position adds
those calls (marine and river discharge when requested); two positions in the same cell share them.
The hazard feeds add one call per feed per TTL (at most 1,440 a day for USGS and EMSC, which have the
shortest TTL; the scheduler alone refreshes them every 90 s, 960 a day; the felt earthquakes of EMSC, 300 s, at most 288 a day and about 0.8 MB, 2.8 kB each as recorded on 2026-12-01). `GET /v1/earthquakes` (the earthquakes near a position, read by the Home Assistant integration at each poll) reads the same feeds behind the same cache and the history in SQLite: it adds no call, whatever the number of clients, and asks no weather provider. The storm and tsunami sources add one conditional call per cache lifetime: tsunami.gov 960 a day from the scheduler (1,393 with 1,000 clients; all but the first a `304` of 239 bytes) the NHC 240 (286) and the JTWC 138, plus a document per new bulletin, a bundle per new advisory and a text per new JTWC warning (see "Storms and tsunamis"). The official warnings add one call per MeteoAlarm feed per 180 s, only for the countries that are needed
(320 a day per feed when the scheduler keeps it fresh; none for the NWS, whose answer is the hazards' own), and the national services one call per cache lifetime of their own for the countries that are needed (DWD 480 a day, mostly `304`; ECCC and MetService 240; Vigicrues 88 looks at an image and 4 reads of the flow on a calm day, 240 and 4 in a flood; see above). [`run.md`](run.md#calls-to-the-providers) gives the calls
a day measured by a simulation of 1,000 clients on 50 points, before and after the TTLs, grids and
budget.

### Weight of the Open-Meteo calls

Open-Meteo counts "API calls", not HTTP requests: one that asks for more than 10 variables or more
than 2 weeks of data counts as several, with fractional counts
([pricing](https://open-meteo.com/en/pricing): "a request for 2 weeks of data with 15 weather variables
will be calculated as 1.5 API calls"; [blog](https://openmeteo.substack.com/p/weather-data-for-multiple-locations):
weight = locations x days / 14 x variables / 10, the variables being the sum of the hourly, daily and
current ones). The API applies `max(1, variables / 10) x max(1, days / 14)` per location
(`app/collectors/weights.py`; the 15-minute variables are counted too, which can only over-estimate).
The limit of 10,000 calls a day is a limit on this weight, not on the number of requests.

Open-Meteo multiplies the variables of a request by the number of models before it computes the weight (in its source,
`ForecastapiController.swift` and `ForecastApiResult.swift`, `calculateQueryWeight`): the two temperatures of eight models weigh 1.6, not 1.0
([ADR 0010](decisions/0010-forecast-model-blend.md)). The rule does the same (a request with no `models` is one model, `best_match`). Every
request of the API names one model at most: the forecast asks for `best_match`, and in the Netherlands and the west of Germany for DWD ICON-D2 by its name as well, in a
request of its own that weighs what the same request of `best_match` weighs ([ADR 0071](decisions/0071-icon-d2-named-in-the-netherlands.md)).
The chance of rain of France is asked of ECMWF by its name too, of a self-hosted instance only: it never weighs on the quota of the public API
([ADR 0119](decisions/0119-the-european-chance-of-rain-in-france.md)).

| Request | Variables | Days | Weight |
| --- | --- | --- |
| Forecast, as one request (before) | 10 current + 1 15-minute + 7 daily = 18 | 10 | **1.8** |
| Forecast, "now" part (after) | 10 current + 1 15-minute = 11 | default | **1.1** |
| Forecast, "daily" part (after) | 7 daily, then 9 daily + 1 hourly (the cloud cover), then 8 daily + 2 hourly (the weather code, by the hour instead of by the day, ADR 0127) = 10 | 10, then 14 | **1.0** |
| Forecast, "hourly" part (`compact=false`, kept 6 hours) | 17 hourly, then 18 (the freezing level), then 17 again and GFS's freezing level in a request of its own, one per cell (ADR 0103) | 72 + 24 hours, then 14 days + 24 hours, then 14 days + 48 hours (the whole of yesterday, ADR 0141) (the rain of `rain_hourly`, the clouds and the radiation of `sky_hourly`, the temperature of `temp_hourly`, the weather code of `code_hourly`); the freezing level 78 + 24 hours | 1.7, then 1.8, then **1.7 + 1** |
| Air quality | 6 current | default | 1.0 |
| River discharge | 3 daily | 7 | 1.0 |
| Marine | 9 current | default | 1.0 |

The forecast is the only request over 10 variables (the hourly part of `compact=false` aside). Every one of its 18 variables is used (the
frame or the JSON routes), so none was dropped: bringing one request to weight 1.0 would have cost 8
fields. Splitting it does not lower the weight of one refresh of both parts (fractional counts: 1.1 + 1.0 =
2.1 instead of 1.8), but the two parts are refreshed at their own pace: the current
conditions and the 15-minute rain every 15 minutes (11 variables), the daily forecast every hour
(10 variables, 14 days). Per cell and per day: 96 x 1.8 = 173 before, 96 x 1.1 + 24 x 1.0 = 130
after (-25%) at the same freshness of the current conditions. A cell of the Netherlands costs twice that (260, and 2 x 4 x 1.8 = 14.4
for the hours of `compact=false`): each part is asked of `best_match` and of ICON-D2, with the same lifetimes.

### Call budget

Every request the API sends to a provider's own API is counted (calls, and weight for Open-Meteo) over a sliding window of 24
hours and reported by `GET /v1/providers` (`calls_24h`, `weight_24h`, `quota`). A request to the self-hosted Open-Meteo instance is
not: it is ours and outside the public quota, so it is counted apart (`self_hosted.calls` of the health, since the start, and the
series `vigie_api_open_meteo_self_hosted_calls_total`), and a source that the instance answers alone shows `calls_24h` 0 while it
works. Counted in `calls_24h` those reads (about 57,000 on 2026-12-18) would be several times the daily budget of the public API
and would make it refuse the requests it is asked as a fallback. The same holds for the map of the rain of the next six hours when
the gateway holds the step: no request goes to the portal, so none is counted; the steps are counted apart by where they were read
(`vigie_api_rain_nowcast_frames_total{source="gateway|portal"}`). A provider that
**publishes a quota** also has a budget; the quotas are declared in one place,
`app/collectors/budget.py` (`QUOTAS`), and listed with their source page in [`SOURCES.md`](../SOURCES.md):
Open-Meteo (one quota for its four APIs: forecast, air quality, river discharge, marine), MET Norway,
RainViewer and ECCC (a usage-policy line of 86,400 requests a day: a threshold to tell ECCC about, kept as a limit all the same) have one. NASA FIRMS has one too for its area API, in transactions: 5,000 in 10 minutes, and a world read of a day weighs 36 (this API reads that API only as a fallback, with a key; the static files weigh nothing). NOAA NWS has a limit that "is not public information", and USGS, EMSC, GDACS,
USGS Volcano, NOAA SWPC, the NHC, the JTWC, the tsunami centres, MeteoAlarm, the DWD, MetService and Vigicrues publish none: no budget for them (**not verified**), their calls are only counted. Of the travel advice sources, the GOV.UK Content API publishes one (10 requests a second per client, `travel_gb`); the four others publish none that was found, and neither do the ECDC (`health_ecdc`) nor the CDC (`health_cdc`). The services of the WMO registry publish none either; the set has a ceiling of 50,000 requests a day (`wmo_swic`), which is ours and not a published limit.

The budget lets through 90 % of each limit (`VIGIE_BUDGET_FRACTION`): a margin for another program on
the same IP address and for the difference between this count and the provider's. A request that
would exceed it is **not sent**: the collector serves its cache, even expired, and the responses that
carry that data say so (`weather_source` ends with `(stale cache)` and `weather_fallback_active` is
true; `stale: true` and `fetched_age_s` on `air_quality`, `flood_risk` and `marine`; `current_age_s` and `daily_age_s` in
`/v1/point`). An expired answer stands for now for 6 hours at most, the ceiling of the hazards: past it `current` is null and a warning of
the sea or the air no longer raises `local_alert_level`. Past 24 hours the blocks of the air, the rivers and the sea are null. The days to
come are kept whatever their age, the days that are over never. These ceilings are ours. With nothing cached the data is
unknown. The weather is the exception: MET Norway is asked first (no daily quota, 20 requests a second),
and the expired Open-Meteo entry is served only when MET Norway has no fresh answer; air quality, river
discharge and marine have no relay and keep their expired entry, marked stale. The budget frees itself as the window
slides, and a refused request is not a failure of the provider: the circuit breaker does not see it. One caller behind a proxy
gets at most a fifth of the budget of a provider asked place by place (`VIGIE_CALLER_SHARE`, 65 % of a limit of less than an
hour (40 % for the drought)), with the same answers past it: [`architecture.md`](architecture.md).
The monthly limit of Open-Meteo (300,000 calls) is the daily one over 30 days and is not tracked
separately. A redirect followed by the HTTP client is not counted.

## Avalanche bulletins (CAAML v6, Météo-France BRA and NVE)

Official snow-avalanche bulletins (`GET /v1/avalanches` and `PointResponse.avalanche`) cover only regions whose open-data reuse terms are directly verified:

* **Switzerland and Liechtenstein (`slf_avalanche`, SLF):** `https://aws.slf.ch/api/bulletin/caaml/en/geojson` (CC BY 4.0, [SLF Data Service](https://www.slf.ch/en/services-and-products/slf-data-service/)). Daily at 17:00 CET/CEST (with 08:00 updates in winter when danger ≥ 3 and unscheduled updates on significant snowfalls). Each GeoJSON feature embeds its warning-zone polygon directly and covers Swiss `CH-*` micro-regions plus Liechtenstein (`CH-3311`).
* **Euregio Tirol, Südtirol, Trentino (`euregio_avalanche`, Avalanche.report):** `https://static.avalanche.report/bulletins/latest/EUREGIO_en_CAAMLv6.json` (CC BY 4.0 DEED, [Avalanche.report Open Data](https://avalanche.report/content/more/open-data/en.html)). Matched offline against 108 EAWS micro-region polygons bundled in `app/data/eaws-euregio-regions.geojson.gz` (CC0 1.0 Universal, `gitlab.com/eaws/eaws-regions`).

* **French massifs (`meteofrance_bra`, Météo-France BRA):** `https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA?id-massif=<code>&format=xml` (Licence Ouverte 2.0, [dataset](https://www.data.gouv.fr/datasets/archive-des-bulletins-avalanches), a key in `VIGIE_METEOFRANCE_API_KEY` sent in the `apikey` header). The 35 massifs (Alps `1`-`23`, Corsica `40`-`41`, Pyrenees `64`-`74`) are matched offline against `app/data/meteofrance-bra-massifs.geojson.gz` (`tools/build_bra_massifs.py`), so a point costs at most one request, for its own massif, cached 30 minutes (35 distinct requests at the very most, far under the 50 a minute of the plan). The XML dates carry no zone: they are Paris time and are converted to UTC. The bulletin keeps Météo-France's French text with its line breaks; the EAWS label of a level and the problem type of a typical avalanche situation (`SitAvalTyp`: `1` new snow, `2` wind slab, `4` wet snow checked on live bulletins, `3` persistent weak layers and `5` gliding snow **not confirmed**, `6` "no prevailing situation" ignored) are derived. The weather table, the snow cover and the fresh snow of the bulletin are served too (`massif_weather`, `massif_snow_cover`, `massif_fresh_snow`; the three were in each of the 35 bulletins of 31 December 2026), as Météo-France's [description of the file](https://donneespubliques.meteofrance.fr/client/document/descriptif_bulletinrisqueavalanche_formatxml_20231026_309.pdf) defines them: the wind (km/h) at two altitudes of the massif, the 0 °C isotherm and the rain-snow limit every 6 hours (`-1`, dry weather, is null); the start of the continuous snow cover and the depths (cm) by altitude on the north and the south slopes; the range of fresh snow (cm) from 06:00 UTC to 06:00 UTC, four days analysed and two forecast. They are values for a whole massif, never for a piste or a resort. Not said by the source, so **not confirmed**: whether the wind is a mean or a gust, and whether the date of a fresh snow is the start or the end of its 24 hours. A limit of `0` (seen on a slope without snow) is null, and so is any value that is missing or impossible. Without the key the source is off (`disabled_sources` of `GET /v1/health`) and a point inside a massif answers `status: unavailable` rather than `outside_coverage`.

* **Norway and Svalbard (`nve_avalanche`, NVE, varsom.no):** `https://api01.nve.no/hydrology/forecast/avalanche/v6.3.2/api/Warning/All/2/<today>/<tomorrow>` (the Norwegian Licence for Open Government Data, NLOD, with the credit "Varsler fra Snøskredvarslingen i Norge og www.varsom.no", [API documentation](https://api.nve.no/doc/snoeskredvarsel/); NVE names no version of the licence, and 2.0 is the latest on [data.norge.no](https://data.norge.no/nlod/en/2.0)). One request answers the warnings of the 46 forecast regions for the two days, in English (`2`), about 130 KB in winter: it is the only request, for the whole of Norway, cached 30 minutes (the answer has no `ETag`), asked only when a client asks for a point in one of the regions; no quota is published. The region of a point is found offline with NVE's own outlines, `app/data/nve-avalanche-regions.geojson.gz` (`Region/0` of the same API, under the same licence; `tools/build_nve_regions.py`); a region of the outlines that NVE's answer does not name gives `status: unavailable`, and `tools/check_live_feeds.py` fails when the regions change. **Rhythm:** a warning a day for each region, written the afternoon before (the warnings of 10 March 2026 were published at 15:34 Norwegian time on 9 March, those of 11 March on the afternoon of 10 March); the 24 "A" regions had a warning both days of the recording of March 2026, the 22 "B" regions none. A region without a warning answers `RegId` 0 and danger level 0 ("not assessed"): that is no bulletin, and the point is `confirmed_none` (every region on 30 November 2026, before the season). The dates carry no zone: they are Norwegian time (the CAP version of the same warnings says `+01:00` in March and `+02:00` in April) and are converted to UTC; `NextWarningTime` is passed on as `next_update`, as NVE wrote it. The warning of tomorrow, once written, is not served before its day. NVE's words are kept: the English edition translates the main message, the problems, the advice and the mountain weather, and leaves some long texts (the danger, the snowpack, the latest observations) in Norwegian, served as written, never translated. Derived by Vigie: the EAWS label of a level (NVE uses the European scale 1 to 5, [varsom.no](https://www.varsom.no/en/avalanches/about-avalanches/avalanche-danger-scale/)); the problem type of `AvalancheProblemTypeId` (`3` and `7` new snow, `10` wind slab, `30` persistent weak layers, `5` and `45` wet snow, `50` gliding snow; `0` and any other id left out) and `slab` / `loose` of `AvalancheTypeId`; the aspects of `ValidExpositions`, read N, NE, E, SE, S, SW, W, NW (the only order that agrees with seven bulletins whose text names the aspects); the heights of `ExposedHeightFill`, `1` above `ExposedHeight1`, `2` below it, `4` between `ExposedHeight2` and `ExposedHeight1`, each checked against real bulletins (`3` was in none and gives **no height**: not verified). The same warnings reach `GET /v1/vigilances` as CAP alerts of NVE (`warnings_nve`), with the flood and landslide warnings: the two routes keep their own shape.

**Gating and freshness:** The source is chosen offline: SLF (`CH`, `LI`), then Euregio, then a BRA massif, then an NVE region. Coordinates outside `CH`, `LI`, `AT-07`, `IT-32-BZ`, `IT-32-TN`, the 35 massifs and the 46 regions of Norway return `status: outside_coverage` (`PointResponse.avalanche = null`) with zero upstream requests. The CAAML feeds are cached with a 30-minute TTL and conditional `If-None-Match` / `If-Modified-Since` (`304 Not Modified`). Bulletins whose `validTime.endTime` is in the past are treated as expired (`status: confirmed_none`, `max_danger_level: null`) unless `include_expired=true` is passed to `GET /v1/avalanches`. When the source fails and no bulletin of its last answer is in force any more, whether one is in force now is not known: `status: unavailable`, and `PointResponse.avalanche = null`, never `confirmed_none`. Avalanche danger ratings are informative only and never alter `local_alert_level`.

**The regions of a grid cell:** a client that sends the node of its grid cell instead of its position says so with `cell`, the width of the cell in degrees (`0.01` or `0.05`, the grids the API serves, on `GET /v1/avalanches`, `GET /v1/drought` and `GET /v1/point`; ADR 0092). The answer at the node does not change, and `cell_regions` lists every BRA massif and every Euregio micro-region within 0.005 degree of the square of side `cell` around the node, each with its own status, level, bulletins and credit (one cached request per massif, the one Euregio feed). The client finds its own region on the same outlines, with the same rule, and keeps that answer: the API never learns which side of a line the place is on. A region whose bulletin cannot be read is `unavailable` in the list. SLF and NVE regions are not listed.

## Credits

Every block of data carries the credit its source asks for (`attribution` in the JSON responses); the
texts are declared in `app/attribution.py` and quoted, with their wording and what is not verified, in
[`SOURCES.md`](../SOURCES.md). The Vigie API does not render a screen itself, except the supervision
dashboard (`/dashboard`), which ends with the credits of every source and the notice that GDACS alerts are
automatic and do not replace official warnings. The compact frame has no credit field (its contract is
fixed): crediting the sources on the displays is the work of the display repository; whether it does so
was not checked.
