- **The official tide prediction of Norway and the United States on `GET /v1/tides?prediction=official`** (ADR 0073): Kartverket's
  prediction for a point of the Norwegian coast (north of 66 N too, where the model has no tide) and NOAA CO-OPS' at its harmonic
  station within 10 km, as the service published it (its heights, its high and low waters, its mean sea level), in place of the
  EOT20 model; `prediction` says which answered, or why the model did. Without `prediction`, the answer is the model's, as before.
