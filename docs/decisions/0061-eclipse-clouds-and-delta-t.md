# 0061. The clouds of an eclipse beyond 48 hours, and the times of its contacts on a clock

- Status: accepted. Amends the eclipse service of `vigie-api#40` (2026-10-29): delta-T and the clock's time are no longer NASA's.
- Date: 2026-11-29

## Context

`GET /v1/sky/eclipses/{date}?lat&lon` gives what a place sees of a solar eclipse, computed from NASA's Besselian elements. Two things
were left open:

1. **The clouds** were given only when the maximum fell within the 48 hours of the hourly forecast the weather already requests. An
   eclipse is known years ahead, and one travels to see it: the question "will it be clear there?" comes days, weeks or months before.
2. **The times** came out 2 to 5 s earlier than the IMCCE's (OPALE). Measured on 26 places and 14 eclipses from 2024 to 2045
   ([the measure](../measurements/eclipse-imcce.md)).

## Measured: why the times differed (2026-11-29)

- **delta-T.** NASA's pages carry the delta-T (TT − UT1) extrapolated when they were made: 71.4 s for 2026-08-12, 71.7 s for
  2027-08-02, 76.9 s for 2030-06-01 (with a jump of 4.4 s between the pages of 2029 and 2030). The Earth turned faster than foreseen:
  the IERS measured 69.20 s on 2024-04-08 and 69.17 s on 2026-08-12, the IMCCE's own values. With the IERS's delta-T, the contacts of
  2024 to 2027 come within 2 s of the IMCCE's.
- **The clock.** Further ahead, a gap grew with the years even at the IMCCE's delta-T: 4 s in 2029, 10 s in 2033, 14 s in 2035, 29 s
  in 2045. It is the clock: NASA's method (and Vigie's until now) gives TT − delta-T, which is UT1; the IMCCE gives UTC, which is TT
  minus 32.184 s minus the leap seconds, with none added after the known ones. The two stay within 0.9 s while leap seconds are added,
  and part once they are not (none has been added since the end of 2016, Bulletin C 72 announces none, and the CGPM decided in
  2022 that the largest UT1 − UTC allowed "will be increased in, or before, 2035"). The gap was ΔT − 69.184 s, within a second.
- **What is left**, both changes made: the first and last contacts and the maximum within −1.7 to +1.5 s of the IMCCE's in every
  year measured. The partial phase is 1.1 to 2.1 s longer, as a slightly larger Sun makes it (the IMCCE takes 695,700 km, the
  IAU 2015 value; the classical 959.63" at 1 au, about 696,000 km, would give this, but NASA's radius was not found in its texts), and
  the IMCCE gives whole seconds. Near the edges of the path the second and third contacts differ by up to 5 to 10 s, and
  the central duration with them: the edge moves with the Moon's radius (NASA takes a smaller one for the central phase), the limb
  profile (neither of us), and the ephemeris (INPOP19a and NASA's).

## Decision

### Times

1. **delta-T is the IERS's** (`app/data/eclipse-delta-t.json`, written by `tools/eclipse_delta_t.py` from `finals2000A.all` of the
   IERS Rapid Service/Prediction Center): measured for a past eclipse, the IERS's prediction up to about a year ahead (Bulletin A),
   and beyond that the last predicted value carried along the long-term parabola of Stephenson, Morrison and Hohenkerk (2016, Proc. R.
   Soc. A 472: 20160404, equation 4.1: ΔT = −320.0 + 32.5 u² s, u = (year − 1825) / 100). The parabola is a fit of 2,700 years, not
   a forecast, and its authors do not propose it for one; it is the long-term trend of the tides, and the decade-long swings of the
   Earth's rotation (several seconds) are not in it. Each eclipse says which (`delta_t_basis`: `measured`, `predicted`,
   `extrapolated`), and keeps NASA's value (`delta_t_nasa_s`). delta-T now only says where the shadow falls.
2. **The times are UTC**: TT minus `tt_minus_utc_s` (32.184 s and the leap seconds known; none after). A new leap second makes
   `tools/eclipse_delta_t.py` fail until it is added to its table.
3. **`greatest_utc` and `delta_t_s` become Vigie's**, named in `derived`. The NASA tables are still checked with NASA's delta-T
   (`SolarEclipse.with_nasa_delta_t()`, the tests and `tools/check_eclipses.py`).
4. `tools/eclipse_delta_t.py` is run again once a year, so that the measured and predicted part moves forward.

### Clouds

Considered:

| Source | Reach | Says the uncertainty | Cost | Kept |
| --- | --- | --- | --- | --- |
| The hourly forecast already requested (Open-Meteo, MET Norway) | 48 h | no | none | yes, as before (`clouds`) |
| ARPEGE or the Météo-France ensemble (PE-ARPEGE) | 4 days | yes (ensemble) | the gateway, refused often (see `etat`) | no: too short, France mostly |
| ECMWF HRES (one run) through Open-Meteo | 15 days | no: one run told as sure | 1 call | no |
| **ECMWF IFS ensemble, 51 members, through Open-Meteo's Ensemble API** | ~15 days | **yes**: the share of the members | 5.1 calls | **yes** (`clouds_ensemble`) |
| **ERA5 reanalysis of the same date, through Open-Meteo's Historical API** | any date | **yes**: the share of the past hours | 10.7 calls, kept 30 days | **yes** (`clouds_past_years`) |
| Satellite climatology (MODIS cloud fraction, Jay Anderson's) | any date | yes | a bundled grid to build; NASA NEO moved | no: a grid of the world at the hour of the day is heavy, and ERA5 is the family of the ensemble |

5. **`clouds_ensemble`** (within 14 days of the maximum): the cloud cover of each of the 51 members of the ECMWF ensemble at the whole
   hour nearest the maximum, one request (`start_hour` = `end_hour`), kept 6 hours a 0.25° cell and hour.
6. **`clouds_past_years`** (any date ahead): the cloud cover of the same hour, the one before and the one after, on the 15 days around
   the same date, in each of the last ten complete years: 450 values, one request (Open-Meteo takes a date range per location: ten
   "locations" at the same place), kept 30 days.
7. Both are told the same way (`EclipseCloudOdds`): the share of values at 25 % or less (2 oktas: "clear"), at 75 % or more
   ("cloudy"), the median, the 10th and 90th percentiles, the number of values, the model and the years. No single "chance of seeing
   it" is made up: a cloud cover does not say whether the Sun shows through thin high clouds.
8. Both are asked only for one eclipse at one place, before the eclipse, and side by side; a failure leaves a note
   (`clouds_ensemble_note`, `clouds_past_years_note`), never a value. The list of eclipses asks nothing.

## Consequences

- The maximum of a place moves by about 2 s for the eclipses of 2024 to 2026, 3 to 4 s for 2027 to 2029, 8 to 12 s for 2030 to 2035,
  16.5 s for 2045 (all later).
- The two new requests come out of the shared Open-Meteo quota (`open_meteo_eclipse_clouds`): 16 calls for a place within two weeks
  of an eclipse, 11 beyond, once per cell. They are **forbidden** for the paid app while they come from Open-Meteo's free API.
- The site and the dashboard card do not show the new fields yet: what they will show is drawn first (sketches for the owner).
- The farther the eclipse, the less sure delta-T is: by 2045 the IMCCE's own extrapolation is 3.6 s above ours. The time of the
  contacts moves by less than that (delta-T then only moves the place under the shadow), but a place near the edge of the path can
  gain or lose its totality.
