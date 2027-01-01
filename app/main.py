"""FastAPI application (OpenAPI 3.1) of the Vigie API.

Endpoints:

- ``GET    /dashboard``            : Web supervision dashboard.
- ``GET    /v1/health``            : Global health, SQLite mode and collector summary.
- ``GET    /v1/health/live``       : The process answers, ``{"status": "ok"}``, with no provider, database or archive read (what a
                                     container health check, asked every minute, calls).
- ``GET    /v1/providers``         : Circuit breaker, cache state, calls, weight and quota of every provider.
- ``GET    /v1/scheduler/status``  : Scheduler state and cycle counter.
- ``POST   /v1/scheduler/trigger`` : Run one collection cycle and differential push now.
- ``GET    /v1/zones``             : Watched zones (SQLite watchlist).
- ``POST   /v1/zones``             : Add or update a watched zone.
- ``DELETE /v1/zones/{zone_id}``   : Delete a watched zone.
- ``GET    /v1/watched-points``    : The points the user watches (a place, a fault, a volcano...). Personal: they are listed
                                     here and in their status, never in the hazards.
- ``POST   /v1/watched-points``    : Add or update a watched point. Off unless ``VIGIE_ENABLE_WATCHED_POINTS_WRITE=1``:
                                     it answers 403 otherwise.
- ``DELETE /v1/watched-points/{point_id}`` : Delete a watched point (same switch).
- ``GET    /v1/watched-points/status`` : For each point, the events of the last days within its radius, and "quiet" only when
                                     every hazard source answered and has been read without a gap.
- ``GET    /v1/history``           : Hazard history from SQLite, with filters.
- ``GET    /v1/history/catnat``    : Historical French natural disaster decrees (GASPAR CatNat, 1982-2025) by position or INSEE commune code.
- ``GET    /v1/climate/normals``   : Normals 1991-2020 and records of the nearest Météo-France station, and a given value set against them.
- ``GET    /v1/point``             : Weather at a GPS position (``lat, lon``): 15-minute rain, radar,
                                     marine (``marine=true``), river discharge, air quality / ash,
                                     space weather and nearby hazards.
- ``GET    /v1/points``            : The weather of up to 40 places at once (``at=lat,lon`` repeated), for the weather
                                     icons of a map: the weather block of ``/v1/point`` at each place (ADR 0047);
                                     ``at=lat,lon,elevation`` reads a place at an altitude (the top and the foot of a ski area).
- ``GET    /v1/snapshot``          : Multi-zone snapshot plus world hazards, under 16 KiB, for every
                                     display profile (``waveshare-7b``, ``tab5``, ``marine``, ``web``).
- ``GET    /v1/embedded/frame``    : Compact text frame for the ESP32-P4 displays
                                     (contract: ``docs/embedded-frame.md``).
- ``GET    /v1/earthquakes``       : The earthquakes (USGS, EMSC) within a radius of a position over the last hours, strongest
                                     first; no weather provider is asked. Not an official warning.
- ``GET    /v1/sky/aurora``        : NOAA SWPC's aurora data (OVATION summary, Kp observed and predicted, solar wind, geomagnetic
                                     messages) and, for a position, Vigie's estimate of the coming night (ADR 0013, not SWPC's).
- ``GET    /v1/sky/aurora.geojson``: SWPC's OVATION grid as map bands (RFC 7946).
- ``GET    /v1/tides``             : The tide at a coastal point, computed by Vigie from the FES2022b ocean tide model, or from the harmonic constants of the REFMAR gauge where one covers the point (ADR 0015, ADR 0105):
                                     heights, high and low waters, ranges, the tide now and an estimated coefficient, corrected with
                                     the nearest REFMAR tide gauge when it measured lately (ADR 0017; ``correction`` says). Not for
                                     navigation.
- ``GET    /v1/tides/coast``       : The tide now along the coasts of a box (GeoJSON points), for a map.
- ``GET    /v1/tides/field``       : Metadata and astronomical arguments for the open-ocean FES2022b tide grid (ADR 0104, ADR 0105).
- ``GET    /v1/tides/field/grid``  : Binary harmonic tide grid slice (`vtid-1`) for client-side animated map layers.
- ``GET    /v1/sky/eclipses``      : NASA's solar eclipses of a span of years and, for a position, what it sees of each (computed by
                                     Vigie from NASA's Besselian elements).
- ``GET    /v1/sky/eclipses/{date}``: one eclipse; for a position its contacts, the disc from C1 to C4 and, within 48 hours, the clouds.
- ``GET    /v1/sky/eclipses/{date}.geojson``: its path, central line and bands of the share of the Sun hidden (RFC 7946).
- ``GET    /v1/surf/spots``        : The surf spots of the French Atlantic and Channel coasts (OpenStreetMap, ODbL).
- ``GET    /v1/surf/spots/{id}``   : The hourly surf forecast of a spot (MFWAM swell, wind, tide) with a rating of ours, explained.
- ``GET    /v1/surf/spots/{id}/seabed`` : The sea floor under a spot, five profiles read once in Litto3D (Nouvelle-Aquitaine only, ADR 0083 and 0084).
- ``GET    /v1/surf/buoys``        : The nearest CANDHIS wave buoy of each surf spot and its distance (the list only).
- ``GET    /v1/surf/spots/{id}/buoy`` : The latest record (height, period, direction, sea temperature) of the nearest buoy of a spot that has a current one.
- ``GET    /v1/surf/stations``     : The nearest Météo-France coastal weather station of each surf spot and its distance (the list only).
- ``GET    /v1/stations/wind``     : The wind measured now by every ground station of a ``bbox`` (Météo-France every 6 minutes, other countries' networks every 10, ADR 0065), strongest first.
- ``GET    /v1/stations/sea-level`` : The sea level measured now by the tide gauges of other countries' national services in a ``bbox``, with
  their own predicted tide when they publish one, and the surge (the difference, ours) (ADR 0072).
- ``GET    /v1/wind/field``        : The wind forecast by AROME and ARPEGE (Météo-France), three grids as PNG images for an animated map, at every step of the
  time axis of the map: every hour to +48 h over France, every 3 hours elsewhere (ADR 0062).
- ``GET    /v1/wind/field/{level}/{stamp}.png`` : One of those images (immutable).
- ``GET    /v1/rain/field``        : The forecast precipitation (1-hour totals) by AROME and ARPEGE (Météo-France), three grids as RGBA PNG overlays at every
  step of the time axis (every hour to +48 h over France, every 3 hours elsewhere), and `nowcast`, the rain every 15 minutes up to 6 h (AROME-PI).
- ``GET    /v1/rain/field/{level}/{stamp}.png`` : One of those precipitation overlays (immutable).
- ``GET    /v1/cloud/field``       : The forecast low, medium and high cloud cover of AROME over France, one RGBA PNG an hour to +48 h (ADR 0062).
- ``GET    /v1/cloud/field/{level}/{stamp}.png`` : One of those images (immutable).
- ``GET    /v1/rain/observed``     : Global observed satellite precipitation (NASA GIBS GPM IMERG 30-min average), active frames and tile template.
- ``GET    /v1/rain/observed/tiles/{stamp}/{z}/{x}/{y}.png`` : One 256 px Web Mercator IMERG precipitation tile (immutable).
- ``GET    /v1/radar/france/nowcast`` : Météo-France PIAF rain nowcast frames over France, relayed from a vigie-meteo gateway.
- ``GET    /v1/radar/france/nowcast/tiles/{epoch}/{z}/{x}/{y}.png`` : One 256 px Web Mercator PIAF nowcast tile (immutable with its `?run=`).
- ``GET    /v1/surf/spots/{id}/station`` : The latest 6-minute observation (wind speed, gusts, direction, relative regime, air temperature, pressure) of the nearest coastal station of a spot, with optional live comparison against the wind forecast (`compare=true`).
- ``GET    /v1/sea/places``        : The ports, slipways, anchorages, dive sites and bathing sites of the French coast (OpenStreetMap, Sandre, QSB).
- ``GET    /v1/sea/places/{id}``   : One of them.
- ``GET    /v1/sea/communes``      : The communes of the French coast that have a monitored bathing site.
- ``GET    /v1/sea/communes/{id}`` : One of them, with its bathing sites and its ports in one answer.
- ``GET    /v1/beaches``           : The named beaches of France, overseas included (IGN BD TOPO, OpenStreetMap), and of sixteen other countries of Europe and North America (OpenStreetMap), by the sea or inland, near a point.
- ``GET    /v1/beaches/map``       : Every beach of that catalogue in one compact positional-array answer, with `ETag` and `304 Not Modified` support.
- ``GET    /v1/beaches/tides``     : The high and low waters of the next two days at every beach of France by the sea, in one answer.
- ``GET    /v1/ski/areas``         : The named ski areas of France and of sixteen other countries of Europe and North America (OpenStreetMap) with their lifts and their lowest and highest points.
- ``GET    /v1/ski/snowfall``      : The snowfall forecast of the next 24 and 48 hours at the top of every ski area, in one answer (ADR 0074).
- ``GET    /v1/ski/snow-summary``  : Precomputed snow model summary (massif depths, snowline, fill ratio) and cached snowfall for every ski area, with `ETag` and `304 Not Modified` support.
- ``GET    /v1/ski/pistes``        : Index of the pilot French Alpine ski areas with bundled downhill piste and IGN RGE ALTI relief metadata (ADR 0109).
- ``GET    /v1/ski/pistes/{area_id}`` : Downhill pistes, lifts, 360-degree horizon profiles and Winstral Sx wind shelter for a pilot ski area (`outside_coverage` for non-pilot areas; `open_status` always `null`).
- ``GET    /v1/hiking/shelters``   : Mountain refuges and shelters of France (IGN BD TOPO and RGE ALTI, Licence Ouverte 2.0, ADR 0110).
- ``GET    /v1/hiking/shelters/map`` : Every refuge and shelter of that catalogue in one compact positional-array answer, with `ETag` and `304 Not Modified` support.
- ``GET    /v1/activities/{id}``   : A verdict hour by hour for surf, kite, boat and shore fishing at a spot, with the tide and the
                                     coastal warnings (ADR 0016); every verdict is a rule of Vigie, written in the answer.
- ``GET    /v1/activities/overview``: Every spot's four activities in short (best verdict of the next 24 hours, why, best slot, now),
                                     for a list or a ranking; the same rules, no request more to the providers.
- ``GET    /v1/surf/overview``     : Every spot in short: the current hour and the best slot of the next three days (one request
                                     to the providers for all of them).
- ``GET    /v1/experimental/prealert`` : EXPERIMENTAL, UNOFFICIAL: the pre-alert levels Vigie computes for a province of Turkey
                                     (ADR 0011); 404 unless ``VIGIE_PREALERT_TR`` is on. Not an official warning.
- ``GET    /v1/geojson/hazards``   : IETF RFC 7946 GeoJSON (``FeatureCollection``): one point per hazard.
- ``GET    /v1/geojson/hazards/{id}/forecast`` : the forecast of a hazard that has one (``has_forecast``): the cone and track
                                     of a tropical cyclone, the arrival times of a tsunami, as GeoJSON.
- ``GET    /v1/fires``             : the active fires (NASA FIRMS hotspots) of a ``bbox`` and of the last hours, as GeoJSON.
- ``GET    /v1/fires/grid``        : the same detections counted per cell, for small zooms. Both are off with ``VIGIE_ENABLE_FIRMS=0``.
- ``GET    /v1/drought``           : French drought restriction zones, decrees and water-usage rules (VigiEau, Licence Ouverte 2.0) for a position (``lat, lon``) or commune INSEE code.
- ``GET    /v1/drought/departments``: French departmental maximum drought levels (101 departments) from VigiEau.
- ``GET    /v1/pollens``           : European pollen concentrations and 4-day daily peaks (CAMS Europe via Open-Meteo Air Quality); ``outside_coverage`` outside Europe with zero upstream calls.
- ``GET    /v1/avalanches``        : Official avalanche bulletins (SLF Switzerland/Liechtenstein, Avalanche.report Euregio Tirol/Südtirol/Trentino, Météo-France BRA for the French massifs, NVE for Norway) for a position (``lat, lon``).
- ``GET    /v1/pollen-index``      : The pollen index of the commune of a position in metropolitan France and Corsica (Atmo France / AASQA): six levels per taxon, today and the next days.
- ``GET    /v1/soil-moisture``     : The moisture of the soil at a position in metropolitan France (Météo-France SIM2, 8 km): the soil wetness index and its standardized index over 10 days.
- ``GET    /v1/sargassum/gases``   : The daily bulletin of the gases (H2S, NH3) of the sargassum stranded on the shore of Martinique (Madininair), the sites nearest a position first.
- ``GET    /v1/snow/depth``        : Snow on the ground from the base to the top of a place in the French massifs (Météo-France snow model, and the nearest snow station that measured).
- ``GET    /v1/risks/place``       : The known natural and technological risks of a place in France (Géorisques).
- ``GET    /v1/nuclear/notices``   : The ASNR's notices of incidents in the French nuclear installations, with the site they name
                                     and the INES level they state (worked out by Vigie). Not a hazard, never an alert.
- ``GET    /v1/water/levels``      : The rivers (height, flow) and the groundwater near a place in France (Hub'Eau).
- ``GET    /v1/cap/alerts``        : OASIS CAP 1.2 (Common Alerting Protocol).
- ``GET    /v1/vigilances``        : Official national weather warnings (MeteoAlarm, DWD, ECCC, MetService, NWS, the Vigicrues
                                     river floods of France, and the national services of the WMO registry) for a point
                                     (``lat, lon``) or a country (``country``), and the tsunami messages of the U.S.
                                     warning centres (``source=tsunami``).
- ``GET    /v1/vigilances.geojson``: The same, as GeoJSON.
- ``GET    /v1/vigilances/countries``: The countries this instance has a source for, with the sources and whether their
                                     reuse terms were verified; with ``uncovered=true``, the other countries too, each with
                                     the reason nothing is read for it.
- ``GET    /v1/vigilances/archive``: Every official warning this instance saw, kept as it was served, filtered by country, area,
                                     source, phenomenon, level and period, with the hours each source was read.
- ``GET    /v1/vigilances/archive/stats``: What the archive took in per day and what it weighs on disk.
- ``GET    /v1/events``            : Events instead of lines: the official warnings of one phenomenon, level and region grouped, the
                                     earthquakes of one sequence, each other hazard, of the world or of a country, ranked by an
                                     impact score (``min_impact=60``: what counts in a world view) and filtered by family (ADR 0012).
- ``GET    /v1/families``          : The families of phenomena (wind, rain and floods, ..., space weather) and what each holds.
- ``GET    /v1/travel``            : The travel advice of five foreign ministries: each one's level for each country (its own
                                     words), the comparison (ours, not official) and the ministries not read, with why.
- ``GET    /v1/travel/health``     : The ECDC's recent publications on communicable disease threats and the CDC's travel notices
                                     (title, level, date and link only; the countries they name are matched by Vigie), and the
                                     WHO, linked only.
- ``GET    /v1/travel/{country}``  : One country: every ministry's advice with its text untouched, the comparison, the versions
                                     this instance has archived, and the ECDC's publications and the CDC's notices that name it.
- ``POST   /v1/simulate``          : Inject a simulated scenario (always labelled as a simulation). Off unless
                                     ``VIGIE_ENABLE_SIMULATION=1``: it answers 403 otherwise.
- ``WS     /v1/stream``            : Real-time WebSocket stream for connected terminals.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from enum import Enum
from typing import Any, AsyncIterator, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi import Path as FastAPIPath
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from app import LICENCE, SOURCE_CODE_URL, __version__, clock, visitor_cells
from app.callers import CallerMiddleware
from app.client_usage import ClientCounter, ClientCountMiddleware, ClientCountPilot
from app.client_usage import enabled as client_count_enabled
from app.collectors.base import CollectorUnavailableError
from app.collectors.grid import (
    MAX_ELEVATION_M,
    MIN_ELEVATION_M,
    NODE_CELLS_DEG,
    is_grid_node,
    served_node_cell,
    snap_elevation_m,
    snap_to_grid,
)
from app.collectors.meteofrance_cloud_field import LEVEL_IDS as CLOUD_FIELD_LEVELS
from app.collectors.meteofrance_radar import AREAS as RADAR_AREAS
from app.collectors.meteofrance_radar import SMOOTH as SMOOTH_RADAR
from app.collectors.meteofrance_radar import TRANSPARENT_PNG, tile_touches
from app.collectors.meteofrance_rain_field import LEVEL_IDS as RAIN_FIELD_LEVELS
from app.collectors.meteofrance_wind_field import LEVEL_IDS as WIND_FIELD_LEVELS
from app.collectors.nasa_gibs_imerg import MAX_ZOOM as OBSERVED_RAIN_MAX_ZOOM
from app.collectors.nasa_gibs_imerg import MIN_ZOOM as OBSERVED_RAIN_MIN_ZOOM
from app.etag import etag_matches
from app.metrics import (
    METRICS_CONTENT_TYPE,
    MetricsMiddleware,
    preinitialize_open_meteo_metrics,
    record_points_cells,
    record_stream_refusal,
    start_event_loop_lag_monitor,
    stop_event_loop_lag_monitor,
    sync_and_render_metrics,
)
from app.models.activities import ActivitiesForecast, ActivitiesOverview, BoatCategory
from app.models.avalanches import AvalancheResponse
from app.models.beach_tides import BeachTidesResponse
from app.models.beaches import BeachList, BeachMapResponse, SkiAreaList
from app.models.buoys import SpotBuoyReading, SpotBuoys
from app.models.catnat import CatNatHazardType, CatNatHistoryResponse
from app.models.climate import ClimateNormalsResponse
from app.models.climate_recent import ClimateRecentResponse
from app.models.cloud_field import CloudFieldMap
from app.models.drought import (
    DroughtDepartmentsResponse,
    DroughtLevel,
    DroughtProfile,
    DroughtResponse,
    DroughtWaterType,
)
from app.models.earthquakes import EarthquakesQuery, EarthquakesResponse
from app.models.events import EventsResponse, FamiliesResponse
from app.models.fires import FiresCollection, FiresGrid
from app.models.forecast import HazardForecast
from app.models.forest_fire import ForestFireResponse
from app.models.gust_hail_soon import GUST_HAIL_SOON_MAX, GustHailSoonResponse
from app.models.hiking_shelters import MountainShelterList, MountainShelterMapResponse, ShelterKind
from app.models.nuclear import NuclearNotices
from app.models.place_risks import PlaceRisksPrecision, PlaceRisksResponse
from app.models.places import WatchedPoint, WatchedPointUpsertRequest
from app.models.pollen_index import PollenIndexResponse
from app.models.pollens import PollensResponse
from app.models.prealert import PrealertResponse
from app.models.provider_history import ProviderHistoryResponse, ProviderMonthResponse
from app.models.radar import RadarFrance, RadarNowcastFrance
from app.models.rain_field import RainFieldMap
from app.models.rain_observed import ObservedRainMap
from app.models.rain_soon import RAIN_SOON_MAX, RainSoonResponse
from app.models.sargassum import SargassumGasesResponse
from app.models.schemas import (
    POINTS_DAYS_DEFAULT,
    POINTS_HOURS_DEFAULT,
    POINTS_MAX,
    CAPFeedResponse,
    CircuitState,
    DeviceType,
    GeoJSONFeatureCollection,
    HazardCategory,
    HistoryResponse,
    MonitoredZoneConfig,
    MonitoredZoneUpsertRequest,
    PointResponse,
    PointsResponse,
    ProviderHealth,
    SeverityLevel,
    SimulationRequest,
    SimulationResponse,
    SnapshotResponse,
)
from app.models.sea_buoys import SeaBuoys
from app.models.sea_communes import CommuneAnswer, CommuneList
from app.models.sea_level import SeaLevelMap
from app.models.sea_places import PlaceAnswer, PlaceList, PlaceType
from app.models.seabed import SpotSeabed
from app.models.ski_pistes import SkiPisteIndexResponse, SkiPistesResponse
from app.models.ski_snow_summary import SkiSnowSummaryResponse
from app.models.ski_snowfall import SkiSnowfallResponse
from app.models.sky import AuroraOvalCollection, AuroraResponse, EclipseDetail, EclipseList, EclipseMapCollection
from app.models.snow import SnowDepthResponse
from app.models.soil_moisture import SoilMoistureResponse
from app.models.stations import SpotStationReading, SpotStations, StationWindMap
from app.models.surf import SurfForecast, SurfOverview, SurfSpots, TidePreference
from app.models.tides import CoastalTides, TideFieldResponse, TidesResponse
from app.models.towns_weather import TownsWeatherResponse
from app.models.travel import TravelCountryDetail, TravelHealth, TravelOverview
from app.models.vigilance import (
    UncoveredCountry,
    VigilanceArchiveQuery,
    VigilanceArchiveResponse,
    VigilanceArchiveStats,
    VigilanceCountry,
    VigilanceGeoJSONCollection,
    VigilancePhenomenon,
    VigilancesResponse,
)
from app.models.watch import WatchedPointsStatus
from app.models.water_levels import WaterLevelsResponse
from app.models.wind_field import WindFieldMap
from app.routers.dashboard import router as dashboard_router
from app.security import AdminTokenMiddleware, admin_token, document_admin_token
from app.services import (
    activities,
    beach_tides,
    beaches,
    buoys,
    cloud_field,
    gust_hail_soon,
    hiking_shelters,
    official_tides,
    radar_france,
    rain_field,
    rain_observed,
    rain_soon,
    sea_buoys,
    sea_communes,
    sea_level,
    sea_places,
    seabed,
    ski_pistes,
    ski_snow_summary,
    ski_snowfall,
    station_wind,
    stations,
    surf,
    surf_correction,
    tide_correction,
    tide_field,
    tides,
    wind_field,
)
from app.services import activities_overview as activities_summary
from app.services import earthquakes as quakes
from app.services.aggregator import AggregatorService
from app.services.catnat import UnknownCommuneError, query_catnat_history
from app.services.climate import DEFAULT_MAX_DISTANCE_KM, query_climate_normals
from app.services.climate_recent import query_climate_recent
from app.services.events import FAMILIES, FAMILIES_NOTE, FAMILY_IDS, WORLD_MIN_IMPACT
from app.services.fires import (
    CELL_SIZES,
    CELLS_DEFAULT,
    CELLS_MAX,
    FEATURES_DEFAULT,
    FEATURES_MAX,
    NEARBY_RADIUS_DEFAULT_KM,
    NEARBY_RADIUS_MAX_KM,
    WINDOW_DEFAULT_H,
    WINDOW_MAX_H,
    FiresOff,
    FiresUnavailable,
    FiresWindowTooLong,
    parse_bbox,
)
from app.services.forest_fire import query_forest_fire
from app.services.geoindex import DEFAULT_RIVER_RADIUS_KM, MAX_RIVER_RADIUS_KM
from app.services.means_told import means_told
from app.services.nuclear_notices import DEFAULT_RADIUS_KM, MAX_DAYS, MAX_RADIUS_KM, query_notices
from app.services.place_risks import query_place_risks
from app.services.pollen_index import query_pollen_index
from app.services.sargassum import query_sargassum_gases
from app.services.scheduler import BackgroundAlertScheduler
from app.services.snow import query_snow_depth
from app.services.soil_moisture import query_soil_moisture
from app.services.storage_wal import WatchedPointsLimitError
from app.services.towns_weather import CACHE_CONTROL as TOWNS_WEATHER_CACHE
from app.services.vigilance import FOLLOW_DECIMALS, TSUNAMI_SOURCE, parse_languages
from app.services.vigilance_archive import ARCHIVE_RETRY_AFTER_S, ArchiveBusyError
from app.services.water_levels import query_water_levels
from app.stream_limits import (
    CLOSE_POLICY,
    CLOSE_TOO_BIG,
    CLOSE_TRY_LATER,
    REFUSED_CONNECTIONS,
    REFUSED_MESSAGES,
    REFUSED_SIZE,
    STREAM_MESSAGE_MAX_CHARS,
    STREAM_RETRY_AFTER_S,
    MessageAllowance,
    stream_max_connections,
)

# The most positions one WebSocket connection can follow for official warnings.
MAX_FOLLOWED_POINTS_PER_CONNECTION = 10


async def _refuse_stream(websocket: WebSocket) -> None:
    """Answer the handshake with a 503 and ``Retry-After``; a server that cannot answer it with a response closes it (403)."""
    if "websocket.http.response" in websocket.scope.get("extensions", {}):
        detail = {"detail": "This instance has no room for one more connection to /v1/stream now; GET /v1/vigilances gives the same warnings."}
        await websocket.send_denial_response(JSONResponse(detail, 503, headers={"Retry-After": str(STREAM_RETRY_AFTER_S)}))
    else:
        await websocket.close(code=CLOSE_TRY_LATER)


class WebSocketHub:
    """Manager of the real-time WebSocket connections (Waveshare 7B, M5Stack Tab5, web).

    A client can also follow positions (``{"action": "follow", "lat": .., "lon": ..}``): the scheduler then pushes it the
    changes of the official warnings of those positions (`vigilance_push`). The positions live in memory, per
    connection, and are forgotten with it.
    """

    def __init__(self, max_connections: Optional[int] = None) -> None:
        self.active_connections: list[WebSocket] = []
        self.following: dict[WebSocket, set[tuple[float, float]]] = {}
        self.max_connections = stream_max_connections() if max_connections is None else max_connections
        self._opening = 0  # accepted, not yet in ``active_connections``: they hold their place while the handshake is answered

    async def connect(self, websocket: WebSocket) -> bool:
        """Open the connection; ``False`` when the instance has as many as it takes (``app/stream_limits.py``): it is then refused."""
        if len(self.active_connections) + self._opening >= self.max_connections:
            record_stream_refusal(REFUSED_CONNECTIONS)
            await _refuse_stream(websocket)
            return False
        self._opening += 1
        try:
            await websocket.accept()
        finally:
            self._opening -= 1
        self.active_connections.append(websocket)
        return True

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        self.following.pop(websocket, None)

    def follow(self, websocket: WebSocket, lat: float, lon: float) -> Optional[tuple[float, float]]:
        """Follow a position (rounded to ``FOLLOW_DECIMALS`` decimals); ``None`` when the connection follows too many."""
        key = (round(lat, FOLLOW_DECIMALS), round(lon, FOLLOW_DECIMALS))
        points = self.following.setdefault(websocket, set())
        if key not in points and len(points) >= MAX_FOLLOWED_POINTS_PER_CONNECTION:
            return None
        points.add(key)
        return key

    def unfollow(self, websocket: WebSocket, lat: float, lon: float) -> None:
        self.following.get(websocket, set()).discard((round(lat, FOLLOW_DECIMALS), round(lon, FOLLOW_DECIMALS)))

    def followed_points(self) -> set[tuple[float, float]]:
        """Every position that some connection follows."""
        return {point for points in self.following.values() for point in points}

    async def send_to_followers(self, point: tuple[float, float], message: dict[str, Any]) -> None:
        """Send a message to the connections that follow ``point``."""
        stale: list[WebSocket] = []
        for conn, points in list(self.following.items()):
            if point in points:
                try:
                    await conn.send_json(message)
                except Exception:
                    stale.append(conn)
        for s in stale:
            self.disconnect(s)

    async def broadcast(self, message: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for conn in list(self.active_connections):
            try:
                await conn.send_json(message)
            except Exception:
                stale.append(conn)
        for s in stale:
            self.disconnect(s)


aggregator = AggregatorService()
ws_hub = WebSocketHub()
scheduler = BackgroundAlertScheduler(aggregator=aggregator, ws_hub=ws_hub, interval_seconds=90)


def _env_flag(name: str) -> bool:
    """True when the environment variable ``name`` is ``1`` / ``true`` / ``yes`` / ``on`` (default: off)."""
    return os.environ.get(name, "0").strip().lower() in {"1", "true", "yes", "on"}


def scheduler_enabled() -> bool:
    """The background scheduler runs only when ``VIGIE_SCHEDULER`` is ``1`` / ``true`` / ``yes`` / ``on``."""
    return _env_flag("VIGIE_SCHEDULER")


def simulation_enabled() -> bool:
    """``POST /v1/simulate`` works only when ``VIGIE_ENABLE_SIMULATION`` is ``1`` / ``true`` / ``yes`` / ``on``.

    The route has no authentication and writes simulated alerts into the hazard history, so an
    instance that is reachable by others must keep it off (the default). Read at each request.
    """
    return _env_flag("VIGIE_ENABLE_SIMULATION")


def watched_points_write_enabled() -> bool:
    """``POST`` and ``DELETE`` of ``/v1/watched-points`` work only when ``VIGIE_ENABLE_WATCHED_POINTS_WRITE`` is ``1`` / ``true`` / ``yes`` / ``on``.

    The routes have no authentication and a watched point is personal (a home, for example), so an instance that others can
    reach keeps them off (the default) or puts a reverse proxy in front that lets nobody write. The reads always work.
    Read at each request.
    """
    return _env_flag("VIGIE_ENABLE_WATCHED_POINTS_WRITE")


def require_watched_points_write() -> None:
    """Refuse a write of the watched points (403) while ``VIGIE_ENABLE_WATCHED_POINTS_WRITE`` is not on; it runs before the body is read."""
    if not watched_points_write_enabled():
        raise HTTPException(
            status_code=403,
            detail=(
                "Writing watched points is disabled on this instance. Set VIGIE_ENABLE_WATCHED_POINTS_WRITE=1 to enable it, "
                "only on an instance that trusted clients alone can reach (the routes have no authentication)."
            ),
        )


log = logging.getLogger(__name__)


def _make_prealert_pilot() -> Optional[Any]:
    """The unofficial pre-alert pilot for Turkey (ADR 0011 and its amendment), when ``VIGIE_PREALERT_TR`` is on (read at start)."""
    from app.prealert.shadow import enabled

    if not enabled():
        return None
    from app.prealert.shadow import EcmwfOpenDataCollector, ShadowPilot, ShadowStore

    pilot = ShadowPilot(EcmwfOpenDataCollector(ShadowStore()))
    aggregator.attach(pilot.collector)  # its reads, failures and quota in /v1/health, /v1/providers and the metrics, as any source
    return pilot


prealert_pilot = _make_prealert_pilot()


def _make_rain_shadow_pilot() -> Optional[Any]:
    """The learned rain, worked out in shadow and served to nobody (ADR 0113), when ``VIGIE_RAIN_MODEL_SHADOW`` is on (read at start)."""
    if os.environ.get("VIGIE_RAIN_MODEL_SHADOW") is None:  # nothing imported by an instance that never heard of it
        return None
    from app.services.rain_shadow import (
        ALOFT_FLAG,
        FORECASTS_FLAG,
        SIX_HOURS_FLAG,
        TOGETHER_FLAG,
        RainShadowPilot,
        enabled,
    )

    if not enabled():
        return None
    radar, stations = aggregator.meteofrance_radar, aggregator.meteofrance_obs
    if radar is None or stations is None:
        log.warning("VIGIE_RAIN_MODEL_SHADOW is on but the gateway or the key of the stations is missing: nothing is worked out")
        return None
    sky = None
    if enabled(flag=ALOFT_FLAG):
        from app.collectors.noaa_gfs import NoaaGfsCollector
        from app.services.gfs_ahead import GfsAhead

        sky = GfsAhead(NoaaGfsCollector())
        aggregator.attach(sky.collector)  # its reads, failures and quota in the metrics only
    forecasts = None
    if enabled(flag=FORECASTS_FLAG):
        from app.collectors.dwd_rain_forecast import DwdRainForecastCollector
        from app.services.forecasts_ahead import ForecastsAhead

        forecasts = ForecastsAhead(radar, DwdRainForecastCollector())
        aggregator.attach(forecasts.german)
    together = enabled(flag=TOGETHER_FLAG)
    if together and (sky is None or forecasts is None):
        log.warning("%s does nothing without %s and %s", TOGETHER_FLAG, ALOFT_FLAG, FORECASTS_FLAG)
        together = False
    hourly = None
    if enabled(flag=SIX_HOURS_FLAG):
        if forecasts is None or aggregator.meteofrance_rain_field is None:
            log.warning("%s does nothing without %s and the forecast rain map", SIX_HOURS_FLAG, FORECASTS_FLAG)
        else:
            from app.services.hourly_ahead import HourlyAhead

            hourly = HourlyAhead(aggregator.meteofrance_rain_field)
            forecasts.further = True
    calculations = {
        "the terrain and the air above": sky is not None,
        "two rain forecasts": forecasts is not None,
        "all of it at once": together,
        "the six hours to come": hourly is not None,
    }
    told = [what for what, on in calculations.items() if on]
    log.info("learned rain: worked out in shadow%s, served to nobody", f", with {' and '.join(told)}" if told else "")
    return RainShadowPilot(radar, stations, sky=sky, forecasts=forecasts, together=together, hourly=hourly)


rain_shadow_pilot = _make_rain_shadow_pilot()


def _make_lightning_shadow_pilot() -> Optional[Any]:
    """The lightning seen by Meteosat, read in shadow (ADR 0064) when ``VIGIE_LIGHTNING_SHADOW`` is on, and kept for ``GET /v1/lightning/recent``
    when ``VIGIE_LIGHTNING`` is on too (ADR 0137; both read at start). The second alone reads nothing."""
    if os.environ.get("VIGIE_LIGHTNING_SHADOW") is None and os.environ.get("VIGIE_LIGHTNING") is None:
        return None  # nothing imported by an instance that never heard of it
    from app.services.lightning_recent import ENV_FLAG, LightningRecent, ServedDwdLightningCollector
    from app.services.lightning_shadow import DwdLightningCollector, LightningShadowPilot, enabled
    from app.services.station_turns import flag_is_on

    served = flag_is_on(ENV_FLAG)
    if not enabled():
        if served:
            log.warning("VIGIE_LIGHTNING does nothing without VIGIE_LIGHTNING_SHADOW, which reads the lightning")
        return None
    pilot = LightningShadowPilot(
        ServedDwdLightningCollector() if served else DwdLightningCollector(), recent=LightningRecent() if served else None
    )
    aggregator.attach(pilot.collector)  # its reads, failures and quota: in the metrics only when nothing is served
    log.info("lightning: read every five minutes, %s", "served to the map" if served else "in shadow, served to nobody")
    return pilot


lightning_shadow_pilot = _make_lightning_shadow_pilot()


def _make_daily_minimum_pilot() -> Optional[Any]:
    """The learned minimum of the next days, worked out in shadow and served to nobody (ADR 0116), when ``VIGIE_DAILY_MINIMUM_SHADOW`` is on
    (read at start)."""
    if os.environ.get("VIGIE_DAILY_MINIMUM_SHADOW") is None:  # nothing imported by an instance that never heard of it
        return None
    from app.services.daily_minimum_shadow import DailyMinimumPilot, enabled

    if not enabled():
        return None
    french, world = aggregator.meteofrance_weather, aggregator.open_meteo
    if french is None or not world.self_hosted:
        log.warning("VIGIE_DAILY_MINIMUM_SHADOW is on but the gateway or an Open-Meteo of our own is missing: nothing is worked out")
        return None
    log.info("daily minimum: worked out in shadow, served to nobody")
    return DailyMinimumPilot(french, world)


daily_minimum_pilot = _make_daily_minimum_pilot()


def _make_rain_mean_pilot() -> Optional[Any]:
    """The rain of the next days as the mean of several models, worked out in shadow and served to nobody (ADR 0121), when
    ``VIGIE_RAIN_MEAN_SHADOW`` is on (read at start)."""
    if os.environ.get("VIGIE_RAIN_MEAN_SHADOW") is None:  # nothing imported by an instance that never heard of it
        return None
    from app.services.rain_mean_shadow import RainMeanPilot, enabled

    if not enabled():
        return None
    french, world = aggregator.meteofrance_weather, aggregator.open_meteo
    if french is None or not world.self_hosted:
        log.warning("VIGIE_RAIN_MEAN_SHADOW is on but the gateway or an Open-Meteo of our own is missing: nothing is worked out")
        return None
    log.info("rain of several models: their mean is worked out in shadow, served to nobody")
    return RainMeanPilot(french, world)


rain_mean_pilot = _make_rain_mean_pilot()


def _make_rain_six_pilot() -> Optional[Any]:
    """The chance of rain of the next days learned on six models, worked out in shadow and served to nobody (ADR 0122), when
    ``VIGIE_RAIN_SIX_SHADOW`` is on (read at start)."""
    if os.environ.get("VIGIE_RAIN_SIX_SHADOW") is None:  # nothing imported by an instance that never heard of it
        return None
    from app.services.rain_six_shadow import RainSixPilot, enabled

    if not enabled():
        return None
    french, world = aggregator.meteofrance_weather, aggregator.open_meteo
    if french is None or not world.self_hosted:
        log.warning("VIGIE_RAIN_SIX_SHADOW is on but the gateway or an Open-Meteo of our own is missing: nothing is worked out")
        return None
    log.info("rain of six models: the chance is worked out in shadow, served to nobody")
    return RainSixPilot(french, world)


rain_six_pilot = _make_rain_six_pilot()


def _make_temperature_mean_pilot() -> Optional[Any]:
    """The temperature of the next days as the mean of several models, worked out in shadow and served to nobody (ADR 0124), when
    ``VIGIE_TEMPERATURE_MEAN_SHADOW`` is on (read at start)."""
    if os.environ.get("VIGIE_TEMPERATURE_MEAN_SHADOW") is None:  # nothing imported by an instance that never heard of it
        return None
    from app.services.temperature_mean import models_of
    from app.services.temperature_mean_shadow import TemperatureMeanPilot, enabled

    if not enabled():
        return None
    french, world = aggregator.meteofrance_weather, aggregator.open_meteo
    if french is None or not world.self_hosted:
        log.warning("VIGIE_TEMPERATURE_MEAN_SHADOW is on but the gateway or an Open-Meteo of our own is missing: nothing is worked out")
        return None
    try:
        models = models_of()
    except ValueError as error:
        log.warning("%s: nothing is worked out", error)
        return None
    log.info("temperature of several models: the mean of %s is worked out in shadow, served to nobody", ", ".join(models))
    return TemperatureMeanPilot(french, world, models=models)


temperature_mean_pilot = _make_temperature_mean_pilot()


def _make_near_stations_pilot() -> Optional[Any]:
    """The temperature of the next hours corrected by the stations around, worked out in shadow and served to nobody (ADR 0126), when
    ``VIGIE_NEAR_STATIONS_SHADOW`` is on (read at start)."""
    if os.environ.get("VIGIE_NEAR_STATIONS_SHADOW") is None:  # nothing imported by an instance that never heard of it
        return None
    from app.services.near_stations_shadow import NearStationsPilot, enabled

    if not enabled():
        return None
    french, stations = aggregator.meteofrance_weather, aggregator.meteofrance_obs
    if french is None or stations is None:
        log.warning("VIGIE_NEAR_STATIONS_SHADOW is on but the gateway or the key of the stations is missing: nothing is worked out")
        return None
    log.info("temperature corrected by the stations around: worked out in shadow, served to nobody")
    return NearStationsPilot(french, stations)


near_stations_pilot = _make_near_stations_pilot()


def _make_cloud_image() -> tuple[Optional[Any], Optional[Any]]:
    """The clouds Meteosat sees now (ADR 0134): the reader of the image, when ``VIGIE_CLOUD_IMAGE`` or ``VIGIE_CLOUD_IMAGE_SHADOW`` is on, and what is
    worked out in shadow, when the second is (both read at start). Only the first puts the image in the answers."""
    if os.environ.get("VIGIE_CLOUD_IMAGE") is None and os.environ.get("VIGIE_CLOUD_IMAGE_SHADOW") is None:
        return None, None
    from app.collectors.eumetsat_cloud_mask import EumetsatCloudMaskCollector, ServedCloudMaskCollector
    from app.services import cloud_image, cloud_image_shadow
    from app.services.station_turns import flag_is_on

    served, shadow = flag_is_on(cloud_image.ENV_FLAG), flag_is_on(cloud_image_shadow.ENV_FLAG)
    if not (served or shadow):
        return None, None
    stations, radar, french = aggregator.meteofrance_obs, aggregator.meteofrance_radar, aggregator.meteofrance_weather
    if stations is None or radar is None or french is None:
        log.warning("the clouds seen by Meteosat need the gateway and the key of the stations: no image is read")
        return None, None
    reader = cloud_image.CloudImageReader(ServedCloudMaskCollector() if served else EumetsatCloudMaskCollector(), stations)
    aggregator.attach(reader.images)
    if served:
        aggregator.cloud_image = reader
    log.info("clouds seen by Meteosat: read every 15 minutes, %s", "used in the answers" if served else "in shadow, served to nobody")
    return reader, cloud_image_shadow.CloudImageShadow(french, reader) if shadow else None


cloud_image_reader, cloud_image_shadow_pilot = _make_cloud_image()

# The count of the clients that ask each day, without knowing which (ADR 0085): off unless VIGIE_CLIENT_COUNT=1.
client_counter = ClientCounter() if client_count_enabled() else None
client_count_pilot = ClientCountPilot(client_counter) if client_counter is not None else None


async def _attach_ski_snowfall() -> None:
    """Build the fresh snow of the ski areas (ADR 0074) at the start rather than at its first request (the list of areas is read
    in about 0.1 s), and list its collectors with the others (one a source: the gateway in the box of France, the self-hosted
    Open-Meteo elsewhere), so that /v1/health, /v1/providers and the metrics see them from the start, and a source with no instance of
    ours in ``disabled_sources``. Nothing is read from a provider here. When it cannot be built, the API starts all the same (rule 3):
    the route builds it later."""
    try:
        service = await clock.run_blocking(ski_snowfall.shared, aggregator.open_meteo.grid_deg)
    except Exception:
        log.warning("the fresh snow of the ski areas could not be built at the start", exc_info=True)
        return
    for collector in service.collectors:
        aggregator.attach(collector)
    for off in service.off_sources():
        aggregator.attach_off(off)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Load the bundled fault traces, start the background scheduler when enabled and stop it cleanly on shutdown."""
    aggregator.places.faults()  # read once at the start, not by the first request that needs them
    await aggregator.budget_memory.restore()  # before any request: what the budgets spent before the restart (ADR 0138)
    aggregator.budget_memory.start()
    for map_collector in (
        aggregator.meteofrance_wind_field,
        aggregator.meteofrance_rain_field,
        aggregator.meteofrance_cloud_field,
        aggregator.meteofrance_rain_nowcast,
    ):
        if map_collector is not None:  # the images of the wind, rain and cloud maps made before the restart (VIGIE_MAP_IMAGES_DIR)
            await map_collector.restore()
    await aggregator.towns_weather.restore()  # the weather of the towns read before the restart (ADR 0052)
    if scheduler_enabled():
        scheduler.start()
    aggregator.provider_history.start()  # the hourly history of each source, written every 5 minutes (ADR 0069)
    aggregator.fires.warm_up()  # the first read of the fires (unless the instance turned FIRMS off) starts now, not at the first visitor
    if prealert_pilot is not None:
        prealert_pilot.start()
    if client_count_pilot is not None:
        client_count_pilot.start()
    if rain_shadow_pilot is not None:
        rain_shadow_pilot.start()
    if lightning_shadow_pilot is not None:
        lightning_shadow_pilot.start()
    if daily_minimum_pilot is not None:
        daily_minimum_pilot.start()
    if rain_mean_pilot is not None:
        rain_mean_pilot.start()
    if rain_six_pilot is not None:
        rain_six_pilot.start()
    if temperature_mean_pilot is not None:
        temperature_mean_pilot.start()
    if near_stations_pilot is not None:
        near_stations_pilot.start()
    if cloud_image_reader is not None:
        cloud_image_reader.start()
    if cloud_image_shadow_pilot is not None:
        cloud_image_shadow_pilot.start()
    await _attach_ski_snowfall()
    preinitialize_open_meteo_metrics(aggregator.get_all_collectors())
    start_event_loop_lag_monitor()
    try:
        yield
    finally:
        await stop_event_loop_lag_monitor()
        await scheduler.stop()
        await aggregator.provider_history.stop()  # writes what was counted since the last write
        if prealert_pilot is not None:
            await prealert_pilot.stop()
        if rain_shadow_pilot is not None:
            await rain_shadow_pilot.stop()
        if lightning_shadow_pilot is not None:
            await lightning_shadow_pilot.stop()
        if daily_minimum_pilot is not None:
            await daily_minimum_pilot.stop()
        if rain_mean_pilot is not None:
            await rain_mean_pilot.stop()
        if rain_six_pilot is not None:
            await rain_six_pilot.stop()
        if temperature_mean_pilot is not None:
            await temperature_mean_pilot.stop()
        if near_stations_pilot is not None:
            await near_stations_pilot.stop()
        if cloud_image_shadow_pilot is not None:
            await cloud_image_shadow_pilot.stop()
        if cloud_image_reader is not None:
            await cloud_image_reader.stop()
        if client_count_pilot is not None:
            await client_count_pilot.stop()  # writes what was counted since the last write
        await aggregator.budget_memory.stop()  # after all that sends requests
        await aggregator.aclose()


