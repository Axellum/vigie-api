- **`cell` is `0.01` or `0.05`**: on `GET /v1/point`, `GET /v1/avalanches` and `GET /v1/drought`, `cell` was any width up to 0.1°,
  so with `cell=0.0001` a raw position passed as the node of its cell. Only the grids the API serves are taken now (422 otherwise).
  A 422 no longer repeats the value it refuses: the place of `at=` is named by its rank, and FastAPI's error keeps the parameter
  without its value (ADR 0092, amended).
