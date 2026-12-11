- **`GET /v1/point`**: `temp_hourly` no longer jumps where one forecast gives way to another. Where Open-Meteo takes over from
  the Météo-France models (+72 h), and where Open-Meteo goes from a run of ECMWF IFS to an older one (the runs of 06 and 18 UTC
  stop at +144 h: Paris went from 6.5 to 9.9 °C in one hour on 2026-12-16), the step between the two is spread over the six
  hours after the seam; the new `seams_utc` lists those hours, whose values are Vigie's.
