# 0134. The clouds of now and of the next hours in France, from the image of Meteosat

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

- With the mix stopped dead at 2 hours, the cover moved by more than 60 points from one hour to the next 6.8 % of the time at a round hour, and 10.7 % at the end of an hour (measured: 7 %; forecast: 1 %).
  Fading it to nothing at 4 hours leaves 0.1 %, and the error in 3 hours goes from 23.7 to 22.1, but the icon is right a little less often then (59.3 % against 60.7 %): the price of having no jump. The two last weights were set by hand, not learned.
- Two of 1,595 images came without a single cloud, between two others at more than 90 %. The clearest true one had 16 %.
- The gain now is 28 % of the error (95 % interval 22 to 34), 42 % by day and 20 % by night.
- **By night the forecast is the better one where it says overcast and the image does not** (added on 2026-12-27, once this was looked at apart: low clouds are as warm as the ground).
  Error where the forecast has 80 % of clouds or more and the image less than 80 %, by height of the sun:

| Sun | Pairs | Forecast | Image |
|---|---:|---:|---:|
| Under the horizon, all | 2,798 | 30.8 | 47.1 |
| - more than 18 degrees under | 2,072 | 31.3 | 46.7 |
| - 18 to 12 degrees under | 81 | 48.0 | 39.9 |
| - 12 to 6 degrees under | 156 | 25.2 | 59.7 |
| - 6 degrees under to the horizon | 489 | 27.6 | 46.2 |
| 0 to 5 degrees up | 244 | 35.0 | 40.6 |
| 5 to 10 degrees up | 162 | 41.0 | 39.6 |
| Higher | 868 | 59.3 | 24.0 |

  Under the horizon the forecast is better by 16 points (95 % interval by days 6 to 25). With the image under 20 % alone, the difference (41.6 and 52.2) is not certain. The other way round, when the image adds
  clouds, it is the better one by night (46.5 and 14.8) as by day (44.3 and 15.0). Keeping the forecast there while the sun is down (point 10), on the 33,667 pairs that have the four hours:

| Error / same sky, now | Forecast served | Image | Image, with point 10 |
|---|---:|---:|---:|
| All | 23.6 / 61.3 % | 16.7 / 74.2 % | 15.4 / 77.0 % |
| Night, sun more than 6 degrees down | 23.4 / 61.6 % | 18.8 / 71.8 % | 16.6 / 76.2 % |
| Dawn and dusk, from there to 10 degrees up | 21.9 / 63.6 % | 16.6 / 74.1 % | 15.2 / 77.0 % |
| Day | 25.1 / 59.3 % | 13.5 / 78.3 % | the same |

  The gain now is 1.4 points (95 % interval by days 0.5 to 2.4); at 1, 2 and 3 hours the error goes from 19.5 to 18.1, 21.0 to 19.7 and 22.3 to 21.6. The rule was written after seeing these very days: the shadow has to confirm it.

- **The light under these clouds** (point 11; worked out on 2026-12-27, once the image was in service). The radiation is measured at 74 stations of Météo-France that an archive of AROME's forecast of the day before also has:
  a formula learned on the hours of the 20 days, then this code played on the 40 others, at 7, 10, 13 and 16 h UTC with the sun up. "Part" is the light over that of a clear sky, from 0 to 1.
  **The radiation of this archive is some 30 % too strong under a clear sky, which that of the answers of Vigie is not** (1.03 times a clear sky in the middle, on 86 clear hours of recorded answers, some of them repeated). The cause is not known.
  The forecast is thus brought down to the scale of what is served (0.785 of the archive), which is an estimate:

