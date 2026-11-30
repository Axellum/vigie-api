# DMI oceanObs recorded answers

Read on 2026-11-30 at 16:44 UTC (the measures of 16:20, 16:30 and 16:40 UTC), then cut to a few gauges (their records unchanged):

- `sealev_dvr.json`, `sea_reg.json`: `https://opendataapi.dmi.dk/v2/oceanObs/collections/observation/items?parameterId=<p>&datetime=2026-11-30T16:14:50Z/..&limit=10000`,
  cut to 30017, 30336, 30333, 9007101, 20302 and 26457 (their `links` to the `self` link). The whole answers held 32 gauges with
  `sealev_dvr` and 144 with `sea_reg`;
- `stations.json`: `https://opendataapi.dmi.dk/v2/oceanObs/collections/station/items?status=Active&datetime=2026-11-30T16:44:50Z&limit=10000`
  (157 gauges), cut to the same gauges but 26457 (a gauge the list does not hold), with one older version of 30336 (`validFrom`
  2011-01-19) taken from `station/items?stationId=30336`, to test that the version valid now is read.

DMI open data, CC BY 4.0 (https://www.dmi.dk/friedata/dokumentation/terms-of-use).

What the tests rely on:

- `Hornbæk Havn` (30017, DMI): `sealev_dvr` 3 cm and `sea_reg` 2 cm at 16:40, so 0.03 m (`sealev_dvr` first);
- `Københavns Havn` (30336, DMI): two versions in the list, the one valid since 2023-12-19 at 55.6894 N;
- `Kastrup Havn II` (30333, DMI): `sea_reg` only, 8 cm;
- `Mandø I` (9007101, the Coastal Authority): `sea_reg` 71 cm;
- `Ålborg Øst I` (20302, harbours and municipalities): `sea_reg` only, left out (DMI does not state its reference);
- 26457 (`Fynshav Havn I`): `sealev_dvr` 15 cm, not in the list: placed where its observation says, without a name.
