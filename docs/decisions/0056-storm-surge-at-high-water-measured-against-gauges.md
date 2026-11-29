# 0056. Météo-France's storm surge at high water, measured against the tide gauges, for a flooding hint on the Sea page

- Status: proposed. This first version holds the protocol and the criterion only, written before any score was computed; the result and the decision follow in the same pull request.
- Date: 2026-11-29
- Number: reserved with `scripts/prochain_adr.py` and in the state file of the sessions.

## Context

The owner asked on 2026-11-29 what Vigie does not use yet in the Météo-France, government and IGN APIs. The storm surge (`surcote`) of Météo-France's HYCOM2D models is one of them: could the Sea page one day say that a high water will come higher than the tide table, the first sign of a coastal flooding risk?

[ADR 0025](0025-hycom2d-surge-measured-and-ml-archive.md) already measured these models, on 2026-11-01 to 2026-11-15, against 12 SHOM REFMAR gauges, and wired nothing: the hourly sea level came closer with the surge (15.9 cm root mean square error at +24 h against 30.1 cm for the tide alone, Atlantic and Channel), but a week-long calibration made Le Havre worse, and it asked for a calibration over months before any use. It scored every hour of the sea level, up to +36 h.

A flooding hint needs something narrower, which ADR 0025 did not score:

- **the height of each high water**, not of every hour: the sea floods at high water, and an hourly error is dominated by the hours of the rising and falling tide, where a timing error of a few minutes weighs decimetres;
- **days ahead**, not hours: the ARPEGE-forced runs reach +102 h;
- **a calibration that does not depend on a week** of the same season.

What is published (read on 2026-11-29):

- The public bucket of Météo-France on OVH (`meteofrance-pnt`, Licence Ouverte Etalab 2.0, no key, no quota) has one GRIB2 file per run, per model and per hour of lead: `HYCOM2D-WARP` (Northeast Atlantic, Channel and North Sea, forced by ARPEGE), `HYCOM2D-WARO` (the same forced by AROME), `HYCOM2D-MARP` and `HYCOM2D-MARO` (Western Mediterranean), grid 1/24 degree. Runs at 00, 06, 12 and 18 UTC, **leads 0 to 102 hours at every run** (WARP and MARP), about 180 KB a file. **About 15 days of runs stay published**: the oldest run still there on 2026-11-29 was 2026-11-14 12Z; ADR 0025's files are gone.
- The `WavesModels` API of the Météo-France portal serves models as WCS (the probe of its HYCOM2D services is reported with the result).

## Decision

### 1. Protocol (written before the first score)

- **Forecasts.** The 60 runs of `HYCOM2D-WARP` (11 Atlantic and Channel gauges) and `HYCOM2D-MARP` (Marseille) from 2026-11-14 12Z to 2026-11-29 06Z, every lead from 0 to 102 h, downloaded on 2026-11-29 from the public bucket (12,360 files, none missing), sampled at each gauge as ADR 0025 does (`SurgeGrid.sample`: bilinear on four sea cells, else the nearest sea cell within 15 km). The AROME-forced models are left out: ADR 0025 measured them equal to the ARPEGE ones, and they stop at +36..42 h.
- **Truth.** The 12 REFMAR gauges of ADR 0025 (Calais, Le Havre, Cherbourg, Saint-Malo, Roscoff, Brest, Concarneau, Lorient, Les Sables-d'Olonne, La Rochelle-La Pallice, Saint-Jean-de-Luz Socoa; Marseille), raw one-minute measures (`sources=1`), smoothed by a centred mean of 15 minutes.
- **High waters.** Each local maximum of the predicted tide (EOT20 with ADR 0019's calibration, plus the datum below) is a high water. Its observed height is the highest smoothed measure within 90 minutes of it (skipped when fewer than 80 % of the minutes of that window are measured). A forecast's height is the highest value, within the same 90 minutes, of tide + datum + surge, the surge interpolated linearly between the hours of the run. **Only high waters after ADR 0025's last observation (2026-11-15 12Z) are scored**, up to two hours before the newest measure, so not one scored hour was seen by ADR 0025.
- **Leads.** Lead = time of the high water minus the run's time. Bins: 6–12 h, 12–24 h, 24–48 h, 48–72 h, 72–102 h. Every run whose lead falls in a bin counts (several runs per high water in the wide bins); the count of distinct high waters is given with the count of pairs.
- **Calibration, fitted on nothing that is scored:**
  - **Primary — yearly datum, raw surge.** Datum of each gauge = mean of (REFMAR hourly validated measure − tide) over the 12 months 2025-11-01 to 2026-11-01 (`sources=4`; `sources=2`, ten-minute, for a month without hourly validated data). The surge is the model's, untouched. This is the calibration a running service could use without refitting.
  - **Secondary — ADR 0025's calibration, frozen.** Each gauge's offset and ARPEGE bias as ADR 0025 fitted them on 2026-11-01 to 2026-11-08 (read from `docs/measurements/mf-surge-2026-11-results.json.gz`). Reported to compare with ADR 0025, not part of the criterion.
  - **Baseline — the tide alone**, with the same datum: what `GET /v1/tides` serves by default (ADR 0017's gauge correction is applied only when asked or when `VIGIE_TIDE_CORRECTION=on`, within 50 km of a gauge, and fades within hours).
- **Scores.** Error of the height of each high water (forecast − observed), in cm: mean absolute error, root mean square error, bias; pooled over the Atlantic and Channel pairs, and per gauge. **Events**: a high water whose observed *skew surge* (observed height − tide-alone height) is +20 cm or more; a forecast event is a forecast skew surge of +20 cm or more; probability of detection (POD) and false alarm ratio (FAR).

### 2. Criterion (written before the first score)

The primary predictor is retained for a flooding hint if, over the 11 Atlantic and Channel gauges:

1. at **24–48 h**, its pooled mean absolute error of the high-water height is **at least 25 % lower** than the tide alone's;
2. **per gauge**, a gauge where its mean absolute error at 24–48 h is not lower than the tide alone's is excluded from any display, and **at least 8 of the 11 gauges** must stay;
3. if there are **at least 15 distinct observed events** (+20 cm), at 24–48 h **POD ≥ 0.6 and FAR ≤ 0.4**; with fewer events the warning side is "not measured", and only a value (not a warning) could be retained;
4. the **horizon** that could be shown is the longest bin where (1) still holds.

Marseille is reported, not judged (one gauge, a tide of a few decimetres).

### 3. Result

To be filled from the measure ([`docs/measurements/surge-high-water-2026-11.md`](../measurements/surge-high-water-2026-11.md), [`tools/measure_surge_high_water.py`](../../tools/measure_surge_high_water.py)).
