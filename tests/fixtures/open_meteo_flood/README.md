# Open-Meteo Flood API recorded answers

Read on 2026-12-18 at 12:20 UTC, whole and unchanged:

- `no_river_reykjavik.json`: `https://flood-api.open-meteo.com/v1/flood?latitude=64.2&longitude=-21.9&daily=river_discharge,river_discharge_mean,river_discharge_max&forecast_days=7`
  (the cell the flood grid of Vigie snaps Reykjavik to). HTTP 200, and the three series hold seven `null`s: the model has no river at that cell.
  It is an answer of the provider ("no river here"), not a failure of it.

Open-Meteo, Copernicus GloFAS: https://open-meteo.com/en/docs/flood-api (CC BY 4.0).

What the tests rely on:

- the answer is well formed (`daily.time` has seven days) and every value of `daily.river_discharge` is `null`.
