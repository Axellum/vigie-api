# 0105. High-precision tides: REFMAR 49-constituent nodal harmonics (Layer 1) and FES2022b coastal grid (Layer 2)

- Status: accepted
- Date: 2026-12-21
- Relates to: [ADR 0015](0015-tides-from-a-global-model.md), [ADR 0019](0019-tide-calibration-per-port.md), [ADR 0073](0073-official-tide-predictions-where-open.md), [ADR 0104](0104-tide-map-wave-and-height-layers.md)

## Context

`GET /v1/tides` computed tides from the global `EOT20` model (1/8 degree, 17 constituents, 66 S to 66 N) with a two-parameter
REFMAR calibration at Brest only (ADR 0019). Measurements against REFMAR (SHOM, Licence Ouverte 2.0) and NOAA CO-OPS
(`docs/measurements/tides-2026-10.md`) showed good open-coast accuracy in France (3 to 18 min median error, except Le Havre at
23 min), but large systematic delays in lagoons, gulfs and estuaries (Arcachon: 57 min early; Vannes: 131 min early; Bordeaux:
no cell within 30 km; Nantes: no cell within 30 km) and no coverage north of 66 N (Tromsø).

No ML training or GPU is needed: astronomical tides are linear sums of known celestial frequencies, so solving complex harmonic
constants with FES nodal corrections by ordinary least squares (`np.linalg.lstsq`) takes milliseconds per station on CPU, stays
valid for decades, and needs only a few kilobytes per station.

## Decision

1. **Layer 1 — Validated French REFMAR 49-constituent FES nodal harmonics** (`app/data/tides-harmonics-fr.json.gz`, 27 KB):
   - Fitted offline on 24 months of **unsmoothed** REFMAR observations (`2024-09-27` to `2026-09-27`, preferring validated
     10-minute `sources=2` and falling back to raw `sources=1` for estuarine stations), so shallow-water overtides (`M4`, `MS4`,
     `MN4`, `M6`, `2MN6`, `2MS6`, `M8`, etc.) are not attenuated.
   - **49 well-separated constituents** (`ext49`: base 31 + `2ms2`, `mks2`, `msn2`, `2sm2`, `mk4`, `sk4`, `3mn4`, `2mk6`,
     `msk6`, `s1`, `eps2`, `lambda2`, `rho1`, `sigma1`, `2q1`, `oo1`, `mtm`, `msqm`), verified strictly out-of-sample against the
     31-constituent baseline (`base31`) across 8 benchmark French ports:
     - +1 year held-out (`2024-09..2025-09` -> `2026-09..2026-10`): mean median time error `8.29 -> 6.56 min`, RMS `19.61 -> 19.24 cm`.
     - 24-month held-out: mean median time error `7.80 -> 6.49 min`, RMS `17.79 -> 17.12 cm`.
     - Real-world `2026-12-21` vs published SHOM times: `8.00 -> 5.44 min` (Brest `1.0 min`, La Rochelle `1.5 min`, Saint-Malo
       `4.0 min`, Le Havre `12.0 min`).
   - **Tightened anti-regression gate**: a station is bundled (`67 / 110` metropolitan gauges) only when `fit_coverage >= 0.50`,
     `fit_span_days >= 300`, `test_coverage >= 0.70`, held-out median time error `<= 25.0 min`, and (when an EOT20 cell exists)
     `<= EOT20` median time error. Micro-tidal Mediterranean stations dominated by weather surge (e.g. Nice, Port-de-Saint-Chamas,
     Port du Jai) and noisy gauges (Cabourg, Etaples, Morlaix, TGB Haropa) are excluded.
   - **Adaptive confinement radius** (anti-contamination rule): each station computes its median phase gap against the open-ocean
     model. Open-coast stations (`|gap| <= 15 min`) use a `15 km` radius; confined bays, lagoons and estuaries (`|gap| > 15 min`
     or no ocean cell) use a `3` to `4 km` radius. This ensures Arcachon Eyrac (`4 km` radius, `+53 min` phase gap) never
     contaminates open-ocean beaches such as Lege-Cap-Ferret (Grand Crohot) or Biscarrosse-Plage.
   - **Estimated French coefficient at Brest**: computed from REFMAR station `3` (Brest) when present, avoiding model biases in
     the goulet de Brest (`62/68` vs SHOM `61/66` on `2026-12-21`, versus `58/63` with EOT20).

