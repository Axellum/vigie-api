# Chamonix, 21 December 2026: a sunset behind the relief computed by hand

Reference for `tests/test_terrain_horizon_reference.py` and the 2026-12-22 amendment of ADR 0106. Every number below comes
from the two public sources named, read on 2026-12-22; none comes from `app/services/terrain_horizon.py`.

Point: Chamonix-Mont-Blanc town centre, 45.9237 N, 6.8694 E (the ADR 0106 test site). Day: 2026-12-21 (day of year 355).

## 1. The Sun: US Naval Observatory

Source: USNO Astronomical Applications API, <https://aa.usno.navy.mil/data/api>.

- Rise and set on a flat horizon (`/api/rstt/oneday?date=2026-12-21&coords=45.9237,6.8694&tz=0`; upper limb, standard
  refraction): **rise 07:11, set 15:50 UTC**, upper transit 11:31. Same request for 2026-06-21: rise 03:42, set 19:27 UTC.
- True altitude `hc` and azimuth `zn` of the Sun's centre (`/api/celnav?date=2026-12-21&time=HH:MM:SS&coords=45.9237,6.8694`);
  `sd` is the semi-diameter the same answer gives (0.270973 degrees):

| UTC | `hc` (deg) | `zn` (deg) |
|---|---:|---:|
| 14:40 | 8.438754 | 223.007486 |
| 14:45 | 7.840400 | 223.995386 |
| 14:50 | 7.231309 | 224.975146 |
| 14:55 | 6.611747 | 225.946879 |
| 15:00 | 5.981975 | 226.910711 |
| 15:05 | 5.342256 | 227.866779 |
| 15:10 | 4.692845 | 228.815228 |
| 15:15 | 4.033996 | 229.756214 |
| 15:20 | 3.365961 | 230.689899 |
| 15:25 | 2.688987 | 231.616457 |
| 15:30 | 2.003317 | 232.536068 |

## 2. The relief: IGN RGE ALTI profiles

Source: IGN Géoplateforme altimetry service, `elevationLine.json` on resource `ign_rge_alti_wld`
(<https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevationLine.json>), Licence Ouverte 2.0. One straight line per
azimuth, from the point to 18 km along the great circle, 901 samples (about 20 m apart). For each sample at distance `d`,
the elevation angle is `atan((z - z0 - d^2 / (2 R)) / d)` with `z0 = 1035.66 m` (the first sample, the point itself) and
`R = 6 371 000 m`; the horizon is the largest angle past 25 m. No grid, ring or bilinear sampling of the module is involved.

| Azimuth (deg) | Horizon (deg) | At (m) | Ridge altitude (m) |
|---:|---:|---:|---:|
| 220 | 8.28 | 8 018 | 2 207.9 |
| 222 | 7.30 | 8 318 | 2 106.2 |
| 224 | 7.16 | 8 458 | 2 103.1 |
| 226 | 7.11 | 8 298 | 2 076.0 |
| 228 | 6.51 | 8 618 | 2 025.4 |
| 230 | 5.40 | 8 718 | 1 866.1 |
| 232 | 4.75 | 8 897 | 1 781.1 |
| 234 | 4.47 | 9 417 | 1 778.3 |
| 236 | 4.22 | 9 477 | 1 742.6 |
| 238 | 3.57 | 9 778 | 1 653.6 |
| 240 | 4.21 | 4 138 | 1 341.8 |
| 242 | 5.65 | 4 118 | 1 444.5 |
| 244 | 6.33 | 4 098 | 1 491.3 |
| 246 | 7.85 | 3 599 | 1 532.8 |
| 248 | 9.09 | 3 639 | 1 618.7 |
| 250 | 10.33 | 3 219 | 1 623.2 |

The offline builder (`tools/build_horizon_profiles.py`, IGN WMS grids at 10.2 m and 72.3 m per pixel, GLO-30 fill of the
cross-border cells) gives, after the 0.5-degree quantisation of the 180-byte format, 8.0, 7.0, 7.0, 7.0, 6.0, 5.5, 4.5, 4.5,
4.0, 3.5, 4.5, 5.5, 6.5, 7.5, 9.0 and 10.5 degrees on the same azimuths: within 0.51 degrees of the hand profile, the size
of one quantisation step.

## 3. The crossing, by hand

The upper limb is seen when `hc + refraction + sd > horizon(zn)`. Refraction is Saemundsson's formula
(`1.02 / tan(h + 10.3 / (h + 5.11))` arcmin, Sky & Telescope 72:70, 1986): 0.120 degrees at 14:50 and 0.129 at 14:55, against
0.123 and 0.133 in USNO's own `refr` correction. The horizon is the table above rounded to the 0.5-degree step the 180-byte
format stores (224 and 226 degrees both give 7.0), linearly interpolated in azimuth.

| UTC | `hc + refraction + sd - horizon` (deg) | Centre, airless: `hc - horizon` (deg) |
|---|---:|---:|
| 14:45 | +1.222 | +0.839 |
| 14:50 | +0.622 | +0.231 |
| 14:55 | +0.012 | -0.388 |
| 15:00 | -0.379 | -0.790 |

- Upper limb with refraction: the sign changes at **14:55.2 UTC** (linear interpolation between 14:55 and 15:00).
- Centre without refraction (the rule before this change): 14:51.9 UTC, about 3 minutes early.
- Later, the Sun stays below the ridge: at 15:10, 15:20 and 15:30 its upper limb is 1.0, 1.5 and 2.3 degrees under the interpolated
  horizon, and it sets on the flat horizon at 15:50 (azimuth about 236 degrees, ridge 4.2 degrees).

So, on a clear 21 December, the last sunlight on the town centre is at about **14:55 UTC (15:55 in Paris)**. The 180-byte
quantisation alone moves this by up to 2 minutes (0.25 degrees at 0.12 degrees per minute), and a 0.5-degree error on the
horizon by about 4 minutes. Not checked against an observation on the spot.
