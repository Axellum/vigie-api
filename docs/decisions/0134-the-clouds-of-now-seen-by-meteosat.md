# 0134. The clouds of now and of the next two hours in France, from the image of Meteosat

- Status: proposed. Off by default, in the answers as in shadow; the owner decides whether an instance turns either on.
- Date: 2026-12-26
- Relates to: [ADR 0028](0028-weather-of-france-from-the-meteo-france-models.md), [ADR 0082](0082-rain-now-measured-by-the-radar.md), [ADR 0101](0101-rain-now-intensity-measured-by-the-radar.md), [ADR 0123](0123-fog-measured-by-a-near-station.md)

## Context

The clouds of now are those of a forecast several hours old. EUMETSAT gives, every 15 minutes, an image that says for each point whether
Meteosat sees a cloud there (Cloud Mask), 18 to 19 minutes after its time, on its public map service.

It was compared with what 117 stations measure (the part of the sky under clouds), on 40 days of September to December 2026, 33,640 pairs.
The settings were learned on 20 other days. Error in points of cover; "same sky" is the share of the hours in the right one of three
classes, those of the icons (under 20 %, 20 to 79 %, 80 % and more).

| | Forecast served | Image now only | Image, then faded (chosen) | Image moved with the wind, and another model |
|---|---:|---:|---:|---:|
| Now | 23.4 / 61.7 % | 16.9 / 74.2 % | 16.8 / 74.3 % | 16.9 / 74.2 % |
| In 1 hour | 23.5 / 61.3 % | 23.5 / 61.3 % | 19.4 / 70.0 % | 18.1 / 69.6 % |
| In 2 hours | 23.6 / 61.2 % | 23.6 / 61.2 % | 20.9 / 64.4 % | 19.5 / 64.6 % |
| Part of the gain of the last column | 0 | 41 % | 84 % | 100 % |
| Clear to overcast, or back, between now and 1 hour (measured: 3.5 %) | 0.5 % | 8.3 % | 0.0 % | 2.3 % |

- The gain now is 28 % of the error (95 % interval 22 to 34), 42 % by day and 20 % by night: both are clear, so there is no rule for the night.
- In mist (the nearest other station sees less than 5 km) the image does worse than the forecast: 18.4 points against 14.3, on 529 pairs.
- AROME-PI was tried too: it does better than the forecast served, but not better than ICON with its limits set again, and stops at 5 hours.

**What this does not prove.** These 40 days had already served to compare other versions: they help to choose, they are not an examination of this one.
The forecast compared is ARPEGE, read as it was published then. The stations are mostly at aerodromes. January and February are still to come.

## Decision

1. **The simplest version that keeps three quarters of the gain, without a jump**, a rule written before the figures above: the image as it is for now, then mixed
   with the forecast already served, 0.8 of the image in 1 hour and 0.65 in 2 hours, in a straight line between, **nothing after 2 hours**. No image is
   moved, no other model is asked for. The part of the image is that of the cloudy cells within 10 km.
2. **One reading for everyone.** The image of metropolitan France (410 by 360 cells, about 9 KB) is asked for once every 15 minutes, 20 minutes after its
   time, by a task of its own: 96 requests a day, 320 at most. An answer only looks at what is in memory. It never waits.
3. **50 minutes at most.** The image is 34 minutes old at the latest when all goes well: one may be missing, not two. The time is the one the answer
   says, as the server gives the nearest image it has without an error. A new time on the same image is refused.
4. **When in doubt, the answer of today**: no image or an old one, a cell of an unknown colour, the visibility of the stations not known, mist at the
   nearest station within 20 km, the radar not read, rain, snow or fog now, rain measured within 1 km or announced within the hour. Outside metropolitan France
   (by country), nothing changes.
5. **The icon and the cover move together.** The code of a sky without rain nor fog (0 to 3) is worked out again from the new cover at the limits its source uses
   (20, 50 and 80 %). A code of rain, snow, thunderstorm or fog is never touched, nor the cover at the start and at the end of its hour: no clear sky under a shower.
6. **What changes**: `current.weather_code`, and for the hours up to two ahead `cloud_cover_pct`, `weather_code` and the clouds by level (`hourly`, `sky_hourly`, `code_hourly`) of
   `/v1/point`, and the same fields of the places of `/v1/points` asked at an altitude, the only ones whose rain is read on the radar. No field is added. The credit of EUMETSAT is in
   `weather_attribution` (`attribution` of `/v1/points`) when the image changed something, and only then.
7. **A level never covers more than the whole sky**: it is cut to the new cover. When the image adds clouds, their level is not known and none is raised.
8. `current.model_weather_code` stays null: it is the code the Home Assistant integration goes back to when it reads the radar again.
9. **Two switches**, read at start: `VIGIE_CLOUD_IMAGE=1` puts the image in the answers; `VIGIE_CLOUD_IMAGE_SHADOW=1` stores the difference and shows nothing. With neither, nothing is read
   and the answers are, byte for byte, those of before.

## How it will be judged, written before the first file

In shadow, at each round hour, the forecast served at the 117 stations goes through the same functions, and both are stored for the hour and the two that follow
(`cloud-image-shadow/`, 400 days). January and February 2027 are compared with the public measures of the stations. It is worth turning on when, over the two months:

- the error of the cover now is at least 10 % smaller than that of the forecast served, the interval by days staying above zero, and at 1 hour not larger;
- "same sky" is not lower, by day nor by night;
- clear to overcast or back between now, 1 hour and 2 hours is not more than one point above what is measured;
- an image was there for at least 95 % of the hours.

## Consequences

- Load, measured on a PC: 9 ms to read an image, in a thread; 150 KB held; about 0.25 ms for a place. The shadow asks the gateway 3 requests an hour (72 a day).
- A place at the edge of a shower, or an hour before rain, keeps the clouds of the forecast.
- The clouds by level can say less than the whole sky when the image adds a cloud.
- The towns of the map, the compact snapshot and the places of `/v1/points` without an altitude keep the forecast, as they do for the rain of the radar.
- Snow on the ground or a thin veil can be taken for the other; the stations at altitude are few.
- EUMETSAT's licence allows the use, a paid one included. No page read says how often its map service may be read by a program: the owner can ask before turning this on.
- The end of the service of Meteosat at 0 degree has no date that was found; its successor has a cloud mask of its own.

## Not chosen

- **The image moved with the wind, and ICON in place of the forecast served**: 16 % more of the gain, for a calculation of the movement and one model more.
- **The image for now only**: a jump from clear to overcast in the next hour 8.3 % of the time.
- **An image asked for by each visitor**, or tiles: thousands of requests for the same thing.
