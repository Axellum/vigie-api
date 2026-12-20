- **It rains now, a few minutes earlier**: in metropolitan France and Corsica, `wet_now` of `GET /v1/point` and
  `GET /v1/rain/soon` is also true when the forecast's step of now is at least 0.1 mm/h and the latest radar image measured at
  least 0.5 mm/h within 5 km (new `radar_far_mm_h`, also an attribute of the rain sensor of Home Assistant); rain measured on the
  place still says rain whatever the forecast says, and the weather code of now follows. Brief showers were told once over.
  ADR 0100, amending ADR 0082.
