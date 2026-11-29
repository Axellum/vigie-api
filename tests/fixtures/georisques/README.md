# Géorisques, recorded on 2026-11-29

Answers of Géorisques' API v1 (Licence Ouverte 2.0) for the centre of Nîmes (INSEE 30189), used by `tests/test_place_risks.py`
and `tests/test_live_feeds_tool.py` (ADR 0057). The installations keep only the fields Vigie reads.

- `rapport_nimes.json`: `resultats_rapport_risque?latlon=4.3601,43.8367`, as received (it names the nearest street address: Vigie drops it).
- `rga_nimes.json`, `radon_30189.json`, `zonage_sismique_30189.json`: the clays at the position, the radon and the seismic zone of the commune.
- `icpe_nimes_5km.json`, `icpe_feyzin_5km.json`: `installations_classees` within 5 km of Nîmes (92, no Seveso) and of Feyzin (207, 14 Seveso).
- `rapport_barcelona_404.json`: the 404 of the report for a position outside France.
