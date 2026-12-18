# Hourly blocks of `/v1/point`, recorded answers

Answers of Open-Meteo's public API recorded on 2026-12-18 at about 12:12 UTC (one request each, the parameters being those the
collectors build: `OpenMeteoCollector.request_params` and `MeteoFranceWeatherCollector.request_params`), unchanged. Open-Meteo's
data, CC BY 4.0 (see `SOURCES.md`).

| File | Request | Rows |
|---|---|---|
| `paris_gateway_now.json` | `models=meteofrance_seamless`, `current` and `minutely_15`, at 48.85, 2.35 | 1 `current` |
| `paris_gateway_daily.json` | `models=meteofrance_seamless`, `daily` and 15 hourly variables (no UV index, no rain probability), `forecast_hours=73`, `past_hours=24` | 97 hours |
| `paris_open_meteo_daily.json` | the "daily" part, 14 days | 14 days |
| `paris_open_meteo_hourly.json` | the "hourly" part (18 variables, `forecast_hours=336`, `past_hours=24`) | 360 hours, every UV index and rain probability set |
| `fort_de_france_open_meteo_daily.json` | the "daily" part at 14.6, -61.05 | 14 days |
| `fort_de_france_open_meteo_hourly.json` | the "hourly" part at 14.6, -61.05 | 360 hours, every UV index and rain probability set |

`models=meteofrance_seamless` is the request the vigie-meteo gateway answers (AROME HD, then ARPEGE Europe, in Open-Meteo's
format); Open-Meteo serves the same models, so its answer stands for the gateway's, which is private and was not asked. There is no
recorded answer of AROME-OM (the gateway's overseas route): `tests/test_point_hourly_blocks.py` builds 37 hourly steps in the
shape of its answer.

What the tests rely on: the Météo-France hours have no UV index and no rain probability (`paris_gateway_daily.json` does not ask
for them), Open-Meteo's hourly part has both for every hour, and it covers the 24 hours before the current one (the pressure) and
the 3-hourly hours up to +168 h (`medium_hourly`). Used by `tests/test_point_hourly_blocks.py`.
