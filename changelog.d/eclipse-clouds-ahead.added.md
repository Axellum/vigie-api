- **The clouds of an eclipse beyond 48 hours** (ADR 0061): `/v1/sky/eclipses/{date}?lat&lon` gives `here.clouds_ensemble`, the
  cloud cover of the 51 members of the ECMWF ensemble at the hour of the maximum when it is within 14 days, and
  `here.clouds_past_years`, the cloud cover of the same hours around the same date in the last ten years (ERA5), at any date
  ahead. Both say the share clear (25 % or less), the share cloudy (75 % or more), the median and the 10th and 90th percentiles,
  never one made-up chance; a source that fails leaves a note. From Open-Meteo's free API, asked only for one eclipse at one place.
