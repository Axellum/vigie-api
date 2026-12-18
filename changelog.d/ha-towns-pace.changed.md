- **Home Assistant card, weather of the towns of the Map page**: the integration read `/v1/points` at the pace of an old limit of the
  public server (one request every 21 seconds, 24 an hour, for 3 a minute and 30 an hour). The server allows 20 a minute and 100 an
  hour for an address, so it now sends one request every 4 seconds at most and 75 an hour, three quarters of the limits, a quarter
  being left to the other clients of the house. A 429 still waits for its `Retry-After`.
