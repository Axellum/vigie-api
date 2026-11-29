# Météo-France AROME low, medium and high cloud cover, real answers of the portal's WCS

Three `GetCoverage` answers of the Météo-France API portal (`LOW_CLOUD_COVER__GROUND_OR_WATER_SURFACE___<run>`, `MEDIUM_...`,
`HIGH_...`), read on the evening of 2026-11-29, saved verbatim (GRIB2, `shortName` `lcc`, `mcc`, `hcc`, `units="%"`,
`stepType="instant"`, step +5 h of the run of 2026-11-29 15 UTC, so valid at 20 UTC). Each was cut to the box 5.5 W-3 W, 47.5-49 N
with `subset=long(...)` and `subset=lat(...)` (101 x 61 points of 0.025 degree) so that the fixtures stay small.

The data are under Licence Ouverte 2.0 (Météo-France, see `SOURCES.md`). Used by `tests/test_cloud_field.py`, which re-dates a copy
of them to the run and the hour a test asks.
