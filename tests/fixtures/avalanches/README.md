# Recorded avalanche bulletin fixtures (CAAML v6)

Genuine responses recorded verbatim from official open-data endpoints on `2026-11-15`:

- `slf_caaml_en.geojson`: `GET https://aws.slf.ch/api/bulletin/caaml/en/geojson`
  (WSL Institute for Snow and Avalanche Research SLF, CC BY 4.0, unscheduled bulletin
  valid `2026-11-15T16:00:00Z` to `2026-11-16T16:00:00Z`).
- `euregio_caaml_en.json`: `GET https://static.avalanche.report/bulletins/latest/EUREGIO_en_CAAMLv6.json`
  (Avalanche.report — Tirol, Südtirol, Trentino, CC BY 4.0 DEED, off-season snapshot
  whose last bulletin expired `2026-05-03T15:00:00Z`).
- `euregio_winter_caaml_en.json`: `GET https://static.avalanche.report/bulletins/2026-03-15/2026-03-15_EUREGIO_en_CAAMLv6.json`
  (Avalanche.report archived winter bulletin valid `2026-03-14T16:00:00Z` to
  `2026-03-15T16:00:00Z`, used to exercise active danger ratings, elevation bands,
  problems, and micro-region matching offline).

Recorded on `2026-11-16` from the Météo-France `DPBRA/v1` API (Licence Ouverte 2.0; the files hold no key):

- `meteofrance_bra_mont_blanc.xml`: `GET https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA?id-massif=3&format=xml`
  (massif 3, Mont-Blanc; danger 2 below and 3 above 2,700 m, typical situations 2 and 4, every aspect marked).
- `meteofrance_bra_haute_bigorre.xml`: same call with `id-massif=66` (Haute-Bigorre; danger 1, one band, typical situation 6 =
  "pas de situation prédominante", no aspect marked).
- `meteofrance_bra_haute_bigorre_rising.xml`: same call with `id-massif=66`, recorded on `2026-12-20` (the bulletin written on 19 December
  for the 20th: danger 2 rising to 3 during the day, `EVOLURISQUE1="3"`, "Indice de risque limité évoluant en marqué.").
- `meteofrance_bra_aravis.xml`: same call with `id-massif=2` (Aravis), recorded on `2027-01-01` (the bulletin written on 31 December for
  1 January: a storm, snow from 1,100 m, fresh snow on the last day and the two forecast).

Written by Météo-France with Paris wall-clock dates and CRLF line endings (converted to LF here, as everywhere in the repository).

Recorded on `2026-11-30` from NVE's avalanche API (Norwegian Licence for Open Government Data, NLOD; "Varsler fra
Snøskredvarslingen i Norge og www.varsom.no"), the answers kept whole and gzipped here:

- `nve_warnings_en_2026-03-10.json.gz`:
  `GET https://api01.nve.no/hydrology/forecast/avalanche/v6.3.2/api/Warning/All/2/2026-03-10/2026-03-11` (a past day of the
  2025-2026 season: 92 entries, the 46 regions for both days; on 10 March the 24 "A" regions have a warning, 18 at level 2,
  5 at level 3 and 1 at level 1, and the 22 "B" regions answer `RegId` 0 and level 0).
- `nve_warnings_en_2026-11-30.json.gz`: the same call for `2026-11-30/2026-12-01`, before the season: the 92 entries all
  answer `RegId` 0 and level 0.

Written by NVE with Norwegian wall-clock dates and no zone; the English edition leaves some long texts in Norwegian.