app = FastAPI(
    title="Vigie API",
    version=__version__,
    license_info={"name": LICENCE, "identifier": LICENCE},
    lifespan=lifespan,
    description=(
        "Aggregates world natural hazards (USGS, EMSC, GDACS, NOAA NWS, USGS Volcano, NOAA SWPC), the official "
        "national weather warnings (MeteoAlarm, DWD, Environment and Climate Change Canada, MetService, NOAA NWS, "
        "Vigicrues) "
        "and weather (Open-Meteo, MET Norway fallback, RainViewer radar, marine, river discharge, "
        "air quality) for the Vigie displays. A value no provider supplied is reported as unknown "
        "(null, or an empty field in the embedded frame); nothing is ever made up. "
        "Standards: IETF RFC 7946 GeoJSON, OASIS CAP 1.2. "
        f"The code is free software ({LICENCE}), its source is at {SOURCE_CODE_URL}; "
        "the data belongs to each provider under its own terms (SOURCES.md), and every "
        "block of data carries an `attribution` field with the credit its source asks for. "
        "This is not an official warning service: GDACS alerts are automatic and do not replace official warnings."
    ),
)

# The admin token is checked inside the CORS middleware (the CORS one is added after it, so it is the outermost): a 401 carries the CORS headers a browser needs to read it.
# Any page may read the API, never with the browser's cookies: the API reads none (the admin token is a header that a page
# has to set itself), and the site's account cookie lives on the same host. With credentials allowed, Starlette echoes the
# origin of the page and adds `Access-Control-Allow-Credentials: true`, which would let any page read with that cookie the
# day a route of this host trusts it.
app.add_middleware(AdminTokenMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(MetricsMiddleware)
app.add_middleware(CallerMiddleware)
if client_counter is not None:
    app.add_middleware(ClientCountMiddleware, counter=client_counter)

app.include_router(dashboard_router)

_default_openapi = app.openapi


def openapi_with_admin_token() -> dict[str, Any]:
    """The OpenAPI document, with the optional admin token documented on every write operation."""
    return document_admin_token(_default_openapi())


app.openapi = openapi_with_admin_token  # type: ignore[method-assign]


@app.exception_handler(RequestValidationError)
async def refuse_invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    """The 422 FastAPI answers, with two changes. The value refused (``input``) is not repeated: it may be a position, and a client
    knows what it sent (ADR 0092, amended on 2026-12-20). A number JSON cannot carry (``NaN``, ``Infinity``, which Python's parser
    accepts) is written as text in the rest of the error: without it the error itself could not be encoded and the client got a 500."""
    refused = [{key: value for key, value in error.items() if key != "input"} for error in exc.errors()]
    errors = jsonable_encoder(refused, custom_encoder={float: lambda value: value if math.isfinite(value) else str(value)})
    return JSONResponse(status_code=422, content={"detail": errors})


def self_hosted_totals(providers: list[ProviderHealth]) -> Optional[dict[str, Any]]:
    """The counters of the self-hosted Open-Meteo instances (``ProviderHealth.self_hosted``) summed over the collectors since the
    start, or ``None`` when no collector has asked one."""
    uses = [p.self_hosted for p in providers if p.self_hosted is not None]
    if not uses:
        return None
    reasons: dict[str, int] = {}
    missing_vars: dict[str, int] = {}
    for use in uses:
        for reason, count in use.public_fallback_reasons.items():
            reasons[reason] = reasons.get(reason, 0) + count
        for var_name, count in use.missing_vars.items():
            missing_vars[var_name] = missing_vars.get(var_name, 0) + count
    return {
        "calls": sum(use.calls for use in uses),
        "late": sum(use.late for use in uses),
        "unreachable": sum(use.unreachable for use in uses),
        "kept_answers": sum(use.kept_answers for use in uses),
        "public_fallbacks": sum(use.public_fallbacks for use in uses),
        "public_fallback_reasons": reasons,
        "missing_vars": missing_vars,
    }


# The sources of France that are not named ``meteofrance_*``: the providers of ``providers_summary.france_circuits_open``.
FRENCH_SOURCES = frozenset(
    {
        "vigicrues_flow",
        "vigieau",
        "hubeau_hydrometry",
        "hubeau_piezometry",
        "georisques",
        "asnr_nuclear_notices",
        "atmo_pollen",
        "madininair_sargassum",
        "shom_refmar",
        "candhis_tr",
    }
)


def french_source(provider_id: str) -> bool:
    """Whether a provider is a source of France (Météo-France, and the French public services of ``FRENCH_SOURCES``)."""
    return provider_id.startswith("meteofrance") or provider_id in FRENCH_SOURCES


#: Without them the first thing the API is for, the weather and the warnings, is not what it should be: ``status`` says so (ADR 0148).
CORE_SOURCES = ("meteofrance_weather", "open_meteo_hd", "meteofrance_vigilance")


def health_status(providers: list[ProviderHealth]) -> str:
    """``ok``; ``degraded`` when the circuit breaker of a core source is open, or those of a quarter of the sources; ``down`` when both
    sources of the weather are out, or half of all."""
    out = {p.provider_id for p in providers if p.circuit_state == CircuitState.OPEN}
    if not providers or 2 * len(out) >= len(providers) or {"meteofrance_weather", "open_meteo_hd"} <= out:
        return "down"
    return "degraded" if 4 * len(out) >= len(providers) or not out.isdisjoint(CORE_SOURCES) else "ok"


def _read_health_storage() -> tuple[str, int, dict[str, Any], dict[str, Any]]:
    return (
        aggregator.storage.get_journal_mode(),
        len(aggregator.watched_points),
        aggregator.vigilance_archive.health(),
        aggregator.surf_archive.health(),
    )


@app.get("/v1/health", tags=["Monitoring"])
async def get_health() -> dict[str, Any]:
    """Return the global health, the SQLite mode, the scheduler and the collector summary."""
    providers = aggregator.get_providers_health()
    healthy_count = sum(1 for p in providers if p.healthy)
    journal_mode, watched_count, vig_health, surf_health = await clock.run_blocking(_read_health_storage)
    return {
        "status": health_status(providers),
        "version": __version__,
        "server_utc": int(time.time()),
        "uptime_seconds": max(0, int(time.time()) - aggregator.started_at_utc),
        "storage_journal_mode": journal_mode,
        "monitored_zones_count": len(aggregator.monitored_zones),
        "watched_points_count": watched_count,
        "active_faults_loaded": len(faults) if (faults := aggregator.places.faults()) is not None else None,
        "watched_points_write_enabled": watched_points_write_enabled(),
        "admin_token_set": admin_token() is not None,
        "simulation_enabled": simulation_enabled(),
        "simulation_active": aggregator.simulation_active,
        "active_scenario": aggregator.active_scenario.value,
        "scheduler": scheduler.get_status(),
        "vigilance_archive": vig_health,
        "provider_history": aggregator.provider_history.health(),
        "surf_forecast_archive": surf_health,
        "events_cache": aggregator.events_answers.stats(),
        "towns_weather": aggregator.towns_weather.status(),
        "ready_answers": aggregator.ready_answers.stats(),  # GET /v1/snapshot and GET /v1/geojson/hazards, kept the same way
        "disabled_sources": aggregator.disabled_sources(),
        "supported_devices": [d.value for d in DeviceType],
        "providers_summary": {
            "total": len(providers),
            "healthy": healthy_count,
            "weather_fallback_active": aggregator.last_weather_fallback_used,
            "self_hosted_open_meteo": self_hosted_totals(providers),
            # The sources whose circuit breaker is open now (they failed several times in a row), and those of France alone:
            # an empty list is what a monitor checks (``len(...) == 0``).
            "circuits_open": sorted(p.provider_id for p in providers if p.circuit_state == CircuitState.OPEN),
            "france_circuits_open": sorted(
                p.provider_id for p in providers if p.circuit_state == CircuitState.OPEN and french_source(p.provider_id)
            ),
        },
        # The means of several models: how they were told over the last hour, and those that ran on their backup (ADR 0147 and 0148).
        "means": {"on_backup": means_told.on_backup(), "last_hour": means_told.last_hour()},
        "providers": [p.model_dump() for p in providers],
    }


@app.get(
    "/v1/health/live",
    tags=["Monitoring"],
    description=(
        "Whether the process answers: always `{\"status\": \"ok\"}` with a 200, and nothing is read for it (no provider, no database, no "
        "archive). It is made for a container health check that asks every minute; `GET /v1/health` says how the sources are doing."
    ),
)
async def get_health_live() -> dict[str, str]:
    """The process is up: no provider, database or archive is read."""
    return {"status": "ok"}


@app.get("/internal/metrics", include_in_schema=False)
async def get_internal_metrics() -> Response:
    """Internal Prometheus metrics endpoint (zero PII)."""
    payload = await sync_and_render_metrics(aggregator=aggregator, ws_hub=ws_hub, scheduler=scheduler)
    return Response(content=payload, media_type=METRICS_CONTENT_TYPE)


@app.get("/v1/providers", response_model=list[ProviderHealth], tags=["Monitoring"])
async def get_providers() -> list[ProviderHealth]:
    """Return the circuit breaker and TTL cache state of each provider, and its calls, weight and quota over 24 hours."""
    return aggregator.get_providers_health()


@app.get(
    "/v1/providers/month",
    response_model=ProviderMonthResponse,
    tags=["Monitoring"],
    description=(
        "Every source over one UTC month, as this instance counted it (ADR 0069): its reads, failures, outages (the circuit breaker "
        "opening after a success), the hours in which it failed and in which every read failed, its requests, and its last error. "
        "`hours_observed` says how many hours of the month the instance ran and counted: a gap is a restart, not an outage of a "
        "source. The current month by default, up to the end of the current hour; the counts are written every 5 minutes."
    ),
)
async def get_providers_month(
    month: Optional[str] = Query(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="The month, `YYYY-MM` (UTC); the current one by default"
    ),
) -> ProviderMonthResponse:
    """The totals of every source over a month."""
    return await aggregator.provider_history.month(month)


@app.get(
    "/v1/providers/{provider_id}/history",
    response_model=ProviderHistoryResponse,
    tags=["Monitoring"],
    description=(
        "What one source did, hour by hour, as this instance counted it (ADR 0069): reads, failures, outages, requests, and the "
        "last error of each hour (secrets removed). An hour without a row: the source was not read, or the instance did not run. "
        "404 for a source this instance does not have and never counted."
    ),
)
async def get_provider_history(
    provider_id: str = FastAPIPath(..., pattern=r"^[a-z0-9_]{1,64}$", description="A `provider_id` of `GET /v1/providers`"),
    hours: int = Query(default=48, ge=1, le=744, description="How many hours, the current one included (744: 31 days)"),
) -> ProviderHistoryResponse:
    """The hours of one source."""
    answer = await aggregator.provider_history.hours(provider_id, hours)
    if answer is None:
        raise HTTPException(status_code=404, detail=f"No source {provider_id!r} on this instance")
    return answer


@app.get("/v1/scheduler/status", tags=["Monitoring"])
async def get_scheduler_status() -> dict[str, Any]:
    """Return the state of the asynchronous scheduler and the tracked alerts."""
    return scheduler.get_status()


@app.post("/v1/scheduler/trigger", tags=["Monitoring"])
async def post_scheduler_trigger() -> dict[str, Any]:
    """Run one collection, differential detection and WebSocket push cycle now."""
    return await scheduler.run_single_cycle()


@app.get("/v1/zones", response_model=list[MonitoredZoneConfig], tags=["Watchlist"])
async def get_zones() -> list[MonitoredZoneConfig]:
    """List the watched geographic zones stored in SQLite."""
    return await clock.run_blocking(aggregator.list_zones)


@app.post("/v1/zones", response_model=MonitoredZoneConfig, tags=["Watchlist"])
async def upsert_zone(request: MonitoredZoneUpsertRequest) -> MonitoredZoneConfig:
    """Add or update a watched zone in SQLite."""
    return await clock.run_blocking(aggregator.upsert_zone, request)


@app.delete("/v1/zones/{zone_id}", tags=["Watchlist"])
async def delete_zone(zone_id: str) -> dict[str, Any]:
    """Delete a watched zone from the SQLite watchlist."""
    deleted = await clock.run_blocking(aggregator.delete_zone, zone_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Zone '{zone_id}' not found")
    return {"status": "deleted", "zone_id": zone_id}


@app.get("/v1/watched-points", response_model=list[WatchedPoint], tags=["Watchlist"])
async def get_watched_points() -> list[WatchedPoint]:
    """List the points the instance watches. The list is not protected (like `/v1/zones`): it is public on a public instance."""
    return await clock.run_blocking(lambda: list(aggregator.watched_points))


@app.post(
    "/v1/watched-points",
    response_model=WatchedPoint,
    tags=["Watchlist"],
    dependencies=[Depends(require_watched_points_write)],
    responses={
        403: {"description": "Writing watched points is off (`VIGIE_ENABLE_WATCHED_POINTS_WRITE` is not set to 1)."},
        409: {"description": "The instance already keeps the largest number of watched points (`VIGIE_WATCHED_POINTS_MAX`)."},
    },
)
async def upsert_watched_point(request: WatchedPointUpsertRequest) -> WatchedPoint:
    """Add or update a watched point: a name, a kind (`place`, `fault`, `volcano`, `custom`), a position and a radius.

    `/v1/watched-points/status` lists what happened near it. The point is personal: its name is shown by these two routes
    only, never in the hazards. **Off unless `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1`** (403 otherwise). The route has no
    authentication: on an instance that others can reach, keep it off or block `POST` and `DELETE` of `/v1/watched-points`
    in a reverse proxy, like `/v1/zones` and `/v1/simulate`.
    """
    try:
        return await clock.run_blocking(aggregator.upsert_watched_point, request)
    except WatchedPointsLimitError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.delete(
    "/v1/watched-points/{point_id}",
    tags=["Watchlist"],
    dependencies=[Depends(require_watched_points_write)],
    responses={403: {"description": "Writing watched points is off (`VIGIE_ENABLE_WATCHED_POINTS_WRITE` is not set to 1)."}},
)
async def delete_watched_point(point_id: str) -> dict[str, Any]:
    """Delete a watched point. Same switch as the `POST`: off unless `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1`."""
    if not await clock.run_blocking(aggregator.delete_watched_point, point_id):
        raise HTTPException(status_code=404, detail=f"Watched point '{point_id}' not found")
    return {"status": "deleted", "point_id": point_id}


@app.get(
    "/v1/watched-points/status",
    response_model=WatchedPointsStatus,
    tags=["Watchlist"],
    description=(
        "For each watched point, the events within its radius in the last `days` days (7 by default), taken from the hazards the "
        "API saw (an earthquake by the time it happened, any other hazard while it was active). A point with no event is "
        "`quiet` only when **every hazard source answered at the last reading and has been read without a gap** since "
        "`quiet_since_utc`; otherwise it is `unknown` and `unreachable_sources` says which source did not answer. The API only "
        "knows what it saw: an instance started an hour ago cannot say nothing happened in the last week. The state is "
        "computed by Vigie, not reported by a source, and is not an official warning."
    ),
)
async def get_watched_points_status(
    days: int = Query(default=7, ge=1, le=30, description="Length of the window the events are looked for in, in days"),
) -> WatchedPointsStatus:
    """Events near each watched point, and whether the API may say nothing happened."""
    return await aggregator.watched_points_status(days)


@app.get("/v1/history", response_model=HistoryResponse, tags=["Watchlist"])
async def get_hazards_history(
    category: Optional[HazardCategory] = Query(default=None, description="Filter by hazard category"),
    min_severity: Optional[SeverityLevel] = Query(default=None, description="Minimum severity (GREEN, YELLOW, ORANGE, RED)"),
    limit: int = Query(default=50, ge=1, le=500, description="Maximum number of history entries"),
) -> HistoryResponse:
    """Query the SQLite history of de-duplicated world hazards."""
    return await clock.run_blocking(
        lambda: aggregator.get_history(category=category, min_severity=min_severity, limit=limit)
    )


CATNAT_DESCRIPTION = (
    "Historical French natural disaster recognition decrees (arrêtés de catastrophe naturelle / GASPAR CatNat, 1982–2025) "
    "from the bundled offline TACCT extraction on data.gouv.fr (Licence Ouverte 2.0) paired with commune centroids from "
    "DINUM/Etalab API Découpage Administratif. Ask either for a WGS84 position (`lat` and `lon`, matched to the nearest "
    "commune centroid within French coverage) or for a 5-character French INSEE `commune` code (e.g. `75056`, `64122`, `2A004`). "
    "Covers the 101 French metropolitan and overseas departments (`FR`, `GP`, `MQ`, `GF`, `RE`, `YT`); queries outside those "
    "territories return `status: outside_coverage` with `null` counts rather than fabricated zeros. Filter locally by "
    "`hazard_type`, `since_year`, `until_year`, and paginate with `limit` (`0` returns summary counts only) and `offset`. "
    "Official decrees published in the Journal officiel and Géorisques remain authoritative."
)


@app.get(
    "/v1/history/catnat",
    response_model=CatNatHistoryResponse,
    tags=["History"],
    description=CATNAT_DESCRIPTION,
    responses={
        404: {"description": "Unknown 5-character French INSEE commune code in covered departments."},
        422: {"description": "Provide either (`lat`, `lon`) or `commune`, not both, or invalid filter range."},
    },
)
async def get_catnat_history(
    response: Response,
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="WGS84 latitude (paired with `lon`)"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="WGS84 longitude (paired with `lat`)"),
    commune: Optional[str] = Query(
        default=None,
        min_length=5,
        max_length=5,
        pattern=r"^([0-9]{5}|2[ABab][0-9]{3})$",
        description="French 5-character INSEE commune code (e.g. `75056`, `2A004`), asked instead of `lat`/`lon`",
    ),
    hazard_type: Optional[CatNatHazardType] = Query(
        default=None,
        description="Filter decrees locally by hazard category (`floods`, `drought`, `landslides`, `storms_cyclones`, `hail_snow`, `clay_shrink_swell`, `avalanche`, `other`)",
    ),
    since_year: Optional[int] = Query(default=None, ge=1982, le=2100, description="Keep decrees whose start year is >= `since_year`"),
    until_year: Optional[int] = Query(default=None, ge=1982, le=2100, description="Keep decrees whose start year is <= `until_year`"),
    limit: int = Query(default=50, ge=0, le=500, description="Maximum decrees returned (`0` returns summary only)"),
    offset: int = Query(default=0, ge=0, description="Offset into the filtered decrees list (newest first)"),
    cell: Optional[float] = Query(
        default=None,
        gt=0.0,
        le=1.0,
        description="Width in degrees of the grid cell `lat`, `lon` is the node of (`0.01` or `0.05`, ADR 0092; 422 for a raw position). "
        "`cell_communes` then gives the decrees of every commune a place of that cell can be in.",
    ),
) -> CatNatHistoryResponse:
    """Historical French GASPAR CatNat decrees and summary counts for a commune or position."""
    has_coords = lat is not None or lon is not None
    if has_coords and (lat is None or lon is None):
        raise HTTPException(status_code=422, detail="lat and lon must be provided together")
    if has_coords and commune is not None:
        raise HTTPException(status_code=422, detail="Pass either (lat, lon) or commune, not both")
    if not has_coords and commune is None:
        raise HTTPException(status_code=422, detail="Provide either (lat, lon) or commune")

    if cell is not None and commune is not None:
        raise HTTPException(status_code=422, detail="cell goes with lat and lon, not with commune")
    cell = check_cell_node(lat, lon, cell)

    try:
        result = await clock.run_blocking(
            lambda: query_catnat_history(
                lat=lat,
                lon=lon,
                commune=commune,
                hazard_type=hazard_type,
                since_year=since_year,
                until_year=until_year,
                limit=limit,
                offset=offset,
                cell=cell,
            )
        )
    except UnknownCommuneError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    response.headers["Cache-Control"] = "public, max-age=86400"
    return result


CLIMATE_NORMALS_DESCRIPTION = (
    "The normals (1991-2020, or the shorter period the sheet names) and the records of one month at the Météo-France station "
    "nearest to a position, as its climate sheet (Fiches climatologiques, Licence Ouverte 2.0) gives them: mean maximum, minimum "
    "and mean temperature, rain of the month, average days of rain, frost and heat, sunshine, and the records of heat, cold, "
    "rain in one day and gust with their day. The sheets are bundled (refreshed monthly by Météo-France, rebuilt with "
    "`tools/build_climate_normals.py`): this route asks no provider. The station is the nearest that still measures within "
    "`max_distance_km`, else the nearest there (`station.active` false: its records stopped and are not set against a value); "
    "farther, `status` is `outside_coverage` and nothing is estimated. Give `tmax`, `tmin` (°C) or `rain_mm` (one day) to get "
    "`comparison`: the difference with the normal of the month and whether the value goes past the record of the month. A normal "
    "is the mean of the whole month, not of one day, and a station at another altitude than the position can differ by several "
    "degrees: `station` says where it is. Give `elevation`, the altitude of the place (`forecast_elevation_m` of `/v1/point`), to get "
    "the nearest station within 200 m of it first; when none is, the nearest answers with `station.altitude_near` false and no "
    "temperature is compared. ADR 0027."
)


@app.get(
    "/v1/climate/normals",
    response_model=ClimateNormalsResponse,
    tags=["History"],
    description=CLIMATE_NORMALS_DESCRIPTION,
)
async def get_climate_normals(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
    month: Optional[int] = Query(default=None, ge=1, le=12, description="Month (1-12); the month of the UTC date when not given"),
    max_distance_km: float = Query(
        default=DEFAULT_MAX_DISTANCE_KM, gt=0.0, le=300.0, description="Farthest station accepted (km)"
    ),
    tmax: Optional[float] = Query(default=None, ge=-90.0, le=70.0, description="A maximum temperature (°C) to set against the month"),
    tmin: Optional[float] = Query(default=None, ge=-90.0, le=70.0, description="A minimum temperature (°C) to set against the month"),
    rain_mm: Optional[float] = Query(default=None, ge=0.0, le=2000.0, description="Rain of one day (mm) to set against the record"),
    elevation: Optional[float] = Query(
        default=None, ge=-500.0, le=9000.0, description="Altitude of the place (m): a station near that altitude is chosen first"
    ),
) -> ClimateNormalsResponse:
    """Normals and records of the month at the nearest Météo-France station, and the values given set against them."""
    result = await clock.run_blocking(
        lambda: query_climate_normals(
            lat=lat,
            lon=lon,
            month=month,
            max_distance_km=max_distance_km,
            tmax=tmax,
            tmin=tmin,
            rain_mm=rain_mm,
            elevation_m=elevation,
        )
    )
    response.headers["Cache-Control"] = "public, max-age=86400"
    return result


CLIMATE_RECENT_DESCRIPTION = (
    "The last days a Météo-France station near a position measured: minimum, maximum and mean temperature, rain of the day, mean wind and "
    "highest gust, from Météo-France's daily climatological data (Licence Ouverte 2.0), the complement of `GET /v1/climate/normals` (same "
    "stations: the nearest that still measures within `max_distance_km`, then the next two nearest when it has no daily data). `days` "
    "gives the most recent days (yesterday is published from 11:30 UTC; before that the last day is the day before). A measure that "
    "Météo-France marks doubtful is left out (`null`) and named in `doubtful`. `normals_month` is the mean of the whole month at the "
    "station, not the normal of a day. Read through a vigie-meteo gateway (`VIGIE_METEO_GATEWAY_URL`): without it `status` is "
    "`not_configured`. ADR 0034."
)


@app.get(
    "/v1/climate/recent",
    response_model=ClimateRecentResponse,
    tags=["History"],
    description=CLIMATE_RECENT_DESCRIPTION,
)
async def get_climate_recent(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
    days: int = Query(default=3, ge=1, le=14, description="How many of the most recent days to give"),
    max_distance_km: float = Query(
        default=DEFAULT_MAX_DISTANCE_KM, gt=0.0, le=300.0, description="Farthest station accepted (km)"
    ),
) -> ClimateRecentResponse:
    """The last days measured at the nearest Météo-France station that has them."""
    result = await query_climate_recent(
        aggregator.meteofrance_station_daily, lat=lat, lon=lon, days=days, max_distance_km=max_distance_km
    )
    response.headers["Cache-Control"] = "public, max-age=3600" if result.status == "available" else "public, max-age=300"
    return result


FOREST_FIRE_DESCRIPTION = (
    "The forest fire danger of the department of a position, from Météo-France's \"Météo des forêts\" (Licence Ouverte 2.0): four levels "
    "(1 low, 2 moderate, 3 high, 4 very high) for the two days after the publication (`day1`, `day2`). Metropolitan France and Corsica only. "
    "The flux is seasonal, June to September: out of season `status` is `out_of_season` and no level is given. A danger for the whole "
    "department, not a warning (see `nearby_hazards` of `GET /v1/point`) and not a fire detected (`fires_nearby`). Read through a "
    "vigie-meteo gateway (`VIGIE_METEO_GATEWAY_URL`): without it `status` is `not_configured`. ADR 0035."
)


@app.get(
    "/v1/forest-fire",
    response_model=ForestFireResponse,
    tags=["Weather"],
    description=FOREST_FIRE_DESCRIPTION,
)
async def get_forest_fire(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
) -> ForestFireResponse:
    """The forest fire danger of the department of a position."""
    result = await query_forest_fire(aggregator.meteofrance_forests, lat=lat, lon=lon)
    response.headers["Cache-Control"] = "public, max-age=600" if result.status in ("available", "out_of_season") else "public, max-age=60"
    return result


SNOW_DEPTH_DESCRIPTION = (
    "The snow on the ground from the base to the top of a ski area or a mountain place, in the 35 French massifs of the avalanche bulletins "
    "(Alps, Corsica, Pyrenees): the depths of Météo-France's snow model for the massif of the position, on flat ground, at the top, at every "
    "level of the model between (every 300 m) and at the base (`levels`, from the top down; a top or a base between two levels is interpolated "
    "by Vigie and says so), and the newest measure of the nearest snow station of Météo-France's network (`station`, within 15 km, measured in "
    "the last 36 hours, between the base and the top). With `by_aspect=true`, also the model's depths of the same day on slopes of 20 and 40 "
    "degrees facing each of the eight aspects. The model is the day before its publication (`model_date`). Two open files of "
    "Météo-France on data.gouv.fr, Licence Ouverte 2.0, no key. ADR 0053."
)


@app.get(
    "/v1/snow/depth",
    response_model=SnowDepthResponse,
    tags=["Weather"],
    description=SNOW_DEPTH_DESCRIPTION,
)
async def get_snow_depth(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
    base_m: int = Query(..., ge=0, le=4800, description="Altitude of the base (m)"),
    top_m: int = Query(..., ge=0, le=4800, description="Altitude of the top (m), above the base"),
    by_aspect: bool = Query(False, description="Also give the depths on slopes, by aspect (`by_aspect`)"),
) -> SnowDepthResponse:
    """The snow on the ground from the base to the top of a place."""
    if top_m <= base_m:
        raise HTTPException(status_code=422, detail="top_m must be above base_m")
    result = await query_snow_depth(
        aggregator.meteofrance_snow_model, aggregator.meteofrance_nivo, lat=lat, lon=lon, base_m=base_m, top_m=top_m,
        posts=aggregator.meteofrance_snow_posts, by_aspect=by_aspect
    )
    response.headers["Cache-Control"] = "public, max-age=1800" if result.status == "available" else "public, max-age=300"
    return result


POLLEN_INDEX_DESCRIPTION = (
    "The pollen index of the commune of a position in metropolitan France and Corsica, as the regional air quality associations (AASQA) publish "
    "it and Atmo France gathers it: a level from 1 (very low) to 6 (extremely high) for each of six taxa (alder, birch, olive, grass, mugwort, "
    "ragweed) with its modelled concentration, and their maximum, for today, tomorrow and, when the association gives it, the day after. The "
    "commune is the one whose centre is nearest the position, in its department (`commune.distance_km`). Elsewhere `outside_coverage`: the "
    "European pollens of CAMS are in `GET /v1/pollens`. Atmo Data's open WFS, ODbL, no key. Informative only. ADR 0058."
)


@app.get(
    "/v1/pollen-index",
    response_model=PollenIndexResponse,
    tags=["Weather"],
    description=POLLEN_INDEX_DESCRIPTION,
)
async def get_pollen_index(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
) -> PollenIndexResponse:
    """The pollen index of the commune of a position (Atmo France / AASQA)."""
    result = await query_pollen_index(aggregator.atmo_pollen, lat=lat, lon=lon)
    fresh = result.status == "available" and not result.stale  # a stale answer is asked again sooner
    response.headers["Cache-Control"] = "public, max-age=1800" if fresh else "public, max-age=300"
    return result


SOIL_MOISTURE_DESCRIPTION = (
    "The moisture of the soil at a position in metropolitan France (Corsica included), from Météo-France's SIM2 chain on its 8 km grid, for the "
    "cell nearest the position: the soil wetness index of the root zone (`swi`, 1 at field capacity, 0 at the wilting point) and the "
    "standardized soil wetness index over 10 days (`sswi_10d`, the last 10 days among the same days of 1991-2020: -1.28 is as dry as one year in "
    "ten), with Météo-France's class of it (`sswi_class`), for the day before the publication and the 60 days before (`series`). An open file of "
    "Météo-France on data.gouv.fr, Licence Ouverte 2.0, no key. ADR 0058."
)


@app.get(
    "/v1/soil-moisture",
    response_model=SoilMoistureResponse,
    tags=["Weather"],
    description=SOIL_MOISTURE_DESCRIPTION,
)
async def get_soil_moisture(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
) -> SoilMoistureResponse:
    """The moisture of the soil at a position (Météo-France SIM2)."""
    result = await query_soil_moisture(aggregator.meteofrance_sim, lat=lat, lon=lon)
    response.headers["Cache-Control"] = "public, max-age=3600" if result.status == "available" else "public, max-age=300"
    return result


SARGASSUM_GASES_DESCRIPTION = (
    "The gases given off by the sargassum stranded on the shore of Martinique, as Madininair (the approved air quality association of "
    "Martinique) publishes them every day at noon there: for each site of its sargassum network, the mean hydrogen sulphide (H2S) and ammonia "
    "(NH3) of the 24 hours, in ppm, with Madininair's level (very low, low, medium, high, very high) and the share of the time the sensor "
    "worked. The sites are sorted by the distance from the position to the centre of their commune (Madininair gives no position for the "
    "sites). Elsewhere than in Martinique `outside_coverage`: Guadeloupe and French Guiana have no open feed of the kind. A measure at the "
    "site, not a forecast of strandings. Madininair's public API, Licence Ouverte 2.0, no key. ADR 0060."
)


@app.get(
    "/v1/sargassum/gases",
    response_model=SargassumGasesResponse,
    tags=["Weather"],
    description=SARGASSUM_GASES_DESCRIPTION,
)
async def get_sargassum_gases(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
) -> SargassumGasesResponse:
    """The daily bulletin of the sargassum gases of Martinique (Madininair)."""
    result = await query_sargassum_gases(aggregator.madininair_sargassum, lat=lat, lon=lon)
    fresh = result.status == "available" and not result.stale  # a stale answer is asked again sooner
    response.headers["Cache-Control"] = "public, max-age=1800" if fresh else "public, max-age=300"
    return result


PLACE_RISKS_DESCRIPTION = (
    "What the State knows of the risks of a place in France (metropolitan France and the overseas departments), from Géorisques (BRGM for "
    "the State, API v1, no key): the 12 natural and 6 technological risks of its report, each with its status for the commune and, where a map "
    "gives it, at the position (`at_place`, Géorisques' « à l'adresse »), the seismic zone and the radon class of the commune, the exposure of "
    "the ground to the clays, and the classified installations within 5 km with their Seveso sites. References of the place, not warnings. "
    "No street address is given. Read once a week per place. Licence Ouverte 2.0. ADR 0057. "
    "Géorisques is given the position rounded to 0.01° (about 1 km), never the position of a person, unless `precision=address` asks "
    "for 0.0001° (about 10 m); `precision` in the answer says which (ADR 0102). Where the node of 0.01° is at sea (a town of the coast), "
    "the eight nodes around it are asked in a fixed order, up to the first that has a report; `queried` names the point Géorisques was "
    "asked. The classified installations are those within 5 km of that point; the distance to the nearest Seveso site is worked out at "
    "the position asked."
)


@app.get(
    "/v1/risks/place",
    response_model=PlaceRisksResponse,
    tags=["Natural Hazards"],
    description=PLACE_RISKS_DESCRIPTION,
)
async def get_place_risks(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
    precision: PlaceRisksPrecision = Query(
        "km",
        description="What Géorisques is given: `km` (default) the position rounded to 0.01°, about 1 km; `address` to 0.0001°, "
        "about 10 m, for the status « à l'adresse » (`at_place`) of a street. ADR 0102.",
    ),
) -> PlaceRisksResponse:
    """The known risks of a place in France."""
    result = await query_place_risks(aggregator.georisques, lat=lat, lon=lon, precision=precision)
    response.headers["Cache-Control"] = "public, max-age=86400" if result.status != "unavailable" else "public, max-age=300"
    return result


NUCLEAR_NOTICES_DESCRIPTION = (
    "The notices of incidents in the French nuclear installations, as the ASNR (Autorité de sûreté nucléaire et de radioprotection) publishes "
    "them in its RSS feed (Licence Ouverte 2.0), newest first: its title, its text, its date of publication and its link, **as given**, in French "
    "(`title`, `description`, `published_utc`, `url`). The feed has no category and no position: the `site` a notice names (its name, its position "
    "and, with `lat` and `lon`, its distance) and the `ines_level` its text states (« au niveau 1 de l'échelle INES ») are **worked out by Vigie "
    "from the words** and listed in `derived`. A notice that names no known site, or two, has `site: null` and is still listed; a text that "
    "states no level (an event « non classé », « hors échelle ») has `ines_level: null`, never 0 (0 is a level the text states). "
    "The positions of the sites come from EDF's open data and from Wikidata, one point per site, not its fence. "
    f"With `lat` and `lon`, only the notices whose site lies within `radius_km` (default {DEFAULT_RADIUS_KM:g}, at most {MAX_RADIUS_KM:g}) are kept, "
    "and `unplaced` counts those of the period that name no site and cannot be placed. `days` keeps the notices published in the last days. "
    "**This is not a hazard, not a vigilance, and it never raises an alert**: an incident notice at INES level 0 or 1 is not a danger to "
    "the public, and in case of a real accident the public is told by the prefecture and by FR-Alert. It is in none of the hazards, the "
    "frame or the Home Assistant integration. The feed is asked at most every 10 minutes, only when a client asks. ADR 0079."
)


@app.get(
    "/v1/nuclear/notices",
    response_model=NuclearNotices,
    tags=["Natural Hazards"],
    description=NUCLEAR_NOTICES_DESCRIPTION,
    responses={422: {"description": "`lat` without `lon` (or the reverse), `radius_km` without a position, or a value out of range."}},
)
async def get_nuclear_notices(
    response: Response,
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="WGS84 latitude; asks for the notices near a position (with `lon`)"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="WGS84 longitude (with `lat`)"),
    radius_km: Optional[float] = Query(
        default=None, gt=0.0, le=MAX_RADIUS_KM, description=f"Radius around the position, in km (default {DEFAULT_RADIUS_KM:g}, at most {MAX_RADIUS_KM:g})"
    ),
    days: Optional[int] = Query(default=None, ge=1, le=MAX_DAYS, description="Only the notices published in the last days"),
) -> NuclearNotices:
    """The ASNR's notices of incidents in the French nuclear installations, with the site they name and the INES level they state."""
    if (lat is None) != (lon is None):
        raise HTTPException(status_code=422, detail="`lat` and `lon` go together")
    if radius_km is not None and lat is None:
        raise HTTPException(status_code=422, detail="`radius_km` needs a position (`lat` and `lon`)")
    result = await query_notices(aggregator.asnr_nuclear, lat=lat, lon=lon, radius_km=radius_km, days=days)
    response.headers["Cache-Control"] = "public, max-age=600" if result.status != "unavailable" else "public, max-age=60"
    return result


