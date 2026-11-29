- **One time axis for the forecast maps** (ADR 0062): `GET /v1/wind/field` and `GET /v1/rain/field` give every step of the axis of the
  map, not one hour: every hour to +48 h over France (AROME), every 3 hours elsewhere (ARPEGE), from one run per level that the API
  makes in the background, step after step, instead of at the visitor's request. The wind answer keeps its shape (`image` is the step
  nearest to now) and gains `frames` for each level; the rain answer's `frames` are no longer the six lead times +1, +2, +3, +6, +12
  and +24 h. The requests to the portal are spaced out (30 a minute
  to the AROME API, 12 to ARPEGE and 12 to AROME-PI), shared with the lightning forecast, and counted in one budget: a new AROME run
  is about 340 requests with the lightning's, and the maps send about 3,700 requests a day in all (up to about 1,000 before).
