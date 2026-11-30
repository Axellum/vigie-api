- **Open-Meteo Marine no longer looks down because of inland places** (`marine` of `GET /v1/point`): a place without sea is an
  answer (no marine data, kept 6 hours for its cell), no longer a failure of the provider. Places inland asked with `marine=true`
  used to open its circuit breaker, which then left the coast without sea data for a minute at a time.
