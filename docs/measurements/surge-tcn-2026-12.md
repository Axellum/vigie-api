# Predictive storm-surge `SurgeTCN` — audit, ADR 0105 retraining, and pure-NumPy check (2026-12)

Companion measurements for [ADR 0108](../decisions/0108-surge-tcn-numpy-inference.md). All figures come from real offline runs on the 12 REFMAR gauges (11 Atlantic/Channel judged by [ADR 0056](../decisions/0056-storm-surge-at-high-water-measured-against-gauges.md) plus Marseille reported separately), split strictly Winter -> Winter:

- Train: `2024-11-01` to `2025-10-31` (Open-Meteo ERA5 archive, SHOM REFMAR `sources=4` with fallback `s2 -> s1`).
- Test: `2025-11-01` to `2026-04-30` (Open-Meteo `previous-runs-api`: `previous_day1` for `+24 h` and `previous_day2` for `+48 h`, **100.0 % coverage**).
- `datum_train_m` computed on the training window only; REFMAR persistence `persist_m2` (12-hour trailing mean, `min_periods=6`) lagged strictly by `lead_hours + 1` hours.

## 1. Original EOT20 ablation (reference before ADR 0105)

Atlantic and Channel (11 stations, high-water MAE in cm, events >= +20 cm):

| Model | All-h RMS (cm) | HW MAE (cm) | Gain vs EOT20 | Stations (/11) | Events | POD / FAR | Event bias | ADR 0056 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | :---: |
| EOT20 alone (old baseline) | 25.0 | 17.8 | +0.0 % | — | 700 | — | — | — |
| A. Tide-only TCN (0 weather, 0 REFMAR) | 20.7 | 15.7 | +12.0 % | 6/11 | 700 | 0.23 / 0.55 | -25.1 cm | 0/3 |
| B. Meteo-only TCN +24 h (`previous_day1`) | 16.9 | 12.4 | +30.3 % | 11/11 | 698 | 0.83 / 0.44 | -1.1 cm | 2/3 |
| C. Full TCN +24 h (`previous_day1`) | 11.9 | 9.3 | +47.7 % | 11/11 | 698 | 0.87 / 0.36 | -0.6 cm | 3/3 |
| B. Meteo-only TCN +48 h (`previous_day2`) | 17.8 | 12.8 | +28.1 % | 11/11 | 697 | 0.83 / 0.43 | -1.7 cm | 2/3 |
| C. Full TCN +48 h (`previous_day2`) | 11.8 | 8.8 | +50.4 % | 11/11 | 697 | 0.85 / 0.35 | -1.0 cm | 3/3 |

## 2. Why EOT20 checkpoints could not be reused on `origin/main` (ADR 0105)

Between EOT20 and ADR 0105 (`FES2022b + REFMAR 49-constituent nodal harmonics`), the tide height itself differs by `5.6` to `31.6 cm` RMS (up to `105.0 cm` peak at Saint-Malo, `97.0 cm` at Calais, `96.6 cm` at Le Havre). Testing the EOT20 checkpoints directly on `+24 h` `previous_day1` against ADR 0105:

| Configuration | HW MAE (cm) | Gain vs ADR 0105 | Stations (/11) | Events | POD / FAR |
| --- | ---: | ---: | ---: | ---: | --- |
| EOT20 alone (vs EOT20 residual) | 17.8 | — | — | 698 | — |
| ADR 0105 alone (`FES2022b + REFMAR`) | 13.0 | +0.0 % | — | 512 | — |
| Old Model C fed ADR 0105 heights & persistence | 11.2 | +14.0 % | 8/11 | 512 | 0.80 / 0.49 |
| Old Model B (meteo-only) fed ADR 0105 persistence | 11.5 | +11.0 % | 7/11 | 512 | 0.87 / 0.54 |

Because old Model C learned both meteorological surge and EOT20's harmonic error, it failed ADR 0056 criteria 1 and 3 on ADR 0105 and worsened Saint-Malo (`14.1 -> 18.0 cm`), Calais (`14.6 -> 18.4 cm`), and La Rochelle (`11.7 -> 15.1 cm`). Note also that `app/data/tides-eot20.npz` was removed by ADR 0105.

## 3. ADR 0105-native `SurgeTCN` — pure-NumPy end-to-end scores

Weights bundled in `app/data/surge-tcn-lead24h.npz` (224,021 bytes) and `app/data/surge-tcn-lead48h.npz` (224,117 bytes), scored using the exact pure-NumPy forward pass (`app/services/surge_prediction.py`):

| Horizon | Weather | All-h RMS (cm) | HW MAE (cm) | Gain vs ADR 0105 | Stations (/11) | Events | POD / FAR | Event bias | ADR 0056 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | :---: |
| ADR 0105 alone | — | 18.3 | 13.2 | +0.0 % | — | 497 | — | — | — |
| +24 h | ERA5 | — | 6.7 | +49.3 % | 11/11 | 497 | 0.79 / 0.30 | -2.3 cm | 3/3 |
| **+24 h** | **`previous_day1`** | **9.5** | **6.9** | **+47.4 %** | **11/11** | **497** | **0.76 / 0.31** | **-2.9 cm** | **3/3** |
| +48 h | ERA5 | — | 7.2 | +45.0 % | 11/11 | 496 | 0.82 / 0.37 | -1.5 cm | 3/3 |
| **+48 h** | **`previous_day2`** | **10.1** | **7.3** | **+44.4 %** | **11/11** | **496** | **0.81 / 0.34** | **-2.6 cm** | **3/3** |

