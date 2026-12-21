# Coordinate-free LOSO J+1 MOS, CQR intervals, rain probability, and `wind_max` bias (2026-12-21)

Follow-up offline measurement for [ADR 0107](../decisions/0107-mos-multi-model-postprocessing-and-wind-audit.md).

## Protocol

- Dataset: 12 metropolitan French reference stations from ADR 0010 (`2025-12-15` to `2026-12-10`), Météo-France S3 `QUOT` daily observations (Licence Ouverte 2.0, quality flag `2` excluded) vs Open-Meteo `previous-runs-api` `previous_day1` (`J+1`).
- **Strictly coordinate-free features** (matching `app.services.mos.build_mos_features(..., include_coordinates=False)`): `station_lat`, `station_lon`, `station_alt`, `model_elev`, and `delta_alt` are all excluded.
- **12-fold Leave-One-Station-Out (LOSO)**: every test station is unseen during training, early stopping, and CQR calibration. Each fold rotates 2 inner stations out of the remaining 11 for early stopping and finite-sample CQR `q_hat` (`target_coverage = 0.80`).
- **Pure-Python parity**: 11 full-station coordinate-free LightGBM v4 text models exported and evaluated with `app.services.mos.LightGBMModel.from_text()` on 500 real rows each; **`max_abs_diff = 0.0` on all 11 models** (including `rr_prob1mm` logistic sigmoid).

## 1. J+1 LOSO accuracy (unseen stations, MAE)

| Variable | n | Features | `best_match` | Ensemble mean | Global median shift | **LOSO MOS** | Gain vs `best_match` | Gain vs global shift |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Tx` (C) | 4332 | 22 | 1.140 | 1.259 | 0.969 | **0.891** | +21.9 % | +8.1 % |
| `Tn` (C) | 4332 | 22 | 1.372 | 1.267 | 1.193 | **1.151** | +16.1 % | +3.5 % |
| `FXY` wind (m/s) | 4329 | 23 | 2.235 | 2.367 | 1.224 | **1.139** | +49.1 % | +7.0 % |
| `RR` rain 24 h (mm) | 4332 | 23 | 1.530 | 1.269 | 1.262 | **1.166** | +23.8 % | +7.6 % |

## 2. Unseen-station CQR P10-P90 intervals (target `80.0 %`)

| Variable | Raw coverage | **CQR coverage** | `mean_q_hat` | `median_q_hat` | Mean ± half-width | Low spread (cov. / ±) | High spread (cov. / ±) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Tx` (C) | 72.5 % | **77.8 %** | 0.339 | 0.121 | ±1.49 | 82.0 % / ±1.31 | 73.5 % / ±1.67 |
| `Tn` (C) | 70.9 % | **76.4 %** | 0.252 | 0.090 | ±1.73 | 80.7 % / ±1.65 | 72.2 % / ±1.82 |
| `FXY` wind (m/s) | 70.8 % | **78.4 %** | 0.225 | 0.022 | ±1.75 | 83.8 % / ±1.55 | 73.0 % / ±1.95 |

Note: on unseen stations, the single-quantile CQR gap of 1.6-3.6 points below `80 %` reflects inter-station heterogeneity (especially high-spread regimes and cold-air pools).

## 3. Rain event probability `>= 1.0 mm / 24 h` (LOSO, `n = 4332`, event rate `24.8 %`)

| Metric | `best_match` (0/1) | Ensemble fraction `rain_frac_1mm` | **LightGBM binary LOSO** |
| --- | ---: | ---: | ---: |
| Brier score | 0.1115 | 0.0735 | **0.0632** |
| Log-loss | — | 0.2581 | **0.2061** |

Features (9): `rain_frac_1mm`, `rain_frac_01mm`, `rr_ens_mean`, `rr_ens_std`, `rr_best_match`, `cc_day_ens_mean`, `ws_ens_mean`, `doy_sin`, `doy_cos`.

