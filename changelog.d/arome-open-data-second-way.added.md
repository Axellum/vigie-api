- **A second way to AROME for the maps** (ADR 0070): when a request to Météo-France's API portal fails (no answer, an error, or the
  budget of its key used up), the France grid of the wind, rain and cloud maps is read for 10 minutes from Météo-France's AROME
  packages on data.gouv.fr (the same model, run and grid, Licence Ouverte 2.0, no key), one GRIB2 message at a time by ranges of bytes;
  the frames are the same images (measured on the run of 2026-11-30 03 UTC: wind and clouds identical byte for byte, rain identical but
  for 0.01 to 0.04 % of the pixels, at the edge of a class). `second_source` of `GET /v1/health` says how much each map used it;
  `VIGIE_AROME_OPEN_DATA=0` turns it off. The ARPEGE grids, the rain every 15 minutes and the lightning have no second way.
