# The learned rain: one real moment, and what the learning's own code says of it

`reference.npz`: 2024-01-02 at 06:30 UTC, 265 rain gauges of south-west France.

- `radar`: the 52 inputs the gateway works out from the radar images (`station`, `lat`, `lon`, `alt_m`: the gauges);
- `ground_*`: what the stations had measured (five 6-minute rains, newest first; temperature, humidity and wind of the hour);
- `expected_inputs`, `expected_chances`: the 16 other inputs worked out by SciPy, and the four probabilities given by scikit-learn, the
  two libraries the trees were learned with. `expected_without_air`: the same probabilities when no station gives the air.

Measures of Météo-France (Licence Ouverte 2.0), read on 2026-12-23 on data.gouv.fr. The radar inputs come from MLCast's copy of
Météo-France's mosaic (`FR-MF-prate` v0.1.0, CC-BY-4.0, https://github.com/mlcast-community).
