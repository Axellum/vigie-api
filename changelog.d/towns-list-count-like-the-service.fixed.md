- `tools/build_towns.py` counts the requests of a read of the towns as the service sends them: a town goes to the instance of its own
  position, not of its node's. Three towns just outside the box of France (London twice, Lucca) sit at a node inside it, so the list of
  2,632 rows took 25 requests a read, not the 24 counted (ADR 0090, amendment).
