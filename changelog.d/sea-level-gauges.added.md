- **Sea level measured by the tide gauges of other countries** (ADR 0072): `GET /v1/stations/sea-level?bbox=` lists the latest
  water level of each tide gauge of the national services of Denmark (DMI, DVR90; 106 gauges on 2026-11-30) and Finland (FMI, the 14
  gauges, the theoretical mean water), in metres against the reference the service names (`datum`), read once every 10 minutes for every
  client; `VIGIE_SEA_LEVEL_NETWORKS` chooses the networks. Nothing is computed but the unit and the age of a measure.
