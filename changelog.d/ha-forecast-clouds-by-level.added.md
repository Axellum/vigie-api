- **Home Assistant integration**: the hours of the weather entity (`weather.get_forecasts`) also give the clouds by level
  (`cloud_coverage_low`, `cloud_coverage_mid`, `cloud_coverage_high`, %) and the light (`solar_irradiance`, W/m²). An hour whose
  source does not give one of them does not have its key.
