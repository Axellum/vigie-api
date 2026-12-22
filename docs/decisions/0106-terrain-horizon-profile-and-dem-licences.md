# 0106. Pure geometric 10 m terrain horizon profiles and DEM licence audit

- Status: accepted
- Date: 2026-12-21
- Relates to: [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md)

## Context

Mountain valleys and coastal cliffs lose significant direct sunlight behind surrounding ridges, and local exposure alters wind shelter.
Offline tests evaluated a two-stage microclimate downscaling design:

1. **Stage 2 (10 m geometric / local)**: exact point elevation, 360-degree terrain horizon profile (Earth-curvature corrected),
   sky view factor (SVF), slope/aspect/TPI, and 8-sector Winstral Sx wind shelter index. Quantizing 180 azimuths (2-degree step,
   0.5-degree precision over 0..90 degrees) gives a **180-byte** payload per point and computes a full day of topographic sunrise/sunset
   in **0.18 to 0.29 ms** on CPU. Across 6 contrasting French test sites on 21 December (UTC):
   - Chamonix centre: `07:17-15:44` flat -> `11:30-14:07` topographic (375 min lost, 73.8 %, SVF 0.876)
   - Aiguille du Midi: `07:17-15:44` -> `07:17-15:42` (2 min lost, 0.4 %, SVF 0.997)
   - Grenoble centre: `07:19-15:51` -> `08:35-14:22` (165 min lost, 32.2 %, SVF 0.963)
   - Sallanches (Arve): `07:18-15:45` -> `08:07-14:32` (122 min lost, 24.0 %, SVF 0.957)
   - Plage du Minou (Brest): `08:13-16:19` -> `08:21-16:19` (8 min lost, 1.6 %, SVF 0.998)
   - Paris-Montsouris: `07:48-15:49` -> `07:59-15:30` (30 min lost, 6.2 %, SVF 0.999)
2. **Stage 1 (100 m weather downscaling, 30 stations in departments 74, 38 and 29, 1 year `2025-12-15` to `2026-12-10`)**:
   an ablation isolating topography from global bias showed a **+12.7 %** pure topographic gain on `Tn` during calm clear nights
   (`1.851 -> 1.616 C`, `tpi_500m` top feature), **+5.8 %** on all nights, **+2.8 %** on wind `FXY`, and **-1.1 %** on daytime `Tx`
   (convective mixing makes 100 m relief unhelpful for `Tx`).

## Licence audit (`app/commercial.py`)

Before adding any DEM source to `vigie-api`, the licence entries and upstream terms were reviewed:

- **`ign_rge_alti`** (already in `app/commercial.py`, read 2026-11-29): **`allowed`** under Licence Ouverte 2.0 (`lov2`), including
  commercial reuse with source and date credit. The terms of use of the Géoplateforme REST service (`data.geopf.fr`) itself are still
  not verified and are not called at run time here.
- **`copernicus_dem`** (already in `app/commercial.py`, read 2026-11-30): **`allowed`** for WorldDEM-90 (`COP-DEM-GLO-90-F`) with
  mandatory DLR/Airbus/EU/ESA notice and liability waiver, via our self-hosted Open-Meteo copy. Reading the full licence PDF for
  GLO-30 (`COP-DEM-GLO-30-F`) remains required before bundling or fetching 30 m Copernicus tiles.
- **AWS Terrain Tiles (`elevation-tiles-prod`, Mapzen/Tilezen Terrarium)**: composite dataset aggregating EU-DEM (Europe), SRTM
  (with U.S. NGA international copyright notices noted in `tilezen/joerd/docs/attribution.md`), USGS 3DEP/GMTED2010 and ETOPO1 (NOAA),
  with no single unified open licence. Under `vigie-api`'s conservative rule (a composite block takes the most restrictive status),
  Terrarium tiles are **excluded** as a bundled or runtime dependency. Any future pre-built horizon data should come from
  `IGN RGE ALTI` (France) and `Copernicus DEM` (once GLO-30 is checked).

## Decision

1. Add `app/services/terrain_horizon.py` as a **pure, DEM-agnostic, zero-network, zero-ML** module using only `numpy` and the
   standard library:
   - 180-byte `uint8` horizon encoder/decoder (`step_deg=2`, 0.5-degree resolution, range `0..90` degrees; rejects wrong sizes,
     non-finite inputs, and bytes above `180`).
   - Near/far ring horizon computation with Earth-curvature correction (`d^2 / (2 R)`), Sky View Factor (`mean(cos(h)^2)`),
     central-difference slope/aspect/TPI (100 m and 1 km), and 8-sector Winstral Sx upwind slope angles (100..1000 m).
   - Vectorized NOAA solar position and `shadow_day_stats()`, returning `None` when no horizon profile is supplied (ADR 0001: never
     fabricate a flat horizon to stand in for missing terrain) and `lost_pct=None` when flat daylight is zero (polar night).
