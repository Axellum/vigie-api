- **Home Assistant card, the stations of the Mountain page are the same on every screen**: they belong to the entry, like the
  beaches and the places kept (`vigie/card/stations`, `/set`, `/subscribe`; `.storage/vigie.stations`), instead of the
  configuration of each card. Nothing changes until the stations are changed once in a card's editor: that writes the list for
  the entry, which then comes before the `stations` of every card's configuration; these stay there as a fallback.
