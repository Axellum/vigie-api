- **`cell` worked out by a client**: `0.05000000000000001` or `0.010000000000000002` (a rounding error, relative `1e-9`) is
  taken as `0.05` or `0.01` instead of a 422, and the answer (`query.cell`) gives the API's own width (ADR 0092).
