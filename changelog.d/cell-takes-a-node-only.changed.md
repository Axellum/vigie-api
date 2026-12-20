- **`cell` takes a node only**: with `cell`, `GET /v1/point`, `/v1/avalanches` and `/v1/drought` answer 422 when `lat` and `lon` are
  not a node of the grid of that width (a raw position), as `forecast_grid` does; before, the position was read as it was. The
  site and the app send nodes. ADR 0092, amendment of 2026-12-20.
