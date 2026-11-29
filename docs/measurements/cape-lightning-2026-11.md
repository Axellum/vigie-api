# Measure: the CAPE of AROME and ARPEGE against AROME's lightning (2026-11-27 to 2026-11-29)

Measured with [`tools/measure_cape_lightning.py`](../../tools/measure_cape_lightning.py) on 2026-11-29, for [ADR 0055](../decisions/0055-lightning-forecast-from-arome.md) § 6:
does the CAPE (convective available potential energy) Météo-France serves say anything the lightning of AROME, already in
`storms`, does not, in particular beyond the 48 hours of AROME?

## What the portal serves (read on 2026-11-29)

| Model (WCS) | CAPE | Lightning density | Steps | Grid |
| --- | --- | --- | --- | --- |
| AROME France 0.025° and 0.01° | `CONVECTIVE_AVAILABLE_POTENTIAL_ENERGY`, `MEAN_LAYER_CAPE`, `CONVECTIVE_INHIBITION` | `..._PT1H` (read by Vigie), 3 h to 2 days | hourly to +51 h | 37.5-55.4 N, 12 W-16 E |
| ARPEGE Europe 0.1° | `CONVECTIVE_AVAILABLE_POTENTIAL_ENERGY`, `CONVECTIVE_INHIBITION` | none | hourly to +48 h, then 3-hourly to +102 h | 20-72 N, 32 W-42 E |
| ARPEGE world 0.25° | the same, and `..._MOD` | `..._PT1H` | lightning: hourly to **+48 h** only; CAPE to +102 h | the globe |

One step of one parameter per request, as for the lightning (ADR 0055); the box of France at 0.1° is a 33 KB file. The portal
keeps about five days of runs (runs of 2026-11-25 00 UTC onwards on 2026-11-29). So ARPEGE's own lightning stops where AROME's
does, and the only thing past +48 h is ARPEGE's CAPE, to +102 h.

Open-Meteo already reads ARPEGE's CAPE: the `vigie-meteo` gateway syncs `cape` for AROME HD and ARPEGE Europe, and Open-Meteo's
weather code (`WeatherCode.calculate`, which Vigie serves for the first four days in France and the card shows as the storm icon)
turns CAPE, precipitation, cloud cover and gusts into a thunderstorm code (95 or 96) when its score passes 60 %.

## Method

- Box 41-51.5 N, 5.5 W-10 E; common grid of 0.1°, each cell the largest value of its block and the eight around (about 30 km),
  as `storms` answers a point.
- "Lightning": AROME's density over the hour that ends at the valid time, run 3 hours before, `>= 0.1` per 100 km2 (the
  `possible` level). **A model at +3 h, not an observation**: no open lightning detection network exists for France.
- CAPE: AROME at the valid time (same run), and ARPEGE Europe from the run 24, 48, 60 and 72 hours before.
- Valid times every 6 hours from 2026-11-27 00 UTC to 2026-11-29 12 UTC (11 times; ARPEGE at 60 h for 9 and at 72 h for 7,
  the older runs being gone).

## Results

Cells with lightning per valid time, and for each CAPE: its largest value (J/kg), the cells at 250 J/kg or more (in brackets,
those with lightning), and how many of the lightning cells had 100 J/kg or more.

