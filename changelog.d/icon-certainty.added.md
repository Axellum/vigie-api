- **How far ECMWF's scenarios agree with the icon of a day, on trial and off by default** (ADR 0151): in metropolitan France, `icon_certainty` (`low`, `medium` or `high`) from the
  fourth to the thirteenth day of `GET /v1/point` with `compact=false`. A small program beside the API (`sidecars/scenario_share`) reads the scenarios once a day and
  `VIGIE_ICON_CERTAINTY_FILE` names its file. Over one autumn, icons were right about 1 time of 3, 2 of 3 and 9 of 10; a winter is still to be read.
