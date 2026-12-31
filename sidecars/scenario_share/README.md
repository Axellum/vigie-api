# The share of the scenarios with rain

A small program that runs beside the Vigie API, once a day: how many of ECMWF's 51 scenarios see 1 mm of rain or more between 8:00 and 20:00, from the fourth to the
thirteenth day, over metropolitan France. The API reads the file it writes and says, for the icon of a day, how far the scenarios agree with it
([ADR 0151](../../docs/decisions/0151-an-icon-says-when-the-scenarios-disagree.md)). On trial, and optional: the API works without it.

```
docker build -t vigie-scenario-share sidecars/scenario_share
docker run --rm --memory 512m -v vigie-scenarios:/out vigie-scenario-share
```

Run it every hour of the morning (the run is there at about 7:15 UTC): once the file is of today it ends at once and asks nothing. Then mount the same volume, read-only, in the
API, and set `VIGIE_ICON_CERTAINTY_FILE=/scenarios/scenario-share.npz`. Mount the folder, not the file: the file is replaced whole.

- **Exit codes**: 0, the run of today is there; 2, it is not published yet; 1, it could not be read; anything else, the reader crashed. In every case but the first the file stays as it was.
- **What it reads**: about 35 MB a day of Open-Meteo's archive on AWS (CC BY 4.0), made from ECMWF's open data (CC BY 4.0). The whole country, never a place.
- **Tests**: `python -m pytest sidecars/scenario_share/tests` with `requirements.txt` and pytest installed. No network.
- **On Windows** the reader often crashes; use Linux.

The program is under the [MIT licence](LICENSE). It uses `omfiles`, which is under the GPL, version 2 only: the image holds both.
