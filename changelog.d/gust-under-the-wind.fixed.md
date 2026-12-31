- **A gust is never told below the wind** (`/v1/point`, `/v1/points`, `/v1/towns/weather`, `/v1/surf/*`, `/v1/activities`): when the wind drops at once,
  the strongest gust of the hour in the model is below the wind the hour starts with, and "wind 49 km/h, gusts 39" was told. The gust is then the wind.
  In the forecasts of one week at 213 places of the French coast, about 1 hour in 44 was so, half of them by less than 2 km/h.
