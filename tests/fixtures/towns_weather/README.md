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

## Four hours, twenty places (2026-12-18)

Two more real answers, read at 11:29 UTC on 2026-12-18 on the same server, with the parameters of the code since the rain of three hours
(`forecast_hours=4`, the other parameters unchanged), ten places in one request each. Their places are the nodes of the grid of twenty towns
of the bundled list, chosen from the public answer of that morning so that about half of them had rain: they are listed, in the order they
were asked, in `FOUR_HOURS_TOWNS` of `tests/test_towns_weather.py`. Unchanged, except for the indentation.

| File | Asked to | Places |
| --- | --- | --- |
| `gateway-meteofrance-10-four-hours.json` | the vigie-meteo gateway, `GET /v1/forecast` with `models=meteofrance_seamless` | Monteux, Porto-Vecchio, Chalon-sur-Saône, Guilherand-Granges, Le Creusot, Carpentras, Barcelona, Bilbao, Bordeaux, Grenoble |
| `open-meteo-10-four-hours.json` | the self-hosted Open-Meteo (world), `GET /v1/forecast` | Fianarantsoa, Antananarivo, Manaus, Juneau, Kinshasa, Guiyang, Tokyo, Kolkata, Beijing, Lima |

Each answer has four hourly steps, `11:00` to `14:00`, and a `current` at `11:15`. Open-Meteo labels an amount of precipitation by the end of
its hour, so the amount of the hour in progress (11:00 to 12:00) is at `12:00` and the three hours of a pill (11:00 to 14:00) are the last
three steps. Weather data by Open-Meteo.com (CC BY 4.0); the first file from the Météo-France models (Licence Ouverte 2.0) through Open-Meteo.

## Where France ends, for the beaches and ski areas (2026-12-19, ADR 0095)

`ign_authorities.json`: what the IGN's BD TOPO answered on 2026-12-19, through the WFS of the Géoplateforme (`data.geopf.fr`, layer
`BDTOPO_V3:collectivite_territoriale`), for the 60 beaches and ski areas of the catalogues of France that Natural Earth's borders do not
put in one French territory alone: the INSEE codes of the French territorial authorities whose outline meets a square of 0.001 degree
around each point, as `ign_authorities` of `tools/build_towns.py` asks it (keys `lat,lon`, 4 decimals; an empty list: no French
authority, the place is abroad). The codes only, out of the answers the tool keeps in its cache. IGN, BD TOPO, Licence Ouverte 2.0.
`tests/test_build_towns_base_map.py` reads it to rebuild the beaches and ski areas of the shipped list without asking the IGN.
