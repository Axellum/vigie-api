# 0064. The lightning seen by Meteosat, read from the DWD, in shadow first

- Status: accepted. Points 1, 2 and 4 amended by [ADR 0137](0137-the-lightning-of-the-last-hour-for-the-map.md): the flashes can be served, off by default;
  the source is then in the public lists, and the places given are moved
- Date: 2026-12-23
- Relates to: [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md), [ADR 0055](0055-lightning-forecast-from-arome.md), [ADR 0113](0113-learned-rain-in-shadow.md)

## Context

Vigie shows the lightning a model forecasts (ADR 0055), and none that was observed. The Lightning Imager of Meteosat (MTG-I1) sees it over all of
Europe. The files of EUMETSAT are free, but need an account whose key this project does not have yet. On 2026-12-23 two public services of the
same instrument were found to answer without an account:

- the **DWD's GeoServer** (`maps.dwd.de`), a layer of the flashes with their time and place, about a minute after them, under CC BY 4.0;
- **EUMETView** (`view.eumetsat.int`), an image every 5 minutes, about 15 minutes after them.

What was measured that day, on the storms of the evening of 2026-12-19 in the box of the collector:

- of 551 flashes of the DWD, 549 are where the image of EUMETView of the same five minutes shows lightning (0.8 % of places drawn at random are);
- the other way round, each of the 98 storms of more than 15 squares of 0.05 degree in 24 images of EUMETView holds at least one flash of the DWD.
  Of the 6 smaller ones, 4 have none, all at the edge of the box.

The licence was read on both sides: the DWD's notice (CC BY 4.0 with a source note), and the Data Policy of EUMETSAT as amended on 2025-11-25
([PDF](https://www-cdn.eumetsat.int/files/2026-01/45173%20-%20Data_Policy.pdf)), which grants every derived product of the Lightning Imager under
CC BY 4.0, "regardless of when and how" it is made available, redistribution included, with an attribution. The raw data of the instrument, which it
puts under licence and fee when less than an hour old, are not what is read here.

## Decision

1. The flashes over France and around (40 to 53 N, 8 W to 12 E) are read from the DWD every five minutes and **stored, served by no route**: how
   often this server fails, and how late it is, must be known over days before anything relies on it.
2. It is **off unless the owner turns it on** (`VIGIE_LIGHTNING_SHADOW=1`), and counted in the metrics only, not in the public lists of the sources.
3. A read with no flash is written as such; a read that failed has no file. The time of the newest image goes with each read. "No lightning" will
   only be said of a layer that was read and that moves.
4. A time and a place are the ones of the layer: the middle of the frame of the flash, and half its diagonal. It is not a strike at a point, and
   will not be shown as one.
5. The files are kept 30 days, next to the database.

## Consequences

- Two requests every five minutes to the DWD, at most 1,500 a day.
- The fields of the layer are not documented: their meaning was read in the answers. A row that no longer fits is refused, and the source fails
  rather than moving a storm.
- When it is shown: the flashes of the last hour on the map, and the distance and the direction of the nearest from a place, with their age.

## Measured since (2026-12-27)

"About a minute" is the age of the newest image when it is asked for. Read every five minutes, what this API holds is older. Over the 810 reads stored between
2026-12-23 and 26, at any moment: 3.8 minutes half of the time, less than 7.6 minutes 95 % of the time, less than 11.8 minutes 99 % of the time, 19.1 minutes at worst. Ten gaps of more
than 12 minutes between two reads, the longest of 18. The reads took 9 seconds half of the time, less than 37 seconds 95 % of the time, 95 seconds at most. Only 13
flashes in these days: a day of big storms has not been seen yet.

The 15 minutes of EUMETView are not the delay of this source: EUMETView is not read for the lightning.

## Not chosen

- **EUMETView as the source**: an image to read back, and later. It stays the one to turn to if the DWD's server proves too fragile.
- **The files of EUMETSAT**: ten minutes of flashes a file, published less than a minute after its end, so a flash is up to eleven minutes old. Better
  for the past (since July 2024), not for now.
