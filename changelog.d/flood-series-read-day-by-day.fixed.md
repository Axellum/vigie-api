- **River discharge, no value of another day or series given as the one asked**: the reader of the Open-Meteo Flood answer
  dropped the `null` values before taking the first one, so a `null` for the day gave the next day's discharge as today's; it
  took the highest discharge when the ensemble maximum was missing; it read a string as a series, digit by digit, and failed on
  a single number with a `TypeError`. A `null` for the day, or an ensemble maximum missing for a day, now makes the discharge
  unavailable for the cell (`flood_risk` stays `null`, kept six hours like a series of nothing but `null`, no error counted); an
  answer without the maximum, or with a series that is not a list of numbers and nulls, is a malformed answer (a `parse` error).
  No field changes. Every series of 45 cells read on 2026-12-19 was either whole or nothing but `null`.