WATER_LEVELS_DESCRIPTION = (
    "The rivers and the groundwater near a place in France, from Hub'Eau (OFB, BRGM; no key): up to 4 river stations within 20 km with their "
    "newest height and flow and the trend of the last hours, the nearest one that measures a flow with its last 48 hours and the mean flow of "
    "the month over its years (`main`), and the nearest groundwater well that measured in the last 60 days with where its level stands in the "
    "season (`groundwater.season_class`, against the same 30 days of the other years). Raw readings; the flood warnings are Vigicrues' "
    "(/v1/vigilances). Licence Ouverte. ADR 0057."
)


@app.get(
    "/v1/water/levels",
    response_model=WaterLevelsResponse,
    tags=["Natural Hazards"],
    description=WATER_LEVELS_DESCRIPTION,
)
async def get_water_levels(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
) -> WaterLevelsResponse:
    """The rivers and the groundwater near a place in France."""
    result = await query_water_levels(aggregator.hubeau_hydrometry, aggregator.hubeau_piezometry, lat=lat, lon=lon)
    response.headers["Cache-Control"] = "public, max-age=600" if result.status == "available" else "public, max-age=300"
    return result


CELL_DESCRIPTION = (
    "Width in degrees of the grid cell `lat`, `lon` is the node of, for a client that sends the node of its cell instead of its "
    "position (the site sends the node of the 0.05° weather grid and keeps the visitor's position in the browser). `lat` and `lon` "
    "must then be a node of that grid, a multiple of `cell` (422 otherwise: never a raw position). `cell` is `0.01` or `0.05`, the grids the "
    "API serves (422 for any other width; a rounding error such as `0.05000000000000001` is the same width). See ADR 0092."
)


def check_cell_node(lat: Optional[float], lon: Optional[float], cell: Optional[float]) -> Optional[float]:
    """With ``cell`` a client says that ``lat``, ``lon`` is the node of its grid cell (ADR 0092): a raw position sent with it is
    refused with 422 before anything reads it, as ``forecast_grid`` does (ADR 0098), and the error does not repeat it. ``cell`` is one of
    the grids the API serves (``NODE_CELLS_DEG``): with a tiny one any position would be a node (amendment of 2026-12-20). It is
    taken within a rounding error (``served_node_cell``), and the width returned is the API's own, for the route to pass on."""
    if cell is None:
        return None
    served_cell = served_node_cell(cell)
    if served_cell is None:
        served = " or ".join(f"{step:g}" for step in NODE_CELLS_DEG)
        raise HTTPException(status_code=422, detail=f"cell must be {served}, the grids the API serves (ADR 0092)")
    cell = served_cell
    if lat is None or lon is None:
        return cell
    if not is_grid_node(lat, lon, cell):
        raise HTTPException(
            status_code=422,
            detail=f"With cell={cell:g}, lat and lon must be a node of the {cell:g}° grid (multiples of {cell:g}), never a raw position (ADR 0092)",
        )
    return cell

FORECAST_GRID_DESCRIPTION = (
    "Explicit forecast grid step in degrees (`0.01` or `0.05`) for a client that sends a grid node instead of a raw position "
    "(ADR 0092, ADR 0098). `0.01` (about 1 km, for watched places) is accepted in metropolitan France and Corsica, and up to "
    "about 5 km beyond their borders (the border this API holds is a simplified one: a client that wants the country alone "
    "checks it itself); the vigie-meteo gateway is then asked at the node, for Météo-France's AROME France HD (~1.5 km) where "
    "it reaches, without Météo-France portal quota. `0.05` (about 5 km) is accepted everywhere. `lat` and `lon` must already "
    "lie on a node of that grid (422 otherwise). Without this parameter, nothing changes (`0.05°` forecast grid everywhere). "
    "What a `0.01°` node gets of its own: the temperature, the wind, the gusts and the rain, as far as AROME France HD "
    "reaches, about two days; the days after it are ARPEGE's (about 11 km), and the pressure, the cloud cover and the weather "
    "code come from a coarser model at any time (AROME 2.5 km or ARPEGE). The weather is not always the node's: past an "
    "hourly ceiling of new `0.01°` nodes it is the forecast of the `0.05°` cell, and when the gateway gives no answer it is "
    "Open-Meteo's for that cell (`weather_provider` tells), in both cases without an error. `forecast_grid_deg` of the "
    "answer tells the grid that was served."
)


