- **Weather of several places at their altitude**: `GET /v1/points` takes `at=lat,lon,elevation` and gives the weather of
  `/v1/point?elevation=` there (the weather code of now read on the radar included), with the altitude it used (`elevation_m`) and
  the low clouds of its hours (`cloud_low_pct`): the top and the foot of a ski area in one request. A place asked without an altitude
  reads as before, byte for byte.