| Light of the hour that starts now, forecast then corrected | Pairs | Error of the part | Error, W/m2 | Part told | Part measured |
|---|---:|---:|---:|---:|---:|
| All | 7,603 | 0.183 then 0.147 | 60 then 48 | 0.66 then 0.60 | 0.60 |
| The image adds clouds: 80 % or more, under 50 % in the forecast | 389 | 0.457 then 0.222 | 150 then 77 | 0.97 then 0.49 | 0.52 |
| The image clears an overcast sky: under 20 %, 80 % or more in the forecast | 547 | 0.178 then 0.134 | 52 then 35 | 0.74 then 0.97 | 0.85 |

  The error in W/m2 goes from 57 to 49 in 1 hour, 59 to 53 in 2 hours and 66 to 61 in 3 hours. In the study of the formulas the error of the part falls by 0.039 now (95 % interval by days 0.026 to 0.053), then 0.024, 0.016 and 0.008.
  Scaling the forecast by the change of cover was tried: it does less well, with next to no gain from 1 hour on. That the light never goes up where the image has at least the clouds of the forecast was added after a first look at the 40 days: without it, the darkest skies of the forecast were made too bright.

- In mist (the nearest other station sees less than 5 km) the image does worse than the forecast: 18.4 points against 14.3, on 529 pairs.
- AROME-PI was tried too: it does better than the forecast served, but not better than ICON with its limits set again, and stops at 5 hours.

**What this does not prove.** These 40 days had already served to compare other versions: they help to choose, they are not an examination of this one.
The forecast compared is ARPEGE, read as it was published then. The stations are mostly at aerodromes. January and February are still to come.

## Decision

1. **The simplest version that keeps three quarters of the gain, without a jump**, a rule written before the figures above: the image as it is for now, then mixed
   with the forecast already served, 0.8 of the image in 1 hour, 0.65 in 2 hours, 0.35 in 3 hours and **nothing from 4 hours on**, in a straight line between. No image is
   moved, no other model is asked for. The part of the image is that of the cloudy cells within 10 km.
2. **One reading for everyone.** The image of metropolitan France (410 by 360 cells, about 9 KB) is asked for once every 15 minutes, 20 minutes after its
   time, by a task of its own: 96 requests a day, 320 at most. An answer only looks at what is in memory. It never waits.
3. **50 minutes at most.** The image is 34 minutes old at the latest when all goes well: one may be missing, not two. The time is the one the answer
   says, as the server gives the nearest image it has without an error. A new time on the same image is refused, and so is an image with less than 1 % of clouds.
4. **When in doubt, the answer of today**: no image or an old one, a cell of an unknown colour, the visibility of the stations not known, mist at the
   nearest station within 20 km, the radar not read, rain, snow or fog now or in the hour in progress of the forecast, rain measured within 1 km, rain announced in the next minutes (the hour, or the half hour where only the radar is read) or not known. Outside metropolitan France
   (by country), nothing changes.
5. **The icon and the cover move together.** The code of a sky without rain nor fog (0 to 3) is worked out again from the new cover at the limits its source uses
   (20, 50 and 80 %). A code of rain, snow, thunderstorm or fog is never touched, nor the cover at the start and at the end of its hour: no clear sky under a shower.
   Since 2026-12-27, a code of drizzle or rain beside less than 0.1 mm is already that of the clouds here (ADR 0127): such an hour follows the image when its amount is 0, as any dry one.
6. **What changes**: `current.weather_code`, and for the hours up to four ahead `cloud_cover_pct`, `weather_code` and the clouds by level (`hourly`, `sky_hourly`, `code_hourly`) of
   `/v1/point`, and the same fields of the places of `/v1/points` asked at an altitude, the only ones whose rain is read on the radar. No field is added. The credit of EUMETSAT is in
   `weather_attribution` (`attribution` of `/v1/points`) when the image changed something, and only then.
7. **A level never covers more than the whole sky**: it is cut to the new cover. What the image adds goes to the middle level:
   the image does not say the height, so this level is a guess, there so that a sky drawn from the levels has the clouds its icon has.
8. `current.model_weather_code` stays null: it is the code the Home Assistant integration goes back to when it reads the radar again.
9. **Two switches**, read at start: `VIGIE_CLOUD_IMAGE=1` puts the image in the answers; `VIGIE_CLOUD_IMAGE_SHADOW=1` stores the difference and shows nothing. With neither, nothing is read
   and the answers are, byte for byte, those of before.
