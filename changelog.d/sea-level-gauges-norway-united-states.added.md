- **The tide gauges of Norway and the United States on `GET /v1/stations/sea-level`** (ADR 0072): Kartverket's permanent gauges
  (32 with a level on 2026-11-30), with Kartverket's predicted tide for the same time and the surge (the level minus that prediction,
  calculated by Vigie), and the active gauges of NOAA CO-OPS (239 on 2026-11-30, preliminary data), both against mean sea level,
  read for every gauge at once (every 10 minutes for Norway, every 6 minutes for the United States).
