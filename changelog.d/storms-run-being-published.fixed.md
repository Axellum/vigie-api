- `storms` of `/v1/point`: while Météo-France publishes a new run of AROME, the forecast lightning no longer stops at the hours already
  out (a strong storm of the night could vanish for ten minutes or more). A run is taken once it covers the next 24 hours, and an hour it
  cannot give is kept from the run before, `run_utc` being then the older of the two.
