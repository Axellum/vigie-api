# The hours after 48 hours in France: temperature and wind against observations (December 2026)

What the hours of `/v1/point` would gain in France by taking Open-Meteo's `best_match` once AROME has ended, and where they
would lose. Kept: the **temperature under 500 m**. Not kept: the **wind** anywhere, and the temperature from 500 m up.

## Why

In France the 72 hours of `hourly` come from `meteofrance_seamless`: AROME up to 51 hours from its run, ARPEGE after. Day 3
already takes its minimum and maximum from `best_match` (ADR 0028, amendment of 2026-12-22), and its hours did not follow.

## Method

- **Forecasts**: Open-Meteo previous-runs series of one year (2025-12-21 to 2026-12-21), hourly, two and three days before
  the hour (runs at least 48 and 72 hours old). AROME reaches 51 hours from its run at most, so nearly all of these hours are ARPEGE's:
  this scores the hours **after** 48 hours only, where the change applies. An hour more than 48 hours after the moment of the
  request is ARPEGE's in service too, or in the last hours of AROME when its newest run is less than three hours old.
- **What would be served**: `best_match` depends on the models an instance holds. The one this project's instance answers was
  read at each of the 99 stations on 2026-12-25: ICON (D2, then EU) at 82 of them, ECMWF IFS at 17. The "new" series below is that
  model at each station, not the `best_match` of Open-Meteo's public API, which is `meteofrance_seamless` itself in the west of France.
- **Truth**: Météo-France hourly observations (Licence Ouverte), 99 stations, 68 of them under 500 m. Wind: August to December only.
- **Same hours for both**. 95 % intervals by bootstrap over blocks of 7 days.
- **Rule written before the scores**: a cut where the interval shows a loss is not changed. The checks on strong wind, frost and
  heat were added after the first averages, under the same rule.

## Temperature under 500 m (68 stations, mean absolute error, bias in brackets)

| | Models today | New | Gain (95 % interval) |
|---|---:|---:|---:|
| Two days ahead | 1.74 °C (+0.42) | 1.28 °C (−0.09) | +26.5 % [+21.9 ; +31.1] |
| Three days ahead | 1.90 °C (+0.51) | 1.43 °C (−0.11) | +24.8 % [+19.6 ; +29.8] |
| Errors over 3 °C, two days | 16.0 % | 7.6 % | |
| Errors over 3 °C, three days | 19.6 % | 10.5 % | |

Every season gains (two days ahead: winter +15 %, spring +26 %, summer +39 %, autumn +19 %), and so do the stations served by
ICON (+27 %) and by IFS (+23 %).

Events, two days ahead (share found / share of false ones; difference of the critical success index in points):

| | Models today | New | Difference |
|---|---:|---:|---:|
| Under 0 °C | 76 % / 26 % | 70 % / 23 % | −1.8 [−5.9 ; +1.1] |
| 30 °C and over | 91 % / 30 % | 82 % / 12 % | +8.3 [+4.7 ; +10.9] |
| 35 °C and over | 91 % / 45 % | 78 % / 23 % | +11.6 [+7.2 ; +15.5] |

So the new series tells fewer frosts and fewer hot hours, and is wrong less often when it tells one. For frost no loss is shown, nor a gain.

## Temperature from 500 m up (31 stations): not changed

The gain is 8 to 9 % (4 to 5 % from 1,000 m up), and frost three days ahead is told a little less well: −2.1 points [−4.8 ; −0.3].

## Wind: not changed

The mean error falls (4.56 to 3.95 km/h two days ahead, +13.5 % [+11.8 ; +15.5]), but the strong hours are missed more often:

| Mean wind of 40 km/h and over | Models today | New | Difference |
|---|---:|---:|---:|
| Two days ahead | 38 % / 75 % | 14 % / 55 % | −5.9 [−13.5 ; −2.3] |
| Three days ahead | 33 % / 79 % | 11 % / 55 % | −5.5 [−10.6 ; −3.3] |

The simple mean of the two forecasts shows no loss there, but no gain either (+0.3 [−3.5 ; +2.5]): another question, not opened here.

## The seam

At 48 hours the two forecasts are 1.1 °C apart in the median, 3.2 °C at the 90th percentile and 5.9 °C at the 99th. The step is spread over six
hours, moving from one forecast to the other; every weight of that move does better than the models alone (+8.9 % at 1/6, +22.6 % at 1/2, +27.8 % at 5/6).

`with_later_temperatures` itself, run on 8,144 past readings (one day in three, at 12:00 UTC, the 68 stations):

| Hours ahead | Before | After | |
|---|---:|---:|---:|
| 0 to 48 | 1.49 °C | 1.49 °C | unchanged |
| 49 to 53 (the move) | 1.74 °C | 1.43 °C | −17.5 % |
| 54 to 71 | 1.98 °C | 1.45 °C | −26.6 % |

The change from one hour to the next during the move: 2.0 °C at the 95th percentile, 1.9 °C before.

## The day after tomorrow and day 3

Its minimum and maximum are read again on the served hours, so that the day agrees with them. Under 500 m, asked at 07:00, 12:00 and 18:00
local time, the minimum gains 1.7 to 2.7 % and the maximum 17.5, 17.6 and 2.4 %. Day 3 is read on its hours too: the same model as since
2026-12-22, but for the end of the passage that falls on its first hours in the evening.

## Limits

- `best_match` is a moving choice of models: another instance, or another list of synchronised models, serves something else.
  An instance reading the public API gets `meteofrance_seamless` in the west of France: the same model on both sides, but not always the
  same run, Open-Meteo's hourly part being kept 6 hours and the models' 1 hour. The hours can then change a little, with no gain.
- "France" is the country's shape with 2 km beyond its borders and its nearest waters; the stations are all in France.
- Rain, weather code, clouds, wind and gusts stay the models': a rare hour can carry a code of snow with a milder temperature.
- **The felt temperature comes with its own wind.** `feels_like_c` is Open-Meteo's, calculated with the wind of `best_match`, while
  `wind_kmh` beside it stays the models'. In the answers recorded in Paris on 2026-12-18, 69 hours ahead: 11.5 km/h served, 7.3 km/h behind
  the felt temperature; 54 hours ahead: 22.5 and 15.1. Over the year, the models' wind is 2.2 km/h stronger on average.
- **Neither the felt temperature nor the dew point was scored**: only the temperature was compared with the stations.
- **A compact answer and a full one can differ on the day after tomorrow.** The compact one does not read Open-Meteo's hours, and keeps the
  models' minimum and maximum. Recorded in Paris on 2026-12-18 for the 20th: a minimum of 6.0 °C compact, 8.1 °C full. Over the
  year, under 500 m, the share of the days 1 °C apart or more:

  | Asked at (local time) | Minimum | Maximum |
  |---|---:|---:|
  | 07:00 | 6 % | 50 % |
  | 12:00 | 7 % | 29 % |
  | 18:00 | 4 % | 1 % |

- The scripts and the hour-by-hour scores are not in this repository: they were run apart, on the public series named in "Method".
- One year, 68 stations, mostly airfields: valleys and town centres are little represented.
