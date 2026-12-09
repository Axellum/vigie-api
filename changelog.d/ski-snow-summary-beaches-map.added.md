- **Precomputed beach map and ski snow summary endpoints**: added `GET /v1/beaches/map` (compact positional-array
  catalogue of all bundled beaches with `flag` reserved as `null` until an official surveillance feed exists, `ETag`
  and `304 Not Modified`) and `GET /v1/ski/snow-summary` (all bundled ski areas paired offline with Météo-France's
  35 avalanche-bulletin massifs, flat-ground snow depth at `foot_m` and `top_m`, `snowline_m`, `snow_fill_ratio`,
  and non-blocking cached 24 h / 48 h snowfall from `GET /v1/ski/snowfall`).