2. Do **not** fetch live IGN or Terrarium tiles at run time and do **not** change `/v1/point`, `/v1/snapshot`, or the embedded frame
   in this change. No new credit or `sources.d/` row is added because no external data source is read or bundled.
3. Defer Stage 1 (100 m `Tn` downscaling) until a verified IGN/Copernicus raster pipeline supplies real terrain features across more
   regions and seasons, and do not apply 100 m relief downscaling to `Tx`.

## Honest limits

- Urban building shadows (e.g. street canyons or terraces in Paris or Grenoble) are not represented in a bare-earth DEM; they would
  require LiDAR HD / BD TOPO surface data.
- `shadow_day_stats()` uses geometric solar elevation without atmospheric refraction, matching the offline shadow prototype; flat
  sunrise/sunset times can therefore differ slightly from refracted ephemeris tables.
- Stage 1 `Tn` validation covers only 30 stations in 3 departments and 1 year so far.

## Licence verification and IGN RGE ALTI builder update (2026-12-21)

1. **IGN Géoplateforme API terms of use (`https://cartes.gouv.fr/cgu/`, version 2024-10-15, read 2026-12-21)**:
   - Explicitly defines Developers building commercial or non-commercial websites/applications.
   - States that using geodata and geoservices on the Géoplateforme is free (unless a dataset specifies another licence; default is
     Licence Ouverte Etalab).
   - Annex 3 Art. 3.2 per-IP fair-use limits (HTTP 429 for 5 s when exceeded): **5 req/s** for Altimetry, **40 req/s** for
     WMS-Raster, **30 req/s** for WFS, **5 req/5s** for Download (5 min ban), no cap on WMTS.
   - Updated `ign_rge_alti` in `app/commercial.py` and `sources.d/` fragments accordingly.
2. **Copernicus DEM licences PDF (`copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf`, read 2026-12-21)**:
   - Pages 22-24 (**`COP-DEM-GLO-30-F`**, Global 30 m Full, Free & Open, available as COGs on AWS S3 `copernicus-dem-30m`):
     worldwide, unlimited-time reproduction, distribution, communication to the General Public, and adaptation free of charge, with
     no non-commercial restriction. Adapted products must include:
     `"produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved"`
     and the liability sentence:
     `"The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30"`.
   - **Warning (pages 11-18)**: `COP-DEM-EEA-10-R` (10 m) and `COP-DEM-GLO-30-R` are restricted licences and must **not** be used
     for general-public commercial redistribution.
