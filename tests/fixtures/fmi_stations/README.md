# FMI open data WFS recorded answer

Read on 2026-11-30 (the times 09:18 to 09:38 UTC), then cut to three stations (their rows unchanged):

- `multipointcoverage.xml`: `https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature&storedquery_id=fmi::observations::weather::multipointcoverage&bbox=19,59,32,71&parameters=ws_10min,wg_10min,wd_10min&timestep=10&starttime=...`,
  its stations, points, positions and values cut to fmisid 100683, 100907 and 100908; line ends made LF.

FMI open data, CC BY 4.0 (https://en.ilmatieteenlaitos.fi/open-data-licence).

What the tests rely on:

- `Porvoo Kilpilahti satama` (100683) and `Maarianhamina lentoasema` (100907): a wind at both times, the later one read;
- `Parainen Utö` (100908): `NaN` at the later time (as sent), so the earlier one is read.