## 4. `DailyForecast.wind_max` confirmation and 12-station `FXY` breakdown

A live check against Open-Meteo `api.open-meteo.com/v1/forecast` (Paris, `2026-12-21` to `2026-12-23`, UTC) confirmed **`daily.wind_speed_10m_max == max(24h hourly wind_speed_10m)` to `0.0000 m/s`** on all 3 days (`4.72`, `4.74`, `3.67 m/s`). Open-Meteo `previous-runs-api` does not accept `wind_speed_10m_max_previous_day1` (HTTP 400). Therefore `DailyForecast.wind_max` measures the same hourly-sampled instantaneous daily peak as `ws_best_match` below:

| Station | n | Obs mean (m/s) | `best_match` bias | `best_match` MAE | Global shift MAE | LOSO bias | LOSO MAE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Nice-Cote d'Azur (`06088001`) | 361 | 7.90 | -4.18 | 4.19 | 2.45 | -2.25 | 2.32 |
| Marseille-Marignane (`13054001`) | 361 | 9.05 | -2.56 | 2.75 | 1.40 | -0.82 | 1.32 |
| La Rochelle-Ile de Re (`17300009`) | 361 | 8.34 | -1.92 | 1.98 | 0.95 | -0.44 | 0.93 |
| Bastia (`20148001`) | 361 | 6.40 | -2.18 | 2.23 | 1.11 | +0.09 | 1.10 |
| Brest-Guipavas (`29075001`) | 361 | 8.27 | -1.97 | 2.04 | 0.99 | +0.30 | 0.93 |
| Toulouse-Blagnac (`31069001`) | 361 | 7.44 | -2.90 | 2.90 | 1.07 | -0.60 | 1.07 |
| Bordeaux-Merignac (`33281001`) | 361 | 7.13 | -2.63 | 2.64 | 1.05 | -0.84 | 1.00 |
| Lille-Lesquin (`59343001`) | 359 | 7.42 | -1.94 | 1.97 | 0.84 | +0.23 | 0.81 |
| Strasbourg-Entzheim (`67124001`) | 361 | 6.21 | -1.77 | 1.85 | 1.11 | -0.28 | 1.07 |
| Lyon-Bron (`69029001`) | 360 | 6.36 | -1.73 | 1.86 | 1.03 | +0.16 | 0.90 |
| Chamonix (`74056001`) | 361 | 3.06 | -0.03 | **0.76** | 1.55 | +1.15 | 1.25 |
| Paris-Montsouris (`75114001`) | 361 | 5.52 | -1.63 | 1.64 | 1.14 | +0.81 | 0.96 |

Key finding: even though `best_match` matches `wind_speed_10m_max`, **both** a global median shift (`0.76 -> 1.55 m/s`) and coordinate-free LOSO MOS (`0.76 -> 1.25 m/s`) degrade sheltered Chamonix significantly. Applying a uniform or coordinate-free wind correction would over-predict wind in sheltered mountain valleys.

## Decision on `/v1/point` wiring

Wiring MOS into `/v1/point` and bundling the 11 text models (`~2.05 MB` total across `tx/tn/ws/rr`, `q10/q90`, `rr_prob1mm`) in `app/data/` is **deferred** for three concrete reasons:

1. **Call sobriety**: inference requires 5 models per grid cell (`meteofrance_seamless`, `ecmwf_ifs025`, `ecmwf_aifs025_single`, `icon_seamless`, `gfs_seamless`). Asking all 5 per cell on public Open-Meteo would violate `app/collectors/budget.py` quotas (`tests/test_call_sobriety.py`); it requires self-hosted multi-model serving first.
2. **Sample breadth**: validation currently covers 12 metropolitan French stations over 1 year (`2025-12` to `2026-12`); multi-season and European station verification remain open.
3. **Wind shelter**: Chamonix regression confirms wind post-processing should be paired with topographic exposure (ADR 0106) or explicitly scoped away from sheltered valleys.
