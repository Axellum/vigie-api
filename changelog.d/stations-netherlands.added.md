- **The wind measured in the Netherlands** (`GET /v1/stations/wind`, ADR 0065): the latest 10-minute wind, gust and direction of
  KNMI's stations, on land, on the North Sea platforms and in the Caribbean Netherlands (CC BY 4.0), when the instance has a key
  of KNMI's Open Data API (`VIGIE_KNMI_API_KEY`); without it the network is off and `GET /v1/health` says why.
