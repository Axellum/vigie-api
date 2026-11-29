# 0056. Météo-France's storm surge at high water, measured against the tide gauges, for a flooding hint on the Sea page

- Status: accepted. The surge is **not retained** for a flooding hint: it brings the height of the high waters a third closer, days ahead, but misses 44 % of the high waters that came 20 cm or more above the tide, and the criterion asked for at most 40 %. Nothing the API serves changes. Measure: [`docs/measurements/surge-high-water-2026-11.md`](../measurements/surge-high-water-2026-11.md), reproduced by [`tools/measure_surge_high_water.py`](../../tools/measure_surge_high_water.py).
- The protocol and the criterion (sections 1 and 2) were committed before the first score was computed (first commit of the pull request); sections 3 to 5 were written after.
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

High waters from 2026-11-15 12Z to 2026-11-29 09Z: 26 or 27 per gauge, none skipped. A stormy fortnight: on average the high waters came 5 to 29 cm above the tide at seven of the ten Atlantic and Channel gauges with a datum (below it at Calais, Le Havre and Saint-Malo), up to +72 cm at La Rochelle-La Pallice, and **92 high waters of +20 cm or more** over the ten Atlantic and Channel gauges that have a datum.

**One departure from the protocol.** Lorient has no hourly validated and no ten-minute measure in REFMAR over the 12 months of the datum (every month answered empty), so it has no datum. It is left out of the primary rows and counted as a gauge that does not pass (the cautious side). Calais has 8 months of the 12 (March to October 2026).

Atlantic and Channel, mean absolute error of the height of the high water, cm (pairs: one per high water and run):

| Lead | pairs | tide alone | tide + surge | gain | POD (+20 cm) | FAR | surge on the events |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 6–12 h | 268 | 20.7 | 14.6 | 29 % | 0.54 | 0.30 | −10.2 cm |
| 12–24 h | 536 | 20.7 | 14.6 | 29 % | 0.58 | 0.26 | −9.7 cm |
| **24–48 h** | 1,048 | 21.0 | 14.3 | **32 %** | **0.56** | **0.27** | −9.5 cm |
| 48–72 h | 969 | 21.5 | 13.8 | 36 % | 0.55 | 0.24 | −9.5 cm |
| 72–102 h | 1,039 | 21.3 | 13.6 | 36 % | 0.53 | 0.16 | −12.0 cm |

The criterion, as written:

1. 24–48 h: 32 % lower than the tide alone (≥ 25 % asked): **met**.
2. Gauges: 9 of 11 do better (≥ 8 asked): **met**. Not better: **Saint-Malo** (27.6 cm against 17.8 for the tide alone) and Lorient (no datum).
3. Events: 92 (≥ 15, so judged): POD **0.56** (≥ 0.6 asked), FAR 0.27 (≤ 0.4 asked): **not met**.
4. Horizon: the gain holds up to the last bin, 72–102 h.

**Not retained**, because of (3). The model's surge is close on average (bias of the height −1.7 to +1.3 cm) but too low on the high waters that matter: on the observed events it gives 10 cm less than what came, at every lead. It misses them more than it raises false ones.

Also measured, not judged:

- Per gauge at 24–48 h the gain is large where the coast is open (Concarneau 16.2 → 7.0 cm, Calais 30.5 → 11.6, Brest 17.0 → 9.7, Les Sables-d'Olonne 19.9 → 10.3); smaller at Roscoff (16.1 → 14.6) and Le Havre (33.5 → 25.9, which ADR 0025's week-long calibration had made worse). At Saint-Malo it is worse with either calibration: as in ADR 0025, the error there is the tide's, not the surge's.
- ADR 0025's calibration, frozen: 14.7 to 14.9 cm with the surge against 28.9 to 29.9 cm for the tide alone with its offset. Its offset was fitted on a week whose mean sea level was 7 to 22 cm lower than the year's at the Atlantic gauges, so its tide alone reads 25 cm low on these weeks; the year's datum is the steadier base.
- Marseille: 11.1 → 8.7 cm at 24–48 h; its 4 high waters of +20 cm all missed (the surge gives 17 cm less on them).

### 4. The service, probed on 2026-11-29

- **Public bucket** (what was measured): no key, no quota. A run is complete 3 h 27 min to 4 h 35 min after its time (Last-Modified of leads 0 and 102 of the six runs of 2026-11-28 00Z to 2026-11-29 06Z), all leads within two minutes. About 180 KB a file, 103 files a run and a basin: about 18 MB a run, 74 MB a day for the Atlantic, whatever the number of points read in it. Runs kept about 15 days.
- **`DPPaquetWAVESMODELS`** (portal, with the project's key, inside the 50 requests a minute): `models/HYCOM2D-WARP/grids/0.04/packages/SP1` answers, parameters `SURC_INS`, `SURC_MAX3`, `SURC_MAX24`, **12 runs (3 days)** listed, 2026-11-26 12Z to 2026-11-29 06Z. The same files, with a quota and a shorter memory.
- **`WavesModels` WCS**: no HYCOM2D service was found. About 180 names following the pattern of the services that answer (`MF-NWP-HIGHRES-MFWAM-0025-FRANCE-WCS`, `MF-NWP-GLOBAL-MFWAM-01-GLOBE-WCS`) all answered 404, and no public page lists them. A WCS answers one time per request: 103 requests a run inside the quota, against 103 files from the bucket without one.

### 5. Consequences

- **Nothing is served, nothing is deployed.** `GET /v1/tides`, the Sea page, Home Assistant and the embedded frame are unchanged. The tool and the measure are added; no collector, no source credit, no `SOURCES.md` line.
- **To reopen it** (the owner's call, each a new measure with its criterion written first):
  - the same question on other weeks: the runs go after 15 days, so keeping the files at the gauges as they come (the values only, a few KB a run) would allow a season instead of a fortnight;
  - the low surge on the events: a correction of the peaks (for example by the size of the forecast surge) is a new model and would need its own held-out weeks;
  - **a different question**: showing the expected height of the high water as a value (no warning), which the measure supports at 9 of 11 gauges up to four days. ADR 0056's criterion did not allow a value-only reading when there are enough events, so this is a new decision, not a reading of this one.
- Météo-France's *vagues-submersion* vigilance stays the only flooding warning Vigie shows.
