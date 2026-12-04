- **Activities overview**: the background scheduler (`run_warm_cycle`) now prewarms the default
  `GET /v1/activities/overview` cache (`activities_overview.warm_overview`, `demand=False`) and wakes just after
  each 5-minute coastal-warnings bucket rollover when surf data is already fresh, with isolated error handling so
  surf and activities warming never block or discard each other and zero extra Open-Meteo calls are triggered when
  nobody asked for an overview.
