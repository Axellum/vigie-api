- **The forecast clouds of the map** (`GET /v1/cloud/field`, `GET /v1/cloud/field/{level}/{stamp}.png`, ADR 0062): the low, medium and
  high cloud cover of Météo-France's AROME over France, one RGBA PNG an hour from now to +48 h (red the low, green the medium, blue the
  high cloud cover as `byte / 255 * 100`, alpha 255 where the model has a value, Web Mercator like the rain overlays), made in the
  background from one run, Licence Ouverte 2.0 with the run named. AROME over France only for now; `VIGIE_CLOUD_FIELD=0` turns it off.
