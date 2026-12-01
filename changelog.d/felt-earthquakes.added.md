- **Felt earthquakes around the Mediterranean** (ADR 0076): a second EMSC request reads the earthquakes of magnitude 3 and above of the last
  24 hours in a box from latitude 27 to 52 and longitude -12 to 46 (France, Iberia, the Maghreb, Italy, the Balkans, Greece, Turkey, the
  Levant), which the world feeds (4.5 and above) never listed. They are green hazards like any other (map, events, `GET /v1/earthquakes?min_magnitude=3`,
  watched points) but are never pushed over the WebSocket nor put in the CAP feed. At most 288 requests and about 0.8 MB a day;
  `VIGIE_ENABLE_EMSC_REGIONAL=0` turns it off. A point is no longer called `quiet` while this request is down.
