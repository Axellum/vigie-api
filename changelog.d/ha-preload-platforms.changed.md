- **Home Assistant, at the start**: the entry's platforms (sensor, binary sensor, event, weather) are loaded with the integration, so
  that Home Assistant does not queue them, nor the weather component, on its import executor when the entry adds its entities (on a
  real Home Assistant they came 20 s after the entry's first reads, with the entities of six other integrations).
