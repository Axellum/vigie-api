# Géorisques, recorded on 2026-11-29

Answers of Géorisques' API v1 (Licence Ouverte 2.0) for the centre of Nîmes (INSEE 30189), used by `tests/test_place_risks.py`
and `tests/test_live_feeds_tool.py` (ADR 0057). The installations keep only the fields Vigie reads.

- `rapport_nimes.json`: `resultats_rapport_risque?latlon=4.3601,43.8367`, as received (it names the nearest street address: Vigie drops it).
- `rga_nimes.json`, `radon_30189.json`, `zonage_sismique_30189.json`: the clays at the position, the radon and the seismic zone of the commune.
- `icpe_nimes_5km.json`, `icpe_feyzin_5km.json`: `installations_classees` within 5 km of Nîmes (92, no Seveso) and of Feyzin (207, 14 Seveso).
- `rapport_barcelona_404.json`: the 404 of the report for a position outside France.

Recorded on 2026-12-20 for the centre of Étretat (INSEE 76254), whose node of 0.01° is at sea (ADR 0102):

- `rapport_etretat_sea_404.json`: the 404 of `resultats_rapport_risque?latlon=0.2000,49.7100`, the node of the centre (49.7066, 0.2050). The node to its
  north (0.2000,49.7200) answered the same 404.
- `rapport_etretat.json`: `resultats_rapport_risque?latlon=0.2100,49.7100`, the node to the east; the street address it names (`adresse`, and in `url`)
  is removed.
- `rga_etretat.json`, `radon_76254.json`, `zonage_sismique_76254.json`, `icpe_etretat_5km.json`: the clays at that node, the radon and the seismic
  zone of the commune, the installations within 5 km (10, none Seveso). Only the fields Vigie reads are kept, and the names of the installations
  with no Seveso status at all are removed (some are people's names), and their positions are kept to 0.01° (the tests do not read
  them).
