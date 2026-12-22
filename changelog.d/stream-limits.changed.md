- **`WS /v1/stream` is bounded**: 500 connections at once for the instance (`VIGIE_STREAM_MAX_CONNECTIONS`; the next one gets a 503 with
  `Retry-After`), 30 messages at once then one a second for a client, 4,096 characters a message. The Home Assistant integration sends
  one message per place and tries again by itself when it is refused.
