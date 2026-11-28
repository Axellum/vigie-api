- **Rain of the next half hour in Martinique and Guadeloupe** (with `VIGIE_METEO_GATEWAY_URL`; `VIGIE_METEO_GATEWAY_OVERSEAS=0`
  turns it off): `rain_nowcast` of `GET /v1/point` and `GET /v1/points` gives six 5-minute rates and two quarter-hours from
  Météo-France's radar mosaic of the Antilles, moved by the vigie-meteo gateway along the motion of the showers of the last
  30 minutes, credited as "extended by Vigie". The new field `horizon_minutes` says 30 there (60 elsewhere); nothing is
  said beyond the half hour. The embedded frame, the zones of `/v1/dashboard` and the Home Assistant sensors of the hour
  stay unknown there; the Home Assistant card says "no rain in the next half hour" (ADR 0050).
