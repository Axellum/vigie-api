- **An error published by the API no longer gives the request, the position or a private host**: the last error of a source
  (`GET /v1/health`, `GET /v1/providers`, the hours and the month of a source), `GET /v1/scheduler/status` and the `detail` of a 503
  repeated the whole URL of the failed request, whose query held the position asked (`lat=…&lon=…`) and whose host could be on a
  private network (the Météo-France gateway, a self-hosted Open-Meteo). They now keep the type of the error and the HTTP status, a
  public host without its path, and say `[internal host]`, `[address]` or `[position]` for the rest. The hours already written are
  cleaned when they are served. The logs of the instance keep the whole message.
