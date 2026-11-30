# 0074. The fresh snow of every ski area in one answer

- Status: accepted
- Date: 2026-11-30

## Context

The site's notification server is to warn a person who follows a ski area when fresh snow is coming: "15 cm or more in the next
48 hours" by default (lot 4 of the plan of the alerts, the notification server of `vigie-web`). It decides for every followed area,
every hour, whatever the number of people who follow them. The snow of a place already exists: `GET /v1/point?elevation=` gives the
days of a place at a height, with the day's `snowfall_cm`, and the app shows "7 days at the top" with it. But it is one reading per
area, two requests per position to the gateway, and calendar days, not the next 48 hours.

The 245 ski areas of `GET /v1/ski/areas` (ADR 0049) are a fixed list. The weather of the towns (ADR 0052) already reads a fixed list
in batches from instances of our own and keeps one answer ready.

## Decision

1. **`GET /v1/ski/snowfall`** gives, for every ski area of the list, the sums of the model's snow of each hour over the next 24 and
   48 hours (`snowfall_24h_cm`, `snowfall_48h_cm`), and the end of the first and of the last hour of the 48 that bring at least 0.1 cm
   (`snow_from_utc`, `snow_until_utc`: "by Thursday evening"). A sum is `null` when one of its hours is missing: never a partial sum.
2. **At the top of the area** (`top_m`, its highest lift station; else its foot; else the ground of its point), at the node of the
   weather grid of `/v1/point`: the same height, and so the same snow, as the "7 days at the top" of the site and the app. Open-Meteo
   chooses the cell whose height is nearest the one asked, which changes the snow: on 2026-11-30, over 5 days, La Grave had 0.4 cm at
   its top for 0 cm at its foot.
3. **Read from instances of our own only**, as the towns: the vigie-meteo gateway with `models=meteofrance_seamless` (AROME HD to about
   +51 hours, then ARPEGE) in the box of metropolitan France and Corsica, the self-hosted Open-Meteo elsewhere (no area of the list
   today), never the public Open-Meteo API. 100 areas a request, the heights in the same request (`elevation=`), 2 requests at a time:
   3 requests an hour for the list. Measured on the gateway of the public server on 2026-11-30: 100 areas in 0.5 s.
4. **On demand, once an hour**: an answer older than an hour is read again in the background when it is asked for, and served as it
   is meanwhile; nothing is read while nobody asks. The notification server asks every half hour. A batch that fails keeps its areas'
   previous reading, with its own time; the answer says `stale` past 3 hours. No scheduler task and no entry in the aggregator: the
   service is built at its first request (`ski_snowfall.shared`).
5. The answer is served already serialized, with an `ETag` and a 304, as `GET /v1/towns/weather`.

## Consequences

- An alert on fresh snow costs the gateway 3 requests an hour whatever the number of people and areas followed, and agrees with
  what the app shows at the top of the area.
- The threshold (15 cm in 48 hours), the "once per snowfall" and the quiet hours are the notification server's, not the API's: this
  answer only says how much snow the model gives.
- The licence is the one of `meteofrance_weather` (`not_verified` for a commercial use in `app/commercial.py`, as every Météo-France
  source read through the gateway); nothing new is read from Météo-France.
- Not done: the snow at the foot (a second height doubles the requests; the alert speaks of the top), the snow beyond 48 hours.
