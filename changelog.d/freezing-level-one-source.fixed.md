- **Freezing level (iso 0)**: `freezing_level_m` of the hours of `GET /v1/point` now comes from GFS 0.25° alone, asked without
  the altitude, so a place asked at its top and at its foot has one level (ADR 0103). It was `best_match`'s (ICON's), which on a
  mountain cell gave a height near the model's own ground: 1,870 m above Chamonix and 2,150 m at Val Thorens on 2026-12-21 at
  7:00 (Paris time), when Vigie's temperatures at the top and the foot put 0 °C near 1,190 m and 1,050 m, and another level at
  the foot (1,230 and 1,390 m). The field keeps its name. The levels are read once per cell, whatever the altitude, and kept 6
  hours; a read that fails or gives no level is tried again after 10 minutes, and meanwhile the hours have none, never another
  model's. The hourly part weighs 1.7 (17 variables), plus 1 for the levels of its cell.
