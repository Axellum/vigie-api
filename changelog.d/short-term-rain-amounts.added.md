- **Rain of each quarter-hour up to six hours**: in France, `short_term` of `GET /v1/point` carries the amount of precipitation
  Météo-France's AROME-PI forecasts for each 15 minutes (`steps[].rain_mm`, mm, the mean of a block of about 4 x 3 km) and a
  summary (`rain`: total, wettest quarter-hour, first quarter-hour with at least 0.1 mm), read from a vigie-meteo gateway that
  keeps these amounts. With an older gateway both are null.
