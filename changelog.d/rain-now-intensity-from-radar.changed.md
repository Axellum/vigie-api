- **The weather of now, as heavy as the radar measures it**: where the radar of Météo-France measures rain on the place
  (`rain_nowcast.wet_now_source` `radar`), `current.weather_code` of `GET /v1/point` takes the intensity of the strongest class
  measured within 1 km, the pixel of the place included, for the model's rain (61, 63, 65) and showers (80, 81, 82): slight below
  2 mm/h, moderate below 8, heavy from 8, the bounds of the WMO set on the classes of the radar. A dry code turned into rain takes
  the same rate and bounds (they replace the pixel first and 2.5 and 7.6 mm/h). The model's drizzle becomes rain at a moderate or
  heavy rate; thunderstorms, snow and freezing rain stay the model's, and a rain now said only by the forecast's step with a shower
  within 5 km keeps the model's code. The model said a slight rain under a shower of 16 to 32 mm/h. The weather entity of Home
  Assistant follows (`pouring` under heavy rain). ADR 0101, amending ADR 0082.
