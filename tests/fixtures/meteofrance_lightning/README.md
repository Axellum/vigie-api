# Météo-France AROME lightning strike density over one hour, a real answer of the portal's WCS

One `GetCoverage` answer of the Météo-France API portal (`LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___<run>_PT1H`
of `MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS`), read on 2026-11-29 at about 11:25 UTC and saved verbatim (GRIB2, discipline 0, category 17,
number 4, accumulated over the hour that ends at 2026-11-29T18:00:00Z, run 2026-11-29 06 UTC). It was cut to a small box with
`subset=long(-0.675,0.825)` and `subset=lat(43.475,44.475)` (41 x 61 points at 0.025 degree) around the largest value of the whole
grid of France at that hour, 0.00079 strikes per km2: a day of late November with no storm, so the values are small.

| File | Run | Box | Grid |
| --- | --- | --- | --- |
| `arome-lightning-2026112906-12h.grib2` | 2026-11-29 06 UTC | 0.675 W-0.825 E, 43.475-44.475 N | 61 x 41, 0.025 |

The data are under Licence Ouverte 2.0 (Météo-France, see `SOURCES.md`). Used by `tests/test_storms.py`.
