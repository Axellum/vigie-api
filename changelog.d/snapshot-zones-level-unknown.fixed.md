- **The level of a watched zone of `GET /v1/snapshot` is unknown when no hazard source answered**: `zones[].local_alert_level` was
  `GREEN` with every hazard source down, an all-clear drawn from no answer. It now follows the rule of the level of `GET /v1/point`:
  `GREEN` only when a source answered fresh, the highest hazard listed inside the radius (from a stale answer too), else `null`.
  The dashboard says "unknown". While a source answers, the answers are unchanged.