| Valid (UTC) | Lightning max | Lightning cells (>= 1) | AROME CAPE | ARPEGE +24 h | ARPEGE +48 h | ARPEGE +60 h | ARPEGE +72 h |
| --- | ---: | ---: | --- | --- | --- | --- | --- |
| 27 00 | 0.00 | 0 (0) | 184; 0 (0); 0 | 238; 0 (0); 0 | 302; 27 (0); 0 | | |
| 27 06 | 0.00 | 0 (0) | 150; 0 (0); 0 | 154; 0 (0); 0 | 362; 50 (0); 0 | | |
| 27 12 | 1.77 | 18 (14) | 623; 62 (18); 18 | 512; 62 (17); 18 | 592; 98 (18); 18 | 378; 48 (14); 18 | |
| 27 18 | 14.59 | 49 (37) | 625; 94 (39); 46 | 317; 46 (18); 36 | 372; 45 (21); 40 | 361; 147 (33); 40 | |
| 28 00 | 1.80 | 38 (9) | 522; 99 (18); 18 | 244; 0 (0); 18 | 248; 0 (0); 18 | 252; 9 (0); 17 | 243; 0 (0); 18 |
| 28 06 | 0.11 | 6 (0) | 330; 40 (0); 0 | 230; 0 (0); 6 | 324; 61 (6); 6 | 315; 73 (0); 0 | 247; 0 (0); 0 |
| 28 12 | 0.17 | 24 (0) | 279; 34 (10); 24 | 210; 0 (0); 0 | 330; 45 (0); 24 | 204; 0 (0); 15 | 260; 6 (0); 0 |
| 28 18 | 0.02 | 0 (0) | 307; 31 (0); 0 | 135; 0 (0); 0 | 111; 0 (0); 0 | 294; 16 (0); 0 | 143; 0 (0); 0 |
| 29 00 | 0.03 | 0 (0) | 486; 135 (0); 0 | 176; 0 (0); 0 | 106; 0 (0); 0 | 164; 0 (0); 0 | 128; 0 (0); 0 |
| 29 06 | 0.47 | 126 (0) | 412; 229 (48); 67 | 149; 0 (0); 26 | 282; 47 (31); 89 | 244; 0 (0); 58 | 161; 0 (0); 25 |
| 29 12 | 0.23 | 91 (0) | 274; 9 (2); 42 | 204; 0 (0); 2 | 165; 0 (0); 15 | 180; 0 (0); 0 | 254; 9 (0); 9 |

Over the 11 times (352 lightning cells):

| CAPE | Cells >= 250 J/kg with lightning | Cells >= 100 J/kg with lightning | Lightning cells with CAPE >= 100 |
| --- | ---: | ---: | ---: |
| AROME, same run | 135 of 733 (18 %) | 215 of 5,481 (4 %) | 215 of 352 (61 %) |
| ARPEGE +24 h | 35 of 108 (32 %) | 106 of 2,787 (4 %) | 106 of 352 (30 %) |
| ARPEGE +48 h | 76 of 373 (20 %) | 210 of 2,990 (7 %) | 210 of 352 (60 %) |
| ARPEGE +60 h (9 times) | 47 of 293 (16 %) | 148 of 3,702 (4 %) | 148 of 352 (42 %) |
| ARPEGE +72 h (7 times) | 0 of 15 (0 %) | 52 of 2,626 (2 %) | 52 of 285 (18 %) |

The one real episode was on 2026-11-27 from midday to the evening, east of Corsica and over the Ligurian Sea (cells 42.0-46.5 N,
9.4-10.0 E; up to 14.6 strikes per 100 km2 in the hour at 18 UTC). ARPEGE did see it 48 to 60 hours ahead: every lightning
cell of 12 UTC had 100 J/kg or more (four in five 250 or more), and four in five of 18 UTC (about half 250 or more); but one to four and a half times as many
cells at 250 J/kg or more had none; and it missed the night that followed (28 00 UTC, none of its 38 cells at 250 J/kg). At 42.35 N, 9.5 E, Open-Meteo's weather code for `meteofrance_seamless` (its previous-runs
API) said drizzle or rain two days before and on the day, never a thunderstorm.

## What it says

- **Within 48 hours**, CAPE adds nothing to the lightning already served: four cells in five with 250 J/kg or more had no
  lightning, and two lightning cells in five had less than 100 J/kg (the showers of cold air over a warm sea, on 2026-11-29).
  Nor does it say how strong a storm is: the largest CAPE of AROME in the box was 625 J/kg with 14.6 strikes per 100 km2
  (2026-11-27 18 UTC) and 412 J/kg with 0.47 (2026-11-29 06 UTC), thirty times fewer.
- **Beyond 48 hours**, ARPEGE's CAPE is the only thing the portal serves, and on this sample it is a weak hint: one episode
  seen two days ahead among many cells without a storm, nothing at three days.
- **The sample is small and out of season**: three days of late November, one episode, mostly over the sea, and a model at
  +3 h as the reference. It does not show that CAPE is useless in summer; it shows that nothing here justifies a new display.
  The tool can be run again within five days of a stormy week (the portal keeps five days).