@app.get("/v1/point", response_model=PointResponse, tags=["Embedded & GPS"])
async def get_point_weather_and_hazards(
    lat: float = Query(..., ge=-90.0, le=90.0, description="Exact GPS latitude (WGS84)"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="Exact GPS longitude (WGS84)"),
    marine: bool = Query(default=False, description="Include marine weather (waves, swell, currents)"),
    radius_km: float = Query(default=500.0, gt=0.0, le=5000.0, description="Hazard search radius (km)"),
    sog_knots: Optional[float] = Query(default=None, ge=0.0, description="Speed over ground of the vessel or vehicle (knots)"),
    cog_deg: Optional[float] = Query(default=None, ge=0.0, lt=360.0, description="Course over ground (degrees)"),
    device_type: DeviceType = Query(
        default=DeviceType.TAB5,
        description="Display or client profile (tab5, waveshare-7b, marine, web, generic)",
    ),
    max_hazards: Optional[int] = Query(default=None, ge=1, le=100, description="Maximum number of hazards returned"),
    compact: bool = Query(default=True, description="Compact profile (under 16 KiB)"),
    fire_radius_km: float = Query(
        default=NEARBY_RADIUS_DEFAULT_KM,
        gt=0.0,
        le=NEARBY_RADIUS_MAX_KM,
        description="Radius (km) of the `fires_nearby` summary of active fires (NASA FIRMS; null when the instance turned the source off)",
    ),
    elevation: Optional[float] = Query(
        default=None,
        ge=MIN_ELEVATION_M,
        le=MAX_ELEVATION_M,
        description="Altitude (m) the weather is computed for, snapped to 50 m (the top of a ski area, a mountain hut): the "
        "current conditions, the days and the hours of the place at that height. Without it, the weather of the forecast cell "
        "(about 5 km) at the cell's own altitude, which in the mountains can be hundreds of metres from the point's. The other "
        "blocks (rain of the next hour, short term, probabilities, air, hazards) stay those of the place.",
    ),
    cell: Optional[float] = Query(
        default=None,
        description=CELL_DESCRIPTION + " When the node is outside VigiEau's territories and its cell reaches into one, or "
        "is in no zone in a cell of the coast, `drought` is VigiEau's in that part of the cell (within 0.03° for a `cell` of 0.01), with `drought.cell_part`.",
    ),
    forecast_grid: Optional[float] = Query(
        default=None,
        allow_inf_nan=False,
        description=FORECAST_GRID_DESCRIPTION,
    ),
) -> PointResponse:
    """Weather at one position (15-minute rain, marine, river discharge, air, space weather), nearby hazards and the fires detected nearby."""
    cell = check_cell_node(lat, lon, cell)
    try:
        aggregator.validate_forecast_grid(lat, lon, forecast_grid)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    visitor_cells.note(lat, lon)
    return await aggregator.build_point_response(
        lat=lat,
        lon=lon,
        marine=marine,
        radius_km=radius_km,
        sog_knots=sog_knots,
        cog_deg=cog_deg,
        device_type=device_type,
        max_hazards=max_hazards,
        compact=compact,
        fire_radius_km=fire_radius_km,
        elevation_m=None if elevation is None else snap_elevation_m(elevation),
        cell=cell,
        forecast_grid=forecast_grid,
        _forecast_grid_checked=True,
    )


def _parse_places(values: list[str], maximum: int = POINTS_MAX) -> list[tuple[float, float]]:
    """The ``at=lat,lon`` values of ``/v1/points``, ``/v1/rain/soon`` and ``/v1/gusts-hail/soon``, checked: 1 to ``maximum`` WGS84 positions."""
    if not 1 <= len(values) <= maximum:
        raise HTTPException(status_code=422, detail=f"Pass between 1 and {maximum} places (at=lat,lon), not {len(values)}")
    places: list[tuple[float, float]] = []
    for index, value in enumerate(values, start=1):
        parts = value.split(",")
        try:
            lat, lon = (float(part) for part in parts) if len(parts) == 2 else (math.nan, math.nan)
        except ValueError:
            lat, lon = math.nan, math.nan
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            # The value is not repeated: it may be a position (ADR 0092, amended on 2026-12-20).
            raise HTTPException(status_code=422, detail=f"Place {index} (at=) is not a WGS84 position lat,lon")
        places.append((lat, lon))
    return places


def _parse_places_at_heights(values: list[str]) -> tuple[list[tuple[float, float]], list[Optional[int]]]:
    """The ``at=`` values of ``/v1/points``: ``lat,lon``, or ``lat,lon,elevation`` for the weather at a height (the top and the
    foot of a ski area in one request), checked as ``/v1/point`` checks ``elevation`` and snapped to its grid of heights. The
    positions, and for each its altitude (``None``: the forecast cell's own, as before)."""
    heights: list[Optional[int]] = []
    plain: list[str] = []
    for index, value in enumerate(values, start=1):
        parts = value.split(",")
        height: Optional[int] = None
        if len(parts) == 3:
            try:
                metres = float(parts[2])
            except ValueError:
                metres = math.nan
            if not MIN_ELEVATION_M <= metres <= MAX_ELEVATION_M:
                # The value is not repeated (ADR 0092): it may be a position.
                raise HTTPException(
                    status_code=422,
                    detail=f"Place {index} (at=): its altitude is not a number of metres from {MIN_ELEVATION_M} to {MAX_ELEVATION_M}",
                )
            height = snap_elevation_m(metres)
            value = ",".join(parts[:2])
        plain.append(value)
        heights.append(height)
    return _parse_places(plain), heights


@app.get("/v1/points", response_model=PointsResponse, tags=["Embedded & GPS"])
async def get_points_weather(
    at: list[str] = Query(
        ...,
        description=f"A place, as `lat,lon` in WGS84 decimal degrees, or `lat,lon,elevation` for its weather at that altitude in "
        f"metres ({MIN_ELEVATION_M} to {MAX_ELEVATION_M}, snapped to 50 m as `elevation` of `/v1/point`: the top and the foot of a "
        f"ski area in one request); repeat the parameter for each place (1 to {POINTS_MAX})",
    ),
    hours: int = Query(default=POINTS_HOURS_DEFAULT, ge=1, le=72, description="Hours of forecast returned for each place, from the current one"),
    days: int = Query(default=POINTS_DAYS_DEFAULT, ge=1, le=14, description="Days of forecast returned for each place, from today"),
    medium_range: bool = Query(
        default=False,
        description="Include 3-hour forecast steps from +72 h to day 7 (+168 h) when available",
    ),
) -> PointsResponse:
    """The weather of several places in one request, for the weather icons of a map (ADR 0047): for each place, the current
    conditions, the rain of the next hour, the hours and the days of `/v1/point` (`compact=false`), read from the same sources and
    caches, so each place agrees with `/v1/point` there. No hazards, marine, air or fires: ask `/v1/point` for the place opened. A
    place whose weather could not be read has `current` null and empty lists. A place asked at an altitude (`at=lat,lon,elevation`)
    has the weather of `/v1/point?elevation=` there, its `elevation_m`, the `cloud_low_pct` of its hours and its `temp_hourly`; a
    place asked without one reads as it always did."""
    places, heights = _parse_places_at_heights(at)
    visitor_cells.note_all(places)
    # How many of these cells the towns summary (GET /v1/towns/weather) holds: a count by reason, no place kept (ADR 0089). A
    # place at an altitude is never one the summary, read at the altitude of its cell, could give: counted apart from it, once a
    # cell and an altitude.
    in_summary, not_in_summary = aggregator.towns_weather.cells_in_summary(
        [place for place, height in zip(places, heights, strict=True) if height is None]
    )
    grid_deg = aggregator.towns_weather.grid_deg
    at_heights = {
        (snap_to_grid(lat, lon, grid_deg), height) for (lat, lon), height in zip(places, heights, strict=True) if height is not None
    }
    record_points_cells(in_summary, not_in_summary + len(at_heights))
    return await aggregator.build_points_response(
        places, hours=hours, days=days, medium_range=medium_range, elevations=heights if any(h is not None for h in heights) else None
    )


@app.get("/v1/rain/soon", response_model=RainSoonResponse, tags=["Weather"])
async def get_rain_soon(
    response: Response,
    at: list[str] = Query(
        ...,
        description=f"A place, as `lat,lon` in WGS84 decimal degrees; repeat the parameter for each place (1 to {RAIN_SOON_MAX})",
    ),
) -> RainSoonResponse:
    """When the rain of the next minutes starts and stops at several places, for alerts such as "rain in 12 minutes" (ADR 0063):
    the 5-minute steps of Météo-France PIAF (metropolitan France and Corsica, 60 minutes) or of Météo-France's radar extended by
    Vigie (Martinique and Guadeloupe, 30 minutes), read from the same sources and caches as `rain_nowcast` of `/v1/point`, and
    when the rain starts and ends in them. Whether it rains now is measured on the latest image of Météo-France's radar when it
    can be read (ADR 0082). A place elsewhere is `outside`; a covered place whose rain cannot be read now is `unknown`, never
    dry. A forecast, not an official warning. **Not for safety.**"""
    response.headers["Cache-Control"] = "no-store"
    return await rain_soon.build_rain_soon(
        _parse_places(at, RAIN_SOON_MAX),
        clock.wall(),
        aggregator.meteo_gateway,
        aggregator.radar_half_hour,
        aggregator.meteofrance_radar,
    )


@app.get("/v1/gusts-hail/soon", response_model=GustHailSoonResponse, tags=["Weather"])
async def get_gust_hail_soon(
    response: Response,
    at: list[str] = Query(
        ...,
        description=f"A place, as `lat,lon` in WGS84 decimal degrees; repeat the parameter for each place (1 to {GUST_HAIL_SOON_MAX})",
    ),
) -> GustHailSoonResponse:
    """The strong gusts, hail and optional 15-minute precipitation (`rain_mm`, mean of the 4 x 3 km block) of the next hours at several
    places, for alerts such as "gusts of 85 km/h around 15:30" (ADR 0075): the 15-minute steps of Météo-France's AROME-PI model
    (metropolitan France and Corsica, up to 6 hours), read from the same gateway and cache as `short_term` of `/v1/point`, with the
    strongest gust, the hail level (Météo-France's thresholds) and when they come. No threshold of its own on the gusts: a client compares
    the steps with its own. A place elsewhere is `outside`; a covered place that cannot be read now is `unknown`, never calm. A model
    forecast, not an official warning. **Not for safety.**"""
    response.headers["Cache-Control"] = "no-store"
    return await gust_hail_soon.build_gust_hail_soon(
        _parse_places(at, GUST_HAIL_SOON_MAX), clock.wall(), aggregator.meteofrance_shortterm
    )


# The hazards are read by the scheduler every 90 s: a minute in a cache, then two more minutes served while it is asked again.
HAZARDS_CACHE = "public, max-age=60, stale-while-revalidate=120"


def ready_response(request: Request, body: bytes, etag: str, cache_control: Optional[str] = None) -> Response:
    """An answer already serialized, with its entity tag; a 304 with no body when ``If-None-Match`` names that tag."""
    headers = {"ETag": etag}
    if cache_control is not None:
        headers["Cache-Control"] = cache_control
    if etag_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


NOT_MODIFIED = {304: {"description": "Not modified: the answer the client holds (its `ETag`) is the current one"}}


@app.get("/v1/snapshot", response_model=SnapshotResponse, tags=["Embedded & GPS"], responses=NOT_MODIFIED)
async def get_snapshot(
    request: Request,
    device_type: DeviceType = Query(
        default=DeviceType.WAVESHARE_7B,
        description="Target display profile (waveshare-7b, tab5, marine, web, generic)",
    ),
    max_hazards: Optional[int] = Query(
        default=None, ge=1, le=50, description="Maximum number of hazards in the snapshot"
    ),
    compact: bool = Query(default=True, description="Compact profile: keep the payload under 16 KiB (5 days per zone, credits included)"),
) -> Response:
    """Return the full multi-zone snapshot plus the de-duplicated world hazards (compact: under 16 KiB).

    Served already serialized while nothing it was made from changed (at most 90 s, its `server_utc` is the time it was made),
    with an `ETag`: an `If-None-Match` that names it gets a 304."""
    body, etag = await aggregator.snapshot_answer(device_type=device_type, max_hazards=max_hazards, compact=compact)
    return ready_response(request, body, etag, HAZARDS_CACHE)


@app.get(
    "/v1/embedded/frame",
    response_class=PlainTextResponse,
    tags=["Embedded & GPS"],
    responses={
        404: {"description": "`spot` is not a surf spot of `GET /v1/surf/spots`."},
        422: {"description": "`wind_min_kn` and `wind_max_kn` do not make a range (0 < min < max)."},
    },
)
async def get_embedded_frame(
    device_type: DeviceType = Query(
        default=DeviceType.WAVESHARE_7B,
        description="Target hardware profile (waveshare-7b, tab5, marine)",
    ),
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Optional GPS latitude"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Optional GPS longitude"),
    marine: bool = Query(default=False, description="Include waves and sea state in the GPS zone"),
    max_hazards: int = Query(default=12, ge=1, le=30, description="Maximum number of HAZ lines"),
    spot: Optional[str] = Query(
        default=None,
        description="A surf spot id (GET /v1/surf/spots): adds the SEA, ACT and CRIT lines, the activities of that spot (surf, kite, boat, shore fishing)",
    ),
    wind_min_kn: float = Query(default=activities.DEFAULT_WIND_MIN_KN, gt=0, le=activities.MAX_WIND_KN, description="Kite: the lightest wind wanted (knots); with `spot`"),
    wind_max_kn: float = Query(default=activities.DEFAULT_WIND_MAX_KN, gt=0, le=activities.MAX_WIND_KN, description="Kite: the strongest wind wanted (knots); with `spot`"),
) -> PlainTextResponse:
    """Return the compact text frame (HEAD, ZONE, RAIN5M, DAY, HAZ, then SEA, ACT, CRIT with `spot`, END with CRC32); see docs/embedded-frame.md."""
    if wind_min_kn >= wind_max_kn:
        raise HTTPException(status_code=422, detail="wind_min_kn has to be lower than wind_max_kn")
    try:
        frame_str = await aggregator.build_embedded_frame(
            device_type=device_type,
            lat=lat,
            lon=lon,
            marine=marine,
            max_hazards=max_hazards,
            spot_id=spot,
            wind_min_kn=wind_min_kn,
            wind_max_kn=wind_max_kn,
        )
    except surf.UnknownSpot:
        raise HTTPException(status_code=404, detail=f"no surf spot {spot!r}") from None
    return PlainTextResponse(content=frame_str, media_type="text/plain; charset=utf-8")


@app.get(
    "/v1/earthquakes",
    response_model=EarthquakesResponse,
    tags=["Embedded & GPS"],
    description=(
        "The earthquakes the seismic sources reported (USGS and EMSC, one event when both report it) within `radius_km` of a "
        "position over the last `hours` hours, the strongest first. The feeds keep a short window (USGS the last day, EMSC its "
        "last 40 events) and list nothing below magnitude 4.5 (`feeds_min_magnitude`), except around the Mediterranean where a second "
        "EMSC request lists the last day from magnitude 3 (`emsc_regional` in `sources`, ADR 0076; ask `min_magnitude=3` to see them); "
        "an earthquake they no longer list comes "
        "from the history the instance kept (`listed_now` false), so an instance started recently knows less. `sources` says "
        "whether each source answered and since when it has been read without a gap. No weather provider is asked: this route "
        "costs no call per client. A magnitude is not an official warning."
    ),
)
async def get_earthquakes(
    lat: float = Query(..., ge=-90.0, le=90.0, description="Latitude of the position (WGS84)"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="Longitude of the position (WGS84)"),
    radius_km: float = Query(
        default=quakes.DEFAULT_RADIUS_KM, gt=0.0, le=quakes.MAX_RADIUS_KM, description="Radius around the position (km)"
    ),
    min_magnitude: float = Query(
        default=quakes.FEEDS_MIN_MAGNITUDE, ge=0.0, le=10.0, description="Keep the earthquakes of at least this magnitude"
    ),
    hours: float = Query(
        default=quakes.DEFAULT_HOURS, gt=0.0, le=quakes.MAX_HOURS, description="Earthquakes of the last `hours` hours"
    ),
    limit: int = Query(default=quakes.DEFAULT_LIMIT, ge=1, le=quakes.MAX_LIMIT, description="Most earthquakes returned"),
) -> EarthquakesResponse:
    """The earthquakes near a position, strongest first."""
    query = EarthquakesQuery(lat=round(lat, 4), lon=round(lon, 4), radius_km=radius_km, min_magnitude=min_magnitude, hours=hours)
    return await aggregator.earthquakes_near(query, limit)


TIDES_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"description": "No cell of the tide model within 30 km of the point (inland, or a coast the model does not resolve)."},
    422: {"description": "A parameter is not valid, or the window is outside the years the tide can be computed for."},
}
TIDES_CACHE = "public, max-age=300"
TIDE_INTERVALS = (10, 15, 30, 60)
# What `GET /v1/tides` answers when `prediction` is not given (ADR 0073).
TIDE_PREDICTION_DEFAULT = "model"


@app.get(
    "/v1/tides",
    response_model=TidesResponse,
    tags=["Sea"],
    responses=TIDES_ERRORS,
    description=(
        "The tide at a coastal point, **computed by Vigie** from the FES2022b ocean tide model (interpolated between the nearest ocean cells), or from the harmonic constants of the REFMAR station where one covers the point (ADR 0015, ADR 0105): the "
        "heights every `interval_minutes`, the high and low waters with the range of each tide, the tide now (height, rising or falling, "
        "next high and low water) and an **estimated** French coefficient (ours, unofficial: the official one is SHOM's). Heights are "
        "relative to the model's mean sea level, not to a chart datum. With `correct=true` it is **corrected** with the gap that the nearest "
        "REFMAR tide gauge (SHOM, Licence Ouverte 2.0) within 50 km measured in the last hour, fading over 12 hours: `correction` says "
        "whether it was applied, from which gauge and measure, and why not otherwise (ADR 0017). **Not for navigation**: the measure of "
        "2026-10 found the model within a quarter of an hour on the open coasts of France, and up to two hours early inside harbours and "
        "bays of the United States (`limits`, docs/measurements/tides-2026-10.md). With `prediction=official` the tide is, where a national "
        "service publishes one, its **official prediction** as it published it (ADR 0073): Kartverket for a point of the Norwegian coast, "
        "NOAA CO-OPS at its harmonic station within 10 km; `prediction` says which, or why the model answers."
    ),
)
async def get_tides(
    response: Response,
    lat: float = Query(..., ge=-90.0, le=90.0, description="Latitude of the point (WGS84)"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="Longitude of the point (WGS84)"),
    days: float = Query(default=2.0, gt=0.0, le=7.0, description="Length of the window (days, at most 7)"),
    start: Optional[str] = Query(
        default=None,
        description="Start of the window, ISO 8601 (`2026-10-29` or `2026-10-29T06:00`; UTC unless an offset is given); default: now, "
        "rounded down to the hour",
    ),
    interval_minutes: int = Query(default=30, description="Step of `heights` (minutes): 10, 15, 30 or 60"),
    correct: Optional[bool] = Query(
        default=None,
        description="`true`: correct the model with the nearest REFMAR tide gauge when it measured in the last hour (ADR 0017); `false`: the "
        "model alone. Without it the instance decides (the model alone, unless it sets `VIGIE_TIDE_CORRECTION=on`). `correction` says what was done.",
    ),
    prediction: Literal["official", "model"] = Query(
        default=TIDE_PREDICTION_DEFAULT,
        description="`official`: the official prediction of a national service where one covers the point (Kartverket in Norway, NOAA "
        "CO-OPS within 10 km of its harmonic stations), else the model; `model`: the model everywhere (ADR 0073). `prediction` in "
        "the answer says which answered, and why",
    ),
) -> TidesResponse:
    """The tide at a coastal point."""
    if interval_minutes not in TIDE_INTERVALS:
        raise HTTPException(status_code=422, detail="interval_minutes must be 10, 15, 30 or 60")
    now = clock.wall()
    try:
        start_unix = _tide_start(start, now)
        correction = (
            await tide_correction.resolve(aggregator.refmar, round(lat, 4), round(lon, 4), now) if (tide_correction.on_by_default() if correct is None else correct) else tide_correction.NOT_ASKED
        )
        official = (
            await official_tides.resolve(aggregator.kartverket_tides, aggregator.coops_tides, round(lat, 4), round(lon, 4))
            if prediction == "official"
            else None
        )
        answer = await clock.run_blocking(
            tides.tides_at, round(lat, 4), round(lon, 4), start_unix, days, interval_minutes, now, correction, official
        )
    except tides.NoTideHere as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    response.headers["Cache-Control"] = TIDES_CACHE
    return answer


def _tide_start(text: Optional[str], now: float) -> int:
    """The start of a tide window in UTC epoch seconds, to the minute; now rounded down to the hour when none is given."""
    if text is None:
        return int(now // 3600 * 3600)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("start must be an ISO 8601 date or date and time") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp() // 60 * 60)


@app.get(
    "/v1/tides/coast",
    response_model=CoastalTides,
    tags=["Sea"],
    responses=TIDES_ERRORS,
    description=(
        "The tide **now** along the coasts of a box, for a map: the model cells next to the coast (FES2022b, 1/30 degree), thinned to at most "
        "`limit` (`metadata.spacing_deg`), each with its height, whether the tide rises or falls, and the next high and low water. "
        "Computed by Vigie, same model and limits as `GET /v1/tides`; the answer is the same for five minutes. **Not for navigation.** "
        "`bbox` is `west,south,east,north` in degrees (a west greater than the east crosses the antimeridian)."
    ),
)
async def get_coastal_tides(
    response: Response,
    bbox: str = Query(..., description="`west,south,east,north` in degrees, e.g. `-6,43,3,51`"),
    limit: int = Query(default=300, ge=1, le=1000, description="Most points returned"),
) -> CoastalTides:
    """The tide now along the coasts of a box."""
    try:
        box = parse_bbox(bbox)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    answer = await clock.run_blocking(
        tides.coastal_tides, box.south, box.north, box.lon_ranges, box.asked, clock.wall(), limit
    )
    response.headers["Cache-Control"] = TIDES_CACHE
    return answer


TIDE_FIELD_CACHE = "public, max-age=3600"
TIDE_FIELD_GRID_IMMUTABLE_CACHE = "public, max-age=86400, immutable"


@app.get(
    "/v1/tides/field",
    response_model=TideFieldResponse,
    tags=["Sea"],
    description=(
        "Metadata and astronomical arguments (`phase_rad`, `omega_rad_s`, `factor`) for client-side evaluation of the "
        "bundled open-ocean FES2022b tide grid (0.25 degree, 8 dominant constituents, 80 S to 80 N; ADR 0104, ADR 0105). Fetch the "
        "binary constants from `GET /v1/tides/field/grid` (versioned with `?v=`). **Not for navigation.**"
    ),
)
async def get_tide_field(response: Response) -> TideFieldResponse:
    """Metadata and astronomical arguments for the open-ocean tide grid."""
    answer = await clock.run_blocking(tide_field.ocean_field().metadata, clock.wall())
    response.headers["Cache-Control"] = TIDE_FIELD_CACHE
    return answer


@app.get(
    "/v1/tides/field/grid",
    tags=["Sea"],
    response_class=Response,
    responses={
        200: {"content": {"application/octet-stream": {}}, "description": "Binary `vtid-1` harmonic tide grid"},
        422: {"description": "Invalid `bbox` or outside `-80..80` latitude coverage."},
    },
    description=(
        "Binary `vtid-1` slice of the open-ocean FES2022b harmonic constants for a `bbox` (`west,south,east,north`; "
        "a west greater than the east crosses the antimeridian). Header (32 bytes, little-endian): magic `VTID`, "
        "version `u16`, constituent count `u16`, width `u16`, height `u16`, `west/south/east/north/unit_m` (`f32`). "
        "Followed by `width * height` `u8` mask bytes (0 land/artefact, 1 open ocean, 2 coastal), one pad byte when "
        "odd so the `i16` array starts on an even offset, and `(constituents, 2, height, width)` `i16` real/imag "
        "constants in units of `unit_m` (north-to-south rows, west-to-east columns). **Not for navigation.**"
    ),
)
async def get_tide_field_grid(
    bbox: str = Query(default="-180,-80,180,80", description="`west,south,east,north` in degrees"),
    v: Optional[str] = Query(default=None, description="Grid version hash returned by `GET /v1/tides/field`"),
) -> Response:
    """Binary slice of the open-ocean harmonic tide grid."""
    try:
        box = parse_bbox(bbox)
        grid = await clock.run_blocking(
            tide_field.ocean_field().grid_binary, box.south, box.north, box.asked[0], box.asked[2]
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    cache = TIDE_FIELD_GRID_IMMUTABLE_CACHE if v == grid.version else TIDE_FIELD_CACHE
    headers = {
        "Cache-Control": cache,
        "X-Tide-Field-Format": tide_field.FORMAT_NAME,
        "X-Tide-Step-Deg": str(grid.step_deg),
        "X-Tide-Width": str(grid.width),
        "X-Tide-Height": str(grid.height),
    }
    return Response(content=grid.payload, media_type="application/octet-stream", headers=headers)


SURF_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"description": "No spot has this id (`GET /v1/surf/spots` lists them)."},
    503: {"description": "The wave model gave no answer for this spot, and nothing is cached."},
}
SURF_CACHE = "public, max-age=600"


@app.get(
    "/v1/surf/spots",
    response_model=SurfSpots,
    tags=["Sea"],
    description=(
        "The surf spots and oceanic supervised beaches of the French Atlantic, Channel and North Sea coasts: OpenStreetMap surf places, "
        "named beaches with a surf school or club within 1 km, and oceanic beaches from GIP Littoral Nouvelle-Aquitaine (`evidence`), "
        "each with its coastline facing (`facing_deg`), 360-degree unobstructed open-water sectors over 20 km (`open_water_sectors`, "
        "`open_water_width_deg`) worked out by Vigie, and nearshore seafloor category (`bottom`, `seafloor_shom`) from SHOM Natures de fond "
        "at 1/50 000 where mapped (`null` otherwise, not for navigation). The tide and swell a spot works best with stay unknown (`null`): "
        "no open source gives them. ODbL 1.0 / Licence Ouverte 2.0."
    ),
)
async def get_surf_spots(response: Response) -> SurfSpots:
    """The list of the surf spots."""
    response.headers["Cache-Control"] = "public, max-age=86400"
    return surf.spots()


@app.get(
    "/v1/surf/spots/{spot_id}",
    response_model=SurfForecast,
    tags=["Sea"],
    responses=SURF_ERRORS,
    description=(
        "The surf forecast of a spot, hour by hour from the current hour for `days` (1 to 7): the sea state, the primary and secondary "
        "swell and the wind waves of Météo-France's MFWAM model (through Open-Meteo Marine), the wind (for the next 72 hours in France "
        "that of `/v1/point` where this instance reads Météo-France's models, then Open-Meteo's), the tide computed by Vigie (FES2022b), "
        "and what Vigie works out from them (`derived`): whether it is daylight, the primary and secondary swell's power "
        "and angle to the beach, whether the primary swell arrives from a sheltered azimuth (`swell_sheltered`), the wind relative to the "
        "coast, the tide stage, a **rating of ours** with each criterion, its value and its points (`rules` gives the thresholds), the best "
        "daylight slot of the next 72 hours, and the runs of consecutive daylight hours (`windows`) where the rating reaches at least half "
        "of what could be scored. When `best_tide` (`low`, `mid`, `high` or `any`) or `best_swell_from_deg` (0 to 359) is given, the rating "
        "scores the tide stage and the swell direction against them. With `correct=true`, at eight spots, the height of the whole sea is "
        "multiplied by a factor found against a wave buoy (the model reads about 10 % low there; `correction` and `waves_model_height_m` "
        "say what was done). **Not for safety.**"
    ),
)
async def get_surf_forecast(
    response: Response,
    spot_id: str,
    days: int = Query(default=3, ge=1, le=7, description="Number of days from the current hour (1 to 7)"),
    correct: Optional[bool] = Query(
        default=None,
        description="`true`: multiply the height of the whole sea (`hours[].waves.height_m`) by the factor found against a wave buoy, at the eight spots that have one "
        "(ADR 0023; the model's value stays in `waves_model_height_m`); `false`: the model alone. Without it the instance decides (the model alone, "
        "unless it sets `VIGIE_SURF_CORRECTION=on`). `correction` says what was done. Nothing else in the answer changes.",
    ),
    best_tide: Optional[TidePreference] = Query(
        default=None,
        description="Optional tide stage to score (`low`, `mid`, `high` or `any`). Left out of the rating when omitted.",
    ),
    best_swell_from_deg: Optional[int] = Query(
        default=None,
        ge=0,
        le=359,
        description="Optional preferred swell direction (degrees from north, 0 to 359) to score `swell_direction` against instead of the facing of the spot.",
    ),
) -> SurfForecast:
    """The surf forecast of a spot."""
    try:
        asked = surf_correction.on_by_default() if correct is None else correct
        answer = await surf.forecast(
            aggregator.surf, spot_id, days, clock.wall(), asked, best_tide=best_tide, best_swell_from_deg=best_swell_from_deg
        )
    except surf.UnknownSpot:
        raise HTTPException(status_code=404, detail=f"no surf spot {spot_id!r}") from None
    except surf.NoSurfForecast as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    response.headers["Cache-Control"] = SURF_CACHE
    return answer


