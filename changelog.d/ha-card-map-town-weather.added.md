- **The weather of the towns on the Map page of the Home Assistant card**, as on the website's home map: a pill for each
  town the background names in view (40 at most), with the sky and the temperature, a drop and the millimetres when rain is
  due within 3 hours, and the gust when the wind blows hard; a bar picks the moment (now, three coming hours, tomorrow
  morning and afternoon, the two days after); a tap opens the town's sheet (now, the rain of the hour, the next six hours,
  the day). A layers button at the top left of the map turns it off. The integration reads the towns from the instance's
  `/v1/points` (`vigie/card/towns`), one cell of the grid kept 15 minutes for every screen of the house, at the pace a public
  server allows (one request every 21 seconds, 24 an hour, a 429 waited for).
