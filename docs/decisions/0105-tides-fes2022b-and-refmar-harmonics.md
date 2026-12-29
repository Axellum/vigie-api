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

4. **ADR 0104 compatibility** (corrected on 2026-12-22): the ocean grid of the map is FES2022b too
   (`app/data/tides-fes2022b-ocean.npz`), with the credit of FES2022b in `TIDES_FIELD`. Official predictions (Kartverket, NOAA CO-OPS; ADR 0073) still take precedence when
   `prediction=official`.

5. **Future Layer 3 (documented, not yet deployed)**: Hub'Eau Hydrometrie v2 (Licence Ouverte 2.0) confirms 33 upstream tidal
   river stations (Garonne up to Langon/Cadillac, Dordogne Libourne, Adour Dax/Urt, Loire Mauves-sur-Loire, Seine HAROPA up to
   Elbeuf/Oissel/Rouen), and daily upstream discharge `Q(t)` modulation already improves out-of-sample low-flow errors at Bordeaux
   (`30.4 -> 25.1 min`) and Nantes (`19.5 -> 17.4 min`, height error `33.7 -> 20.4 cm`).

## Measured Southwest France verification (2026-12-21, Europe/Paris)

- **Biarritz (Grande Plage)**: `L1 BAYONNE_BOUCAU` — `7.5 min` (EOT20) -> **`2.0 min`** (`[+3, -2, +2, -1]`)
- **Capbreton**: `L1 BAYONNE_BOUCAU` — `9.0 min` -> **`5.5 min`** (`[+4, -7, +4, -8]`)
- **Saint-Jean-de-Luz**: `L1 CIBOURE_VIGICRUES` — `10.0 min` -> **`6.0 min`** (`[-6, -6, -5, -8]`)
- **Mimizan-Plage**: `L1 MIMIZAN` (`4 km`) — `24.0 min` -> **`6.5 min`** (`[-8, -1, -6, -7]`); superseded on 21/12: the gauge is dropped (its range was 0.75 of the sea's) and the time of the open coast there is not re-measured
- **Soorts-Hossegor**: `L2 FES2022b IDW` (`1.9 km`) — `9.0 min` -> **`7.0 min`** (`[-9, -7, -7, -6]`)
- **Arcachon Eyrac**: `L1 ARCACHON_EYRAC` (`4 km`) — `52.5 min` -> **`8.0 min`** (`[+4, +16, +4, +12]`)
- **Cap Ferret (Grand Crohot)** & **Biscarrosse-Plage**: resolved by `L2 FES2022b IDW` (not contaminated by Arcachon lagoon).

## Attribution and licence

- **FES2022b** (CNES, LEGOS, NOVELTIS, CLS, AVISO+): commercial & scientific use allowed with mandatory citation
  `doi:10.24400/527896/A01-2024.004`.
- **REFMAR** (SHOM): Licence Ouverte 2.0 (Etalab).
- **Not for navigation.** All heights remain relative to mean sea level (MSL), not chart datum.

## Corrections of 21/12

The review of #428 (read against the REFMAR records of 14 to 21 December and against the tide before it, `e391e77`) found three places where the new bundles gave a worse tide than the old one. Each has a rule, in `tools/build_refmar_harmonics.py`, and a test on the data in `tests/test_tides_bundles.py`.

1. **A gauge that dries out is not bundled.** Cancale (6438): its record stops on the gauge's floor (7 days: minimum 5.82 m for a maximum of 11.24 m), so the fit learnt a truncated tide, a low water of -2.49 m at 22:41 on 21/12 where Saint-Malo has -3.71 m at 23:21 (14 places). The rule reads the fit: over a lunar month the low waters of a natural tide vary about as much as the high waters (0.5 to 1.0 in the bundle); a floor gives less than `LOW_WATER_SPREAD_MIN = 0.35` (Cancale 0.10, Le Pouldu 0.31, the next lowest 0.41). When the record itself is at hand, a flat floor (`has_flat_floor`: 15 % of the daily low waters within 5 cm of the lowest) drops it as well. Cancale and Le Pouldu leave the bundle.
2. **A gauge that applies beyond a river mouth must give the sea's range** (`OPEN_COAST_RANGE_TOLERANCE = 0.20`) over a lunar month, against the FES2022b cells within its radius, whether it is on the open coast or in a lagoon. Mimizan (6144) is dropped by it (0.77): its gauge sits in the Courant, the outflow of the lake; it gave 11 places, three surf spots of the open coast among them, a range of 0.75 and a low water of -0.99 m for -1.52 m at sea. The only gauge that keeps more than 1 km is Arcachon-Eyrac (lagoon, validated series, range 0.96 of the sea's).
3. **A gauge of an estuary or a river applies within a river mouth.** A confined gauge fitted on its raw series only (`source` `s1`: the gauges of Vigicrues, HAROPA, the ports) tells the tide of its own water: its radius is 1 km (`ESTUARY_GAUGE_RADIUS_KM`), where the first fit gave 3 to 4 km. Le Pouldu (the Laita) gave its tide to 19 places of open coast, the beach of Le Kerou among them (range 2.5 m for 3.9 m). The gauge of the lagoon fitted on a validated series (`s2`: Arcachon-Eyrac) keeps 4 km, after the check of the range above. Twenty gauges are narrowed to 1 km (the Gironde, the Loire, the Adour, Ars-en-Re, Royan, Port-Launay...); beyond 1 km their places take FES2022b.
4. **FES2022b cells of a closed basin are dropped** (`closed_basin_cells`). The 1/30 degree grid does not resolve the narrow mouth of the Golfe du Morbihan or of La Rance, and the amplitude grows inside unchecked: M2 3.0 m in the gulf for 1.55 m at its mouth (Vannes: 7.1 m of range over three days for 4.0 m before), 5.82 m in La Rance for 3.5 m outside (Port de Lyvet: 13.9 m for 9.9 m). The rule: on the Atlantic coast of Europe (41 to 51 N, 6 W to 3 E, where REFMAR lets it be checked), a coastal cell whose M2 is at least 1.5 m and above 1.5 times the mean M2 of the open-water cells around it (a cell with 45 % of water or more in the 11 x 11 cells around it, mean over 41 x 41 cells) is dropped, with the cells within three cells of it above 1.25 times that mean (the ramp). Ten cells go (nine in the gulf, one in La Rance); the Cotentin (1.2 to 1.3), the bay of Mont-Saint-Michel, Arcachon, the Seine and the Gironde stay. A place near them takes the nearest cells that remain, within the 30 km of the model (Vannes is 17 km from the nearest). Outside this box the cells are kept as FES2022b gives them: where the tide is real (the Bay of Fundy, the Severn) a rule on the amplification alone cannot tell it from an artefact, and nothing there was checked. Rebuilding the bundle from the AVISO files with the rule gives the same file as the one of #428 minus those ten cells.
5. **Tests that hold the data**, not only the formula: the low water of Cancale within 15 minutes and 30 cm of Saint-Malo's; Vannes not amplifying Port-Navalo (the M2 of the cells and the range of a lunar month within 1.05; three given days are not a criterion: Vannes is under Port-Navalo for 83 start days out of 120 only); the oceanic coast near Mimizan with the range of the coast around it (within 5 % of the mean of Socoa and Cap Ferret over a month); the Rance under 1.15 times Saint-Malo; an open-coast place near Le Pouldu without a gauge; Brest served by REFMAR 3; the high and low waters of Brest and Saint-Malo within 10 minutes (median) of those read on REFMAR (`tests/fixtures/tides/refmar-extremes-2026-12.json`, RONIM, Licence Ouverte 2.0); the interpolation between cells against the formula of this ADR, with the nearer cell weighing more. The old artefact test (S1 and T2 under 20 cm) is back; "M2 under 15 m" is gone: it held for any basin (the largest M2 of the grid, 13.7 m, is in the delta of the Colorado, 31.8 N, 114.8 W; the Bay of Fundy peaks at 10.7 m; whether those are real or artefacts is not verified).
6. **The gauge's name** in `calibration.station_name` is written as a name (`readable_station_name`: `CIBOURE_VIGICRUES` becomes "Ciboure"; accents are not restored: the REFMAR names have none).

