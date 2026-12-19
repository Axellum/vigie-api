- **Drought**: a place with no active restriction zone no longer reads "unavailable" for want of a commune. Asked for a latitude and a
  longitude alone, VigiEau finds the department only from the zones at the point, so with no zone it answered `unavailable` with no
  date (Lyon and Clermont-Ferrand on 18 December 2026) and the answer was kept an hour. Such
  a point is now asked once more with a commune of the department that holds it, found offline, and VigiEau's own `confirmed_none` is
  read when it says so; it stays `unavailable` when no commune is found or the second answer is no better, and nothing is ever read as
  "no restriction" unless VigiEau says it. An answer that is `unavailable` is now kept five minutes instead of an hour in the cache of
  the API (a client that keeps the answer longer shows it longer). The new
  `vigie_api_provider_availability_outcomes_total{provider, status}` counts what the source said, once per collection (the answer
  kept, not each request), without any place.
