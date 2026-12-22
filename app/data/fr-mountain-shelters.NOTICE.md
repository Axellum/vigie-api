# `fr-mountain-shelters.json.gz` — Licence and notice

- **Data source**: **IGN** (Institut national de l'information géographique et forestière), through the Géoplateforme (`data.geopf.fr`):
  - **BD TOPO V3** (`zone_d_activite_ou_d_interet`, `nature IN ('Refuge','Abri de montagne')`), read on **2026-12-22** (`ign_bdtopo_read_utc: 2026-12-22T04:41:42.259Z`).
  - **RGE ALTI** (`ign_rge_alti_wld`, ground elevation at each representative point), read on **2026-12-22** (`ign_rge_alti_read_utc: 2026-12-22T04:41:46Z`).
- **Licence**: **Licence Ouverte 2.0 (Etalab)** (`lov2`) for both datasets, with the IGN Géoplateforme API terms of use (`cartes.gouv.fr/cgu/`, version 2024-10-15, read on 2026-12-21). Commercial reuse is allowed with source and date credit.
- **No OpenStreetMap / Overpass data**: this file contains zero ODbL data and is purely under Licence Ouverte 2.0 (Etalab).
- **Content (2,571 active entries, 116.5 KiB gzipped)**:
  - `718` `refuge` (`Refuge`) and `1,853` `shelter` (`Abri de montagne`); `1` entry marked `Non exploité` was skipped.
  - `1,973` named entries (`name` is kept `null` when absent — never invented).
  - `2,570` entries with rounded ground elevation `elevation_m` (`null` for the single point where RGE ALTI returned no height).
- **What Vigie computes (`derived`)**: deterministic identifier (`id`), polygon-to-point `representative_point()` (`lat`/`lon` rounded to 5 decimals), `country` (`"FR"`), and straight-line `distance_km` at query time.
- **Rebuilt by**: `tools/build_fr_shelters.py` (deterministic gzip output, zero network calls at API run time).
- **Important limits**: distances returned by the API are straight-line (not routed along a trail). **Opening state, guardianship, accessibility, water, and bed availability are never verified.** This catalogue is provided for orientation only and is not a safety guarantee.
- **Code licence**: the API code reading this file is under the MIT licence.