10. **By night the image does not clear an overcast sky**: with the sun under the horizon, where the hour in progress of the forecast has 80 % of clouds or more (or, without an hour, where the weather of now is overcast) and the image
   less than 80 %, the answer stays the forecast's, for the four hours. The image still adds the clouds the forecast lacks. The sky of such a place can change at once, at sunset, at sunrise, and
   at a round hour of the night when the forecast goes over or under 80 %. The shadow does not see that: it compares the hours of one answer.
11. **The light of the drawn sky follows the clouds** (`shortwave_wm2` of `sky_hourly`, in the full answer): for the hours the image is in, that of a clear sky (Haurwitz's formula) less 60 % of the square of the cover the image sees, mixed with the
   forecast's by the same weights, and never above the forecast's where the image has at least its clouds: an image does not say how thick a cloud is. **`shortwave_wm2` of `hourly` and of `/v1/points`, `uv_index` and `sunshine_h` stay the forecast's**, for what reads them:
   the sun on ski runs and on hikes, and the chart of the radiation on the site. Nothing in this repository works from the radiation: neither the snow nor the learned temperatures.

## How it will be judged, written before the first file

In shadow, at each round hour, the forecast served at the 117 stations goes through the same functions, and both are stored for the hour and the four that follow
(`cloud-image-shadow/`, 400 days). January and February 2027 are compared with the public measures of the stations.
The shadow does not read the radar: the hours when the station itself measured rain, in the hour before or after, are left out, as an answer would have left the image out. It is worth turning on when, over the two months:

- the error of the cover now is at least 10 % smaller than that of the forecast served, the interval by days staying above zero, and at 1 to 3 hours not larger;
- "same sky" is not lower now, in 1 hour and in 2 hours, by day nor by night;
- a change of the cover of more than 60 points from one hour to the next, up to 4 hours, is not more frequent than what is measured;
- an image was there for at least 95 % of the hours.

Point 10 is judged on its own: `kept_overcast` says where it held the image back, and `share` what the image saw there. It stays if the forecast was the better one there over the two months.

## Consequences

- Load, measured on a PC: 9 ms to read an image, in a thread; 150 KB held; about 0.25 ms for a place. The shadow asks the gateway 3 requests an hour (72 a day).
- A place at the edge of a shower, or an hour before rain, keeps the clouds of the forecast.
- The card was drawn on made up answers, by day, in two of its styles: the clouds drawn follow the icon, both when the image adds a cover and when it clears it.
  Until point 11, the gold of an hour's head, the dotted curve of the light and the blue or the grey behind the clouds of the drawn sky could disagree with the icon.
- **Two radiations in one answer**: for up to five hours, `sky_hourly` and `hourly` can differ. The clients that draw the sky (the card, the Android app, Méridien) read `sky_hourly` first.
- **The light can change where the clouds do not**, as the image is in these hours too. Under a thin veil the image calls overcast, as the forecast does, the sky is drawn too dark (part told 0.45, measured 0.61), though nearer to the measure than before on average.
- **Mist is only seen where there is a station.** Some 157 stations give the visibility: over most of the country none is within 20 km, and the image is used there without this check. A station that is silent is not told from one that is not there. The shadow judges this check badly, few of its stations having a neighbour that near.
- Between two readings of a place, the Home Assistant integration reads the radar alone: for some ten minutes it can keep the sky of the image beside a shower nearby.
- When on, the visibility of the stations is read all the time (up to 240 requests a day), where it was read only for a visitor.
- The towns of the map, the compact snapshot and the places of `/v1/points` without an altitude keep the forecast, as they do for the rain of the radar.
- Snow on the ground or a thin veil can be taken for the other; the stations at altitude are few.
- EUMETSAT's licence allows the use, a paid one included. No page read says how often its map service may be read by a program: the owner can ask before turning this on.
- The end of the service of Meteosat at 0 degree has no date that was found; its successor has a cloud mask of its own.

## Not chosen

- **The image moved with the wind, and ICON in place of the forecast served**: 16 % more of the gain, for a calculation of the movement and one model more.
- **The image for now only**: a jump from clear to overcast in the next hour 8.3 % of the time.
- **An image asked for by each visitor**, or tiles: thousands of requests for the same thing.
