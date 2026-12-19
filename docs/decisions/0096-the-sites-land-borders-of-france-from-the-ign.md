# 0096. The site's land borders of France and French Guiana are the IGN's

- Status: accepted. Implemented in vigie-web ([Axellum/vigie-web#352](https://github.com/Axellum/vigie-web/pull/352): `scripts/build-countries.mjs`,
  `src/lib/data/borders.json`); the API is not changed.
- Date: 2026-12-19

## Context

The site tells which country a place is in, and whether it is within 2 km of a territory of VigiEau (the rule of
[ADR 0092](0092-the-place-of-a-grid-cell-picks-its-own-region.md), point 4), offline, on `borders.json`: the API's
`countries.geojson.gz` (Natural Earth `ne_10m_admin_0_countries`) simplified to about 5 km. Measured on 2026-12-19 against the
IGN's departments (ADMIN EXPRESS COG, the full edition), Natural Earth's land borders of France are 0.9 km off in the middle,
2.1 km at the 90th percentile and up to 4.3 km. With the simplification:

- 14 towns of France of the API's list (`app/data/towns.json.gz`) were in the country next door: Tourcoing, Wattrelos, Halluin,
  Lys-lez-Lannoy, Comines, Neuville-en-Ferrain (Belgium), Sarreguemines, Creutzwald, Stiring-Wendel (Germany), Ferney-Voltaire,
  Divonne-les-Bains (Switzerland), Villerupt (Luxembourg), Menton (Italy), and Irun, which is in Spain (the list's error);
- of 13 places of France along the border (the catalogue's and the search's, counted on 2026-12-18 for the 2 km), 8 got the
  drought; of 116 places abroad near it, 18, where the IGN puts 48 of them within 2 km of France;
- Monaco had no polygon (Natural Earth's, a few points partly west of Monaco, did not survive the simplification), so the town of
  Monaco was in France; Llívia was in France.

## Decision

1. **The land borders of France and of French Guiana are drawn from the IGN's departments**: ADMIN EXPRESS COG CARTO, the 23
   departments along a land border, read from the Géoplateforme's WFS (`data.geopf.fr`, no key), **Licence Ouverte 2.0**
   (Etalab). The CARTO edition is the full one generalised: 0 m off in the middle, 68 m at most, for a file of 4 MB instead of
   16 MB. The file of 2026-12-19 is the one used; the build script prints the address of the request when it is missing.
2. **Only the land borders, coast to coast.** The outline of those departments (their shared edges taken out) gives four lines,
   each between two points where it meets the sea (read against the coastline of the BD TOPO): Belgium to Italy, Monaco, Spain
   and Andorra, Suriname and Brazil. Each is simplified to 0.001 degree (about 100 m; 0.002 along the rivers of French Guiana,
   which wind a lot with few places on them) and is the same line, in the same order, in France's polygon and its neighbour's.
   Llívia is a hole of France and a part of Spain, on the IGN's outline. The coasts and every other border stay Natural Earth's at
   5 km, and the boxes of the countries (`countries.json`) do not change.
3. **The 2 km rule does not change**: it is measured from these borders.

## Consequences

- On the same places: 13 of the 14 towns of France are in France, Monaco in Monaco, Irun stays in Spain; the 2 km hold for 13 of the
  13 places of France and for 48 of the 116 abroad, each as the IGN says. Among the 37,201 places of the site's search around France and
  French Guiana, 126 change country: 125 to the country GeoNames gives them, and Hirschthal (Germany), whose point in GeoNames the
  IGN puts in France.
- `borders.json` weighs 216 KB in Brotli instead of 200 (+17 KB). It is loaded with the first place followed or the first card of a
  town, not when the home page opens; the world borders of the home page (built from it) do not grow. Half the tolerance (50 m) gave the
  same answers for every place measured for 8 KB more.
- The API is not changed: its `countries.geojson.gz` keeps Natural Earth's borders (this decision measured the site's answers, not
  the API's). The department of a point (NUTS3 shapes, `department_of_point`) is wrong for 26 of the
  1,047 towns of France, almost all on a border between two departments inside France: not a land border, left for its own decision.
- Saint-Martin's land border with Sint Maarten stays Natural Earth's.
- A new edition of the IGN's departments is a rebuild of the site's two files (`scripts/build-countries.mjs`, then
  `scripts/build-world-borders.mjs`).

## Alternatives

- **Natural Earth simplified less**: its line itself is off, by up to 4 km; keeping more of its points keeps the error.
- **OpenStreetMap's boundaries**: ODbL, whose share-alike reaches a database built from them; the IGN's line is the official one,
  under a licence that asks only for the credit.
- **The same change in the API's `countries.geojson.gz`**: left out; the API's error measured here, the department of a point, is on
  borders inside France.
