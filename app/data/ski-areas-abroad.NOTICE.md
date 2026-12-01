# Notice: `ski-areas-abroad.json.gz`

This file is a **database made from OpenStreetMap, with heights made from the Copernicus DEM GLO-90**. It is **not** under the MIT
licence of the code of this repository: the part made from OpenStreetMap is under the licence of the database it comes from, and any copy
or adaptation of it must be too; the heights carry the obligations of the licence of the Copernicus WorldDEM-90.

| | |
| --- | --- |
| **Licence** | Open Data Commons Open Database License (**ODbL 1.0**): <https://opendatacommons.org/licenses/odbl/1-0/>. The terms of OpenStreetMap: <https://www.openstreetmap.org/copyright>. For the heights: the licence of the Copernicus WorldDEM-90 (COP-DEM-GLO-90-F, "Full, Free & Open"), in <https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf> (read on 2026-11-30) |
| **Credit** | © OpenStreetMap contributors (with a link to <https://www.openstreetmap.org/copyright>); for the heights: "produced using Copernicus WorldDEM-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved", as `app/attribution.py` writes them (keys `osm_beaches_ski`, `copernicus_dem`) |
| **Source 1: OpenStreetMap** | The named ski areas (`landuse=winter_sports`, ways and multipolygons, with their outline) and the lifts (`aerialway`: drag lifts, T-bars, J-bars, platters, rope tows, chairlifts, gondolas, cable cars, mixed lifts and moving carpets; not the cables for goods nor the zip lines, nor a lift tagged disused or abandoned), read through the Overpass API by `tools/build_beaches_ski_areas_abroad.py`, one question a country (the file's `countries`); the date of the data is the file's `osm_data_utc` |
| **Source 2: Copernicus DEM GLO-90** | The height of the ground at both ends of each of those lifts, read on 2026-11-30 through the elevation endpoint of an Open-Meteo server that holds Open-Meteo's copy of the Copernicus DEM GLO-90 (`copernicus_dem90`); `lift_ends` of the file says how many ends got a height. A **surface** model at 90 m: trees and buildings are in it |
| **What was added** | The lifts of each area (a lift whose middle is inside its outline, whatever country it stands in), their count by kind, `foot_m` and `top_m` (the lowest and the highest ground at the ends of those lifts; `null` when none has a height), the outline simplified to about 50 m (`shape`, used to tell the distance to the area), the box (`bbox`), a point inside the area (`lat`, `lon`), the country (the first country of the build whose area holds it), the leaving out of the areas the file of France already holds, and the identifier (`id`): explained in `tools/build_beaches_ski_areas_abroad.py` |
| **Endorsement** | None. The OpenStreetMap Foundation and its contributors, DLR, Airbus Defence and Space, the European Union, ESA and the other organisations in charge of the Copernicus programme did not make, check or endorse this file or the API that uses it |
| **Liability** | The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-90 |
| **Warranty** | None. It says where ski areas and their lifts are, not whether they are open, nor their snow or their pistes |

## Share-alike, and what it means for this repository

- **This file** (and every database made from it) is ODbL 1.0 for what comes from OpenStreetMap. The heights come with the obligations of
  article 6 of the licence of the Copernicus WorldDEM-90: its notice, the sentence on liability above, no suggested endorsement; whoever
  receives the file receives this notice and is bound by them in turn. That these obligations travel with an ODbL database is the
  project's reading, **not a lawyer's advice**.
- **The code** of the API that reads it is a separate work under the MIT licence; the answers of `GET /v1/ski/areas` carry the credits of
  every source.
