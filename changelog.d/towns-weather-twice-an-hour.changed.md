- **Weather of the towns**: the list is read twice an hour, at 7 and 47 minutes past (it was every 15 minutes, at 7, 22, 37 and 52 past,
  since the change of the same day), still only for an answer somebody asked for within the last day: the rain of a town moves at the
  whole hour and with a new run of a model, not with the quarters of the instances' `current`, and the run of Météo-France's AROME of
  the hour reaches the gateway's instance 33 to 43 minutes after its hour. That is 48 requests an hour and 1,152 a day to our own gateway
  and Open-Meteo instance (none to the public API) instead of 96 and 2,304. `stale` is true past an hour (it was 30 minutes),
  `vigie_api_scheduler_job_interval_seconds{job="towns"}` says 1800, and `Cache-Control` is unchanged (`max-age` and
  `stale-while-revalidate` together are the 20 minutes between the read of 47 past and the next). [ADR 0089](docs/decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md)
