- **River discharge, a place without a river is not a failure**: the Open-Meteo Flood API answers a series of `null` for a cell
  that its river network does not cover (Reykjavik, a coast, an island). That was counted as a `parse` error of `open_meteo_flood`
  on every visit (150 in 24 hours on the public server), and three in a row opened the circuit breaker shared by every point.
  The empty answer is now kept for the cell for six hours, like an inland cell of the marine source: `flood_risk` stays `null`
  there and no error is counted. An answer that is not a series, a failing HTTP status or a body that is not JSON still count.
