- **The wind measured in Switzerland** (`GET /v1/stations/wind`, ADR 0065): beside Météo-France's stations, the latest 10-minute
  wind, gust and direction of the SwissMetNet automatic weather stations of MeteoSwiss (CC BY 4.0), with their names and altitudes:
  one file for every station each time MeteoSwiss publishes it (every 10 minutes) and the list of the stations once a day. Each
  station says its network (`source`, ids such as `CH-ABO`), `networks` says how each network answered, and the credit names the
  networks shown. `VIGIE_STATION_NETWORKS` chooses the networks of other countries (all by default, `none` for none).
