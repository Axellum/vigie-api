"""Constants of the Vigie integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "vigie"
NAME: Final = "Vigie"

# Config entry data: where the instance is and which place is watched.
CONF_LOCATION: Final = "location"

# Config entry options.
CONF_SCAN_INTERVAL_MIN: Final = "scan_interval"
CONF_RIVER_RADIUS_KM: Final = "river_radius_km"
CONF_QUAKE_RADIUS_KM: Final = "quake_radius_km"
CONF_QUAKE_MIN_MAGNITUDE: Final = "quake_min_magnitude"
CONF_EXPERIMENTAL_PREALERT: Final = "experimental_prealert"
CONF_WEATHER_AND_CARD: Final = "weather_and_card"

# The public instance, suggested in the address field of a new entry (any other instance can be typed instead).
PUBLIC_INSTANCE_URL: Final = "https://vigie.auxfilsdesidees.fr"

# Polling: the poll is the fallback of the push, and the whole mechanism when the instance has no scheduler.
DEFAULT_SCAN_INTERVAL_MIN: Final = 5
MIN_SCAN_INTERVAL_MIN: Final = 1
MAX_SCAN_INTERVAL_MIN: Final = 60

# How far a river section (Vigicrues, France) still counts. The API's own default is 5 km and its maximum 50 km.
DEFAULT_RIVER_RADIUS_KM: Final = 5
MIN_RIVER_RADIUS_KM: Final = 1
MAX_RIVER_RADIUS_KM: Final = 50

# The earthquakes near the place (`/v1/earthquakes`, USGS and EMSC): a layer of their own, never mixed with the warnings.
# The feeds the API reads list nothing below magnitude 4.5, so a smaller minimum would find nothing more.
DEFAULT_QUAKE_RADIUS_KM: Final = 300
MIN_QUAKE_RADIUS_KM: Final = 10
MAX_QUAKE_RADIUS_KM: Final = 3000
DEFAULT_QUAKE_MIN_MAGNITUDE: Final = 4.5
MIN_QUAKE_MIN_MAGNITUDE: Final = 4.5
MAX_QUAKE_MIN_MAGNITUDE: Final = 9.0
QUAKE_WINDOW_HOURS: Final = 24
EVENT_NEW_EARTHQUAKE: Final = "new_earthquake"
MAX_LISTED_QUAKES: Final = 10
QUAKE_ATTRIBUTES_BUDGET_BYTES: Final = 8_000

# The experimental, unofficial pre-alert for Turkey (`/v1/experimental/prealert`, ADR 0011 of the API): read only when the
# option is ticked (off by default), and only from an instance that runs it. Its levels are Vigie's words, not official colours.
# The instance reads two forecast runs a day: one read every half hour is enough.
DEFAULT_EXPERIMENTAL_PREALERT: Final = False
PREALERT_LEVEL_STATES: Final = ("none", "watch", "strong", "severe")
PREALERT_INTERVAL: Final = timedelta(minutes=30)

# The weather of the place and what the dashboard card shows (ADR 0042 of the API), on by default and untickable to keep the
# warnings only. `/v1/point` is cached by the instance for 7 to 15 minutes (its Cache-Control), so one read every 10 minutes is
# enough; the tide, the normals of the month and the list of spots change far more slowly and are read again far less often.
DEFAULT_WEATHER_AND_CARD: Final = True
WEATHER_INTERVAL: Final = timedelta(minutes=10)
# The rain of now is the exception: the API reads it on the latest radar image (its ADR 0082), a new one every 5 minutes, published
# about two minutes after its end. Read every 10 minutes at any minute, a shower of 5 to 10 minutes was shown after it had passed
# (2026-12-20: 10.8 minutes late on average, one shower in five never shown). So `/v1/rain/soon` is read at 3 min 30 s past each
# 5-minute boundary (UTC), where the rain is given every 5 minutes (metropolitan France, Martinique, Guadeloupe); nothing more
# elsewhere. `/v1/point` keeps its reads every 10 minutes.
RAIN_NOW_MINUTES: Final = tuple(range(3, 60, 5))
RAIN_NOW_SECOND: Final = 30
# Each installation at its own second from there, drawn when it starts: they all asked the instance at the very same one.
RAIN_NOW_SPREAD_S: Final = 25
TIDES_REFRESH: Final = timedelta(hours=6)
NORMALS_REFRESH: Final = timedelta(hours=12)
SPOTS_REFRESH: Final = timedelta(hours=24)
ACTIVITIES_REFRESH: Final = timedelta(minutes=30)
# The forest fire danger of Météo-France: published once a day (about 17:00, June to September); out of season the instance
# answers `out_of_season` without asking anyone.
FOREST_FIRE_REFRESH: Final = timedelta(hours=1)
# The pollen index of Atmo France: published between about 11:00 and 15:00 UTC, the instance reads it once an hour. The moisture of
# the soil of Météo-France: once a day, the day before.
POLLEN_INDEX_REFRESH: Final = timedelta(hours=1)
SOIL_MOISTURE_REFRESH: Final = timedelta(hours=3)
# What a Météo-France station measured yesterday: published once a day, from 11:30 UTC.
CLIMATE_RECENT_REFRESH: Final = timedelta(hours=3)
# The gases of the stranded sargassum: Madininair's bulletin, once a day at noon in Martinique (the day before until then).
SARGASSUM_GASES_REFRESH: Final = timedelta(hours=1)
# The next solar eclipse seen from the place (NASA's catalogue, API ADR 0061): its clouds change with the forecasts (hourly within
# 48 hours, the ensemble within about 14 days, kept 6 hours by the instance); the rest does not change.
ECLIPSE_REFRESH: Final = timedelta(hours=3)
# The profile asked of `/v1/point` (its full answer, not the compact one of the screens, and the sea when there is one).
POINT_DEVICE_TYPE: Final = "generic"
# Half the side of the box around the place in which a measuring station's wind is looked for (degrees), and the spots offered
# to the card: those within this distance of the place, nearest first.
STATION_BOX_DEG: Final = 0.3
MAX_SPOT_DISTANCE_KM: Final = 60.0
MAX_LISTED_SPOTS: Final = 12
# The stations of the card's Mountain page: their top, their base and their avalanche bulletin are read when the card asks,
# and kept as long as the weather of the place; at most MAX_STATIONS stations are kept (the oldest asked goes first).
MOUNTAIN_REFRESH: Final = WEATHER_INTERVAL
MAX_STATIONS: Final = 6
# The ski areas near a station (`/v1/ski/areas`): where a station left without an altitude takes them, the lowest and the highest
# end of the lifts of its area. The instance's file changes only with its version: kept a day. SKI_AREAS_KM around the station,
# the nearest SKI_AREAS_LIMIT; without one chosen or of the same name, the nearest within SKI_AREA_NEAR_KM is the station's.
SKI_AREAS_REFRESH: Final = timedelta(hours=24)
SKI_AREAS_KM: Final = 30.0
SKI_AREAS_LIMIT: Final = 12
SKI_AREA_NEAR_KM: Final = 1.0
# The runs of a station's ski area (`/v1/ski/pistes/{id}`, ADR 0109 of the API, a few areas at first): the instance's file changes only
# with its version, kept a day; one line per named run on the page, SKI_RUNS_SHOWN at most (the highest first). An instance without
# the route, or an area outside its catalogue, gives none and the page draws none. NEARBY_AREAS other ski areas near a station.
SKI_RUNS_REFRESH: Final = timedelta(hours=24)
# A read of the ski areas or of the runs that failed is not tried again for this long: the page is drawn without them meanwhile.
SELDOM_RETRY_S: Final = 600
SKI_RUNS_SHOWN: Final = 150
NEARBY_AREAS: Final = 4
# The beaches of the card's Sea page (spots of the list above, chosen in the editor): the forecast of the spot hour by hour
# (`/v1/surf/spots/{id}`) and the water at its cell (`/v1/point` with the sea) are kept as long as its verdicts; its monitored
# bathing site (`/v1/sea/places`, a class over four years) for a day. At most MAX_BEACHES beaches are kept (the oldest asked
# goes first). A bathing site counts as the beach's own within BATHING_NEAR_KM (the site's rule, vigie-web `bathing.ts`).
BEACH_REFRESH: Final = ACTIVITIES_REFRESH
BATHING_REFRESH: Final = timedelta(hours=24)
# The sea floor under a beach (`/v1/surf/spots/{id}/seabed`, a survey of 2020-2022 bundled with the API): it does not change, a day is plenty.
SEABED_REFRESH: Final = timedelta(hours=24)
# The Surf page's outlook and the Beach page's weather reach this far (hours), from the same answers as the Sea page's. The air
# goes as far as the table it fills (the full `/v1/point` gives about 72 hours): at 48, the table of the Beach tab showed no air
# nor rain past 48 hours though the instance gave them (2026-12-20).
BEACH_OUTLOOK_HOURS: Final = 72
BEACH_WEATHER_HOURS: Final = BEACH_OUTLOOK_HOURS
BEACH_WEATHER_DAYS: Final = 7
MAX_KEPT_BEACHES: Final = 20  # with those shown on the home page only
MAX_BEACHES: Final = 6
BEACH_HOURS: Final = 27
BATHING_ASK_KM: Final = 2.0
BATHING_NEAR_KM: Final = 1.0
# The card's Map page (ADR 0048): every spot of the instance with its verdicts and the figures of the hour
# (`/v1/activities/overview`, `/v1/surf/overview`), kept as long as the verdicts of a spot; and the places of the French coast
# (`/v1/sea/places`, a catalogue that changes with a release of the API), kept a day and read by pages of PLACES_PAGE.
MAP_REFRESH: Final = ACTIVITIES_REFRESH
# The card's Place page (ADR 0057 of the API): the known risks of the place (Géorisques, kept a week by the instance) and the
# rivers and groundwater near it (Hub'Eau, river readings every 5 to 60 minutes), read when the card asks.
RISKS_REFRESH: Final = timedelta(hours=24)
WATER_REFRESH: Final = timedelta(minutes=15)
PLACES_REFRESH: Final = timedelta(hours=24)
PLACES_PAGE: Final = 500
MAX_PLACES: Final = 10_000
# The beaches kept with a star on the Map page or ticked in the editor, one list per entry (Home Assistant's storage, so every
# screen sees the same ones): at most MAX_BEACHES, the tabs of the Sea page.
# What the card shows, kept on disk so that it answers at once after a restart (`kept.py`). A part past its period but within
# its keep is served at once and read again behind; past its keep it is read and waited for, as before. These are settings of
# ours: how much older than its period a part may be drawn for a moment, not a fact of a source. The weather of the place is
# used again after a restart only when it was read less than WEATHER_KEEP ago (its first read then goes in the background).
WEATHER_KEEP: Final = timedelta(hours=1)
TIDES_KEEP: Final = timedelta(hours=12)
NORMALS_KEEP: Final = timedelta(days=7)
SPOTS_KEEP: Final = timedelta(days=7)
FOREST_FIRE_KEEP: Final = timedelta(hours=6)
POLLEN_INDEX_KEEP: Final = timedelta(hours=6)
SOIL_MOISTURE_KEEP: Final = timedelta(hours=24)
CLIMATE_RECENT_KEEP: Final = timedelta(hours=24)
SARGASSUM_GASES_KEEP: Final = timedelta(hours=30)
ECLIPSE_KEEP: Final = timedelta(hours=30)
ACTIVITIES_KEEP: Final = timedelta(hours=3)
MAP_KEEP: Final = ACTIVITIES_KEEP
PLACES_KEEP: Final = timedelta(days=7)
RISKS_KEEP: Final = timedelta(days=7)
WATER_KEEP: Final = timedelta(hours=3)
FAVORITES_STORAGE_KEY: Final = f"{DOMAIN}.favorites"
FAVORITES_STORAGE_VERSION: Final = 1
SIGNAL_FAVORITES: Final = f"{DOMAIN}_favorites"
# The places kept from the Map page (ADR 0081 of the API), one list per entry like the beaches: a name, a position, an icon.
SAVED_PLACES_STORAGE_KEY: Final = f"{DOMAIN}.saved_places"
SAVED_PLACES_STORAGE_VERSION: Final = 1
SIGNAL_SAVED_PLACES: Final = f"{DOMAIN}_saved_places"
MAX_SAVED_PLACES: Final = 20
# Where the card shows a place kept, a beach or a station: its home page ("home"), the page of its kind ("page"), or both, said by nothing.
SHOWN_ONLY: Final = ("home", "page")
SAVED_PLACE_NAME_MAX: Final = 40
SAVED_PLACE_ICONS: Final = ("pin", "home", "fish", "mountain", "waves", "star")
# The stations of the Mountain page (at most MAX_STATIONS), one list per entry like the beaches, written by the card's editor.
STATIONS_STORAGE_KEY: Final = f"{DOMAIN}.stations"
STATIONS_STORAGE_VERSION: Final = 1
SIGNAL_STATIONS: Final = f"{DOMAIN}_stations"
STATION_TEXT_MAX: Final = 80  # its name, and the id of its ski area
# The card shown for another point than the place (a kept place, or a point touched on the map): its weather, its tide, its
# normals and its warnings, read when a card asks and kept like those of the place; at most MAX_ELSEWHERE points are kept (the
# oldest asked goes first). Settings of ours.
ELSEWHERE_WARNINGS_REFRESH: Final = timedelta(minutes=5)
MAX_ELSEWHERE: Final = 8
# The altitudes the API accepts for a point (`GET /v1/point?elevation=`), in metres.
MIN_ELEVATION_M: Final = -500
MAX_ELEVATION_M: Final = 9000
# The largest step an instance snaps an asked altitude to (its `VIGIE_GRID_ELEVATION_M`, 50 m by default, 1 to 1 000 m): the
# altitude it answers is within half of it of the one asked.
MAX_ELEVATION_STEP_M: Final = 1000

# Time given to an answer. The first read of a country can fetch a feed and up to 40 CAP documents.
HEALTH_TIMEOUT_S: Final = 10
VIGILANCES_TIMEOUT_S: Final = 60
EARTHQUAKES_TIMEOUT_S: Final = 30
PREALERT_TIMEOUT_S: Final = 30
WEATHER_TIMEOUT_S: Final = 30
# Hub'Eau is slow: the first read of a place can take 10 to 15 s at the instance (ADR 0057 of the API).
PLACE_TIMEOUT_S: Final = 45
POINTS_TIMEOUT_S: Final = 45  # the API waits up to 25 s for a place, 8 at a time
TOWNS_WEATHER_TIMEOUT_S: Final = 30  # the summary of the towns: one answer kept ready, about 165 kB compressed
SKI_SNOW_SUMMARY_TIMEOUT_S: Final = 30  # every ski area in short: one answer kept ready, about 130 kB compressed
SKI_PISTES_TIMEOUT_S: Final = 30  # the runs of an area: 150 kB to 1.8 MB uncompressed (Les 3 Vallées)
IMAGE_TIMEOUT_S: Final = 30  # an image of the forecast wind: 100 to 300 kB
IMAGE_MAX_BYTES: Final = 4_000_000  # anything larger is not one of those images
IMAGE_PIECE_BYTES: Final = 65_536  # an image is read piece by piece, to its end

# The push stream: re-asked after a failure with a growing delay (seconds), and looked at again from time to time
# when the instance does not run its scheduler (no push is sent then).
# A route the instance asked to leave alone (`Retry-After`) is not asked again before, an hour at most.
RETRY_AFTER_MAX_S: Final = 3600
# A coordinator does not read again before this, however short the delay asked.
RETRY_AFTER_MIN_S: Final = 15
# A coordinator whose read met no answer (a server restarting, a line cut) reads again after this, then twice as long each time, until
# its own interval is shorter: a cut of a few seconds left the warnings unavailable for 5 minutes and the weather for 10 (2026-12-27).
CUT_RETRY_MIN_S: Final = 60
# A part of the weather (tides, a beach, a station...) that could not be read keeps its value and is not asked again before this, then
# twice as long each time up to the second. Under a minute at first: the card asks again after one.
SLOW_RETRY_MIN_S: Final = 45
SLOW_RETRY_MAX_S: Final = 300
STREAM_MIN_DELAY_S: Final = 5
STREAM_MAX_DELAY_S: Final = 300
STREAM_STABLE_AFTER_S: Final = 60
STREAM_RECHECK_PUSH_S: Final = 900
STREAM_HEARTBEAT_S: Final = 30

# What the entities show.
STATE_NONE: Final = "none"
MAX_LEVEL_STATES: Final = ("none", "yellow", "orange", "red")
EVENT_NEW: Final = "new"
EVENT_UPGRADED: Final = "upgraded"
EVENT_ENDED: Final = "ended"
EVENT_TYPES: Final = (EVENT_NEW, EVENT_UPGRADED, EVENT_ENDED)

# The attributes of the maximum-level sensor stay well under the 16 KiB the recorder keeps (MAX_STATE_ATTRS_BYTES):
# at most MAX_LISTED_VIGILANCES warnings are listed, fewer when the text would pass ATTRIBUTES_BUDGET_BYTES.
MAX_LISTED_VIGILANCES: Final = 20
ATTRIBUTES_BUDGET_BYTES: Final = 12_000
MAX_TEXT_CHARS: Final = 300

DEFAULT_UPDATE_INTERVAL: Final = timedelta(minutes=DEFAULT_SCAN_INTERVAL_MIN)
