- **Rain forecast map, where its steps are read**: the series `vigie_api_rain_nowcast_frames_total{source="gateway|portal"}` of
  `GET /internal/metrics` counts the steps of the six-hour rain map (AROME-PI) made since the start, by where they were read: the
  gateway, which sends no request to the Météo-France portal, or the portal. Until now a map served entirely by the gateway showed
  `calls_24h: 0` and nothing said how much it worked. No answer of the API changes.
