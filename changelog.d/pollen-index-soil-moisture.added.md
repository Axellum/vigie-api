- **The pollen index of the French communes and the moisture of the soil** (ADR 0058): `GET /v1/pollen-index` gives, for a position in
  metropolitan France or Corsica, the official pollen index of the nearest commune of its department (Atmo France and the regional air
  quality associations, six levels per taxon, today and the next days, ODbL), and `GET /v1/soil-moisture` the moisture of the soil of the
  nearest 8 km cell of Météo-France's SIM2 chain, with its standardized index over 10 days against 1991-2020 and Météo-France's class (from
  "extremely dry" to "extremely wet"), Licence Ouverte 2.0. The "In season" block of the Home Assistant card shows the pollen index in
  France instead of the CAMS pollens (kept elsewhere) and the soil when it is drier or wetter than usual.
