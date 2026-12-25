# The mean of several models for the rain: three recorded answers

The hours of 2026-12-25 to 31 at two public stations of Météo-France (67124001 and 05007003), read on 2026-12-25 at 15:29 UTC (the values alone were kept, without the
position of the nodes) with the parameters of `station_turns.request`:

- `french.json`, from a vigie-meteo gateway: the rain of `meteofrance_seamless` (AROME and ARPEGE, Météo-France, Licence Ouverte 2.0);
- `world.json`, from a self-hosted Open-Meteo: the rain of `ecmwf_ifs` (ECMWF, CC BY 4.0), `ncep_gfs013` (NOAA), `dwd_icon_eu` (DWD, CC BY 4.0) and of `best_match`;
- `chance.json`, from the same: the chance of rain of `ecmwf_ifs025` (ECMWF, CC BY 4.0).
