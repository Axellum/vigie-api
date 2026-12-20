- **Cells of the main towns held after a restart**: the cells read ahead for `GET /v1/points` are read again every 14 minutes whoever
  asked. Before, a restarted process read them once and then waited for a client of `/v1/points`; an hour later a flow of places
  pushed every one of their entries out (0 of 602 hourly entries left in the test). ADR 0087, amendment of 2026-12-20.