2. **Layer 2 — FES2022b 1/30-degree coastal bundle with IDW interpolation** (`app/data/tides-fes2022b.npz`, 8.70 MB):
   - Built from AVISO+ `FES2022b` (`ocean_tide_20241025`, 34 constituents, `ring=1`, `80 S` to `80 N`, `318,853` coastal cells),
     quantized to 1 mm and delta-encoded as `int16`. Covers northern Norway (Tromsø at `69.65 N`).
   - Outside Layer 1 station radii, `heights_at_point()` uses inverse-distance-weighted (`1 / max(d, 0.25)^2`) interpolation over
     up to 6 valid ocean cells within `15 km` (falling back to the single nearest cell up to `30 km`).
   - Note: `FES2022b` closes the narrow goulet de Brest (`M2 = 218.8 cm / 100.5 deg`), giving `22.1 min` error at Brest on its own;
     Layer 1 (REFMAR station `3`, `5.1 min` error) overrides it cleanly.

3. **Unified 50-constituent nodal argument table** (`app/data/tides-arguments.npz`, 181 KB):
   - Union of all 34 `FES2022b` and 49 REFMAR constituents, evaluated from `2024-01-01` to `2045-01-01` (10-day step, FES nodal
     convention, exact angular speeds from `pyTMD.constituents.frequency`). Verified against `pyTMD 3.0.9`: max absolute error
     `0.094 mm` across 7 global locations and dates through `2044`. Zero `pyTMD` dependency at run time.

4. **ADR 0104 compatibility**: `app/data/tides-eot20-ocean.npz` and `app/services/tide_field.py` remain untouched and keep their
   `EOT20` CC BY 4.0 credit via `TIDES_FIELD`. Official predictions (Kartverket, NOAA CO-OPS; ADR 0073) still take precedence when
   `prediction=official`.

5. **Future Layer 3 (documented, not yet deployed)**: Hub'Eau Hydrometrie v2 (Licence Ouverte 2.0) confirms 33 upstream tidal
   river stations (Garonne up to Langon/Cadillac, Dordogne Libourne, Adour Dax/Urt, Loire Mauves-sur-Loire, Seine HAROPA up to
   Elbeuf/Oissel/Rouen), and daily upstream discharge `Q(t)` modulation already improves out-of-sample low-flow errors at Bordeaux
   (`30.4 -> 25.1 min`) and Nantes (`19.5 -> 17.4 min`, height error `33.7 -> 20.4 cm`).

## Measured Southwest France verification (2026-12-21, Europe/Paris)

- **Biarritz (Grande Plage)**: `L1 BAYONNE_BOUCAU` — `7.5 min` (EOT20) -> **`2.0 min`** (`[+3, -2, +2, -1]`)
- **Capbreton**: `L1 BAYONNE_BOUCAU` — `9.0 min` -> **`5.5 min`** (`[+4, -7, +4, -8]`)
- **Saint-Jean-de-Luz**: `L1 CIBOURE_VIGICRUES` — `10.0 min` -> **`6.0 min`** (`[-6, -6, -5, -8]`)
- **Mimizan-Plage**: `L1 MIMIZAN` (`4 km`) — `24.0 min` -> **`6.5 min`** (`[-8, -1, -6, -7]`)
- **Soorts-Hossegor**: `L2 FES2022b IDW` (`1.9 km`) — `9.0 min` -> **`7.0 min`** (`[-9, -7, -7, -6]`)
- **Arcachon Eyrac**: `L1 ARCACHON_EYRAC` (`4 km`) — `52.5 min` -> **`8.0 min`** (`[+4, +16, +4, +12]`)
- **Cap Ferret (Grand Crohot)** & **Biscarrosse-Plage**: resolved by `L2 FES2022b IDW` (not contaminated by Arcachon lagoon).

## Attribution and licence

- **FES2022b** (CNES, LEGOS, NOVELTIS, CLS, AVISO+): commercial & scientific use allowed with mandatory citation
  `doi:10.24400/527896/A01-2024.004`.
- **REFMAR** (SHOM): Licence Ouverte 2.0 (Etalab).
- **Not for navigation.** All heights remain relative to mean sea level (MSL), not chart datum.
