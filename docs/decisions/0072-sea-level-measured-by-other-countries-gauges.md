# 0072. The sea level measured by the tide gauges of other countries' national services

- Status: accepted. Adds `GET /v1/stations/sea-level`; the tide of `GET /v1/tides` does not change here (the official predictions
  of the services in place of the model are ADR 0073).
- Date: 2026-11-30
- Number: reserved with `scripts/prochain_adr.py` and in the state file of the sessions.

## Context

Vigie reads tide gauges in one place only: REFMAR (SHOM), in France, to correct the modelled tide of `GET /v1/tides`
([ADR 0017](0017-tide-corrected-by-the-nearest-gauge.md)), an option off by default because the measure found no gain on the
high and low waters. The NOAA buoys (NDBC) are waves, not sea level. The study of 2026-11-30 ("quality outside France, country by
country", lot 4, phase 2) listed open tide gauges in Norway (Kartverket), Denmark (DMI), Finland (FMI) and the United States (NOAA
CO-OPS).

What foreign gauges could be for was put to the owner on 2026-11-30, with what each service publishes (read that day): A, the sea
level measured, shown as such, with the service's own predicted tide and surge when it publishes them; B, the correction of ADR 0017
abroad (off by default as in France, a datum offset per gauge from 30 days of measures, no proven gain); C, A and the services'
official tide predictions in place of the model where they are open. **The owner chose C.** This ADR is A; ADR 0073 is the rest.

## Decision

### One route, one collector per network

`GET /v1/stations/sea-level?bbox=` lists the latest measure of every tide gauge of a box, in the shape of the wind measured by the
ground stations (`GET /v1/stations/wind`, [ADR 0065](0065-wind-measured-by-other-countries-stations.md)): each network is a
collector of its own (`app/collectors/sea_level_networks.py`), its provider id is also its credit key, the networks are asked
together and one that fails leaves the others answering. `networks` says how each answered (`ok`, `not_configured`, `unavailable`),
`attribution` and `licence` credit those that have a gauge in the answer. A gauge is listed when its latest measure is at most an hour
old (the same `max_age_hours` as the wind). Each gauge:

- `id`: the country, then the service's own code (`DK-30336`);
- `level_m`: the water level the service measured, in metres (only the unit is converted, from cm or mm);
- `datum`: the reference the service measures it from, **as the service names it** (`DVR90`, the theoretical mean water of FMI,
  the mean sea level of Kartverket or of NOAA CO-OPS, each its own).
  The level is never moved from one reference to another: levels against different references cannot be compared, and the note of
  the answer says so;
- `predicted_m`: the service's own predicted tide for the same time and reference, when it publishes one with its measures; `null`
  otherwise (never a value of the model of ADR 0015);
