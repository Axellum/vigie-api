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
