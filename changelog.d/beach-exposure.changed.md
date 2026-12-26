- **The tide only where the beach faces the open sea**: a beach of France says whether it does (`exposure` of `GET /v1/beaches`: `open`,
  `sheltered`, or `null` when that is not sure), worked out from the shape of the coast. `GET /v1/beaches/tides` gives a tide to the `open`
  beaches only, so the maps no longer show the tide and the waves of the ocean on a marine lake, a lagoon or behind a reef.
