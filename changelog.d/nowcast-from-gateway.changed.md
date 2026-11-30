- **The rain every 15 minutes is read from the gateway** (`nowcast` of `GET /v1/rain/field`, ADR 0062): with
  `VIGIE_METEO_GATEWAY_URL` set, each quarter of an hour comes from the grid the vigie-meteo gateway already keeps
  (`GET /v1/shortterm/grid`), so the map no longer asks Météo-France's portal for AROME-PI (about 22 requests an hour fewer); the
  portal is still asked when the gateway cannot give a step.
