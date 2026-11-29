- **The times of an eclipse agree with the IMCCE's within 2 seconds** (ADR 0061): they were 1 to 16 s early. delta-T is now the
  IERS's (measured, predicted about a year ahead, then extrapolated, said in `delta_t_basis`) instead of the one NASA's pages
  extrapolated years ago (71.4 s for 2026-08-12, 69.17 s measured), and the times are UTC (TT minus 32.184 s and the leap seconds)
  instead of UT1. `greatest_utc` and `delta_t_s` become Vigie's; `delta_t_nasa_s` and `tt_minus_utc_s` are added.
