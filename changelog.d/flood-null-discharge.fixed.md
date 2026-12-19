- **River discharge, a cell whose discharge is unavailable is not a failure**: the Open-Meteo Flood API answers a series of
  nothing but `null` for some cells (Reykjavik, other cells of the coast of Iceland). Such an answer says the discharge is
  unavailable there, not that no river flows there (a coast, an island and a hole of the model run all answer the same). It was
  counted as a `parse` error of `open_meteo_flood` on every visit (150 in 24 hours on the public server), and three in a row opened
  the circuit breaker shared by every point. The empty answer is now kept for the cell for six hours, as long as an answer with a
  discharge, like an inland cell of the marine source: `flood_risk` stays `null` there and no error is counted. An answer that is
  not a series, a failing HTTP status or a body that is not JSON still count.
