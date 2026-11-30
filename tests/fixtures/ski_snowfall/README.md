# Recorded answers for the fresh snow of the ski areas (`app/services/ski_snowfall.py`, ADR 0074)

Recorded on 2026-11-30 at 17:05 UTC with the request `app/services/ski_snowfall.py` sends (`hourly=snowfall`, `forecast_hours=49`,
`timezone=GMT`, the heights in `elevation=`):

- `gateway-meteofrance-3.json`: the vigie-meteo gateway with `models=meteofrance_seamless`, three ski areas of the Alps and the
  Pyrenees at their tops (2,399, 2,600 and 2,415 m);
- `open-meteo-2.json`: the self-hosted Open-Meteo (its own blend), two places of the Alps outside France (3,100 and 2,200 m).

No snow fell in any of them in those 48 hours: the tests put some in, hour by hour, where they need it.
