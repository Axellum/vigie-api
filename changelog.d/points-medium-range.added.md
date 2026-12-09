- **`GET /v1/points` & `GET /v1/point`**: Add optional 3-hour medium-range forecast steps (`medium_hourly`)
  from `+72 h` to day 7 (`+168 h`) extracted from already-fetched 14-day hourly payloads, gated behind
  `medium_range=true` on `/v1/points` and `device_type=web&compact=false` on `/v1/point`.
