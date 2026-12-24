# 0115. Two rain forecasts in the learned rain, in shadow beside the other calculations

- Status: accepted
- Date: 2026-12-24
- Relates to: [ADR 0113](0113-learned-rain-in-shadow.md), [ADR 0114](0114-terrain-and-air-above-in-the-learned-rain.md), [ADR 0062](0062-weather-fields-of-the-map.md), [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md)

## Context

The learned rain of ADR 0113 only knows what is already falling: past half an hour it moves the showers it sees, and says nothing of those that form or die.
Two models are run again every hour with the radar in them, by steps of 15 minutes: Météo-France's AROME-PI, which the gateway already keeps for the rain map, and
the Deutscher Wetterdienst's ICON-D2-RUC, open and without a key. The owner asked which is the better one, then to try both.

The trial was run on 92 days, 2026-09-21 to 2026-12-23, at 1,740 rain gauges. The rules were written before any score. A third of the gauges and whole weeks were kept out
of the learning; the verdict was taken from 2026-10-15 on, when the archive of the German model starts (68 days, 860,000 cases a half hour). False alarms when 65 % of the
rains (0.2 mm in the half hour) are found:

| | 0-30 min | 30-60 min | 60-90 min |
| --- | ---: | ---: | ---: |
| The first calculation, its chances set right for the radar of the trial | 16.8 % | 27.7 % | 37.4 % |
| With AROME-PI | 15.3 % | 24.6 % | 32.5 % |
| With both models (**kept**) | **14.9 %** | **23.6 %** | **30.6 %** |
| Learned again from its 68 inputs, without a forecast | 13.7 % | 25.2 % | 35.7 % |
| Learned again from its 68 inputs, with both models | 12.6 % | 22.0 % | 29.4 % |

The gain in Brier score of both models over none: +0.018 [0.014; 0.022], +0.032 [0.028; 0.038] and +0.052 [0.046; 0.058]. Alone, where it covers, the German model gives fewer false alarms than
the French one (42 against 45 % at 60-90 min); together they do better than either.

These images are EUMETNET OPERA's: no archive of Météo-France's radar covers the autumn. With **Météo-France's own radar**, the one the server uses, only 37 moments of
2026-12-22 and 23 could be checked, one weak episode. The gain over the first calculation held: +0.006, +0.025 and +0.039.

## Decision

1. The chances of the three half hours to come are worked out **once more**, by trees told of the four chances of the first calculation and of what the two models
   forecast around the place, and written in the same files under their own name (`chances_forecasts`). The other calculations do not change. Served to nobody, as in
   ADR 0113.
2. It is **off unless the owner turns it on** (`VIGIE_RAIN_FORECASTS_SHADOW=1`), and does nothing without the first one.
3. The trees are given the **chances** of the first calculation rather than its 68 inputs. Learning again from the 68 inputs scored better in the trial, by 0.013 on average, but by 0.009
   only with Météo-France's radar: the rule written before asked for more than 0.010 in both.
4. Both models are read **for the same hour**, the latest both have; when the German one is late or down, AROME-PI goes on alone. Without AROME-PI nothing is worked out.
5. What is missing stays missing: outside ICON-D2-RUC (one gauge in five: Brittany, most of the Atlantic coast, the foot of the Pyrenees, part of the Mediterranean shore, Corsica) its
   numbers are empty, and the trees learned what to do of it.

## Consequences

- 384 requests a day to the DWD, about 150 MB; as many to our own gateway; none to Météo-France.
- 14 MB of memory a run, two runs at a time, and less than a second of calculation an image.
- `app/services/rain_forecasts.py` works out these numbers for the learning as well as for the server: a change in it calls for new trees. So does another grid of ICON-D2, which
  the collector refuses.
- A forecast is not a measure: these numbers feed a calculation and are never shown as what the sky is.

## Not chosen

- **AROME-PI through the portal**: the gateway already has it, and the quota is shared.
- **PIAF, Météo-France's own nowcast**: no public archive to learn on. The shadow is compared with it afterwards.
- **An average of the models, without learning**: it does not say how far to trust each of them, which changes with the age of the run and with what the radar sees.
