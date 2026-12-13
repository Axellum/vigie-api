- **Home Assistant card, the quarter hours of AROME-PI 15 minutes too late**: a step of `short_term` ends at its
  `time_utc` (the end of its 15 minutes, as the API documents it); the card read it as its start, so the next rain, its amount
  and its end, the columns of the hours, the quarter hours of the Details page and the gust of the current hour came 15
  minutes late. The rain is now said from the end of the dry hour of the nowcast when AROME-PI starts it within that hour.
