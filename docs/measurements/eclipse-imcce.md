# Solar eclipses: Vigie's contacts against the IMCCE's (2026-11-29)

What this measures: the local circumstances Vigie computes from NASA's Besselian elements (`app/services/eclipse_besselian.py`)
against those of the IMCCE (Paris Observatory, OPALE: `https://opale.imcce.fr/api/v1/phenomena/eclipses/10/<date>?observer=<lat>,<lon>`,
read on 2026-11-29; INPOP19a ephemeris, UTC, whole seconds). 22 places, 12 eclipses, 2024 to 2045, chosen in and near the paths of
totality and annularity and in the partial zone. Each cell is **Vigie's time minus the IMCCE's**, in seconds; the phases are Vigie's
duration minus the IMCCE's (the IMCCE gives them to the tenth). P1 and P4: first and last contacts; C2 and C3: the central phase.

    python tools/check_eclipses_imcce.py --cache DIR --nasa --markdown   # before
    python tools/check_eclipses_imcce.py --cache DIR --markdown          # after

Decision and causes: [ADR 0061](../decisions/0061-eclipse-clouds-and-delta-t.md).

## Before: NASA's delta-T, and TT − delta-T (UT1) as the clock's time

| Eclipse | Place | delta-T used / IMCCE (s) | P1 | max | P4 | C2 | C3 | partial phase | central phase (IMCCE) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2024-04-08 | Dallas | 70.60 / 69.20 | -3.6 | -2.5 | -1.2 | +0.7 | -0.7 | +1.5 | -0.7 (00:03:50.3) |
| 2024-04-08 | Montreal | 70.60 / 69.20 | -3.2 | -2.1 | -1.2 | +2.2 | +4.3 | +1.6 | +1.7 (00:01:21.4) |
| 2026-08-12 | Burgos | 71.40 / 69.17 | -3.0 | -3.2 | -2.4 | -1.4 | -2.3 | +1.4 | -1.3 (00:01:45.3) |
| 2026-08-12 | Valencia | 71.40 / 69.17 | -2.9 | -2.9 | -1.7 | +0.7 | -2.6 | +1.4 | -3.5 (00:01:02.3) |
| 2026-08-12 | Reykjavik | 71.40 / 69.17 | -3.7 | -2.8 | -2.3 | -3.9 | -2.9 | +1.4 | +0.1 (00:00:59.9) |
| 2026-08-12 | Paris | 71.40 / 69.17 | -3.7 | -2.8 | -2.1 |  |  | +1.4 |  |
| 2026-08-12 | Marseille | 71.40 / 69.17 | -3.6 | -3.2 | -1.6 |  |  | +1.3 |  |
| 2027-08-02 | Cadiz | 71.70 / 69.80 | -3.8 | -4.7 | -4.0 | -2.1 | +2.5 | +0.8 | +4.8 (00:02:48.8) |
| 2027-08-02 | Tangier | 71.70 / 69.80 | -4.0 | -4.6 | -4.0 | -1.3 | -1.8 | +0.8 | -1.0 (00:04:51.4) |
| 2027-08-02 | Luxor | 71.70 / 69.80 | -5.3 | -4.6 | -3.0 | -3.9 | -3.6 | +2.0 | -0.0 (00:06:20.3) |
| 2027-08-02 | Paris | 71.70 / 69.80 | -4.6 | -2.5 | -2.9 |  |  | +1.5 |  |
| 2028-01-26 | Lisbon | 71.90 / 70.51 | -4.7 | -3.1 |  |  |  |  |  |
| 2028-07-22 | Sydney | 72.10 / 71.23 | -5.2 | -3.6 | -2.8 | -6.1 | -3.6 | +1.8 | +3.1 (00:03:45.4) |
| 2028-07-22 | Melbourne | 72.10 / 71.23 | -4.7 | -4.0 | -3.5 |  |  | +1.6 |  |
| 2029-01-14 | Chicago | 72.20 / 71.95 | -5.1 | -4.2 | -2.6 |  |  | +2.3 |  |
| 2030-06-01 | Athens | 76.90 / 74.00 | -8.0 | -8.4 | -7.4 | -13.3 | -3.6 | +0.8 | +8.8 (00:03:52.9) |
| 2030-06-01 | Istanbul | 76.90 / 74.00 | -8.9 | -8.0 | -7.9 | -10.1 | -2.8 | +0.8 | +6.8 (00:04:25.5) |
| 2030-11-25 | Cape Town | 77.30 / 74.72 | -9.0 | -8.5 | -8.8 |  |  | +0.6 |  |
| 2031-05-21 | Chennai | 77.60 / 75.45 | -12.4 | -11.3 | -8.9 |  |  | +3.3 |  |
| 2033-03-30 | Anchorage | 78.90 / 78.25 | -10.8 | -10.7 | -10.1 |  |  | +1.1 |  |
| 2035-09-02 | Tokyo | 80.60 / 81.93 | -12.7 | -11.9 | -10.3 |  |  | +1.9 |  |
| 2045-08-12 | Miami | 88.30 / 97.44 | -15.6 | -15.7 | -15.6 | -19.4 | -15.2 | +0.7 | +4.3 (00:01:42.9) |

- 2024 to 2027: every contact 1.2 to 5.3 s early. 2028 on: up to 16 s.
- Cause 1, **delta-T**: NASA's pages extrapolated it when they were made (71.4 s for 2026-08-12); the IERS measured 69.17 s, the
  IMCCE's value. The Earth turned faster than foreseen.
- Cause 2, **the clock**: TT − delta-T is UT1; the IMCCE gives UTC (TT − 32.184 s − 37 leap seconds, none after). Same to 0.9 s while
  leap seconds are added; beyond, the gap is delta-T − 69.184 s (measured at the IMCCE's own delta-T: 2.8 s in 2029, 9.1 s in 2033,
  12.7 s in 2035, 28.3 s in 2045, each within a second of the gap found).

