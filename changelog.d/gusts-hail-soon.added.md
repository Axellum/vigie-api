- **The gusts and hail soon at many places** (`GET /v1/gusts-hail/soon`, ADR 0075): for up to 100 places in one request, the
  strongest gust and the hail diagnostic of each 15 minutes of the next hours (Météo-France's AROME-PI model, metropolitan France and
  Corsica, up to 6 hours), with the strongest gust, the hail level and when they come, for alerts such as "gusts of 85 km/h around
  15:30" or "hail possible". Read from the same gateway and cache as `short_term` of `/v1/point`; a covered place that cannot be read
  now is `unknown`, never calm.
