# DMI metObs recorded answers

Read on 2026-11-30 at 10:03 UTC (the observations of 10:00 UTC), then cut to a few stations (their records unchanged):

- `wind_speed.json`, `wind_max.json`, `wind_dir.json`: `https://opendataapi.dmi.dk/v2/metObs/collections/observation/items?period=latest-10-minutes&parameterId=<p>&limit=1000`,
  cut to 06180, 06041, 06193, 06011 and 04234 (their `links` to the `self` link);
- `stations.json`: `https://opendataapi.dmi.dk/v2/metObs/collections/station/items?status=Active&datetime=2026-11-30T10:00:00Z&limit=10000`,
  cut to the same stations but 06193 (a station the list does not hold), with one older version of 06180 (`validFrom`
  2019-02-01) taken from the list without `datetime`, to test that the newest version is read.

DMI open data, CC BY 4.0 (https://www.dmi.dk/friedata/dokumentation/terms-of-use).

What the tests rely on:

- `Københavns Lufthavn` (06180): 3.6 m/s, gust 4.63 m/s, from 214 degrees; anemometer at 10 m;
- `Skagen Fyr` (06041): anemometer at 11 m;
- `Torshavn` (06011, the Faroe Islands): no `wind_max` in the answer, so no gust;
- `Mittarfik Sisimiut` (04234, Greenland);
- 06193: measured, not in the list: placed where its observation says, without a name.
