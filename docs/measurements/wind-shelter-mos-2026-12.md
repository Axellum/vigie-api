# Topographic shelter features for daily wind (`FXY`) MOS (2026-12-21)

Offline Leave-One-Station-Out (LOSO) measurement testing whether ADR 0106 geometric terrain shelter
features stop universal wind bias correction from over-predicting wind in sheltered alpine valleys.

## Setup

- Dataset: 21 Météo-France stations with daily `FXY` wind observations across 3 departments
  (`29` Finistère, `38` Isère, `74` Haute-Savoie), `7,566` station-day rows,
  `2025-12-15` to `2026-12-10` (4 sheltered stations with `sx_mean >= 2.0 deg`:
  `38442008`, `74056001`, `74105002`, `74136005`, `n = 1,442`; 17 exposed stations, `n = 6,124`).
- Evaluation: Leave-One-Station-Out (target = residual `obs_ws - fc_ws`, clipped predicted wind `>= 0.0`).
  No station ID, coordinates, or absolute elevation are passed to the models.
- Weather-only features: `fc_ws`, `ws_day`, `ws_night`, `wdir_sin`, `wdir_cos`, `fc_rr`, `doy_sin`, `doy_cos`.
- ADR 0106 terrain shelter features added: `sx_mean`, `sx_max`, `sx_upwind_day`, `tpi_500m`, `svf`.
- LightGBM config: `learning_rate=0.05`, `n_estimators=150`, `num_leaves=15`, `max_depth=4`,
  `min_child_samples=50`, `subsample=0.8`, `colsample_bytree=0.8`, `reg_lambda=5.0`, `random_state=42`.

## Raw bias correlations with terrain shelter (21 stations)

| Feature | Station-level corr vs `fc_ws - obs_ws` | Row-level corr vs `fc_ws - obs_ws` |
|---|---:|---:|
| `tpi_500m` | `-0.6530` | `-0.3179` |
| `sx_mean` | `+0.6498` | `+0.3165` |
| `sx_upwind_day` | `+0.6022` | `+0.2125` |
| `sx_max` | `+0.5129` | `+0.2499` |
| `svf` | `-0.4755` | `-0.2318` |

## LOSO results (`bias = pred - obs`, m/s)

| Model | Overall MAE / RMSE / bias (`n=7566`) | Sheltered MAE / RMSE / bias (`n=1442`) | Exposed MAE / RMSE / bias (`n=6124`) |
|---|---:|---:|---:|
| `raw_best_match` | `1.909` / `2.480` / `-1.595` | `1.277` / `1.738` / `-0.699` | `2.058` / `2.624` / `-1.806` |
| `global_median_shift` | `1.417` / `1.926` / `-0.165` | `1.434` / `1.785` / `+0.769` | `1.413` / `1.958` / `-0.385` |
| `lgbm_weather_only` | `1.420` / `1.887` / `+0.002` | `1.542` / `1.862` / `+1.021` | `1.391` / `1.893` / `-0.238` |
| `lgbm_weather_plus_shelter` | **`1.314`** / **`1.779`** / `-0.049` | **`1.115`** / **`1.468`** / **`+0.072`** | **`1.361`** / **`1.845`** / **`-0.078`** |

Relative to `lgbm_weather_only`:

- Overall MAE: `-7.4 %` (`1.420 -> 1.314 m/s`)
- Sheltered stations MAE: **`-27.7 %`** (`1.542 -> 1.115 m/s`, bias `+1.021 -> +0.072 m/s`), and **`-12.7 %`** vs `raw_best_match` (`1.277 -> 1.115 m/s`)
- Exposed stations MAE: `-2.1 %` (`1.391 -> 1.361 m/s`)

### Per-department MAE (m/s)

| Dept | `n` | `raw_best_match` | `global_median_shift` | `lgbm_weather_only` | `lgbm_weather_plus_shelter` |
|---|---:|---:|---:|---:|---:|
| `29` (Finistère) | `2883` | `2.062` | `1.397` | `1.389` | `1.392` |
| `38` (Isère) | `2161` | `1.955` | `1.386` | `1.365` | `1.302` |
| `74` (Haute-Savoie) | `2522` | `1.695` | `1.467` | `1.502` | `1.237` |

### Sheltered stations (`sx_mean >= 2.0 deg`)

| Station | `sx_mean` | `tpi_500m` | `obs_ws` | `raw_best_match` | `global_median_shift` | `lgbm_weather_only` | `lgbm_weather_plus_shelter` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `74056001` Chamonix | `6.94` | `-5.71` | `3.06` | `0.762` (`-0.027`) | `1.532` (`+1.473`) | `1.946` (`+1.907`) | `1.092` (`+0.862`) |
| `74136005` Le Grand-Bornand | `8.53` | `-10.34` | `3.78` | `1.004` (`-0.455`) | `1.408` (`+1.035`) | `1.433` (`+1.205`) | **`0.887`** (`-0.247`) |
| `74105002` Douvaine SA | `2.16` | `-7.69` | `4.95` | `1.305` (`-0.327`) | `1.724` (`+1.153`) | `1.725` (`+1.302`) | **`1.297`** (`+0.185`) |
| `38442008` St-Pierre-les-Égaux | `4.25` | `+11.32` | `5.05` | `2.038` (`-1.985`) | `1.073` (`-0.585`) | `1.064` (`-0.328`) | `1.187` (`-0.511`) |

### Top feature gains (`lgbm_weather_plus_shelter`, % of total gain)

`tpi_500m` (`26.91 %`), `sx_mean` (`10.18 %`), `sx_max` (`8.51 %`), `fc_ws` (`8.42 %`),
`doy_cos` (`7.03 %`), `fc_rr` (`6.98 %`), `doy_sin` (`6.75 %`), `sx_upwind_day` (`5.99 %`),
`wdir_cos` (`5.74 %`), `svf` (`4.89 %`), `ws_day` (`3.29 %`), `wdir_sin` (`2.94 %`), `ws_night` (`2.38 %`).

## Honest limits

- Only **4** sheltered stations (`n = 1,442`) across **3** departments and **1** year are evaluated here.
- Chamonix (`74056001`) still degrades from `0.762` (raw) to `1.092` (shelter model), although shelter cuts the
  weather-only over-prediction bias by more than half (`+1.907 -> +0.862 m/s`, MAE `1.946 -> 1.092 m/s`).
- No wind MOS model is bundled or enabled on `/v1/point` yet; wider multi-region and multi-season training is required first.
