- **How far the temperature of the next three days in France may be from what is told, off by default** (`VIGIE_TEMPERATURE_RANGE=1`, ADR 0135):
  `temperature_range` of `/v1/point?compact=false` gives, hour by hour and for the lowest and the highest of each day, bounds the measure falls
  between about eight times out of ten, from how far apart three models are. Tried on one autumn; a winter is to judge it. Without the setting the
  answer does not change.
