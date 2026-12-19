- `GET /v1/towns/weather` lists the 251 ski areas and the 3,620 beaches of France after its 3,832 towns (ADR 0095): two columns at the
  end of a row, `kind` (`town`, `beach`, `ski_area`) and `place_id` (the identifier of `GET /v1/beaches` or `GET /v1/ski/areas`), so
  that a map can draw them as it draws a town. 7,703 rows, 4,886 nodes, 50 requests of 100 places a read (26 to the gateway, 24 to the
  self-hosted Open-Meteo), 100 an hour; the ceiling of our own `towns_weather` goes from 135 to 170 requests an hour.
