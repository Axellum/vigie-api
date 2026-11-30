# Kartverket water level API recorded answers (tide prediction)

Read on 2026-11-30 at 17:16 UTC, whole and unchanged:

- `pre.xml`: `https://vannstand.kartverket.no/tideapi.php?tide_request=locationdata&lat=60.39&lon=5.31&datatype=pre&refcode=msl&interval=10&tzone=0&dst=0&lang=en&fromtime=2026-11-29T00:00&totime=2026-12-09T00:00`
  (the predicted heights at Bergen every 10 minutes, in cm against mean sea level);
- `tab.xml`: the same request with `datatype=tab` and no `interval` (the high and low waters);
- `outside.xml`: the same request for a position at Brest, France (`Position outside area`).

Kartverket (the Norwegian Mapping Authority, Hydrographic Service), CC BY 4.0
(https://kartverket.no/en/api-and-data/tidal-and-water-level-data).

What the tests rely on:

- 1,441 heights from 2026-11-29T00:00 to 2026-12-09T00:00 UTC, the first 52.7 cm;
- 39 high and low waters, the first a high water of 61 cm at 2026-11-29T01:02 UTC;
- the location `Bergen` (`BGO`), `Tides from Bergen`, factor 1.00, delay 0 minutes, `Quality High`, against `MSL`.
