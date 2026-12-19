# Open-Meteo Flood API recorded answers

Whole and unchanged; each file is the answer to
`https://flood-api.open-meteo.com/v1/flood?latitude=<lat>&longitude=<lon>&daily=river_discharge,river_discharge_mean,river_discharge_max&forecast_days=7`
for the node of the flood grid of Vigie (0.1 degree) named below. HTTP 200 for each.

- `null_discharge_reykjavik.json`: `latitude=64.2&longitude=-21.9` (the cell Reykjavik snaps to), read on 2026-12-18 at 12:20 UTC.
  The three series hold seven `null`s: the discharge is unavailable for that cell. The answer does not say whether a river flows
  there (a coast, an island and a hole of the model run all answer the same): it is an answer of the provider, not a failure of it.
- `null_discharge_raufarhofn.json`: `latitude=66.5&longitude=-16`, read on 2026-12-19 at 07:03 UTC. Seven `null`s too.
- `discharge_akureyri.json`: `latitude=65.7&longitude=-18.1`, read on 2026-12-19 at 07:03 UTC. Seven values in each series, on
  the same coast of Iceland as the two cells above: the answers differ from one cell to the next, so a test answers each cell its
  own.

On 2026-12-19 at 07:02 UTC, 45 cells of 0.1 degree were read the same way (rivers, coasts, islands, deserts, mountains): 43 full
series, 2 series of nothing but `null` (the first two cells above), none with a `null` among values.

Open-Meteo, Copernicus GloFAS: https://open-meteo.com/en/docs/flood-api (CC BY 4.0).

What the tests rely on:

- the answers are well formed (`daily.time` has seven days);
- every value of `daily.river_discharge` is `null` in the two `null_discharge_*` files, and none is in `discharge_akureyri.json`.
