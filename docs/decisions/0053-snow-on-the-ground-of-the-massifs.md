# 0053. The snow on the ground of the French massifs, from Météo-France's snow model and snow stations

- Status: accepted. Adds `GET /v1/snow/depth` and a block of the Mountain page of the Home Assistant card
  ([ADR 0042](0042-home-assistant-weather-of-the-place-and-card.md)). The weather at the top and at the base of a station, and its avalanche bulletin,
  are unchanged.
- Date: 2026-11-29
- Amended 2027-01-01 (decision 2): the slopes of the model are kept too, and given when asked with `by_aspect=true`. See "Amendment" at the
  end.

## Context

The Mountain page of the card told what will fall (freezing level, fresh snow to come) and the avalanche danger, but not **how much snow
is already on the ground**, the first question of a skier. Two open files of Météo-France on data.gouv.fr answer it, both under the
Licence Ouverte 2.0, without a key (read on 2026-11-29):

- **Données de Modèle de Simulation Nivologique**: one gzipped CSV a year, one row a day per massif (59), per altitude (every 300 m from 0
  to 4,800 m), per aspect (8 and flat) and per slope (0, 20 and 40 degrees), with the total depth (`neigetot`, cm). Rewritten every day at
  about 03:35 UTC with the day before; 11 MB for 2026 on 2026-11-29, its newest day 2026-11-28.
- **Archive réseau nivo-météorologique**: the observations of the mountain stations run with partners for the watch of the snowpack,
  one gzipped CSV a year, rewritten every day at about 06:30 UTC (330 KB). The depth on the ground (`ht_neige`) and the fresh snow
  (`ssfrai`) are in metres. 109 stations in 2026; 29 measured in November, 12 on the 27th and 28th (the network grows in December).

SkiRadar (`api.skiradar.fr`, listed on meteo.data.gouv.fr) was read the same day: its daily bulletin had 14 stations of 315, dated
mid-October, and its depth "observed" is a climatology of the nearest station (mean skiable days), not today's snow. It is not used here.

Owner's choice (2026-11-29, sketch B of four): one bar per altitude from the base to the top, and the measured depth of the nearest station
as a point at its altitude.

## Decision

1. **The massif is found offline** with the shapes of the avalanche bulletins (`meteofrance-bra-massifs.geojson.gz`, 35 massifs). The
   numbers of the model are those of the bulletins: checked on 2026-11-29 against the 91 measures of the snow stations of 15 to 28
   November, each matched to its massif by these shapes and compared to the model's depth near its altitude (correlation
   0.9). The 24 massifs of the model without a shape (the Vosges, the Jura, the Massif central, the Spanish and
   Andorran Pyrenees) cannot be placed: a position there is `outside_coverage`, nothing is estimated.
2. **Flat ground only** (`exposition` -1, `pente` 0), the newest day of the file. The answer gives the top, every level of the model
   strictly between, and the base, from the top down. A base or a top between two levels is interpolated in a straight line and marked
   `interpolated` (named in `derived`); one outside the model's levels, or next to a missing level, is left out, never extended. A depth
   the model left empty is unknown, not zero.
3. **The station** is the nearest one within 15 km that measured in the last 36 hours, at an altitude between the base and the top with
   300 m of margin. Its depth, fresh snow and time are Météo-France's; its distance is Vigie's. The model and a station can differ a lot
   (La Flégère, 1,850 m, on 2026-11-28: 145 cm measured, 68 and 102 cm in the model at 1,800 and 2,100 m; a station of a ski area may
   stand on a groomed or snowmade piste): both are given side by side, neither corrects the other.
4. **Two collectors read the yearly files directly from Météo-France's storage** (`meteofrance.s3.sbg.io.cloud.ovh.net`, the address
   data.gouv.fr gives), conditionally (`If-None-Match`): the model every 3 hours, the stations every hour, a 304 when nothing changed. The
   file of a new year does not exist in its first hours (the 2027 file answered 404 on 2026-11-29): the file of the year before is read
   then. The model file is parsed in a thread. They are asked only when a client asks
   `GET /v1/snow/depth`; no quota is published, the calls are counted.
5. **The Home Assistant integration** asks `/v1/snow/depth` for a station with the base asked, or the altitude of the model's cell the base
   was read at; without either, it does not ask. It keeps the answer 10 minutes like the rest of the station. The card draws the block
   between the tiles and the avalanche bulletin; an instance older than the route answers 404 and the block is not drawn.

## Consequences

- A skier sees the snow from the base to the top of the station they chose, and a measure when a station of the network is near.
- The block is empty outside the 35 massifs, and in the first days of a year if Météo-France's new file is late and the old one ends.
- Not measured, so not claimed: how close the model is to the snow on the pistes; the stations' terms beyond the Licence Ouverte of the
  dataset (the data comes from partners of Météo-France: the page of the dataset was read, not each partner's).
- To reopen: shapes for the other massifs of the model (the Vosges, the Jura, the Massif central), or a slope and an aspect asked by the
  client (done on 2027-01-01, see the amendment).

## Amendment of 2027-01-01: the slopes, by aspect

The page of the ski runs of the Android app is to show the snow along a run, and flat ground hides what a skier sees first: a north face and
a south face of the same altitude do not hold the same snow. The model gives both, in the file already read.

- The collector keeps, for the newest day, the depth on slopes of 20 and 40 degrees facing each of the eight aspects. Slopes of another day
  than the flat ground are left out. A slope whose depth is empty or impossible is unknown (`null`), one whose massif or altitude cannot be
  read is left out, and neither ever costs the flat ground. The aspect is a compass bearing ("en rose de 360, valeur -1 pour le plat", the
  description of the fields on the page of the dataset, read on 2027-01-01): 0 is the north, 90 the east.
- `GET /v1/snow/depth?by_aspect=true` adds `by_aspect`: the model's own levels from the one at or above the top to the one at or below the base.
  Fewer levels are given where the model of the massif stops lower or starts higher. Nothing is interpolated there; a client that draws a
  run works out the altitudes and the slopes between, and says it is an estimate.
- Without the parameter the answer keeps its content, with `by_aspect` null.
- The rows of the yearly file are read as lists rather than dictionaries: with the slopes, the whole year 2026 is parsed in about half the time
  the flat ground alone took (measured on 2027-01-01 on a desktop computer), with the same depths.
- Still not claimed: the snow of a piste. The model knows neither the grooming nor the snowmaking.
