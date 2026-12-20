- **Every route that serves the hazards or the Kp says when they are stale**: `GET /v1/geojson/hazards` gives `stale` and
  `fetched_age_s` in the properties of a hazard whose source is served stale, and `hazard_sources_stale` in its metadata;
  `GET /v1/cap/alerts` sends such a message at the time of the answer it repeats (`sent`), says so in `note`, and gives the `stale`
  and `fetched_age_s` parameters (`status` stays `Actual`: CAP 1.2 has no status for old information); `GET /v1/events` lists
  `hazard_sources_stale`; the frame of the displays has a `STALE|provider|fetched_age_s` line for the Kp and for each stale hazard
  source (`docs/embedded-frame.md`). A hazard served stale is no longer written to the history as seen again. While the sources
  answer, the answers are unchanged, byte for byte.