@app.get(
    "/v1/surf/overview",
    response_model=SurfOverview,
    tags=["Sea"],
    responses={503: {"description": "The wave model gave no answer for the spots, and nothing is cached."}},
    description=(
        "Every surf spot in short, for a map or a list: the current hour (the primary swell, the wind and whether it blows from the "
        "land, the tide, the rating of ours in points) and the best daylight slot of the next 72 hours, as `GET /v1/surf/spots/{id}"
        "?days=3` gives them. The swell and the wind of all the spots are asked in one request each and kept 3 hours (the hourly "
        "wind of a spot is on its own page). `now` is `null` for a spot the wave model gave nothing for. **Not for safety.**"
    ),
)
async def get_surf_overview(response: Response) -> SurfOverview:
    """Every surf spot in short."""
    try:
        answer = await surf.overview(aggregator.surf, clock.wall())
    except surf.NoSurfForecast as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    response.headers["Cache-Control"] = SURF_CACHE
    return answer


@app.get(
    "/v1/surf/buoys",
    response_model=SpotBuoys,
    tags=["Sea"],
    description=(
        "For each surf spot, the nearest wave buoy of the CANDHIS list (Cerema, Licence Ouverte 2.0) and how far it is, and the nearest one "
        "known to be real time. The distances and `comparable` (real time and within `max_comparable_km`) are calculated by Vigie; how "
        "sheltered a spot is is not judged. The list only: the measure of a buoy is `GET /v1/surf/spots/{id}/buoy`."
    ),
)
async def get_surf_buoys(response: Response) -> SpotBuoys:
    """The nearest buoy of every surf spot."""
    response.headers["Cache-Control"] = SURF_CACHE
    return await clock.run_blocking(buoys.spot_buoys)


@app.get(
    "/v1/surf/spots/{spot_id}/buoy",
    response_model=SpotBuoyReading,
    tags=["Sea"],
    responses={404: {"description": "No spot has this id (`GET /v1/surf/spots` lists them)."}},
    description=(
        "The latest record of the nearest wave buoy of the CANDHIS network (Cerema, Licence Ouverte 2.0) that has a current one, beside a "
        "surf spot: the significant height, the period, the direction at the peak (directional buoys) and the sea temperature, with the "
        "date of the record (UTC) and its age. The buoy is the nearest one whose record is at most `max_age_hours` old; `comparable` is "
        "true within `max_comparable_km` (a setting of ours); `complete` is false when a kind of buoy could not be read. With `compare=true`, "
        "`comparison` compares the buoy's record with the MFWAM wave forecast of the spot at the nearest hour (height difference, ratio and "
        "direction difference). A buoy measures the sea where it floats, not at the beach. CANDHIS is read "
        "once an hour for every client (a key is needed: without one on this instance `status` is `not_configured`). **Not for safety.**"
    ),
)
async def get_spot_buoy(
    response: Response,
    spot_id: str,
    compare: bool = Query(
        default=False,
        description="Compare the current buoy reading with the spot's MFWAM wave forecast at the nearest hour (within 30 minutes of `measured_utc`).",
    ),
) -> SpotBuoyReading:
    """The latest record of the nearest current buoy of a spot."""
    try:
        answer = await buoys.spot_reading(aggregator.candhis, spot_id, clock.wall(), aggregator.surf, compare, ndbc=aggregator.ndbc)
    except surf.UnknownSpot:
        raise HTTPException(status_code=404, detail=f"no surf spot {spot_id!r}") from None
    response.headers["Cache-Control"] = SURF_CACHE
    return answer


@app.get(
    "/v1/surf/spots/{spot_id}/seabed",
    response_model=SpotSeabed,
    tags=["Sea"],
    responses={404: {"description": "No spot has this id (`GET /v1/surf/spots` lists them)."}},
    description=(
        "The sea floor under a surf spot: five profiles perpendicular to its facing, from 100 m inland to 500 m seaward, a value every "
        "5 m (`profiles`, heights in decimetres in the IGN69 system, `null` where the survey has no data, never filled in), and what "
        "Vigie works out from them (`derived`: where the shoreline is, the slope of the upper beach, where the water is 5 m deep, a bar "
        "of sand when one is found). Read once in Litto3D Nouvelle-Aquitaine 2020-2022 (Shom - IGN, Licence Ouverte 2.0): a photograph "
        "of those years, not of today, since a bar moves in days after a storm; `status` is `not_surveyed` for a spot outside that "
        "region. **Not for navigation.**"
    ),
)
async def get_spot_seabed(response: Response, spot_id: str) -> SpotSeabed:
    """The sea floor under a surf spot."""
    try:
        answer = seabed.for_spot(spot_id)
    except surf.UnknownSpot:
        raise HTTPException(status_code=404, detail=f"no surf spot {spot_id!r}") from None
    response.headers["Cache-Control"] = "public, max-age=86400"
    return answer


@app.get(
    "/v1/surf/stations",
    response_model=SpotStations,
    tags=["Sea"],
    description=(
        "For each surf spot, the nearest open real-time coastal weather station of Météo-France (`POSTES_MF.csv`, Licence Ouverte 2.0) "
        "and how far it is. The distances and `comparable` (`<= max_comparable_km`) are calculated by Vigie; local terrain between the "
        "station and the beach is not judged. The list only: the 6-minute observation of a station is `GET /v1/surf/spots/{id}/station`."
    ),
)
async def get_surf_stations(response: Response) -> SpotStations:
    """The nearest coastal weather station of every surf spot."""
    response.headers["Cache-Control"] = SURF_CACHE
    return await clock.run_blocking(stations.spot_stations)


@app.get(
    "/v1/surf/spots/{spot_id}/station",
    response_model=SpotStationReading,
    tags=["Sea"],
    responses={404: {"description": "No spot has this id (`GET /v1/surf/spots` lists them)."}},
    description=(
        "The latest 6-minute observation (`DPPaquetObs/v2/paquet/stations/infrahoraire-6m`, Météo-France, Licence Ouverte 2.0) of the nearest "
        "coastal station that has a current wind reading, beside a surf spot: 10 m wind speed, 10 m gust, wind direction, relative wind "
        "regime (`offshore`, `cross-shore`, `onshore` against the spot's `facing_deg`), air temperature, relative humidity, sea-level "
        "pressure and 6-minute precipitation. With `compare=true`, `comparison` compares the station's wind with the spot's hourly wind "
        "forecast at the nearest hour (speed difference, gust difference, direction difference and whether the wind regime matches). "
        "`DPPaquetObs` is read at most once every 6 minutes for every client (a key is needed: without `VIGIE_METEOFRANCE_OBS_API_KEY` or "
        "`VIGIE_METEOFRANCE_API_KEY` on this instance `status` is `not_configured`). **Not for safety.**"
    ),
)
async def get_spot_station(
    response: Response,
    spot_id: str,
    compare: bool = Query(
        default=False,
        description="Compare the current station wind reading with the spot's hourly wind forecast at the nearest hour (within 30 minutes of `measured_utc`).",
    ),
) -> SpotStationReading:
    """The latest 6-minute observation of the nearest coastal station of a spot."""
    try:
        answer = await stations.spot_reading(aggregator.meteofrance_obs, spot_id, clock.wall(), aggregator.surf, compare)
    except surf.UnknownSpot:
        raise HTTPException(status_code=404, detail=f"no surf spot {spot_id!r}") from None
    response.headers["Cache-Control"] = SURF_CACHE
    return answer


STATION_WIND_CACHE = "public, max-age=180"  # a new package every 6 minutes


@app.get(
    "/v1/stations/wind",
    response_model=StationWindMap,
    tags=["Weather"],
    responses={422: {"description": "A `bbox` that is not a box."}},
    description=(
        "The wind measured now by every ground station of a box, for a map: the latest observation of each station whose anemometer "
        "reported within `max_age_hours` (10 m mean wind, gust and direction, the station's position, name and altitude), strongest mean "
        "wind first, at most `limit`. France and its overseas territories: Météo-France's 6-minute package "
        "(`DPPaquetObs/v2/paquet/stations/infrahoraire-6m`, Licence Ouverte 2.0; names and altitudes from `POSTES_MF.csv`), which needs "
        "a key (`VIGIE_METEOFRANCE_OBS_API_KEY` or `VIGIE_METEOFRANCE_API_KEY`). Other countries (ADR 0065): the 10-minute networks of "
        "their national services, chosen with `VIGIE_STATION_NETWORKS` (all by default): Switzerland (MeteoSwiss SwissMetNet, "
        "CC BY 4.0), Germany (the DWD's station reports, CC BY 4.0), Austria (GeoSphere Austria TAWES, CC BY 4.0), Denmark, "
        "Greenland and the Faroe Islands (DMI, CC BY 4.0), Finland (FMI, CC BY 4.0), Canada (ECCC's SWOB observations, ECCC Data "
        "Servers End-use Licence), the Netherlands (KNMI, CC BY 4.0, with a key: `VIGIE_KNMI_API_KEY`). Each network is read at most once each time it publishes, for every client; `networks` says how each answered and "
        "`attribution` credits those with a station in the answer. **Not for safety.**"
    ),
)
async def get_station_wind(
    response: Response,
    bbox: str = Query(..., description="`west,south,east,north` in degrees, e.g. `-6,41,10,52`"),
    limit: int = Query(default=station_wind.DEFAULT_LIMIT, ge=1, le=5000, description="at most this many stations, the strongest"),
) -> StationWindMap:
    """The latest wind of every station of a box."""
    try:
        box = parse_bbox(bbox)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    response.headers["Cache-Control"] = STATION_WIND_CACHE
    networks = station_wind.networks_of(aggregator.meteofrance_obs, aggregator.station_networks)
    return await station_wind.wind_map(networks, box, clock.wall(), limit)


SEA_LEVEL_CACHE = "public, max-age=180"  # the networks publish every 10 minutes


@app.get(
    "/v1/stations/sea-level",
    response_model=SeaLevelMap,
    tags=["Sea"],
    responses={422: {"description": "A `bbox` that is not a box."}},
    description=(
        "The sea level measured now by the tide gauges of other countries' national services in a box, for a map (ADR 0072): the "
        "latest measure of each gauge within `max_age_hours`, the water level in metres against the reference the service names "
        "(`datum`), the service's own predicted tide (`predicted_m`) when it publishes one with its measures, and the difference "
        "of the two (`surge_m`, calculated by Vigie). The networks, chosen with `VIGIE_SEA_LEVEL_NETWORKS` (all by default): "
        "Denmark (DMI, DVR90, CC BY 4.0), Finland (FMI, the theoretical mean water, CC BY 4.0), Norway (Kartverket, mean sea "
        "level, with its predicted tide, CC BY 4.0), the United States (NOAA CO-OPS, mean sea level, preliminary data, public "
        "domain). Each network is read at most once each time it publishes, for every client; "
        "`networks` says how each answered and `attribution` credits those with a gauge in the answer. France's gauges (REFMAR) "
        "are not listed here. **Not for navigation, not for safety.**"
    ),
)
async def get_sea_level(
    response: Response,
    bbox: str = Query(..., description="`west,south,east,north` in degrees, e.g. `3,54,32,71`"),
) -> SeaLevelMap:
    """The latest sea level of every tide gauge of a box."""
    try:
        box = parse_bbox(bbox)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    response.headers["Cache-Control"] = SEA_LEVEL_CACHE
    return await sea_level.sea_level_map(sea_level.networks_of(aggregator.sea_level_networks), box, clock.wall())


WIND_FIELD_CACHE = "public, max-age=300"  # a new hour at half past; the images keep their address
WIND_FIELD_IMAGE_CACHE = "public, max-age=86400, immutable"
_WIND_STAMP = re.compile(r"^\d{10}-\d{10}$")


@app.get(
    "/v1/wind/field",
    response_model=WindFieldMap,
    tags=["Weather"],
    description=(
        "The wind forecast at 10 m for an animated map: Météo-France's AROME over France (0.025 degree, "
        "served every 2nd node: 0.05) and ARPEGE over Europe (0.1, served at 0.2) and the world (0.25, served at 0.5), read from the WCS of "
        "the API portal (Licence Ouverte 2.0) for every client. Each grid is a PNG image: red is the east "
        "component, green the north one (`value = (byte - 127.5) / 127.5 * scale_ms`), blue 255 where the model has a value. A map "
        "loads the finer grids from their `min_zoom` and draws the finest that has a value. `image` of a level is the step nearest to the hour of the "
        "answer; `frames` of a level are all its steps of the time axis of the map (ADR 0062): every hour from now to +48 h for `france`, every "
        "3 hours (00, 03, 06 ... UTC) for `europe` and `world`, from one run per level. The images are made in the background: right after a "
        "new run a level may have fewer steps for a few minutes. A forecast, never a measure "
        "(`GET /v1/stations/wind`). Without a key (`VIGIE_METEOFRANCE_API_KEY`) `status` is `not_configured`. **Not for safety.**"
    ),
)
async def get_wind_field(response: Response) -> WindFieldMap:
    """The grids of the wind of the hour."""
    response.headers["Cache-Control"] = WIND_FIELD_CACHE
    return await wind_field.wind_field_map(aggregator.meteofrance_wind_field, clock.wall())


@app.get(
    "/v1/towns/weather",
    response_model=TownsWeatherResponse,
    tags=["Weather"],
    description=(
        "The conditions now (temperature, WMO weather code, day or night, mean wind and its direction, gust, rain of the hour in "
        "progress) of a fixed list of 3,832 towns (the communes of France of at least 10,000 inhabitants, overseas departments "
        "included, the main places of the world, and the places the base map names where those leave a cell of the grid without a town: "
        "ADR 0090) and of the 3,854 beaches and ski areas of France (`kind` and `place_id` say which, and their identifier in "
        "`GET /v1/beaches` or `GET /v1/ski/areas`: ADR 0095), in one answer, for the pills of a map. Read twice an hour (at 7 and 47 minutes past) in batches from "
        "instances of Vigie's own (the vigie-meteo gateway over France, a self-hosted Open-Meteo elsewhere), never from the public "
        "Open-Meteo API. One row per town, the columns named by `fields`; a value the source did not give is null. Send back the "
        "`ETag` in `If-None-Match` to get a 304 while it has not changed. A model forecast at a grid node, not a measure; "
        "`GET /v1/points` gives a place's full forecast. The contract: `docs/towns-weather.md` (ADR 0052). **Not for safety.**"
    ),
    responses={304: {"description": "Not modified: the answer the client holds (its `ETag`) is the current one"}},
)
async def get_towns_weather(request: Request) -> Response:
    """The weather of the towns, already serialized, with its entity tag."""
    body, etag = aggregator.towns_weather.answer()
    headers = {"ETag": etag, "Cache-Control": TOWNS_WEATHER_CACHE}
    if etag_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


@app.get(
    "/v1/wind/field/{level}/{stamp}.png",
    tags=["Weather"],
    response_class=Response,
    responses={200: {"content": {"image/png": {}}, "description": "the image"}, 404: {"description": "no such image (any more)"}},
    description="One image of `GET /v1/wind/field`, at the address that answer gives (kept for a few hours).",
)
async def get_wind_field_image(level: str, stamp: str) -> Response:
    """An image of the forecast wind."""
    collector = aggregator.meteofrance_wind_field
    if collector is None or level not in WIND_FIELD_LEVELS or not _WIND_STAMP.match(stamp):
        raise HTTPException(status_code=404, detail="no such image")
    png = collector.image(level, stamp)
    if png is None:
        raise HTTPException(status_code=404, detail="no such image (any more)")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": WIND_FIELD_IMAGE_CACHE})


RAIN_FIELD_CACHE = "public, max-age=300"
RAIN_FIELD_IMAGE_CACHE = "public, max-age=86400, immutable"
_RAIN_STAMP = re.compile(r"^\d{10,12}-\d{10}$")  # ten digits for an hour, twelve for a quarter of an hour (the nowcast)
_RAIN_IMAGE_LEVELS = (*RAIN_FIELD_LEVELS, "france_pi")


@app.get(
    "/v1/rain/field",
    response_model=RainFieldMap,
    tags=["Weather"],
    description=(
        "Forecast 1-hour total precipitation overlays for a map: Météo-France's ARPEGE over the world (0.25 degree, served at 0.5) "
        "and Europe (0.1, served at 0.2) and AROME over France (0.025, served at 0.05), read from the portal's WCS (`_PT1H`, Licence "
        "Ouverte 2.0). The frames are the steps of the time axis of the map (ADR 0062): every hour from +1 h to +48 h for `france`, every "
        "3 hours (00, 03, 06 ... UTC) for `europe` and `world`, from one run per level, made in the background (right after a new run a level "
        "may have fewer frames for a few minutes). `nowcast` is the rain of the next 6 hours every 15 minutes (AROME-PI, metropolitan "
        "France and Corsica), as the same overlays in mm/h, or null. Each frame is an RGBA PNG "
        "whose rows are linearly spaced in Web Mercator Y over `bounds`, transparent below 0.1 mm/h and outside the model domain. "
        "A forecast, not a radar measure. Without a key (`VIGIE_METEOFRANCE_API_KEY`) or with `VIGIE_RAIN_FIELD=0`, `status` is "
        "`not_configured`. **Not for safety.**"
    ),
)
async def get_rain_field(response: Response) -> RainFieldMap:
    """Forecast precipitation overlays across world, Europe and France."""
    response.headers["Cache-Control"] = RAIN_FIELD_CACHE
    return await rain_field.rain_field_map(aggregator.meteofrance_rain_field, clock.wall(), aggregator.meteofrance_rain_nowcast)


@app.get(
    "/v1/rain/field/{level}/{stamp}.png",
    tags=["Weather"],
    response_class=Response,
    responses={200: {"content": {"image/png": {}}, "description": "the RGBA PNG overlay"}, 404: {"description": "no such image (any more)"}},
    description="One RGBA PNG overlay of `GET /v1/rain/field`, at the address that answer gives (immutable, cached for a day).",
)
async def get_rain_field_image(level: str, stamp: str) -> Response:
    """An RGBA PNG overlay of the forecast precipitation."""
    collector = aggregator.meteofrance_rain_nowcast if level == "france_pi" else aggregator.meteofrance_rain_field
    if collector is None or level not in _RAIN_IMAGE_LEVELS or not _RAIN_STAMP.match(stamp):
        raise HTTPException(status_code=404, detail="no such image")
    png = collector.image(level, stamp)
    if png is None:
        raise HTTPException(status_code=404, detail="no such image (any more)")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": RAIN_FIELD_IMAGE_CACHE})


CLOUD_FIELD_CACHE = "public, max-age=300"
CLOUD_FIELD_IMAGE_CACHE = "public, max-age=86400, immutable"
_CLOUD_STAMP = re.compile(r"^\d{10}-\d{10}$")


@app.get(
    "/v1/cloud/field",
    response_model=CloudFieldMap,
    tags=["Weather"],
    description=(
        "The forecast cloud cover of Météo-France's AROME over France (0.025 degree, served every 2nd node), read from the portal's WCS "
        "(Licence Ouverte 2.0), one image for every hour from the hour nearest to now to +48 h (ADR 0062), from one run, made in the "
        "background. Each frame is data, not a drawing: an RGBA PNG whose rows are linearly spaced in Web Mercator Y over `bounds`, "
        "red the low cloud cover, green the medium, blue the high one (`percent = byte / 255 * 100`), alpha 255 where the model has "
        "a value. The site draws the three layers. A forecast of a model, not an observation. AROME over France only for now: "
        "`levels` has one entry. Without a key (`VIGIE_METEOFRANCE_API_KEY`) or with `VIGIE_CLOUD_FIELD=0`, `status` is "
        "`not_configured`. **Not for safety.**"
    ),
)
async def get_cloud_field(response: Response) -> CloudFieldMap:
    """The hourly frames of the forecast cloud cover."""
    response.headers["Cache-Control"] = CLOUD_FIELD_CACHE
    return await cloud_field.cloud_field_map(aggregator.meteofrance_cloud_field, clock.wall())


@app.get(
    "/v1/cloud/field/{level}/{stamp}.png",
    tags=["Weather"],
    response_class=Response,
    responses={200: {"content": {"image/png": {}}, "description": "the RGBA PNG"}, 404: {"description": "no such image (any more)"}},
    description="One image of `GET /v1/cloud/field`, at the address that answer gives (immutable, cached for a day).",
)
async def get_cloud_field_image(level: str, stamp: str) -> Response:
    """An image of the forecast cloud cover."""
    collector = aggregator.meteofrance_cloud_field
    if collector is None or level not in CLOUD_FIELD_LEVELS or not _CLOUD_STAMP.match(stamp):
        raise HTTPException(status_code=404, detail="no such image")
    png = collector.image(level, stamp)
    if png is None:
        raise HTTPException(status_code=404, detail="no such image (any more)")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": CLOUD_FIELD_IMAGE_CACHE})


OBSERVED_RAIN_CACHE = "public, max-age=300"
OBSERVED_RAIN_TILE_CACHE = "public, max-age=86400, immutable"
_OBSERVED_RAIN_STAMP = re.compile(r"^\d{12}$")


@app.get(
    "/v1/rain/observed",
    response_model=ObservedRainMap,
    tags=["Weather"],
    description=(
        "Global observed satellite precipitation rate (NASA GIBS GPM IMERG 30-minute average, ~10 km native "
        "resolution, typically 4 to 6 hours behind real time, CC0 / U.S. Government public domain, keyless). "
        "Returns the active observed 30-minute frames (up to the last 6 hours), the tile URL template "
        "(`GET /v1/rain/observed/tiles/{stamp}/{z}/{x}/{y}.png`, 256 px Web Mercator PNG tiles, zooms 0 to 6), "
        "bounds and NASA GIBS rain/snow legends. Satellite estimate, not a ground weather radar. "
        "Turned off with `VIGIE_OBSERVED_RAIN=0` (`status: disabled`). **Not for safety.**"
    ),
)
async def get_rain_observed(response: Response) -> ObservedRainMap:
    """Global observed satellite precipitation frames and tile template (NASA GIBS GPM IMERG)."""
    response.headers["Cache-Control"] = OBSERVED_RAIN_CACHE
    return await rain_observed.rain_observed_map(aggregator.nasa_gibs_imerg)


@app.get(
    "/v1/rain/observed/tiles/{stamp}/{z}/{x}/{y}.png",
    tags=["Weather"],
    response_class=Response,
    responses={
        200: {"content": {"image/png": {}}, "description": "A 256 px Web Mercator PNG tile (transparent below 0.1 mm/h or outside coverage)."},
        404: {"description": "Observed rain disabled, stamp not in `GET /v1/rain/observed`, or tile out of range."},
        503: {"description": "NASA GIBS does not answer or the call budget is exhausted."},
    },
    description=(
        "One 256 px Web Mercator XYZ tile of a global observed satellite precipitation frame listed by "
        "`GET /v1/rain/observed` (proxied from NASA GIBS IMERG with bounded in-memory LRU cache; immutable)."
    ),
)
async def get_rain_observed_tile(
    stamp: str = Path(description="compact UTC timestamp (`YYYYMMDDHHMM`) listed by `GET /v1/rain/observed`"),
    z: int = Path(ge=0, le=22),
    x: int = Path(ge=0),
    y: int = Path(ge=0),
) -> Response:
    """One 256 px Web Mercator PNG tile of NASA GIBS GPM IMERG observed precipitation."""
    collector = aggregator.nasa_gibs_imerg
    if collector is None:
        raise HTTPException(status_code=404, detail="observed satellite rain is disabled on this instance")
    if (
        not _OBSERVED_RAIN_STAMP.match(stamp)
        or not OBSERVED_RAIN_MIN_ZOOM <= z <= OBSERVED_RAIN_MAX_ZOOM
        or x >= 2**z
        or y >= 2**z
    ):
        raise HTTPException(status_code=404, detail="no such observed rain tile")
    fetched = await collector.frames()
    if fetched is None:
        raise HTTPException(status_code=503, detail="NASA GIBS does not answer")
    frame = fetched.value.by_stamp.get(stamp)
    if frame is None:
        raise HTTPException(status_code=404, detail="no such observed rain frame")
    try:
        png = await collector.tile(frame, z, x, y)
    except Exception:
        raise HTTPException(status_code=503, detail="NASA GIBS does not answer") from None
    if png is None:
        raise HTTPException(status_code=404, detail="no such observed rain tile")
    return Response(content=png, media_type="image/png", headers={"Cache-Control": OBSERVED_RAIN_TILE_CACHE})


PLACES_CACHE = "public, max-age=86400"  # the file changes with a release, not by the hour


@app.get(
    "/v1/sea/places",
    response_model=PlaceList,
    tags=["Sea"],
    responses={422: {"description": "`near_lat` without `near_lon` (or the other way round), or a `bbox` that is not a box."}},
    description=(
        "The catalogue of the places of the French coast (metropolitan France with Corsica): ports with pleasure boats (the Sandre, "
        "completed by OpenStreetMap), public slipways, anchorages and authorised mooring zones, dive sites (OpenStreetMap) and the "
        "monitored bathing sites with the sanitary class of their water over four years (2021 to 2024), these also in the five overseas "
        "departments (Guadeloupe, Martinique, Guyane, La Réunion, Mayotte). Every place but a bathing site is within 2 km of the "
        "OpenStreetMap coastline; a bathing site is coastal by the ministry's own type of water. Filter by kind (`type`, repeatable), by distance from a point (`near_lat`, `near_lon`, `radius_km`: "
        "nearest first, with `distance_km`), by box (`bbox`, `west,south,east,north`) or by a word of the name, the nearest locality or "
        "the commune (`q`). A catalogue, **not a forecast** and not a statement that a place can be used. No request to any source is "
        "made when you ask: the file is built by `tools/build_places.py`."
    ),
)
async def get_sea_places(
    response: Response,
    types: Optional[list[PlaceType]] = Query(default=None, alias="type", description="Only these kinds (repeat the parameter)"),
    near_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Latitude of the point places are looked for around"),
    near_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Longitude of that point"),
    radius_km: float = Query(default=25.0, gt=0.0, le=sea_places.MAX_RADIUS_KM, description="Radius around `near_lat`, `near_lon` (km)"),
    bbox: Optional[str] = Query(default=None, description="`west,south,east,north` in degrees, e.g. `-2,46,-1,47`"),
    q: Optional[str] = Query(default=None, max_length=80, description="A word of the name, the nearest locality or the commune (no accents or capitals needed)"),
    limit: int = Query(default=50, ge=1, le=500, description="Most places returned"),
    offset: int = Query(default=0, ge=0, description="Places to skip (the order is nearest first with `near_lat`, else by kind and name)"),
) -> PlaceList:
    """The places of the French coast that match the filters."""
    if (near_lat is None) != (near_lon is None):
        raise HTTPException(status_code=422, detail="near_lat and near_lon go together")
    try:
        box = sea_places.parse_bbox(bbox) if bbox else None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    near = (near_lat, near_lon) if near_lat is not None and near_lon is not None else None
    answer = await clock.run_blocking(sea_places.search, types, near, radius_km, box, q, limit, offset)
    response.headers["Cache-Control"] = PLACES_CACHE
    return answer


@app.get(
    "/v1/sea/places/{place_id}",
    response_model=PlaceAnswer,
    tags=["Sea"],
    responses={404: {"description": "No place has this id (`GET /v1/sea/places` lists them)."}},
    description="One place of the catalogue (`GET /v1/sea/places`) by its id. The id changes only if the source reference of the place does.",
)
async def get_sea_place(response: Response, place_id: str) -> PlaceAnswer:
    """One place of the catalogue."""
    try:
        answer = await clock.run_blocking(sea_places.find, place_id)
    except sea_places.UnknownPlace:
        raise HTTPException(status_code=404, detail=f"no place {place_id!r}") from None
    response.headers["Cache-Control"] = PLACES_CACHE
    return answer


@app.get(
    "/v1/sea/communes",
    response_model=CommuneList,
    tags=["Sea"],
    description=(
        "The communes of the French coast that have a monitored bathing site (metropolitan France with Corsica and the five overseas "
        "departments), by name, with how many bathing sites and ports each has. `min_bathing` keeps those with at least that many "
        "sites. A catalogue, **not a forecast**. No request to any source is made when you ask."
    ),
)
async def get_sea_communes(
    response: Response,
    min_bathing: int = Query(default=1, ge=1, le=100, description="Only the communes with at least this many bathing sites"),
) -> CommuneList:
    """The communes of the coast that have a bathing site."""
    answer = await clock.run_blocking(sea_communes.search, min_bathing)
    response.headers["Cache-Control"] = PLACES_CACHE
    return answer


