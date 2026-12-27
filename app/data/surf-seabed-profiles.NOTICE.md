# Notice: `surf-seabed-profiles.json.gz`

This file is a bundled set of sea-floor profiles in front of the surf spots of Nouvelle-Aquitaine, read once in **Litto3D Nouvelle-Aquitaine 2020-2022** (Shom - IGN) and rebuilt only by `tools/build_seabed_profiles.py`. It is not served by the API yet. The Python code keeps its own licence; this data is under the **Licence Ouverte 2.0** of its producers.

| | |
| --- | --- |
| **Licence** | **Licence Ouverte / Open Licence 2.0 (Etalab, April 2017)**: <https://www.etalab.gouv.fr/licence-ouverte-open-licence/> |
| **Credit** | `Shom - IGN, 2025. https://doi.org/10.17183/LITTO3D_NAQ_2020_2022` (not for navigation) |
| **Source** | Litto3D Nouvelle-Aquitaine 2020-2022, one-metre digital terrain model (`*_MNT_*.asc`), airborne topo-bathymetric lidar, from the download list of the Shom (<https://services.data.shom.fr/INSPIRE/telechargement/prepackageGroup/LITTO3D_NAQ_2020_2022_PACK_DL>), read on `built_utc` |
| **Survey dates** | 7 September - 29 October 2020, 30 August - 30 October 2021, 15 April - 18 June 2022 (read in the notice of the product): the sea floor of **then**, not of today. A 1 km tile can mix years |
| **Vertical reference** | **IGN69**, the legal altitude system of the land. It is not the hydrographic zero of the charts, and not the mean sea level of the tide model of Vigie (EOT20): a depth read here is not a depth below the chart datum |
| **What was taken** | The height of the ground at the points of five profiles per spot (offsets of -150, -75, 0, 75 and 150 m along the beach), every 5 m from 100 m inland to 500 m out to sea along `facing_deg`, in decimetres. Nothing else of the survey is kept |
| **What was added** | The Lambert-93 projection and the sampling; `derived` per spot: shoreline (where the profile goes down through 0 m IGN69), slope from 0 to -3 m, distance to -5 m, bar (a crest of 0.3 m or more above the trough before it, 80 to 400 m out; profiles with a jump of 0.6 m or more in 5 m left out as probable seams between survey years or artefacts), number of missing values. These indicators are **ours**, worked out from the profiles; the producers did not compute or verify them |
| **Endorsement** | None. The Shom and the IGN did not build, verify or endorse this file or this API |
| **Warranty** | **None. Not for navigation or safety.** The lidar sees to about 20 m "when conditions allow" (read in the notice): a profile that stops, or has gaps, is shown as it is, never filled in. Sandbars move: do not take a bar of 2020-2022 for one of today |

## What stays `null`

A point of a profile is `null` where the survey has no value (out of the lidar's reach, no return from the water, edge of the product). It is never interpolated. A spot outside the product (Brittany, overseas, or where no archive of the Shom covers it) has no entry.

## How it is built

`python tools/build_seabed_profiles.py --work-dir <folder>`: each archive (5 km square) is downloaded alone, checked against the MD5 of the Shom list, stripped to its one-metre grids, read, and deleted; `state.json` in the work folder lets an interrupted run resume. The 5 m grids and the point clouds of the product are not kept.
