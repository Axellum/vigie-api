- **River discharge, every series read on the dates of the answer**: the reader of the Open-Meteo Flood answer took the highest of
  the ensemble maximum series without checking its length, so a series one day short could hide the peak of the week (0.63
  instead of 2.92 m3/s in a test built from an answer read for Sydney), and the answer for one day was read as the week. Each
  series given must now have one value per date of `daily.time` (or as many values as the discharge when there are no dates),
  and the collector checks it got the seven days it asked for: anything else is a malformed answer (a `parse` error). A `null`
  past the last date is no longer read as a day without a maximum. Every series asked is checked before a `null` makes the
  discharge unavailable, so a missing or malformed series is never hidden behind it, and a mean given as `null` instead of a
  list is malformed. `river_discharge_mean_m3s` and `anomaly_ratio` are now `null` when a day of the period has no mean,
  instead of a mean of the other days that could leave out the day of the peak; the discharge and the maximum are kept.
