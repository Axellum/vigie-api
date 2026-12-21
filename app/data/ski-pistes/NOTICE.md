# Notice: `app/data/ski-pistes/`

The files in this directory (`index.json` and `*.json.gz`) are a **database made from OpenStreetMap and from the IGN's RGE ALTI**. They are **not** under the MIT licence of the code of this repository: the part made from OpenStreetMap is under **ODbL 1.0**, and any copy or adaptation of it must be too. The IGN's part is under the **Licence Ouverte 2.0** (Etalab) and needs only its source and date.

| | |
| --- | --- |
| **Licence** | Open Data Commons Open Database License (**ODbL 1.0**): <https://opendatacommons.org/licenses/odbl/1-0/>. OpenStreetMap terms: <https://www.openstreetmap.org/copyright> |
| **Credit** | © OpenStreetMap contributors (<https://www.openstreetmap.org/copyright>); IGN, RGE ALTI, Licence Ouverte 2.0, as `app/attribution.py` writes it (keys `osm_ski_pistes`, `ign_rge_alti`) |
| **Source 1: OpenStreetMap** | Downhill ski pistes (`piste:type=downhill` ways, excluding `area=yes` polygons, plus parent piste relations for missing `name`/`ref`/`piste:difficulty` fallback) and active aerialways (`aerialway`), extracted offline from Geofabrik `.osm.pbf` by `tools/build_ski_pistes.py`. |
| **Source 2: IGN, RGE ALTI** | Ground elevations, terrain slopes, aspect, Sky View Factor, 8-sector Winstral `Sx` wind shelter, and 360-degree horizon profiles (`tm=13` near field, `tm=11` far field) from the Géoplateforme WMTS (`ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES`, `WGS84G_6_14`, `image/x-bil;bits=32`). **Licence Ouverte 2.0** (`lov2` on <https://www.data.gouv.fr/datasets/rge-alti-r>). |
| **What was added** | Downhill orientation (`was_flipped`), 3D length, average and 95th-percentile slope, terrain aspect (`adret`/`ubac`/`east`/`west`/`flat`), compact elevation profile, 180-byte quantized uint8 horizon profiles (`top`, `mid`, `bot`), Winstral `Sx` shelter, and plausible serving lift match (`lift_match`, with `duration_source`). |
| **Endorsement** | None. The OpenStreetMap Foundation and its contributors and the IGN did not make, check or endorse these files or the API that serves them. |
| **Warranty** | None. These files describe where pistes and lifts are and their relief geometry — **never** whether a piste or lift is open, closed, groomed or safe (`open_status` is always `null`). They never replace Météo-France's avalanche bulletin (BRA). |

## Share-alike

- These files (and every derivative database made from them) stay under **ODbL 1.0** for what comes from OpenStreetMap; the IGN heights carry the Licence Ouverte 2.0 credit and date. Whoever receives the files receives this notice.
- The API code that reads them stays under the MIT licence; answers from `GET /v1/ski/pistes` and `GET /v1/ski/pistes/{area_id}` carry the credits of both sources.
