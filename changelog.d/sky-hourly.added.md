- **Clouds and sunlight of every hour of the forecast** in `GET /v1/point` with `compact=false`: `sky_hourly` gives the low,
  middle and high cloud cover (%) and the mean solar radiation (W/m2) of each hour from the hour in progress up to the 14th
  day, from the same hours as `rain_hourly` (the Météo-France models first in France, then Open-Meteo's), with no request
  more: Open-Meteo's hourly part already asked them. A value no source gives is null, never 0.
