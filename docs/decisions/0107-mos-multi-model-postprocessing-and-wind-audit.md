# 0107. Multi-model MOS post-processing, CQR calibration, and FXY wind audit

- Status: accepted
- Date: 2026-12-21
- Relates to: [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md), [ADR 0010](0010-forecast-model-blend.md)

## Context

An offline benchmark (`2025-12-15` to `2026-12-10`, 12 French reference stations from ADR 0010, `8,664` station-day-lead rows) compared
Open-Meteo `previous-runs-api` forecasts (`best_match` plus `meteofrance_seamless`, `ecmwf_ifs025`, `ecmwf_aifs025_single`,
`icon_seamless` and `gfs_seamless`) against Météo-France S3 `QUOT` daily observations (Licence Ouverte 2.0, quality flag `2` excluded):

- **Seasonal 5-fold block CV (21-day blocks, 3-day embargo, stations seen during training)**:
  - `Tx J+1`: `1.140 -> 0.744 C` (+34.7 % vs `best_match`)
  - `Tn J+1`: `1.372 -> 0.855 C` (+37.7 %)
  - `FXY J+1`: `2.235 -> 0.867 m/s` (+61.2 %)
  - `RR J+1`: `1.530 -> 1.113 mm` (+27.3 %)
  - `RR J+3`: `1.713 -> 1.382 mm` (+19.3 %)
- **Leave-One-Station-Out audit without coordinates** (`station_lat`, `station_lon`, `station_alt`, `model_elev`, `delta_alt` removed,
  stations never seen at training time):
  - `Tx J+1`: `0.886 C` (+22.2 % vs `best_match`, +8.5 % vs global median bias)
  - `Tn J+1`: `1.111 C` (+19.0 %, +6.9 % vs global bias)
  - `FXY J+1`: `1.138 m/s` (+49.1 %, +7.0 % vs global bias)
  - `RR J+1`: `1.153 mm` (+24.7 %, +8.7 % vs global bias)
  - `RR J+3`: `1.423 mm` (+16.9 %, +9.0 % vs global bias)
  - `Tn J+3` without coordinates did **not** beat the global bias (`1.545` vs `1.479 C`, -4.5 %): cold-air pools require local topography
    (ADR 0106).
- **CQR P10-P90 intervals (target 80 % coverage)**: raw quantile coverage `72.3-73.5 %`, calibrated CQR `78.7-79.7 %`, widths adapting to
  inter-model spread (e.g. `Tx J+1`: `+/-1.01 C` low spread vs `+/-1.38 C` high spread).
- **Rain >= 1.0 mm/24 h probability (Brier score, CV 5 folds)**: `best_match` 0/1 `0.1115` -> ensemble fraction `0.0735` -> LightGBM
  `0.0639` at J+1 (`0.1507 -> 0.0958 -> 0.0816` at J+3).

## Audit of `FXY` wind bias (`-2.12 m/s`) against `vigie-api`

The offline benchmark found `best_match` underestimated daily `FXY` by `-2.12 m/s` on average (Nice `-4.18 m/s`, Toulouse `-2.90 m/s`,
sheltered Chamonix `-0.03 m/s`). Checking `app/collectors/weather.py`, `app/collectors/meteofrance_weather.py`,
`app/collectors/day_winds.py`, and `app/models/schemas.py` shows:

- `CurrentWeather.wind_kmh` and `HourlyWeatherPoint.wind_kmh` expose instantaneous hourly `wind_speed_10m` (not daily max `FXY`).
- `DailyForecast.wind_max` reads Open-Meteo / Météo-France `wind_speed_10m_max`, **not** `max(hourly wind_speed_10m)` used in the
  offline benchmark.
- `DailyForecast.gust_max` computes the max of hourly `wind_gusts_10m` (requires at least 18 of 24 hours).

Applying a uniform `+2.12 m/s` offset would fabricate wind in sheltered valleys (e.g. Chamonix) and mix incompatible wind definitions
(ADR 0001). No wind offset is applied until `DailyForecast.wind_max` itself is measured directly against station observations across
sheltered and exposed sites.

## Decision

