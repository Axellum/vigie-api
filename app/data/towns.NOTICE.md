# Notice: `towns.json.gz`

This file is a bundled list of towns derived from three sources: the **Liste des communes de France** (data.gouv.fr, Licence Ouverte 2.0), **Natural Earth** (public domain) and **OpenStreetMap**, through the tiles of the base map of the site (OpenFreeMap). The rows that come from OpenStreetMap (identifier `bm-…`, the last ones of the file) and the file as a whole are shared under **ODbL 1.0**. The Python code in this repository stays under MIT.

| | |
| --- | --- |
| **Licences** | Open Data Commons Open Database License (**ODbL 1.0**): <https://opendatacommons.org/licenses/odbl/1-0/>; **Licence Ouverte / Open Licence 2.0 (Etalab)**: <https://www.etalab.gouv.fr/licence-ouverte-open-licence/>; Natural Earth: public domain (<https://www.naturalearthdata.com/about/terms-of-use/>) |
| **Credits** | `© OpenStreetMap contributors` (<https://www.openstreetmap.org/copyright>) · `Liste des communes de France (Ville de rêve, data.gouv.fr), Licence Ouverte 2.0` · `Natural Earth` |
| **Sources** | The two files pinned in `tools/build_towns.py`; the tiles of the `light` theme of the base map of the site (`/data/basemap/20261122/`, 1,586 tiles, the planet of OpenFreeMap of 2026-11-22, pinned by a digest in `tools/build_towns.py`), whose data are © OpenStreetMap contributors and whose schema is OpenMapTiles (CC-BY 4.0). Read once, offline, by `tools/build_towns.py` (`tools/base_map_places.py`) |
| **What was taken** | From the tiles: the name (and its French and Latin or English forms), the class (city, town, village), the position and the identifier of the feature of the `place` layer; nothing else |
| **What was added** | The choice of which places (the cells of the weather grid that a map asks and the other two sources leave without a town, best first, within the ceiling of requests of one read: ADR 0090), the country of the position (Natural Earth's borders, `app/data/countries.geojson.gz`) and the stable identifier `bm-<id of the feature>` |
| **Endorsement** | None. OpenStreetMap contributors, OpenFreeMap, the publishers of the communes list and Natural Earth did not build, verify, or endorse this file or this API |
| **Warranty** | **None.** A place of the base map is where the map draws it, which can be a few kilometres from the town hall of a town the list already holds |
