- **Fine nodes and gateway failures**: a new `0.01°` node whose two parts the gateway did not give no longer takes a place in the
  hourly ceiling of new nodes. Before, 260 places asked together during an outage of a few milliseconds used the 256 places of the
  hour, and every new node got the forecast of its `0.05°` cell for an hour. `vigie_api_fine_forecast_nodes_total` counts these
  nodes as `given_back`. ADR 0098, amendment of 2026-12-20.
