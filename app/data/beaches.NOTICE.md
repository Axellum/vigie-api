# Notice: `beaches.json.gz`

This file is a **database made from the IGN's BD TOPO and from OpenStreetMap**. It is **not** under the licence of the code of this
repository: the part made from OpenStreetMap is under the licence of the database it comes from, and any copy or adaptation of it must be
too. The IGN's part is under the Licence Ouverte and needs only its credit.

| | |
| --- | --- |
| **Licence** | Open Data Commons Open Database License (**ODbL 1.0**): <https://opendatacommons.org/licenses/odbl/1-0/>. The terms of OpenStreetMap: <https://www.openstreetmap.org/copyright> |
| **Credit** | IGN, BD TOPO, Licence Ouverte 2.0; © OpenStreetMap contributors (with a link to <https://www.openstreetmap.org/copyright>), as `app/attribution.py` writes it (keys `ign_bdtopo`, `osm_beaches_ski`) |
| **Source 1: IGN, BD TOPO** | The named beaches (`detail_orographique` of nature `Plage`) and the land and sea limit at high water (`limite_terre_mer` of level `Plus hautes eaux`), read through the WFS of the Géoplateforme (`data.geopf.fr`) by `tools/build_beaches_ski_areas.py`; the date it was read is the file's `ign_read_utc`. The waters on land (`surface_hydrographique`, `troncon_hydrographique`), read the same way on 2026-12-28, only tell whether a beach is beside water. **Licence Ouverte 2.0** (`lov2` on <https://www.data.gouv.fr/datasets/bd-topo-r>, read on 2026-11-28) |
| **Source 2: OpenStreetMap** | Read through the Overpass API by the same tool; the date of the data is the file's `osm_data_utc` (the oldest of the answers). Taken: the named beaches (`natural=beach`, not those tagged private or disused), and which of them are in a theme park (`tourism=theme_park`) or a place to swim (`sport=swimming`) |
| **Source 3: the bathing sites** | "Qualité des sites de baignade", TACCT on data.gouv.fr, **Licence Ouverte 2.0**, the file `app/data/sea-places.NOTICE.md` describes. Nothing of it is written here: it only tells whether a beach beside a pond has a watched bathing site within 1 km |
| **What was added** | What is not a beach (the name of a whole stretch of coast, such as "Côte d'Opale", which the BD TOPO files as a beach; a beach whose name says it is no more or is closed; a beach far from the sea with no water of the BD TOPO beside it, or with a pond only where nothing says that one bathes), the merge of the two sources (a beach of OpenStreetMap near an IGN beach of the same name, or very near any IGN beach, is that beach), `water` (a beach within 1 km of the IGN's limit at high water is by the sea unless it is on a lake there, any other is on a lake or a river), `exposure` (whether a beach by the sea faces the open sea, from the shape of the same limit and the reefs, `natural=reef`, of OpenStreetMap: `tools/beach_exposure.py`; 451 beaches, 56 of them overseas, that have calm water, or may have it, on the IGN's aerial photographs, BD ORTHO, have none), the choice of the territories the BD TOPO reaches and the identifier (`id`): explained in `tools/build_beaches_ski_areas.py` |
| **Endorsement** | None. The IGN, the OpenStreetMap Foundation and its contributors did not make, check or endorse this file or the API that uses it |
| **Warranty** | None. It says where beaches are, not whether they are monitored, open or safe, nor the water of today |

## Share-alike, and what it means for this repository

- **This file** (and every database made from it) is ODbL 1.0 for what comes from OpenStreetMap; the IGN's rows keep their Licence
  Ouverte, which asks for the source and the date and, as the project reads it, lets them travel in the same file. Whoever receives the
  file receives this notice.
- **The code** of the API that reads it is a separate work under its own licence; the answers of `GET /v1/beaches` carry the credits of
  both sources. That reading of the licences is the project's, **not a lawyer's advice**.
