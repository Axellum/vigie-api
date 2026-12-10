- **`GET /v1/point`**: Add `code_hourly`, the WMO weather code of each hour over the days of the forecast (14 at most,
  `compact=false`), from the same hours and sources as `temp_hourly`, to draw the kind of weather (rain, drizzle, snow, fog,
  thunder) hour by hour. Read from the Open-Meteo hourly part already asked for `rain_hourly`, which already includes
  `weather_code`: no new request. Beyond about +72 h it has the grain of the sources (3 hours, then 6 hours).
