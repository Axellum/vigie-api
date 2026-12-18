- **`GET /v1/point` no longer waits for the river discharge**: the answer waited for the GloFAS read (Open-Meteo flood API) for as
  long as it took, up to its time-out of 6 s, whenever its circuit let a request through (one probe a minute while the source is
  down). It now waits at most 0.6 s; later than that `flood_risk` is `null` in that answer (not known in time), the read goes on
  in its own task and fills the cache, and the next answer for the same cell has the value. No request is added.
