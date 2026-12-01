- **Rain of every hour of the forecast** in `GET /v1/point` with `compact=false`: `rain_hourly` gives the precipitation (mm)
  of each hour from the hour in progress up to the 14th day, for a chart of the rain of each day. The hours of `hourly` come
  first (the Météo-France models in France); Open-Meteo's hourly part, now asked over 14 days at the same weight (1.8), gives
  the later ones, and only its first 72 hours are kept whole. An hour no source gives is null, never 0.
