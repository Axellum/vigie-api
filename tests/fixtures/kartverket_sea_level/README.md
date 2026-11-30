# Kartverket water level API recorded answer

Read on 2026-11-30 at 16:54 UTC, whole and unchanged:

- `stationdata.xml`: `https://vannstand.kartverket.no/tideapi.php?tide_request=stationdata&datatype=all&refcode=msl&interval=10&tzone=0&lang=en&fromtime=2026-11-30T16:14&totime=2026-11-30T16:54`
  (33 permanent gauges; the observations and predictions of 16:20, 16:30, 16:40 and 16:50 UTC, in cm against mean sea level).

Kartverket (the Norwegian Mapping Authority, Hydrographic Service), CC BY 4.0
(https://kartverket.no/en/api-and-data/tidal-and-water-level-data).

What the tests rely on:

- 32 gauges with an observation, all of 16:50 UTC, each with the prediction of the same time;
- `Andenes` (`ANX`): observed 88.5 cm, predicted 82.6 cm at 16:50, so 0.885 m, 0.826 m and a surge of 0.059 m;
- `Bergen` (`BGO`): observed 47.0 cm, predicted 20.5 cm at 16:50;
- `Kaupanger` (`KAZ`): predictions only, and the service message "Real time data from Kaupanger may be delayed compared to the other
  permanent tide gauges": left out.
