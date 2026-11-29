# 0051. A low-zoom copy of the base map, served by the site

- Status: accepted. Implemented in vigie-web ([Axellum/vigie-web#206](https://github.com/Axellum/vigie-web/pull/206)); the API is
  not changed.
- Date: 2026-11-29

## Context

The maps of the site, of the Android app and of the Home Assistant card draw OpenFreeMap's styles (Positron and Dark) on its
OpenMapTiles tiles. The speed audit of 2026-11-29 found that the base map's low zooms are the heaviest part of opening a map.
OpenFreeMap's tiles at zooms 2 to 6 weighed 741, 533, 310 and 185 KB (z2, z3, z5, z6, gzipped), because they carry the names of
places in about 80 languages and features these two styles never draw. A first view of France on a phone downloaded 2.3 MB of them.

Three ways were weighed:

- **Build our own planet** (planetiler, OpenMapTiles schema). This means a download of the whole planet, and a build that would
  differ from OpenFreeMap's in small ways at every zoom.
- **A relief or Natural Earth raster at low zooms.** This changes the look, and Axel's preference is "plus beau d'abord" (the
  map first stays as it is).
- **Keep OpenFreeMap's own tiles and drop what the styles do not draw.** The rendering stays the same and the world is
  covered without downloading a planet.

## Decision

1. **OpenFreeMap's tiles, reduced to what the styles draw.** `scripts/build-basemap.mjs` (vigie-web) reads the tiles of the
   current planet:
   - for the whole world up to zoom 5;
   - for metropolitan France and the overseas departments (Guadeloupe, Martinique, Guyane, La Réunion, Mayotte) up to zoom 8.

   Each tile keeps:
   - the features a layer of either style draws at the tile's zoom, judged by that layer's filter and zoom range;
   - every `place` feature, because the clients read the towns from it;
   - only the names the styles and the clients read (`name`, `name_en`, `name:latin`, `name:nonlatin`, `name:fr`).

   The geometry stays byte for byte and the layer names are OpenMapTiles', so the styles draw it unchanged. The dark theme keeps
   less than the light one, so each theme has its own tiles.
2. **Served as static files by the site's Caddy**, at `/data/basemap/<date>/`, where the date is the planet's.
   - It holds one gzipped file per tile, a PMTiles archive per theme, the sprites, the glyph ranges a map may ask for, and the
     preview pictures.
   - Every file is immutable and open to CORS.
   - A new planet goes in a new folder (about once a month), and the server keeps the three latest.
   - MBTiles are built for MapLibre Native, but not served.
3. **One source, two places.** The site's style names its tiles through a protocol, `vigie-base://`, which reads Vigie's copy of
   a tile it holds and OpenFreeMap's otherwise. Zooms 6 to 8 outside France, and every zoom above 8, still come from OpenFreeMap.
   The site keeps one source and one set of layers, so labels and the towns read from `place` work at every zoom.
4. **Off unless configured.** The site reads the copy only when `VIGIE_BASEMAP` names a folder, and `deploy.sh basemap off` goes
   back to OpenFreeMap only.
5. **A still picture while MapLibre loads.** Each map page shows a WebP of the world or of France, drawn from the same copy in the
   site's colours, until the map has drawn.

## Consequences

- **Measured on 2026-11-29** (local stack, cold cache, simulated 4G):
  - the largest dark tile is now 98, 72, 93 and 89 KB at z2, z3, z5 and z6;
  - on a phone, the first view of France is drawn in 8.6 s instead of 40–43 s, and the world's first view in 7.2 s instead of
    11.3–11.9 s;
  - the preview picture shows after 2.3 to 4 s;
  - screenshots match before and after.
- **The server now serves bytes that OpenFreeMap served before**: about 94 MB on disk per planet, and the tiles of the first views
  of the maps. They are cached a year by browsers and kept by the site's service worker, so visitors who come back ask for none.
- **A monthly build is a task of its own** (`docs/basemap.md` in vigie-web). An old planet keeps working, and beyond zoom 8 the
  clients read OpenFreeMap's current planet, so the two may be a few weeks apart. The difference is not visible at these zooms.
- **Credits are unchanged in substance**: OpenStreetMap contributors (ODbL), the OpenMapTiles schema (CC BY 4.0), Natural Earth
  (public domain), and OpenFreeMap's tiles, sprites and Noto glyphs (OFL). The site's sources page says that it serves a copy.
- **The other clients can take the same folder.** The details are in vigie-web's `docs/basemap.md`, "For other clients".
  - The Home Assistant card can use the protocol, or the PMTiles archive with the `pmtiles` library.
  - The Android app can ship the MBTiles. Whether its MapLibre Native version reads `mbtiles://` is not verified.
- **The towns list of [ADR 0052](0052-weather-of-the-towns.md) does not come from this copy.** A town that the copy names but that
  list lacks still has no pill from `/v1/towns/weather`.
