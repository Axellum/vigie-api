# Hub'Eau, recorded on 2026-11-29 around Nîmes

Answers of Hub'Eau (OFB, BRGM, Licence Ouverte) used by `tests/test_water_levels.py` and `tests/test_live_feeds_tool.py` (ADR 0057).
The readings keep two a hour (:00 and :30) to stay small.

- `hydro_stations_nimes.json`: `hydrometrie/referentiel/stations` within 20 km of 43.8367, 4.3601 (14 stations).
- `hydro_obs_nearby_6h.json`: `observations_tr` of those stations, 05:00 to 11:00 UTC.
- `hydro_obs_bernis_48h.json`, `hydro_obs_gard_48h.json`: 48 hours of the Vieux Vistre at Bernis and of the Gard at Sainte-Anastasie.
- `hydro_qmm_bernis.json`: the monthly mean flows of Bernis (`obs_elab`, `QmM`).
- `piezo_stations_nimes.json`: `niveaux_nappes/stations` in a box around Nîmes that measured since 2026-09-30.
- `piezo_chroniques_courbessac.json.gz`: the daily levels of Nîmes Courbessac since 1981 (`chroniques`, gzipped).
- `piezo_tr_courbessac.json`: its newest hourly levels (`chroniques_tr`).
