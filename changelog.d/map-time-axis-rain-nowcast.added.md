- **The rain every 15 minutes** (`nowcast` of `GET /v1/rain/field`, ADR 0062): the rain of the next 6 hours at every quarter of an hour
  from Météo-France's AROME-PI (metropolitan France and Corsica, Licence Ouverte 2.0), as the same overlays in mm/h as the hourly rain
  (`/v1/rain/field/france_pi/{stamp}.png`, the stamp holding the minute), read from the portal while a visitor asked for the map
  (about 22 requests an hour). `VIGIE_RAIN_NOWCAST=0` turns it off.
