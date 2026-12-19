- `GET /v1/health` says in `towns_weather` how many requests one read of the list takes on the grid in force (`requests_a_read`) and how
  many the ceiling lets it take (`requests_allowed`); the service logs a warning at start when the first is more, which a grid finer than
  0.05 degree gives (`VIGIE_GRID_FORECAST_DEG`: 58 for 51 at 0.025). The list of the towns refuses a beach or a ski area whose identifier is
  its prefix alone and a town under the identifier of a beach or a ski area. `tools/build_towns.py` refuses an authority of the IGN without
  a readable INSEE code instead of taking the place for French, and its help gives `--no-base-map --no-places` for the list of ADR 0052
  alone (ADR 0095).
