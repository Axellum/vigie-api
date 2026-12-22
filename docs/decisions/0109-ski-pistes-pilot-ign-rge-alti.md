# ADR 0109: Pilot downhill ski pistes built offline from Geofabrik OSM and IGN RGE ALTI

- **Status**: Accepted
- **Date**: 2026-12-21

## Context

`app/data/ski-areas.json.gz` lists 260 French ski areas with IGN `BD TOPO` lifts and `RGE ALTI`
endpoint elevations, but contains no individual downhill pistes. A previous proof of concept tested
two French Alpine resorts (`Brévent/Flégère`, `Tignes - Val d'Isère`) and compared two elevation
sources for 3D relief and terrain ray-casting:

1. **Mapzen / AWS Terrarium (`elevation-tiles-prod`)**: globally available in Web Mercator PNG, but
   smoothed in steep alpine terrain (measured up to `57.25 m` off against IGN `RGE ALTI` on Brévent)
   and aggregating mixed national DEM licences.
2. **IGN `RGE ALTI HIGHRES` WMTS (`ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES`, `WGS84G_6_14`,
   `image/x-bil;bits=32`)**: Licence Ouverte 2.0, CORS open, `~9.5 m/px` at `tm=13` and `~4.8 m/px`
   at `tm=14` in metropolitan France, preserving sharp ridges, couloirs and spurs.

Public Overpass endpoints are frequently overloaded (`HTTP 502`), whereas Geofabrik `.osm.pbf`
extracts scan cleanly offline with `osmium`.

## Decision

1. Add `tools/build_ski_pistes.py`, an offline builder (lazy-importing `osmium` so tests and the API
   runtime do not require it) that reads Geofabrik `.osm.pbf` extracts and enriches downhill pistes
   (`piste:type=downhill` line ways, excluding `area=yes` polygons, propagating missing `name`/`ref`/
   `difficulty` from parent relations) and active lifts (`aerialway`) using **IGN `RGE ALTI HIGHRES`
   float32 BIL tiles only** (`tm=13` near field, `tm=11` far field).
2. Ray-cast 360-degree horizon profiles (`180` uint8 bytes per key point, `0.5°` step, Earth-curvature
   corrected) strictly in the same IGN DEM datum (`z_dem + 1.5 m`) to avoid observer-underground
   artifacts caused by mixing different elevation datasets.
3. Ship **15 major French Alpine pilot ski areas** first under `app/data/ski-pistes/` (`index.json` +
   deterministic per-area `<area_id>.json.gz` files + `NOTICE.md` under ODbL 1.0 + Licence Ouverte
   2.0). Expanding to all 260 French resorts and abroad stays a later step.
4. Expose read-only cached endpoints:
   - `GET /v1/ski/pistes`: index of pilot areas with counts, bounds and gzip byte sizes.
   - `GET /v1/ski/pistes/{area_id}`: full piste and lift metadata for pilot areas
     (`status: "available"`), an empty `status: "outside_coverage"` answer for known non-pilot areas,
     and `404` for unknown identifiers (no path traversal possible).
5. Enforce honesty invariants: `open_status` is always `null` (no invented open/closed or grooming
   status), missing OSM tags stay `null`, lift ascent durations mark `duration_source` (`osm_tag` vs
   `estimated_by_kind`), and downstream weather/snow comfort proxies never replace Météo-France's
   official avalanche bulletin (BRA).

## Consequences

- Zero upstream network calls at API run time and zero extra load on `/v1/snapshot` or
  `/v1/ski/snow-summary`: clients download a single small per-area file only when opening a resort.
- Clear commercial licensing: `osm_ski_pistes` (ODbL 1.0, derivative database notice included) and
  `ign_rge_alti` (Licence Ouverte 2.0), both `allowed` in `app/commercial.py`.
- A future web/mobile PR can render IGN `RGE ALTI` 3D relief and compute hourly sun/shade, snow
  proxies and cycle times purely client-side using existing `/v1/point?compact=false` forecasts.

## Amendment of 2026-12-22: one rule for the side a stretch faces

This amends the record above; the lines above are left as they were written.

- **What was wrong.** The builder wrote `exposure_cardinal = "flat"` below 2 degrees of mean slope and `exposure_class =
  "flat"` below 3 degrees: 105 of the 3 619 bundled stretches said "flat" in one field and a side in the other (a 2.8-degree
  link at Alpe d'Huez: `SW` and `flat`). With no sloped terrain sample under a stretch, its bearing stood in for the terrain
  aspect and still gave it a side.
- **Rule now** (`tools/build_ski_pistes.py`, `exposure_of`): one threshold, `FLAT_SLOPE_DEG = 2.0` (the value of
  `terrain_horizon.compute_slope_aspect_tpi`, ADR 0106), judged on the stored 0.1-degree `avg_slope_deg` so anyone can check a
  file; `exposure_cardinal` is the 8-sector side and `exposure_class` its group (adret SE to SW, ubac NW to NE, east, west);
  both are `"flat"` below the threshold or without a terrain aspect.
- **Which field the rose reads.** The rose of the HA card (Mountain page, #444) counts runs by `exposure_cardinal`: 8
  sectors, as a rose needs. `exposure_class` (4 groups) cannot draw it and stays an API summary (`exposure_counts`).
- **The bundled catalogue** was re-derived offline from its stored `terrain_aspect_deg` and `avg_slope_deg`
  (`tools/reclassify_ski_exposure.py`, no OSM or IGN request): 111 stretches changed (the 105 above, and 6 at a sector edge
  or on the rounding of the slope), 0 left inconsistent. The rose of the HA card is unchanged at Brévent/Flégère (35 runs:
  NE 4, E 13, SE 14, S 4) and at Tignes/Val d'Isère (177 runs). Stretches whose terrain was flat everywhere keep the bearing
  they were given until their area is rebuilt.
