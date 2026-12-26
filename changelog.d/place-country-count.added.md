- **A count of the countries of the places asked, off by default** (`VIGIE_PLACE_COUNTRY_COUNT=1`, ADR 0085): for each day, an order of magnitude of the reads
  of `/v1/point` and `/v1/points` per country of the place, never of the caller. No address, position or software name is stored, and a country fewer than
  five different callers asked about in the day is not named.
