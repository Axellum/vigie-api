# MeteoSwiss SwissMetNet recorded answers

Read on 2026-11-30 at 09:42 UTC, then cut to a few stations (the rows are unchanged; line ends made LF):

- `current.csv`: `https://data.geo.admin.ch/ch.meteoschweiz.messwerte-aktuell/VQHA80.csv` (16,401 bytes, 159 station rows, all of
  `202611300930`, i.e. 09:30 UTC; ASCII), 11 of its rows.
- `stations.csv`: `https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn/ogd-smn_meta_stations.csv` (158 stations; ISO-8859-1, as sent:
  `Zürich`, `Delémont`), the 10 rows of the stations of `current.csv` that the list holds.

MeteoSwiss open data, CC BY 4.0 ("Source: MeteoSwiss"; https://opendatadocs.meteoswiss.ch/general/terms-of-use).

What the tests rely on:

- `GSB` (`Col du Grand St-Bernard`, 2,472 m): 11.2 km/h mean, 15.1 km/h gust, from 104 degrees, -2.7 °C, no QFF (`-`);
- `JUN` (`Jungfraujoch`, 3,571 m): 9.7 km/h, 12.6 km/h, from 313 degrees;
- `DEM` (`Delémont`): calm, 0.00 km/h and a direction of 0.00, so no direction;
- `BAN` (`Bantiger`): a tower station, no 10 m wind (`fu3010z0` is `-`): left out;
- `MRP`: in `current.csv` with nothing measured, and not in `stations.csv`: left out;
- `SMA` (`Zürich / Fluntern`) and `GVE` (`Genève / Cointrin`) carry accents in ISO-8859-1.
