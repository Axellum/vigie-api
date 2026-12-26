- **The clouds of now from the image of Meteosat, off by default** (`VIGIE_CLOUD_IMAGE=1`, ADR 0134): in metropolitan France, when it is dry and without mist, the cloud cover and the icon of
  now follow what the satellite sees, then go back to the forecast over four hours. One image is read every 15 minutes for everyone. `VIGIE_CLOUD_IMAGE_SHADOW=1` only stores the difference, served to nobody.
