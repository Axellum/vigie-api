# 0150. Far ahead, the hours go through the lowest and the highest that the model says

- Status: accepted.
- Date: 2026-12-30
- Corrects: [ADR 0149](0149-the-sixth-to-the-eighth-day-told-by-two-models.md) (how the lowest and highest of its days are found)
- Goes with: [ADR 0142](0142-one-low-a-night-and-one-high-a-day.md) (the figures of the days come from the hours, and stay so)

## What was wrong

ECMWF IFS, which tells most places after some days, gives an hour of three after 90 hours and an hour of six after 144. Open-Meteo draws a curve between them. Two things were wrong:

- **The curve misses the warmest of the afternoon and the coldest of the dawn** when they fall between two values. In sixteen places of France on 30 December 2026: 0.2 °C on the highest of the day from the seventh to the ninth day, 0.6 to 0.8 °C from the tenth
  to the thirteenth, 3.3 °C at the most. The site, the Android app and most pages of the card write the highest of the hours of daylight (`day_high`): they wrote it too low.
- **The day of Open-Meteo can have the highest of the evening before.** IFS says the lowest and highest of each step, and Open-Meteo writes them at every hour of the step. That of 19:00 to 01:00 (Paris) is at the hours 0 and 1 of the day after, which takes it for its own
  (`temperature_2m_max` of `daily`): 12.1 °C in Cherbourg for a day whose own hours reach 10.1 °C; 2.6 °C at the most. `tmin` and `tmax` had it, and the first correction of ADR 0149 (#653, never served) would have used it more.

## What is done

- **The hours inside a step are moved to go through its lowest and highest**, at the hour where the curve was already the lowest or the highest (`app/collectors/coarse_hours.py`). The hours that the model gives, at the ends of the steps, never move: no step appears at midnight.
- **The felt temperature moves by as much, and the dew point is never above the temperature**, as for the mean of the models (ADR 0129).
- **From the sixth day on.** The days before are told by finer models or are being judged as they are (ADR 0129, ADR 0146). Their curve misses a little too: to be looked at again after 28 February 2027.
- **`tmin` and `tmax` of these days are the lowest and highest of their 24 hours**, where the model gives steps.
- **The days of ADR 0149**: each model's hours first, then their mean. `tmin` and `tmax` stay the mean of those of each model. The highest of the curve is 0.1 to 0.3 °C under it, for the two models are not at their warmest at the same hour.
- **Only our own Open-Meteo is asked for them**, in the requests that were made already. The public API, asked when ours is silent, is asked for what it was: the curve is then as before.
  Ours is asked for a fifteenth day, which is not told: the last evening is of a step that ends after it. An instance that refuses these names is asked again without them.

**Left as they are**: hours that a model gives one by one; places whose time is not a whole number of hours from UTC (India, Newfoundland), where no hour of the answer is one of the model; a step whose extremes are missing or are more than 1 °C away from the value that ends it. Two such steps in a place, and nothing
moves there: the hours and the extremes are of two runs, one of them being published. Tried with the extremes of the day before in 49,248 cases of the autumn: 99.9 % were found.

**What it costs**: where the curve falls or rises from end to end of a step, the extreme is reached one hour after its first hour. In 451 places (413 of them in France), the strongest move in one hour goes from 1.8 to 2.3 °C on average; it is over 3.5 °C in 45 places instead of 21.
Placing it further from the ends was tried: more of these moves (90 places or more), and hardly nearer to the truth (0.002 °C an hour).

**Steps are counted in UTC**, and the midnight of a place can be in the middle of one (Réunion, Japan): half of a step of six hours is not one of three. Checked for the 24 whole offsets from -11 to +12, the answers of the same 451 places being told in each.

## How it was checked

On 81 runs of IFS of the autumn of 2026 in France, in the first three days, where it gives every hour: one of six was kept, with the lowest and highest of each step, and the curve drawn again by this code.

| | Highest of the daylight, against the true hours | Against the measures: error, bias | Error of an hour |
|---|---|---|---|
| The curve alone | 0.47 °C wrong | 1.51 °C, 0.92 too cold | 1.44 °C |
| Through the extremes | 0.01 °C wrong | 1.31 °C, 0.47 too cold | 1.41 °C |
| The true hours | | 1.31 °C, 0.47 too cold | 1.37 °C |

The nights hardly change (1.51 to 1.53 °C against the measures). This says how well the curve is drawn again, not how good a forecast of ten days is: its error stays much larger than this one.

In the sixteen places at the same moment, before and after: days 0 to 5 the same; no highest nor lowest missed any more after the eighth day; the highest of the daylight 0.4 °C higher on average from the sixth day on, 2.2 at the most. A few frosts are told less cold (`tmin` in 13 days of 128):
that of the evening before or of after midnight, or a dip that the drawn curve had made beyond what the model says.

## The judgment of 3 March 2027 (ADR 0149)

Its rule stays: it works out both sides from the forecasts kept every evening, which have the values of the model and not the extremes of its steps. What is served is nearer to the truth than what it judges, on both sides.

## Not chosen

- **Another figure for the lists of days, taken from the model's day**: the lists would no longer agree with the curve under them (ADR 0142), and each client would need an update.
- **The hour of the Sun for the warmest** (14:00 to 15:00) rather than that of the curve: no better over the autumn, and false on the days when a front warms the evening.