## After: the IERS's delta-T, and UTC as the clock's time

| Eclipse | Place | delta-T used / IMCCE (s) | P1 | max | P4 | C2 | C3 | partial phase | central phase (IMCCE) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2024-04-08 | Dallas | 69.20 / 69.20 | -1.7 | -0.5 | +0.8 | +2.4 | +1.5 | +1.6 | -0.1 (00:03:50.3) |
| 2024-04-08 | Montreal | 69.20 / 69.20 | -1.3 | -0.3 | +0.5 | +3.5 | +6.6 | +1.4 | +2.7 (00:01:21.4) |
| 2026-08-12 | Burgos | 69.17 / 69.17 | -0.8 | -1.1 | -0.4 | +0.8 | -0.3 | +1.1 | -1.3 (00:01:45.3) |
| 2026-08-12 | Valencia | 69.17 / 69.17 | -0.7 | -0.8 | +0.2 | +2.5 | -0.3 | +1.1 | -3.2 (00:01:02.3) |
| 2026-08-12 | Reykjavik | 69.17 / 69.17 | -1.3 | -0.5 | -0.1 | -1.2 | -1.0 | +1.2 | -0.7 (00:00:59.9) |
| 2026-08-12 | Paris | 69.17 / 69.17 | -1.5 | -0.7 | -0.1 |  |  | +1.1 |  |
| 2026-08-12 | Marseille | 69.17 / 69.17 | -1.4 | -1.2 | +0.3 |  |  | +1.1 |  |
| 2027-08-02 | Cadiz | 69.45 / 69.80 | -1.0 | -1.5 | -0.5 | +0.9 | +5.7 | +1.3 | +5.0 (00:02:48.8) |
| 2027-08-02 | Tangier | 69.45 / 69.80 | -1.1 | -1.4 | -0.5 | +1.9 | +1.3 | +1.3 | -0.9 (00:04:51.4) |
| 2027-08-02 | Luxor | 69.45 / 69.80 | -1.6 | -0.9 | +0.4 | -0.3 | +0.1 | +1.7 | +0.2 (00:06:20.3) |
| 2027-08-02 | Paris | 69.45 / 69.80 | -1.7 | +0.6 | +0.3 |  |  | +1.7 |  |
| 2028-01-26 | Lisbon | 69.66 / 70.51 | -1.4 | -0.1 |  |  |  |  |  |
| 2028-07-22 | Sydney | 70.30 / 71.23 | -1.4 | -0.0 | +0.5 | -2.5 | -0.1 | +1.4 | +3.0 (00:03:45.4) |
| 2028-07-22 | Melbourne | 70.30 / 71.23 | -1.0 | -0.4 | -0.1 |  |  | +1.3 |  |
| 2029-01-14 | Chicago | 70.94 / 71.95 | -1.5 | -0.6 | +0.9 |  |  | +2.1 |  |
| 2030-06-01 | Athens | 72.77 / 74.00 | -0.6 | -0.6 | +1.1 | -5.1 | +3.9 | +1.9 | +8.1 (00:03:52.9) |
| 2030-06-01 | Istanbul | 72.77 / 74.00 | -1.4 | +0.0 | +0.8 | -1.9 | +5.1 | +2.0 | +6.5 (00:04:25.5) |
| 2030-11-25 | Cape Town | 73.42 / 74.72 | -1.1 | -0.1 | +0.2 |  |  | +1.7 |  |
| 2031-05-21 | Chennai | 74.07 / 75.45 | -1.0 | +0.2 | +1.4 |  |  | +2.1 |  |
| 2033-03-30 | Anchorage | 76.57 / 78.25 | -1.0 | -0.7 | -0.0 |  |  | +1.3 |  |
| 2035-09-02 | Tokyo | 79.87 / 81.93 | -1.0 | -0.1 | +1.5 |  |  | +2.0 |  |
| 2045-08-12 | Miami | 93.81 / 97.44 | +0.8 | +0.8 | +1.3 | +4.9 | -6.4 | +1.2 | -11.2 (00:01:42.9) |

- P1, the maximum and P4 within **−1.7 to +1.5 s** in every year (before: −15.7 to −1.2 s). The maximum of each place moved by 1.8 to
  2.3 s in 2024-2026, 3.1 to 3.7 s in 2027-2029, 8 to 12 s in 2030-2035 and 16.5 s in 2045.
- **What is left is not a bug**:
  - the partial phase is 1.1 to 2.1 s longer, as a slightly larger Sun makes it (a wider penumbra: P1 earlier and P4 later by about
    0.8 s each). The IMCCE takes 695,700 km (IAU 2015); the classical 959.63" at 1 au (about 696,000 km) would give this, but the
    radius NASA's elements use was not found in its texts (not verified);
  - the IMCCE gives whole seconds;
  - C2 and C3 differ by up to 5 to 7 s where a place is near the edge of the path (Montreal, Cadiz, Valencia, Athens, Istanbul,
    Miami): the edge moves with the Moon's radius (NASA takes 0.272281 Earth radii for the central phase, the IMCCE 1,738.091 km,
    0.2725 radii), the ephemeris, and neither takes the lunar limb profile (1 to 3 s, NASA). On the central line (Dallas, Luxor,
    Tangier, Reykjavik) the central phase agrees within a second.
- delta-T after 2027-12 is an extrapolation (`delta_t_basis`: `extrapolated`): ours is 0.9 s below the IMCCE's for 2028, 1.2 s for
  2030, 2.1 s for 2035, 3.6 s for 2045. The times move by much less than that once UTC is the clock (delta-T then only moves the
  place under the shadow).
