- **Self-hosted Open-Meteo, a late instance no longer sends requests to the public API** (ADR 0039, amended): when the
  instance does not answer in time, cannot be reached or is set aside, the answer already held for the same request (expired
  less than 30 minutes ago) is served, marked stale, instead of asking the public API; a single slow read no longer sets the
  instance aside (three in a row do). `GET /v1/health` and `GET /v1/providers` report each collector's use of the instance since
  the start (`self_hosted`: requests, late ones, held answers served, public requests and why), summed in
  `providers_summary.self_hosted_open_meteo`.
