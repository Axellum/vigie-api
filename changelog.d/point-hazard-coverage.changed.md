- **`GET /v1/point`**: Expose explicit hazard source coverage (`hazards_coverage`, `hazards_sources_ok`,
  `hazards_sources_total`) and return `local_alert_level` as `null` when no hazard source answered and
  neither marine nor air quality warned, instead of defaulting to `GREEN`.
