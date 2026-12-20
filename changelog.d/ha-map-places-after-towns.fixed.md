- **Home Assistant card, the beaches and ski areas of the Map page no longer take a village's pill, and the biggest ski area comes
  first**: they came after the towns but before the villages, all with one order and ties taken by name, so a beach or a ski area
  could take a village's room (Ciboure by the beach of Hendaye) and, between ski areas, Les Chosalets (1 lift) came before Les
  Grands Montets (7). As on the website: they come after every town, the villages too; the ski areas with the most lifts first,
  then the biggest drop, then the beaches. The integration gives the size of each ski area with its place (its lifts and its drop,
  from the instance's `/v1/ski/snow-summary`, read once a day); without it, the ski areas are ranked by name, and the integration
  asks for it again 5 minutes later.
