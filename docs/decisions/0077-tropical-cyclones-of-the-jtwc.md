# 0077. The tropical cyclones outside the NHC's basins, from the JTWC

- Status: accepted. Builds on ADR 0005 (tsunamis and storms, the NHC's) and on the one-event-once rule of the hazards (GDACS de-duplication).
- Date: 2026-12-01

## Context

The NHC covers the Atlantic and the eastern and central Pacific. A typhoon of the western Pacific, a cyclone of the Bay of Bengal or of
the Indian Ocean, a cyclone of the south Pacific reached Vigie only through GDACS, which gives a class and a peak wind, a position and
no forecast. The Joint Typhoon Warning Center (JTWC, Pearl Harbor) publishes a warning for each of these storms, as a text of the U.S.
military's message format, listed in an RSS feed.

The JTWC is **not the WMO's regional centre** for these basins (RSMC Tokyo, New Delhi, La Réunion, Nadi and the Australian centres are).
It is the warning centre of the U.S. armed forces. For a person near a storm, the national service is the official source; the JTWC is
what exists, first hand, in one format, for every basin.

## Decision

`app/collectors/jtwc.py` reads `https://www.metoc.navy.mil/jtwc/rss/jtwc.rss` and, for each storm of the western North Pacific, the north
Indian Ocean and the southern hemisphere, the text of its warning (`.../jtwc/products/wp3026web.txt`: `wp`, `io` or `sh`, the number, the
year). The central and eastern Pacific and the "tropical advisories" items (areas to watch, not storms) are ignored.

- **From the text**: the basin letter (W, A, B, S, P), the number, the classification and the name (`SUBJ/SUPER TYPHOON 30W (IN-FA)
  WARNING NR 020//`), the warning number, the position, the maximum sustained wind and the gusts in knots, the forecast positions
  (12 to 120 hours) with their wind and the JTWC's words on the stage, and the minimum pressure when it is given. The warning position is
  dated three hours before the warning is issued; that date is the one kept.
- **The hazard**: category `HURRICANE`, `id` `jtwc_<basin letter><number><year>` (`jtwc_w302026`), `source` `JTWC`, title in the JTWC's words
  (`Super Typhoon 30W (In-fa)`), value the wind in km/h, `has_forecast` true. The level is Vigie's, from the wind, with the NHC's table
  (the JTWC gives none): the attribution says so.
- **The forecast** (`GET /v1/geojson/hazards/{id}/forecast`): `position` points and a `track` line, built by the code of the NHC's
  (`nhc.StormForecast`, `storm_geo`), so a track that crosses the date line is cut the same way. **No cone**: the JTWC publishes none in a
  format read here, and a cone drawn by Vigie from its own error radii would pass for the centre's. The wind radii of the texts are not read.
- **One event, once**: the event key is `cyclone:<name>:<year of the issue>` (the NHC's), `JTWC` joins the first-hand sources, so the level
  and wind of the JTWC win over GDACS's peak for the same storm.
- **Sobriety**: the feed is asked conditionally (`ETag`, `Last-Modified`); a text is read once per warning number, and a text older than the
  feed's number is not kept. A text that cannot be read leaves the storm out (never a position invented), and is asked again after 10
  minutes. The scheduler looks every 630 s with a TTL of 600 s.
- **Licence**: the Products and Services Notice says the information is public and "may be freely distributed or copied". `jtwc` is
  `allowed` in `app/commercial.py`, with the credit in `app/attribution.py` (not endorsed by the U.S. Navy; not the WMO's regional centre).
  Read on an archived copy; see "Not verified".

## Consequences

- One more hazard source (8): `jtwc_storms` in `/v1/health`, in the watch status of a point (`quiet` needs it to answer) and in
  `tools/check_live_feeds.py` (a storm whose text cannot be read fails the weekly check).
- **Consumers of the HURRICANE hazards**, each checked, none changed except where said:
  - `GET /v1/hazards`, `/v1/geojson/hazards`, the hazards of `/v1/point` and the near places: a JTWC storm is a point hazard like the NHC's
    (tested).
  - `GET /v1/events` and the grouping: the key above; a JTWC storm and the same GDACS storm are one event (tested).
  - The forecast route, `has_forecast`: changed (it knows the JTWC ids and says "warning text", not "advisory bundle").
  - The WebSocket and the watched places: they read the same hazards and the same watch status (tested).
  - The embedded frame (`docs/embedded-frame.md`): reads no source by name; nothing to change (its test passes).
  - The Home Assistant integration: it reads the category, the level and the title, not the source; nothing to change.

## Measured

- The live feed on 2026-12-01 (no storm): 2,378 bytes, `ETag` and `Last-Modified`, no `Cache-Control`, no compression; a conditional
  request answers `304` with a head of 678 bytes. Hence the TTL of 600 s, ours.
- One day with no storm: 138 requests, 137 of them `304`, 95 kB. Two storms, a new warning of one every six hours: 143 requests (138
  looks and 5 texts), 151 kB (`tests/test_jtwc_sobriety.py`).
- The warning texts and feeds in `tests/fixtures/jtwc/` are real answers (Super Typhoon In-Fa, Cyclone Arnab, Alfred, Honde, Bianca), read
  once from the Internet Archive, since the feed holds no storm in December. GDACS's list of storms of 2026-10-20 to 11-10 is recorded too,
  for the de-duplication of In-Fa.

## Not verified

- **The licence on today's page**: the live notice answered 403 from here; the wording comes from an archived copy (2026-05-31, the same
  as the 2021 one). `allowed` rests on it.
- **A rate limit**: the JTWC publishes none that was found; the calls are counted, not limited.
- **The year in the event key**: GDACS uses the calendar year for the storms it takes from the JTWC (In-Fa 2026) and the season's year for
  the southern ones it takes from a regional centre (Agueda-27 in that case). A southern storm of the new year read by both can stay two
  events. Not solved.
- **Unnamed storms**: GDACS's name for a numbered depression may differ from the JTWC's, so they are not merged.
- **Several "Final Warning" at once** and the north Indian Ocean beyond Arnab: the format was read on one example each.
- **The texts of Seru (21P) and Garance (22S)** of the recorded southern feed are not in the archive; the tests answer them with a 403.
