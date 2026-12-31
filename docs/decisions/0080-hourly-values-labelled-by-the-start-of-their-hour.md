# 0080. Every hourly value of the point weather is the hour that starts at its time

- Status: accepted. Amends ADR 0040 (the hourly series of `/v1/point`) on the time of the amounts of an hour. Amended on 2026-12-27 and 2026-12-31.
- Date: 2026-12-09

## Context

`HourlyWeatherPoint.time_utc` says "Start of the hour" (`hourly` and `medium_hourly` of `/v1/point`, `hourly` of `/v1/points`), and
`rain_hourly` and `sky_hourly` say that a step is the hour that starts at its time. The clients read it so: the Android app, the site and the
card of the Home Assistant integration put the rain of `time_utc` = T on the hour from T to T + 1 h.

The data did not follow. Open-Meteo's documentation (<https://open-meteo.com/en/docs>, "Hourly Parameter Definition", column "Valid time",
read on 2026-12-09) gives some variables for the hour that **ends** at their time:

| Variable asked by Vigie | "Valid time" |
|---|---|
| `precipitation` | Preceding hour sum |
| `precipitation_probability` | Preceding hour probability |
| `wind_gusts_10m` | Preceding hour max |
| `uv_index`, `shortwave_radiation` | Preceding hour mean |
| `weather_code` | Instant for clouds and fog, preceding hour for precipitation ("a rain code at 14:00 reflects precipitation accumulated from 13:00 to 14:00") |
| `temperature_2m`, `apparent_temperature`, `dew_point_2m`, `wind_speed_10m`, `wind_direction_10m`, `cloud_cover` (total, low, mid, high), `pressure_msl`, `is_day`, `freezing_level_height` | Instant |

Vigie copied each value at the time Open-Meteo gives it, so the rain at T was the rain of the hour before T, and every shower was shown one
hour late. The same holds for the vigie-meteo gateway of France, which answers in Open-Meteo's format, and for the steps of AROME-OM
(`GET /v1/overseas` of the gateway: `precip_mm` "Pluie de l'heure qui finit à `time`", `gust_kmh` "Rafale maximale de l'heure qui finit à
`time`"; the temperature, humidity, wind, direction and pressure are instants; the cloud cover is read as an instant, which the gateway does
not state). MET Norway's `next_1_hours` already starts at its time. One place in Vigie compensated: `sky_hourly_of` took the radiation of
the next hour. One client compensated too: the Meridien wall screen moves `hourly` and `rain_hourly` one hour back (except with MET Norway).

## Decision

**The label stays the start of the hour, and the data is fixed at the source**, once per source, in its parser:

- `OpenMeteoCollector.parse_hourly` (Open-Meteo's public API, the gateway of France, DWD ICON-D2 asked by its name) reads the variables of
  `PRECEDING_HOUR_VARIABLES` at the next time and the instant ones at the time itself. A value is taken only from the time exactly one hour
  later: a missing hour gives `null`, never the hour after it.
- `meteofrance_overseas.hourly_points` gives the hour that starts at a step the instants of that step and the rain and the gust of the next
  step.
- **The weather code moves with the precipitation**, since a code is first an icon of rain or snow: an hour has the code of the rain that
  falls in it. With Open-Meteo its clouds and fog are then the forecast at the end of the hour; the code of the overseas hours (ours) is worked
  out the same way, from the next step's rain and cloud cover.
- **The last time of an answer gives only the hour before it**: the hour that starts there has no precipitation, gust, UV, radiation or code
  (`null`, never 0 nor a copy). The gateway of France is asked one hour more than the 72 kept (`HOURLY_ASKED_HOURS`, the extra time gives no
  hour of its own), so its 72 hours are whole. Open-Meteo's 14 days lose their last hour (`rain_hourly` has 335 steps instead of 336) rather
  than asking a longer request whose weight was not checked.
- What derives from these hours follows by itself: `hourly`, `medium_hourly`, `/v1/points`, `rain_hourly` and `sky_hourly`, whose own shift
  of the radiation is removed. The schema says, field by field, which values are instants and which cover the hour.

Not changed: the daily values (Open-Meteo's own daily data; AROME-OM's days, which already group each step with the day of its middle;
MET Norway's, from `next_1_hours`); `current` (Open-Meteo's 15-minute data); the four 15-minute rain amounts, already labelled by the start
of their quarter-hour in `rain_nowcast`; the air quality of CAMS, whose hourly variables are "Instant" in Open-Meteo's documentation of the
air quality API; and the readers that ask Open-Meteo themselves and already read the end of the hour (the weather of the towns, the fresh snow
of the ski areas, `tools/measure_forecast_models.py`).

## Consequences

- The clients that put the value of T on the hour from T to T + 1 h are right without a change (the Android app, the site, the card and the
  weather entity of the Home Assistant integration). A client that moved the values one hour back (Meridien) is one hour wrong once an
  instance runs this change: it drops its shift when the instance it reads is deployed. No field of the answer says which convention an
  instance follows.
- The card of the integration and the Android app read the radiation of `hourly` one hour later only when the answer has no `sky_hourly`:
  an instance from before `sky_hourly`, which labels the radiation by the end of its hour. Every instance with this change gives `sky_hourly`
  whenever `hourly` has a radiation, so these fallbacks stay right.
- `tests/test_hour_labels.py` holds the rule for each source: the rain of 14:00-15:00 is at the label 14:00.

## Amendment (2026-12-27): the days of AROME-OM are made of the hours served

"AROME-OM's days, which already group each step with the day of its middle" was right for the rain and the gust, and wrong for the
temperature and the wind: those of midnight, an instant, went to the day before. A day is now worked out from the hours of `hourly`,
00:00 to 23:00, so it needs the step of its own midnight; without the step that closes it, its rain total is not the model's.

## Amendment (2026-12-31): a gust is never told below the wind of its hour

The wind of an hour is the instant it starts, its gust the strongest of the hour that follows. Behind a front the wind drops at once, and the second
is below the first: `/v1/surf/overview` of 2026-12-31, 16:00 UTC, had 15 of the 171 beaches so (49.4 km/h of wind, gusts of 38.9). In an answer of
Météo-France's models at 213 places of the coast (56,019 hours: seven days past and four ahead, read on that day), 2.3 % of the hours were so, by
1.7 km/h at the median and 39 at the most; 0.8 % of the hours ahead, by 5.2 km/h at the median. The two also cross at one same time in 1.7 % of all, so
`current` is concerned too.

Both numbers are right for their own time, but a reader sees them side by side. **The gust told is the stronger of the two** (`gust_over_wind`):

- in `current` and in the hours, for Open-Meteo, the gateway of France, AROME-OM, the towns and the beaches;
- in the days: `gust_max` follows from the hours, and is not below `wind_max` where some of its hours are missing;
- in the comparison of a beach with a station, whose gust and wind can be those of two hours.

A gust that is not known stays unknown. ADR 0145 already had this rule for the gusts told by several models.

At the coastal stations, over the 67 hours of the seven days past where this happened, the error against the gust measured goes from 9.7 to 6.7 km/h.
Taking the gust of the hour before where it is stronger does the same there (6.6), but it would tell a gust that is over: not kept.
