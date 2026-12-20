- **Wind of the days overseas**: past the horizon of AROME-OM (about 38 hours) the days of `daily` in the overseas territories are
  Open-Meteo's, which carry no wind direction and no gust: `wind_deg` and `gust_max` were `null` on every day (seen at
  Fort-de-France, Pointe-à-Pitre, Cayenne and Saint-Denis on 2026-12-20). They now come from the model's hours where they cover a day,
  else from Open-Meteo's hourly part (full points only), as in metropolitan France.
