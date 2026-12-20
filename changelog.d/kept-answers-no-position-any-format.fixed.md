- **Answers kept for a restart, no position written**: a cache key with a whole degree (`48,2`, as `coord_str(48.0)` writes it),
  a `repr` float or a coordinate named in a query (`lat=48`) is now taken for a position, as `48.85,2.35` was, and never written.
  No source whose answers are kept reads under a position today: the guard is there for the next one.
