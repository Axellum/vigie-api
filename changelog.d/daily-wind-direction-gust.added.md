- **`GET /v1/point`, the wind of each day**: every day of `daily` has `wind_deg` (the direction the wind comes from for most of the day,
  the mean of the hourly directions weighted by the wind speed) and `gust_max` (its strongest gust), worked out from the 14 days of
  hours Open-Meteo is already asked for (no variable and no request more, the weight of the call is the same) and, in France and in
  the overseas territories, from the Météo-France models' hours where they cover the day. A day with fewer than 18 of its 24 hours
  known has neither. The Home Assistant weather entity gives them in its daily forecast (`wind_bearing`, `wind_gust_speed`), and the
  card draws the arrow and the gust of the days past the 72 hours.
