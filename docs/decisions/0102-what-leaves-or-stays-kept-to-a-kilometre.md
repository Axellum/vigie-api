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
- **`/v1/stream`** kept a followed position to four decimals in memory, for as long as the connection lasts, and the scheduler
  worked out the warnings at that point.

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
  - Two places of the same kilometre are one reading of Géorisques, kept a week.
- **`POST /v1/zones` and `POST /v1/watched-points` write their point to 0.01°.** The answer and the lists show the point
  written. The five zones of the instance (Paris, Tokyo, Pointe-à-Pitre, San Francisco, Reykjavik) are public places and are left
  as they are: what is written from now on is rounded.
- **A connection of `/v1/stream` follows a position to 0.01°** (`FOLLOW_DECIMALS`). Its first state and the changes the
  scheduler pushes are worked out at that point. Two clients within the same kilometre share one watch.

The other routes are unchanged: they answer at the position asked and keep nothing of it.

## Consequences

- No position finer than about a kilometre leaves the API or is written down, unless a client asks for the address of a
  Géorisques report.
- The status « à l'adresse » of Géorisques (`at_place`) is that of a point within about 700 m of the position, unless
  `precision=address` is asked. The status of the commune is unchanged, except near a boundary of communes.
- A followed position near the boundary of a warning area may be told the warnings of the area on the other side, within about
  700 m.
- The Home Assistant integration has to send `precision=address` where its user wants the status at the address. That is done in
  the integration, not here.
- The logs of the sources do not write the position of a client. Géorisques writes nothing there; its failure reaches
  `last_error` through `public_error`, which masks a position. The traceback of an error a route does not catch could still carry
  the URL of a call with its position: that is left as it is.
