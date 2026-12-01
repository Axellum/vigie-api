- **Travel health**: `GET /v1/travel/health` and the `health` of `GET /v1/travel/{country}` now carry the CDC's (U.S. Centers for
  Disease Control and Prevention) Travel Health Notices next to the ECDC's publications: `source: cdc`, `kind: travel_notice`, the
  title as given, the CDC's own `level` (1 to 4) and `level_text`, the date and the link, **never the text of a notice** (the CDC says
  some material of its sites belongs to third parties and a notice does not mark which; `summary` is `null`). The countries are
  matched by Vigie on the title (`derived`). The feed is asked once every 6 hours, and each agency has its own `state` in
  `agencies`; the CDC is `read: true`, with its commercial use `not_verified` (`app/commercial.py`).
