- **`calls_24h` says what it counts**: the field of `GET /v1/health` and `GET /v1/providers` (and the series
  `vigie_api_provider_calls_total`) counts the requests sent to a provider's own API, the ones held to its quota. The requests to the
  self-hosted Open-Meteo instance were never in it, on purpose (they would use up the public budget several times over a day): they
  are in `self_hosted.calls` and `vigie_api_open_meteo_self_hosted_calls_total`. Only the descriptions and the documentation change;
  no number does.
