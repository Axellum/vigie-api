# 0065. The wind measured by the ground stations of other countries' national services

- Status: accepted. Extends the wind measured on the map (`GET /v1/stations/wind`, Météo-France's 6-minute package) to the
  networks of other countries.
- Date: 2026-11-30

## Context

The map of the site and the card of Home Assistant show the wind measured now by every Météo-France ground station
(`GET /v1/stations/wind`, read from the 6-minute package `DPPaquetObs`). Outside France and its overseas territories the map
showed only the offshore buoys. The study of 2026-11-30 ("quality outside France, country by country", lot 4) found national
services that publish their stations every 10 minutes or less under an open licence that allows commercial use: Switzerland,
Germany, the Netherlands, Denmark, Finland, Austria and Canada (Belgium waits for a written agreement of its service).

## Decision

### One route, one collector per network

`GET /v1/stations/wind` keeps its shape and its meaning: the wind measured now in a box, strongest first. Each network is a
collector of its own (`app/collectors/station_networks.py`): its provider id is also its credit key, and it answers the same shape
as Météo-France's package (`StationReading`), with the station's name and altitude when its service gives them. The networks are
asked together; one that fails leaves the others answering. What the answer adds, every field optional so that an older client
reads it as before:

- `source` of each station: the network that measured it (`meteofrance_obs`, `meteoswiss_smn`...);
- `networks`: every network this instance knows, its status (`ok`, `not_configured`, `unavailable`) and its stations in the answer;
- `anemometer_m` of each station: the height of its anemometer above the ground when the service gives it (added with Germany,
  whose stations measure at 10 to 36 m);
- `attribution` and `licence` credit the networks that have a station in the answer (else those that answered).

The top-level `status` is `ok` when at least one network was read; a box over Switzerland is answered on an instance that has no
Météo-France key.

### A station's id says its network

Météo-France keeps its 8-digit codes. Another network's station is the country, then the service's own code (`CH-ABO`): two
services may use the same code, and the id of the map and of Home Assistant must stay unique.

### Sober reads

A network is read **once each time it publishes, for the whole network**, never once per station when the service offers a file or
a request for all of them, and the list of its stations (names, positions, altitudes) at most once a day when the observations do
not carry them. Each network has its published quota in `app/collectors/budget.py`, or a ceiling of ours (said to be ours) when the
service publishes none. A network is read only when someone asks the route (the site asks the whole world every 3 minutes).

### The service's own values

A value the service did not send is `None`. A station without a position is not placed; a station whose anemometer sent nothing is
left out; a calm wind has no direction. The wind is the 10-minute mean at the anemometer (10 m where the service says so); the
gust is the service's own peak of the 10 minutes. Nothing is converted but the unit (m/s to km/h).

### Switching networks off

`VIGIE_STATION_NETWORKS` chooses the networks of other countries: unset or `all` reads every one, `none` none, or a comma-separated
list of their ids. A network that is not read says why in `/v1/health` (`disabled_sources`). Météo-France's network depends on its
key, as before.

### The networks

| Country | Id | What is read | Requests | Licence |
| --- | --- | --- | --- | --- |
| Switzerland | `meteoswiss_smn` | `VQHA80.csv` (every SwissMetNet station, latest 10-minute values; documented as "one file with all stations"), the list `ogd-smn_meta_stations.csv` once a day | 145 a day: the file once after each publication (minute `xx:x9`, as the documentation advises) | CC BY 4.0, "Source: MeteoSwiss" |
| Germany | `dwd_stations` | The DWD's station reports in GeoJSON on `opendata.dwd.de` (a file every few minutes, each with the reports received since the last one), not the 10-minute files of its Climate Data Center (one ZIP per station: about 13,000 requests a day, 25 to 55 minutes late) | About 345 a day: the listing every 10 minutes, each new file once | CC BY 4.0 with a source note |
| Austria | `geosphere_tawes` | The latest values of every active TAWES station in one request of GeoSphere's Data Hub API, the list of the stations once a day | At most 145 a day (the API allows 240 an hour) | CC BY 4.0 |
| Denmark | `dmi_stations` | The `latest-10-minutes` observations of DMI's metObs API, one request for each of the mean wind, the gust and the direction (Denmark, Greenland, the Faroe Islands); the list of the stations valid now once a day | About 433 a day | CC BY 4.0 |
| Finland | `fmi_stations` | One coverage of FMI's open data WFS with the 10-minute wind of every station of Finland | At most 144 a day (the service allows 20,000) | CC BY 4.0 |
| Netherlands | `knmi_stations` | The newest 10-minute file (NetCDF-4) of KNMI's Open Data API, which needs a key (`VIGIE_KNMI_API_KEY`; without it the network is off and says so) | About 432 a day: the name, the address and the file every 10 minutes (a registered key has 1,000 an hour) | CC BY 4.0 |
| Canada | `eccc_swob` | The SWOB records of one instant (the last `xx:x0`) of the MSC GeoMet OGC API, only the properties read | At most 144 a day | ECCC Data Servers End-use Licence, "Data Source: Environment and Climate Change Canada" |

Each network added later adds its row here, its collector, its credit, its line of `app/commercial.py` with the address of the
licence read, its row of `SOURCES.md`, its recorded answers in `tests/fixtures/<source>/` and its check in
`tools/check_live_feeds.py`.

## Consequences

- The map of the site and of Home Assistant shows the wind measured in each country whose network is read, with the same badges.
- The texts of the site that say "Météo-France stations, every 6 minutes" become wrong outside France: the site names the networks
  from `networks` or says "national weather services" (vigie-web).
- Every network adds a source to `/v1/health`. A network that fails shows as such, and the others keep answering.
- Not done here: Belgium (the RMI's open data forbids commercial use without a written agreement, asked for separately), the
  United Kingdom (360 free calls a day only), and every country whose service publishes no open 10-minute network.
