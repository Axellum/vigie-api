- **The rain radar on the Map page of the Home Assistant card**, as on the website's map and the app's, a layer off at
  first: the last 35 minutes of the Météo-France radars over France, the Antilles, La Réunion or New Caledonia, the newest
  image shown, a button that plays them in a loop, a slider and the legend. The integration reads the instance's
  `/v1/radar/{area}` (`vigie/card/radar`) and relays the tiles through an authenticated view of Home Assistant, each kept
  once for every screen and asked at a pace a public server accepts.
