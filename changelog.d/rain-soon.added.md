- **The rain soon at many places** (`GET /v1/rain/soon`, ADR 0063): for up to 100 places in one request, the 5-minute steps of the
  rain of the next minutes (Météo-France PIAF over metropolitan France and Corsica, Météo-France's radar extended by Vigie in
  Martinique and Guadeloupe) and when a wet step starts and ends in them, for alerts such as "rain in 12 minutes". Read from the
  same sources and caches as `rain_nowcast` of `/v1/point`; a covered place that cannot be read now is `unknown`, never dry.
