# Météo-France AROME-PI total precipitation over 15 minutes, a real answer of the portal's WCS

One `GetCoverage` answer of the Météo-France API portal (`TOTAL_PRECIPITATION__GROUND_OR_WATER_SURFACE___<run>_PT15M` of the
AROME-PI API), read on the evening of 2026-11-29, saved verbatim (GRIB2, `shortName="tp"`, `units="kg m**-2"`, `stepType="accum"`, a
period of 15 minutes ending 90 minutes after the run of 2026-11-29 21 UTC, so ending at 22:30 UTC). Cut to the box 5.5 W-3 W, 47.5-49 N
with `subset=long(...)` and `subset=lat(...)` (251 x 151 points of 0.01 degree).

The data are under Licence Ouverte 2.0 (Météo-France, see `SOURCES.md`). Used by `tests/test_rain_nowcast.py`, which re-dates a copy of it
to the run and the hour a test asks.
