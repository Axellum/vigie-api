- **Health of the sources**: the fresh snow of the ski areas (`ski_snowfall`) and, on an instance that runs the pre-alert pilot,
  its ECMWF reader (`ecmwf_opendata`) are now sources of `GET /v1/health`, `GET /v1/providers`, the metrics and the hourly history
  like the others: their failures, circuit breaker and quota were seen nowhere. The fresh snow is built at the start (the list of
  areas, about 0.1 s, nothing read from a provider) rather than at its first request, so it is listed from the start.
