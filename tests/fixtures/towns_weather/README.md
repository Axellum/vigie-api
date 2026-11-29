# Recorded answers for the weather of the towns (`app/services/towns_weather.py`, ADR 0052)

Two real answers, recorded on 2026-11-29 at about 07:15 UTC on the server that runs the public instance, with the parameters
`app/services/towns_weather.py` sends (`current=temperature_2m,weather_code,is_day,wind_speed_10m,wind_direction_10m,wind_gusts_10m`,
`hourly=precipitation`, `forecast_hours=2`, `timezone=GMT`), three places in one request each:

| File | Asked to | Places |
| --- | --- | --- |
| `gateway-meteofrance-3.json` | the vigie-meteo gateway, `GET /v1/forecast` with `models=meteofrance_seamless` | 48.85,2.35 (Paris), 45.75,4.85 (Lyon), 43.3,5.4 (Marseille) |
| `open-meteo-3.json` | the self-hosted Open-Meteo (world), `GET /v1/forecast` | 35.7,139.75 (Tokyo), 40.75,-74.0 (New York), -23.55,-46.65 (São Paulo) |

Unchanged, except for the indentation. Weather data by Open-Meteo.com (CC BY 4.0); the first file from the Météo-France models
(Licence Ouverte 2.0) through Open-Meteo.
