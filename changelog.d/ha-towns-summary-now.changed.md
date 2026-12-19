- **Home Assistant card, weather of the towns of the Map page**: at the moment "now" the pills come first from the API's summary
  of the towns (`GET /v1/towns/weather`, one answer for about 3,800 towns, asked again after 5 minutes with its `ETag`), as on the
  website: a town whose cell the summary holds needs no `/v1/points`, which only reads the other cells, the other moments and the
  sheet of a town. The rain of a pill drawn from the summary is the model's 3 hours; once its cell is read in full, as on the
  website, the rain of the next hour comes from the 5-minute nowcast (PIAF, in France), then the model's hours after it (vigie-web's rule); the credit then names both sources. A
  forecast the integration kept (it now says how old each reading is, `age_s`) never draws "now" over a newer row. A row
  read more than 2 hours ago, or a summary the API says is `stale`, is not drawn: those cells are read as before.
