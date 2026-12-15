- **Activities overview, no wait every five minutes**: the coastal warnings of every spot are asked again every five minutes,
  which takes seconds (about 17 on the server, up to 30 at the turn of the hour), and a request for `GET /v1/activities/overview`
  that came in meanwhile waited for them, up to the time-out of an app. The overview worked out last, no older than ten minutes,
  is now the answer while the next one is worked out once in the background (the warm-up waits for it instead of asking again).
