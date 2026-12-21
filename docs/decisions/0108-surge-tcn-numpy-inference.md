# 0108. Predictive storm-surge `SurgeTCN`: pure-NumPy inference, ADR 0105 alignment, and strict ADR 0017 fallback

- Status: accepted (inference module and bundled weights added; **not yet wired into `GET /v1/tides`**, pending 48-hour past weather and 60-hour hourly REFMAR history feeds).
- Date: 2026-12-21
- Number: reserved with `scripts/prochain_adr.py` (0106 and 0107 held by open PRs #434 and #435) and in the state file of the sessions.
- Relates to: [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md), [ADR 0017](0017-tide-corrected-by-the-nearest-gauge.md), [ADR 0025](0025-hycom2d-surge-measured-and-ml-archive.md), [ADR 0056](0056-storm-surge-at-high-water-measured-against-gauges.md), [ADR 0105](0105-tides-fes2022b-and-refmar-harmonics.md).
- Measurements: [`docs/measurements/surge-tcn-2026-12.md`](../measurements/surge-tcn-2026-12.md).

## Context

Offline research (`Chantier 2A`) trained a compact temporal convolutional network (`SurgeTCN`, 59,137 float32 parameters, ~240 KB) on 12 months of SHOM REFMAR gauge observations and Open-Meteo ERA5 reanalysis (`2024-11-01` to `2025-10-31`) and evaluated it on the following winter (`2025-11-01` to `2026-04-30`) against real operational forecasts from Open-Meteo's Previous Runs API (`previous_day1` and `previous_day2`, 100 % coverage). Against the old EOT20 baseline (`17.8 cm` high-water MAE, 698 events >= +20 cm), it passed all three quantitative criteria of [ADR 0056](0056-storm-surge-at-high-water-measured-against-gauges.md): `9.3 cm` (+47.7 %, 11/11, POD 0.87 / FAR 0.36) at +24 h and `8.8 cm` (+50.4 %, 11/11, POD 0.85 / FAR 0.35) at +48 h.

Before integrating those checkpoints into `vigie_api`, an audit against `origin/main` uncovered two critical facts:

1. **ADR 0105 replaced the tide baseline.** `app/data/tides-eot20.npz` was removed and replaced by `FES2022b` 1/30-degree plus 49-constituent REFMAR nodal harmonics (`app/data/tides-harmonics-fr.json.gz`). On the same 2025-2026 winter high waters, ADR 0105 alone already lowers high-water MAE from `17.8 cm` to `13.0 cm` (and drops events >= +20 cm from 698 to 512, removing 186 apparent events that were EOT20 harmonic error). Feeding ADR 0105 heights into the EOT20-trained checkpoint degraded performance to `11.2 cm` (+14.0 %, 8/11, POD 0.80 / FAR 0.49), failing ADR 0056 criteria 1 and 3 and making Saint-Malo (`14.1 -> 18.0 cm`), Calais (`14.6 -> 18.4 cm`), and La Rochelle (`11.7 -> 15.1 cm`) worse than ADR 0105 alone.
2. **Current live collectors do not yet keep the required history depth.**
   - `SurgeTCN` consumes a contiguous 48-hour causal window `[target - 47 h .. target]`, with `dp_3h` requiring pressure back to `target - 50 h` and lagged REFMAR persistence `persist_m2` (12-hour rolling mean shifted by `lead_hours + 1`) requiring hourly residuals back to `target - lead_hours - 59 h` (i.e. `now - 59 h` for `+24 h`).
   - `RefmarCollector` currently requests `WINDOW_HOURS = 14` of raw 1-minute data (`sources=1`), not 60 hours. Extending `sources=1` to 60 hours would increase payload size roughly 4.3x for every `correct=true` call.
   - `OpenMeteoCollector` and `MeteoFranceWeatherCollector` currently request `HOURLY_PAST_HOURS = 24`, not 48 hours.
   - `HourlyWeatherPoint` reports winds in `km/h` (whereas `SurgeTCN` expects `m/s`) and shifts `wind_gusts_10m` by one hour per ADR 0080 (preceding-hour semantics).
   - `app/data/refmar-stations.json` holds 11 Atlantic/Channel gauges (no Marseille `524`) with offsets measured over `2026-09-27` to `2026-10-27`, which differ by up to `7.6 cm` (Lorient) from the 2024-2025 training datum.

## Decision

1. **Retrain `SurgeTCN` natively on the ADR 0105 tide baseline** (same strict Winter -> Winter split: train `2024-11-01` to `2025-10-31`, test `2025-11-01` to `2026-04-30`, same causal `lead_hours + 1` lag, same training hyperparameters) rather than shipping the incompatible EOT20 checkpoints.
   - Tested end-to-end **through the pure-NumPy forward pass** on operational `previous-runs` forecasts across the 11 Atlantic and Channel gauges (ADR 0105 high-water baseline `13.2 cm`):
     - **`+24 h` (`previous_day1`)**: `6.9 cm` (**+47.4 %**), **11/11** stations improved (even Saint-Malo `13.9 -> 9.7 cm`, +29.9 %), **POD 0.76 / FAR 0.31**, event bias `-2.9 cm` (497 events >= +20 cm). Meets 3/3 ADR 0056 criteria.
     - **`+48 h` (`previous_day2`)**: `7.3 cm` (**+44.4 %**), **11/11** stations improved (Saint-Malo `13.9 -> 10.1 cm`, +27.0 %), **POD 0.81 / FAR 0.34**, event bias `-2.6 cm` (496 events >= +20 cm). Meets 3/3 ADR 0056 criteria.
   - **Strict zero-overlap harmonic verification (completed)**: `app/data/tides-harmonics-fr.json.gz` was fitted on `2024-09-27` to `2026-09-27`, overlapping the 2025-2026 test winter, and includes low-frequency constituents (`sa`, `ssa`, `mm`, `mf`, `msf`, `mtm`, `msqm`). To rule out overlap inflation, we re-evaluated the shipped weights against zero-overlap harmonics fitted strictly on `<= 2025-10-31` (`strict49` 49 constituents, `strict42` excluding the 7 long-period terms) and pure `FES2022b`, ran a fully zero-overlap retrain & ablation, scored the unseen summer/autumn 2026 holdout, and ran operational stress tests (full tables in `docs/measurements/surge-tcn-2026-12.md`). Gains held or increased (`strict49` `+47.9 %` at `+24 h`, `+45.9 %` at `+48 h`; `strict42` `+51.9 %` / `+50.0 %`; `fes_only` `+36.7 %` / `+34.7 %`; all `11/11` stations, 3/3 ADR 0056). In the zero-overlap ablation, tide-only gained only `+3.3 %` (`POD 0.00`) while weather + REFMAR persistence drove `+44.9 %` to `+47.5 %` (3/3). Summer 2026 holdout improved height error (`+27.2 %` to `+34.9 %` at `+24 h`, ~1 % calm exceedances) with weak event scores on rare summer surges (`POD 0.28` to `0.53`, `FAR 0.57` to `0.72`). All stress tests (ADR 0080 gust shift `±1 h`, datum drift `±8 cm`, `refmar-stations.json` offsets, 5 %/9 % internal gaps) stayed 3/3 ADR 0056; datum drift (`+8 cm`: `7.3 -> 9.0 cm`, FAR `0.39`) is the main sensitivity.

2. **Ship pure-NumPy inference with zero ML runtime dependencies** (`app/services/surge_prediction.py`):
   - Bundles `app/data/surge-tcn-lead24h.npz` (218.8 KiB), `app/data/surge-tcn-lead48h.npz` (218.9 KiB), and `app/data/surge-tcn-stations.json` (11 served Atlantic/Channel gauges; Marseille `524` is recorded as evaluated only). Loaded with `allow_pickle=False`.
   - Zero PyTorch, ONNX Runtime, or SciPy dependency at run time (NumPy is already a core dependency).
   - Uses a vectorized Abramowitz & Stegun 7.1.26 rational `erf` GELU approximation matching PyTorch's `nn.GELU()` to `2.38e-07` (`+24 h`) and `3.58e-07` (`+48 h`) max absolute error across 20 random `(48, 13)` windows. Measured desktop CPU latency of `SurgeTCNModel.predict_window` is `0.460 ms/call` (`batch=1`); ARM server latency is not yet measured.
   - Converts Vigie's native `km/h` winds and gusts to `m/s` (`÷ 3.6`) internally via `HourlyMeteoInput`, matching `HourlyWeatherPoint` units.

3. **Keep strict fallback to ADR 0017 / plain tide and keep Météo-France as the only flooding warning**:
   - `predict_with_fallback()` returns `SurgeEstimate(surge_m, source, lead_hours, reason, station_id, station_distance_km)` where `source` is `"surge_tcn"`, `"adr0017"`, or `"tide_only"`.
   - Any missing input (no station within 50 km, unsupported lead, missing weather, missing tide, missing REFMAR history, non-finite target hour, `< 90 %` window coverage, or `|pred| > 1.5 m`) falls back strictly to ADR 0017 (`Correction.at`) when available, else `0.0 m` (plain astronomical tide).
   - **No flooding warning or alert flag is emitted.** Even though pooled Atlantic/Channel POD/FAR passes ADR 0056, individual stations still show elevated false-alarm ratios (for example Le Havre `0.52`, Cherbourg `0.47`, Socoa `0.47`) or low detection (Saint-Malo `0.27`, Calais `0.33` on 12 events) at `+24 h`. Météo-France's official *vagues-submersion* vigilance stays the sole coastal flooding warning.

4. **Do not wire `GET /v1/tides` in this change**:
   - `GET /v1/tides`, `RefmarCollector`, `OpenMeteoCollector`, `MeteoFranceWeatherCollector`, and `app/services/tide_correction.py` remain untouched.
   - Wiring `predict_with_fallback()` into `/v1/tides` (behind an explicit opt-in parameter or setting, and with no change to official warnings) is deferred to a follow-up PR once a sober 60-hour hourly REFMAR history path (preferring `sources=4`/`sources=2`) and a 48-hour past weather history path are designed and tested without inflating existing provider traffic.

## Consequences

- `vigie_api` gains a tested, pure-NumPy storm-surge predictor aligned with ADR 0105, adding ~440 KiB of bundled model data and zero runtime dependencies.
- All existing endpoints, provider call counts, Home Assistant contracts, and embedded-frame contracts are unchanged.
- Open items before live activation on `GET /v1/tides`:
  1. Add a sober 60-hour hourly REFMAR collector path (avoiding 4.3x larger `sources=1` requests).
  2. Supply 48 hours of past hourly pressure, wind, and gusts (checking `PRECEDING_HOUR_VARIABLES` gust alignment from ADR 0080 and `meteofrance_weather` / `open_meteo` call sobriety).
  3. Measure pure-NumPy latency on the target ARM host.
  4. Confirm live skill on winter 2026-2027 (the offline zero-overlap harmonic, ablation, summer 2026, and stress checks are now complete; see `docs/measurements/surge-tcn-2026-12.md`) and decide whether per-station display filters are needed alongside the height adjustment.

## Review of 2026-12-22 (code review before any wiring)

The NumPy inference matches the network written again loop by loop from PyTorch's definitions (`Conv1d` as a cross-correlation,
`LayerNorm` with the biased variance, exact-erf GELU) within `2e-4` m on both bundled weight files: a test in
`tests/test_surge_prediction.py` now pins it. Fixed in the same change: the 90 % coverage counted the tide, place and station
columns, which are always finite, so up to ~84 % of the weather could be missing; it now counts only the weather and gauge columns
(`OBSERVED_COLUMNS`).

Corrections of this record, before any wiring:

- **Baseline**: the gain is stated against ADR 0105 alone (13.2 cm); the production correction is ADR 0017 (12.3 cm at +24 h,
  13.1 cm at +48 h in the measurement note), so the gain over what is served is about 44 %, not 47 %.
- **Not reproducible from this repository**: no training, bench or parity script is here; `app/data/README.md` says "offline
  training" where every other line names its builder. The figures of this record and of `docs/measurements/surge-tcn-2026-12.md`
  cannot be recomputed here.
- **Datum contract**: `datum_train_m` is not used by the code; the caller must give residuals `observed - tide - datum_train_m`,
  and those datums differ from `offset_m` in `refmar-stations.json` by up to 7.6 cm (Lorient). A helper that builds the residuals
  with the training datum, and a test that crosses the two station lists, are needed before wiring.
- **Licence**: the weights were trained on ERA5 read through the free Open-Meteo archive API (non-commercial terms). As for
  `surf_height_factors`, they are not claimed for a paid app: an entry `not_verified` (with its credit) is required in
  `app/commercial.py` before the model reaches an answer.
- "Causal" names the 48-hour past window; the convolutions inside it are centred (`padding = dilation` on both sides), which
  must be what training did (the training code is not here to check it).
