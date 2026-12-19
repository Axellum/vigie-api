# Recorded VigiEau answers

Real responses from the public VigiEau API (`https://api.vigieau.gouv.fr`), recorded on **2026-11-15** and played back by the tests (no test reaches the network).

| File | Endpoint & Query | What it covers |
| --- | --- | --- |
| `zones_v2_paris.json` | `GET /api/zones/v2?lat=48.8566&lon=2.3522` | HTTP 200: 3 active `vigilance` zones (`AEP`, `SUP`, `SOU`) in department `75`, all `availability` entries `available` with `freshness: "updating"` |
| `zones_v2_toulouse.json` | `GET /api/zones/v2?lat=43.6047&lon=1.4442` | HTTP 200: `alerte_renforcee` (`AEP`, `SUP`) in department `31`, nullable `code`/`idSandre`/`gid`/`CdZAS` (`null` on `8420726`), and `SOU` `availability.status = "unavailable"` |
| `zones_v2_nantes.json` | `GET /api/zones/v2?lat=47.2184&lon=-1.5536` | HTTP 200: `alerte` (`AEP`, `SUP`) in department `44`, and `SOU` `availability.status = "confirmed_none"` |
| `zones_v2_unavailable_london.json` | `GET /api/zones/v2?lat=51.5074&lon=-0.1278` | HTTP 200: outside coverage, `zones: []` and all 3 water types `unavailable` with `asOf: null` |
| `zones_v2_lyon_latlon.json` | `GET /api/zones/v2?lat=45.76&lon=4.84` (Lyon, **recorded on 2026-12-18**) | HTTP 200, 281 bytes: no active zone, so no department; `availability` is `unavailable` for the three water types with `asOf: null` ("not known", not "nothing in force") |
| `zones_v2_lyon_latlon_commune.json` | `GET /api/zones/v2?lat=45.76&lon=4.84&commune=69123` (Lyon, **recorded on 2026-12-18**) | HTTP 200, 368 bytes: the same point with its commune, `confirmed_none` for the three water types, `asOf: 2026-12-15T16:09:02.666Z`. Both Lyon files were first saved by a read-only audit of the same day; the same two requests, replayed while writing the change, answered with the same size, statuses and `asOf` |
| `zones_v2_toulouse_latlon_commune.json` | `GET /api/zones/v2?lat=43.6&lon=1.44&commune=31555` (Toulouse, **recorded on 2026-12-18 at 16:55 UTC**) | HTTP 200, 365 bytes: no zone; `confirmed_none` for `AEP` and `SUP` (`asOf: 2026-12-18T16:01:56.294Z`) and `unavailable` for `SOU` (`asOf: 2026-08-20T09:43:35.465Z`). The same point without its commune, asked at the same minute, answered byte for byte as `zones_v2_lyon_latlon.json` |
| `zones_v2_ivry_cell.json` | `GET /api/zones/v2?lat=48.82&lon=2.38` (the grid node of Ivry-sur-Seine, **recorded on 2026-12-18 at 16:55 UTC**) | HTTP 200, 20,781 bytes: three `vigilance` zones (`AEP`, `SUP`, `SOU`) of department `94`, all `availability` entries `available`. The node is in Paris (75) by the bundled shapes, Ivry (48.812, 2.388) in the 94 |
| `zones_v2_halluin_node_without_zone.json` | `GET /api/zones/v2?lat=50.78&lon=3.1` (the VigiEau node nearest to the grid node of Halluin, **recorded on 2026-12-18 at 21:41 UTC**) | HTTP 200, 281 bytes: no zone, the three water types `unavailable` with `asOf: null`. The node 50.78, 3.08, asked at 21:42 UTC, answered byte for byte the same |
| `zones_v2_halluin_node_with_zone.json` | `GET /api/zones/v2?lat=50.78&lon=3.12` (the third node of the cell of Halluin, **recorded on 2026-12-18 at 21:43 UTC**) | HTTP 200, 29,216 bytes: three `vigilance` zones (`AEP`, `SUP`, `SOU`) of department `59`, "Bassins versants de la Marque et de la Deûle", `asOf: 2026-12-18T16:05:17.564Z`. The node 50.78, 3.14, asked at 21:42 UTC, answered byte for byte the same |
| `zones_v2_commune_ambiguous.json` | `GET /api/zones/v2?commune=31555` | HTTP 409: `ZONE_LOCATION_AMBIGUOUS` with `zoneTypes: ["SUP"]` |
| `departements.json` | `GET /api/departements` | HTTP 200: 101 French departments (96 metropolitan + 5 overseas: `971`–`974`, `976`), spanning `null`, `vigilance`, `alerte`, `alerte_renforcee`, and `crise` |
| `publication.json` | `GET /api/zones/publication` | HTTP 200: publication metadata (shows full bulk GeoJSON exists; Vigie does not download the 315 MB file) |

Licence of the content: Licence Ouverte 2.0 (Etalab), Ministère de la Transition écologique (`VigiEau`). Provided for information only; prefectural decrees published in the Recueil des Actes Administratifs (RAA) remain legally authoritative. See `SOURCES.md`.
