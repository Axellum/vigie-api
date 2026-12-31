# 0152. The wind of a beach is that of the weather of the same place

- Status: accepted
- Date: 2026-12-31
- Relates to: [ADR 0016](0016-activity-verdicts-from-rules-of-ours.md), [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0133](0133-the-direction-of-the-wind-told-by-three-models.md)
- Amends: [ADR 0145](0145-the-gusts-of-the-next-two-days-told-by-three-models.md), which left the wind of the surf alone

## Context

On 2026-12-31, in a storm, the owner saw two winds for one place in the same app: a strong one on the page of the weather, a moderate one on the page of the beach.

Both were read as designed, from two models. The surf page asks Open-Meteo for a wind **without naming a model**. An instance of our own that does not hold Météo-France's models answers with ECMWF's: checked, the same values at the 171 beaches. Its cell of 9 km is chosen on land, 6 km from the beach in the median and 7 km inland at Hossegor. `/v1/point` reads Météo-France's models in France: AROME (1.5 km) up to 51 hours, then ARPEGE.

Which one is right was asked of the measures, at 25 stations of the Atlantic and Channel shore whose ECMWF cell is on land, as those of the beaches are (2026-09-24 to 2026-12-21, the forecast of the day before):

| | the surf page's | AROME |
| --- | --: | --: |
| Mean error of the wind (km/h) | 6.4 | 5.3 |
| Hours of 40 km/h or more: found | 22 % | 59 % |
| Hours announced at 40 km/h or more: false | 16 % | 29 % |
| Calm hours (under 10 km/h): found | 70 % | 61 % |
| Gusts of 70 km/h or more: found | 45 % | 60 % |
| Gusts announced at 70 km/h or more: false | 12 % | 24 % |

The surf page missed four strong winds out of five. AROME finds most of them, at the price of more false ones.

## Decision

1. **For the next 72 hours, the wind of a beach is that of the weather of the same place**: speed, direction and gusts, the hours that `/v1/point` tells, what several models tell included (ADR 0133 and 0145, when they are on). One fact, one number.
2. **After them, Open-Meteo's as before**, up to the seventh day. In the five hours after the last one the difference between the two fades out.
3. **Without them, nothing changes.** A gateway that does not answer, answers from an expired cache or takes more than three seconds, an hour without a speed, a direction or a gust: Open-Meteo's wind, as until then, and its credit alone.
4. **A beach reads the entries of the weather** (the same cache, the same cell of 0.05 degrees). **The list of all the beaches is one read** of each of our two servers, kept an hour or until midnight (the days that several models tell change then), and served three hours at most when the next ones fail. What the two other models said last stands in while they give no answer, as long as on the page.
5. The swell, the sunrise and the sunset, the tide and the rules of the rating and of the activities do not move. No field is added: the credit of the answer names Météo-France, and the comparison with a station says whose forecast it was compared with.
6. **The archive of the forecasts keeps Open-Meteo's wind** for every hour: a series without a break, to be judged as it was planned.
7. **On by default** where the gateway is set. **Going back**: `VIGIE_SURF_WIND_METEOFRANCE=0` and a restart. Nothing is stored.

It holds for the surf (`/v1/surf/spots/{id}`, `/v1/surf/overview`), the activities (`/v1/activities/{id}`, `/v1/activities/overview`), the lines of the sea for the displays, and the forecast a station is compared with.

## Consequences

- **On the forecasts of the day itself** (171 beaches, 72 hours from 14:00, a storm on its way): 3,075 hours at 40 km/h or more instead of 1,533, and 3,016 gusts of 70 km/h or more instead of 2,038. By daylight the rating was the same at 87 % of the hours, the verdict at 93 % for the surf, 92 % for the kite and 99 % for the boat.
- **False alarms rise** (the table above): a wind of 40 km/h can be announced and not come.
- **Requests**: none to a provider. The gateway gets 25 lists a day at most, and so does our Open-Meteo when the means are on, while a client asks for an overview; a server that fails is asked again every five minutes. The list of the 171 beaches is 95 cells: under 0.2 s and 0.6 MB for each server, measured, then 0.4 s of calculation in a worker thread. A page costs one request by cell and by hour, shared with the weather.
- The first visitor after an hour without a read waits for it, three seconds at most. The scheduler reads it for them while it keeps the overview ready.
- The wind of the hour in progress is the forecast of that hour, the current conditions of `/v1/point` those of its quarter: the two can differ, as they do on the page of the weather.
- **The list and the page of a beach are each read at their own time**, an hour apart at most: a new run in between is on one before the other. The page is the one that says what the weather says.
- `/v1/point` asked with `forecast_grid=0.01` ([ADR 0098](0098-fine-forecast-nodes-in-france-for-watched-places.md)) reads a finer cell; the beaches keep that of 0.05 degrees, and the two winds can differ by what separates two cells.
- When the gateway gives the hours but not the current conditions, `/v1/point` tells Open-Meteo's weather and the beach keeps Météo-France's hours.
- Where Météo-France's own hours have a gust under the wind of its hour, the beach and the weather both tell that wind as the gust ([ADR 0080](0080-hourly-values-labelled-by-the-start-of-their-hour.md), amended on 2026-12-31).

## What this does not prove

- One autumn and one week of storms: no summer, no sea breeze.
- A station is not a beach. The table was worked out at the point of each station; the answers read the cell of 0.05 degrees the place falls in, up to 3 km away.
- **After 51 hours** the wind is ARPEGE's: strong winds are found more often (40 % for 18) with more false ones (35 % for 19) for the same error, and its gusts are no better than those told until then. It was taken for one reason: a beach and the weather of the place say the same.
- The Mediterranean was not looked at for the beaches: none of the catalogue is there, and neither model was good at its strong winds.

## Not chosen

- **Another cell of the same model** (the nearest one, or one at sea): better than before, less good than AROME (in the week of the storm, 40 and 28 % of the winds of 40 km/h found, for 46).
- **Naming Météo-France's models in the surf's own request**: the instance that has the swell has them too, but the numbers of the weather would still differ (the means, the cell), and Open-Meteo's public API would give them to an instance without a gateway, against ADR 0028.
- **The highest of the two winds**: more strong winds found, false alarms added to false alarms.
- **Changing the rating**: with 40 km/h and more a few hours are still told good for the surf, since the wind is two points out of eight. A question of its own.
