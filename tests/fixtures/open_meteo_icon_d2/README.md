# Open-Meteo recorded answers: DWD ICON-D2 and `best_match` at Amsterdam

Read on 2026-11-30 at about 10:54 UTC from the public API (`https://api.open-meteo.com/v1/forecast`), at the cell 52.35, 4.9 of the
0.05-degree forecast grid, with the parameters `OpenMeteoCollector.request_params` sends for each part. Unchanged (written back with
an indent of one space and LF line ends).

- `icon_d2_now.json`, `icon_d2_daily.json`, `icon_d2_hourly.json`: the "now", "daily" and "hourly" parts with `models=icon_d2`.
- `best_match_now.json`, `best_match_daily.json`, `best_match_hourly.json`: the same parts with no `models` (`best_match`).

Weather data by Open-Meteo.com (CC BY 4.0, https://open-meteo.com/en/licence).

What the tests rely on (`tests/test_named_models.py`):

- one model asked: the variables keep their names (no `_icon_d2` suffix);
- ICON-D2 has no UV index: `current.uv_index`, `daily.uv_index_max` and `hourly.uv_index` are all `null`;
- ICON-D2 covers today and tomorrow whole (`2026-11-30`, `2026-12-01`); from `2026-12-02` its daily values are `null`;
- its hourly answer has a temperature for the 24 past hours and the next 48, `null` for the last 24 (the end of its runs);
- the two answers differ (current temperature 5.3 °C for ICON-D2, 5.2 °C for `best_match`; the maximum of the two first days).
