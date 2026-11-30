- **The hourly history of each source** (ADR 0069): the reads, failures, outages, requests and last error of every source are
  written by UTC hour in the database (every 5 minutes, kept 400 days, `VIGIE_PROVIDER_HISTORY_KEEP_DAYS`).
  `GET /v1/providers/{provider_id}/history?hours=48` answers the hours of one source, `GET /v1/providers/month?month=YYYY-MM` every
  source over a month. `GET /v1/health` lists the open circuit breakers (`providers_summary.circuits_open`, and
  `france_circuits_open` for the sources that serve France) and when the history was last written (`provider_history`).
