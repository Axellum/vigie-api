- **Health of the sources**: the fresh snow of the ski areas (`ski_snowfall`) is now a source of `GET /v1/health`,
  `GET /v1/providers`, the metrics and the hourly history like the others, and, on an instance that runs the pre-alert pilot, its
  ECMWF reader (`ecmwf_opendata`) is counted in the metrics: their failures, circuit breaker and quota were seen nowhere. The
  reader of the pilot stays out of the public lists (`GET /v1/providers`, `GET /v1/health`, the hourly history): the pilot is for
  testers who are told what it is, not for the public (ADR 0011, amendment 5). The fresh snow is built at the start (the list of
  areas, about 0.1 s, nothing read from a provider) rather than at its first request, so it is listed from the start.
