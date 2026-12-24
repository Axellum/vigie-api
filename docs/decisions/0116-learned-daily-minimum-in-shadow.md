# 0116. The minimum temperature of the next days, learned on four models, worked out in shadow

- Status: accepted
- Date: 2026-12-24
- Relates to: [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md), [ADR 0010](0010-forecast-model-blend.md), [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0107](0107-mos-multi-model-postprocessing-and-wind-audit.md), [ADR 0113](0113-learned-rain-in-shadow.md)

## Context

ADR 0107 found that a correction learned on several models takes a good part of the error of the daily forecasts away, on 12 stations and with data whose licence is not commercial. The trial
was run again on 2026-12-24 with rules written before any score: a year at 86 stations, and an autumn at 1,679, whole departments and whole weeks kept out of the learning.

- Most of the gain comes from a straight line on several models: 12 to 40 % less error on the minimum, 29 to 36 % on the maximum, 15 to 21 % on the rain.
- Learned trees add something sure to that line **for the minimum temperature only**: 4 to 8 %, in both sets, at one, two and three days.
- For the maximum, a line learned in autumn makes the summer worse (1.15 to 1.34 degrees of error): it waits for summer data.

Only the autumn set can be used here: it comes from Open-Meteo's open archive (CC BY 4.0), the year from its free API.

The autumn was read again the same evening for the four models the instance holds, and the choices followed rules written before the scores. 279 stations, up to
three a department, drawn at random, were kept out of this learning and of these choices (not of the first trial, which had settled that the minimum alone was worth it). Their mean error
on the minimum, in degrees, over the same days (87 to 89):

| | Météo-France's forecast | the line | the line and the trees | less error than Météo-France's (95 % interval) |
|---|---|---|---|---|
| next day | 1.36 | 1.23 | 1.09 | 20 % (16 to 24) |
| in two days | 1.59 | 1.37 | 1.21 | 24 % (19 to 30) |
| in three days | 1.88 | 1.51 | 1.35 | 28 % (22 to 35) |

Trees that read the temperatures alone do as well overall, within 0.02 degree, as trees that also read the rain and the wind (up to 0.04 degree worse on the coast and in the mountains):
the smaller ones were kept.

## Decision

1. The minimum of each of the next three days is worked out **in shadow** at the 279 stations kept out of the learning, stored next to the database, served by no route and read by
   no field. What `/v1/point` serves does not change.
2. It is **off unless the owner turns it on** (`VIGIE_DAILY_MINIMUM_SHADOW=1`), and needs the gateway and an Open-Meteo of the instance's own. **The public API is never asked**, even
   when the instance is down.
3. Four turns a day, nine hours after each run. The learning only saw the runs of 00 UTC: the files say what the later ones are worth.
4. What is missing stays missing: without one of the four models at a place, that place has no minimum that day; without a server, the turn has no file.
5. **How it will be judged, written before the first file.** After 30 days, the minimum is compared with what the stations measured from midnight to midnight, against
   `meteofrance_seamless`. It is worth serving if its mean error is lower by 10 % or more on each of the three days, with a 95 % interval on the right side (days and departments drawn
   again), and if it is not worse in the plain, on the coast nor above 800 m. The turn of 9 UTC decides: it reads the runs of 00 UTC, as the learning did. The three others are scored
   apart, and must not be worse than `meteofrance_seamless`. On the third day `/v1/point` serves Open-Meteo's `best_match`, which is not stored here: it is read again afterwards, for the
   same stations and days, in Open-Meteo's archive of previous runs, and must be beaten too, by the turn of 9 UTC alone (that archive holds runs at least 72 hours old: a later turn would
   have the advantage). Otherwise the calculation is changed or dropped.

## Consequences

- 24 requests a day to each of the two servers, 1.2 s for the 279 stations (a turn run once against them on 2026-12-24); none to a provider. The visitors come first: nothing is asked
  while the instance is left aside, and a failure here does not leave it aside for them. On the gateway, a failed read counts towards its circuit breaker as anyone's does; the next one comes five
  minutes later. About 20 KB a turn, 10 MB for the 120 days kept.
- If it is served one day, it will be under a name of its own or named in `derived`: it is a calculation, not Météo-France's forecast (ADR 0001).
- To serve it anywhere, the height, the distance to the sea and the ground around would be needed at any place: here they are only known at the stations.

## Not chosen

- **`app/services/mos.py`** (ADR 0107): it reads LightGBM's own text, a row at a time in pure Python. The trees of the learned rain are already read with NumPy, from a small file.
- **A fifth model, ECMWF's AIFS**, which the trial had: the instance does not hold it. With it the error was 2 to 4 % lower still (0.03, 0.04 and 0.06 degree): a reason to add it, not to wait
  for it.
- **Correcting what `/v1/point` serves at once**: a trial on an archive is not the live data, as for the learned rain (ADR 0113).
