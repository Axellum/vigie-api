- **Home Assistant card, Map page**: the background draws the low zooms from the instance website's own copy of the base map
  (the whole world up to zoom 5, France and its overseas departments up to 8; vigie-web `docs/basemap.md`), a few times
  lighter than OpenFreeMap's, and OpenFreeMap's tiles for the others. The integration gives the card the website's style
  (`vigie/card/basemap`, kept an hour); an instance without that copy keeps OpenFreeMap's style, as before.