@app.get(
    "/v1/sea/communes/{commune_id}",
    response_model=CommuneAnswer,
    tags=["Sea"],
    responses={404: {"description": "No commune with a bathing site has this id (`GET /v1/sea/communes` lists them)."}},
    description=(
        "One commune of the coast: all its monitored bathing sites, each with the beach of `GET /v1/beaches` beside it, and its "
        "ports, in one answer. The INSEE code at the end of the id decides: an id with another spelling of the name, or the code "
        "alone, finds the commune too, and the answer gives the id to keep."
    ),
)
async def get_sea_commune(response: Response, commune_id: str) -> CommuneAnswer:
    """One commune of the coast, with its bathing sites and its ports."""
    try:
        answer = await clock.run_blocking(sea_communes.find, commune_id)
    except sea_communes.UnknownCommune:
        raise HTTPException(status_code=404, detail=f"no commune {commune_id!r}") from None
    response.headers["Cache-Control"] = PLACES_CACHE
    return answer


def _near_and_box(near_lat: Optional[float], near_lon: Optional[float], bbox: Optional[str]):
    """The point and the box of a catalogue query, or a 422 that says what is wrong."""
    if (near_lat is None) != (near_lon is None):
        raise HTTPException(status_code=422, detail="near_lat and near_lon go together")
    try:
        box = sea_places.parse_bbox(bbox) if bbox else None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    return ((near_lat, near_lon) if near_lat is not None and near_lon is not None else None), box


@app.get(
    "/v1/beaches",
    response_model=BeachList,
    tags=["Sea"],
    responses={422: {"description": "`near_lat` without `near_lon` (or the other way round), or a `bbox` that is not a box."}},
    description=(
        "The named beaches of France, overseas departments included: the beaches of the IGN's BD TOPO, completed by the named beaches of "
        "OpenStreetMap that the IGN does not hold; and the named beaches of OpenStreetMap in Belgium, Luxembourg, Switzerland, Austria, Italy, Spain, Andorra, Canada, Germany, Portugal, Greece, Croatia, the Netherlands, the United Kingdom, Norway and the United States (`country`). Each says whether it is by the sea or on a lake or a river (`water`, worked out by "
        "Vigie from the IGN's land and sea limit at high water in France, from OpenStreetMap's coastline elsewhere). Filter by distance from a point (`near_lat`, `near_lon`, `radius_km`: nearest first, "
        "with `distance_km`), by box (`bbox`, `west,south,east,north`), by `water` or by a word of the name "
        "(`q`). A catalogue, **not a forecast** and not a statement that a beach is monitored or safe today. No request to any source "
        "is made when you ask: the files are built by `tools/build_beaches_ski_areas.py` and `tools/build_beaches_ski_areas_abroad.py`."
    ),
)
async def get_beaches(
    response: Response,
    near_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Latitude of the point beaches are looked for around"),
    near_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Longitude of that point"),
    radius_km: float = Query(default=10.0, gt=0.0, le=beaches.MAX_RADIUS_KM, description="Radius around `near_lat`, `near_lon` (km)"),
    bbox: Optional[str] = Query(default=None, description="`west,south,east,north` in degrees, e.g. `-61.3,14.3,-60.7,14.9`"),
    water: Optional[Literal["sea", "inland"]] = Query(default=None, description="Only the beaches by the sea, or only those on a lake or a river"),
    q: Optional[str] = Query(default=None, max_length=80, description="A word of the name (no accents or capitals needed)"),
    limit: int = Query(default=50, ge=1, le=500, description="Most beaches returned"),
    offset: int = Query(default=0, ge=0, description="Beaches to skip (the order is nearest first with `near_lat`, else by name)"),
) -> BeachList:
    """The beaches that match the filters."""
    near, box = _near_and_box(near_lat, near_lon, bbox)
    answer = await clock.run_blocking(beaches.search_beaches, near, radius_km, box, q, water, limit, offset)
    response.headers["Cache-Control"] = PLACES_CACHE
    return answer


@app.get(
    "/v1/beaches/map",
    response_model=BeachMapResponse,
    tags=["Sea"],
    responses=NOT_MODIFIED,
    description=(
        "Every beach of the catalogue (`GET /v1/beaches`) in one compact positional-array answer for a map (`fields`: `id`, `name`, `lat`, "
        "`lon`, `water`, `country`, `flag`). `flag` (`green`, `yellow`, `red`, `purple`, or `null` when unknown) is always `null` today "
        "(no official surveillance feed is read yet). Pre-serialized with `ETag` and `304 Not Modified` support. No request to any source "
        "is made when you ask."
    ),
)
async def get_beaches_map(request: Request) -> Response:
    """Every beach of the catalogue in one compact positional-array answer."""
    body, etag = await clock.run_blocking(beaches.beach_map_answer)
    return ready_response(request, body, etag, PLACES_CACHE)


@app.get(
    "/v1/beaches/tides",
    response_model=BeachTidesResponse,
    tags=["Sea"],
    responses=NOT_MODIFIED,
    description=(
        "The high and low waters of the next two days at every beach of France of `GET /v1/towns/weather`, overseas included, in one "
        "compact answer for the pills of a map: how full the sea is, whether it rises, and the hour of the next turn. The same tide as "
        "`GET /v1/tides` at the point of each beach, computed by Vigie; `null` for a beach of a lake or a river, and for one "
        "that does not face the open sea for sure (`exposure` of `GET /v1/beaches`). `tide_without_waves` names the beaches and bathing sites "
        "whose waves are not known and where the tide holds all the same. Pre-serialized with `ETag` and `304 Not Modified` support, the same for six hours. No request to any source is made when you ask. **Not for navigation.**"
    ),
)
async def get_beaches_tides(request: Request) -> Response:
    """The high and low waters of every beach of France by the sea."""
    try:
        body, etag = await beach_tides.ready()
    except ValueError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return ready_response(request, body, etag, beach_tides.CACHE_CONTROL)


@app.get(
    "/v1/ski/areas",
    response_model=SkiAreaList,
    tags=["Weather"],
    responses={422: {"description": "`near_lat` without `near_lon` (or the other way round), or a `bbox` that is not a box."}},
    description=(
        "The named ski areas (`landuse=winter_sports` of OpenStreetMap) of France and of Belgium, Luxembourg, Switzerland, Austria, Italy, Spain, Andorra, Canada, Germany, Portugal, Greece, Croatia, the Netherlands, the United Kingdom, Norway and the United States (`country`), each with the lifts in service inside it (in France the IGN's BD "
        "TOPO, French lifts only; elsewhere OpenStreetMap's) and the lowest and highest ground at the ends of those lifts (`foot_m`, `top_m`: the stations, "
        "from the IGN's RGE ALTI in France and the Copernicus DEM GLO-90 elsewhere, worked out by Vigie; `null` when no lift gives a height). Filter by distance from a point to the edge of the area (`near_lat`, `near_lon`, `radius_km`: "
        "nearest first, `distance_km` is `0` inside), by box (`bbox`) or by a word of the name (`q`). Not a statement that an area is "
        "open or has snow; the weather at a height is `GET /v1/point?elevation=`. No request to any source is made when you ask: the "
        "files are built by `tools/build_beaches_ski_areas.py` and `tools/build_beaches_ski_areas_abroad.py`."
    ),
)
async def get_ski_areas(
    response: Response,
    near_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Latitude of the point ski areas are looked for around"),
    near_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Longitude of that point"),
    radius_km: float = Query(default=30.0, gt=0.0, le=beaches.MAX_RADIUS_KM, description="Radius around `near_lat`, `near_lon` (km)"),
    bbox: Optional[str] = Query(default=None, description="`west,south,east,north` in degrees, e.g. `6.4,45.2,6.8,45.5`"),
    q: Optional[str] = Query(default=None, max_length=80, description="A word of the name (no accents or capitals needed)"),
    limit: int = Query(default=50, ge=1, le=500, description="Most areas returned"),
    offset: int = Query(default=0, ge=0, description="Areas to skip (the order is nearest first with `near_lat`, else by name)"),
) -> SkiAreaList:
    """The ski areas that match the filters."""
    near, box = _near_and_box(near_lat, near_lon, bbox)
    answer = await clock.run_blocking(beaches.search_ski_areas, near, radius_km, box, q, limit, offset)
    response.headers["Cache-Control"] = PLACES_CACHE
    return answer


@app.get(
    "/v1/ski/snowfall",
    response_model=SkiSnowfallResponse,
    tags=["Weather"],
    description=(
        "The snowfall forecast at the top of every ski area of `GET /v1/ski/areas`, in one answer, for alerts such as \"15 cm of fresh snow "
        "in 48 hours\": for each area, the sums of the model's snow of each hour over the next 24 and 48 hours (null when an hour is "
        "missing, never a partial sum) and when the snow starts and ends. Read once an hour in batches from instances of Vigie's own (the "
        "vigie-meteo gateway with Météo-France's AROME and ARPEGE over France, a self-hosted Open-Meteo elsewhere), at the area's top "
        "(`elevation_m`), never from the public Open-Meteo API; an answer older than an hour is read again when asked for and served "
        "meanwhile. Send back the `ETag` in `If-None-Match` to get a 304. A model forecast, not a measure, and not a statement that an "
        "area is open. ADR 0074. **Not for safety.**"
    ),
    responses=NOT_MODIFIED,
)
async def get_ski_snowfall(request: Request) -> Response:
    """The snowfall forecast of the ski areas, already serialized, with its entity tag."""
    service = await clock.run_blocking(ski_snowfall.shared, aggregator.open_meteo.grid_deg)
    body, etag = service.answer()
    headers = {"ETag": etag, "Cache-Control": ski_snowfall.CACHE_CONTROL}
    if etag_matches(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


@app.get(
    "/v1/ski/snow-summary",
    response_model=SkiSnowSummaryResponse,
    tags=["Weather"],
    responses=NOT_MODIFIED,
    description=(
        "A snow summary for every ski area of `GET /v1/ski/areas`: its massif of Météo-France's avalanche bulletins (matched offline), "
        "the snow depth on flat ground at `foot_m` and `top_m`, the lowest modelled snowy level (`snowline_m`) and the vertical snow-cover "
        "ratio (`snow_fill_ratio`) from Météo-France's snow model (`GET /v1/snow/depth`), plus the latest cached 24 h and 48 h snowfall "
        "forecast (`GET /v1/ski/snowfall`) when already ready. Areas outside the 35 French massifs carry `snow_model_status: "
        "\"outside_coverage\"` and `null` ground snow fields; areas inside whose model data or lift altitudes are missing or out of bounds "
        "carry `\"unavailable\"` and `null`. Pre-serialized with `ETag` and `304 Not Modified` support. **Not for safety.**"
    ),
)
async def get_ski_snow_summary(request: Request) -> Response:
    """Snow depth summary and snowline fill ratio for every ski area."""
    snowfall_service = await clock.run_blocking(ski_snowfall.shared, aggregator.open_meteo.grid_deg)
    body, etag = await ski_snow_summary.answer(aggregator.meteofrance_snow_model, snowfall_service)
    return ready_response(request, body, etag, ski_snow_summary.CACHE_CONTROL)


@app.get(
    "/v1/ski/pistes",
    response_model=SkiPisteIndexResponse,
    tags=["Weather"],
    responses=NOT_MODIFIED,
    description=(
        "Index of the pilot French Alpine ski areas whose downhill pistes, lifts, terrain exposure, Winstral `Sx` wind shelter "
        "and 180-byte 360-degree horizon profiles are bundled offline from Geofabrik OpenStreetMap and IGN `RGE ALTI HIGHRES` "
        "(ADR 0109). Pre-serialized with `ETag` and `304 Not Modified` support. **Not for safety.**"
    ),
)
async def get_ski_pistes_index(request: Request) -> Response:
    """List the pilot French ski areas with bundled downhill piste metadata."""
    body, etag = await clock.run_blocking(ski_pistes.index_answer)
    return ready_response(request, body, etag, ski_pistes.CACHE_CONTROL)


@app.get(
    "/v1/ski/pistes/{area_id}",
    response_model=SkiPistesResponse,
    tags=["Weather"],
    responses={
        **NOT_MODIFIED,
        404: {"description": "Unknown ski area identifier."},
    },
    description=(
        "Downhill pistes, lifts, elevation profiles, slope, aspect (`adret`/`ubac`/`east`/`west`/`flat`), Winstral `Sx` wind "
        "shelter, 180-byte 360-degree horizon profiles and serving lift matching for one pilot French ski area (ADR 0109). "
        "Known ski areas outside the pilot subset return `status: \"outside_coverage\"` with empty lists. `open_status` is "
        "always `null`: Vigie never invents piste opening state and never replaces Météo-France's BRA. **Not for safety.**"
    ),
)
async def get_ski_pistes_area(area_id: str, request: Request) -> Response:
    """Downhill pistes and IGN RGE ALTI relief metadata for one ski area."""
    answer = await clock.run_blocking(ski_pistes.area_answer, area_id)
    if answer is None:
        raise HTTPException(status_code=404, detail="unknown ski area")
    body, etag = answer
    return ready_response(request, body, etag, ski_pistes.CACHE_CONTROL)


@app.get(
    "/v1/hiking/shelters",
    response_model=MountainShelterList,
    tags=["Weather"],
    responses={422: {"description": "`lat` without `lon` (or the other way round)."}},
    description=(
        "Static catalogue of mountain refuges and shelters in France from IGN BD TOPO (`zone_d_activite_ou_d_interet`) and "
        "IGN RGE ALTI ground elevations (Licence Ouverte 2.0, ADR 0110). Distances are straight-line (not routed); whether a "
        "refuge or shelter is open, guarded today, accessible, or has available capacity is not verified. Zero runtime calls "
        "to IGN or Overpass. **Not for safety.**"
    ),
)
async def get_hiking_shelters(
    lat: Optional[float] = Query(None, ge=-90.0, le=90.0),
    lon: Optional[float] = Query(None, ge=-180.0, le=180.0),
    radius_km: float = Query(25.0, ge=1.0, le=200.0),
    kind: Optional[ShelterKind] = Query(None),
    q: Optional[str] = Query(None, max_length=100),
    limit: int = Query(50, ge=1, le=200),
) -> MountainShelterList:
    """Search French mountain refuges and shelters offline."""
    if (lat is None) != (lon is None):
        raise HTTPException(status_code=422, detail="lat and lon must be provided together")
    return await clock.run_blocking(hiking_shelters.search_shelters, lat, lon, radius_km, kind, q, limit)


@app.get(
    "/v1/hiking/shelters/map",
    response_model=MountainShelterMapResponse,
    tags=["Weather"],
    responses=NOT_MODIFIED,
    description=(
        "Every French mountain refuge and shelter of the bundled IGN catalogue (`GET /v1/hiking/shelters`) in one compact "
        "positional-array answer (`fields`: `id`, `name`, `kind`, `detail`, `lat`, `lon`, `elevation_m`, `country`). "
        "Pre-serialized with `ETag` and `304 Not Modified` support. Opening state and guardianship are never verified. "
        "**Not for safety.**"
    ),
)
async def get_hiking_shelters_map(request: Request) -> Response:
    """Every French mountain refuge and shelter in one compact positional-array answer."""
    body, etag = await clock.run_blocking(hiking_shelters.shelter_map_answer)
    return ready_response(request, body, etag, PLACES_CACHE)


SEA_BUOYS_CACHE = "public, max-age=600"  # hourly records, read every 30 minutes


@app.get(
    "/v1/sea/buoys",
    response_model=SeaBuoys,
    tags=["Sea"],
    responses={422: {"description": "`near_lat` without `near_lon` (or the other way round), or `radius_km` without them."}},
    description=(
        "The latest hourly record of the moored buoys of Météo-France (`DPObs/v2/bouees`), out at sea: in the Mediterranean (the Gulf of "
        "Lion, Provence, around Corsica), in the Bay of Biscay and off the Antilles. The significant wave height, the mean period and "
        "the direction of the waves, the sea and air temperatures, the wind and the gust, the sea-level pressure, with the date of the "
        "record (UTC) and its age. Only buoys with a record of the last `max_age_hours` hours are listed; with `near_lat`, `near_lon` "
        "they are sorted nearest first with `distance_km` (and kept within `radius_km` when it is given). What the open sea does, not "
        "what a beach gets: the buoy of a surf spot is `GET /v1/surf/spots/{id}/buoy`. Météo-France is read at most every 30 minutes "
        "for every client (a key is needed: without `VIGIE_METEOFRANCE_API_KEY` on this instance `status` is `not_configured`). "
        "**Not for safety.**"
    ),
)
async def get_sea_buoys(
    response: Response,
    near_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Latitude of the point the buoys are sorted from"),
    near_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Longitude of that point"),
    radius_km: Optional[float] = Query(
        default=None, gt=0.0, le=2000.0, description="Only buoys within this distance (needs `near_lat`, `near_lon`)"
    ),
    limit: int = Query(default=50, ge=1, le=100, description="Most buoys returned"),
) -> SeaBuoys:
    """The offshore buoys of Météo-France and their latest record."""
    if (near_lat is None) != (near_lon is None):
        raise HTTPException(status_code=422, detail="near_lat and near_lon go together")
    if radius_km is not None and near_lat is None:
        raise HTTPException(status_code=422, detail="radius_km needs near_lat and near_lon")
    near = (near_lat, near_lon) if near_lat is not None and near_lon is not None else None
    answer = await sea_buoys.sea_buoys(aggregator.meteofrance_buoys, clock.wall(), near, radius_km, limit)
    response.headers["Cache-Control"] = SEA_BUOYS_CACHE
    return answer


RADAR_FRANCE_CACHE = "public, max-age=60"
RADAR_TILE_CACHE = "public, max-age=86400, immutable"  # the address holds the date (and completeness) of the image: the tile never changes
RADAR_PROVISIONAL_PINNED_CACHE = "public, max-age=300, immutable"  # `{epoch}-0` / `?complete=0` addresses the provisional tile only
RADAR_PROVISIONAL_SHORT_CACHE = "public, max-age=60"  # bare `{epoch}` while OPERA has not arrived yet: never immutable
# A PIAF run every 5 minutes draws the same times again: a forecast tile is immutable only under an address that holds its run
# (`?run=`, given by `tile_url_template`); asked without it, or with another run, it is kept a minute.
RADAR_NOWCAST_TILE_CACHE = "public, max-age=3600, immutable"
RADAR_NOWCAST_TILE_SHORT_CACHE = "public, max-age=60"


RadarAreaName = Enum("RadarAreaName", {name.replace("-", "_"): name for name in RADAR_AREAS}, type=str)
RADAR_AREA_DOC = (
    "`france` (metropolitan France and Corsica), `antilles`, `reunion` or `new-caledonia` (Météo-France), `europe` (EUMETNET OPERA) or "
    "`north-america` (ECCC, the radars of Canada and the United States)"
)


@app.get(
    "/v1/radar/france/nowcast",
    response_model=RadarNowcastFrance,
    tags=["Weather"],
    description=(
        "Météo-France PIAF rain nowcast over metropolitan France and Corsica: 5-minute forecast steps (+5 min up to +90 min, as many as the gateway's run holds: the last frame's `lead_minutes` is the reach), "
        "relayed from a vigie-meteo gateway (`VIGIE_METEO_GATEWAY_URL`). Returns the forecast frames (`frames`), the tile template "
        "(`tile_url_template`, `GET /v1/radar/france/nowcast/tiles/{epoch}/{z}/{x}/{y}.png?run={run_utc}`: 256 px Web Mercator PNG "
        "tiles using the same intensity palette as observed radar; the run is filled in, since the next run draws the same times "
        "again), the coverage box and the legend. A forecast, not a radar measure. "
        "Without a gateway `status` is `not_configured`. **Not for safety.**"
    ),
)
async def get_radar_france_nowcast(response: Response) -> RadarNowcastFrance:
    """PIAF rain nowcast frames over France and how to ask for their tiles."""
    answer = await radar_france.radar_nowcast_france(aggregator.meteofrance_radar)
    response.headers["Cache-Control"] = RADAR_FRANCE_CACHE
    return answer


@app.get(
    "/v1/radar/france/nowcast/tiles/{epoch}/{z}/{x}/{y}.png",
    tags=["Weather"],
    response_class=Response,
    responses={
        200: {"content": {"image/png": {}}, "description": "A 256 px Web Mercator tile; transparent where dry or outside coverage."},
        404: {"description": "No such forecast frame (not in `GET /v1/radar/france/nowcast`), gateway not configured, or tile out of range."},
        503: {"description": "The gateway that draws the tiles does not answer."},
    },
    description=(
        "One tile of a PIAF forecast frame over France (see `GET /v1/radar/france/nowcast`), drawn with the newest run. "
        "Immutable (cached an hour) when `run` is that run, as in `tile_url_template`; otherwise cached a minute."
    ),
)
async def get_radar_france_nowcast_tile(
    epoch: int = Path(ge=1, le=4_102_444_800, description="`epoch` of a frame listed by `GET /v1/radar/france/nowcast`"),
    z: int = Path(ge=0, le=22),
    x: int = Path(ge=0),
    y: int = Path(ge=0),
    run: Optional[int] = Query(
        None, ge=1, le=4_102_444_800, description="`run_utc` of `GET /v1/radar/france/nowcast` (filled in `tile_url_template`)"
    ),
) -> Response:
    """A PIAF forecast rain tile over France, relayed from the gateway."""
    collector = aggregator.meteofrance_radar
    if collector is None:
        raise HTTPException(status_code=404, detail="the radar gateway is not configured on this instance")
    frames = await collector.nowcast_frames()
    if frames is None:
        raise HTTPException(status_code=503, detail="the radar gateway does not answer")
    if epoch not in frames.epochs or not frames.min_zoom <= z <= frames.max_zoom or x >= 2**z or y >= 2**z:
        raise HTTPException(status_code=404, detail="no such nowcast tile")
    if not tile_touches(frames, z, x, y):  # outside the box of PIAF: transparent whatever the run
        return Response(content=TRANSPARENT_PNG, media_type="image/png", headers={"Cache-Control": RADAR_NOWCAST_TILE_CACHE})
    try:
        png, of_the_run = await collector.nowcast_tile(epoch, z, x, y, frames.run_utc)
    except Exception:
        raise HTTPException(status_code=503, detail="the radar gateway does not answer") from None
    if png is None:
        raise HTTPException(status_code=404, detail="no such nowcast frame")
    immutable = of_the_run and run == frames.run_utc
    cache = RADAR_NOWCAST_TILE_CACHE if immutable else RADAR_NOWCAST_TILE_SHORT_CACHE
    return Response(content=png, media_type="image/png", headers={"Cache-Control": cache})


@app.get(
    "/v1/radar/{area}",
    response_model=RadarFrance,
    tags=["Weather"],
    description=(
        "The radar mosaic over an area: the rain the radars measured, one image every 5 minutes (6 for `north-america`), the last "
        "three hours kept (the last hour for `europe` and `north-america`). `area` is " + RADAR_AREA_DOC + " (the overseas mosaics are "
        "those of `DPRadar`: the French West Indies, La Réunion and New Caledonia; none exists for Guyane, Mayotte, French Polynesia or "
        "Saint-Pierre-et-Miquelon. `europe` is the composite of EUMETNET OPERA, its strongest echo of each column turned into rain; "
        "`north-america` is ECCC's mosaic; both are drawn in the same classes and colours as Météo-France's). Returns the dates of the images "
        "(`frames`), the path of their tiles (`tile_url_template`, `GET /v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png`: 256 px Web Mercator "
        "tiles to put on a map as a raster layer), the area they cover and the intensity classes with their colours (`legend`: a tile has these colours at the thresholds, and "
        "colours between them), and how to ask for images computed between the measured ones (`computed`, not measures). The same "
        "newest image is the one `GET /v1/point` points to in `rain_nowcast.radar_tile_url_template` for a point in the area. The gateway "
        "that draws the tiles must be configured (`VIGIE_METEO_GATEWAY_URL`): without it `status` is `not_configured`. **Not for safety.**"
    ),
)
async def get_radar_area(response: Response, area: RadarAreaName = Path(description="The radar mosaic: " + RADAR_AREA_DOC)) -> RadarFrance:
    """The images of a radar mosaic and how to ask for their tiles."""
    answer = await radar_france.radar_france(aggregator.meteofrance_radar, area.value)
    response.headers["Cache-Control"] = RADAR_FRANCE_CACHE
    return answer


async def _answer_radar_area_tile(
    area: RadarAreaName,
    epoch: int,
    z: int,
    x: int,
    y: int,
    want_complete: Optional[int],
) -> Response:
    collector = aggregator.meteofrance_radar
    if collector is None:
        raise HTTPException(status_code=404, detail="the radar gateway is not configured on this instance")
    frames = await collector.frames(area.value)
    if frames is None:
        raise HTTPException(status_code=503, detail="the radar gateway does not answer")
    if epoch not in frames.epochs or not frames.min_zoom <= z <= frames.max_zoom or x >= 2**z or y >= 2**z:
        raise HTTPException(status_code=404, detail="no such radar tile")
    if want_complete == 0 and area.value != "europe":
        raise HTTPException(status_code=404, detail="no provisional radar tile for this area")
    if not tile_touches(frames, z, x, y):
        if want_complete == 1 and not frames.is_complete(epoch):
            raise HTTPException(status_code=404, detail="no completed radar image yet")
        cache_hdr = RADAR_PROVISIONAL_PINNED_CACHE if want_complete == 0 else RADAR_TILE_CACHE
        return Response(content=TRANSPARENT_PNG, media_type="image/png", headers={"Cache-Control": cache_hdr})
    try:
        png, upstream_complete = await collector.tile_with_status(epoch, z, x, y, area.value, complete=want_complete, style=SMOOTH_RADAR)
    except Exception:
        raise HTTPException(status_code=503, detail="the radar gateway does not answer") from None
    if png is None:
        raise HTTPException(status_code=404, detail="no such radar image")
    if upstream_complete is False:
        headers = {
            "Cache-Control": RADAR_PROVISIONAL_PINNED_CACHE if want_complete == 0 else RADAR_PROVISIONAL_SHORT_CACHE,
            "X-Radar-Complete": "0",
        }
        return Response(content=png, media_type="image/png", headers=headers)
    headers = {"Cache-Control": RADAR_TILE_CACHE}
    if upstream_complete is True:
        headers["X-Radar-Complete"] = "1"
    return Response(content=png, media_type="image/png", headers=headers)


@app.get(
    "/v1/radar/{area}/tiles/{epoch}-{complete_bit}/{z}/{x}/{y}.png",
    tags=["Weather"],
    response_class=Response,
    include_in_schema=False,
)
async def get_radar_area_versioned_tile(
    area: RadarAreaName = Path(description="The radar mosaic: " + RADAR_AREA_DOC),
    epoch: int = Path(ge=1, le=4_102_444_800),
    complete_bit: int = Path(ge=0, le=1),
    z: int = Path(ge=0, le=22),
    x: int = Path(ge=0),
    y: int = Path(ge=0),
) -> Response:
    """A tile of a radar mosaic addressed by its completeness-pinned stamp (`{epoch}-0` or `{epoch}-1`)."""
    return await _answer_radar_area_tile(area, epoch, z, x, y, complete_bit)


@app.get(
    "/v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png",
    tags=["Weather"],
    response_class=Response,
    responses={
        200: {"content": {"image/png": {}}, "description": "A 256 px Web Mercator tile; transparent where it does not rain."},
        404: {"description": "No such image (not in `GET /v1/radar/{area}`), no radar here, or a tile outside the map."},
        503: {"description": "The gateway that draws the tiles does not answer."},
    },
    description="One tile of an image of a radar mosaic (see `GET /v1/radar/{area}`). Immutable when complete or pinned by stamp.",
)
async def get_radar_area_tile(
    area: RadarAreaName = Path(description="The radar mosaic: " + RADAR_AREA_DOC),
    epoch: int = Path(ge=1, le=4_102_444_800, description="`epoch` of an image listed by `GET /v1/radar/{area}`"),
    z: int = Path(ge=0, le=22),
    x: int = Path(ge=0),
    y: int = Path(ge=0),
    complete: Optional[int] = Query(
        default=None,
        ge=0,
        le=1,
        description="Optional completeness pin (`1` = full mosaic only, `0` = provisional metropolitan-only tile on `europe`).",
    ),
) -> Response:
    """A tile of a radar mosaic, relayed from the gateway."""
    return await _answer_radar_area_tile(area, epoch, z, x, y, complete)


@app.get(
    "/v1/radar/{area}/computed/{start}/{end}/{epoch}/{z}/{x}/{y}.png",
    tags=["Weather"],
    response_class=Response,
    responses={
        200: {"content": {"image/png": {}}, "description": "A 256 px Web Mercator tile; transparent where no rain is computed."},
        404: {"description": "No image can be computed there (see `computed` of `GET /v1/radar/{area}`), no radar here, or a tile outside the map."},
        503: {"description": "The gateway that draws the tiles does not answer."},
    },
    description=(
        "One tile of an image **computed** between two measured ones that follow each other, for an animation: the rain of both, moved along "
        "the motion of the showers found between them (a plain cross-fade where none is found). **Not a measure**: the answer carries "
        "`X-Radar-Computed: 1`, and whoever shows it should say so. See `computed` of `GET /v1/radar/{area}`. Immutable. **Not for safety.**"
    ),
)
async def get_radar_area_computed_tile(
    area: RadarAreaName = Path(description="The radar mosaic: " + RADAR_AREA_DOC),
    start: int = Path(ge=1, le=4_102_444_800, description="`epoch` of a complete image of `GET /v1/radar/{area}`"),
    end: int = Path(ge=1, le=4_102_444_800, description="`epoch` of the complete image that follows it"),
    epoch: int = Path(ge=1, le=4_102_444_800, description="a time between the two, a whole number of `computed.step_seconds` after `start`"),
    z: int = Path(ge=0, le=22),
    x: int = Path(ge=0),
    y: int = Path(ge=0),
) -> Response:
    """A tile of an image computed between two measured ones, relayed from the gateway."""
    collector = aggregator.meteofrance_radar
    if collector is None:
        raise HTTPException(status_code=404, detail="the radar gateway is not configured on this instance")
    frames = await collector.frames(area.value)
    if frames is None:
        raise HTTPException(status_code=503, detail="the radar gateway does not answer")
    if not frames.has_computed(start, end, epoch) or not frames.min_zoom <= z <= frames.max_zoom or x >= 2**z or y >= 2**z:
        raise HTTPException(status_code=404, detail="no such computed radar tile")
    headers = {"Cache-Control": RADAR_TILE_CACHE, "X-Radar-Computed": "1"}
    if not tile_touches(frames, z, x, y):
        return Response(content=TRANSPARENT_PNG, media_type="image/png", headers=headers)
    try:
        png = await collector.computed_tile(start, end, epoch, z, x, y, area.value)
    except Exception:
        raise HTTPException(status_code=503, detail="the radar gateway does not answer") from None
    if png is None:
        raise HTTPException(status_code=404, detail="no such computed radar image")
    return Response(content=png, media_type="image/png", headers=headers)


ACTIVITIES_ERRORS: dict[int | str, dict[str, Any]] = {
    **SURF_ERRORS,
    422: {"description": "`wind_min_kn` and `wind_max_kn` do not make a range (0 < min < max)."},
}
ACTIVITIES_CACHE = "public, max-age=300"  # shorter than the surf page: a warning can come in


@app.get(
    "/v1/activities/overview",
    response_model=ActivitiesOverview,
    tags=["Sea"],
    responses={code: info for code, info in ACTIVITIES_ERRORS.items() if code != 404},
    description=(
        "Every surf spot's four activities in short, for a list, a ranking or a map: for each, the best verdict of the daylight hours "
        "of the next 24 hours (`good`, `possible`, `poor`, or `null` when too little is known), why it is not `good`, its best slot and "
        "the verdict of the current hour. The same verdicts, by the same rules, as `GET /v1/activities/{spot_id}` (read that for the hours "
        "and the criteria). The swell and the wind of all the spots are the two every-spot answers `GET /v1/surf/overview` already keeps: "
        "no request to a provider is added. A spot the wave model gave nothing for is left out; a spot whose official coastal warnings "
        "could not be read says `warnings: unknown` and nothing is capped there. `wind_min_kn` and `wind_max_kn` set the wind range of "
        "the kite; `boat_category` (`A`, `B`, `C` or `D`, EU Directive 2013/53/EU) sets the boat design category. **Every verdict is a rule "
        "of Vigie** (`rules`). **Not for safety.**"
    ),
)
async def get_activities_overview(
    response: Response,
    wind_min_kn: float = Query(default=activities.DEFAULT_WIND_MIN_KN, gt=0, le=activities.MAX_WIND_KN, description="Kite: the lightest wind wanted (knots)"),
    wind_max_kn: float = Query(default=activities.DEFAULT_WIND_MAX_KN, gt=0, le=activities.MAX_WIND_KN, description="Kite: the strongest wind wanted (knots)"),
    boat_category: Optional[BoatCategory] = Query(
        default=None,
        description="Optional recreational craft design category (`A`, `B`, `C` or `D`, EU Directive 2013/53/EU) for the `boat` verdict.",
    ),
) -> ActivitiesOverview:
    """Every surf spot's activities in short."""
    if wind_min_kn >= wind_max_kn:
        raise HTTPException(status_code=422, detail="wind_min_kn has to be lower than wind_max_kn")
    try:
        answer = await activities_summary.overview(
            aggregator.surf, aggregator.vigilances, clock.wall(), wind_min_kn, wind_max_kn, boat_category
        )
    except surf.NoSurfForecast as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    response.headers["Cache-Control"] = ACTIVITIES_CACHE
    return answer


@app.get(
    "/v1/activities/{spot_id}",
    response_model=ActivitiesForecast,
    tags=["Sea"],
    responses=ACTIVITIES_ERRORS,
    description=(
        "For a surf spot (`GET /v1/surf/spots`), a verdict hour by hour from the current hour for `days` (1 to 3) for four activities: "
        "surf, kite or wing or windsurf, boat and shore fishing. Each verdict is `good`, `possible` or `poor` (or `null` when too little "
        "is known), with the criteria behind it, the best daylight slot of the next 24 hours and the hour it stands on. The swell and "
        "the wind are the surf forecast's; the tide (high and low waters, and the coefficient **estimated** by Vigie, not SHOM's) is "
        "computed by Vigie; the official coastal warnings that cover the spot cap the verdicts (red: everything `poor`; orange: the boat "
        "and the shore fishing at `possible` at best). **Every verdict is a rule of Vigie**, with its thresholds in `rules`: it knows "
        "neither the spot nor the person. `wind_min_kn` and `wind_max_kn` set the wind range of the kite; `boat_category` (`A`, `B`, `C` or `D`, "
        "EU Directive 2013/53/EU) sets the boat design category. **Not for safety.**"
    ),
)
async def get_activities(
    response: Response,
    spot_id: str,
    days: int = Query(default=2, ge=1, le=activities.MAX_DAYS, description="Number of days from the current hour (1 to 3)"),
    wind_min_kn: float = Query(default=activities.DEFAULT_WIND_MIN_KN, gt=0, le=activities.MAX_WIND_KN, description="Kite: the lightest wind wanted (knots)"),
    wind_max_kn: float = Query(default=activities.DEFAULT_WIND_MAX_KN, gt=0, le=activities.MAX_WIND_KN, description="Kite: the strongest wind wanted (knots)"),
    boat_category: Optional[BoatCategory] = Query(
        default=None,
        description="Optional recreational craft design category (`A`, `B`, `C` or `D`, EU Directive 2013/53/EU) for the `boat` verdict.",
    ),
) -> ActivitiesForecast:
    """The activities of a surf spot."""
    if wind_min_kn >= wind_max_kn:
        raise HTTPException(status_code=422, detail="wind_min_kn has to be lower than wind_max_kn")
    try:
        answer = await activities.forecast(
            aggregator.surf, aggregator.vigilances, spot_id, days, clock.wall(), wind_min_kn, wind_max_kn, boat_category
        )
    except surf.UnknownSpot:
        raise HTTPException(status_code=404, detail=f"no surf spot {spot_id!r}") from None
    except surf.NoSurfForecast as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    response.headers["Cache-Control"] = ACTIVITIES_CACHE
    return answer


@app.get(
    "/v1/sky/aurora",
    response_model=AuroraResponse,
    tags=["Sky"],
    description=(
        "The aurora. **SWPC's data as SWPC gives it**: the latest OVATION forecast (30 to 90 minutes ahead; its map is "
        "`/v1/sky/aurora.geojson`), the planetary Kp by 3-hour interval (observed, estimated, predicted for three days), the solar "
        "wind at L1 and SWPC's geomagnetic messages of the last 72 hours, their text untouched. With `lat` and `lon`, for that place: "
        "what OVATION says within 1,000 km, and **Vigie's estimate** of the chance to see an aurora hour by hour over the coming "
        "night and its best window (`place.estimate`). The estimate is ours, not SWPC's and not an official forecast: the magnetic "
        "latitude, the Kp, the darkness, the Moon and the forecast clouds, combined by the method of ADR 0013 and measured on past "
        "nights against the reports of people who looked (with the Kp observed afterwards, without the clouds). The clouds come from "
        "the forecast request a place already costs; SWPC's products are read once for the whole instance."
    ),
)
async def get_sky_aurora(
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Latitude of the place (WGS84); with `lon`"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Longitude of the place (WGS84); with `lat`"),
) -> AuroraResponse:
    """SWPC's aurora data and, for a place, the estimate of the coming night."""
    if (lat is None) != (lon is None):
        raise HTTPException(status_code=422, detail="Give both lat and lon, or neither.")
    if lat is None or lon is None:
        return await aggregator.aurora.aurora()
    return await aggregator.aurora.aurora(round(lat, 4), round(lon, 4))


