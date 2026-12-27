- **Pollens in Europe** (CAMS, `air_quality.pollens.daily` of `/v1/point` and `/v1/pollens`): the daily peaks are those of the days of the
  place. They were cut at midnight UTC, so that in France a day went from 1:00 or 2:00 to the same hour of the next day, and the first
  day was still yesterday after midnight. A day the forecast covers in part has no peak. `observed_time` stays in UTC.
