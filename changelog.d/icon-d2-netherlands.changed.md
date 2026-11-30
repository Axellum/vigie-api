- **DWD ICON-D2 in the Netherlands** (ADR 0071): outside the box of PIAF, the weather of `GET /v1/point`, `/v1/snapshot` and the
  frame is also asked of ICON-D2 by its name, and its values are used where it has them: the current conditions and the 15-minute
  rain, today and tomorrow, the hours up to 48 hours ahead; the UV index and the later days stay `best_match`'s. `weather_provider`
  is then `Open-Meteo (DWD ICON-D2)`. Against the METAR of three Dutch airports over 21 days, the temperature of the current day
  was 0.13 to 0.30 °C closer than with ECMWF IFS, which `best_match` gave there. The weight of an Open-Meteo request now counts
  its models.
