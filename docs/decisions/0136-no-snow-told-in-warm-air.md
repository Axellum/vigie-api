# 0136. No snow told in air at 4 °C or more

- Status: accepted. The owner chose it on 2026-12-27, the icons before and after in hand.
- Date: 2026-12-27
- Relates to: [ADR 0127](0127-the-weather-code-of-a-day-is-that-of-its-daytime.md), [ADR 0125](0125-the-rain-of-the-next-days-told-by-several-models.md)

## Context

On 2026-12-26 Saint-Malo had "snow showers" for 2027-01-01, between 6 and 9 °C, and Brest "0.1 cm of snow" for a day of 5 to 8 °C. Both
came as the source gives them: from the fourth day the weather of France is Open-Meteo's `best_match`. Open-Meteo gives a code of snow as soon
as the model has 0.01 cm of snow in the hour, whatever the rain beside it and the air near the ground (`WeatherCode.swift`, read on
2026-12-27). At Saint-Malo that was 0.2 cm of snow in 10 mm of water. As the icon of a day is the most severe code of its daytime
and the codes of snow showers are above those of rain, three such hours made a day of snow.

What is known of the air near the ground: rain and snow are as frequent as each other at 1.0 °C on average, from -0.4 to 2.4 °C at 95 % of the
stations of the northern hemisphere (Jennings et al. 2018, Nature Communications 9:1148); over land, snow is more than 5 % of what falls up to
3.8 °C only (Dai 2008, Geophysical Research Letters 35, L12802). Both read in their abstracts, not in full.

## Decision

1. An hour whose code says snow, and whose temperature is **4 °C or more** at its start and at its end, takes the code of rain of the same
   strength: 71, 73, 75 to 61, 63, 65; 77 to 61; 85, 86 to 80, 82. Where only one of the two is known (the last hour given), it decides
   alone; with none known nothing changes.
2. The icon of a day of snow is the most severe code of its hours from 8:00 to 20:00 (ADR 0127) when they are all known, had
   snow and have none left: the snow may have hidden a heavier rain. Else a day whose minimum is 4 °C or more takes the code of rain of the
   same strength, unless an hour of it is still told as snow: the day and its hours may come from two runs, or two sources.
3. `snowfall_cm` is 0 for such a day whose minimum is 4 °C or more, or when the hours of the day, all known, had snow and have none left. The water stays
   in `rain_mm`, which counted it already.
4. It is applied once the weather is worked out, only the rule of the dry days (point 5) after it, to `/v1/point`, `/v1/points`, the snapshot and the frame alike (`app/collectors/warm_snow.py`): no request more, and
   neither the amounts of rain nor what the rules of ADR 0125 read are changed. The rain of the night (ADR 0128) is worked out after it, and
   so counts these hours as rain. The weather of now, before the radar judges it, and the towns of the map (`/v1/towns/weather`) follow
   point 1 with their one temperature.
5. The rain told so follows ADR 0127 (amended on 2026-12-27): an hour under 0.1 mm takes the code of its clouds, overcast when they are
   unknown, and a dry day draws neither that rain nor the snow of its warm air. This rule is therefore applied before that of the dry days.

4 °C is far on the side of the source: between 2 and 4 °C, where wet snow happens, nothing changes.

## Consequences

- The temperature is that of the ground of the grid point, or of the altitude asked: over a ski area asked at its altitude, snow stays snow.
- The compact answer reads no hour of Open-Meteo: past the hours of Météo-France it goes by the minimum alone. A day with a cold night and a
  warm afternoon may keep there an icon of snow that `compact=false` does not have, and a heavy rain hidden by snow be told lighter. A dry day whose snow is taken away is overcast there, where
  `compact=false` tells the sky of its hours.
- The sleet of MET Norway (68, 69, 83, 84) is left as it is: it says rain and snow mixed.
- What this does not show: no gauge or observer was read for it. The bound comes from the publications, and is not tuned on France.
