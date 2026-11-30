- **The radar outside France** (ADR 0068): `GET /v1/radar/europe` and `GET /v1/radar/north-america` list the images of two more
  mosaics a vigie-meteo gateway draws in the same classes and colours as Météo-France's, and `/v1/radar/{area}/tiles/...` relays
  their tiles: the composite of the radars of Europe of EUMETNET OPERA (CC BY 4.0, every 5 minutes, its strongest echo turned into
  rain) and ECCC's mosaic of the radars of Canada and the United States (every 6 minutes). Outside France and the overseas grids, a
  point of these grids gets that radar in `rain_nowcast.radar_tile_url_template` of `/v1/point`.
