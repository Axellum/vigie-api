# 0142. One low a night and one high a day

- Status: accepted
- Date: 2026-12-27

## Context

`tmin` and `tmax` are those of the 24 hours of a date. On the curve of the days, a night that is cold at 23:00 and colder at 3:00 is
written twice: at Dax, on the night of 8 December 2026, "2°" then "0°". The owner asked for one low a night on that curve.

On 561 days at Dax (Open-Meteo's archive, June 2025 to December 2026), the low of the date differs, to the degree, from that of the
night that ends in its morning on 80 days (14 %), and the high of the date from that of its daylight on 10 (2 %). The coldest hour comes
within the hour after the sunrise on 29 days (5 %).

If each client worked it out on its own, a list of days and the curve could give two lows for one night.

## Decision

1. Each day of `/v1/point` (`compact=false`) and of `/v1/points` carries `night_low` and `day_high`: the temperature, its hour, and `whole`.
2. `night_low` is that of the night that **ends** in the morning of the day, from the sunset of the day before to one hour after the
   sunrise. `day_high` goes from the sunrise to the sunset. Without a sunrise then a sunset in the day, or with less than four hours
   between them, the day goes from 8:00 to 20:00, as for its icon (ADR 0127).
3. They are worked out from `temp_hourly` of the same answer (`app/collectors/day_extremes.py`): no request more.
4. Once the night (the day) has begun, what is left of it is told and `whole` is false. One that is over, or with an unknown hour, is
   left out.
5. `tmin` and `tmax` do not change: normals and records are those of a date.

## Consequences

- A curve that starts after the hour of a low, or a day left without its figure, writes the lowest of its own hours before noon (the
  highest from 8:00 to 20:00): a hole in the series never empties a day.
- A curve writes `night_low` and `day_high` at their hour. A list of days writes them when `whole` is true, else `tmin` and `tmax`: the
  two then agree on every night to come.
- The high of a day whose warmest hour comes after the sunset is lower than `tmax`.