- `surge_m`: `level_m` minus `predicted_m`, calculated by Vigie, `null` without `predicted_m`. It is how the Norwegian service
  itself relates them: its estimated water level is "the sum of the adjusted tidal predictions and the observed weather effects"
  (Kartverket's communication protocol, revision of June 2025), and its published weather effect was the observation minus the
  prediction at Bergen on 2026-11-30. Doing it here gives every network that publishes a prediction the same field, without a
  second request for the service's own;
- `age_minutes`, `measured_utc` and `surge_m` are calculated by Vigie (`derived`).

### Sober reads

A network is read **once each time it publishes, for the whole network**, never once per gauge when the service offers a request for
all of them, and the list of its gauges at most once a day when the measures do not carry their names. Each network has its quota in
`app/collectors/budget.py`. A network is read only when someone asks the route. `VIGIE_SEA_LEVEL_NETWORKS` chooses the networks
(`all` by default, `none`, or a list of ids); a network not read says why in `/v1/health` (`disabled_sources`).

### The networks

| Country | Id | What is read | Requests | Datum | Licence |
| --- | --- | --- | --- | --- | --- |
| Denmark | `dmi_sea_level` | DMI's oceanObs API: `sealev_dvr` ("Sea level relative to DVR90") and `sea_reg` ("Sea level registration"), the last 30 minutes, for every gauge; `sealev_dvr` first, `sea_reg` for a gauge of DMI or of the Coastal Authority (whose data "is measured in DVR90", DMI's words). The gauges of harbours and municipalities are left out: DMI does not state the reference of their levels. The list of the gauges (name, position, owner) once a day. 106 gauges on 2026-11-30 | About 289 a day (a fair use of 500 every 5 seconds) | DVR90 | CC BY 4.0 |
| Finland | `fmi_sea_level` | FMI's open data WFS, `fmi::observations::mareograph::instant::multipointcoverage`, `WATLEV` in mm, the last 30 minutes at a 10-minute step: the 14 gauges, named | At most 144 a day (shared with `fmi_stations`: 20,000 a day) | The theoretical mean water (FMI) | CC BY 4.0 |
| Norway | `kartverket_sea_level` | Kartverket's water level API, `tide_request=stationdata` with `datatype=all` and `refcode=msl`: the observations and the tidal predictions of every permanent gauge, named, the last 40 minutes at a 10-minute step, in cm. The latest observation of each gauge is kept, with the prediction of the same time. 32 gauges with a level on 2026-11-30 (Kaupanger's real-time data "may be delayed", its service message says) | At most 144 a day (no published quota: "about 20 requests per second" for all users; a ceiling of ours, 400 a day) | Mean sea level (Kartverket) | CC BY 4.0, crediting "the Norwegian Mapping Authority, Hydrographic Service" |
| United States | `coops_sea_level` | The IOOS Sensor Observation Service of NOAA CO-OPS: `GetObservation` of the offering `WaterLevelActive`, CSV, `MSL`, metres, without `eventTime` (the latest value of every active gauge; `latest` is refused), every 6 minutes; the names from the metadata API (`stations.json?type=waterlevels`) once a day. 239 gauges on 2026-11-30. Preliminary data | About 241 a day (no published quota; a ceiling of ours, 600 a day) | Mean sea level (NOAA CO-OPS) | Public domain; attribution requested |

Where a DMI gauge sends both parameters, they were equal at 178 of 183 times and 1 cm apart at the 5 others (2026-11-30): reading
`sea_reg` for a DMI gauge that sends nothing else is what that measure supports, not a statement of DMI. FMI's guidance gives its sea
level "referred to the theoretical mean water (= theoretical mean sea level) or N2000"; the N2000 one is the parameter named
`WLEVN2K_PT1S_INSTANT`, so `WATLEV` is read as the first. **Not verified**: a sentence of FMI that names `WATLEV`.

Kartverket's answer holds every permanent gauge in one request: its observations, and its tidal predictions against the same
reference. CO-OPS gives its predictions one gauge at a time (its Sensor Observation Service asked for the predictions of every gauge
at once answered "504 Gateway Time-out" on 2026-11-30), and a request per gauge every 6 minutes is not sober: the gauges of the
United States have no `predicted_m` here.

Each network added later adds its row, its collector, its credit, its line of `app/commercial.py` with the address of the licence
read, its row of `SOURCES.md`, its recorded answers in `tests/fixtures/<source>/` and its check in `tools/check_live_feeds.py`.

## Consequences

- One more route for a map (a layer of the site, or the card of Home Assistant): neither is changed here. The embedded frame and the
  Home Assistant integration do not read it.
- Every network adds a source to `/v1/health`. A network that fails shows as such, and the others keep answering.
- Not done here: France's gauges (REFMAR is read per gauge, for the correction only; listing them would be another lot), the gauges
  of Danish harbours and municipalities (their reference is not stated), DMI's own tide prediction (`tidewater`, a collection apart
  from the measures, not read), FMI's sea level forecast (a model, not a measure), the predictions of CO-OPS on the map (one
  request per gauge), Kartverket's forecast of the water level (a model) and the gauges of the Great Lakes (no mean sea level; not
  in the answer of CO-OPS asked for `MSL`).
- **Not for navigation, not for safety**: a gauge in a harbour or a fjord measures its own water, which can differ from the open sea.
