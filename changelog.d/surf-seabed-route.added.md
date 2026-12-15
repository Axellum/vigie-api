- **Surf**: `GET /v1/surf/spots/{id}/seabed` serves the profile of the sea floor in front of a spot (five profiles of 121 points, a
  point without a value stays `null`, with its survey date, its vertical reference and its credit); a spot outside the survey answers
  `status: "not_surveyed"`. Cacheable for a day. [ADR 0084](docs/decisions/0084-home-assistant-card-surf-and-beach-pages.md).