@app.get(
    "/v1/sky/aurora.geojson",
    response_model=AuroraOvalCollection,
    tags=["Sky"],
    description=(
        "SWPC's OVATION aurora forecast (30 to 90 minutes ahead, both hemispheres) as RFC 7946 bands: each feature holds the grid "
        "cells whose value is in `[min, max)`. The values are SWPC's (an intensity, from which SWPC says a viewing probability in % "
        "can be derived linearly); the levels of the bands are ours. Empty when SWPC could not be read and the copy held, if any, is more than 6 hours old."
    ),
)
async def get_sky_aurora_geojson() -> AuroraOvalCollection:
    """The OVATION grid as map bands."""
    return await aggregator.aurora.oval_geojson()


_ECLIPSE_DATE = r"^\d{4}-\d{2}-\d{2}$"


def _place(lat: Optional[float], lon: Optional[float]) -> tuple[Optional[float], Optional[float]]:
    if (lat is None) != (lon is None):
        raise HTTPException(status_code=422, detail="Give both lat and lon, or neither.")
    if lat is None or lon is None:
        return None, None
    return round(lat, 4), round(lon, 4)


@app.get(
    "/v1/sky/eclipses",
    response_model=EclipseList,
    tags=["Sky"],
    description=(
        "The solar eclipses of NASA's catalogue (2001 to 2100) from `year_from` to `year_to` (by default this year and the nine "
        "after): their kind, instant and place of greatest eclipse, magnitude, path width and central duration, **as NASA states "
        "them**. With `lat` and `lon`, `here` says for each what that place sees: its contacts and the altitude of the Sun at each, "
        "the share of the Sun hidden, totality or annularity. `here` is computed by Vigie from NASA's Besselian elements (the "
        "textbook method, checked against NASA's path tables: docs/measurements/eclipse-2027-08-02.md); nothing is fetched."
    ),
)
async def get_sky_eclipses(
    year_from: Optional[int] = Query(default=None, ge=2001, le=2100, description="First year (default: this year)"),
    year_to: Optional[int] = Query(default=None, ge=2001, le=2100, description="Last year (default: year_from + 9)"),
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Latitude of the place (WGS84); with `lon`"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Longitude of the place (WGS84); with `lat`"),
) -> EclipseList:
    """NASA's eclipses of a span of years and, for a place, what it sees of each."""
    place_lat, place_lon = _place(lat, lon)
    if year_from is not None and year_to is not None and year_to < year_from:
        raise HTTPException(status_code=422, detail="year_to is before year_from.")
    return await aggregator.eclipses.eclipses(year_from, year_to, place_lat, place_lon)


@app.get(
    "/v1/sky/eclipses/{date}.geojson",
    response_model=EclipseMapCollection,
    tags=["Sky"],
    description=(
        "The map of one eclipse as RFC 7946 features, **drawn by Vigie** from NASA's Besselian elements: bands of the share of the "
        "Sun hidden at the maximum where the Sun is up (`kind: obscuration`, `[min, max)`, the levels ours), the path of totality or "
        "annularity (`kind: path`) and its central line (`kind: central_line`). 404 when the catalogue has no eclipse that day."
    ),
)
async def get_sky_eclipse_geojson(
    date: str = FastAPIPath(..., pattern=_ECLIPSE_DATE, description="The date of greatest eclipse, YYYY-MM-DD"),
) -> EclipseMapCollection:
    """The path, central line and bands of one eclipse."""
    drawn = await aggregator.eclipses.eclipse_map(date)
    if drawn is None:
        raise HTTPException(status_code=404, detail="No solar eclipse of NASA's catalogue (2001 to 2100) on that date.")
    return drawn


@app.get(
    "/v1/sky/eclipses/{date}",
    response_model=EclipseDetail,
    tags=["Sky"],
    description=(
        "One eclipse of NASA's catalogue. With `lat` and `lon`, `here` gives that place's contacts (with the Sun's altitude), the "
        "share hidden, totality or annularity, the Moon on the Sun's disc from the first contact to the last (`frames`, north up), "
        "and, when the maximum is within the 48 hours of the hourly forecast, the forecast cloud cover of that hour (the only "
        "request this route can cost: the one the weather of the place already sends). `here` is Vigie's computation."
    ),
)
async def get_sky_eclipse(
    date: str = FastAPIPath(..., pattern=_ECLIPSE_DATE, description="The date of greatest eclipse, YYYY-MM-DD"),
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Latitude of the place (WGS84); with `lon`"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Longitude of the place (WGS84); with `lat`"),
) -> EclipseDetail:
    """One eclipse and, for a place, its local circumstances."""
    place_lat, place_lon = _place(lat, lon)
    found = await aggregator.eclipses.eclipse(date, place_lat, place_lon)
    if found is None:
        raise HTTPException(status_code=404, detail="No solar eclipse of NASA's catalogue (2001 to 2100) on that date.")
    return found


@app.get(
    "/v1/experimental/prealert",
    response_model=PrealertResponse,
    tags=["Experimental"],
    description=(
        "**Experimental and unofficial**, for testers (ADR 0011 and its amendment): the pre-alert levels Vigie computes for the "
        "province of Turkey a position is in, from the ECMWF forecast and thresholds of its own, for today and the next days. "
        "**Not an official warning**: the official warnings of Turkey are the MGM's (`official_warnings_url`). Answers 404 on an "
        "instance that does not run the pilot (`VIGIE_PREALERT_TR`) and 422 outside Turkey. It is in no other answer."
    ),
)
async def get_experimental_prealert(
    lat: float = Query(..., ge=-90.0, le=90.0, description="Latitude of the position (WGS84)"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="Longitude of the position (WGS84)"),
) -> PrealertResponse:
    """The experimental pre-alert of the province of Turkey at a position."""
    if prealert_pilot is None:
        raise HTTPException(status_code=404, detail="This instance does not run the experimental pre-alert (VIGIE_PREALERT_TR).")
    from app.prealert.view import OutsideTurkey, prealert_at

    try:
        return await asyncio.to_thread(prealert_at, prealert_pilot.store, lat, lon)
    except OutsideTurkey as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/v1/geojson/hazards", response_model=GeoJSONFeatureCollection, tags=["Standards"], responses=NOT_MODIFIED)
async def get_geojson_hazards(request: Request) -> Response:
    """Export every active hazard as IETF RFC 7946 GeoJSON (served already serialized while nothing it was made from changed,
    with an `ETag`: an `If-None-Match` that names it gets a 304)."""
    body, etag = await aggregator.geojson_answer()
    return ready_response(request, body, etag, HAZARDS_CACHE)


@app.get(
    "/v1/geojson/hazards/{hazard_id}/forecast",
    response_model=HazardForecast,
    tags=["Standards"],
    responses={404: {"description": "No active hazard has this id (it may have ended)."}},
)
async def get_hazard_forecast(hazard_id: str) -> HazardForecast:
    """The forecast of a hazard of `/v1/geojson/hazards` whose `has_forecast` is true, as an RFC 7946 FeatureCollection.

    A tropical cyclone of the National Hurricane Center: `kind` `cone` (Polygon or MultiPolygon), `track` (LineString), `position`
    (Point: `valid_utc`, `wind_kt`, `pressure_hpa`...) and `watch_warning` (LineString). A tsunami of the U.S. warning centres:
    `epicentre` and `eta` (Point with `eta_utc`, the estimated arrival time at a place). The collection says who issued it
    (`source`, `issued_utc`, `advisory`, `advisory_url`) and the credit to show (`attribution`). A hazard with no forecast
    answers an empty collection and says why in `reason`; nothing is drawn that the source did not give.
    """
    forecast = await aggregator.build_hazard_forecast(hazard_id)
    if forecast is None:
        raise HTTPException(status_code=404, detail=f"No active hazard '{hazard_id}'")
    return forecast


CELL_SIZES_TEXT = ", ".join(f"{size:g}" for size in CELL_SIZES)
FIRES_DESCRIPTION = (
    "Active fires seen by the VIIRS instruments of NOAA-20 and NOAA-21, from NASA FIRMS (the near real-time product, 375 m pixels). "
    "A detection is a satellite pixel that looks like a fire: it is not an alert and not a confirmed fire, and no detection is not the "
    "absence of fire (a satellite passes a place a few times a day, clouds hide the ground, small fires are missed). The data is "
    "published about 3 hours after the observation (the ultra real-time detections of the United States and Canada are not in the files "
    "this API reads). The instance reads the static files of FIRMS, which need no key, and can go back as far as the file it reads (24 or "
    "48 hours: asking for more is a 422); an instance that turned the source off (`VIGIE_ENABLE_FIRMS=0`) answers 404 and `GET /v1/health` "
    "lists the source in `disabled_sources`. "
    "`bbox` is `west,south,east,north` in degrees; a west greater than the east crosses the antimeridian, and a span of 360 degrees or "
    "more is the whole globe. The credit (`attribution`) and the disclaimer NASA asks for are in the metadata of every answer."
)
FIRES_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"description": "This instance turned the FIRMS source off (`VIGIE_ENABLE_FIRMS=0`)."},
    422: {"description": "The box or a parameter is not valid, or `hours` is beyond the window of the files this instance reads."},
    503: {"description": "FIRMS has not been read yet and could not be read now."},
}
FIRES_HEADERS = {"Cache-Control": "public, max-age=60"}
FIRMS_UNAVAILABLE = "NASA FIRMS has not been read yet and could not be read now; try again later"


def _fires_box(bbox: str) -> Any:
    try:
        return parse_bbox(bbox)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@app.get(
    "/v1/fires",
    response_model=None,
    tags=["Fires"],
    description=FIRES_DESCRIPTION
    + " Each feature is one detection with the fields of the FIRMS file; at most `limit` are returned, the strongest (highest fire radiative "
    "power) first, and `metadata.truncated` says when there are more: ask a smaller box, or `GET /v1/fires/grid` at small zooms.",
    responses={200: {"model": FiresCollection, "description": "A GeoJSON FeatureCollection of detections"}, **FIRES_ERRORS},
)
async def get_fires(
    bbox: str = Query(..., description="`west,south,east,north` in degrees, e.g. `-6,35,10,45`"),
    hours: float = Query(default=WINDOW_DEFAULT_H, gt=0.0, le=WINDOW_MAX_H, description="Detections acquired in the last `hours` hours (the start rounded down to 5 minutes)"),
    min_confidence: Literal["low", "nominal", "high"] = Query(default="low", description="Keep the detections of this FIRMS confidence class or above (`low` keeps all)"),
    min_frp: float = Query(default=0.0, ge=0.0, description="Keep the detections whose fire radiative power is at least this (megawatts); one with no power does not pass"),
    limit: int = Query(default=FEATURES_DEFAULT, ge=1, le=FEATURES_MAX, description="Most features returned"),
) -> JSONResponse:
    """The active fires of a box, as GeoJSON points."""
    box = _fires_box(bbox)
    try:
        content = await aggregator.fires.features(box, hours, min_confidence, min_frp, limit)
    except FiresOff as exc:
        raise HTTPException(status_code=404, detail=exc.reason) from None
    except FiresWindowTooLong as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except FiresUnavailable:
        raise HTTPException(status_code=503, detail=FIRMS_UNAVAILABLE) from None
    return JSONResponse(content, headers=FIRES_HEADERS)


@app.get(
    "/v1/fires/grid",
    response_model=None,
    tags=["Fires"],
    description=FIRES_DESCRIPTION
    + f" The detections are counted per cell of `cell_deg` degrees ({CELL_SIZES_TEXT}), aligned on multiples "
    "of it from -90 and -180; each feature is the centre of a cell with its `count`, `max_frp_mw` and `latest_utc`. At most `limit` cells "
    "are returned, the busiest first. Use it at small zooms, and `GET /v1/fires` once a box holds few enough detections.",
    responses={200: {"model": FiresGrid, "description": "A GeoJSON FeatureCollection of cell centres"}, **FIRES_ERRORS},
)
async def get_fires_grid(
    bbox: str = Query(default="-180,-90,180,90", description="`west,south,east,north` in degrees; the whole globe by default"),
    cell_deg: float = Query(default=1.0, description=f"Side of a cell in degrees: one of {CELL_SIZES_TEXT}"),
    hours: float = Query(default=WINDOW_DEFAULT_H, gt=0.0, le=WINDOW_MAX_H, description="Detections acquired in the last `hours` hours (the start rounded down to 5 minutes)"),
    min_confidence: Literal["low", "nominal", "high"] = Query(default="low", description="Keep the detections of this FIRMS confidence class or above (`low` keeps all)"),
    min_frp: float = Query(default=0.0, ge=0.0, description="Keep the detections whose fire radiative power is at least this (megawatts)"),
    limit: int = Query(default=CELLS_DEFAULT, ge=1, le=CELLS_MAX, description="Most cells returned"),
) -> JSONResponse:
    """The active fires counted per cell, as GeoJSON points."""
    if cell_deg not in CELL_SIZES:
        raise HTTPException(status_code=422, detail=f"cell_deg must be one of {CELL_SIZES_TEXT}")
    box = _fires_box(bbox)
    try:
        content = await aggregator.fires.grid(box, hours, cell_deg, min_confidence, min_frp, limit)
    except FiresOff as exc:
        raise HTTPException(status_code=404, detail=exc.reason) from None
    except FiresWindowTooLong as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except FiresUnavailable:
        raise HTTPException(status_code=503, detail=FIRMS_UNAVAILABLE) from None
    return JSONResponse(content, headers=FIRES_HEADERS)


DROUGHT_DESCRIPTION = (
    "French drought restriction alerts from VigiEau (`api.vigieau.gouv.fr`, Licence Ouverte 2.0, Ministère de la Transition écologique). "
    "Covers metropolitan France and overseas departments (`971`-`974`, `976`). Coordinates outside French coverage return `status: outside_coverage` "
    "with zero upstream calls. Coordinates inside France are snapped to a `0.02°` grid and cached for 1 hour; optional `water_type` (`AEP`, `SUP`, `SOU`) "
    "and `profile` (`particulier`, `entreprise`, `collectivite`, `exploitation`) filters are applied locally without sending extra requests. "
    "Provided for information only; prefectural decrees published in the Recueil des Actes Administratifs remain authoritative."
)


@app.get(
    "/v1/drought",
    response_model=DroughtResponse,
    tags=["Drought"],
    description=DROUGHT_DESCRIPTION,
    responses={
        422: {"description": "Provide either (`lat`, `lon`) or `commune`, not both, or an unknown commune code."},
        503: {"description": "VigiEau is unavailable."},
    },
)
async def get_drought(
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="WGS84 latitude (paired with `lon`)"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="WGS84 longitude (paired with `lat`)"),
    commune: Optional[str] = Query(
        default=None,
        min_length=5,
        max_length=5,
        pattern=r"^([0-9]{5}|2[ABab][0-9]{3})$",
        description="French 5-character INSEE commune code (e.g. `75056`, `2A004`), asked instead of `lat`/`lon`",
    ),
    water_type: Optional[DroughtWaterType] = Query(
        default=None,
        description="Filter zones locally by water resource (`AEP` drinking water, `SUP` surface water, `SOU` groundwater)",
    ),
    profile: Optional[DroughtProfile] = Query(
        default=None,
        description="Filter usage restrictions locally by user profile (`particulier`, `entreprise`, `collectivite`, `exploitation`)",
    ),
    cell: Optional[float] = Query(
        default=None,
        description=CELL_DESCRIPTION + " With `lat`/`lon` only. When the node is outside VigiEau's territories and its cell reaches into "
        "one, or is in no zone in a cell of the coast, the answer is VigiEau's in that part of the cell (within 0.03° for a `cell` of 0.01), with `cell_part`.",
    ),
) -> DroughtResponse:
    """French drought restriction zones, decrees, and usage rules from VigiEau."""
    has_coords = lat is not None or lon is not None
    if has_coords and (lat is None or lon is None):
        raise HTTPException(status_code=422, detail="lat and lon must be provided together")
    if has_coords and commune is not None:
        raise HTTPException(status_code=422, detail="Pass either (lat, lon) or commune, not both")
    if not has_coords and commune is None:
        raise HTTPException(status_code=422, detail="Provide either (lat, lon) or commune")
    if cell is not None and not has_coords:
        raise HTTPException(status_code=422, detail="cell goes with lat and lon, not with a commune")
    cell = check_cell_node(lat, lon, cell)
    try:
        result = await aggregator.get_drought_zones(
            lat=lat,
            lon=lon,
            commune=commune,
            water_type=water_type,
            profile=profile,
            cell=cell,
        )
    except CollectorUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    if result.status == "invalid_query":
        raise HTTPException(status_code=422, detail=result.note or "Invalid or unknown commune code")
    return result


AVALANCHE_DESCRIPTION = (
    "Avalanche bulletins for verified open-data coverage: Switzerland and Liechtenstein "
    "(`slf_avalanche`, WSL Institute for Snow and Avalanche Research SLF, CC BY 4.0), Euregio Tirol / Südtirol / Trentino "
    "(`euregio_avalanche`, Avalanche.report, CC BY 4.0 DEED with CC0 1.0 EAWS micro-region boundaries) and the French massifs "
    "(Alps, Corsica, Pyrenees: `meteofrance_bra`, Météo-France bulletins d'estimation du risque d'avalanche, Licence Ouverte 2.0; "
    "the bulletin is in French, and it is read only on an instance with a Météo-France key: without one `status` is `unavailable`) "
    "and Norway with Svalbard (`nve_avalanche`, the Norwegian Avalanche Warning Service of NVE, varsom.no, NLOD; the English edition, "
    "where some long texts stay in Norwegian as NVE wrote them). "
    "The source is chosen offline in this order: SLF, Euregio, Météo-France, NVE. Coordinates outside verified coverage return "
    "`status: outside_coverage` with zero upstream calls. "
    "Expired/off-season bulletins are excluded by default (`status: confirmed_none`) unless `include_expired=true`; when the source is out and no bulletin of its last answer is "
    "in force any more, `status` is `unavailable`."
)


