# 0114. The terrain and the air above in the learned rain, in shadow beside the first calculation

- Status: accepted
- Date: 2026-12-23
- Relates to: [ADR 0113](0113-learned-rain-in-shadow.md), [ADR 0106](0106-terrain-horizon-profile-and-dem-licences.md), [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md)

## Context

The learned rain of ADR 0113 knows the radar, the air at the ground and the neighbouring gauges. It does not know that a place is behind a
mountain, that the wind at 3,000 m blows the showers another way, or that the clouds are breaking up. The owner asked whether these help.

They were tried on 207 days of 2021 to 2024, with rules written first: the same trees learned with and without them, scored on days and at gauges they
had never seen. Rain found in 65 % of the cases by both, the false alarms go from 8.3 to 7.9 % (now), 11.1 to 10.4 % (0-30 minutes), 23.2 to 22.0 %
(30-60) and 33.9 to 31.7 % (60-90): little at first, more as the radar says less.

## Decision

1. A **second calculation**, told of the terrain, the wind, the humidity and the clouds, runs beside the first one and is written in the same files, under
   its own name (`chances_aloft`). The first one does not change: the two are compared on the same images. Served to nobody, as in ADR 0113.
2. It is **off unless the owner turns it on** (`VIGIE_RAIN_ALOFT_SHADOW=1`), and does nothing without the first one.
3. The air above comes from **NOAA's GFS**, read on AWS: the archive the trees were learned on is the feed they are given now, hour for hour and field for
   field. The run is one started at least four hours and a half before the image, in the learning too: the scores do not count on a forecast that was not
   out yet.
4. The terrain is a file of this repository, made from the **Copernicus DEM GLO-90**. Terrarium tiles, which the first trial used, are excluded here
   (ADR 0106); the trial was scored again with the new file, with the same result.
5. What is missing stays missing: without its hour of GFS, an image has the first calculation alone.

## Consequences

- 28 hours of forecast a day are read, about 300 MB, one field at a time.
- The terrain takes 23 MB of memory once it is worked out (at the first image, with a peak of 77 MB), and the second trees a few more.
- The first calculation is written before the second one starts: it is neither late nor lost because of it.
- `app/services/rain_aloft.py` works out these numbers for the learning as well as for the server: a change in it calls for new trees.
- A forecast is not a measure: these numbers feed a calculation and are never shown as what the sky is.

## Not chosen

- **Trees for each region, or told of the position**: no gain (+0.0003 of Brier score at 60-90 minutes, between -0.0002 and +0.0008), and none in Brittany,
  where the most rain is missed. The terrain says what a region was standing for.
- **AROME or ARPEGE for the air above**: finer, but no public archive of the past runs to learn on.
- **Replacing the first calculation at once**: the archives are not the live data (ADR 0113).
