- **Answers read back after a restart say so**: the pollen index (`/v1/pollen-index`), the sargassum bulletin
  (`/v1/sargassum/gases`) and the storm and tsunami forecasts (`/v1/geojson/hazards/{hazard_id}/forecast`) served from a copy kept before a restart
  (ADR 0099), or from a last answer after a failure, carry `stale: true` and their age (`fetched_age_s`), as the other sources do;
  the two first are cached 5 minutes instead of 30. A hazard source whose daily budget is spent is listed stale and capped by age
  like one that failed.
