# 0110. Hiking weather fields on `/v1/points` and IGN trail source decisions

- Status: accepted
- Date: 2026-12-21
- Relates to: [ADR 0047](0047-multi-point-weather.md), [ADR 0103](0103-freezing-level-from-gfs-alone.md), [ADR 0106](0106-terrain-horizon-profile-and-dem-licences.md)

## Context

Extending Vigie's route weather feature to full-day mountain hikes (departure window, wind chill, ridge exposure, solar radiation,
freezing-level crossing, and shelter bailouts) requires four hourly quantities that the backend already fetches and caches for
`/v1/point`:

- `feels_like_c` (`apparent_temperature`),
- `dew_point_c` (`dew_point_2m`),
- `shortwave_wm2` (`shortwave_radiation`),
- `freezing_level_m` (GFS 0.25° alone through Open-Meteo, ADR 0103).

Because `GET /v1/points` builds its `hourly` and `medium_hourly` lists by filtering cached `HourlyWeatherPoint` instances against
`set(PointsHour.model_fields)`, omitting those four fields from `PointsHour` forced clients either to drop them or to make extra
per-point `/v1/point` calls.

In parallel, an audit of French hiking trail, shelter, and elevation sources was completed on 2026-12-21 (following ADR 0106's
review of the IGN Géoplateforme API terms of use).

## Decision

1. **Expose four cached hourly fields on `PointsHour` (`GET /v1/points`)**:
   - Add `feels_like_c`, `dew_point_c`, `shortwave_wm2` (`ge=0.0`), and `freezing_level_m` to `PointsHour` in `app/models/schemas.py`,
     all defaulting to `None`, with the same types, bounds, and descriptions as `HourlyWeatherPoint`.
   - Zero extra upstream Open-Meteo or Météo-France gateway calls are added; `aggregator.py` already constructs `PointsHour` rows
     from the cached hourly forecast via `POINTS_HOUR_FIELDS = set(PointsHour.model_fields)`.
   - Any field absent from a provider response remains `None` (never synthesized or substituted).

2. **Record the selected hiking data and pacing architecture** (implementation follows in dedicated PRs):
   - **Elevation and terrain shadows**: use IGN (`RGE ALTI` / `LiDAR HD`, Licence Ouverte 2.0) in France and `COP-DEM-GLO-30-F`
     outside France (ADR 0106). AWS Terrain Tiles (Terrarium) remain excluded.
   - **Trail catalogue**: use IGN `BDTOPO_V3` (`itineraire_autre`, `zone_d_activite_ou_d_interet` refuges/mountain shelters, and
     `TRACES.RANDO.HIVERNALE:traces_rando_hivernale` for winter routes) in V1, complemented by offline Geofabrik OSM PBF extracts
     in V2. Waymarked Trails (non-commercial terms) and runtime public Overpass queries (unstable HTTP 502/504 responses observed)
     are excluded.
   - **Hiking pace presets**: `Classique` (Munter, default), `Tranquille`, and `Soutenu` (Tobler × 0.85).

3. **Update `ign_bdtopo` terms of use**:
   - Update the `ign_bdtopo` entry in `app/commercial.py` and the matching `sources.d/` fragments to cite the verified IGN
     Géoplateforme API terms of use (`cartes.gouv.fr/cgu/`, version 2024-10-15, read 2026-12-21), mirroring ADR 0106's update for
     `ign_rge_alti`: commercial apps by Developers are covered, geodata is free under its dataset licence (Licence Ouverte 2.0),
     and per-IP fair-use limits apply (30 req/s WFS, 10 req/s routing, no cap on TMS/WMTS; HTTP 429 for 5 s when exceeded).

## Honest limits

- `cape` and `uv_index` are not available from `meteofrance_seamless` and are not added to `PointsHour` here.
- `freezing_level_m` comes from GFS 0.25° alone (~25 km grid) without an elevation argument (ADR 0103); in valleys or below
  summits the local air temperature can be on the other side of 0 °C.
- `numero` (GR/PR identifier) is frequently empty in `BDTOPO_V3:itineraire_autre`; richer trail numbering awaits offline Geofabrik
  OSM PBF ingestion in V2.
- Shelter bailouts derived from `BDTOPO_V3:zone_d_activite_ou_d_interet` are indicative straight-line references, not routed escape
  trails.
