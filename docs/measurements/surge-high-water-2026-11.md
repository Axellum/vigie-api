# Measure: Météo-France HYCOM2D storm surge at high water vs SHOM REFMAR gauges (2026-11)

Measured with [`tools/measure_surge_high_water.py`](../../tools/measure_surge_high_water.py) (raw figures: `surge-high-water-2026-11-results.json.gz`), for [ADR 0056](../decisions/0056-storm-surge-at-high-water-measured-against-gauges.md), whose protocol and criterion were committed before this was computed.

**Setup.** 60 runs of `HYCOM2D-WARP` (11 Atlantic and Channel gauges) and `HYCOM2D-MARP` (Marseille), 2026-11-14T12Z to 2026-11-29T06Z, leads 0 to 102 h, from Météo-France's public bucket. High waters scored from 2026-11-15T12:00Z (after ADR 0025's last observation) to two hours before the newest REFMAR measure (2026-11-29T11:00Z asked). Error = forecast height of the high water − observed (REFMAR, 15-minute centred mean, highest within 90 min). `tide (year)`: EOT20 + each gauge's mean (measure − tide) over 2025-11-01..2026-11-01; `surge (year)`: the same + the raw model surge. `tide (0025)` / `surge (0025)`: ADR 0025's offset and bias, fitted on 2026-11-01..08, frozen.

## Criterion (ADR 0056)

- Pooled mean absolute error at 24–48 h, Atlantic and Channel: 32 % lower than the tide alone (needs ≥ 25 %): **met**.
- Gauges where the surge does better at 24–48 h: 9 of 11 (needs ≥ 8): **met**; not better: Saint-Malo, Lorient (without a validated measure of the year, so without a datum: Lorient).
- Pooled gain of the mean absolute error by lead: 6-12 h 29 %, 12-24 h 29 %, 24-48 h 32 %, 48-72 h 36 %, 72-102 h 36 %.
- Distinct observed high waters of +20 cm or more: 92; POD/FAR condition **not met**.
- Longest lead bin still ≥ 25 % better: **72-102 h**.
- **Retained: no.**

## Atlantic and Channel (pooled pairs; the year-datum rows have no Lorient)

**Lead 6-12 h** — 268 distinct high waters; events (+20 cm) for `surge (year)`: 92 observed pairs, 50 hits, 42 misses, 21 false alarms (POD 0.54, FAR 0.30); on the observed events the forecast skew surge is -10.2 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 268 | 20.7 | 25.7 | -9.3 |
| tide + surge (year datum) | 268 | 14.6 | 19.6 | +1.1 |
| tide alone (ADR 0025 offset) | 295 | 28.9 | 33.8 | -25.1 |
| tide + surge (ADR 0025 calibration) | 295 | 14.9 | 19.3 | -4.1 |

**Lead 12-24 h** — 268 distinct high waters; events (+20 cm) for `surge (year)`: 184 observed pairs, 107 hits, 77 misses, 37 false alarms (POD 0.58, FAR 0.26); on the observed events the forecast skew surge is -9.7 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 536 | 20.7 | 25.7 | -9.3 |
| tide + surge (year datum) | 536 | 14.6 | 19.5 | +1.3 |
| tide alone (ADR 0025 offset) | 590 | 28.9 | 33.8 | -25.1 |
| tide + surge (ADR 0025 calibration) | 590 | 14.8 | 19.2 | -3.9 |

**Lead 24-48 h** — 268 distinct high waters; events (+20 cm) for `surge (year)`: 366 observed pairs, 205 hits, 161 misses, 74 false alarms (POD 0.56, FAR 0.27); on the observed events the forecast skew surge is -9.5 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 1048 | 21.0 | 25.9 | -9.5 |
| tide + surge (year datum) | 1048 | 14.3 | 19.4 | +1.1 |
| tide alone (ADR 0025 offset) | 1154 | 29.2 | 34.0 | -25.4 |
| tide + surge (ADR 0025 calibration) | 1154 | 14.8 | 19.1 | -4.1 |

**Lead 48-72 h** — 248 distinct high waters; events (+20 cm) for `surge (year)`: 351 observed pairs, 192 hits, 159 misses, 60 false alarms (POD 0.55, FAR 0.24); on the observed events the forecast skew surge is -9.5 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 969 | 21.5 | 26.2 | -10.5 |
| tide + surge (year datum) | 969 | 13.8 | 18.1 | -0.0 |
| tide alone (ADR 0025 offset) | 1067 | 29.9 | 34.7 | -26.3 |
| tide + surge (ADR 0025 calibration) | 1067 | 14.7 | 18.4 | -5.1 |

**Lead 72-102 h** — 229 distinct high waters; events (+20 cm) for `surge (year)`: 355 observed pairs, 188 hits, 167 misses, 37 false alarms (POD 0.53, FAR 0.16); on the observed events the forecast skew surge is -12.0 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 1039 | 21.3 | 26.2 | -9.8 |
| tide + surge (year datum) | 1039 | 13.6 | 17.4 | -1.7 |
| tide alone (ADR 0025 offset) | 1142 | 29.3 | 34.3 | -25.6 |
| tide + surge (ADR 0025 calibration) | 1142 | 14.9 | 18.4 | -6.8 |

## Marseille