3. **Offline builder (`tools/build_horizon_profiles.py`)**:
   - Uses IGN Géoplateforme WMS-Raster (`ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES`, `image/x-bil;bits=32`, WMS 1.3.0 `EPSG:4326`) and
     Altimetry (`ign_rge_alti_wld`) with disk caching and `--pace-s` (default `0.5 s`), zero `rasterio`/`PIL`/Terrarium dependency,
     and no runtime HTTP call from the API.
   - Live smoke test on 3 French sites (2026-12-21, `512x512`, near `2.6 km` ~`10.2 m/px`, far `18.5 km` ~`72.3 m/px`):
     - **Chamonix centre**: `alt_ign_point=1035.7 m`, `alt_near_center=1035.6 m` (`0.1 m` agreement), `svf=0.882`,
       `horizon_max=29.2 deg @ 128 deg`, `nodata_near=0.0 %`, **`nodata_far=7.64 %` (`far_incomplete=true`, cross-border gap)**;
       21 Dec lost `319 min` (`62.8 %`; lower than the Terrarium prototype's `375 min` where foreign ridges are absent from RGE ALTI),
       21 Jun lost `265 min` (`28.4 %`).
     - **Grenoble centre**: `alt_ign_point=212.3 m`, `alt_near_center=212.2 m`, `nodata=0.0 %`, `svf=0.985`,
       `horizon_max=13.9 deg @ 10 deg`; 21 Dec lost `92 min` (`17.9 %`, noon horizon `2.5 deg`), 21 Jun lost `47 min` (`5.1 %`).
       *(Note: lower winter loss than the earlier Terrarium `z=13/z=11` figure of `165 min` / noon horizon `10.5 deg`; the cause is
       not yet isolated — likely differences in bare-earth vs composite DEM sampling and ridge distance — and should be checked before
       shipping pre-built valley profiles.)*
     - **Paris-Montsouris**: `alt_ign_point=72.4 m`, `alt_near_center=72.5 m`, `nodata=0.0 %`, `svf=0.998`,
       `horizon_max=5.3 deg @ 232 deg`; 21 Dec lost `47 min` (`9.8 %`), 21 Jun lost `7 min` (`0.7 %`).
   - Next step for cross-border French Alps/Pyrenees sites: fill `far_incomplete` nodata regions strictly from `COP-DEM-GLO-30-F`
     (with its mandatory credit and liability notice) rather than leaving foreign ridges blank or using restricted `-R` products.

## Grenoble datum-mismatch diagnosis and Copernicus GLO-30 cross-border fill (2026-12-21)

1. **Grenoble `92 min` (IGN) vs `165 min` (Terrarium) root cause**:
   - Comparing the IGN far-field grid and Terrarium `z=11` shows `0.0-0.2 deg` agreement across azimuths (`az=0: 13.1/13.1`,
     `90: 5.7/5.7`, `120: 6.9/6.9`, `150: 4.0/4.0`, `180: 2.4/2.4`, `210: 4.4/4.4`, `240: 10.7/10.5`, `270: 8.2/8.2`).
   - The earlier Terrarium prototype subtracted bare-earth `z0 = 212.3 m` (IGN69) from `dem_near = 217.1 m` (Terrarium DSM/EGM96,
     `+4.8 m` higher) at `d = 25 m`, creating a phantom `atan2(4.8, 25) = 10.9 deg` near-field wall (`noon_horizon_deg = 10.5 deg`,
     `165 min` lost).
   - **Invariant**: `z0` and `dem_near` must come from the same DEM and vertical datum. External DEM filling may only patch
     nodata cells in `dem_far`.
2. **Pure-Python `COP-DEM-GLO-30-F` COG filler (`tools/copernicus_cog.py` + `tools/build_horizon_profiles.py --fill-far-copernicus`)**:
   - Uses only standard-library `math`, `struct`, and `zlib` plus `numpy` and `httpx` (HTTP Range requests for COG header and
     overlapping DEFLATE Predictor=3 float32 tiles; HTTP 404 ocean tiles map to `0.0 m`). No `rasterio`, `GDAL`, or `tifffile`.
   - `build_site_profile()` fills **only** `dem_far` nodata cells (never `dem_near` or `z0`), records `far_fill_source`
     (`"copernicus_dem_glo30_f"` or `None` when `0 %` filled), `far_filled_pct`, and `attribution` (appending the verbatim
     DLR/Airbus/EU/ESA notice and liability waiver only when Copernicus data is actually used).
   - Live 3-site verification (2026-12-21, `512x512`, cached offline):
     - **Chamonix**: `nodata_far_pct` dropped **`7.64 % -> 0.0 %`**, `far_filled_pct = 7.64`, `far_incomplete = false`,
       `far_fill_source = "copernicus_dem_glo30_f"`, 20,020 border cells filled (`490.2..3293.1 m`, median `2241.9 m`).
       On overlapping IGN/GLO-30 pixels: median abs diff **`9.1 m`** (`p95 = 45.0 m`), IGN max `4771.5 m` vs GLO-30 max `4800.7 m`.
       `svf = 0.882`, `horizon_max_deg = 29.2 @ 128`, and `dec21 lost_min = 319` (`62.8 %`) remain unchanged because the border
       cells lie behind closer French ridges.
     - **Grenoble** and **Paris-Montsouris**: `nodata_far_pct = 0.0 %`, `far_filled_pct = 0.0`, `far_fill_source = null`,
       `attribution = ["IGN RGE ALTI (Licence Ouverte 2.0)"]` (**0** Copernicus requests).

## Review of 2026-12-22 (code review before any wiring)

A review of the merged code, not of the offline benches, found the following; the code fixes are in the same change as this
section.

- **Fixed in `app/services/terrain_horizon.py`**: `tpi_100m` and `tpi_1km` averaged the `-1e6` nodata sentinel the builder writes
  (a 500 m flat grid with a third of nodata gave `tpi_1km = 246649.7`); a disc that holds nodata now gives `None`.
- **Fixed in `tools/build_horizon_profiles.py`**:
  - the observer: past `Z0_MAX_GAP_M = 1.0 m` between the point altitude and the near grid's own centre, the grid centre is the
    observer, recorded as `z0_source` with `z0_gap_m` (2 m below a flat grid lifted the horizon to 4.6 degrees at the first ring:
    the same failure as the Grenoble prototype above, inside one DEM);
  - the cache: a WMS grid's file name now carries the place and the radius (a rerun with another `--near-radius-m` read a grid
    drawn for the old one, with the wrong metres per pixel), and an answer is written only once it parses, through a temporary
    file (an XML `ServiceException` sent with a 200 was cached and failed every rerun).