1. Add `app/services/mos.py` as a **pure-Python, zero-dependency, zero-network** module providing:
   - `EnsembleDayInputs` and `build_mos_features()` (excluding station coordinates by default to match Leave-One-Station-Out models;
     missing values remain `None`).
   - `empirical_rain_probability_1mm()` (fraction of answering models >= 1.0 mm, `None` when none answer).
   - `LightGBMModel.from_text()` (numeric single-output LightGBM v4 tree evaluator; rejects categorical, linear, and multi-class
     models explicitly; handles `leaf_value` as already shrinkage-scaled).
   - `conformal_q_hat()` and `apply_cqr_interval()` implementing finite-sample Conformalized Quantile Regression with crossing guard and
     optional lower-bound clamping.
   - `predict_mos_with_fallback()`, which returns `best_match` (with `lower=None`, `upper=None` and an explicit `fallback_reason`)
     whenever `best_match` is missing, no model bundle is provided, fewer than `min_models` answered, or required inputs/outputs are
     unavailable or non-finite.
2. Do **not** bundle the 8 coordinate-bearing offline `.txt` models (`mos_*.txt`) in `app/data/` yet: they include
   `station_lat/lon/alt/model_elev/delta_alt` from only 12 stations over 1 year, so serving them at arbitrary coordinates risks
   extrapolating memorized site biases. Future bundled weights should be trained without coordinates (LOSO-validated) across more
   stations and seasons, alongside saved `q10`/`q90` quantile trees and their calibrated `cqr_q_hat`.
3. Do **not** alter `/v1/point`, `/v1/snapshot`, or the embedded frame contract in this change. No new credit or `sources.d/` row is
   added because no new external data source is fetched or bundled.

## Honest limits

- Offline validation spans 1 year (`2025-12` to `2026-12`) and 12 metropolitan French stations; multi-season and European station
  validation remain to be done.
- Open-Meteo `meteofrance_seamless` wind history in `previous-runs-api` began on `2026-08-08` (34.6 % coverage over the benchmark year).

## LOSO CQR validation and `DailyForecast.wind_max` confirmation (2026-12-21)

The coordinate-free Leave-One-Station-Out J+1 run, CQR unseen-station coverage, binary `rr >= 1.0 mm` classifier, 12-station
`DailyForecast.wind_max` breakdown, and pure-Python parity check are recorded in
[`docs/measurements/mos-loso-cqr-2026-12.md`](../measurements/mos-loso-cqr-2026-12.md):

- All 11 exported coordinate-free LightGBM v4 text models (`tx/tn/ws/rr` residuals, `q10/q90` quantiles, `rr_prob1mm` binary)
  matched `lightgbm.Booster.predict()` with **`max_abs_diff = 0.0`** on 500 real rows each in `app/services/mos.py`.
- `app/services/mos.py` adds `LightGBMModel.predict_probability()` and optional `MosBundle.rain_prob_model` /
  `rain_prob_feature_names`, falling back to `empirical_rain_probability_1mm()` whenever absent or incomplete.
- A live probe confirmed Open-Meteo `daily.wind_speed_10m_max == max(24h hourly wind_speed_10m)` to `0.0000 m/s` (Paris, 3 days);
  however, both global shift (`0.76 -> 1.55 m/s`) and coordinate-free LOSO MOS (`0.76 -> 1.25 m/s`) degrade sheltered Chamonix,
  so no wind offset is applied.
- Wiring into `/v1/point` and bundling weights remain deferred until self-hosted 5-model supply (call sobriety), multi-season /
  European validation, and topographic handling for sheltered valleys are ready.

## Topographic shelter features for valley wind (2026-12-21)

A 21-station Leave-One-Station-Out benchmark (`n = 7,566` wind rows across departments `29`, `38`, `74`, 1 year) tested adding
ADR 0106 geometric terrain shelter features (`sx_mean`, `sx_max`, `sx_upwind_day`, `tpi_500m`, `svf`) to a coordinate-free
wind `FXY` MOS model; full numbers are recorded in
[`docs/measurements/wind-shelter-mos-2026-12.md`](../measurements/wind-shelter-mos-2026-12.md):

