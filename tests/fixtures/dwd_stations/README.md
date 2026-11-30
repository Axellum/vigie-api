# DWD station reports, recorded answers

Read on 2026-11-30 between 09:38 and 09:50 UTC from `https://opendata.dwd.de/weather/weather_reports/synoptic/germany/geojson/`,
then cut (the features kept are unchanged, written as indented JSON with LF line ends; the reports are served gunzipped here and
gzipped again by the tests, as the server sends them):

- `listing.html`: the listing of the folder (403 files from 28 November 09:45 to 30 November 09:43, 77 KB), cut to its head, its
  oldest file and the nine files from `MW_880` to `MW_888`.
- `report-20261130090500.geojson`: `Z__C_EDZW_20261130090500_bda01,synop_bufr_GER_999999_999999__MW_882.geojson.gz` (published at
  09:10:14, 992 reports), six of its reports: Helgoland, Brocken, Zugspitze, Bremerhaven (08:50), Berlin-Dahlem (09:00) and
  Oberharz am Brocken-Stieglitzecke (no wind).
- `report-20261130092701.geojson`: `Z__C_EDZW_20261130092701_bda01,synop_bufr_GER_999999_999999__MW_886.geojson.gz` (published at
  09:33:08, 1,758 reports), three of its reports: Bremerhaven at 08:30 (no 10-minute wind) and at 09:00, and a station with no wind.

DWD open data, CC BY 4.0 with a source note (https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise_node.html).

What the tests rely on:

- `10015` Helgoland, 08:50: 6.4 m/s from 200 degrees, gust 9.1 m/s, anemometer 10 m, at 54.17497 N 7.89199 E;
- `10453` Brocken: anemometer 27 m; `10961` Zugspitze: 15.45 m;
- `10381` Berlin-Dahlem (FU), 09:00: 3.0 m/s, no gust in its report, anemometer 36 m;
- `10129` Bremerhaven: 08:50 in the first file, 09:00 in the second (the newest is kept);
- `4878` Oberharz am Brocken-Stieglitzecke: no 10-minute wind, left out.
