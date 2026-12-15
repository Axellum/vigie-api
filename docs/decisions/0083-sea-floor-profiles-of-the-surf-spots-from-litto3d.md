# 0083. Surf spots: the profile of the sea floor, read once in the lidar survey Litto3D

- Status: accepted
- Date: 2026-12-15
- Number: given by `scripts/prochain_adr.py` on 2026-12-14, reserved in the state file of the project the same day.
- Extends [ADR 0024](0024-coastal-shelter-and-expanded-surf-spots.md) (the surf spots, their facing and the Shom seabed category).

## Context

The screens and the Android app draw a section of the beach from the shore out to sea. Vigie knows what the floor is made of
(`bottom`, from the Shom, at 1/50 000) but not how deep it is, so the section was a sketch. The question was whether a real
profile could replace it on the Atlantic coast, without inventing anything.

The grids that cover the whole sea are too coarse where it matters: EMODnet Bathymetry 2024 has a cell of about 84 by 116 m and,
within the first 400 m off the beaches of Capbreton and Hossegor, only 1 to 5 soundings per cell. At Capbreton it was off by 2.2 m
at 330 m and could not show a bar. GEBCO (450 m) and the Shom's 111 m terrain model are in the same class. The IGN altimetry has no
value at sea. **Litto3D Nouvelle-Aquitaine 2020-2022** (Shom and IGN, airborne topo-bathymetric lidar, one-metre model, Licence
Ouverte 2.0) is the only open source read that shows a bar of 0.5 to 1 m, and it covers the 145 spots of the region that lie in
its grid. It is delivered as 5 km squares of 0.1 to 2.3 GB, 66 GB for the 68 squares that hold a spot.

## Decision

1. **A bundled file, built once, nothing read at run time**: `app/data/surf-seabed-profiles.json.gz` (71 KB for 145 spots),
   rebuilt only by `tools/build_seabed_profiles.py`, with its notice beside it. Like `surf-spots.json`, the API does not fetch it.
2. **Five profiles per spot**, along `facing_deg` and at -150, -75, 0, 75 and 150 m along the beach, every 5 m from 100 m inland to
   500 m out to sea, in decimetres above IGN69. One profile can mislead (a crest on one, none on the next).
3. **Never filled in.** A point without data is `null`. The lidar does not always see the bottom (the Gironde estuary, some
   stretches off La Nord at Biscarrosse): 9.5 % of the values are missing and shown as missing. 91 spots have five complete
   profiles (at most one point in ten missing), 23 have none (19 of them at L'Houmeau, Royan, La Palmyre, Meschers,
   Le Verdon, Soulac and the islands of Aix and Oléron; the cause is not established).
4. **Dated and in its own reference.** The file says that the survey is of 2020-2022 (sandbars move) and that the heights are
   above IGN69, not the hydrographic zero and not the mean sea level of the tide model. A display that draws the tide on it must
   say which reference it uses; this ADR does not choose one.
5. **Indicators are ours.** `derived` per spot (shoreline, slope from 0 to -3 m, distance to -5 m, bar, number of jumps and of
   missing values) is worked out by Vigie from the profiles and named so. A jump of 0.6 m or more in 5 m is not read as a bar
   when it lies between a crest and its trough or just past it (a seam between survey years, an edge of the lidar, a drop).
6. **Not served yet.** No endpoint, no field of `/v1/point`: this ADR only puts the data in the repository, under its licence.
   What a screen draws, and the fallback to a sketch where there is no profile (Brittany, overseas, 26 of the 171 spots outside the
   grid), are decisions of the screens.
7. **The build keeps the disk empty.** One archive at a time, its MD5 checked against the Shom's list, only the one-metre grids
   extracted, the archive and the grids deleted after reading, a state file to resume. The peak is the largest archive plus about
   0.2 GB. A spot whose profiles reach a neighbouring square waits for it (16 more archives, 5.6 GB).

## Consequences

- A new credit (`shom_ign_litto3d`), its commercial-use line (allowed, Licence Ouverte 2.0, not for navigation), a row of
  `SOURCES.md` by fragment, and a notice.
- The file must be rebuilt (8 hours of download for the 84 archives, 71.8 GB, at 2.5 MB/s measured) to be refreshed; the Shom may publish a new
  survey, which is then a new decision.
- The profile is of 2020-2022. It must be labelled so wherever it is shown.
- Brittany (Litto3D Bretagne) has its own product and licence read only by an agent, not by the author: not read here.
