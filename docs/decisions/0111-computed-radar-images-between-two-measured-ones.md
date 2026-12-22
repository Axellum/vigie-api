# 0111. Computed radar images between two measured ones, for an animation

- Status: accepted
- Date: 2026-12-22
- Relates to: [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md), [ADR 0068](0068-radar-outside-france.md), [ADR 0088](0088-one-merged-radar-mosaic-over-europe.md)

## Context

A radar image comes every 5 minutes (6 in North America). Played one after the other, the showers jump. The owner asked for a
smooth animation, one image a minute.

ADR 0001 says that no data is ever fabricated. An image between two measures is a calculation, as an interpolated hour is: it can be
shown only if nobody can take it for a measure.

## Decision

1. The gateway (vigie-meteo) finds the motion of the showers between two images that follow each other, both ways, and draws the images
   in between by moving the rain of both along it. Where it finds no motion, this is a plain cross-fade.
2. `frames` keeps the measured images only. `computed` (`step_seconds`, `max_gap_seconds`, `tile_url_template`, `note`) says how to ask
   for the others. It is `null` with a gateway that has none.
3. The tiles have their own address and carry `X-Radar-Computed: 1`. `rain_nowcast`, the point and every rain rate never read them.
4. Nothing is computed beyond the newest image, between images more than 15 minutes apart, or from a provisional `europe` image.
5. A client that shows one says that it is computed.
6. Their tiles have a ceiling of their own (`RADAR_COMPUTED_QUOTA`, 1,500 a minute held to 90 %), apart from the 3,000 of the measured tiles
   and of the list of the images. Used up, a computed tile is a 503 and the animation skips its image. (Added the same day, before any
   gateway computed images in production: a review showed that with one ceiling for both, the computed tiles used up the one the
   measured tiles and the measured rain of a point need, for about a minute.)

## Measured

On 2026-12-22, on one morning only (9 OPERA images, 7 from ECCC), images were hidden, computed, and compared with the real ones (share of
the area at 0.5 mm/h and more found in both, 1 is perfect):

| | Hidden between images | Moved | Plain cross-fade |
|---|---|---|---|
| Europe | 10 min apart | 0.79 | 0.75 |
| Europe | 15 min apart | 0.78 | 0.71 |
| North America | 12 min apart | 0.58 | 0.52 |
| North America | 18 min apart | 0.54 | 0.49 |

Few images: an order of magnitude. A small neural network trained on MeteoNet (north-west France) did about the same as the motion
(0.875 against 0.873 at 10 minutes), so none is used.

## Consequences

- A shower born or gone between two images fades in or out: when it happened is not known.
- An animation asks for about five times more tiles. This API does not keep computed tiles in memory; the gateway keeps them on disk
  until their second image goes.
- The Home Assistant integration and the embedded frame do not use them: nothing changes there.
