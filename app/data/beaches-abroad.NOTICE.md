# Notice: `beaches-abroad.json.gz`

This file is a **database made from OpenStreetMap**. It is **not** under the licence of the code of this repository: it is under the
licence of the database it comes from, and any copy or adaptation of it must be too.

| | |
| --- | --- |
| **Licence** | Open Data Commons Open Database License (**ODbL 1.0**): <https://opendatacommons.org/licenses/odbl/1-0/>. The terms of OpenStreetMap: <https://www.openstreetmap.org/copyright> |
| **Credit** | © OpenStreetMap contributors (with a link to <https://www.openstreetmap.org/copyright>), as `app/attribution.py` writes it (key `osm_beaches_ski`) |
| **Source: OpenStreetMap** | Read through the Overpass API by `tools/build_beaches_ski_areas_abroad.py`, one question a country (the file's `countries`) and, for the coastline, the bounds of the country's coastline ways, then one question a box of 2° that holds a beach and lies within 0.1° of those bounds; the date of the data is the file's `osm_data_utc` (the oldest of the answers). Taken: the named beaches (`natural=beach`, not those tagged private or disused) and which of them lie within 1 km of the coastline (`natural=coastline`, the distance measured by Overpass from the beach's outline or point) |
| **What was added** | `water` (`sea` within 1 km of the coastline, `inland` otherwise), the merge of the pieces of one beach (two beaches of the same name closer than 1.5 km are one), the country (the first country of the build whose area holds the beach), the leaving out of the beaches the files of France already hold and of those that are drawn as an outline far from the sea with no water of OpenStreetMap within 150 m, and the identifier (`id`): explained in `tools/build_beaches_ski_areas_abroad.py` |
| **Endorsement** | None. The OpenStreetMap Foundation and its contributors did not make, check or endorse this file or the API that uses it |
| **Warranty** | None. It says where beaches are as mappers drew them (a sand surface tagged as a beach is listed), not whether they are monitored, open or safe, nor the water of today |

## Share-alike, and what it means for this repository

- **This file** (and every database made from it) is ODbL 1.0. Whoever receives the file receives this notice.
- **The code** of the API that reads it is a separate work under its own licence; the answers of `GET /v1/beaches` carry the credit of
  OpenStreetMap. That reading of the licence is the project's, **not a lawyer's advice**.
