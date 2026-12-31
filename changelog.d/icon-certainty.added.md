- **How far ECMWF's scenarios agree with the icon of a day, on trial and off by default** (ADR 0151): in metropolitan France, `icon_certainty` (`low`, `medium` or `high`) from the
  fourth to the thirteenth day of `GET /v1/point` with `compact=false`. A small program beside the API (`sidecars/scenario_share`) reads the scenarios once a day and
  `VIGIE_ICON_CERTAINTY_FILE` names its file. Over 47 days of one autumn, icons made from ECMWF's single
  forecast were right about 1 time of 3, 2 of 3 and 9 of 10; the icons served and a winter are still to be read.
