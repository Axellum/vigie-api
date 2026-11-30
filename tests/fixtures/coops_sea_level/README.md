# NOAA CO-OPS recorded answers

Read on 2026-11-30 at 16:54 UTC:

- `latest.csv`, whole and unchanged: `https://opendap.co-ops.nos.noaa.gov/ioos-dif-sos/SOS?service=SOS&request=GetObservation&version=1.0.0&observedProperty=water_surface_height_above_reference_datum&offering=urn:ioos:network:NOAA.NOS.CO-OPS:WaterLevelActive&responseFormat=text/csv&result=VerticalDatum==urn:ioos:def:datum:noaa::MSL&unit=Meters`
  (239 active gauges, the latest value of each: 180 of 16:48 UTC and 59 of 16:42 UTC, in metres against mean sea level);
- `stations.json`: `https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations.json?type=waterlevels` (303 stations), each
  station cut to `id`, `name`, `lat`, `lng`, `state`, `tidal` and `greatlakes` (the whole answer is about 780 KB of links).

NOAA National Ocean Service, CO-OPS: public domain (https://tidesandcurrents.noaa.gov/disclaimers.html); preliminary data.

What the tests rely on:

- every gauge of `latest.csv` is in the list, so all 239 are named; none is a gauge of the Great Lakes;
- `The Battery` (8518750): 0.866 m at 16:48 UTC; `Boston` (8443970): -0.074 m at 16:48 UTC; `Nawiliwili` (1611400): 0.262 m.
