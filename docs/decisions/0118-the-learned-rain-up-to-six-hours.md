# 0118. The learned rain up to six hours, in shadow beside the other calculations

- Status: accepted
- Date: 2026-12-25
- Relates to: [ADR 0113](0113-learned-rain-in-shadow.md), [ADR 0115](0115-two-rain-forecasts-in-the-learned-rain.md), [ADR 0041](0041-world-rain-field-and-piaf-nowcast-tiles.md), [ADR 0062](0062-one-time-axis-for-the-forecast-maps.md)

## Context

The learned rain stops at 90 minutes. Further, the map shows what Météo-France's models forecast, as it is. The owner asked whether the same learning could go on, and to try it.

The trial was run on 92 days, 2026-09-21 to 2026-12-23, at 1,740 rain gauges, on rules written before any score. A third of the gauges and whole weeks were kept out of the learning; the verdict was taken from 2026-10-15 on, when the
archive of the German model starts (68 days, about 572,000 cases a window). False alarms when 65 % of the rains (0.2 mm in the window) are found:

| | 90-120 min | 2-3 h | 3-4 h | 4-5 h | 5-6 h |
| --- | ---: | ---: | ---: | ---: | ---: |
| AROME-PI, then AROME, as a map would show them | 48.8 % | 39.8 % | 40.8 % | 42.1 % | 42.2 % |
| AROME-PI, ICON-D2-RUC and AROME together, set right by a line | 39.5 % | 31.8 % | 32.9 % | 35.2 % | 36.5 % |
| The radar and the gauges alone | 44.4 % | 45.9 % | 53.6 % | 58.7 % | 62.5 % |
| **Trees told of the three forecasts, the radar and the gauges** | **33.2 %** | **28.2 %** | **29.8 %** | **31.7 %** | **32.7 %** |

Against the three forecasts set right, the gain in Brier score is +0.063 [0.055; 0.071], +0.044 [0.039; 0.049], +0.039 [0.035; 0.043], +0.042 [0.038; 0.046] and +0.045 [0.041; 0.049]: the rule asked for more than 0.005, and a lower
bound above zero. The radar and the gauges still bring something until 5 hours (+0.025, +0.009, +0.004, +0.002); in the last window they bring less than the 0.002 the rule asked for. The pressure at sea level was tried too, and brings nothing.

These images are EUMETNET OPERA's, as in ADR 0115.

## Decision

1. The chances of five windows, from 90 minutes to 6 hours, are worked out **at each image** and written in the same files, under their own name (`chances_six_hours`), with what a forecast map would show in the same windows
   (`forecast_six_hours`). The other calculations do not change. Served to nobody, as in ADR 0113.
2. It is **off unless the owner turns it on** (`VIGIE_RAIN_SIX_HOURS_SHADOW=1`), and does nothing without `VIGIE_RAIN_FORECASTS_SHADOW` and the forecast rain map.
3. The last window does without the radar and the gauges, as the rule said.
4. **AROME-PI and ICON-D2-RUC** are the runs of ADR 0115, read further. The first hours are read first and serve at once: the 90 minutes do not wait for the rest of a run, nor for one that does not come.
5. **AROME** hour by hour comes from the portal, through the collector of the forecast rain map, its pacer and its budget, but not from the map: the map is only read when somebody looks at it, and only its images are kept on the disk.
   Only the hours the next images need are asked: 88 a day, and one more every ten minutes while a run is late. A failure of these reads is counted in the history of the source; the circuit breaker of the map is neither asked nor changed.
6. Without AROME the windows are still worked out, from what is there, and the file says so (`six_hours_hourly_run` is 0). Without the rest of AROME-PI nothing is.

## How it will be judged

Written before any score of the shadow:

- **Against what**: `forecast_six_hours`, turned into chances by one line a window, fitted on other days than those it is scored on. An unadjusted forecast would be too easy to beat.
- **On what**: the gauges, with every 6-minute rain of the window; at least ten days, five of them with rain at one gauge in ten in some window. Left out: the images without AROME, and the half hour after a start.
- **Kept**, window by window: a gain in Brier score above +0.005, with a lower bound above zero over draws of whole days. The calculation goes as far as the last window that passes with none failing before it.
- **Told beside**: the false alarms when 65 % of the rains are found, by age of the runs, inside and outside ICON-D2-RUC.

## Consequences

- 552 more requests a day to the DWD (936 in all, the ceiling goes from 1,000 to 2,000) and about 250 MB; 192 to our own gateway; about 100 to Météo-France, whose plan allows 50 a minute.
- Some 45 MB of memory more, and less than a second of calculation an image.
- `app/services/rain_six_hours.py` works out these numbers for the learning as well as for the server: a change in it, or in `rain_forecasts.py`, calls for new trees.

## Not chosen

- **The hours of AROME already read by the map**: a first version listened to the map as it was read. At night nobody looks at it, and the hours were then those of the day before.
- **AROME at 0.01 degree**, the grid of the learning: six times the volume, for the same numbers at the gauges.
- **Waiting for the scores of the first 90 minutes**: a calculation in shadow takes nothing from the others, and the rain that falls meanwhile is not there to be scored later.
