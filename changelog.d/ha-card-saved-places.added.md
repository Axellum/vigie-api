- **Home Assistant card, places picked on the map** ([ADR 0081](docs/decisions/0081-places-kept-from-the-card-map.md)): a
  double click, a long press or a right click on the Map page shows the weather of that point; it can be kept under a name and
  an icon (a house in the country, a fishing spot) for every screen of the house (`.storage/vigie.saved_places`, 20 at most).
  The places kept show as named pins and in the list of the map's "Places" button, and the name of the place in the head of
  the card becomes a menu that shows the whole card (home, details, warnings, normals) for one of them, through
  `vigie/card/data_at`, until the place of Home Assistant is chosen again or the card is left alone a minute.