*(High waters in section 3 are local maxima of ADR 0105 heights within +-3 h, giving 13.2 cm baseline and 497/496 events, versus EOT20 high-water timestamps in section 2 giving 13.0 cm and 512 events.)*

### Per-station breakdown (pure NumPy, operational `previous-runs`, HW MAE cm)

| Station | ID | Basin | +24 h HW | +24 h ev | +24 h base -> TCN | +24 h POD/FAR | +48 h base -> TCN | +48 h POD/FAR |
| --- | ---: | :---: | ---: | ---: | --- | --- | --- | --- |
| Brest | 3 | ATL | 350 | 52 | 12.5 -> 5.2 (+58.7 %) | 0.83 / 0.19 | 12.5 -> 5.2 (+58.4 %) | 0.88 / 0.22 |
| Calais | 55 | ATL | 96 | 12 | 15.6 -> 9.0 (+42.5 %) | 0.33 / 0.20 | 15.2 -> 9.0 (+40.7 %) | 0.58 / 0.22 |
| Cherbourg | 13 | ATL | 350 | 34 | 11.1 -> 6.8 (+38.9 %) | 0.56 / 0.47 | 11.1 -> 7.4 (+33.2 %) | 0.88 / 0.52 |
| Concarneau | 160 | ATL | 350 | 58 | 12.5 -> 4.8 (+61.9 %) | 0.90 / 0.22 | 12.5 -> 5.4 (+56.7 %) | 0.90 / 0.22 |
| La Rochelle-La Pallice | 34 | ATL | 350 | 46 | 11.5 -> 6.4 (+44.5 %) | 0.98 / 0.37 | 11.5 -> 6.4 (+44.4 %) | 0.80 / 0.35 |
| Le Havre | 4 | ATL | 349 | 39 | 17.4 -> 12.0 (+30.8 %) | 0.77 / 0.52 | 17.4 -> 12.6 (+27.8 %) | 0.74 / 0.57 |
| Les Sables-d'Olonne | 62 | ATL | 349 | 74 | 13.2 -> 6.0 (+54.7 %) | 0.80 / 0.25 | 13.2 -> 6.2 (+53.0 %) | 0.88 / 0.27 |
| Lorient | 6349 | ATL | 310 | 38 | 13.7 -> 5.1 (+62.6 %) | 1.00 / 0.25 | 13.7 -> 5.8 (+57.7 %) | 0.95 / 0.29 |
| Roscoff | 54 | ATL | 342 | 69 | 16.1 -> 8.1 (+49.5 %) | 0.75 / 0.16 | 16.2 -> 8.4 (+48.1 %) | 0.78 / 0.21 |
| Saint-Jean-de-Luz Socoa | 95 | ATL | 303 | 27 | 8.6 -> 4.1 (+53.0 %) | 0.85 / 0.47 | 8.6 -> 4.6 (+46.5 %) | 0.85 / 0.45 |
| Saint-Malo | 410 | ATL | 350 | 48 | 13.9 -> 9.7 (+29.9 %) | 0.27 / 0.35 | 13.9 -> 10.1 (+27.0 %) | 0.46 / 0.39 |
| Marseille *(not served)* | 524 | MED | 350 | 44 | 9.7 -> 4.3 (+56.2 %) | 0.84 / 0.27 | 9.7 -> 4.8 (+50.8 %) | 0.70 / 0.23 |

## 4. Pure-NumPy parity and latency

Measured on 20 random `(48, 13)` float32 windows against PyTorch `nn.GELU()` (500 single-window calls on desktop CPU):

| GELU implementation | Max abs error vs PyTorch | Latency (`batch=1`, desktop CPU) |
| --- | ---: | ---: |
| Naive `np.frompyfunc(math.erf)` | `2.98e-08` (1 sample) | `1.321 ms/call` |
| **Abramowitz & Stegun 7.1.26 (`SurgeTCNModel.predict_window`, shipped)** | **`2.38e-07` (+24 h) / `3.58e-07` (+48 h)** | **`0.460 ms/call`** |
| `tanh` approximation | `2.86e-04` | `0.277 ms/call` |

Latency on ARM Linux servers was not measured here.

## 5. Disclosure of harmonic fit overlap

`app/data/tides-harmonics-fr.json.gz` (ADR 0105) was fitted on `2024-09-27` to `2026-09-27` (overlapping the `2025-11-01` to `2026-04-30` test winter) and includes long-period constituents (`sa`, `ssa`, `mm`, `mf`, `msf`, `mtm`, `msqm`). Those constituents can absorb a fraction of the seasonal mean sea-level signal. The `SurgeTCN` weights themselves were trained strictly on `<= 2025-10-31`, with `datum_train_m` computed strictly on `<= 2025-10-31`. Re-scoring against winter 2026-2027 (or harmonics fitted strictly before `2025-11-01`) remains an open follow-up before default activation.
