- **Fresh snow of the ski areas**: the gateway (France) and the self-hosted Open-Meteo (elsewhere) are now two sources, each with its
  circuit breaker: `meteofrance_ski_snowfall`, a French source, and `ski_snowfall`. With one for both, a failure was counted only when
  every batch of both failed, so the gateway down while Open-Meteo answered looked healthy. A source with no instance of ours is
  listed in `disabled_sources` of `GET /v1/health`, with the variable to set.
