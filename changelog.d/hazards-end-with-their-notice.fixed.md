- **A hazard served stale ends with its notice, and a stale Kp is as old as its measurement**: an NWS alert is no longer served past
  the later of its `expires` and `ends`, the rule `GET /v1/vigilances` follows, and a tsunami event past the end of its latest message,
  even while the last answer of the source is served stale (a Tornado Warning that expired 30 minutes after it was read was still
  served RED for the 6 hours of the source's ceiling). The `fetched_age_s` of a stale Kp is counted from the start of its 3-hour
  interval (`time_tag`), not from the read of the file, and its ceiling of 3 hours applies to that age. While the sources answer, the
  answers are unchanged, byte for byte.
