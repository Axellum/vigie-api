# 0081. Home Assistant: places picked on the card's map, kept by the integration, and the whole card shown for one of them

- Status: accepted
- Date: 2026-12-13
- Number: given by `scripts/prochain_adr.py` on 2026-12-13.
- Extends [ADR 0048](0048-home-assistant-card-map-page.md) (the Map page, the beaches kept in the integration's storage) and
  [ADR 0042](0042-home-assistant-weather-of-the-place-and-card.md) (the card's data come from the integration's commands).

## Context

The card shows one place: the one of its entry, which is the place of Home Assistant. The author wanted to pick a place on the
card's map, see its weather, and keep it under a name, for a house in the country or a fishing spot, then find it again from the
map and from the head of the card. The Map page already reads the weather of the towns of a view, cell by cell, through the
integration (`vigie/card/towns`), and keeps the beaches starred for every screen of the house (`.storage/vigie.favorites`).

Three questions had to be answered: where the places are kept, how much of the card a place gets, and what it costs the
instance.

## Decision

1. **The gesture.** A double click, a long press (550 ms without moving more than 10 px) or a right click on the map picks a
   point: a pin, and a sheet with the weather of that point. MapLibre's zoom on a double click is turned off on this map (the
   buttons, the wheel and two fingers still zoom). The weather of the sheet is read like a town's, for the cell of the point
   (`vigie/card/towns`, the API's 0.05° grid): no new request to the instance, and the same pace.
2. **Kept by the integration, for the entry.** A place is `{id, name, lat, lon, icon}`, written to `.storage/vigie.saved_places`
   (20 at most; a name of 1 to 40 characters; a position rounded to 4 decimals; an icon of six). Commands: `vigie/card/saved_places`,
   `vigie/card/saved_places/set` (the whole list, checked: a list that breaks a rule is refused, nothing is cut or guessed) and
   `vigie/card/saved_places/subscribe`, so that a place kept on a phone shows on the tablet at once. They need neither the rights of
   an administrator nor a dashboard saved again, as the beaches kept. Removing the entry removes its places. A place read back
   from storage that breaks a rule is dropped, an unknown icon is read as the default pin.
3. **The whole card for a place, on demand.** Once a place is kept, the name of the place in the head of the card becomes a menu:
   the place of Home Assistant, the places kept, and a way to the map to add one. Chosen, a place gets the card's home page, its
   details, its warnings and its normals, through `vigie/card/data_at` (`lat`, `lon`): the integration reads, through the same
   instance, the weather of the point (`/v1/point`), its tide, its normals and the warnings of that point (`/v1/vigilances`), each
   kept as the place of Home Assistant's are (the warnings 5 minutes), for 8 points at most (the oldest forgotten first). The Sea
   and Place pages stay those of the place of Home Assistant and are hidden meanwhile. The card goes back to the place of Home
   Assistant after a minute left alone, as it goes back to its first page.
4. **Not read for a place.** The wind measured at a station, the forest fires, the pollen, the soil, the recent climate, the
   sargassum, the eclipse, the earthquakes, the spot and the activities are not read for a place: they are `null` in the answer of
   `vigie/card/data_at`, and the card shows nothing in their stead (rule 1 of `AGENTS.md`). A point the instance cannot read
   answers `unavailable`, and the card says so with a way back.

## Consequences

- A place costs the instance nothing until a card shows it, then the four reads of a place at the pace of the place of Home
  Assistant; eight places shown in turn are eight such sets at most.
- The website and the apps do not have these places: they are the integration's, as the beaches kept. Sharing them with the
  apps would be another decision.
- The weather entity and the sensors of the entry stay those of the place of Home Assistant: a place picked on the map is only
  shown by the card.
