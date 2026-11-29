# 0058. The pollen index of the French communes and the moisture of the soil

- Status: accepted. Adds `GET /v1/pollen-index` and `GET /v1/soil-moisture`, and two items of the "In season" block of the Home Assistant card
  ([ADR 0042](0042-home-assistant-weather-of-the-place-and-card.md)). The CAMS pollens of `/v1/pollens` and the drought restrictions of VigiEau
  are unchanged.
- Date: 2026-11-29

## Context

Vigie already serves pollens: the six taxa of the CAMS European forecast through Open-Meteo (`/v1/pollens`, 11 km, grains/m³), which the card
turns into "In season" items. Two public French sources answer questions it did not, both without a key (read on 2026-11-29):

- **The pollen index of Atmo France and the regional air quality associations (AASQA)**, the official index of the French communes: six
  levels (1 very low to 6 extremely high) per taxon (alder, birch, olive, grass, mugwort, ragweed) and their maximum, with health thresholds
  the CAMS concentrations do not have, for today, tomorrow and, for some associations, the day after. Atmo Data's open WFS
  (`data.atmo-france.org/geoserver/ind_pol/ows`, layer `ind_pol:ind_national_pol`; GetCapabilities: no fees, no access constraints) gives the
  whole country without the shapes in about 4 s (75,332 rows for 34,806 communes, about 1 MB compressed); a query per point takes about
  20 s. Metropolitan France and Corsica only; no past day is kept. Licence ODbL with the line "Source des données : Atmo France/AASQA"
  (terms of use, version of 2025-04-02). The admin API (`admindata.atmo-france.org`) needs an account and is not used.
- **The moisture of the soil of Météo-France's SIM2 chain** (Safran-Isba-Modcou), "Données changement climatique - SIM quotidienne": one
  gzipped CSV of the last 60 days for the 9,892 cells of 8 km of metropolitan France (about 20 MB, rewritten once a day with the day before,
  with an `ETag`), Licence Ouverte 2.0. Its `SSWI_10J` is Météo-France's own standardized index of the soil over 10 days against 1991-2020:
  Vigie computes no climatology. Météo-France's note on its indices (2026-11-05) gives the classes (±0.84, ±1.28, ±1.75: as dry or as wet as
  one year in 5, 10 and 25) and warns that a standardized index is not averaged over an area.

On 2026-11-29, out of season, every pollen level of the country was 1; the soil of Biarritz was "very dry" (−1.32) and that of Chamonix
"extremely wet" (+1.89).

Owner's choices (2026-11-29): sketch A of three (two items of the "In season" block, each with its scale), and the CAMS pollens kept outside
France and the overseas departments, where Atmo gives nothing.

## Decision

1. **The pollen index is read for the whole country**, one request an hour (`date_ech >= today`, the columns without the shapes), parsed
   once and kept in memory. A level out of 1 to 6, a negative concentration, a missing column or an exception report of the WFS makes the
   read fail; the answer is then `unavailable`, never a level made up.
2. **The commune of a position** is the nearest commune centre of its department (the bundled NUTS3 shapes, as for the forest fire danger;
   the centres of the bundled CatNat table, 34,738 of Atmo's 34,806 codes) among those the file has. It is the nearest centre, not the
   commune whose border holds the point; its distance is given. Outside metropolitan France and Corsica nothing is asked: `outside_coverage`.
3. **The days** are those of the file from today, the day of Paris, at most three. The labels of the levels are Vigie's English words for
   Atmo's six levels (`derived`).
4. **The soil** is the newest day of the cell of SIM2 nearest the position, within 8 km, one cell, never a mean. The centres of the cells
   are Météo-France's table of the grid (`coordonnees_grille_safran_lambert-2-etendu.csv`), bundled as
   `app/data/meteofrance-sim2-grid.json.gz` by `tools/build_sim2_grid.py`. The class is Météo-France's table, applied by Vigie (`derived`).
   The 60 days are given as a series. The file is asked every 3 hours with `If-None-Match` (a 304 keeps what was read), parsed in a thread.
5. **Credits and use**: the Atmo line is given word for word in the attribution of every answer. The ODbL asks the share-alike of a
   derived database: the answers of `/v1/pollen-index` are under the ODbL too. The commercial use of the pollen index is **not verified**:
   the terms say nothing of it and forbid building "a documentary database" from the files or rebuilding them. Vigie keeps the answer of
   the hour only, no history. The soil moisture is allowed (Licence Ouverte 2.0).
6. **The Home Assistant integration** asks both routes when the weather of the place is on, every hour for the pollens and every 3 hours
   for the soil, and keeps them on disk like the forest fire danger; an instance older than the routes answers 404 and nothing changes on
   the card. The card shows the Atmo index instead of the CAMS pollens when it is available and its top level is 2 or more, with a scale of
   six, the level of each day and the taxa above "low"; the soil only when it is not "around normal", with a scale of seven and the
   return period of its class.

## Consequences

- In France the card says the official level of the commune ("Pollens · High"), not a concentration without a threshold; elsewhere it
  keeps the CAMS forecast.
- A drought shows on the card before the restrictions of VigiEau, and a wet soil too.
- The pollen item stays hidden out of season (every level at 1), and the soil item when the soil is around normal: most days the block does
  not change.
- Not measured, so not claimed: how close the modelled pollen index is to the counts of the RNSA; the soil of a garden (a model of an 8 km
  cell). Atmo's terms against "rebuilding" the files were read as forbidding a copy of the database, not the answer of one place:
  to clear with Atmo France before any commercial use.
- To reopen: the pollen index of the overseas departments if an association publishes one; the SPI (rain) or the SWI of other depths of
  the same file.