**Lead 6-12 h** — 26 distinct high waters; events (+20 cm) for `surge (year)`: 4 observed pairs, 0 hits, 4 misses, 0 false alarms (POD 0.00, FAR –); on the observed events the forecast skew surge is -16.4 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 26 | 11.3 | 13.7 | -8.3 |
| tide + surge (year datum) | 26 | 8.5 | 10.8 | -8.3 |
| tide alone (ADR 0025 offset) | 26 | 9.6 | 11.0 | -1.7 |
| tide + surge (ADR 0025 calibration) | 26 | 6.9 | 7.7 | +3.3 |

**Lead 12-24 h** — 26 distinct high waters; events (+20 cm) for `surge (year)`: 8 observed pairs, 0 hits, 8 misses, 0 false alarms (POD 0.00, FAR –); on the observed events the forecast skew surge is -16.9 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 52 | 11.3 | 13.7 | -8.3 |
| tide + surge (year datum) | 52 | 8.7 | 11.1 | -8.5 |
| tide alone (ADR 0025 offset) | 52 | 9.6 | 11.0 | -1.7 |
| tide + surge (ADR 0025 calibration) | 52 | 6.9 | 7.8 | +3.1 |

**Lead 24-48 h** — 26 distinct high waters; events (+20 cm) for `surge (year)`: 14 observed pairs, 0 hits, 14 misses, 0 false alarms (POD 0.00, FAR –); on the observed events the forecast skew surge is -17.6 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 102 | 11.1 | 13.5 | -8.1 |
| tide + surge (year datum) | 102 | 8.7 | 11.2 | -8.4 |
| tide alone (ADR 0025 offset) | 102 | 9.6 | 10.9 | -1.5 |
| tide + surge (ADR 0025 calibration) | 102 | 7.1 | 8.0 | +3.1 |

**Lead 48-72 h** — 25 distinct high waters; events (+20 cm) for `surge (year)`: 12 observed pairs, 0 hits, 12 misses, 0 false alarms (POD 0.00, FAR –); on the observed events the forecast skew surge is -17.5 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 95 | 10.7 | 13.3 | -7.5 |
| tide + surge (year datum) | 95 | 8.1 | 10.6 | -7.9 |
| tide alone (ADR 0025 offset) | 95 | 9.5 | 11.0 | -0.9 |
| tide + surge (ADR 0025 calibration) | 95 | 7.0 | 8.0 | +3.6 |

**Lead 72-102 h** — 23 distinct high waters; events (+20 cm) for `surge (year)`: 9 observed pairs, 0 hits, 9 misses, 0 false alarms (POD 0.00, FAR –); on the observed events the forecast skew surge is -14.3 cm off on average.

| Predictor | pairs | MAE cm | RMS cm | bias cm |
| --- | ---: | ---: | ---: | ---: |
| tide alone (year datum) | 105 | 9.6 | 11.7 | -6.0 |
| tide + surge (year datum) | 105 | 7.4 | 9.3 | -7.2 |
| tide alone (ADR 0025 offset) | 105 | 8.9 | 10.1 | +0.6 |
| tide + surge (ADR 0025 calibration) | 105 | 6.3 | 7.4 | +4.4 |

## Per gauge at 24-48 h (MAE cm of the high-water height)

| Gauge | high waters | max observed skew surge cm | events +20 cm | tide (year) | surge (year) | tide (0025) | surge (0025) | year datum − ADR 0025 offset cm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Calais | 27 | +57 | 8 | 30.5 | 11.6 | 32.9 | 11.5 | +18.9 |
| Le Havre | 27 | +63 | 8 | 33.5 | 25.9 | 33.0 | 27.4 | +21.7 |
| Cherbourg | 26 | +46 | 11 | 16.5 | 10.7 | 31.8 | 11.9 | +17.3 |
| Saint-Malo | 26 | +21 | 1 | 17.8 | 27.6 | 15.3 | 19.5 | +17.4 |
| Roscoff | 27 | +35 | 7 | 16.1 | 14.6 | 21.0 | 13.4 | +14.4 |
| Brest | 27 | +37 | 8 | 17.0 | 9.7 | 30.7 | 12.4 | +15.1 |
| Concarneau | 27 | +38 | 11 | 16.2 | 7.0 | 28.4 | 9.0 | +13.1 |
| Les Sables-d'Olonne | 27 | +49 | 13 | 19.9 | 10.3 | 32.4 | 13.2 | +13.1 |
| La Rochelle-La Pallice | 27 | +72 | 18 | 29.1 | 18.5 | 43.3 | 22.2 | +14.1 |
| Saint-Jean-de-Luz Socoa | 27 | +35 | 7 | 13.1 | 8.1 | 20.0 | 11.6 | +7.4 |
| Lorient | 27 |  |  |  |  | 31.8 | 10.9 | no datum |
| Marseille | 26 | +32 | 4 | 11.1 | 8.7 | 9.6 | 7.1 | -6.6 |

## Attribution

- REFMAR tide gauge observations: SHOM (Licence Ouverte Etalab 2.0).
- HYCOM2D storm surge (`HYCOM2D-WARP`, `HYCOM2D-MARP`): Météo-France (Licence Ouverte Etalab 2.0, public bucket `meteofrance-pnt`).
- Astronomical tide: EOT20 (Hart-Davis et al. 2021, CC BY 4.0) with ADR 0019's calibration.
