# 0068. The radar outside France: EUMETNET OPERA over Europe, ECCC over North America, one mosaic per view

- Status: accepted; point 4 (one mosaic per view, no fusion of pixels) superseded by [ADR 0088](0088-one-merged-radar-mosaic-over-europe.md)
- Date: 2026-11-30
- Number: given by `scripts/prochain_adr.py` and reserved in the project's state file on 2026-11-30 (0064 to 0067 went to other lots of the same day).

## Context

The radar of the map and of `rain_nowcast.radar_tile_url_template` is Météo-France's: metropolitan France ([ADR 0030](0030-radar-mosaic-of-france-as-tiles.md))
and the Antilles, La Réunion and New Caledonia ([ADR 0037](0037-radar-mosaics-of-the-overseas-areas.md)). Everywhere else the public instance shows no
radar (RainViewer's free API is for personal use and is off there). The research report on the quality of Vigie outside France named two
open mosaics: the composite of the radars of Europe of EUMETNET OPERA, and ECCC's mosaic of North America.

What was read and measured on 2026-11-30, before writing a line:

- **OPERA**, through MeteoGate's Open Radar Data API (`api.meteogate.eu/eu-eumetnet-weather-radar`), **without a key**: the answers say
  `X-RateLimit-Limit: 200` an hour (written nowhere in the documentation, which only calls anonymous access "not recommended for permanent
  usage"). A query by time gives links to the files; on that day they led to EUMETNET's backup storage, the main one being empty after an
  outage of its host, so the gateway follows the links of the API and never writes a storage address.
- The only composite at **1 km every 5 minutes** is `DBZH`, the **maximum reflectivity** of each column (production CIRRUS), an ODIM HDF5
  file of 2.2 MB published about 4.2 minutes after its end (median of 115 files), about 650 MB a day. The rain at the ground (`RATE`,
  production NIMBUS) is 2 km every 15 minutes, published about 12 minutes late. The grid is 3,800 x 4,400 pixels of 1 km in a Lambert
  azimuthal equal-area projection (`+proj=laea +lat_0=55 +lon_0=10`); the formula of the gateway gives the four corners of the file to the
  millimetre. Licence: "The property rights of OPERA composite products are held by EUMETNET, which has decided to distribute these
  products under the CC BY 4.0 license" (Open Radar Data documentation, overview); each file says CC BY 4.0 too.
- **Threshold**: the dBZ are turned into a rain rate by Marshall-Palmer, Z = 200 R^1.6 (the relation OPERA's own `RATE` file names). On 6
  times of 2026-11-29 and 30, `DBZH` from 7 dBZ (0.1 mm/h) wetted 10.4 % of the covered area against 5.4 % for OPERA's `RATE`; from **15 dBZ**,
  5.9 % with 97.0 % agreement. Where both rain, the class drawn from `DBZH` is 0.6 to 1.1 class above the one of `RATE`: it is the strongest
  rain of the column, not the rain that reaches the ground.
- **ECCC**: GeoMet's WMS layer `RADAR_1KM_RRAI` is the mosaic of the radars of Canada **and of the United States** (1 km, every 6 minutes, three
  hours kept, mm/h of rain). GeoMet serves images only (WCS refused, no raw composite on the Datamart). Its discrete style
  `Radar-Rain_Dis-14colors` gives one exact colour per slice of mm/h (13 colours plus transparent were found), so an image can be read back into
  classes; the other style is interpolated (578 colours). Licence: use "including for commercial purposes, subject to the terms below", with a
  sentence of attribution when no other is asked.
- **NOAA MRMS** (the US mosaic): `PrecipRate` at 1 km every 2 minutes, 1.3 MB a file (NCEP's listing), about 0.9 GB a day, public domain. Not
  needed now: ECCC's mosaic already holds the US radars.

## Decision

1. **The gateway draws two more areas in the chain of Météo-France's** (vigie-meteo#41): `europe` (OPERA `DBZH`, every 5 minutes, classes by
   Marshall-Palmer from 15 dBZ) and `north-america` (one GeoMet image of the whole grid per step, in Web Mercator at zoom 6, 5,477 x 3,394 pixels,
   its colours read back into classes; an image with more than 0.5 % of unknown colours is refused). Same intensity classes, palette, legend,
   immutable tiles prerendered to zoom 7, the last hour kept. GeoMet's first slice is 0.1 to 1 mm/h: the class of 0.5 to 1 mm/h never appears
   in North America.
2. **This API relays them as the other areas**: `GET /v1/radar/europe`, `GET /v1/radar/north-america` and their tiles. Each area names the
   `source_model` the gateway must answer (`eumetnet-opera-dbzh`, `eccc-radar-1km-rrai`) and its credit (`eumetnet_opera_radar`,
   `eccc_radar`); `interval_minutes` is the gateway's (6 for North America).
3. **A point gets one radar**: Météo-France's in the France box and in an overseas grid, else OPERA's in the box of the European grid, else
   ECCC's in the North American one. A point of a box that no radar sees gets the template and transparent tiles, as in ADR 0037.
4. **One mosaic per view on the map, no fusion of pixels.** The website keeps Météo-France's mosaic as soon as the view's centre is in the
   France box, and shows Europe's (or North America's) otherwise. Fusing the two in one tile was weighed and set aside:
   - over France, Météo-France's mosaic is finer (500 m), is the rain at the ground (not the maximum reflectivity), and is the one the PIAF
     nowcast continues: replacing it, even at the border, would be a regression;
   - OPERA already holds the French radars: drawing both would put two layers of colour on each other where they overlap;
   - the two images come at different times (Météo-France about 2 minutes after its end, OPERA about 4): a fused tile would wait for the later
     one or mix two times.

   A mask of Météo-France's coverage (its `nodata` pixels) laid over OPERA's could join them later, if a border shows a seam worth it.

## Checked

- The gateway's tests decode a file shaped as OPERA's (same projection, attributes, chunks) and draw a tile at Madrid, Vienna and Rome; a
  GeoMet image of each colour gives its class; a wrong projection, a quantity other than `DBZH`, a gain or offset other than 1 and 0, a wrong
  size or unknown colours are refused. Real files were read on the development PC (`tools/measure_radar_world.py` of the gateway).
- Cost on the development PC: OPERA read in 0.28 s (peak 68 MB), 1,438 tiles prerendered in 6.2 s (508 kB); GeoMet read in 0.32 s (peak
  155 MB), 1,645 tiles in 3.8 s (433 kB); 291 and 279 kB kept per image. The same measure of metropolitan France takes 0.50 s there and 1.19 s
  on the production machine: about 15 s of prerendering every 5 minutes for Europe and 9 s every 6 minutes for North America there (some 8 %
  of one core), about 0.7 GB read a day, some 10 MB on disk for the hour kept. Not measured on the production machine.
- This API's tests: the lists and tiles of both areas, the `source_model` each must have, their credits, the radar of a point at Madrid,
  Vienna, Rome and Montreal, and France and the overseas areas unchanged.

## Not verified

- MeteoGate's own terms of service (only the documentation and the licence of the data were read); a written confirmation of the commercial
  use is to be asked of EUMETNET. Whether a key would raise the 200 requests an hour (the gateway needs about 12 to 20).
- How often OPERA or GeoMet fail; the delay of GeoMet's images after their time (its capabilities name the newest).
- Any quota of GeoMet's WMS.

## What remains for the rain of the next half hour outside France

The Antilles half hour ([ADR 0050](0050-rain-of-the-half-hour-in-the-antilles.md)) is on a bench until 2026-12-05; it is not extended to
Europe before that result. The path is prepared, not taken:

- the gateway's world collectors carry the same `nowcast` slot as Météo-France's (empty) and `app/radar_world.py` has `mm_h_from_dbzh`, the rain
  rate of a dBZ grid;
- still to do in the gateway: motion windows on a grid of 1 km (`app/radar_nowcast.py` measures the motion around the centres of islands
  on 500 m grids reduced to 1 km; Europe would need windows around places, or a field of motions), the bench of the Antilles method on
  European places (CSI against the rain left in place, as ADR 0050), and the choice of `DBZH` (5 minutes, maximum of the column) or `RATE`
  (15 minutes, at the ground) as the start;
- still to do here: `RadarHalfHourCollector` reads `/v1/radar/antilles/nowcast` for two islands only; `rain_nowcast` of `/v1/point` and
  `GET /v1/rain/soon` ([ADR 0063](0063-rain-soon-for-alerts.md)) would read it for an area and a place.

## Consequences

- The map of the website shows radar over most of Europe and North America, credited to EUMETNET OPERA or ECCC; France keeps Météo-France's.
- The gateway reads about 0.7 GB more a day and prerenders about 3,000 more tiles every 5 to 6 minutes; `METEO_RADAR_WORLD_AREAS` turns either
  area off.
- `GET /v1/point` gives a radar tile template in Europe and North America, where it gave none on the public instance.
