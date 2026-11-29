# Notice: `ski-areas.json.gz`

This file is a **database made from OpenStreetMap and from the IGN's BD TOPO and RGE ALTI**. It is **not** under the MIT licence of the code of this
repository: the part made from OpenStreetMap is under the licence of the database it comes from, and any copy or adaptation of it must be
too. The IGN's part is under the Licence Ouverte and needs only its credit.

| | |
| --- | --- |
| **Licence** | Open Data Commons Open Database License (**ODbL 1.0**): <https://opendatacommons.org/licenses/odbl/1-0/>. The terms of OpenStreetMap: <https://www.openstreetmap.org/copyright> |
| **Credit** | © OpenStreetMap contributors (with a link to <https://www.openstreetmap.org/copyright>); IGN, BD TOPO and RGE ALTI, Licence Ouverte 2.0, as `app/attribution.py` writes it (keys `osm_beaches_ski`, `ign_bdtopo`, `ign_rge_alti`) |
| **Source 1: OpenStreetMap** | The named ski areas (`landuse=winter_sports`, ways and multipolygons, with their outline), read through the Overpass API by `tools/build_beaches_ski_areas.py`; the date of the data is the file's `osm_data_utc` |
| **Source 2: IGN, BD TOPO** | The lifts in service (`transport_par_cable`: drag lifts, chairlifts, gondolas and cable cars, other lifts and moving carpets; not the cables for goods nor the zip lines), read through the WFS of the Géoplateforme (`data.geopf.fr`); the date it was read is the file's `ign_read_utc`. **Licence Ouverte 2.0** (`lov2` on <https://www.data.gouv.fr/datasets/bd-topo-r>, read on 2026-11-28) |
| **Source 3: IGN, RGE ALTI** | The height of the ground at both ends of each of those lifts, read through the altimetry service of the Géoplateforme (resource `ign_rge_alti_wld`) by the same tool on 2026-11-29; the BD TOPO's own height of a lift end is kept only where the RGE ALTI has none (`lift_ends` of the file says how many). **Licence Ouverte 2.0** (`lov2` on <https://www.data.gouv.fr/datasets/rge-alti-r>, read on 2026-11-29) |
| **What was added** | The lifts of each area (a lift whose middle is inside its outline), their count by kind, `foot_m` and `top_m` (the lowest and the highest ground at the ends of those lifts; `null` when none has a height), the outline simplified to about 50 m (`shape`, used to tell the distance to the area), the box (`bbox`), a point inside the area (`lat`, `lon`) and the identifier (`id`): explained in `tools/build_beaches_ski_areas.py` |
| **Endorsement** | None. The OpenStreetMap Foundation and its contributors and the IGN did not make, check or endorse this file or the API that uses it |
| **Warranty** | None. It says where ski areas and their lifts are, not whether they are open, nor their snow or their pistes. An area across the border counts its French lifts only |

## Share-alike, and what it means for this repository

- **This file** (and every database made from it) is ODbL 1.0 for what comes from OpenStreetMap; the IGN's lifts and heights keep their Licence
  Ouverte, which asks for the source and the date and, as the project reads it, lets them travel in the same file. Whoever receives the
  file receives this notice.
- **The code** of the API that reads it is a separate work under the MIT licence; the answers of `GET /v1/ski/areas` carry the credits of
  both sources. That reading of the licences is the project's, **not a lawyer's advice**.
