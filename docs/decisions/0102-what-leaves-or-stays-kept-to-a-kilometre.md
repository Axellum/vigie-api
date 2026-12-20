# 0102. What leaves the API or stays in it is kept to a kilometre

- Status: accepted. Builds on ADR 0057 (the known risks of a place) and on ADR 0092 (the grids the API serves).
- Date: 2026-12-20

## Context

About twenty routes take a position (`lat`/`lon`, `near_lat`/`near_lon`, the points of `at=`). The site sends them rounded
to its grids (0.05° or 0.01°), and so does the Android app (0.01°, or the public point of a beach or a station).

The Home Assistant integration and vigie-display send the home of their user to five decimals, about a metre. Méridien sends
three.

The API has not written a line per request since 2026-12-20, and its errors made public go through `app.public_errors`. The
position was still kept or sent in four places:

- **Géorisques** (`/v1/risks/place`) was given the position to four decimals, about 10 m, for the status of its report « à
  l'adresse ». It is the only third party that received a fine position; Hub'Eau, Kartverket, Open-Meteo and MET Norway get
  0.01° or a coarser grid.
- **`POST /v1/zones`** wrote the centre of a zone as it came, in SQLite, read back by the public `GET /v1/zones`.
- **`POST /v1/watched-points`** did the same with its point. Writing is off unless `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1`.
- **`/v1/stream`** keeps a followed position to four decimals in memory, for as long as the connection lasts, and the scheduler
  works out the warnings at that point.

Three ways were weighed on 2026-12-20:

1. round every position at the door;
2. round only what leaves the API or stays in it;
3. round in each client.

Axel chose the second: « Seulement ce qui sort ou reste ».

## Decision

**What leaves the API or stays in it is kept to 0.01°, about 1 km** (`app.kept_position.kept_degree`). The answers are still
worked out at the position asked, in memory.

- **Géorisques is given the position to 0.01°.** A client that wants the status at the address asks for it with
  `precision=address`; Géorisques is then given 0.0001°, as before. This follows Axel's decision of the same day for the home of
  Home Assistant: « 1 km, adresse en option ».
  - The answer says which position served: `precision` is `km` or `address`.
  - Its link to the report (`report_url`) carries the position Géorisques was given.
  - The distance to the nearest Seveso site is worked out at the position asked.
  - Two places of the same kilometre are one reading of Géorisques, kept a week. A reading at the address is kept a week too, in
    memory only (never on disk), under its key of 0.0001°.
  - **A town of the coast.** Its node of 0.01° may be at sea, where Géorisques has no report (404): the centre of Étretat
    (node 49.71, 0.20) and the west of the île de Sein (48.04, -4.87) were answered « outside coverage ». Géorisques is then asked
    at the eight nodes around it, in a fixed order (north, east, south, west, north-east, south-east, south-west, north-west), up to
    the first that has a report: Étretat is answered at its node to the east (49.71, 0.21), Sein at its node to the east. The order
    is the same wherever the position lies in its cell, so the requests tell no more than the node. That is nine requests of the
    report at most, each kept a week like the others, and only in `km`. The answer names the point Géorisques was asked
    (`queried`).
  - The classified installations are those within 5 km of that point, not of the position, and the distance to the nearest Seveso
    site is worked out at the position asked. A site 4.6 km from the position may be missed, and `distance_km` may exceed
    `radius_km`; with a node of a neighbour, by up to about 1.4 km more.
- **`POST /v1/zones` and `POST /v1/watched-points` write their point to 0.01°.** The answer and the lists show the point
  written. The five zones of the instance (Paris, Tokyo, Pointe-à-Pitre, San Francisco, Reykjavik) are public places and are left
  as they are: what is written from now on is rounded.
The other routes are unchanged: they answer at the position asked and keep nothing of it.

### `/v1/stream`: later, and why

A connection of `/v1/stream` still follows a position to four decimals, about 11 m, in memory, for as long as the connection lasts
(`FOLLOW_DECIMALS`). It is not rounded to 0.01° in this change:

- The Home Assistant integration already installed takes a `vigilance_push` only when its `point` is within 0.00005° of its home
  (`custom_components/vigie/stream.py`, `FOLLOW_DECIMALS = 4`). Answered at 0.01°, every push would be dropped from the day of the
  deployment, for every user of the integration; it would read its warnings again only at its usual pace.
- The stream moves to 0.01° in a change of its own, after a version of the integration that takes the node of 0.01° has been
  published (Axel's approval) and had time to be installed.

## Consequences

- No position finer than about a kilometre leaves the API or is written down, unless a client asks for the address of a
  Géorisques report. A connection of `/v1/stream` still keeps its position to 11 m in memory, until the change above.
- The status « à l'adresse » of Géorisques (`at_place`) is that of a point within about 700 m of the position, unless
  `precision=address` is asked. The status of the commune is unchanged, except near a boundary of communes.
- The Home Assistant integration has to send `precision=address` where its user wants the status at the address. That is done in
  the integration, not here.
- A town of the coast answered at a neighbouring node says so in its `note` (« a neighbouring point, about 1 km away »): that
  point may lie in another commune, or another department.
- Known limit: when Géorisques fails while a neighbour is asked (a 503 at the north node, say), the whole cell is answered
  `unavailable`, even if a later neighbour would have answered. That answer is cached for 5 minutes (`Cache-Control:
  max-age=300`), and three failures in a row open the breaker of the source for 10 minutes. Nothing is written wrong; the
  cell is read again after that.
- The logs of the sources do not write the position of a client. Géorisques writes nothing there; its failure reaches
  `last_error` through `public_error`, which masks a position. The traceback of an error a route does not catch could still carry
  the URL of a call with its position: that is left as it is.