- **Corrections of this record**:
  - decision 2 says no `sources.d/` row is added; the follow-up change (#438) did add `sources.d/ign-rge-alti-cgu.md` and
    `sources.d/ign-rge-alti-services.md`, which update the existing `ign_rge_alti` line. The licence audit above says the
    Géoplateforme terms are "not verified": they were read on 2026-12-21 (version 2024-10-15), as the `ign_rge_alti` entry of
    `app/commercial.py` now says.
  - `COP-DEM-GLO-30-F`: the `copernicus_dem` entry of `app/commercial.py` names only `COP-DEM-GLO-90-F` (read through
    Open-Meteo). The GLO-30 tiles fetched by `tools/copernicus_cog.py` fall under the same Copernicus DEM licence document, but
    that entry must name them, with its date of reading, before a GLO-30 value reaches an answer.
  - The Chamonix gap (319 min with RGE ALTI against 375 min with the Terrarium prototype) is not explained by "foreign ridges
    absent from RGE ALTI": the GLO-30 fill of those cells left 319 min unchanged. A surface-model offset like Grenoble's is the
    likelier cause; not measured.
  - The day of `shadow_day_stats` is a UTC day: right for metropolitan France, wrong for the first and last lit minute far east
    or west (Nouméa: 0 and 1 439). Use it for metropolitan France only until it works on a local day.
- **Not reproducible from this repository**: the Terrarium figures (375 min, 165 min, +12.7 % on `Tn`) and the live 3-site
  figures came from network runs whose scripts and caches are not here.
- **Still open, before wiring**: pixel-is-area half-pixel offset of the GLO-30 tiepoint (~15 m, suspected, not checked); GLO-30 is
  a surface model in EGM2008 where RGE ALTI is a terrain model in IGN69 (only far nodata cells are filled, so the effect is small);
  no refraction term in the curvature (conservative).

## Amendment of 2026-12-22: the Chamonix sunshine times were wrong by about 47 minutes

This amends the record above; the lines above are left as they were written.

- **What was wrong.** The Chamonix line of the Context (`11:30-14:07` topographic, `375 min` lost) comes from the offline
  prototype, which took the observer elevation from IGN (`1035.7 m`) and the relief from Terrarium, `5.5 m` higher under the
  point. The observer stood below the surface it looked across: a phantom wall of 12 to 16 degrees at the first rings, the
  same failure as the Grenoble prototype diagnosed above. The flat times (`07:17-15:44`) were the true centre of the Sun on
  an airless horizon, 6 minutes off the almanac at each end. The `14:07` sunset is therefore about 47 minutes early.
- **Corrected figures** (this repository's builder, IGN RGE ALTI near and far grids with the GLO-30 fill of the cross-border
  cells, run on 2026-12-22, `z0_gap_m = 0.02`): flat `07:11-15:50` UTC, topographic **`11:26-14:54` UTC
  (`12:26-15:54` in Paris)**, `311 min` lost (59.8 %), 3.5 hours of sunshine on 21 December; 21 June `03:41-19:26` flat,
  `05:38-16:48` topographic, `275 min` lost. Other Terrarium figures of the Context (Aiguille du Midi, Grenoble, Sallanches,
  Brest, Paris) carry the same risk and are not to be quoted.
- **Independent check** (`docs/measurements/chamonix-sunset-reference-2026-12.md`, `tests/test_terrain_horizon_reference.py`):
  US Naval Observatory sunrise and sunset (`07:11` and `15:50` UTC on a flat horizon) and Sun positions, IGN RGE ALTI line
  profiles from the point towards azimuths 220 to 250 degrees worked by hand: the upper limb crosses the ridge at **14:55 UTC**.
  The builder's horizon agrees with the hand profiles within one 0.5-degree quantisation step.
- **Code changes in the same change**:
  - `compute_horizon_profile()` and `compute_sx_8sectors()` stand the observer on the DEM they sample: `z0` defaults to that
    grid under the observer, and a caller's `z0` more than `MAX_Z0_GAP_M = 1.0 m` away is refused (the builder already fell
    back to the grid since #443; the module now refuses it for every caller). `observer_height_m` lifts the eye explicitly.
  - `shadow_day_stats()` compares the apparent upper limb (standard refraction, Saemundsson 1986, plus 16 arcmin
    semi-diameter) with the horizon. The flat times are now the almanac's; on the Chamonix ridge this moves the sunset about
    3 minutes later. The "Honest limits" line on refraction no longer applies to the Sun; terrestrial refraction of the
    ridge (about 0.005 degrees at 8 km) is still neglected.
- **Precision to show.** The 180-byte format stores the horizon to 0.5 degrees: up to 2 minutes on a winter sunset at
  Chamonix, and a 0.5-degree horizon error moves it by about 4 minutes. Near midday the Sun barely clears the Mont Blanc side
  (20.7 against 20.1 degrees), so the morning end is far more sensitive: a time shown to users needs a margin (on the order
  of ±20 minutes in a deep valley) and the words "geometric, clear sky". No observation on the spot has been compared yet.
