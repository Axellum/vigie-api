- **A one-year forecast bench** (`tools/bench_forecasts.py`): the forecast `/v1/point` serves, rebuilt from the same models,
  against Meteo-France's models, `best_match`, ECMWF IFS and AIFS, GFS, ICON, UKMO and GEM, at 1, 2, 3 and 5 days, over 207
  Meteo-France stations and 115 airports (Europe and the world), with a plain mean of the models and two cross-validated
  corrections. It asks the Previous Runs archive under rolling ceilings of weighted calls. Nothing in `app/` changes.
