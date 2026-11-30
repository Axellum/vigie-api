# NOAA CO-OPS recorded answers (tide prediction)

Read on 2026-11-30 at 17:16 UTC:

- `predictions.json`: `https://api.tidesandcurrents.noaa.gov/api/prod/datagetter?product=predictions&station=8518750&datum=MSL&units=metric&time_zone=gmt&format=json&begin_date=20261129&end_date=20261208&interval=6&application=vigie`
  (The Battery, New York: 2,400 heights every 6 minutes, metres against mean sea level), whole and unchanged;
- `hilo.json`: the same request with `interval=hilo` (38 high and low waters), whole and unchanged;
- `error.json`: the same request for the station `1610367` with `interval=6`: CO-OPS' error message, whole and unchanged;
- `stations.json`: `https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=tidepredictions` (3,502 stations,
  2 MB), **cut** to the stations of New York, New Jersey and Connecticut (360: 104 harmonic, type `R`, and 256 subordinate, type
  `S`), each with its fields `id`, `name`, `lat`, `lng`, `type` and `state` only.

NOAA National Ocean Service, CO-OPS: public domain unless annotated otherwise (https://tidesandcurrents.noaa.gov/disclaimers.html).

What the tests rely on:

- `8518750`, `NEW YORK (The Battery)`, harmonic, at 40.70055, -74.01417;
- the first high water of the window: 0.597 m at 2026-11-29T04:38 UTC;
- no harmonic station of the cut list within 10 km of 41.2, -71.6.
