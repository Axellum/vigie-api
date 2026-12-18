# 0088. One merged radar mosaic over Europe: Météo-France's where it measures well, OPERA's elsewhere

- Status: accepted
- Date: 2026-12-18
- Number: given by `scripts/prochain_adr.py` and reserved in the project's state file on 2026-12-18.
- Supersedes point 4 of [ADR 0068](0068-radar-outside-france.md) (one mosaic per view, no fusion of pixels); the rest of 0068 stands.

## Context

[ADR 0068](0068-radar-outside-france.md) showed one mosaic at a time on the map: Météo-France's as soon as the centre of the view was in the
France box, OPERA's otherwise, and it set the fusion of the two aside. On 2026-12-18 a video of the website over Italy showed what that costs:

- the choice is made on the centre of the view, so panning across the east edge of the France box (9.8° E, at every zoom) swapped the whole
  picture between two products. Under 9.8° E the Italian side had **no radar at all** (OPERA was left out so that two mosaics are never drawn
  over each other); beyond it OPERA replaced the French mosaic over France too;
- the two products show the same showers with different extents and intensities. On the same instant (2026-12-18, 07:25 UTC, 1.38 million
  points common to both) OPERA's maximum-of-the-column reflectivity wets 20.6 % of the points against 16.8 % for Météo-France's rain rate,
  and sits **1.02 classes** higher where both rain (the same class in 80.5 % of the points);
- near the edge of what the French mosaic measures (distance to the edge of its coverage, taken as the share of covered points in the 61 km
  around), it under-detects: in the last ~30 km it wets 2 to 8 % of the points where OPERA, lowered by one class, wets 12 to 16 %; further
  in the two agree (20.2 % against 19.1 %, intersection over union of the wet areas 0.68). The cell cut in a straight line at the east edge of
  the French mosaic in the video is this edge.

ADR 0068 gave three reasons against a fusion. They are answered one by one below.

## Decision

1. **The gateway serves one `europe` mosaic that is a fusion** (vigie-meteo#48), built from the images it already keeps (nothing more is
   downloaded):
   - Météo-France's rain-rate mosaic (500 m) where it measures, from ~25 km inside the edge of its coverage (the coverage mask is written with each
     image: its `nodata` pixels);
   - OPERA elsewhere, lowered by one class (the class 1 goes dry): that is the fixed offset measured above, kept fixed so the picture does not
     flicker from one image to the next (a per-image matching of the distributions gave almost the same offset);
   - a blend of the two over ~10 km at the junction.
2. **This API relays it unchanged** (same `source_model`, same path, same box). It credits both sources for `europe`: the credit of OPERA and
   Météo-France's.
3. **The website draws one Europe layer** instead of choosing between France and Europe from the centre of the view; the areas that are not in
   Europe's box (the overseas areas, North America) keep the choice by the centre. The PIAF frames of the next hour, which the website loaded
   only when the primary area was `france`, are still loaded for a view in France.

### The three reasons of ADR 0068

- *Over France the Météo-France mosaic is finer and is the rain at the ground:* it is still what is drawn there, at 500 m. OPERA only fills in where it does not measure well.
- *Two layers of colour on each other:* there is one tile, one source per point, and a blend only over the junction.
- *Two images at different times:* an Europe image is announced only when the French mosaic of the same date (within 150 s) is there, or after
  10 minutes without it. Météo-France comes ~2 minutes after its end, OPERA ~4: no wait is seen in practice (the French image is there first).

## Consequences

- The offset (one class) and the blend come from one weather situation (a December front): **to be checked on a summer thunderstorm**.
- The source of a point can differ from the product's own: the tile is a mix. `source_model` stays OPERA's because this API checks it
  (a gateway that answers another model is refused); the attribution carries both credits.
- `rain_nowcast.radar_tile_url_template` is unchanged: France's mosaic in France, Europe's elsewhere in its box. Pointing it at the merged
  mosaic would be a separate decision.
- Without the French mosaic read by the gateway, or until its first coverage mask is written, `europe` is OPERA alone, as before.

## Checked
- The gateway (vigie-meteo#48) served the merged tiles on 2026-12-18 (07:47 UTC onward): the three tiles at the east edge of the French mosaic show the French cells complete and the Italian ones, without a seam. Prerendering zoom 3 to 7 of Europe takes 6.7 s against 4.5 s for OPERA alone on a development PC.
- Not measured here: a summer thunderstorm; the effect on a visitor's screen after the website change.
