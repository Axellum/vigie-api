- **Point weather**: every hour of `hourly`, `medium_hourly`, `rain_hourly` and `/v1/points` is now the hour that starts at its time,
  as the schema said: the precipitation, its probability, the gust, the UV index, the radiation and the weather code, which Open-Meteo and
  AROME-OM give for the hour that ends at their time, were one hour late (a shower showed an hour after it falls). The instant values do
  not move; the last hour of an answer has none of these amounts (`null`) (ADR 0080).
