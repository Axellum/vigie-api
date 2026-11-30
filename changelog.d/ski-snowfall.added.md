- **Fresh snow of the ski areas**: `GET /v1/ski/snowfall` gives, in one answer, the snowfall forecast of the next 24 and 48 hours at
  the top of every ski area of `GET /v1/ski/areas`, and when the snow starts and ends, for alerts such as "15 cm of fresh snow in
  48 hours"; read once an hour in batches from the vigie-meteo gateway (Météo-France AROME, ARPEGE) and a self-hosted Open-Meteo only,
  never the public API, with an `ETag` (ADR 0074).
