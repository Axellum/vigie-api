- **`GET /v1/point`**: Add `temp_hourly`, the air temperature at the start of each hour over the days of the forecast (14 at
  most, `compact=false`), from the same hours and sources as `rain_hourly`: one temperature curve over the days, which says
  when a day is at its warmest and at its coldest. Read from the Open-Meteo hourly part already asked for `rain_hourly`: no
  new request.
