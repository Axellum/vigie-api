# 0117. The three additions at once in the learned rain, in shadow beside the other calculations

- Status: accepted
- Date: 2026-12-25
- Relates to: [ADR 0113](0113-learned-rain-in-shadow.md), [ADR 0114](0114-terrain-and-air-above-in-the-learned-rain.md), [ADR 0115](0115-two-rain-forecasts-in-the-learned-rain.md)

## Context

Three additions to the learned rain of ADR 0113 each helped when they were tried alone: the terrain and the air above (ADR 0114), two rain forecasts (ADR 0115), and, tried on
2026-12-24, whether the showers on their way to the place grew or faded over the last ten minutes. Gains measured apart do not always add up: a forecast of rain already knows
something of the mountains and of the wind.

They were tried together the same evening, on rules written before any score: the first calculation learned on 207 days of 2021 to 2024, then corrected with the forecasts, scored on
2026-10-15 to 2026-12-23 (68 days, 860,000 cases a half hour) at gauges and in weeks kept out of the learning. False alarms when 65 % of the rains (0.2 mm in the half hour) are found:

| | 0-30 min | 30-60 min | 60-90 min |
| --- | ---: | ---: | ---: |
| In shadow today, with the forecasts (ADR 0115) | 14.9 % | 23.6 % | 30.6 % |
| The first calculation learned again on these 207 days, with the forecasts | 13.9 % | 23.1 % | 30.5 % |
| With the terrain, the air above and the change of the showers, without the forecasts | 14.5 % | 24.1 % | 32.9 % |
| **With the three additions** | **13.5 %** | **21.8 %** | **29.1 %** |

Against the one in shadow today, the gain in Brier score is +0.012 [0.011; 0.014], +0.014 [0.012; 0.016] and +0.013 [0.011; 0.016]. Each addition still helps beside the two others, at each half hour;
together they keep 80 % of the sum of their gains. In the mountains (above 600 m), 22.8 % of false alarms become 20.7 % at 60-90 min.

As in ADR 0115, the images of the autumn are EUMETNET OPERA's. With **Météo-France's own radar**, only 37 moments of 2026-12-22 and 23, one weak episode, could be read: 60.5, 69.9 and 76.6 % of false alarms become
58.2, 66.8 and 74.1 %.

## Decision

1. The chances are worked out **once more**, in two steps: the four questions of the first calculation told of the terrain, of the air above and of the change of the showers, then the three
   half hours to come corrected with the two forecasts, from the chances of that first step. Both are written in the same files, under their own names (`chances_change`, `chances_together`).
   The other calculations do not change. Served to nobody, as in ADR 0113.
2. It is **off unless the owner turns it on** (`VIGIE_RAIN_TOGETHER_SHADOW=1`), and does nothing without the two other switches, `VIGIE_RAIN_ALOFT_SHADOW` and `VIGIE_RAIN_FORECASTS_SHADOW`: it takes what they
   already read, and asks nothing of its own.
3. The change of the showers is worked out **by the gateway**, which has the two images: 12 numbers a gauge, in an array of their own (`change`) beside the 52 it already gave. An older gateway leaves this calculation
   out, and an older API does not look at the array: the two can be put online in either order.
4. The calculations of ADR 0114 and 0115 **stay in shadow beside it**, on the same images and the same gauges: the comparison says what each step brings on the server's own data.

## Consequences

- No new source, no new request, the same volume read. Two more passes over the trees an image.
- Without an hour of GFS, or without a run of AROME-PI, what depends on it is not in the file; nothing stands in for it.
- Three calculations now share the numbers of `rain_aloft.py`, `rain_forecasts.py` and of the gateway: a change in one of them calls for new trees in each file that uses them.

## Not chosen

- **One calculation learned at once from all the numbers**: one more point in the trial, but the trees told of the forecasts can only be learned on one autumn, and the same idea with the forecasts alone had not
  passed its rule with Météo-France's radar (ADR 0115).
- **Replacing the calculations of ADR 0114 and 0115 now**: they are the comparison.
