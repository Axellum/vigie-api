# GeoSphere Austria TAWES recorded answers

Read on 2026-11-30 (the newest values of 09:30 UTC), then cut to six stations (their records unchanged):

- `metadata.json`: `https://dataset.api.hub.geosphere.at/v1/station/current/tawes-v1-10min/metadata`, its `parameters` cut to
  `DD`, `FF`, `FFX` and `TL`, its `stations` to 11001, 11046, 11318, 11343, 8989083 and 11384;
- `current.json`: `https://dataset.api.hub.geosphere.at/v1/station/current/tawes-v1-10min?parameters=FF,FFX,DD&station_ids=...`,
  its `features` cut to the same stations (the `timestamps` of the answer kept whole).

GeoSphere Austria, CC BY 4.0 (https://dataset.api.hub.geosphere.at/v1/docs/user-guide/license.html).

What the tests rely on:

- `SONNBLICK - AUTOM.` (11343, 3,109 m): 8.8 m/s mean, 9.9 m/s peak, from 12 degrees, at 09:30 UTC;
- `BRUNNENKOGEL / OETZTALER ALPEN` (11318, 3,437 m): from 360 degrees, read as 0 (north);
- `SCHWARZAU IM FREIWALD` (8989083): its latest values are of 09:10 UTC (each station at its own latest time);
- `BAD DEUTSCH-ALTENBURG` (11046): active, no wind at any time of the answer: left out;
- `HIRSCHENKOGEL` (11384): in the metadata, not active: not asked.
