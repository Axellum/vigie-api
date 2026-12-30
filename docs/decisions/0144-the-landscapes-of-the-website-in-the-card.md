# 0144. The landscapes of the website in the card

- Status: proposed (the licence of the folder is to be confirmed by the author before it is merged)
- Date: 2026-12-30
- Relates to: [ADR 0048](0048-home-assistant-card-map-page.md), [ADR 0084](0084-home-assistant-card-surf-and-beach-pages.md)

## Context

The website draws the beach or the mountain of the page, at the hour chosen: the real outlines of a few places, made up ones elsewhere, under
the sky, the waves and the snow of the forecast. The card had a small painted scene of its own on its Sea page, the same for every beach, and
none on its Mountain page.

## Decision

- **One source.** The drawings stay in vigie-web (`src/lib/scene/`). `tools/build_card_landscapes.mjs` builds them, through a thin layer that
  turns an answer of the API into what the scene asks (`tools/card_landscapes/`), into `custom_components/vigie/frontend/landscapes/`, with the
  commit they come from. Nothing in that folder is written by hand but its README and its licence. `card-landscapes.yml` builds them again on
  a pull request that touches them, and compares them each week with the website.
- **Beside the card, as MapLibre**: `/local/vigie/landscapes/` or `/vigie/landscapes/`, at an address that carries their content. Nothing is
  asked before a Sea or Mountain page is shown, then the script of its kind and the land of that place: 65 to 140 KB of scripts (26 to
  55 KB once compressed) and 60 KB of land at most. No other site is asked.
- **Which place.** A beach is found by its bathing site; the made-up one is chosen by its name and its latitude. A mountain is the ski area the station
  stands in (`landscape_area` of `vigie/card/mountain`): it no longer needs one of its altitudes to be missing. The place nobody drew has a
  landscape made up, called an "illustration" in its corner. A station outside France keeps its heading alone: the website has no mountain there.
- **Nothing made up in the weather.** Without the height of the waves, the depth of the snow or the sky of the hour, the page says it is not
  known, in two or three words; without a sky there is no drawing.
- **Few words.** The name, the sea and its waves, the air and the water; the name, the altitudes and what falls. The wind, the gusts and the
  rain left the drawing: they are in the table under it. The feels-like is no longer on the Sea page (it is on Home and Day).
- **A slow screen.** Nothing is drawn off the screen or in a hidden tab. A still image takes the place of the moving one with
  `prefers-reduced-motion`, with `animations: none`, and when the screen twice in a row gives less than 20 frames a second (then until the page is
  loaded again). It still follows the hour chosen.

Measured on 2026-12-30 in Chrome on a desktop, at 480 px and two pixels a point, with the processor slowed down: 60 frames a second for the
page at 8 times slower, 30 (beach) and 48 (mountain) at 16 times. The first image comes in 0.1 to 0.2 s, 0.6 s at 8 times slower, 2.2 s at 16.
A page held at 13 frames a second went to the still image within 8 s.

## Licences

The integration is MIT, the website AGPL 3.0. The folder `landscapes/` keeps the licence of the website, with its text, and says so; the rest of
the integration stays MIT. The card loads it as a separate module and works without it. Whoever copies the card alone keeps the MIT terms;
whoever redistributes the folder keeps the AGPL. The alternative, the engine under both licences, cannot be taken back once published.

The land comes from the IGN (Licence Ouverte 2.0) and NASA's SRTM; the ski runs of La Clusaz from OpenStreetMap (ODbL 1.0: credited on the
drawing itself, and that file shared alike). Each source is credited at the foot of the page that draws it.

## Consequences

- The integration grows by 0.7 MB, and as much in `www/vigie`.
- A change of the drawings on the website reaches the card only when they are built again: the weekly run turns red until then.
- The snow is read from the foot to the top of the area. Where a village is drawn lower (Gavarnie, Le Mont-Dore), it has none even when there
  is some at the foot: how far down it goes is not known.
- Of the beaches the website draws, the card can show those near a surf spot of the instance: its Sea page lists spots, not bathing sites.