- Station-level correlations with raw forecast bias (`fc_ws - obs_ws`): `tpi_500m` `-0.653`, `sx_mean` `+0.650`,
  `sx_upwind_day` `+0.602`, `sx_max` `+0.513`, `svf` `-0.476`.
- Adding shelter features improves overall LOSO MAE (`1.420 -> 1.314 m/s`, `-7.4 %` vs weather-only, `-31.2 %` vs raw
  `best_match` `1.909 m/s`), reduces sheltered-station (`sx_mean >= 2.0`, 4 stations) MAE from `1.542` to **`1.115 m/s`**
  (`-27.7 %`, bias `+1.021 -> +0.072 m/s`, beating raw `1.277 m/s`), and improves exposed stations (`1.391 -> 1.361 m/s`).
  Le Grand-Bornand drops `1.433 -> 0.887 m/s` (beating raw `1.004`); Chamonix recovers from `1.946` to `1.092 m/s` (still
  above raw `0.762 m/s`, noted as an honest limit).
- `app/services/mos.py` adds optional ADR 0106 terrain fields (`svf`, `tpi_500m`, `sx_mean`, `sx_max`, `sx_upwind`) to
  `EnsembleDayInputs`, `TERRAIN_FEATURE_NAMES`, `include_terrain: bool = False` on `build_mos_features()`,
  `use_terrain: bool = False` on `MosBundle`, and `"missing_terrain"` in `FallbackReason` (ADR 0001: when a bundle requires
  terrain features and all 5 inputs are absent, `predict_mos_with_fallback()` falls back cleanly to `best_match`).
- No wind MOS model is bundled or enabled on `/v1/point` yet; broader multi-region / multi-season validation remains required.

## Review of 2026-12-22 (code review before any wiring)

The pure-Python evaluator matches `lightgbm` 4.7.0 exactly (difference 0 over 1 500 rows with NaN and zeros, for L2, L1, quantile,
huber, binary, dart, `zero_as_missing`). Fixed in the same change as this section:

- `conformal_q_hat` refuses a calibration set too small for its coverage (`ceil((n + 1) * coverage) > n`, where the finite-sample
  quantile is infinite) instead of returning its largest score;
- `apply_cqr_interval` never returns `lower > upper` (a negative `q_hat` could cross them);
- rain (`rr`) and wind (`ws`) never go below 0 when no `min_value` is given;
- `LightGBMModel.from_text` refuses objectives whose prediction is not the raw sum of the trees (poisson, gamma, tweedie,
  cross_entropy) and random forests (`average_output`), and reads the `sigmoid:` parameter of a binary model.

Corrections of this record and of the measurement notes, before any wiring:

- **The shelter features of the bench are not the module's.** `docs/measurements/wind-shelter-mos-2026-12.md` trains on
  `fc_ws, ws_day, ws_night, wdir_sin, wdir_cos, sx_upwind_day`; `build_mos_features` produces `ws_ens_*` and `sx_upwind`, with no
  wind direction. A model trained as that note says would always fall back with `missing_feature`. Nothing in the repository
  produces `sx_mean`, `sx_max`, `sx_upwind` or `tpi_500m` from `terrain_horizon.compute_sx_8sectors`, and the convention of the
  upwind sector (the direction the wind comes from, 0 = from the north) is written nowhere: both are needed before wiring.
- **Coverage**: `coverage_target` says 0.80; the leave-one-station-out runs measure 76.4 to 78.4 %. An answer should state the
  measured coverage, not the target.
- **Figures**: this record and `docs/measurements/mos-loso-cqr-2026-12.md` disagree (Tx 0.886 / 0.891, Tn 1.111 / 1.151, RR
  1.153 / 1.166, Brier 0.0639 / 0.0632); the measurement note is the one to cite. None of these figures can be recomputed from this
  repository: the bench, its data and the models (8, then 11 `.txt` files) are not here.
- **Licence**: the training forecasts came through the free Open-Meteo API, whose terms are non-commercial (`open_meteo` is
  `forbidden` in `app/commercial.py`). As for `surf_height_factors`, a model trained on them is not claimed for a paid app: an
  entry `not_verified` (with its credit) is required in `app/commercial.py` before any bundled model reaches an answer.
