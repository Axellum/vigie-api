- **Home Assistant card**: on the Normal? page, what the nearest Météo-France station measured yesterday, in a line (lowest and
  highest, rain, mean wind, and the normals of the month at that station). The integration asks `/v1/climate/recent?days=1`
  every 3 hours where the normals cover the place; an instance without the route answers 404 and the page is as before.
