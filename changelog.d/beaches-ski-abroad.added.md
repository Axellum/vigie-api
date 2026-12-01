- **Beaches and ski areas outside France**: `GET /v1/beaches` and `GET /v1/ski/areas` list those of Belgium, Luxembourg, Switzerland, Austria, Italy, Spain, Andorra, Germany and Portugal too, from OpenStreetMap alone, with the heights of the lift stations from the Copernicus DEM GLO-90; each beach and area
  says its `country` (ADR 0067). The surf spots of these countries are not served:
  the surf verdicts wait for a swell whose commercial use is allowed. `GET /v1/ski/snowfall` gives the fresh snow of these ski areas too.
