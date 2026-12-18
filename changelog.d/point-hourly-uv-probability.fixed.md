- **Point, hours of France and of the overseas territories**: with `compact=false`, `hourly[].uv_index` and
  `hourly[].precipitation_probability_pct` were `null` for every hour served by the Météo-France models (they have neither): they now
  come from Open-Meteo's hourly part, which a full point in France already read (no request more), hour by hour and never over a value
  the models gave. In the overseas territories (AROME-OM) that part is read for a full point and for `GET /v1/points` (one request
  more per cell and per 6 hours while it answers; asked again at each full point while it fails, ADR 0091) and also gives `pressure_history` (the 24 hours before the current one) and `medium_hourly`, which
  were `null`; the other missing fields of those hours and the current apparent temperature stay unknown.
