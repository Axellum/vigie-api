# The learned minimum of the next days: two recorded answers, and what the learning's own code says

`french.json` and `world.json`: the hours of 2026-12-24 to 27 at two public stations (Strasbourg-Entzheim and Embrun), read on 2026-12-24 at 20:54 UTC (the temperature alone was kept, without the position of the nodes) with the
parameters of `daily_minimum_shadow.request`, from a vigie-meteo gateway (`meteofrance_seamless`: AROME and ARPEGE, Météo-France, Licence Ouverte 2.0) and a self-hosted
Open-Meteo (`ecmwf_ifs`, ECMWF, CC BY 4.0; `ncep_gfs013`, NOAA; `dwd_icon_eu`, DWD, CC BY 4.0).

`reference.npz`: 20 cases a day ahead, drawn at the stations kept out of the learning. `inputs`: the numbers of `daily_minimum.NAMES`, in their order;
`expected`: the minimum given by the code of the learning.
