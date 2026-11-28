- **The wind on the Map page of the Home Assistant card**, as on the website's map, two layers off at first: the forecast
  wind drawn as moving trails (the instance's `/v1/wind/field` images, read once by the integration for every screen and
  fetched through an authenticated view of Home Assistant), stopped while the page or the tab is not seen; and the wind
  measured now by the Météo-France stations and the buoys, as badges in the colour of their mean with their gust, a tap
  opening their sheet. A legend under the map gives the hour and the colours of each (`vigie/card/wind_field`,
  `vigie/card/wind`).
