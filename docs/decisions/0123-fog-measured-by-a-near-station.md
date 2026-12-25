# 0123. Fog is said only as a measure, by a near station, with its distance

- Status: proposed
- Date: 2026-12-25

## Context

In France the weather code of the first days comes from models that give no visibility (ADR 0028): it cannot say "fog". The 6-minute
package of Météo-France that `meteofrance_obs` already reads for the wind carries the visibility (`vv`) of about 157 of its 1,830
stations. It was not read.

The settings below were chosen on the hourly measures of the 172 stations that have a regular visibility, January 2025 to December
2026 (65,117 hours under 1 km). Pairs of stations stand for "a station" and "a place". They were not tried on a second period.

| When a station measures fog, the other one at the same hour | Pairs | Under 1 km | Under 5 km |
|---|---:|---:|---:|
| at most 10 km away, less than 50 m higher or lower | 12 | 69 % | 86 % |
| 10 to 15 km, less than 50 m | 22 | 53 % | 71 % |
| 10 to 15 km, 50 to 100 m | 8 | 26 % | 54 % |
| 15 to 20 km, less than 50 m | 18 | 48 % | 68 % |
| 15 to 20 km, 100 to 200 m | 4 | 22 % | 27 % |

## Decision

1. `GET /v1/point` with `compact=false` gains `measured_fog`: a status, the station, its position and distance, the visibility and
   the time. No existing field changes. The package is the one already read, at most once every 6 minutes for everyone: an instance
   with the learned rain in shadow (ADR 0113) reads it anyway; on another, a full point in France now asks for it, at most 240
   requests a day.
2. **It is a measure at the station.** The weather code, the icons, the alerts and `local_alert_level` do not read it. A client says
   where it was measured ("measured 12 km away"), never "fog here".
3. **Fog**: visibility under 1,000 m, humidity of 90 % or more, no rain or snow in the 6 minutes. 96 % of the hours under 1 km have
   that humidity and 3 % have no humidity at all; the rest contradicts itself. Under 1,000 m with precipitation, the status is
   `precipitation`: the cause cannot be told.
4. **20 km and 50 m at most.** Past 50 m of altitude the other station agrees far less. Between 20 and 35 km the figures are not worse than at
   15 to 20 km, but a measure so far away is no longer "near": 20 km is a choice. The altitude of the place is the one its weather is
   computed for: the node of the forecast grid, or the altitude asked, which the route rounds to 50 m; unknown, no station is used.
5. **The nearest usable station decides.** When it is clear and another one within 20 km has fog, the place has fog 29 % of the time.
6. **30 minutes at most.** One hour later, a station that had fog still has it 72 % of the time.
7. **A frozen sensor is dropped**: the same low value for more than 12 hours, or a low value in air under 90 % of humidity. Fog can sit at
   the 100 m floor of the package for hours: over the two years, this rule would have dropped 12 hours of measures below 800 m of altitude.
   Equal measures up to 3 hours apart count as a row; a measure dated more than 5 minutes ahead is not kept.
8. **"Not measured" is not "no fog"**: `no_measure` (no usable station) and `unavailable` (the package could not be read) say nothing;
   only `no_fog` does. Outside metropolitan France and Corsica (by country, not by rectangle), without a key and in the compact profile, the field is null.
9. A point waits 3 seconds at most for the package, then uses the last measures held if rule 6 allows them. `refresh_behind_s` of ADR 0112 applies to it as to the wind of the stations: the time
   of the measure is in the answer and bounded by rule 6.

## Consequences

- Fog at the station is no proof of fog at the place: at 10 to 20 km, about one time in two.
- Many places have no usable station: about 157 for the country, mostly at aerodromes in the plains.
- The row of equal values is kept in memory: after a restart, a frozen sensor needs 12 hours to be seen again. An instance
  read less than once every 3 hours never sees one.
- A true fog held at the 100 m floor for more than 12 hours is dropped too; another station within 20 km, perhaps in clear air, then decides.
- The distance is counted from the position asked. A client that asks for a node of a grid, to keep the exact place to itself, works out
  the distance from the position of the station.
- Snow that the gauge does not see yet, or dust in humid air, would be called fog.
- The compact profile, which the displays read, does not have it.