### Licences, read on 21/12

- **FES2022b**: [AVISO License Agreement, Issue 20, August 2026](https://www.aviso.altimetry.fr/fileadmin/documents/data/License_Aviso.pdf). Section 2.1: reproduce and share the material "in whole or in part" and adapted material, for any purpose, commercial included. Section 3.1: credit, citation, link to the licence, mention of the changes. Section 3.2: the only restriction is on sharing the *original, unmodified* material "through any operational platform intended for onward mass distribution" without CNES; it does not restrict adapted material. Section 3.3 and annex A: the non-commercial note concerns the *currents* of FES, not its heights. `tides-fes2022b.npz` keeps ring cells, 34 constituents, rounded to the millimetre and delta-encoded: it is adapted material, and its credit says so ("rounded by Vigie"). Public in the repository: allowed under these conditions; the link to the licence is in `app/data/README.md` and `sources.d/fes2022b.md`.
- **REFMAR**: the metadata records of the SHOM give the Licence Ouverte 2.0 (Etalab), citation "REFMAR" with the DOI of the network (`10.17183/REFMAR#RONIM`, `#PARTENAIRES`), for the RONIM gauges and the partner gauges alike. Of the 64 bundled stations, 22 carry a name of Vigicrues, HAROPA or a port: the record of the partners says the same licence and no other term; the licence of the partners themselves, beyond that record, is not verified.

## Amendment of 2026-12-27: the coast map takes the gauges too

`GET /v1/tides/coast` read the FES2022b cell alone, and `GET /v1/tides` the gauge that covers the point: the same place had two tides. Over
the 467 cells of metropolitan France that a gauge covers (with the rule on another water, below), compared every 10 minutes for 30 days, the
greatest gap of a cell was 42 cm at the median, 67 cm for one cell in ten and 1.35 m at most; the next high water was 8 minutes apart at the
median, 30 for one in ten. A cell that a gauge covers now has the tide of that gauge on the map as well (same rule, `harmonic_station_for`),
and the credit of the map names REFMAR when one did. Elsewhere the map keeps the cell itself where `/v1/tides` interpolates between cells: 2 cm at most over 346 points.
This makes the two answers agree; it measures nothing new about which tide is closer to the sea.

## Amendment of 2026-12-27: a gauge does not apply in another water

The radius of a gauge is a distance in a straight line. It crossed Cap Sizun (Audierne told the tide of the bay of Douarnenez), the island of
Oleron (La Cotiniere, on the ocean side, told the tide of the inner side) and the spit of La Tremblade (the gauge inside the Seudre told the
tide of the ocean beaches).

**Rule** (`OTHER_WATER_SHARE`, `harmonic_station_for`): a gauge applies at a place only if FES2022b's tide there is within 15 % of FES2022b's
tide at the gauge (the norm of the difference of the constants over the norm of the gauge's cell). The next gauge that covers the place and
passes is taken, else the model.

**What the limit rests on**: each of the gauges of 2 km of radius or more was taken for the tide of every other one within 45 km, and the
model with it. Of the 22 pairs past 15 %, the model is closer to the tide of the gauge itself in 20; the two others are Brest and Le Conquet, each for
the other, where the model is not as good. The limit was chosen on these same pairs: it was not checked on others,
and they are 19 to 42 km apart where a gauge applies within 15. The limit is a line: at Saint-Jean-de-Monts one beach keeps the gauge at 14.9 %
and the next, 800 m away, takes the model at 15.1 %. There is no gauge in the
bay of Douarnenez, so there it rests on the rule and not on a measure.

**What it changes**: 45 beaches of the 1,004 a gauge covered. 41 take the model and four another gauge. At the worst moment of a month their
tide moves by 0.6 m at the median and 1.0 m at most. Their high water typically moves by 12 minutes (the median of the beaches), and a single
one by up to about 55 minutes. The least certain are the eight beaches of Fromentine, where the gap between the model and the gauge is only
1.4 times the model's own error at the gauge.

## Amendment of 2026-12-29: one high water per tide

In shallow water the top of a tide can have two bumps a few hours apart (the quarter-diurnal waves are large there: M4 is 16 % of M2 at Fouras).
The answers gave two high waters and, between them, a low water a few centimetres under them. At the neap tides of the mouth of the
Charente (Fouras, Port-des-Barques) it happens 40 to 55 times in 2027 at a surf spot (25 to 83 times a year over 2025 to 2035); around the
mouth of the Seine, at some spring tides.

**Rule** (`find_extremes(..., semidiurnal=True)`, `_one_water_per_tide`): two waters of one kind belong to the same tide when less than half the
period of M2 is between them (6 h 13), and the dip is a ripple when it is under a quarter of the rise or the fall it interrupts. The highest of
two high waters stays, the lowest of two low waters, with its own time and height; the dip goes. The two waters of the other kind around the
ripple must be close too (under 9 h 19; 7 h 31 at most on the coasts of France): at a neap tide with a diurnal inequality (the bay of Bengal, the
north-west of Australia), two low waters can be five hours apart around a high water that is twelve hours from the next, a real one. The
threshold of 2 cm stays as it was for the rest. It applies only where the tide is semi-diurnal, by the usual form factor (K1 + O1) / (M2 + S2) under 0.25: in a mixed tide (Victoria,
2.2; Fort-de-France, 1.5) two high waters can be close and real. The official predictions of ADR 0073 are not touched.

**What the limits rest on**: over 2025 to 2035 the largest dip at the three spots of the Charente is 0.17 of its rise or fall, and the bumps are 4 h 20 apart
at most.

**Checked against a published tide table of Fouras**, which gives one high water per tide: over February, April, September and October 2027 it
has 231 high waters where the answers had 251, and now have 231. The table keeps the higher of our two bumps, except when they are within
6 cm of each other: three tides then are 2 to 4 hours from it. At Ouistreham (April and October 2027) the table also has one high water, at
the middle of the stand: the bump kept is about 45 minutes from it, on one side or the other, as each of the two was.

**What it changes**: over 360 days of 2027, on the 1,355 curves of the coasts of France (the gauges, the beaches and the surf spots without a
gauge), 18 change: the three spots of the Charente, the gauges around the mouth of the Seine and their beaches (from Ouistreham to Le Havre), Rochefort,
Port-Launay (a low water in two dips) and, for one tide, four beaches of the Cotentin. Each ends with 1,391 turns, which is one high and one low water per tide. The 1,337 others are
the same, turn for turn. On 6,000 points drawn on the coasts of the world, 113 change over 60 days; those were not checked against a table.

**The trend** (`now.trend`, a surf hour) says where the sea goes until its next turn, so the dip does not turn it; `heights` still shows it.

**Limit**: when the first bump is the highest, the high water is up to 2 h 11 before that of Brest. A client that takes the
coefficient of the last high water of Brest up to 1 h 30 after its own then writes that of the tide before: 182 turns out of 236,488 in a year (370
before), none with 2 h 15.