@app.get(
    "/v1/avalanches",
    response_model=AvalancheResponse,
    tags=["Avalanches"],
    description=AVALANCHE_DESCRIPTION,
    responses={503: {"description": "Upstream avalanche feed is unavailable."}},
)
async def get_avalanches(
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
    source: Optional[Literal["slf", "euregio", "meteofrance", "nve"]] = Query(
        default=None,
        description="Optional feed override (`slf`, `euregio`, `meteofrance` or `nve`); defaults to automatic offline spatial match.",
    ),
    include_expired: bool = Query(
        default=False,
        description="Include expired or off-season bulletins in `bulletins` (never promoted into `max_danger_level`).",
    ),
    cell: Optional[float] = Query(
        default=None,
        description=CELL_DESCRIPTION + " The answer then also lists, in `cell_regions`, the answer of every Météo-France BRA massif and "
        "Euregio micro-region the cell touches, for the client to keep the one of its position.",
    ),
) -> AvalancheResponse:
    """Official avalanche bulletins (SLF CH/LI, Avalanche.report Euregio, Météo-France BRA, NVE Norway) for a GPS point."""
    cell = check_cell_node(lat, lon, cell)
    try:
        return await aggregator.get_avalanches(
            lat=lat,
            lon=lon,
            source=source,
            include_expired=include_expired,
            cell=cell,
        )
    except CollectorUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@app.get(
    "/v1/drought/departments",
    response_model=DroughtDepartmentsResponse,
    tags=["Drought"],
    description=(
        "Departmental maximum drought levels across all 101 French departments (metropolitan and overseas) from VigiEau "
        "(`api.vigieau.gouv.fr/api/departements`, Licence Ouverte 2.0). Fetched once per hour and filtered locally by `department`, "
        "`region`, and `min_level`."
    ),
    responses={503: {"description": "VigiEau is unavailable."}},
)
async def get_drought_departments(
    department: Optional[str] = Query(
        default=None,
        min_length=2,
        max_length=3,
        pattern=r"^([0-9]{2,3}|2[ABab])$",
        description="Keep one French department code (e.g. `75`, `2A`, `971`)",
    ),
    region: Optional[str] = Query(default=None, max_length=80, description="Filter locally by case-insensitive substring of region name"),
    bassin_versant: Optional[str] = Query(default=None, max_length=80, description="Optional river basin filter forwarded to VigiEau"),
    min_level: Optional[DroughtLevel] = Query(
        default=None,
        description="Keep departments whose `max_level` is at least this severity (`vigilance`, `alerte`, `alerte_renforcee`, `crise`)",
    ),
    date: Optional[str] = Query(
        default=None,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="Optional ISO date (`YYYY-MM-DD`) forwarded to VigiEau",
    ),
) -> DroughtDepartmentsResponse:
    """Departmental summary of French drought restrictions (VigiEau)."""
    try:
        return await aggregator.get_drought_departments(
            department=department,
            region=region,
            bassin_versant=bassin_versant,
            min_level=min_level,
            date=date,
        )
    except CollectorUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@app.get(
    "/v1/pollens",
    response_model=PollensResponse,
    tags=["Embedded & GPS"],
    description=(
        "European pollen observations and up-to-4-day daily peak forecast (alder, birch, grass, mugwort, olive, ragweed, "
        "in grains/m3) from Copernicus CAMS Europe through the Open-Meteo Air Quality API. Shares the 0.1 degree air quality "
        "cache with `GET /v1/point`. Positions outside CAMS Europe (~30 N..72 N, 25 W..45 E) return `outside_coverage` "
        "with zero upstream calls and `pollens: null`. Informative only: never alters `local_alert_level`."
    ),
)
async def get_pollens(
    lat: float = Query(..., ge=-90.0, le=90.0, description="WGS84 latitude"),
    lon: float = Query(..., ge=-180.0, le=180.0, description="WGS84 longitude"),
) -> PollensResponse:
    """European pollen concentrations and 4-day daily peak forecast for a GPS position."""
    return await aggregator.get_pollens(lat=lat, lon=lon)


@app.get("/v1/cap/alerts", response_model=CAPFeedResponse, tags=["Standards"])
async def get_cap_alerts() -> CAPFeedResponse:
    """Export every active alert as OASIS CAP 1.2 (Common Alerting Protocol)."""
    return await aggregator.build_cap_feed()


VIGILANCE_DESCRIPTION = (
    "Ask either for a position (`lat` and `lon`: the warnings whose area contains that exact point) or for a country "
    "(`country`, ISO 3166-1 alpha-2: every warning of that country). A country this instance reads nothing for is answered like a "
    "position in it: no warning, and why in `uncovered` (with a stable `reason_code`) and `note`; a code that is no country is a 404. "
    "Sources: the MeteoAlarm feeds of 39 European "
    "countries, the Deutscher Wetterdienst for Germany (preferred to MeteoAlarm's copies), Environment and Climate "
    "Change Canada, MetService for New Zealand, the Severe and Extreme alerts of the US National Weather Service, "
    "Vigicrues for the river floods of France, and the national services of the WMO Severe Weather Information Centre "
    "registry for the other countries (`GET /v1/vigilances/countries` lists what this instance reads; which services it reads "
    "depends on `VIGIE_WMO_SOURCES`). `source=tsunami` (alone) lists the tsunami warnings, watches, advisories and "
    "threat messages in force of the U.S. Tsunami Warning Centers; they name coasts by zone codes or countries, never by a "
    "shape, and `country=US` or `CA` lists them with that country's warnings. A river section is a line: for a position it counts when it lies within "
    "`river_radius_km` of it, and `distance_km` says how far. The words of the issuer are "
    "kept untouched in `texts` (one entry per language; `lang=fr,en` keeps only those languages); `level` and "
    "`phenomenon` are the API's own normalization and are listed in `derived`. `coverage` says what the API could "
    "not do: a warning whose area is given by a code without a shape on this instance cannot be matched to a point. "
    "The sources' terms ask for `disclaimer` to be published with the warnings. To be told when a warning appears, "
    "goes up or ends for a position, send `{\"action\": \"follow\", \"lat\": .., \"lon\": ..}` on the WebSocket "
    "`/v1/stream` (you get a `vigilance_state` at once, then a `vigilance_push` for each change; "
    "`{\"action\": \"unfollow\", ..}` stops it). This is not an official warning "
    "service: follow the warnings of your national authorities."
)


def _vigilance_request(lat: Optional[float], lon: Optional[float], country: Optional[str], source: Optional[str] = None) -> None:
    """Check that the query is a position, a country or a source, not several and not half a position."""
    if source is not None:
        if lat is not None or lon is not None or country is not None:
            raise HTTPException(status_code=422, detail="`source` is asked alone, without a position or a `country`")
        return
    if (lat is None) != (lon is None):
        raise HTTPException(status_code=422, detail="`lat` and `lon` go together")
    if lat is not None and country is not None:
        raise HTTPException(status_code=422, detail="Ask for a position (`lat`, `lon`) or for a `country`, not both")
    if lat is None and country is None:
        raise HTTPException(status_code=422, detail="Ask for a position (`lat` and `lon`), a `country` or `source=tsunami`")
    if country is not None and not aggregator.vigilances.knows(country):
        raise HTTPException(
            status_code=404,
            detail=(
                f"'{country.upper()}' is not a country of this instance's borders. "
                "Countries with a source: GET /v1/vigilances/countries; every country and why: GET /v1/vigilances/countries?uncovered=true"
            ),
        )


async def _vigilances(
    lat: Optional[float],
    lon: Optional[float],
    country: Optional[str],
    lang: Optional[str],
    river_radius_km: float = DEFAULT_RIVER_RADIUS_KM,
    source: Optional[str] = None,
) -> VigilancesResponse:
    _vigilance_request(lat, lon, country, source)
    languages = parse_languages(lang)
    if source is not None:
        return await aggregator.vigilances.for_tsunami()
    if country is not None:
        return await aggregator.vigilances.for_country(country, languages)
    assert lat is not None and lon is not None
    return await aggregator.vigilances.for_point(lat, lon, languages, river_radius_km)


@app.get(
    "/v1/vigilances",
    response_model=VigilancesResponse,
    tags=["Vigilances"],
    description=VIGILANCE_DESCRIPTION,
    responses={
        404: {"description": "Not a country of this instance's borders."},
        422: {"description": "Neither a position nor a country, or both."},
    },
)
async def get_vigilances(
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Exact latitude (WGS84): the warnings covering that point"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Exact longitude (WGS84)"),
    country: Optional[str] = Query(
        default=None, min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2 country: every warning of that country"
    ),
    lang: Optional[str] = Query(
        default=None, max_length=64, description="Keep only the texts in these languages, e.g. `fr,en` (a prefix of the language tag). All by default"
    ),
    river_radius_km: float = Query(
        default=DEFAULT_RIVER_RADIUS_KM,
        gt=0.0,
        le=MAX_RIVER_RADIUS_KM,
        description="For a position: how far from it a river section (Vigicrues, France) still counts, in kilometres",
    ),
    source: Optional[str] = Query(
        default=None,
        pattern=f"^{TSUNAMI_SOURCE}$",
        description="`tsunami`: every tsunami message in force of the U.S. Tsunami Warning Centers (asked alone)",
    ),
) -> VigilancesResponse:
    """Official weather warnings for a point or a country (MeteoAlarm, DWD, ECCC, MetService, NWS, Vigicrues), or the tsunami messages."""
    return await _vigilances(lat, lon, country, lang, river_radius_km, source)


@app.get(
    "/v1/vigilances.geojson",
    response_model=VigilanceGeoJSONCollection,
    tags=["Vigilances"],
    description=VIGILANCE_DESCRIPTION
    + " Each feature is a warning; its geometry is the polygon of the source, or the shape of its code, or null.",
    responses={
        404: {"description": "Not a country of this instance's borders."},
        422: {"description": "Neither a position nor a country, or both."},
    },
)
async def get_vigilances_geojson(
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Exact latitude (WGS84)"),
    lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Exact longitude (WGS84)"),
    country: Optional[str] = Query(default=None, min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2 country"),
    lang: Optional[str] = Query(default=None, max_length=64, description="Keep only the texts in these languages, e.g. `fr,en`"),
    river_radius_km: float = Query(
        default=DEFAULT_RIVER_RADIUS_KM, gt=0.0, le=MAX_RIVER_RADIUS_KM, description="For a position: the radius for a river section (Vigicrues), in kilometres"
    ),
    source: Optional[str] = Query(default=None, pattern=f"^{TSUNAMI_SOURCE}$", description="`tsunami`: the tsunami messages in force (asked alone)"),
) -> VigilanceGeoJSONCollection:
    """The same warnings as GeoJSON (RFC 7946)."""
    return aggregator.vigilances.to_geojson(await _vigilances(lat, lon, country, lang, river_radius_km, source))


@app.get(
    "/v1/vigilances/countries",
    response_model=list[VigilanceCountry | UncoveredCountry],
    tags=["Vigilances"],
    description=(
        "The countries this instance has a source of official warnings for, with the settings it runs with: by default the "
        "MeteoAlarm countries, Germany, Canada, New Zealand (unless turned off), Austria, the United States and the services of the WMO "
        "registry whose reuse terms were verified; with `VIGIE_WMO_SOURCES=all` every service of the registry that is not excluded. "
        "`sources` names what is asked for the country (the id of a registry service is the one of `coverage[].source_id`); "
        "`licence_verified` is true when the reuse terms of every one of them were read and allow relaying its warnings (SOURCES.md). "
        "With `uncovered=true` the list holds every other country of the world too, sorted with the rest: an entry without a "
        "source has `covered: false`, its `name` and the reason nothing is read for it (`reason_code`, a stable code to translate, "
        "and `reason`, one English sentence). The entries of the countries with a source do not change."
    ),
)
async def get_vigilance_countries(
    uncovered: bool = Query(default=False, description="Also list the countries this instance reads no source for, each with the reason"),
) -> list[VigilanceCountry | UncoveredCountry]:
    """The countries with a source of official warnings on this instance (and, on request, the ones without, with the reason)."""
    await aggregator.vigilances.ensure_registry()
    return aggregator.vigilances.countries_listing(with_uncovered=uncovered)


@app.get(
    "/v1/events",
    response_model=EventsResponse,
    tags=["Vigilances"],
    description=(
        "Events instead of lines (ADR 0012). The official warnings of one country, one phenomenon and one level whose periods overlap "
        "and whose areas are close (each within 300 km of another) are one event: a short title of ours, the level, the number and "
        "names of the areas, the period, a box, and the warnings themselves (`alerts`, exactly as `GET /v1/vigilances` serves them). "
        "The earthquakes of one sequence (each within 100 km and 6 hours of another) are one event, a tsunami of the warning centres "
        "is one event with the official messages that carry its code, and any other hazard is an event of its own (`hazards`, as "
        "`GET /v1/geojson/hazards` describes them). Each event has a family (`GET /v1/families`) and an impact score, 0 to 100, with its "
        "reasons; the strongest impact comes first, and `min_impact=60` keeps what counts in a world view (the official orange and red "
        "warnings, GDACS orange and red, an earthquake rated orange or red, every tropical cyclone, a volcano at watch or warning, every "
        "tsunami message). With `country` (ISO 3166-1 alpha-2), the warnings "
        "and hazards of that country; without, the hazards of the world and the warnings of every country this instance serves, read "
        "through the same caches as `GET /v1/vigilances` (a feed is asked at most once per its cache lifetime, whatever the number of "
        "clients). `compact=true` leaves `alerts` and `hazards` out (their ids stay in `alert_ids`). What Vigie works out is listed in "
        "each event's `derived`; the words of the issuers are untouched. This is not an official warning service."
    ),
    responses={404: {"description": "No source of official warnings for this country."}, **NOT_MODIFIED},
)
async def get_events(
    request: Request,
    country: Optional[str] = Query(
        default=None, min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2 country; the world when absent"
    ),
    lang: Optional[str] = Query(
        default=None, max_length=64, description="Keep only the texts of the warnings in these languages, e.g. `fr,en` (a prefix of the language tag). All by default"
    ),
    compact: bool = Query(default=False, description="Leave out `alerts` and `hazards` (their ids stay)"),
    min_impact: Optional[int] = Query(
        default=None, ge=0, le=100, description=f"Keep the events of at least this impact; {WORLD_MIN_IMPACT} keeps what counts in a world view"
    ),
    families: Optional[str] = Query(
        default=None, max_length=200, description="Keep the events of these families, e.g. `wind,rain-flood` (`GET /v1/families`)"
    ),
) -> EventsResponse:
    """Events instead of lines: the warnings grouped, the earthquakes in sequences, the other hazards, the strongest impact first."""
    code = country.upper() if country else None
    if code is not None:
        _vigilance_request(None, None, code)
        if code not in aggregator.vigilances.supported_countries():  # the events of a country are built on its warnings
            why = aggregator.vigilances.uncovered_reason(code)
            raise HTTPException(
                status_code=404,
                detail=(
                    f"No official warning source for country '{code}'"
                    + (f" ({why.name}): {why.reason}" if why is not None else ".")
                    + " Countries with a source: GET /v1/vigilances/countries"
                ),
            )
    wanted = [family.strip() for family in families.split(",") if family.strip()] if families else None
    unknown = [family for family in wanted or [] if family not in FAMILY_IDS]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown families: {', '.join(unknown)}. The families: GET /v1/families")
    body, etag = await aggregator.events_answer(code, parse_languages(lang), compact, min_impact, wanted)
    return ready_response(request, body, etag)  # the answer already serialized (``response_model`` stays the schema)


@app.get(
    "/v1/families",
    response_model=FamiliesResponse,
    tags=["Vigilances"],
    description=(
        "The families of phenomena Vigie groups the warnings and hazards in (ADR 0012): what a filter or a profile picks. Each lists the "
        "`phenomenon` values of the warnings and the `category` values of the hazards it holds. The grouping is ours; the words of the "
        "sources stay in each warning."
    ),
)
async def get_families() -> FamiliesResponse:
    """The families of phenomena and what each holds."""
    return FamiliesResponse(families=list(FAMILIES), world_min_impact=WORLD_MIN_IMPACT, note=FAMILIES_NOTE)


ARCHIVE_LATEST_UTC = 4_102_444_800  # 2100-01-01: a later time is no date of a warning
ARCHIVE_BUSY: dict[int | str, dict[str, Any]] = {
    503: {"description": "Several requests already wait to read the archive: come back after `Retry-After` seconds"}
}
ARCHIVE_SOURCE_PATTERN = r"^(meteoalarm|noaa_nws|dwd|eccc|metservice|knmi|smhi|geosphere|vigicrues|tsunami|swic(:[A-Za-z0-9_.-]{1,64})?)$"


@app.get(
    "/v1/vigilances/archive",
    response_model=VigilanceArchiveResponse,
    tags=["Vigilances"],
    description=(
        "Every official warning this instance saw in a source's answer, in force or not (a cancellation, a warning past its end), kept "
        "as `GET /v1/vigilances` served it: the words of the issuer untouched in every language, `level` and `phenomenon` the API's own "
        "(listed in `derived`). One item per message and per area; `first_seen_utc` and `last_seen_utc` say when the instance saw it "
        "(the last to within ten minutes). The newest first seen come first. `since` and `until` keep the warnings whose period "
        "(onset, else effective time or time of issue, to the later of end and expiry) overlaps them. A source is read only for a "
        "country that is needed or asked for: `reads` says in which UTC hours of each day each source was read, so that a period "
        "without a warning is not taken for a period without danger when nobody read the source. A MeteoAlarm warning has its words "
        "when the instance had read its CAP document (the archive sends no request of its own). How long a warning is kept: "
        "`keep_days` (`VIGIE_ARCHIVE_KEEP_DAYS`, null: for ever). The archive is read one request at a time: when several already "
        "wait, the answer is a 503 with `Retry-After`. This is not an official warning service."
    ),
    responses=ARCHIVE_BUSY,
)
async def get_vigilance_archive(
    country: Optional[str] = Query(default=None, min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2 country"),
    area: Optional[str] = Query(
        default=None, min_length=2, max_length=120, description="A code of the area (`NUTS3:FR101`, `FR101`, `EMMA_ID:FR075`) or a part of its name"
    ),
    source: Optional[str] = Query(
        default=None, pattern=ARCHIVE_SOURCE_PATTERN, description="The source: `meteoalarm`, `dwd`, `eccc`, `metservice`, `knmi`, `smhi`, `geosphere`, `noaa_nws`, `vigicrues`, `tsunami`, `swic` or `swic:<service>`"
    ),
    phenomenon: Optional[VigilancePhenomenon] = Query(default=None, description="The phenomenon (the API's own, `derived`)"),
    level: Optional[SeverityLevel] = Query(default=None, description="Exactly this level (the API's own, `derived`)"),
    min_level: Optional[SeverityLevel] = Query(default=None, description="At least this level"),
    since: Optional[int] = Query(default=None, ge=0, le=ARCHIVE_LATEST_UTC, description="Warnings whose period ends at or after this time (UTC epoch seconds)"),
    until: Optional[int] = Query(default=None, ge=0, le=ARCHIVE_LATEST_UTC, description="Warnings whose period starts at or before this time (UTC epoch seconds)"),
    limit: int = Query(default=100, ge=1, le=500, description="Most warnings in the page"),
    offset: int = Query(default=0, ge=0, le=1_000_000, description="Warnings to skip (the next page starts at `offset + limit`)"),
) -> Response:
    """The official warnings this instance saw, filtered, and when each source was read."""
    if since is not None and until is not None and until < since:
        raise HTTPException(status_code=422, detail="`until` comes before `since`")
    query = VigilanceArchiveQuery(
        country=country.upper() if country else None,
        area=area.strip() if area else None,
        source=source,
        phenomenon=phenomenon,
        level=level,
        min_level=min_level,
        since_utc=since,
        until_utc=until,
        limit=limit,
        offset=offset,
    )
    try:
        body = await aggregator.vigilance_archive.query_json(query)
    except ArchiveBusyError:
        raise HTTPException(
            status_code=503, detail="the archive is already being read by several requests", headers={"Retry-After": str(ARCHIVE_RETRY_AFTER_S)}
        ) from None
    return Response(content=body, media_type="application/json")


@app.get(
    "/v1/vigilances/archive/stats",
    response_model=VigilanceArchiveStats,
    tags=["Vigilances"],
    description=(
        "What the archive of the official warnings took in per UTC day (warnings first seen, what they weigh compressed, the sources "
        "and countries read) and what the database weighs on disk. The counts are taken at most every five minutes, at `server_utc`."
    ),
)
async def get_vigilance_archive_stats(
    days: int = Query(default=30, ge=1, le=3660, description="The last `days` days"),
) -> VigilanceArchiveStats:
    """The size of the archive of the official warnings, per day."""
    return await aggregator.vigilance_archive.stats(days)


TRAVEL_DESCRIPTION = (
    "The travel advice of foreign ministries (the United Kingdom's FCDO, the U.S. Department of State, Global Affairs Canada, "
    "Australia's Smartraveller, the Netherlands' NederlandWereldwijd), read from their open feeds: each level in the ministry's own "
    "words (`level`, `level_texts`, the FCDO's `statuses`), the date of its version (`published_utc`, or `published_text` when the "
    "ministry gives no time zone) and when Vigie read it (`checked_utc`). `ministries` lists every ministry with its scale, its "
    "licence, whether its terms allow commercial use and the state of its feed (`loading` while a first read is still running), and the "
    "ministries that are not read, with why (Germany, France). The country codes, the `part` flag, the common scale "
    "(`common_min`, `common_max`) and the `comparison` (do the ministries disagree, how many steps apart) are Vigie's, listed in "
    "`derived`, never an official level. The areas a ministry advises against inside a country are in its text only: no shape is "
    "drawn. Read the ministry's own page before you travel."
)


@app.get("/v1/travel", response_model=TravelOverview, tags=["Travel"], description=TRAVEL_DESCRIPTION)
async def get_travel() -> TravelOverview:
    """Every ministry's level for each country, and how they compare (without the texts: see `/v1/travel/{country}`)."""
    return await aggregator.travel.overview()


@app.get(
    "/v1/travel/health",
    response_model=TravelHealth,
    tags=["Travel"],
    description=(
        "The latest publications of the European Centre for Disease Prevention and Control (ECDC) on communicable disease "
        "threats: its epidemiological updates, its threat and risk assessments and its weekly threats report, each in its words "
        "(title, summary as given, date, link); and the Travel Health Notices of the U.S. Centers for Disease Control and "
        "Prevention (CDC), `source: cdc`, `kind: travel_notice`, relayed by their title as given, their own level (`level`, 1 to "
        "4, and `level_text`, the CDC's words for it: its own scale, not the ministries' and not comparable with them), their "
        "date and their link, never their text (`summary` is `null`). Neither agency's feed names a country: `countries` is "
        "matched by Vigie on the names in the title (for the ECDC, and the summary), listed in `derived`, and a country can be "
        "named for another reason than a threat there. Each agency in `agencies` has its own `state`, licence and credit, and "
        "each item its own credit (`attribution`): show the one of every source shown. The WHO is listed in `agencies` with the "
        "reason it is linked, not read."
    ),
)
async def get_travel_health() -> TravelHealth:
    """The ECDC's recent publications on communicable disease threats (declared before `/v1/travel/{country}`)."""
    return await aggregator.travel.health_answer()


@app.get(
    "/v1/travel/{country}",
    response_model=TravelCountryDetail,
    tags=["Travel"],
    description=TRAVEL_DESCRIPTION
    + " For one country: every advice with its text untouched (`summary`, HTML to sanitize before it is shown), the ministry's note "
    "of its latest change, the FCDO's own history of changes, and `history`, the versions this instance has archived since it "
    "started reading the ministries (`history_since_utc`).",
    responses={422: {"description": "Not an ISO 3166-1 alpha-2 code."}},
)
async def get_travel_country(
    country: str = Path(..., min_length=2, max_length=2, pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2 country"),
) -> TravelCountryDetail:
    """Every ministry's advice for one country, its texts, the comparison and the archive of the versions."""
    return await aggregator.travel.country(country.upper())


@app.post(
    "/v1/simulate",
    response_model=SimulationResponse,
    tags=["Simulator"],
    responses={403: {"description": "The simulator is off (VIGIE_ENABLE_SIMULATION is not set to 1)."}},
)
async def post_simulate(request: SimulationRequest) -> SimulationResponse:
    """Inject a simulated scenario (labelled as a simulation) and notify the WebSocket clients.

    Off by default: the route has no authentication and writes the simulated alerts into the hazard
    history. Set ``VIGIE_ENABLE_SIMULATION=1`` on an instance that only trusted clients can reach.
    """
    if not simulation_enabled():
        raise HTTPException(
            status_code=403,
            detail="The simulator is disabled on this instance. Set VIGIE_ENABLE_SIMULATION=1 to enable it.",
        )
    response = await clock.run_blocking(aggregator.trigger_simulation, request)
    await ws_hub.broadcast(
        {
            "event": "simulation_update",
            "scenario": response.scenario.value,
            "simulation_active": response.simulation_active,
            "hazards": [h.model_dump() for h in response.injected_hazards],
        }
    )
    return response


def _add_lightning_route(to: FastAPI, recent: Any) -> None:
    """``GET /v1/lightning/recent`` (ADR 0137). It is only added when the flashes are served: off, the address answers the 404 of an address that
    does not exist, and the OpenAPI document does not name it."""
    from app.models.lightning import RecentLightning

    @to.get(
        "/v1/lightning/recent",
        response_model=RecentLightning,
        tags=["Weather"],
        description=(
            "The lightning Meteosat saw in the last hour over France and around (40 to 53 N, 8 W to 12 E), for a map: the place, the age and the "
            "size of each flash, the time of the newest image and how late it is. Lightning seen from space, between clouds as well as to the "
            "ground: an area, not a strike at a point, and some flashes are missed, by day above all. **`flashes` is null when it is not known** "
            "(`status` is then `unknown`, and `reason` says why): only an empty list says that the image was read and shows none. Read once every "
            "five minutes for everyone, from the Deutscher Wetterdienst; a request asks nothing of it. **Not a warning, not for safety.**"
        ),
    )
    async def get_recent_lightning() -> Response:
        """The flashes of the last hour."""
        return Response(content=await recent.answer(), media_type="application/json", headers={"Cache-Control": "public, max-age=30"})


if lightning_shadow_pilot is not None and lightning_shadow_pilot.recent is not None:
    _add_lightning_route(app, lightning_shadow_pilot.recent)


async def _handle_follow(websocket: WebSocket, text: str) -> None:
    """``{"action": "follow" | "unfollow", "lat": .., "lon": ..}``: follow the official warnings of a position.

    The client gets the warnings now (`vigilance_state`), then the scheduler (`VIGIE_SCHEDULER=1`) pushes what
    changes there: a warning that appears, whose level goes up, or that ends (`vigilance_push`). Any other text is ignored.
    """
    try:
        request = json.loads(text)
    except ValueError:
        return
    if not isinstance(request, dict) or request.get("action") not in ("follow", "unfollow"):
        return
    lat, lon = request.get("lat"), request.get("lon")
    valid = (
        isinstance(lat, (int, float))
        and isinstance(lon, (int, float))
        and not isinstance(lat, bool)
        and not isinstance(lon, bool)
        and -90.0 <= lat <= 90.0
        and -180.0 <= lon <= 180.0
    )
    if not valid:
        await websocket.send_json({"event": "error", "detail": "`lat` and `lon` must be numbers within the globe"})
        return
    if request["action"] == "unfollow":
        ws_hub.unfollow(websocket, float(lat), float(lon))
        await websocket.send_json({"event": "vigilance_unfollowed", "lat": lat, "lon": lon})
        return
    followed = ws_hub.follow(websocket, float(lat), float(lon))
    if followed is None:
        await websocket.send_json(
            {"event": "error", "detail": f"A connection follows {MAX_FOLLOWED_POINTS_PER_CONNECTION} positions at most"}
        )
        return
    try:
        state = await aggregator.vigilances.for_point(followed[0], followed[1])
    except Exception:  # the position stays followed: the scheduler will push what changes
        await websocket.send_json({"event": "error", "detail": "The warnings of this position could not be read now"})
        return
    await websocket.send_json({"event": "vigilance_state", "point": {"lat": followed[0], "lon": followed[1]}, **state.model_dump(mode="json")})


@app.websocket("/v1/stream")
async def websocket_stream(websocket: WebSocket) -> None:
    """Real-time WebSocket stream: the initial state, then alert updates.

    Besides the hazards (`alert_push`), a client can follow the official warnings of positions: see `_handle_follow`.
    The connections open at once and the messages a client sends are bounded: see `app/stream_limits.py`.
    """
    if not await ws_hub.connect(websocket):
        return
    allowance = MessageAllowance()
    try:
        initial_snap = await aggregator.build_snapshot()
        await websocket.send_json(
            {
                "event": "initial_snapshot",
                "server_utc": initial_snap.server_utc,
                "global_status": initial_snap.global_status.model_dump(),
                "hazards_count": len(initial_snap.hazards),
            }
        )
        while True:
            msg = await websocket.receive_text()
            if len(msg) > STREAM_MESSAGE_MAX_CHARS:
                record_stream_refusal(REFUSED_SIZE)
                await websocket.close(code=CLOSE_TOO_BIG, reason=f"a message has {STREAM_MESSAGE_MAX_CHARS} characters at most")
                break
            if not allowance.take():
                record_stream_refusal(REFUSED_MESSAGES)
                await websocket.close(code=CLOSE_POLICY, reason="too many messages")
                break
            if msg.strip().lower() == "ping":
                await websocket.send_json({"event": "pong", "server_utc": int(time.time())})
            else:
                await _handle_follow(websocket, msg)
    except WebSocketDisconnect as gone:
        if gone.code == CLOSE_TOO_BIG:  # the server itself refused the message (--ws-max-size), before it was read here
            record_stream_refusal(REFUSED_SIZE)
    except Exception:  # the connection broke while it was written to
        log.debug("a connection of /v1/stream ended", exc_info=True)
    finally:
        ws_hub.disconnect(websocket)
