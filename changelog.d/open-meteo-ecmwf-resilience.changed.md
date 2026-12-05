- **Self-hosted Open-Meteo**: share pause state and a per-host concurrency cap (`VIGIE_OPEN_METEO_LOCAL_CONCURRENCY`,
  default 6) across all Open-Meteo collectors and concurrent `/v1/points` requests, serve recent kept answers even when
  `VIGIE_OPEN_METEO_PUBLIC_FALLBACK=0`, and report per-variable null gaps (`missing_vars`) in `GET /v1/health`.
