# DWD lightning layer, recorded answers

Read on 2026-12-23 between 21:15 and 21:20 UTC from `https://maps.dwd.de/geoserver/dwd/ows` (WFS 2.0.0, layer
`dwd:Accumulated_Flash_Geometry`, `outputFormat=application/json`), written as received:

- `box-20261222.geojson`: the box of the collector, images after 15:00 up to 15:15 UTC on 2026-12-22, sorted by image: 21 rows, 6 flash
  numbers, 12 (number, time) pairs, a storm off Menorca. Asked for without the outlines: the `bbox` of each row is south, west, north, east.
- `newest.geojson`: the newest image, anywhere in the layer (`count=1`, `sortBy=GROUP_END_TIME D`).
- `error.xml`: the answer to a filter on a field that does not exist (served with a status of 400).

With the outlines, asked for the same minutes, the frame of each outline was its `bbox` exactly (21 rows of 21).

Source: Deutscher Wetterdienst (https://www.dwd.de/copyright, CC BY 4.0). Contains modified EUMETSAT Meteosat product 2026 (Lightning Imager,
CC BY 4.0).
