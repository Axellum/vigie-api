- **Point, a failing hourly part** (ADR 0094): when Open-Meteo's hourly part of a cell failed, nothing was kept, so it was asked again
  at each full `GET /v1/point` and each place of `GET /v1/points` of that cell, and with nobody else asking, three such points opened the
  circuit of the whole collector for a minute. A read that fails is now kept a minute per cell (the delay of the collector's circuit):
  ten full points of one cell within a minute ask it once instead of ten times, and a part that answers again is read at the first full
  point after that minute. The failure is kept by the read itself, even when its client hung up; a read made ahead of any visitor (the
  main towns) keeps nothing, nor does a visitor who joined it. A point Open-Meteo serves whole no longer
  shows the hours of an expired hourly part as fresh: past its 6 hours, a part that cannot be read again gives no hours, as in France
  and overseas since ADR 0091; the answer held for a late instance of our own still stands in. No field, type, route, quota or time to
  live changes.
