- **Hazards and space weather served stale are said so**: when a hazard source (earthquakes, GDACS, the NWS alerts, volcanoes,
  cyclones, tsunamis) fails after a good read, its last answer is still served but no longer counted among the sources that
  answered: `hazards_coverage` of `GET /v1/point` says `partial` (or `unavailable`), and the new `hazards_sources_stale` (point) and
  `hazard_sources_stale` (`global_status`) list it with the age of its answer. The Kp of NOAA SWPC served after a failure is marked
  `stale` with `fetched_age_s` (`space_weather`; `space_weather_stale` and `space_weather_fetched_age_s` in `global_status`). Past
  24 h for the volcanoes, 6 h for the other hazard sources and 3 h for the Kp, nothing is served, as when the source never answered.
  While the sources answer, the answers are unchanged, byte for byte.
