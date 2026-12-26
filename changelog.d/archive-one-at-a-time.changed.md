- **Archive of the warnings**: it is read one request at a time, outside the event loop; a request that finds several waiting gets a
  503 with `Retry-After`. The counts of `/v1/vigilances/archive/stats` are kept five minutes, and its oldest day is now counted whole.
  A `since` or `until` after 2100 is refused with a 422.
