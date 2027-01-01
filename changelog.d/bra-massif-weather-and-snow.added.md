- **Avalanche bulletins of France**: `GET /v1/avalanches` also gives what Météo-France's bulletin says of the whole massif: the wind at two
  altitudes, the 0 °C isotherm and the rain-snow limit every 6 hours (`massif_weather`), the snow on the ground by altitude on the north and
  the south slopes (`massif_snow_cover`) and the fresh snow day by day (`massif_fresh_snow`). A value the bulletin does not give is null; the
  bulletin does not say whether its wind is a mean or a gust, and the answer does not either.
