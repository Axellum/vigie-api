# Home Assistant integration

*[Lire cette page en français](home-assistant.fr.md)*

**Just want to install it?** [Install Vigie in Home Assistant](install-home-assistant.md) ([en français](install-home-assistant.fr.md)): five steps with screenshots. This page is the full reference.

A personal project, made with the help of AI and shared in case it helps. It comes as is, with no promise of support
or availability. **This is not an official warning service**: the integration shows the warnings that a Vigie API
instance relays from the national weather services. They can be late, incomplete or wrong. Follow the warnings of your
national authorities, and do not let an automation be the only thing a decision rests on.

The integration (`custom_components/vigie`) reads the official weather warnings of one place from an instance of this
API (`GET /v1/vigilances`, see [the API](api.md#official-weather-warnings)) and gives Home Assistant:

- a **maximum level** sensor (`none`, `yellow`, `orange`, `red`) with the list of the warnings in its attributes;
- a **warning active** binary sensor (yellow or above);
- a **vigilance** event entity that fires `new`, `upgraded` or `ended`, to start automations;
- a **weather alert** sensor, the same warnings in the format of Home Assistant's Météo-France integration, for the cards
  written for it (and, with the weather option, a **next rain** sensor in that format; both described below,
  [ADR 0046](decisions/0046-home-assistant-meteo-france-format-sensors.md));
- and, as a layer of their own, the **earthquakes** near the place (`GET /v1/earthquakes`, USGS and EMSC): a **strongest
  earthquake** sensor and an **earthquake** event entity that fires `new_earthquake` once per earthquake. They are not
  official warnings and never change the three entities above;
- and, with the option **Weather of the place and dashboard card** (on by default), the **weather** of the place
  (`GET /v1/point`, a weather entity) and four sensors: **rain in the next hour**, **strongest gust of the next hours**,
  **next high tide** and **gap to the normal**. The same option feeds the **dashboard card** that ships with the integration (below, ["The dashboard
  card"](#the-dashboard-card), [ADR 0042](decisions/0042-home-assistant-weather-of-the-place-and-card.md)).

It needs no screen, no key and no package beyond what Home Assistant ships. It does not issue anything: it reads the public
instance, or one you run yourself (["Run your own"](run.md#run)).

If you prefer the weather integration you already use in Home Assistant (Météo-France, Open-Meteo, Met.no), untick the option:
the entry then keeps the warnings and the earthquakes only.

Its tests run against Home Assistant 2026.10.2. The warnings were tried on one running Home Assistant installation on
2026-10-20. On every change, the `install` job of the workflow installs it in a Home Assistant that never ran, the way
"Install" and "Configure" below say, on the oldest Home Assistant `hacs.json` accepts and on a newer one; see "Develop" for
what the tests do and do not cover.

## Install

[Install Vigie in Home Assistant](install-home-assistant.md) goes through it step by step: the Marketplace (Home Assistant
2026.11 and later), HACS (2026.10) or by hand, then updating, going back to an older version and uninstalling.

The Marketplace and HACS both install and update the folder `custom_components/vigie`; `hacs.json` at the root of the
repository is for that. The dialog of the Marketplace shows the version it installs: another can be picked, pre-releases only
when you allow them. A new integration needs no restart there; an update does
([Marketplace documentation](https://www.home-assistant.io/integrations/marketplace/),
[release notes of 2026.11](https://www.home-assistant.io/blog/2026/11/04/release-202611/)). By hand or with HACS, a new custom
integration is only found at start.

## Configure

| Field | Meaning |
| --- | --- |
| Name | Names the device and its entities. Prefilled with "Vigie" and the name of your home. |
| Place | The point whose warnings are read: a warning counts when its area contains it. Prefilled with the `zone.home` coordinates; pick another point on the map for a holiday home or a boat. |
| Advanced: address of the instance | Prefilled with the public instance, `https://vigie.auxfilsdesidees.fr`; or your own, for example `http://vigie.local:8080`. It is checked by a read of `/v1/health` (it must answer like a Vigie API); a missing `http://` is added. |

**One entry per place.** The same instance can be added again for another place, and each entry is a device of its
own. The same address and the same place (to about 11 m) is refused as already configured.

**Options** (the cog of the entry):

| Option | Default | Meaning |
| --- | --- | --- |
| Poll interval | 5 min (1 to 60) | How often the instance is read. It is also the fallback of the push (below). |
| River radius | 5 km (1 to 50) | In France, how far from the place a river section (Vigicrues) still counts. The API's own default is 5 and its maximum 50. |
| Earthquake radius | 300 km (10 to 3000) | How far from the place an earthquake counts. This value is a setting, not a measure of danger: a strong earthquake far away can be felt, a small one nearby may not be. |
| Earthquake minimum magnitude | 4.5 (4.5 to 9) | The smallest magnitude shown and announced. The feeds the API reads list nothing below 4.5. |
| Weather of the place and dashboard card | on | Adds the weather entity and the four sensors of "Weather of the place" below, the *Next rain* sensor, and the data of the dashboard card. Untick it to keep the warnings and the earthquakes only: the weather routes are then not read at all. |
| Experimental pre-alert for Turkey (unofficial) | off | **A test, being improved, not an official warning.** Adds the sensor below for a place in Turkey, read from an instance that runs the pre-alert (`VIGIE_PREALERT_TR=1`; the public instance may or may not). |

Changing an option reloads the entry. **Reconfigure** (the three dots of the entry) changes the address, the place or
the name without losing the entities.

The screens are in English and French (`translations/`), following the language of Home Assistant. The entity ids are
built from the translated names: with an entry named "Vigie Home" and English, `sensor.vigie_home_maximum_level`,
`binary_sensor.vigie_home_warning_active`, `event.vigie_home_vigilance`, `sensor.vigie_home_weather_alert`,
`sensor.vigie_home_strongest_earthquake` and `event.vigie_home_earthquake` (in French: `..._niveau_maximal`,
`..._vigilance_active`, `..._vigilance`, `..._vigilance_meteo`, `..._seisme_le_plus_fort`, `..._seisme`). With the weather
option: `weather.vigie_home` (named after the entry), `sensor.vigie_home_rain_in_the_next_hour`, `sensor.vigie_home_next_rain`,
`sensor.vigie_home_strongest_gust_next_hours`, `sensor.vigie_home_next_high_tide` and `sensor.vigie_home_gap_to_the_normal` (in
French: `..._pluie_dans_l_heure`, `..._prochaine_pluie`, `..._rafale_la_plus_forte_prochaines_heures`, `..._prochaine_pleine_mer`,
`..._ecart_a_la_normale`).

## Entities

### Maximum level (sensor)

An `enum` sensor: `none`, `yellow`, `orange`, `red`. It is the highest level among the warnings that cover the place and
are **in force or announced** (the API lists both; each warning has its `onset`, so a template can tell them apart).

**Unknown is not "none".** The state is `none` only when a source answers for the place, nothing is found and nothing
is hidden. It is *unknown* (`unknown`, no state) when:

- no source covers the place (the attribute `note` says so), for example a country with no source;
- in a country of the place (two near a border), no general source answered, or only with an answer read over three hours ago
  (`sources` shows each status). Vigicrues, the tsunami messages and Norway's NVE tell of a few hazards only: alone, they do not
  allow `none`. A warning already read that is still in force keeps its level;
- a warning exists but its level cannot be read (the API's table does not cover the source's word);
- a source lists warnings that the API cannot place on a map (`not_matchable` counts them; see "Limits").

A level that was found is always shown, even when something else could not be graded or placed: it is then a lower bound.
When the instance cannot be reached at all, the entities are *unavailable*, which is a third, different thing.

Attributes (the credit of the sources that answered is the standard `attribution` attribute):

| Attribute | Content |
| --- | --- |
| `count` | Number of warnings in force or announced. |
| `by_phenomenon` | The highest level of each phenomenon the warnings name: `{"flood": "red", "thunderstorm": "yellow", "wind": "yellow"}`. The groups are the API's: wind, rain, thunderstorm, snow-ice, heat, cold, flood, avalanche, coastal, fire, fog, other. A warning with no phenomenon is not in it. |
| `by_family` | The highest level of each family of phenomena of the API (`GET /v1/families`): `{"rain-flood": "red", "thunderstorm": "yellow", "wind": "yellow"}`. Rain and floods are one family, as are snow, ice and avalanches; fog is its own; a warning whose phenomenon is unknown is `other`; a tsunami message is `tsunami`. A warning without a level is not in it. |
| `vigilances` | The warnings, highest level first, at most 20: `id`, `source`, `country`, `level`, `phenomenon`, `headline`, `event`, `area`, `onset`, `expires`, `issuer`, `web`, `distance_km` (a river section). A value the source did not give is left out. |
| `omitted` | How many warnings the list left out. The list is cut by count (20) and by size (12,000 bytes of attributes, well under the 16 KiB the recorder keeps), so the attributes can never make the state unrecordable. |
| `sources` | For each source asked: `source`, `country`, `status` (`ok`, `stale` when the last answer is served, `unavailable`). A source that does not answer also has `last_read`, when it last did (absent when nobody knows). |
| `not_matchable` | Warnings listed by the sources that cannot be matched to a point. |
| `note`, `disclaimer` | The API's own notice when no source covers the place, and the notice the sources ask to publish (MeteoAlarm). |
| `server_time`, `unreadable` | The instance's clock at the read, and how many items of the answer could not be read (absent when 0). |

`headline` is the issuer's own headline in the language of Home Assistant, else in English, else in the first language the
issuer gave. It is never translated here. It is cut to 300 characters for display only. The long texts (description and
instruction) are not kept in the attributes: ask the API (`/v1/vigilances`) or follow `web`.

**Why attributes and not one sensor per phenomenon?** There are twelve groups and a place sees two or three of them at a
time, so twelve sensors would be mostly `none`. One attribute keeps the entity list short, is read the same way by a
template (`state_attr('sensor.vigie_home_maximum_level', 'by_phenomenon').wind`), and bounds the size.

### Warning active (binary sensor)

`on` when the maximum level is yellow or above, `off` when it is `none`, unknown when the level is unknown (the same rules).

### Vigilance (event)

Fires `new`, `upgraded` or `ended`. The event data are those of one item of `vigilances` (`level`, `phenomenon`,
`headline`, `area`, `onset`, `expires`, `source`...), plus `previous_level` for `upgraded`.

The events come from comparing each read of the instance with the one before. The rules are the API's own for its pushes:

- the first read after the start of Home Assistant (or after a change of the entry) is the **baseline**: what was
  already in force fires nothing;
- the same warning is recognised by its source, country, phenomenon, the source's own word for it and its area codes,
  **not by its identifier**: MeteoAlarm re-issues a warning as a new document, with a new identifier, when its level
  changes, so an upgrade would otherwise look like one warning ending and another one starting. Two warnings of the
  same kind for the same area (one in force, one tomorrow) are one warning, the stronger;
- `upgraded` is a higher level, both known; a lower level is not an event (the sensor shows it);
- a source that does not answer ends nothing: what it said before stands until it answers again, and a source that
  answers for the first time after the baseline sets its own baseline;
- an answer that could not be read whole ends a warning only once its own end is past;
- while MeteoAlarm stands in for the national service of a country, its copies of the warnings are shown but fire nothing: a
  warning that appears meanwhile fires `new` when the national service is back, if it is still in force;
- when one read brings several changes, each one is delivered as its own event.

Example, verified by the tests (`tests_ha/test_documentation.py` plays it): a notification when a warning of at least
orange appears or goes up. The entity id is the one of an entry named "Vigie Home".
The first line of the condition matters: after a restart or a cut of the instance, the event comes back as it was, which is no new warning.

<!-- example:automation -->
```yaml
alias: Vigie, orange or red warning
triggers:
  - trigger: state
    entity_id: event.vigie_home_vigilance
conditions:
  - condition: template
    value_template: >-
      {{ now() - as_datetime(trigger.to_state.state, now() - timedelta(days=1)) < timedelta(minutes=1)
         and trigger.to_state.attributes.event_type in ['new', 'upgraded']
         and trigger.to_state.attributes.level in ['orange', 'red'] }}
actions:
  - action: notify.notify
    data:
      title: "Vigie: {{ trigger.to_state.attributes.level }}"
      message: >-
        {{ trigger.to_state.attributes.headline }}
        ({{ trigger.to_state.attributes.area }})
```

### Strongest earthquake (sensor)

The magnitude of the strongest earthquake within the radius in the last 24 hours, as its sources reported it (USGS and
EMSC; one earthquake when both report it). Its attributes: `title` (the source's words, magnitude and region), `time`,
`distance_km` and `bearing` from the place (calculated by Vigie), `depth_km`, `magnitude_type`, `latitude` and `longitude`
of the epicentre (so the map card shows it), `reported_by`, then `count`, at most ten `earthquakes` (the strongest first;
`omitted` says how many are left out), the settings (`radius_km`, `min_magnitude`, `hours`), `sources` (whether USGS and
EMSC answered) and `attribution`, the credit of the sources.

It is **unknown when no earthquake matches**, not 0: a magnitude nobody reported is not a number. `count` is then 0 when a
source answered, and null when none did (nothing can be said).

### Earthquake (event)

Fires `new_earthquake` with the earthquake's data (`id`, `title`, `magnitude`, `time`, `distance_km`, `bearing`, `depth_km`,
`latitude`, `longitude`, `sources`), **once per earthquake**:

- the first read after the start of Home Assistant is the **baseline**: an earthquake of before fires nothing;
- an earthquake read again fires nothing, nor does the same earthquake reported later by the other source under its own
  identifier (within two minutes and 100 km, the rule the API merges them by);
- nothing fires under the minimum magnitude.

An example: a notification for an earthquake of magnitude 5.5 or more.

<!-- example:earthquake-automation -->
```yaml
alias: Vigie, strong earthquake nearby
triggers:
  - trigger: state
    entity_id: event.vigie_home_earthquake
conditions:
  - condition: template
    value_template: >-
      {{ now() - as_datetime(trigger.to_state.state, now() - timedelta(days=1)) < timedelta(minutes=1)
         and trigger.to_state.attributes.event_type == 'new_earthquake'
         and trigger.to_state.attributes.magnitude | float(0) >= 5.5 }}
actions:
  - action: notify.notify
    data:
      title: "Vigie: earthquake"
      message: >-
        {{ trigger.to_state.attributes.title }}
        ({{ trigger.to_state.attributes.distance_km }} km)
```

### Pre-alert, experimental and unofficial (sensor, only when its option is ticked)

**Not an official warning.** Levels computed by Vigie from the ECMWF forecast for the province of Turkey the place is in,
with thresholds of its own ([ADR 0011](decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) and its amendment): a test
being improved, for testers who are told what it is. Measured on 2026-10-25 against the orange warnings the press reported, it
reached level 2 on the day for 63 % of the warned provinces of 2026 (71 % the day before) and missed every wind warning of the
test. The official warnings of Turkey are the Turkish State Meteorological Service's (MGM): follow them.

The state is today's highest level, in Vigie's words: `none`, `watch`, `strong` or `severe` (never the MGM's colours). Its
attributes: `experimental` (true), `official` (false), `notice`, `province`, `province_code`, `run_utc` (the ECMWF run),
`day`, `days` (each local day with each phenomenon's value, unit, level and the province's three thresholds), `quality`,
`official_warnings_url` and `attribution`. It is unknown when the run gave no level for today, and **unavailable** when the
instance does not run the pre-alert (404) or the place is not in Turkey (422). It reads the instance every 30 minutes (two
runs a day) and never changes the warning entities. Its entity id ends in `_pre_alert_experimental_unofficial`.

### Weather of the place (weather entity and four sensors, only when its option is ticked)

The values are those of `GET /v1/point` as the instance gives them: in France the models of Météo-France (AROME, ARPEGE, AROME
Outre-mer), elsewhere Open-Meteo, said by the standard `attribution` attribute. A value the answer does not give is unknown,
never filled in. The entry reads `/v1/point` every 10 minutes, the tides every 6 hours and the normals of the month every 12
hours (`/v1/tides` and `/v1/climate/normals`; their 404, inland or outside France, is kept as "nothing there" for the same time).
Where the rain is given by 5 minutes (metropolitan France, Martinique, Guadeloupe), the rain of now is read again in between:
`/v1/rain/soon` between 3 min 30 s and 3 min 55 s past each 5-minute boundary (UTC; each installation has its own second), just after each image of Météo-France's radar is out, so that a
shower of 5 or 10 minutes is shown while it falls (read every 10 minutes at any minute, the radar image used was 6 minutes old
at the median and up to 19). It changes the rain sensors and the condition of the weather entity, nothing else.

- **Weather** (`weather`): the current weather (condition, temperature, apparent temperature, humidity, pressure, wind, gust,
  bearing, UV index) and the **days** of the answer, dated at midnight of the place's own day. The **hours** are offered only when
  the instance gives them (`hourly`, ADR 0040); an instance without them offers the days only. The condition comes from the WMO
  code of the answer; "clear night" is decided by the sun at the place, not at the home of Home Assistant. Where the API reads
  the radar of Météo-France for the rain of now (metropolitan France, Corsica, Martinique and Guadeloupe, ADR 0082), that code
  follows the radar: rain measured on the place makes the condition rainy, and pouring when the rain measured is heavy (ADR
  0101), no rain measured around it makes a rainy code cloudy. Each hour of `weather.get_forecasts` also has, beside Home
  Assistant's own keys, the clouds by level (`cloud_coverage_low`, `cloud_coverage_mid`, `cloud_coverage_high`, %) and the light
  (`solar_irradiance`, W/m², the mean over the hour that starts at its time, 0 at night). A key is left out of an hour whose source
  does not give it, never 0 instead: read it with a default. Past the 72 hours of `hourly`, the hours go on to the end of the hourly
  series of the same answer (14 days at most), with what those series know: the temperature, the rain, the condition, the clouds
  by level and the light. The other keys (wind, dew point, apparent temperature, pressure, chance
  of rain, total cover, UV index) are not there. So far ahead the
  models step by 3 then 6 hours: the hours in between say no more than they do.
- **Rain in the next hour** (mm): the sum of the four 15-minute steps of the answer's nowcast (`rain_nowcast`), with the steps,
  the start of the first (`start_utc`, UTC epoch seconds), `rain_expected_60m` and `max_mm_h` in the attributes. **Unknown when
  one step is unknown**, never 0. The steps are the hour from the 5-minute boundary at which the API read the rain with
  Météo-France PIAF; with Open-Meteo (outside France, or when PIAF gives no full hour) the first step is a quarter-hour already
  over, the one that ended when Open-Meteo answered ("Times of the steps" in [the frame contract](embedded-frame.md#rain5m)).
  The card's "rain in about N min" counts from now and skips the steps already over. In metropolitan France
  the attributes also give the twelve 5-minute rates of Météo-France PIAF (`rate_5m_mm_h`, mm/h, read at about 1 km of the
  place) and `slots`, the nine slots of the former Météo-France "rain in the hour" (5 minutes for the first half hour, then 10;
  each `start`, `minutes`, `mm_h`, the 10-minute slots keep the stronger of their two rates); elsewhere both are null.
  **Whether it rains now** (`wet_now`) is measured by the latest image of Météo-France's radar where the API reads it
  (`wet_now_source` `radar`, with `radar_utc`, `radar_mm_h`, `radar_near_mm_h` and `radar_far_mm_h`, ADR 0082; in
  metropolitan France it also rains when the forecast's step of now is wet and the radar measures a shower within 5 km,
  ADR 0100), else the forecast's step of now (`forecast`): PIAF is published a quarter of an hour after its time, so its step
  of now is a forecast made before. The first slot (the 5 minutes of now) is then the radar's when it measured rain on the place
  (otherwise the forecast's step), and so is the start of the Météo-France-style "next rain" sensor while it
  rains; the card says "it is raining" from the radar too. These, the 5-minute rates and `start_utc` are those of the latest
  read of `/v1/rain/soon` (every 5 minutes, see above), the quarter hours those of `/v1/point`. The condition of the weather
  entity follows the radar as the API sets it (rain now turns a sky without precipitation into rain, at the strongest rate
  measured within 1 km of the place or else the forecast's; rain measured on the place sets the intensity of the model's rain or showers, ADR 0101; no rain
  now and none within 1 km turns rain into an overcast sky; the rule is
  `custom_components/vigie/rain_now.py`, checked against the API's).
  In Martinique and Guadeloupe the API gives only the **next half hour** (Météo-France's radar extended by Vigie,
  `horizon_minutes` 30 in the attributes, ADR 0050): the sensor and the Météo-France-style "next rain" sensor stay **unknown**
  (the hour is not known), the attributes give the two quarter-hours and the six 5-minute rates, and the card says
  "no rain in the next half hour" or "rain in about N min", its Day page "within the half hour", credited to the radar extended
  by Vigie.
- **Strongest gust of the next hours** (km/h): the strongest gust of the next 6 hours of `hourly` when the instance gives them,
  else of the short-term forecast (`short_term`, AROME-PI in France, its own horizon); attributes `at`, `forecast` (`hourly` or
  `short_term`) and `horizon_minutes`. Unknown when neither gives a gust: it is never made from the mean wind.
- **Next high tide** (a time): the next high water of `/v1/tides`, its `height_m`, the next low water and its height, and the
  credit of the tide model. Unknown inland.
- **Gap to the normal** (°C, a temperature difference): today's forecast maximum at the place minus the normal maximum of the
  month (1991-2020) of the nearest Météo-France station (`/v1/climate/normals`, read twice a day). Attribute `verdict`, the same
  judgement as the Meridien screen: `heat_record` (forecast maximum above the heat record of the month) or `cold_record`
  (forecast minimum below the cold record), only for a station that still measures; otherwise `near_normal` under 1 °C,
  `above_normal` or `below_normal`. The other attributes: `forecast_max_c`, `forecast_min_c`, `normal_max_c`, `normal_min_c`,
  `min_gap_c`, `mean_gap_c` (the mean of the two gaps, the rule of the card's Climate tab), `heat_record_c` and
  `heat_record_date`, `cold_record_c` and `cold_record_date`, `forecast_rain_mm` (the rain forecast for the day), `rain_record_mm` and
  `rain_record_date` (the record of rain in one day of the month), `month`, `station`, `station_distance_km`, `station_altitude_m`,
  `station_active`, `sheet_edited`. The sheets give the normals and records of a **month**, never of a day; a station at
  another altitude than the place can differ by several degrees. Unknown outside France and its overseas territories, the day
  the month changes until the normals are read again, and when a value is missing (never 0).

In France and its overseas territories (where the normals answer), the entry also reads the wind measured now by the nearest
Météo-France station (`/v1/stations/wind`, in a box of 0.3° on each side of the place, some 30 km) and, every hour, the forest fire
danger of the department (`/v1/forest-fire`, Météo-France, June to September) and the pollen index of the commune (`/v1/pollen-index`,
Atmo France), and every 3 hours the moisture of the soil (`/v1/soil-moisture`, Météo-France): in metropolitan France and Corsica only,
the instance answering "not covered" elsewhere; every 3 hours too, what the nearest Météo-France station measured yesterday
(`/v1/climate/recent?days=1`). Every hour too, the gases of the stranded sargassum (`/v1/sargassum/gases`, Madininair's
bulletin of each day at noon): in Martinique only, "not covered" elsewhere. Everywhere, every 3 hours, the next solar eclipse
the place sees (`/v1/sky/eclipses`, then `/v1/sky/eclipses/{date}` for that one: its contacts, the Sun at its maximum and the
clouds of that hour, API ADR 0061); its times are said in the place's clocks of that day from Home Assistant's time zone when it
is the place's (summer time may have started or ended by then), else in UTC. That measure, those answers, the normals and the verdicts of a
spot (`/v1/activities/{spot_id}`, read only when a card asks for a spot within 60 km, and kept 30 minutes) go to the dashboard
card, not to entities: they are too large for the attributes of a state.

**For the card**, the integration answers twenty-seven commands on Home Assistant's own WebSocket: `vigie/card/entries` and
`vigie/card/spots` (for the card's editor), `vigie/card/data` (what the card shows for one entry, with the verdicts of
`spot`, an identifier or `auto` for the nearest spot within 20 km), `vigie/card/beach` (a beach of the Sea page: `spot`, any
spot of the instance), `vigie/card/mountain` (a station of the Mountain page: `lat`, `lon`, and `top_m`, `base_m`, `ski_area` and `name`,
all optional), `vigie/card/ski_areas` (the ski areas near a station, for the editor), `vigie/card/place` (the Place page), `vigie/card/map`, `vigie/card/places`, `vigie/card/towns`, `vigie/card/towns_now` (the summary of the towns whole), `vigie/card/town_places` (the beaches and ski areas of France in a box, from the summary of the towns), `vigie/card/wind_field`, `vigie/card/tide_field`, `vigie/card/tide_ports`, `vigie/card/wind`, `vigie/card/radar` and `vigie/card/basemap` (the Map page), and `vigie/card/favorites`, `vigie/card/favorites/set`
and `vigie/card/favorites/subscribe` (the beaches kept for the Sea page), `vigie/card/saved_places`, `vigie/card/saved_places/set` and
`vigie/card/saved_places/subscribe` (the places kept from the Map page), `vigie/card/data_at` (the card shown for one of them:
`lat`, `lon`), and `vigie/card/stations`, `vigie/card/stations/set` and `vigie/card/stations/subscribe` (the stations kept for the
Mountain page). The card never calls the instance itself.
The images of the forecast wind and the tiles of the rain radar come through views of Home Assistant, with the login of the
screen (`/api/vigie/{entry_id}/wind_field/{level}/{stamp}.png`, `/api/vigie/{entry_id}/radar/{area}/{epoch}/{z}/{x}/{y}.png`).

**A station of the Mountain page** is read only when a card asks for it: four requests to the instance, the weather at its top
and at its base (`/v1/point?elevation=`, without the sea), its avalanche bulletin (`/v1/avalanches`) and the snow on the ground
from its base to its top (`/v1/snow/depth`, asked only when the altitude of the base is known; ADR 0053), kept 10 minutes and
shared by every screen; at most 6 stations are kept. The answers are trimmed to what the page draws. An instance older than
`elevation` answers at the altitude of its forecast cell: the integration then says so (`elevation_ignored`) rather than draw the
same weather as the top and the base. The instance reads the weather at the altitude snapped to its grid (50 m by
default: 2 420 m is read at 2 400 m) and gives it in `coordinates.elevation_m`; the integration draws it when it is within half
of the largest step an instance can set (1 000 m).

**The altitudes of a station come from its ski area** when they are not typed: the integration reads the ski areas within 30 km of
the station (`/v1/ski/areas`, once a day for each place) and takes the one chosen in the editor (`ski_area`), else the nearest
whose name is the station's (a slip or two of typing allowed: "coterets" is Cauterets), else the one the station stands in (within
1 km); the highest end of its lifts is the top, the lowest the base (the ground at the lift stations: the IGN's RGE ALTI in France,
ADR 0059, the Copernicus DEM elsewhere). The nearest area alone is not enough: a point of the valley of Cauterets is 2.9 km from
Luz Ardiden and 3.1 km from Cauterets. An altitude typed wins over the area's. Without an area the base is the altitude of the
forecast cell and the top is to be typed: the page says so, and reads nothing at a height nobody gave. The page names the area
its altitudes come from, and credits the IGN and OpenStreetMap (OpenStreetMap and Copernicus outside France).

**The runs of a station's area** are read with it, once a day for each area (`/v1/ski/pistes/{area_id}`, ADR 0109 of the API,
the same identifier as `/v1/ski/areas`): an instance without the route, or an area outside the ones it covers, gives no runs and
the page draws no block for them. The instance answers one line for each stretch of a run in OpenStreetMap; the integration
gathers the stretches of one name (accents and case aside) that touch, an end of one within 300 m of the line of the next, into
one run: its highest top, its lowest bottom, its hardest grade, the summed length, and the aspect most of its drop faces. Two
runs of one name in two valleys stay two lines. A read of the runs or of the areas that failed is not tried again for 10 minutes:
the page comes at once without them meanwhile, and the runs are read with the weather, never after it. At most 150 runs are kept, the highest first. The areas near the
station (at most 4, its own left out) come from the same reading of `/v1/ski/areas`.

**The Place page's water and risks** are read only when a card asks for it, in France: the known risks of the place of the entry
(`/v1/risks/place`, Géorisques, read again once a day) and the rivers and groundwater near it (`/v1/water/levels`, Hub'Eau,
every 15 minutes), both trimmed to what the page draws and kept on disk with the weather (ADR 0057 of the API). In Martinique the
page has a Sargassum tab: every commune of Madininair's bulletin, the nearest first, a dot per sensor coloured by its H2S
level, the highest value, and the sites from "medium" named under it (the answer comes with the weather, not with the page).
Until the next solar eclipse the place sees is over, a last tab, Eclipse: the Sun drawn at the maximum as the place sees it,
the day, the kind of eclipse here and the share of the Sun hidden (or the length of totality or of the ring), the beginning, the
maximum and the end with the height of the Sun, and the clouds of the hour of the maximum as the website says them: a bar for the
same hours of the ten past years and one for the 51 scenarios of the ECMWF ensemble (from about 14 days before; dashed until
then), each clear (25 % or less), in between, cloudy (75 % or more), and within 48 hours the hourly forecast's cover.

**A beach of the Sea page** (a spot ticked in the editor or kept with a star on the Map page, or the one of `spot` when none
is) is read only when a card shows the Sea page: its forecast hour by hour (`/v1/surf/spots/{spot_id}?days=3`: the first
27 hours for the Sea page, the 72 of its outlook for the Surf page), the water and the air at its cell (`/v1/point`: the sea for the
water, the hours and the days of the weather for the Beach page), the monitored bathing sites within 2 km (`/v1/sea/places`, France: the
class of their water over four years), its verdicts (`/v1/activities/{spot_id}`) and, where the spot has a survey, the profile of its sea
floor (`/v1/surf/spots/{spot_id}/seabed`, [ADR 0084](decisions/0084-home-assistant-card-surf-and-beach-pages.md)), kept 30 minutes (the
bathing sites and the sea floor a day) and shared by every screen; at most 6 beaches are kept. The answers are trimmed to what the pages draw.

**The landscape of the Sea and Mountain pages** ([ADR 0144](decisions/0144-the-landscapes-of-the-website-in-the-card.md)) is the
website's: the beach or the mountain itself for a few places of France, an illustration elsewhere, at the hour chosen. The integration
serves it beside the card (`/local/vigie/landscapes/` or `/vigie/landscapes/`): no other site is asked, and nothing is loaded before
one of these pages is shown. It stays still with `animations: none`, when the device asks for less motion and on a screen that does
not keep up. That folder is under the AGPL, as the website, with its own credits; the rest of the integration is MIT.

**The Map page** ([ADR 0048](decisions/0048-home-assistant-card-map-page.md)) is read when a card that has it is idle or opens it: every spot of
the instance with the verdict of each activity, the best of the daylight hours of the next 24 as on the website's pins
(`/v1/activities/overview`), and the swell, the wind and the tide of the hour under way (`/v1/surf/overview`), kept 30 minutes;
and the places of the French coast, ports, slipways, anchorages, dive and bathing sites (`/v1/sea/places`, the whole
catalogue by pages of 500, some 4,000 places in 9 requests), kept a day. Both are shared by every screen. The map itself is
drawn by MapLibre GL JS 6.14 (BSD 3-Clause), which the integration serves beside the card (`/local/vigie/maplibre/`, with
compressed copies, or `/vigie/maplibre/`): no CDN. A card without the Map page never loads it; a card with it loads it
once its data are drawn, when the browser is idle, and makes the map only when the page opens.

**The background of the Map page** is OpenFreeMap's, in the website's two styles. When the instance's website serves its own
copy of the low zooms (the whole world up to zoom 5, France and its overseas departments up to 8: vigie-web
`docs/basemap.md`), the card draws the website's style, which reads those tiles there, a few times lighter, and OpenFreeMap's
for the others. The integration reads that style (`/data/basemap/dark.json` or `light.json` of the instance's address) and
gives it to the card (`vigie/card/basemap`), kept an hour, since the website serves it to its own pages only; the tiles
themselves are open to any address and kept a year by the browser. An instance without that copy (an API on its own) answers
nothing there, and the card draws OpenFreeMap's style as before; so does a card that has not had the style within 3 seconds.

**The weather of the towns of the Map page** is read only while a card shows that layer: the card sends the cells of the
weather grid (0.05°) of the towns the background names in view, 40 at most (`vigie/card/towns`), and the integration answers
from what it keeps, after one request of the instance's `/v1/points` for the cells it does not have or that are older than
15 minutes. One reader per instance serves every entry and every screen: a public server answers `/v1/points` 20 times a
minute and 100 times an hour for an address, which every screen of a house shares, so the integration sends 5 requests
at once then one every 6 seconds, and 75 an hour at most (three quarters, a quarter being left to the other clients of the house), and waits
for the `Retry-After` of a 429. It answers what it has and the seconds
after which to ask again (`retry_s`; `paused` when the hour's share is used up). Not the website's own `/data/towns.json`:
that route belongs to the site, not to the API, and another instance does not have it. The answers are trimmed to what the
pills and the sheet draw.

**At the moment "now", the pills come first from the API's summary of the towns** (`GET /v1/towns/weather`, ADR 0052 and
0089 of the API), as on the website: one answer the API keeps ready for a fixed list of about 3,800 towns, with the
conditions of each cell of the grid and the rain of its next 3 hours. The card asks with `now`; each town whose cell the
summary holds comes with its row (`now`) and needs no `/v1/points`, and only the other cells are read as above. The
integration asks the summary when a card asks for "now" and the one it holds is older than 5 minutes (the answer's
`max-age`), with its `ETag` (a 304 while the API has not read its towns again, twice an hour); a row read more than 2
hours ago is not drawn, and an answer the API says cannot be used (`stale`, not `ok`) is dropped at once: those cells
are read through `/v1/points`. The rain of a pill drawn from a row is the model's 3 hours (`rain_3h_mm`). Once its cell
is read in full (another moment of the bar and back, the sheet of the town) and while that reading is fresh (read from
the instance less than 15 minutes ago: the integration says how old each reading is, `age_s`, as it serves a cell it
kept at once and reads it again behind), the pill is drawn from it, as on the website: its rain is then the nowcast's by
5 minutes over the next hour (PIAF, in France; a step not known adds nothing), then the model's hours after the nowcast,
taken by their time. The credit under the map names the sources of both when both are drawn. The other moments of the bar
and the sheet of a town read the cell in full, as before. The summary is one more request of the API's general zone on a
public server (300 a minute for an address), not of `/v1/points`'s.

**The towns stay where they are when the map moves.** The card asks for that summary whole (`vigie/card/towns_now`: every row, about
4,900 cells and 0.4 MB on Home Assistant's own network, once for every card of the page, then only when the integration holds a
newer one, told by its `tag`), so that a town the map comes to has its weather at once. Its name is drawn first in any case, its
weather when it is known. Each town has a zoom from which it is drawn, worked out once from the importance of the towns and the room
of their pills, never from the view: moving the map takes none away, coming closer only adds some, going away takes each away once.
Now and then a town still gives its place to a more important one that the background had not named yet. The beaches and the ski areas
take the room the towns leave: one comes in only when it can stay for half a zoom at least.
An integration without this command is asked for the towns of each view, as before.

**The wind of the Map page** is two more layers, off at first, turned on in the layers' menu. **The forecast wind**, drawn as
trails that move with it as on the website's map: the card asks the list of the grids of the hour (`vigie/card/wind_field`,
from the instance's `/v1/wind/field`, [ADR 0038](decisions/0038-forecast-wind-of-the-map-as-images.md)), then the images of
the levels the view needs (the world, Europe, France) through the view above; the integration reads an image once and keeps
the last six for every screen, and gives only the images of the last two lists. The list is asked again every 10 minutes and
when the hour turns. The trails are drawn only while the page is seen: another page, a hidden tab or a screen turned off
stops them, and turning the layer off takes them away (with `prefers-reduced-motion`, they stay still). **The wind
measured**, a badge for each Météo-France ground station and each buoy, in the colour of its mean, its beak toward where the
wind goes, the gust in small when it is well above the mean; where two would touch, the strongest is kept; a tap opens its
sheet. The integration reads every station (`/v1/stations/wind`) and every buoy (`/v1/sea/buoys`) at most every 6 minutes, as
they measure, and answers the points of the box the card asks for (`vigie/card/wind`, a little larger than the view). A legend
under the map says the hour of each and their colours, or that the wind is not available. An integration or a Vigie
without the weather does not offer them.

**The rain radar of the Map page** is one more layer, off at first, as on the website's map and the app's: the rain the
Météo-France radars measured over France, the Antilles, La Réunion or New Caledonia (France when the view overlaps it, an
area overseas when the centre of the view is in it, from zoom 3), the last 8 images (35 minutes), the newest shown at first.
A panel at the bottom left of the map gives its time, a button that plays the images in a loop (600 ms each, 1.5 s on the
newest), a slider, the legend of the instance and a note: measured, not a forecast. The card asks the list of the area
(`vigie/card/radar`, from the instance's `/v1/radar/{area}`) when the layer is turned on and every 5 minutes, and draws the
newest image alone until the radar plays or its slider moves, then all of them. The integration reads a list at most every
2 minutes and relays only the tiles of the images it gave out, inside their zooms; a tile never changes, so it is kept (1,500
at most) and two screens that ask it at once share one request. The tiles go to the instance 4 at a time and 200 a minute at
most, under the 300 requests a minute of a public server for an address; a 429 pauses them for its `Retry-After`. The
radar plays only while the page is seen.

**One star on every sheet of the map**, first in its last row, filled when the place is kept; a second press takes it away, and a
third, before leaving, brings it back as it was (its name, its icon, its rank). A surf spot goes to the beaches of the Sea page; a
town, a beach, a bathing site or a ski area is kept at once with its own name among the places below; a point has no name yet, so its
star asks for one. A beach that is also a surf spot has one star, the spot's. A mountain kept near a ski area (5 km) is a tab of the
Mountain page too, after the stations and six in all; the star in the tab of the station shown takes it away (a press on a station of the
configuration writes the list of the entry, as the editor does, see below). The list of the "Places" button and the
menu of the name in the head show the three kinds together, and a place shown by the card has its star beside its name.

**Where a beach or a mountain kept is shown** is chosen in its sheet, under its star, the same way for both: "Home" (the menu of the
name in the head), the page of its kind ("Sea" or "Mountain"), or both, as it is when it is kept. One stays ticked: the star is what
takes a place away. The list of the "Places" button and the map always show everything kept. A page shows six at most: a seventh is
kept on the home page, and its sheet says so. The choice belongs to the entry (`show`, `home` or `page`, on the place or the station;
beside the list for the surf spots), and a card of before leaves it as it is. An integration of before drops it at its first change of the list
(everything is then shown in both), and keeps six surf spots at most. A beach that is not a surf spot has its
tab on the Sea page too, with its weather, the waves offshore and the tide, and says that there is no detailed forecast; one within a kilometre of
a beach listed on a lake or a river has neither waves nor tide.

**The beaches kept for the Sea page** belong to the entry, in Home Assistant's storage (`.storage/vigie.favorites`), not to a
dashboard: a star on the phone shows on the tablet at once (`vigie/card/favorites/subscribe`), and it needs neither the rights
of an administrator nor a dashboard saved again. At most 20, 6 of them on the page, each a spot of the instance, near the place or not. Until some are
kept, the card shows the beaches of its configuration (`beaches`); removing the entry removes its list. A beach the instance no
longer lists stays kept until it is taken away, and does not keep the others from changing. When Home Assistant does not keep a
change made in the editor, the list of before comes back and the editor says so.

**The stations of the Mountain page** belong to the entry too (`.storage/vigie.stations`, at most 6): the editor writes them for
every screen a moment after the last change, without the dashboard being saved, and the open cards follow at once
(`vigie/card/stations/subscribe`). Like the beaches and the places, any user of Home Assistant can write it, without the rights of an
administrator. Until the list is written once, each card shows the `stations` of its configuration; the first change in the editor
of a card writes its list for the entry, and that list then comes before the `stations` of every card, even those that had others:
add these to the list in the editor to see them again. The editor never takes `stations` out of a card's configuration: they stay
as a fallback, shown when the entry has no list (its file lost or not written, the entry removed and added again) or with an
integration older than these commands, which is then the only place where they are changed. Removing the entry removes its list.

**The places kept from the Map page** ([ADR 0081](decisions/0081-places-kept-from-the-card-map.md)): a double click, a long
press or a right click on the map shows the weather of that point in a sheet, read for its cell like a town's
(`vigie/card/towns`). It can be kept under a name (40 characters at most) and an icon: a house in the country, a fishing spot.
The places belong to the entry, like the beaches kept (`.storage/vigie.saved_places`, 20 at most, seen by every screen at once
through `vigie/card/saved_places/subscribe`), and show in the list of the "Places" button and on the map, where they and the
place of Home Assistant are drawn as towns: the same pill, the same weather at the moment of the bar, with a small round mark.
They come before the towns and the pins of the spots. One kept at a beach, a ski area or a town of the map, or under its name, has
one pill for both: its own, with the band, the tide or the snow of that one, whatever its icon; the other pill is back when its
own has no room. Elsewhere the icon says what the place is: with "Beach" its pill has the flag of the
beaches and its sheet the sea, the tide and the UV index; with "Mountain", the peaks, the altitudes and the snow of the ski area
of its name within 30 km, else of the nearest one within 10 km, named with its distance and read where it is, not where the place
is. A
point less than 100 m from a place kept already is that place: keeping it selects the place instead of making a second one. Once
one is kept, the name of the place in the head of the card lists them: the whole card then shows that place (its home page, its
details, its warnings and its normals; not the Sea page, nor the rivers and the risks of the Place page, which are those of the place of Home Assistant), until the
place of Home Assistant is chosen again or the card is left alone a minute (unless it is set to stay on its page, `idle:
none`). The integration reads such a place only when a
card asks (`vigie/card/data_at`): its weather, its tide, its normals and its warnings, through the same instance, kept as
long as those of the place of Home Assistant (10 minutes, 6 hours, 12 hours; the warnings 5 minutes), for 8 places at most; the rest of what the card shows for the place of Home Assistant (the wind
measured, the forest fires, the pollen, the earthquakes, the spot) is not read for it, and the card shows nothing in its stead.
Removing the entry removes its places.

**What the card shows is kept on disk too**, so that after a restart of Home Assistant the card and its Map page answer before
the instance does. The weather of the place, its tide, its normals, the spots, their verdicts, the map's overviews and the places
of the coast are written to `.storage/` with the time each was read, a minute at most after a read. A file is written only when
what it holds was read again, and without indentation: `vigie.cache.<entry>` (the weather of the place, its tide, its normals,
its forest fire danger: about 75 KB, every 10 minutes), `vigie.spots.<entry>`, `vigie.activities.<entry>`,
`vigie.overview.<entry>` and `vigie.surf_overview.<entry>` (each when a screen asked for it, every 30 minutes at most, the spots
once a day), `vigie.places.<entry>` (once a day) and `vigie.towns.<digest of the instance's address>` (the towns of the Map
page). On a real Home Assistant this took the writes from about 140 MB a day (one file of every part, indented, at each
weather read) to about 11 MB, and 13 MB more at most while a screen keeps showing the Map page. At the
start they are read back first: a part within its period is used as it is; one past it but within a few hours or days (ours,
`*_KEEP` in `const.py`, not a fact of a source) is served at once and read again in the background; an older one is read and
waited for, as before. The weather of the place is used again only when it was read less than an hour before: its first read
then goes in the background, and the entry no longer waits for it (the warnings are still read before the entry is set up,
as before). Nothing is changed in what is kept: `read_utc` in `vigie/card/data` is the time the weather was read. The places
are served from this copy while they are read again each day (nine pages in turn). Removing the entry removes its files.

### For the cards written for Météo-France's integration (two sensors)

Some dashboard cards were written for Home Assistant's own Météo-France integration: the Météo-France weather card of HACF,
Weather Plus Card. Two sensors give them Vigie's rain of the hour and warnings in that integration's exact format
([ADR 0046](decisions/0046-home-assistant-meteo-france-format-sensors.md)), so they show them without any change on their side.
Weather Plus Card finds both by itself; in the card of HACF, set `rainForecastEntity` and `alertEntity` to them.

- **Next rain** (`sensor.vigie_home_next_rain`, in French `..._prochaine_pluie`; with the weather option): the start of the
  first part of the hour that is not dry, unknown when the whole hour is dry or not known. `forecast_time_ref` is the start of
  the hour (ISO, UTC) and `1_hour_forecast` the word of each of the nine parts of the hour, keyed as Météo-France's integration
  keys them: `"0 min"` to `"25 min"` by 5 minutes, then `"35 min"`, `"45 min"`, `"55 min"` for the three parts of 10 minutes.
  In metropolitan France the nine slots of Météo-France PIAF; elsewhere the four 15-minute steps of the forecast model spread
  over them, a part across two steps taking the stronger (a model, not a radar). The words are Météo-France's
  from the rate: below 0.2 mm/h `Temps sec`, below 1.6 `Pluie faible`, below 6 `Pluie modérée`, then `Pluie forte`.
- **Weather alert** (`sensor.vigie_home_weather_alert`, in French `..._vigilance_meteo`): `green`, `yellow`, `orange` or `red`
  (`green` where the maximum level says `none`, unknown where it is unknown), and one attribute per phenomenon of the warnings
  in force or announced, in Météo-France's words: `Vent violent`, `Pluie-inondation`, `Orages`, `Inondation`, `Neige-verglas`,
  `Canicule`, `Grand-froid`, `Avalanches`, `Vagues-submersion`, each with `Vert`, `Jaune`, `Orange` or `Rouge`. A warning for
  rain that floods is `Pluie-inondation`, a river flood `Inondation`; fire, fog and other warnings only count in the state.

- **Vigilance today** and **Vigilance tomorrow** (`sensor.vigie_home_vigilance_today` and `..._vigilance_tomorrow`, in French
  `..._vigilance_aujourd_hui` and `..._vigilance_demain`; only where Météo-France's warnings read the place, so France and its
  overseas territories), in the format of the HACF "Vigilance Météo France" integration, for **its card**
  (`custom:meteo-france-vigilance-card`, [`hacf-fr/meteo_france_vigilance`](https://github.com/hacf-fr/meteo_france_vigilance)),
  which then needs no Météo-France key: `type: custom:meteo-france-vigilance-card` and `entity: sensor.vigie_home_vigilance_today`
  are enough. The state is the highest colour of the local day (`green`, `yellow`, `orange`, `red`; unknown when Météo-France's
  source did not answer, its answer is over 3 hours old, or a warning cannot be graded or placed), and `phenomena` lists each phenomenon of the day with its word,
  its colour and its slots, as Météo-France published them. The card's title is the name of the entry. There is no national map
  (the API serves none) and no separate coast sensor; the day changes at the next read of the API.
  ([ADR 0086](decisions/0086-home-assistant-vigilance-sensors-for-the-hacf-card.md).)

These words stay in French whatever the language of Home Assistant, as in Météo-France's integration: the cards compare them.
For automations, prefer the maximum level and the rain of the next hour, which keep the API's values.

## Ready-made automations

Four automations to import with a button, then fill in without YAML: *Settings → Automations → Blueprints*. You choose what they do (a
notification, a cover, a valve). They ship with the integration's files but are not added on their own.

| Automation | What it does | |
| --- | --- | --- |
| **Laundry before the rain** | Acts when rain is expected within the minutes you choose, at most once every two hours. | [![Import: Laundry before the rain](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Flaundry_before_rain.yaml) |
| **Awning before the gusts** | Acts when the strongest gust forecast for the next 6 hours reaches your limit. A forecast, not a measure: keep the wind sensor of the awning. | [![Import: Awning before the gusts](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Fawning_before_gusts.yaml) |
| **Orange or red warning** | Acts when an official warning appears at the place or goes up, at the levels you choose. | [![Import: Orange or red warning](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Forange_or_red_warning.yaml) |
| **Watering unless it rains** | At the time you choose, waters only if too little rain is forecast for the next hours. It does not know the rain that has fallen. | [![Import: Watering unless it rains](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Fwatering_unless_rain.yaml) |

None of them is a safety device: a forecast can be wrong, and when the instance is down nothing is said (the garden is watered).

## The dashboard card

The weather, the warnings, the sea and the normals of the place, on pages one swipes or picks in a bar, in the spirit of the
community's Météo-France card. It ships with the integration (`custom_components/vigie/frontend/vigie-card.js`), so there is
**no resource to add by hand**, and it always matches the integration that feeds it. After an update of the integration, a
reload of the page is enough.

To see it before installing anything: the [online demo](https://axellum.github.io/vigie-api/), this card on answers of the API
recorded at three public places (`demo/`; `python tools/record_card_demo.py` records them again). Its Map page draws on
OpenFreeMap's background, the one other site the demo calls.

How the frontend gets it ([ADR 0044](decisions/0044-home-assistant-card-as-a-dashboard-resource.md)): where the dashboards keep
their resources in storage (the default) and the configuration has a `www` folder, the integration copies the card to
`www/vigie/` (with a compressed copy) and lists it itself in *Settings, Dashboards, Resources* as
`/local/vigie/vigie-card.js?v=…`, like the cards of HACS. The card is then there from the first second of a restart of Home
Assistant, before the integrations are set up. Otherwise (resources in YAML, no `www` folder when Home Assistant started), Home
Assistant loads it from the integration's own path on every page, as before; a dashboard opened while Home Assistant starts then
shows "Configuration error" until the page is reloaded. Removing the last Vigie entry removes that resource and that copy.

The card keeps its last answer, in the browser, and draws it at once while it asks Home Assistant again, so it appears with the
other cards; an answer older than 30 minutes is not drawn, and a request that fails shows its error, never the answer kept.

Add it like any card: edit a dashboard, *Add card*, "Vigie". Its editor sets everything below; in YAML:

```yaml
type: custom:vigie-card
entry_id: 0123456789abcdef   # optional: the Vigie entry (the first one with the weather option when left out)
name: Home                   # optional: the name shown (else the name of the entry, without "Vigie")
pages: [home, details, place, sea, map, mountain]   # optional: the pages shown, in this order (`details` is the Day page; `alerts` and `normal` of an older card are the Place page, `surf` and `plage` the Sea page)
start_page: home             # optional: the page it opens on
idle: return                 # return: back to the opening page after a minute untouched; cycle: the next page every 20 s; none
idle_delay: 60               # optional: the seconds untouched before it (5 to 3600; 60 for return, 20 a page for cycle when left out)
idle_pages: [home, map]      # optional: the pages cycle goes through (all of them when left out)
spot: auto                   # auto: the nearest spot within 20 km; none; or the id of a spot (the editor lists the spots within 60 km)
beaches:                     # optional: the beaches of the Sea page, at most 6, each a chip (without them: the spot above),
  - biarritz-plage-des-corsaires   # until a star or the editor keeps some for the entry (see below); the id of a spot
weather_entity: weather.home # optional, outside France: this entity on the home page instead of the weather of Vigie
forecast_style: clouds       # the hours and the days of the home page: clouds (like the Meridien screen, the default), classic or sky
hours_style: sky             # optional: the style of the hours alone (else forecast_style)
days_style: classic          # optional: the style of the days alone (else forecast_style)
home_blocks: [now, sky_band, rain_hour, season, hours, days]   # optional: the blocks of the home page (all of them when left out)
home_order: [now, days, hours]   # optional: the order of those blocks; the ones left out follow in the usual order
home_hours: 48               # optional: how many hours the strip has, 24, 48 or 72 (all it has when left out)
home_days: 7                 # optional: how many days the strip has, 5, 7, 10 or 14 (all it has when left out)
home_touch: day              # what a touch on an hour or a day opens: day (the Day page, the default), none, or a page of the card
rain_style: auto             # the rain of the hours and the days in the three styles: auto (each style's own, the default), veil, ribbon, columns or figures
wind_style: auto             # the wind of the hours and the days in the three styles: auto (each style's own, the default), band, pills, line or figures
sky_animation: false         # true: the drops fall and the lightning flashes (to the ground in the drawn sky, in the icons of the other styles)
icon_style: meridien         # the weather icons: meridien (the screen's, the default), line, duo or badge
text_size: normal            # normal, large (15% larger) or larger (30%): the whole card, which gets taller, but the map of the Map page and what lies on it (less on a narrow card)
density: normal              # the room around and between the blocks: normal, compact or airy (the home page is then a few pixels taller)
animations: auto             # none: nothing moves (no drops, no lightning, no trails of the wind, no sliding of the tides)
wind_unit: kmh               # kmh, kn (knots), ms (m/s) or mph; the Wind tab of the Sea page opens in knots unless ms or mph is asked
temp_unit: c                 # c or f; a weather entity shown on the home page keeps its own units
stations:                    # optional: the stations of the Mountain page, at most 6, until the editor keeps some for the entry (see above)
  - name: Gourette           # the name shown
    latitude: 42.96          # the position (the editor sets it on a map)
    longitude: -0.335
    ski_area: ski-gourette-1a2b   # optional: the ski area whose lifts give the altitudes (else the one of the name, or of the position)
    base_m: 1350             # optional: the altitude of the base, in metres (else the area's lowest lift end, or the forecast cell's)
    top_m: 2400              # optional: the altitude of the top, in metres (else the area's highest lift end)
```

The id of a ski area is the one of `GET /v1/ski/areas` (`ski-gourette-1a2b` above is made up); the editor lists the areas within
30 km of the position, nearest first, and says under each altitude what an empty box takes.

**Why both altitudes**: a forecast cell is about 5 km wide, and in the mountains its altitude can be far from a station's
(measured on 2026-11-27: the cell of Gourette sits 320 m above the village and is 2.6 °C colder). The Mountain page asks the
weather of the top and of the base each at its own altitude.

**The hours and the days of the home page** come in three styles. *Clouds*, the default, draws them as the Meridien screen
does: the clouds by level (high, middle, low), the light of the sun, a curve of the temperatures, the rain in a veil at the
finest step of the answer, as the drawn sky, with its amount under each hour and each day, then the wind and its gust; its days
shade each night from the top of the clouds to just above the amounts, under the icons, the clouds and the veil, darker in the
light theme so that it shows there as in the dark one. *Classic*
gives a tile to each hour and each day, closer to the first versions of the card: the icon, the temperatures, the rain (its
amount, and under it its chance), the UV from 3, the snow, the sunshine, the wind and its gust. Both head each hour and each day with a
small header, tinted from plain to gold by its sunshine, as the drawn sky. *Drawn sky* (`sky`) gives each hour and each day a case with a small header (the hour; the
day), coloured from plain to gold by the sunshine (the light of the hour; the hours of sunshine of the day over its daylight), and the sky of the Meridien screen painted under it: night to day with the sunrise and the sunset, grey under the clouds and blue in the sun, the stars at night and
the glow of the dawn and the dusk; the three layers of clouds packed at the top, as thick as they cover, the bolt of a storm in them; under them what
falls (drops, drizzle, snow, hail, fog), the rain slice by slice and the rest from the weather code of each hour, over a
veil of the rain (blue by day, darker at night); the temperatures written on the
sky; at its foot, just over the wind, the arc of the sun from sunrise to sunset, at the height the sun really reaches at the
place (low in winter, high in summer, on a scale that goes to the highest day of the year there; two dotted lines behind it are the
highest day, golden, and the lowest, blue; in the hours the band is taller, and writes the highest height of each day in degrees and
is graduated at 30 and 60 degrees), filled with the light forecast (only where the
answer gives it), and the rain in a veil under the line of the arc, as high as it falls hard (the same logarithmic steps as the
columns of the other styles), in shades of blue up to 16 mm/h, then orange, and red from 32 mm/h. Beside it, the path of the
moon from its rise to its set at its real height, on the same scale as the sun's (the API gives its height at the transit, `altitude_deg`; the card works out the rest from the rise, the transit and the set, to within a degree; a moon higher than the sun's highest day goes a little over the band, its disc always on its arc; in the hours its height in degrees is written beside its disc), its top at the transit, filled in silver dots with the moonlight to expect (its lit
part, less the middle and low clouds, at night only), the disc at the top in its phase and lit on the side seen from the place,
from the passes the instance computes (`moon` of the answer: an instance that does not give them draws no moon); the times of the
sun and the moon are not written over the hours, a point at the foot of the arc of the sun marks its rise and its set. Under the sky, the wind is a
band tinted by its force (slate under 20 km/h, then the six steps of its figures, darker; a strong gust counts for 60 % of its
speed), with where it comes from, its speed and, 5 km/h or more above it, its gust in a small chip after it. The days start tomorrow (the hours have today), with
one day less in view than in the other styles, for larger cases; their curve writes the high and the low of each day, at their
hour and inside its column (the other styles write its peaks and dips). The current hour has a case twice as wide with its details at the finest
step of the answer: the temperature of now, the light in W/m², its rain by 5 minutes (the drops over the minutes of
the nowcast that rain, the step of now as the radar measures it) and its amount, the wind of now and the strongest gust of its
quarter hours. The sky is a picture: it stays dark in the light theme. All three show the
same 72 hours and scroll the same way.

**The storm and the frost, the same in the three styles.** A bolt marks each stormy hour, at the top right of its tile, column
or case, and follows the name of each stormy day, in the colour of its level: AROME's lightning over the hours it forecasts
(France, about two days), and past them or outside France a weather code of storm (95 to 99), counted as likely; no bolt when
neither gives one. The temperatures take their colour from one scale for the whole card: from 0 °C down, colours of their own,
lavender to violet, then magenta as it gets colder; a figure written "0°" or below takes them. From 1 °C up: blue, white at 14 °C,
green from 18 to 20, yellow up to 24, then red at 35, in darker tones on a light theme (`docs/temperature-scale.json`, the reference of
every Vigie display). The curve of the days writes one low a night and one high a day, at their hour. The curves of the clouds and of the drawn sky mark 0 °C with a dashed
line when they go through it, which gives way to the figures written across it. The feels-like and the water of the sea are
coloured as the air. Each figure reads at 4.5:1 at least where it is written: on the card and the tiles, on the columns of the
clouds style (through their tint at the height of the figure, under the whole figure: across the edge of a night or of two days,
on both), and on the scene of the beach, dark in both themes.

**The figures of the strips in the colours of their steps, and no dash.** A figure takes the colour of its step, the same as
in the tables of the Sea and the Mountain, and keeps the colour of the text under the first. In the classic and clouds styles:
the wind and the gusts from 20, 29, 39, 50, 62 and 75 km/h (force 4 to 9 of Beaufort: blue-grey, yellow, orange, brick, pink, purple; one scale for the whole card, the compass, the band of the drawn sky, the tiles of the Sea page and the badges of the Map page included); the rain of
an hour in its classes, one scale for the whole card (blues, then orange from 16 mm/h and red from 32), and the rain of a day in the class of its wettest hour; the chance of rain from 30 and 60 %
in the first two classes of the rain; the sunshine of a day from 1, 3 and 6 hours in golds; in the classic style, the fresh
snow from 1, 5 and 20 cm in lavenders. In the light theme, each class has a deeper blue of its own, from
#356d8b: the pale blues do not read there. Only the radar of the Map page keeps the colours of its images, with its legend. In the drawn
sky, the rain of the hours and of the days takes the same classes; the wind
stays white on its band, and the gusts take the same six steps in the pills and the line. Each reads at 4.5:1
at least on the card and on a day's tile and a night's, in both themes; in the clouds style each reads on its column where it
is written (the line of the sunshine of a day on the gold of a sunny column). The temperatures keep the colours of their scale: on the classic
tiles they read as they are, and the clouds style makes each read on its column where it is written. No dash: a value the
answer does not give is left out; the days of the classic style have no bar from their low to their high, and the rain of the
clouds style no line under it.

**Each strip its style, and only the blocks wanted.** The hours and the days can each take their own style (`hours_style`,
`days_style`; `forecast_style` sets both, as in the cards set up before them). The rain and the wind take the same drawings in
the three styles (`rain_style`, `wind_style`); `auto`, the default, keeps each style's own: the veil and the band of the wind's
force in the drawn sky, the veil and the figures in the clouds, the figures in the classic. The rain can be a veil (`veil`), a
ribbon (`ribbon`), thin blue columns (`columns`, the days by 3 hours) or its figures alone (`figures`); the wind a band tinted
by its force (`band`), pills (`pills`), a curve over the band of its gusts (`line`) or its figures alone (`figures`). A drawn
wind carries its gusts, and the days of the classic and clouds styles write it without its unit; on their tiles its curve,
its figures, its arrows and its gusts read at 4.5:1 in both themes. The cards set up before keep `sky_rain` and `sky_wind`,
read for the drawn sky alone; the visual editor writes the shared settings in their place, and never the defaults.
`home_blocks` keeps only some blocks of the home page, whatever the order they are written in: now and its gauges (`now`),
the course of the sun and the moon (`sky_band`), the rain of the next hour (`rain_hour`), the line of the season (`season`),
the hours (`hours`) and the days (`days`); the strips that stay take the room left. With the home page alone (`pages: [home]`)
and only some blocks, the card is as high as what it shows (in a sections view, its height follows its content) instead of
the 824 px of the other pages. `home_order` is the order of the blocks, apart from `home_blocks` so that a card set up before does
not change; on a card of 640 px or more, the rain and the season stay beside now, wherever now is.

**The visual editor** has six sections: My places, Home page, Appearance, Pages, Alerts and Advanced (folded). The blocks of the home page, the
pages, the beaches and the saved places are put in order by dragging their row or with its arrows; the beaches, the stations and the
saved places belong to the entry, for every screen, and the rest to this card. It never writes a default. The alerts are set
by an automation of Home Assistant: the section says where. The colours of the official warnings are not a setting.

**The rain under the clouds of the drawn sky** tells its amount: light (under 1 mm/h), moderate (under 4), heavy (under 16)
and very heavy rain each have larger drops, closer together, in the colour of the legend (blues, orange from 16 mm/h, red from
32), with a dark rim and a glint; at least the level of the weather code (a code of heavy rain draws heavy drops); the drizzle
is fine pale dots. The rain falls slice by slice at the finest step of the answer: by 5 minutes over the hour of the nowcast
(the step of now as the radar measures it), then by quarter hour over the hours of AROME-PI (about five), then by hour; each
case draws its drops over the minutes that rain only, whatever the code of its hour says, and writes under it the amount of its
slices from 0.05 mm (the case of now in its details), and a thin bar at the foot of the sky marks each slice in the colour of its rain.
One rule says where it rains, the rain tile's: a quarter hour of AROME-PI rains when it names a precipitation or brings
0.05 mm at least, a step of the nowcast when its rate is above zero, an hour from 0.1 mm; the drops, the bar and the veil all
show those slices, and none of them shows the others. The bars of the rain tile and the quarter hours of the Day page
follow the same rule; in the tile, a quarter hour that ends within the hour of the nowcast stays dark, as the radar sees it. With `sky_animation: true` each drop leaves its row under the clouds and falls to the ground, slowly (3 to 5.4 s,
slower when it rains less), under the arcs of the sun and the moon and clear of the temperature curve, its figures and the times written
on the sky; the lightning of a storm lights its cloud in a soft glow every 10 seconds or so; in the classic and clouds styles, the
drops of the icons fall and their lightning flashes; nothing moves when the system asks for less motion.

**The weather icons** are the icon set of the Vigie family ([ADR 0045](decisions/0045-home-assistant-card-weather-icons.md)), the drawings of the Meridien screen, in
four styles: *Meridien*, the screen's own shapes; *Line*, an outline; *Duo*, the outline filled with its colour at a third;
*Badge*, a solid glyph on a square tinted with the colour of the weather. Their colours follow the light or dark theme of Home
Assistant, like the rest of the card, and the hours of the night show the moon.

| Page | What it shows | Where |
| --- | --- | --- |
| Home | The clock and the date head the page instead of the title (the place and the time of the last reading on the right); now (icon, temperature in its colour, the weather and the feels-like) with four gauges: the wind (a compass, its speed, its direction and its gust), the pressure (a dial, its trend in a word: rising, steady, falling), the humidity (a drop that fills: dry, comfortable, humid, very humid) and the air quality (a ring and its word); under them, only while the nearest usable ground station of Météo-France measures fog (metropolitan France, a measure of 30 minutes at most), one short line with its distance and its hour ("Fog measured 8 km away, at 07:36"): it is measured at that station, so the icon and the words of the weather do not follow it (on the fullest page, snow and avalanches at once, the band of the sky gives it its place); then the band of the sky: the course of the sun over the day with the present hour on it, sunrise and sunset, the length of the day and its change from the day before, the UV of now and the day's highest (on a phone, from the end of the winter to the autumn, the change of the day and the words of the UV give way to the curve), and the moon (its phase drawn, its lit share, waxing or waning); a wall screen adds, in the row of the gauges, the clouds by level (high, middle, low) and the freezing level. The gauges and the UV are in colours by thresholds: the wind green under 20 km/h, blue under 40, yellow under 60, orange under 80, red above; the pressure red under 990 hPa, blue under 1005, grey under 1020, yellow under 1035, orange above; the humidity orange under 30 %, green under 60, blue under 80, rain blue above; the UV on the WHO scale (green, yellow from 3, orange from 6, red from 8, violet from 11). Then the rain of the next hour in 12 bars of 5 minutes (radar nowcast, else AROME-PI; it opens Details), with the amount of that rain from AROME-PI; when AROME forecasts lightning now, or within 24 hours and no rain comes within the hour, a storm tile instead ("Storm likely tomorrow from 09:00 to 16:00", its peak, and a bolt on the columns of the hours concerned); when the hour stays dry but AROME-PI sees rain within six hours, when it comes and how much, a bar per quarter hour up to the six hours; the strongest line of the season (it opens the Risks tab of the Place page); then the hours, hour by hour, and the days, two strips that scroll sideways, with a finger or the mouse, over all the hours (72) and all the days (10, or 14) of the answer, 7 hours and 5 days in view on a phone (a column of 52 px or more for an hour, 72 px or more for a day: up to 18 hours and 9 days on a wall screen); dragging them does not change the page, and the card shows now again when it goes back to its opening page (`idle: return`). The hours and the days are columns tinted by their sun (grey to gold, navy at night; the current hour and today ringed, the first hour of a day named by its day), with the temperature (its scale over all of them), the rain and the wind; the days as one temperature curve through their hours, from `temp_hourly` (the temperature of each hour over 14 days) when the instance gives it: a veil under it, the nights in dark bands behind it (sunset to sunrise at the place), a point and the temperature only at its peaks and dips (once the curve moves 1.5 °C away from them), at their hour, so that the strip says when a day is coldest and warmest; it goes through the days it covers whole, up to a hole of more than 3 unknown hours, and the days after it (or all of them, with an instance without the series) are two curves, highest and lowest; their wind in km/h (with its direction: from the hours for the first days, from `wind_deg` of the day beyond them) and their gusts (the hours' strongest, else `gust_max` of the day) on a line of their own; the chance of rain of the hours under them. Under the icons, three rows of small strokes give the clouds by level (high, middle, low; more opaque as the sky is more covered, the strokes of covered hours joined), and under the temperatures a dotted line gives the solar radiation to come (grey to gold with its strength, full for a clear sky at noon in the season; the hours write the peak of each day in W/m²): an hour each in the hours, 3 hours in the days, from `sky_hourly` (14 days) when the instance gives it, else from the hours (72). The rain is a veil in the colours of the drawn sky, on a logarithmic height (0.1, 0.5, 1, 2, 4, 8, 16 and 32 mm/h, a notch each; the scale stands in the title of the days), at the finest step of the answer: in the hours the nowcast, AROME-PI's quarter hours, then the hours, each hour writing its amount under it in the colour of its class of the radar, and its chance of rain on a line below; in the days hour by hour, from `rain_hourly` (the rain of each hour over 14 days) when the instance gives it, else from the hours. Under its veil each day writes its total ("2 mm" from 0.5 mm; under it "dry", or its chance of rain alone from one in two), so that a day with no hour known never looks dry; in the `classic` style likewise. Colour only where it says something: a temperature in the colour of its value, the rain, the wind and its gust from 20 km/h in the colours of their steps, grey under them (the gauges have their own colours, above). When the answer gives the hours of sunshine of a day (`sunshine_h`), the day says them under its icon ("● 6 h", the dot golden for a sunny day; Details says them too) and its column is tinted by their share of the daylight; a day without them keeps the estimate from the cloud cover. Under the days, when one of their nights is to be rainy (20:00 to 8:00, from 2.5 mm in one hour or 10 mm in all, `night_rain`, API ADR 0128), one line says so with about how much ("Rainy night from Tuesday to Wednesday, about 11 mm"), since the icon of a day is that of its daytime; without the amounts when the page has no room left, and on the fullest page the band of the sky gives it its place. The hours need an instance that gives them (API ADR 0040). The warning is the pill of the header, named by its phenomenon. | Everywhere; outside France see below |
| Day | A day hour by hour. A touch on an hour, on a day or on the title of a strip of the home page opens it on that day and that hour, in the three styles (at the keyboard: Tab to the strip, the arrows from one column to the next, Enter), and "‹ Home" or Escape comes back to the same place; dragging a strip still scrolls it. Its tab opens on today, and a day opens from the home page even when the page is not ticked. The day between two arrows and the band of the days (14 at most); one sentence worked out on the hours drawn ("Rain from 14:00 to 18:00, 4 mm, from 7° to 12°."); the hour chosen (weather, temperature, feeling, rain, wind, the official warnings in force then), then the ribbon it is chosen on: the sky with its levels of clouds, the temperature, the rain, the wind and a bolt on each hour of lightning AROME forecasts ([ADR 0055](decisions/0055-lightning-forecast-from-arome.md)); then the sunshine, the highest UV, the chance of rain, the sun and the moon of the day. Today is the 24 hours from now. The 72 hours of the API say everything; after them the temperature, the rain and the sky go on hour by hour, and the wind is said once for the day. Under today, the finest rain: the periods until tomorrow noon (dry, rain, light rain, lull), the next hour by 5 minutes (radar nowcast), the next hours by quarter hour (AROME-PI: amounts, gusts, hail and visibility); and under the days they reach, the chances per 3 hours (PE-AROME: rain of 1 mm, gusts of 56 km/h, storm; snow, gusts of 93 km/h and hail when a window has some). Within the hour the nowcast and AROME-PI can disagree; the card shows both, each in its block. | Wherever the instance gives the weather; without AROME-PI and PE-AROME outside France |
| Place | One page for what three pages said before 2026-12-19 (Alerts, Place and Normal?, now its tabs), with a short menu: **Summary**, **Water & Soil**, **Risks**, **Climate**, then Sargassum and Eclipse when they exist (below). A tab with nothing to show is not in the menu, but the Risks tab is always there, as the Alerts page was (it says the warnings are unknown when they are not read), and the Climate tab is there when the normals are read and it has something to draw (the forecast gusts at least, as the Normal? page drew them). The page opens on its **Summary**, which says on one screen, without scrolling: the official warnings in force (or that they are unknown, when they are not read: nothing is said of the rivers then) (the strongest phenomena with their end, a bar for the first, the Vigicrues flood warning of the place, and the other lines of the season as chips that open the Risks tab); the **massif** of the position (the avalanche bulletin in force: its level on a scale of five, its problems, its issuer and its end; the position is the one of the entry, sent to five decimals, so the massif and the drought are the ones of the place); the main river station and its 48 hours, the groundwater, the drought of VigiEau and the moisture of the soils; the risks at the address (four at most) and those of the commune; the normals and records of the month with the day forecast against them, the rain of the day against its record and what the station measured the day before. A tight card draws it step by step tighter (a lower curve, three risks of the commune, none, then no notes under the river): the tabs say it all. **Water & Soil**: the river station within 20 km that measures a flow nearest the place, its height and flow now and how they went over the 48 hours (a curve, a point an hour), its flow against the median of the monthly mean flows of the month (a fifth under or a quarter over is below or above, a rule of the card), the flood warning of Vigicrues nearby and the other stations near it; the groundwater well within 20 km that measured in the last 60 days, its depth below the ground and where its level stands among the same season of the other years (very low to very high, with 10 years or more), with the day it was measured (a well can be weeks late); the line of the drought (VigiEau, from a watch) and the one of the soil moisture. **Risks**: the old Alerts page, whole: the official level, one row per phenomenon with its end on a timeline, the headline of the issuer as it was issued, the link to its bulletin; in France the river sections under warning nearby (Vigicrues); the lines of the season (below) but the drought and the soil, which are on the Water & Soil tab; the earthquakes nearby; then what Géorisques knows of the place, natural then technological, those at the position first, then those of the commune (the clays with their level here and in the commune, the seismic zone, the radon class, the classified installations within 5 km and how many are Seveso), and the link to the full report. Raw readings, not warnings. **Climate**: the old Normal? page, whole: a thermometer of the month at the nearest Météo-France station (its cold and heat records of the month with their day, the normals, and today's lowest and highest against them), the rain of the day against the record of rain in one day, wider the forecast gusts against their record and the wind measured now nearby, and, in a line, what the station measured yesterday (the day before yesterday until Météo-France publishes yesterday, from 11:30 UTC). The sheets give the records of a month, not of a day. A card whose configuration lists `alerts`, `place` or `normal` (in `pages`, in `start_page`) shows this one page, opened on the tab of the page that was listed (`alerts`: Risks, `normal`: Climate, `place`: the Summary), and the editor offers it once. The page says only what the API serves. | The Summary and the Risks tab everywhere; the rivers, the groundwater, the risks of Géorisques and the climate in France |
| Sea | Pick a beach from the chips or keep one with a star on the map. **Beach** opens on the landscape of the beach (the sea, the air and the water at the chosen hour), then a ribbon of the next 72 hours (the tide with its high and low waters, estimated coefficients and rip current hours, the swell hour by hour in the colour of Vigie's score, the wind and its gusts), the state at the chosen hour, an hourly table centred on that hour (each figure in the colour of its step: the wind and the gusts from 20 km/h in the steps of the website, the rain in its classes (blues, then orange and red), the air on the ramp of the temperature, the waves from 0.5 m), daylight, bathing water classification and forecasts. **Surf** shows swell, its angle to the shore and the coastal cross-sections where surveyed. **Wind** compares the mean wind with gusts in knots or km/h and shows the direction relative to shore. Select an hour by dragging or touching the ribbon, with its arrows or the keyboard, or with a table column; "Now" comes back. The ribbon sits at the top of all three tabs, which keep that hour and beach. Where the API gives nothing for an hour (the air after 49 hours, the detailed forecast after 28, the verdicts of the activities after the hours they judge) the page leaves it empty. Without a beach answer, the tide and sea of the place are still available. | Near the coast |
| Map | Every spot of the instance on a map, coloured by its surf verdict (the best of the daylight hours of the next 24, in the blues of the website; its sheet has the kite and the boat too), one in each zone of the map: the kept beaches first, then the best verdicts, the others closer in; the 12 best of them with the figure of their hour (the swell and its period, or the wind) and the arrow of the tide; closer in, the bathing sites, then the ports, slipways, anchorages and dive sites of the French coast. A tap opens a sheet: for a spot, its three verdicts, its hour, a star that keeps it among the beaches of the Sea page (6 at most, shared by every screen) and a button to its Sea page; for a place, its kind, the town nearby and the class of its water. The button at the top left shows the layers: **the weather of the towns**, on at first, draws a pill for each town the background names in view, as on the website's home map (the sky and the temperature in its colour, a drop and the millimetres when rain is due within 3 hours, the gust when the wind blows hard), with a bar for the moment shown (now, in 3, 6 and 9 hours, tomorrow at 8 and 14 h, the two days after: the highest and the lowest); a tap on a pill opens the town's sheet (now, the rain of the hour, the next six hours, the day). The beaches and the ski areas of France have pills of the same list, with a band of colour, shown and spaced like the towns. The band of a beach is the sea itself, as high behind its white flag as the tide is full, with an arrow for the way it goes, and a second line gives the hour of the next high or low water (read every 3 hours from the instance's `/v1/beaches/tides`; the flag alone on a lake, where there is hardly any tide, and for a whole day of the bar); the peaks of a ski area are white as far down as the snow of Météo-France's model comes, and its second line gives the depth of the snow at the top, now and in the coming hours, while that model is not older than 3 days (its sheet gives the day; after 15 days the peaks are drawn as unknown). A ski area comes from the zoom a town is named at, a beach from a village's. They come after every town, the villages too, so that they never take a town's room: the ski areas first, the one with the most lifts, then the biggest drop (read every 3 hours from the instance's `/v1/ski/snow-summary`), then the beaches, as on the website. The sheet of a beach adds its sea now (waves, water), its next high and low waters, the UV of the day and the class of a bathing site a kilometre away at most, and a **Beach** button to the Sea page of the surf spot nearest to it (5 km at most); the sheet of a ski area adds its altitudes, with the temperature now at its top and its foot and the depth of the snow there, and a **Mountain** button to the Mountain page on that area. A button is left out when the card has not that page, or no spot is near enough. **The forecast wind** (trails that move with it, from the instance's images of the hour) and **the wind measured** (a badge for each station and buoy, in the colour of its mean, with its gust; a tap opens its sheet), both off at first, with a legend under the map. **The rain radar**, off at first: the last 35 minutes of the Météo-France radars over France and the French overseas areas, with a button that plays them, a slider and its legend. **The tides (ocean)**, off at first, answer one question at a time: **Now** (where the sea is high, in blue, and low, in sand), **When?** (the high water as a wave that travels, a line for each hour it will reach) and **How much?** (the range, from low to high water), with a button that runs the next 48 hours, a sentence that says what the map shows, ten ports of France with their next water, and, under the map, what the weather adds to the computed tide at the tide gauges, why the tide is strong or weak (the Moon and the Sun) and the estimated coefficients of fourteen days. A tap on a port opens its next four waters, a tap on a day shows its tides (as far as the astronomical constants of the instance hold, a week). The other layers and the spots step back while the tides are on, with a link that brings them back; the towns and the beaches stay, at the present hour. The choice is kept by each screen. One finger scrolls the dashboard, two move the map. The background is the website's (OpenFreeMap, dark or light with Home Assistant's theme): it needs WebGL2 and the Internet, and says so when it cannot draw. A double click, a long press or a right click shows the weather of a point, to keep under a name (the places kept, above). | Everywhere |
| Mountain | The stations chosen in the editor, as chips, and three tabs. **Area** (open first): the landscape of the mountain (in France), then a cross-section of the area at the hour of the cursor first (the top, the base and the freezing level of the hour on one drawing, the bands of the avalanche bulletin while it is in force, and one sentence on what falls: snow down to the base, snow up high and rain at the base, rain up to the top; nothing said when it is dry, never snow at a top above 0 °C), then the avalanche level of the bulletin with its massif, its bands, its problems and the rose of their aspects, and the snow on the ground at the base, at the nearest snow station and at the top; a ribbon of the next 72 hours at the top (the freezing level hour by hour between the lines of the top and the base of the area, the wind and its gusts of the model's cell, 10 m above its ground and not the summit's, the precipitation of the hour in bars, the nights), with one cursor (drag or touch the ribbon, its arrows, the keyboard, or a column of the table; "Now" comes back; a gesture on it does not scroll the dashboard), and under it the table of the hours centred on the chosen one (the sky and the temperature at the top, the temperature at the base, the wind and gusts, the freezing level; each figure in the colour of its step, the freezing level against the foot and the top of the area; 8 columns on a wide card, 5 on a phone). The freezing level of an hour is checked against the temperatures of the top and of the foot: a level above an altitude below 0 °C, or under one above 0 °C, is not drawn as the model's. What the temperatures say is drawn instead: 0 °C under the foot or above the top (a triangle on the outer side of that line, `<` or `>` in the table), or, with the foot above 0 °C and the top below it, a level Vigie places on the straight line between the two temperatures (dotted, `≈` in the table, to 50 m); a note under the table says which and why. Below 0 °C at the foot and above it at the top (an inversion), the model's level stays and the note says the foot is colder. The guard sees only signs: a level the temperatures do not contradict stays the model's. **Avalanche**: the bulletin in force (its levels by altitude, the aspects of its problems on a rose, the problems, the trend or what comes next, the link to the official bulletin). **Altitude**: the avalanche danger, the freezing level now and where it goes over 3 days (from the model's levels the temperatures agree with: never a level Vigie placed, nor an end a level is beyond) and the next fresh snow at the top; the snow on the ground from the top down to the base (Météo-France's snow model every 300 m, flat ground, and the newest measure of the nearest snow station, in blue at its altitude; French massifs of the avalanche bulletins only); the next 24 hours at the top and at the base (two temperature curves around 0°, the precipitation in white for snow and blue for rain, split when it snows up high and rains down low: estimated from the temperature of the hour, the page says so); the next 7 days at the top (fresh snow, highest and lowest, the wind 10 m above the ground). On the Area tab, under the bulletin, the runs of the area where the instance serves them (their grade, top, bottom and aspect, 12 first then all on a tap; the aspects of the runs on a rose beside the rose of the bulletin, with a fixed sentence that the bulletin is about off-piste slopes), then the areas near the station, each opening its own page. Under the chips of every tab, a sentence: the next snow or rain of the 24 hours at the top, down to the base or not, then the next fine day. The tab and the hour are kept while the page stays. Nothing is drawn that no source gives: the API serves the precipitation of the hour, not the snow of the hour, and no webcam, no rain and snow limit, no slope angle. | With a station; the bulletins where Vigie relays one (French massifs, Switzerland, Tyrol) |

**The lines of the season** are shown only when there is something to say, the strongest first, each with its source and
official page:

| Line | Shown when | Colour |
| --- | --- | --- |
| Avalanches | an avalanche bulletin is in force for the area (Météo-France BRA, SLF, Avalanche.report), whatever its level | the scale's: 1 green, 2 yellow, 3 orange, 4 and 5 red |
| Drought | water restrictions are in force (VigiEau: alert, reinforced alert, crisis); a watch without restriction is not shown. When VigiEau could not be read, or has not published everything, the Place page says "Drought: not known", with why and a link; the home page says nothing | alerts orange, crisis red |
| Pollen, in metropolitan France and Corsica | the index of the commune (Atmo France, levels 1 to 6) is "low" (2) or more today or the next days; the line gives each day and the taxa | 2 green, 3 yellow, 4 orange, 5 and 6 red |
| Pollen, elsewhere in Europe | a species reaches 1 grain/m³ over the next days (CAMS model) | neutral: the model gives no health threshold |
| Soil | the moisture of the soil over 10 days is not "around normal" for the time of year (Météo-France, 1991-2020); the line says how often a soil like this comes back | dry: yellow, orange, red; wet: neutral (the scale in blue) |
| Forest fires | the danger of the department is moderate (2 of 4) or more tomorrow or the day after (Météo-France, June to September). When it could not be read, the Place page says "Forest fires: not read", with the alerts; the home page says nothing | 2 yellow, 3 orange, 4 red |
| Sargassum, in Martinique | the H2S of Madininair's last bulletin (mean of the 24 hours before noon) is "medium" (3 of 5) or more at a site of a commune within 10 km; the line gives the nearest communes, how many of their sensors and their highest value | 3 yellow, 4 orange, 5 red |
| Eclipse | a solar eclipse the place sees comes within 30 days (NASA's catalogue, computed by Vigie); the line gives the share of the Sun hidden, the times, the height of the Sun and the clouds of the hour of the maximum (past years, then the ECMWF ensemble, then the hourly forecast) | neutral |

The colours follow each source's own levels; none of them is an official warning level.

Old page names `surf` and `plage` open under `sea`. A card starting on `surf` still opens on Surf.
The Litto3D sections (2020-2022) show sampled profiles, their heights drawn 5 times larger than their distances for every beach. A gap
of 50 m at most is joined by a dashed line and says "not surveyed" when touched; the rest of what is not surveyed is hatched. The estimated breaking point and dry sand
width assume the model mean level coincides with IGN69. Sand banks move. These estimates are not for navigation or safety.

**A page with nothing for the place is not shown**, even ticked: inland there is no Sea page, outside France a Place page without its rivers, its risks and its climate; without a station no Mountain page. Outside France, the
Home and Day pages are the same as in France, with the weather the instance gives for the place (Open-Meteo's): the rain of the hour
is by quarter hours there, the head says where the instance relays no official warning, and the last earthquake nearby takes the line of the season. A weather entity chosen in the editor keeps
the home page: the card shows it instead, said as such. With neither, the home page shows the warnings, the earthquakes and the tide.

It follows the language of Home Assistant (French or English) and its dark mode (two themes of the Vigie family); its
background is the dashboard's. From 640 px wide it takes the layout of a wall screen (the bar at the top right, the hours
beside "now"). It is 824 px high (13 rows and the whole width of a section of the sections view) and the home page
always fits, without a cut text (on a narrow card its curves are flatter, "now" stands in a column beside
its gauges, which go under it when a text would be cut, the band of the sky holds on one line, then the blocks come closer, the pill of the season gets thinner and the icons of the days smaller, the date of the header is
shortened, the line under the rain tile takes two lines and the days are said by their name alone); a longer
page makes the card as high as it, rather than scrolling inside it (in a sections view the rows follow the card). When the names of the pages do not fit their tabs (six pages on a phone), the bar shows their
icons, each named for the screen readers; a wall screen first drops the icons beside the names. Swipe left or right, or use the arrow keys, to change pages (on a strip of hours or of days, the arrow keys scroll it); Escape closes a menu or a sheet of the map. Every page but the home page credits
the providers of what it shows, relayed by the instance.

Its limits are those of the data: it shows the **official** level only; the tide is the open sea's, computed by the instance
(in a bay the real tide can come an hour or more later, and it is not for navigation); the verdicts of a spot are rules of
Vigie, not a safety advice; so is the time of the baïnes (no official text draws where they are); the class of a bathing site is
the one of its last four seasons, not the water of the day, and a beach "lifeguarded in season" is not every day; "milder" or "cooler than normal" is a rule of the card (more than 1 °C from the normals on average),
not of Météo-France. A value the data do not give is not drawn.

## Push and poll

The integration is declared `cloud_polling`: by default it reads the public instance over the Internet, and polls it. A
push comes on top only from an instance that runs its scheduler. `WS /v1/stream` of the API tells a client that follows a place when a warning
for it appeared, went up or ended, **but only when the instance runs its scheduler** (`VIGIE_SCHEDULER=1`, see ["Configuration"](run.md#configuration)). So:

- The integration asks `/v1/health`; if `scheduler.running` is true, it opens the stream, follows the place, and each
  `vigilance_push` for that place makes it **read `/v1/vigilances` again at once** (with your river radius). The push is a
  hint to read, not the data: there is one place that computes the states and the events.
- It reconnects with a growing delay (5 s up to 5 minutes) when the stream breaks, and asks `/v1/health` again every 15
  minutes when the instance has no scheduler.
- **The poll never stops**, at the interval you set. It is the fallback, and the whole mechanism for an instance
  without a scheduler (the instance is then read every 5 minutes by default, and the stream is not even opened:
  opening it would make the instance build its whole snapshot for nothing).

The cost for the instance is one cached read per entry and interval; the sources are asked as rarely as their own
rhythm allows (see ["Calls to the providers"](run.md#calls-to-the-providers)).

The weather of the place has no push: it is read every 10 minutes. With its option ticked, one place costs the instance about
144 reads of `/v1/point` a day, 288 of `/v1/rain/soon` where the rain is given by 5 minutes (a small answer, not cached by
clients, read from the instance's caches of the rain of `/v1/point`: no weather provider is asked for it, and PIAF at most once
per cell and 5 minutes), 144 of `/v1/stations/wind` in France, 24 of `/v1/forest-fire`, of `/v1/pollen-index` and of
`/v1/sargassum/gases` and 8 of
`/v1/soil-moisture` and of `/v1/climate/recent` in France, 8 of `/v1/sky/eclipses` and of `/v1/sky/eclipses/{date}`, 4 of `/v1/tides`, 2 of
`/v1/climate/normals`, 1 of `/v1/surf/spots`, and at most 48 of `/v1/activities` per spot a card shows (ADR 0042); a beach a
card shows on its Sea page adds at most 48 reads of `/v1/surf/spots/{spot_id}` and of `/v1/point`, 1 of `/v1/sea/places` and 1 of `/v1/surf/spots/{spot_id}/seabed` a day. These answers are cached by the instance too.

## Try it without waiting for a warning

`POST /v1/simulate` of the API injects hazards (earthquakes, tsunamis...), not official warnings: it cannot make
`/v1/vigilances` say anything, and it is off unless the instance sets `VIGIE_ENABLE_SIMULATION=1`. To see the entities and
the events work, this repository has a fake instance that serves the two routes the integration reads, with the warnings
you choose, **all labelled `SIMULATION`**, and no contact with any provider:

```
python tools/fake_instance.py --port 8099
```

Then add a second entry of the integration (another name, any place) with the address of the machine that runs it (under *Advanced*), for
example `http://<PC address>:8099`, and change the warnings (PowerShell 5.1):

```
Invoke-RestMethod -Method Post "http://<PC address>:8099/fake/set?phenomenon=wind&level=YELLOW"
Invoke-RestMethod -Method Post "http://<PC address>:8099/fake/set?phenomenon=wind&level=ORANGE"
Invoke-RestMethod -Method Post "http://<PC address>:8099/fake/remove?phenomenon=wind"
```

At the next poll (up to the interval; lower it to 1 minute in the options) the sensor goes to yellow and the event entity
fires `new`, then `upgraded` (with `previous_level`), then `ended`. (`tests_ha/test_fake_instance.py` plays exactly this
over real HTTP.) Delete the entry when done. The fake instance has no
authentication: run it on a trusted network. It does not serve the weather: for its entry, the weather entity and its
sensors stay unavailable (or untick the option), and the warnings work as described.

**To see the card without the public instance**, start it with `--replay tests_ha/fixtures`: it then also serves the weather
routes, from the real answers recorded for Biarritz on 2026-11-22 (and the warnings in force then), every time in them moved to
now. Give the entry the place of Biarritz. It is a replay of an old read, not today's weather: say so wherever you show it.
The `card` job of the workflow does exactly this in a real Home Assistant (`tools/card_in_home_assistant.py`).

## Limits

- **You need an instance**, and it must be reachable from Home Assistant. The integration does not start one.
- **It only reads.** It asks `GET` routes and follows its place on the stream; it sends no `POST`, `PUT`, `PATCH` or `DELETE` (a test checks it), so an
  instance that sets `VIGIE_ADMIN_TOKEN` (every write then asks for it) needs nothing in the integration.
- **Some warnings cannot be matched to a point.** Warnings that name only MeteoAlarm `EMMA_ID` codes (Italy, Spain,
  Austria, Poland...) have no bundled shape ([`SOURCES.md`](../SOURCES.md)), and the NWS alerts that name zones (UGC) instead of a
  polygon are not matched either. For such a place the sensor is *unknown* while the sources list some (`not_matchable`
  says how many), never `none`: an empty list is not "nothing to fear".
- **Canada (ECCC)** is read through MSC GeoMet, which did not answer during one check on 2026-10-20. When a source does not
  answer, the sensor is unknown (or the other sources' level, if there are any), and `sources` says `unavailable`.
- **France has two sources** that say two things: MeteoAlarm, a colour per département, and Vigicrues, a colour per river
  section. When a river section says a flood that the département's MeteoAlarm "flooding" warning already said, the API
  drops the département's warning from its answer, so you can see an `ended` for it next to a `new` for the section.
- **Announced warnings count.** A warning for tomorrow is in the level and the list; compare its `onset` with the time
  to tell it from one in force.
- **The words are the issuer's.** Only the headline is kept in the attributes, in one language; the API has all of them.
- **The first read is the baseline.** After a restart of Home Assistant, a warning already in force does not fire `new`.
- **Diagnostics** (the three dots of the entry, Download diagnostics) redact the title of the entry, the coordinates and the address
  of the instance, and keep the warnings as read; their area is the name of a region.
- **Earthquakes are not warnings.** A magnitude says how strong an earthquake was, not what it did where you are. The feeds
  list nothing below magnitude 4.5, USGS keeps the last day and EMSC its last 40 events; an earthquake they no longer list
  comes from the history the instance kept, so an instance started recently knows less. They are read at the poll
  interval: there is no push for them.
- **An older instance** without `/v1/earthquakes` leaves the two earthquake entities unavailable; the warnings work as before.
- **The weather is a forecast, not a warning.** The weather entity and its sensors never change the warning entities, and the
  rain of the next hour or a gust are not official thresholds. When `/v1/point` cannot be read, the weather entity and its
  sensors are unavailable and the warnings are read as usual.

## Develop

The integration is in this repository on purpose: one version, and the answers its tests use are checked against the
API's own models (`tests/test_home_assistant_contract.py`, in the API's CI). See
[ADR 0004](decisions/0004-home-assistant-integration-same-repository.md).

```
python -m pytest                       # the API's tests (Python 3.12 or newer); never installs Home Assistant
python -m ruff check .                 # lint of everything, the integration included
python -m venv .venv-ha                # the integration's tests: their own environment, Python 3.14.2 or newer
.venv-ha/bin/pip install -r tests_ha/requirements.txt
.venv-ha/bin/python -m pytest tests_ha
```

`tests_ha/requirements.txt` pins `pytest-homeassistant-custom-component` to the version that tracks one Home Assistant
release (now 0.13.373 for 2026.10.2, which needs Python 3.14.2 or newer; this is why the CI has its own job). The
workflow `.github/workflows/home-assistant.yml` runs the tests, **hassfest** and the **HACS validation**. The HACS action
refuses a private repository ("can only validate public repositories"), so that job is skipped while the repository is
private; it runs since the repository is public. None of its checks is ignored: it finds the brand
images the integration carries, `custom_components/vigie/brand/`, which Home Assistant 2026.10 and later shows.

The workflow's **`card` job** tries the dashboard card in a real Home Assistant: its official container (the version is pinned
in the workflow), the integration mounted, the fake instance replaying the recorded answers, and Playwright going through every
page at a phone width and a wall width, in both themes. It fails when the card does not load, shows no page or logs an error;
its captures are kept as the artifact `card-captures`, to be looked at (a green run does not say the card looks right). Locally,
with a Home Assistant of your own on port 8123 and the fake instance on 8099:

```
pip install playwright && python -m playwright install chromium
python tools/card_in_home_assistant.py --ha http://127.0.0.1:8123 --instance http://127.0.0.1:8099 --out captures
```

That job sees the home page at one place (Biarritz) and one phone width. The **`fit` job of the card demo workflow**
(`pages.yml`, `tools/card_demo_fit.py`) covers the others, without Home Assistant: on the demo's answers (a beach, the mountains
with a pill of the season, a place abroad), in French and in English, from 300 to 720 px wide, the home page must not scroll nor
put a text or a box past its edges nor a text under the bottom of its columns, and from 340 px it must not cut a text nor crowd
two columns. It measures in Roboto, the font Home Assistant draws its cards in, which the demo serves itself (the files of
Home Assistant's frontend, in `demo/fonts/roboto/`), on a machine without a Roboto of its own, as most visitors' (without
any Roboto, Chromium on Linux falls back to a wider font and cuts what Home Assistant does not). Its captures of a failure
are the artifact `card-fit-captures`. Locally, with Playwright
installed (the script says which font it measured in, and whether the demo served it; `--need-roboto` fails without Roboto):

```
python tools/build_card_demo.py _site
python tools/card_demo_fit.py _site --out fit-captures
```

The **`install` job** does what a person does, in Home Assistant's own screens (`tools/install_in_fresh_home_assistant.py`):
`custom_components/vigie` copied from the files of the commit (what HACS or a copy by hand puts there, not the work tree)
into a Home Assistant that never ran, the onboarding, then Settings, Devices & services, Add integration, "Vigie" and its
form (the address of the fake instance instead of the public one), the entities this page lists, and the card added from
the card picker (Edit, Add card, "Vigie", Save) on an empty dashboard. It fails on any error the integration writes in Home
Assistant's log. It runs on the oldest Home Assistant `hacs.json` accepts and on a newer stable release, both pinned; the
captures of every step are kept as the artifacts `install-captures-<version>`. HACS itself is not run (it asks for a GitHub
account), nor is the dashboard made through the screens (its card is).

Both scripts finish the onboarding of a fresh Home Assistant: run them on a throwaway one, never on your own installation. Home
Assistant is not built for Windows: its test plugin needs the Unix modules `fcntl` and `resource`, and pytest-socket
refuses the socket pair that the Windows event loop opens. For a run on Windows only, `tests_ha/windows/` holds three
tiny stubs for them:

```
$env:PYTHONPATH = "tests_ha\windows"
.venv-ha\Scripts\python.exe -m pytest tests_ha -p winshim
```

The Linux run of the CI is the one that counts.
